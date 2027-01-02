import type {BugReportBody} from './bug-report-outbox';
import {diagnosticPath,diagnosticSnapshot,recordDiagnosticLog,redactDiagnostic} from './diagnostics';
const {classifyHttpFailure, ignoreAutomaticError, safeGameFailureStage, safeHttpFailure, transientStatus,
  invitationConflictAction, safeRequestId} = require('../../../../static/shared/bug-report-outbox.js');
export {invitationConflictAction, safeRequestId};
export type GameFailureStage='presentation_evaluation'|'scene_preparation'|'move_handling';
export type InviteAcceptResponseClass='empty'|'unreadable'|'malformed'|'incomplete'|'unrecognized';
type HttpFailure={method:string;status:number;operation:string;signInStep?:string;requestId?:string;
  inviteAcceptResponseClass?:InviteAcceptResponseClass};
type Transport=(url:string,options:RequestInit)=>Promise<unknown>;
type AutomaticContext={
  submit:(body:BugReportBody,telemetry:(issue:{kind:string;message:string})=>void)=>Promise<unknown>;
  context?:()=>Record<string,unknown>;
};
const unexpectedKinds=new Set(['script_error','unhandled_rejection','render_error','game_error','resource_error','unexpected_error','http_error']);
export function createReporter(base:string,passwords:()=>Iterable<string>,transport:Transport,automatic:AutomaticContext){
  const sent=new Set<string>();
  return (kind:string,error:unknown,httpFailure?:HttpFailure,stage?:GameFailureStage)=>{
    try{
      if(!unexpectedKinds.has(kind))return;
      const issue=error as {status?:number;name?:string}|null;
      if(ignoreAutomaticError({kind,message:error instanceof Error?error.message:String(error??''),
        stack:error instanceof Error?error.stack:error,status:issue?.status,name:issue?.name}))return;
      let message=error instanceof Error?error.message:String(error??'');
      for(const value of passwords())if(value)message=message.split(value).join('<redacted>');
      message=redactDiagnostic(message).slice(0,500);
      const context=automatic.context?.();
      const gameFailureStage=context?.platform==='web'?safeGameFailureStage(kind,stage):undefined;
      const key=JSON.stringify([kind,message,httpFailure?.operation,httpFailure?.signInStep,httpFailure?.inviteAcceptResponseClass,gameFailureStage]);if(sent.has(key)||sent.size>=5)return;sent.add(key);
      const request=transport;
      const telemetry=({kind,message}:{kind:string;message:string})=>{
        void Promise.resolve().then(()=>request(base+'/client-errors',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,message,page:'/portal'}),keepalive:true})).catch(()=>{});
      };
      let stack=error instanceof Error?`${error.name}: ${error.message}\n${error.stack||''}`:String(error??'');
      for(const value of passwords())if(value)stack=stack.split(value).join('<redacted>');
      stack=redactDiagnostic(stack);
      const diagnostics=diagnosticSnapshot(context,{kind,message,stack,...(httpFailure?{httpFailure}:{}),
        ...(gameFailureStage?{gameFailureStage}:{}),
        url:typeof location==='undefined'?'/portal':diagnosticPath(location.href)});
      void automatic.submit({automatic:true,text:`Automatic client error (${kind}): ${message}`,screenshot:null,diagnostics},telemetry).catch(()=>{});
    }catch{/* Error reporting must never interfere with gameplay. */}
  };
}
type Reporter=ReturnType<typeof createReporter>;
let report:Reporter|undefined;
const startupHttpErrors=new Map<string,{message:string;failure:HttpFailure}>();
export function configureReporter(next:Reporter){
  report=next;
  for(const {message,failure} of startupHttpErrors.values())report('http_error',message,failure);
  startupHttpErrors.clear();
}
export function reportClientIssue(kind:string,error:unknown,httpFailure?:HttpFailure){
  recordDiagnosticLog('error',kind,error);
  report?.(kind,error,httpFailure);
}

export function reportGameFailure(error:Error,stage?:GameFailureStage){
  recordDiagnosticLog('error','game_error',error);
  report?.('game_error',error,undefined,stage);
}

export function reportBrowserError(event:Pick<ErrorEvent,'error'|'message'|'filename'|'lineno'|'colno'>) {
  const {error,message,filename,lineno,colno}=event;
  const detail=`${message} (${diagnosticPath(filename||'')}:${lineno||0}:${colno||0})`;
  // Browsers defer undelivered ResizeObserver notifications to the next
  // rendering update and emit a window error without a thrown exception.
  if(error==null&&!lineno&&!colno&&(
    message==='ResizeObserver loop completed with undelivered notifications.'||
    message==='ResizeObserver loop limit exceeded'
  )){
    recordDiagnosticLog('warn',detail);
    report?.('resize_observer_notification',detail);
    return;
  }
  // Some browsers supply the location on ErrorEvent without an Error stack.
  reportClientIssue('script_error',error?.stack ? error : detail);
}

export function isCallGameConflict(method:string,path:string,status:number) {
  return status===409&&method.toUpperCase()==='POST'&&/^\/messenger\/rooms\/[^/]+\/calls\/[^/]+\/matches\/?$/.test(path);
}

export function isMatchReactionRateLimit(method:string,path:string,status:number) {
  return status===429&&method.toUpperCase()==='POST'&&/^\/matches\/[^/]+\/reactions\/?$/.test(path);
}

export function isFriendCodeBadRequest(method:string,path:string,status:number) {
  return status===400&&['GET','POST','PUT'].includes(method.toUpperCase())&&/^\/friends\/[^/]+\/?$/.test(path);
}

export function isApprovalsAccessDenied(method:string,path:string,status:number) {
  return status===403&&method.toUpperCase()==='GET'&&/^\/me\/feedback-approvals\/?$/.test(path);
}

// The transport sees only the HTTP status. Let PortalApi check the specific
// validation or block reason before deciding whether this warrants a report.
export function expectedActionRejection(method:string,path:string,status:number) {
  if(status===403&&/^(GET|POST)$/.test(method.toUpperCase())&&
    /^\/messenger\/rooms\/[^/]+\/calls\/[^/?]+(?:\/join)?(?:\?.*)?$/.test(path))return 'call';
  if(status===403&&(
    method.toUpperCase()==='PUT'&&/^\/messenger\/rooms\/[^/]+\/(?:consent|attachments\/[^/]+)$/.test(path)||
    method.toUpperCase()==='PATCH'&&/^\/messenger\/rooms\/[^/]+\/info$/.test(path)
  ))return 'blocked';
  if(method.toUpperCase()!=='POST')return;
  if(status===403&&/^\/messenger\/rooms(?:\/[^/]+)?\/?$/.test(path))return 'blocked';
  if(status===400&&/^\/auth\/email\/(?:magic\/)?start\/?$/.test(path))return 'invalid_email';
  if(/^\/auth\/(?:phone|email)\/verify\/?$/.test(path)){
    if(status===400)return 'wrong_code';
    if(status===409)return 'too_many_wrong_codes';
  }
}

export function reportHttpError(method:string,url:string,status:number,response?:{detail?:unknown;code?:unknown;busy?:boolean;conflictId?:string},operation?:string,observedFailure?:HttpFailure) {
  if(!Number.isInteger(status)||status<400||status===404||status>=600)return;
  const path=diagnosticPath(url);
  if(/^\/(?:bug-reports|client-errors|me\/consents)\/?$/.test(path))return;
  const verb=method.toUpperCase();
  // The optional browser backup records its own diagnostic event without prompting for a report.
  if(verb==='POST'&&path==='/auth/browser-session/save')return;
  // Membership may have moved in another tab since the drawer opened.
  // The drawer handles this conflict and offers a retry.
  if(verb==='POST'&&status===409&&path==='/me/legacy-clubs'){
    recordDiagnosticLog('warn','Membership transfer no longer available');
    return;
  }
  let pathname=path;
  try {pathname=new URL(url,'https://buildplay.invalid').pathname;} catch {/* Fall back to the sanitized diagnostic path. */}
  // PortalApi owns these conflicts, including status-only events from a
  // service worker that redacted the old invitation route.
  if(invitationConflictAction(verb,pathname,status)||(verb==='POST'&&status===409&&path==='/invites/[redacted]'))return;
  const readConflict=status===409&&verb==='GET';
  const message=readConflict?'HTTP 409 GET':`HTTP ${status} ${verb} ${path}`;
  if(transientStatus(status)||(status===429&&response?.busy)){
    recordDiagnosticLog('warn',message);
    return;
  }
  const expected=expectedActionRejection(verb,path,status);
  if(expected){
    if(!response)return;
    if(expected==='call'&&(response.detail==='Call unavailable'||response.detail==='Call ended'))return;
    if(expected==='blocked'?response.detail==='Conversation unavailable':response.code===expected)return;
  }
  if(isCallGameConflict(verb,path,status)){
    // PortalApi classifies these conflicts after it reads the response body.
    if(!response)return;
    if(response.detail==='Wait for another player to join the call'){
      recordDiagnosticLog('warn',message);
      return;
    }
  }
  if(isMatchReactionRateLimit(verb,path,status)){
    // PortalApi classifies the response once it has read the body.
    if(!response)return;
    if(response.code==='reaction_cooldown'){
      recordDiagnosticLog('warn',message);
      return;
    }
  }
  if(isFriendCodeBadRequest(verb,path,status)){
    // PortalApi distinguishes self-code validation from unexpected bad requests.
    if(!response)return;
    if(response.code==='choose_another_player_code')return;
  }
  if(isApprovalsAccessDenied(verb,path,status)){
    // PortalApi checks the server's reason when it reads the response body.
    if(!response)return;
    if(response.detail==='Trusted reporter access required'){
      recordDiagnosticLog('warn',message);
      return;
    }
  }
  if(status===409&&verb==='POST'&&/^\/(?:users\/me\/cosmetics\/[^/]+|store\/purchase)\/?$/.test(path)){
    // The Store refreshes the wallet and reports conflicts it cannot explain.
    recordDiagnosticLog('warn',message);
    return;
  }
  if(status===410&&verb==='POST'&&/^\/messenger\/rooms\/[^/]+\/calls\/[^/]+\/join\/?$/.test(path)){
    recordDiagnosticLog('warn',message);
    return;
  }
  const failure:HttpFailure=operation===undefined
    ? classifyHttpFailure(verb,pathname,status,readConflict?{requestId:response?.conflictId}:undefined)
    : safeHttpFailure({method:verb,status,operation,signInStep:observedFailure?.signInStep,requestId:observedFailure?.requestId});
  recordHttpFailure(message,failure);
}

export function reportInvitationConflict(action:string, requestId?:string, inviteAcceptResponseClass?:InviteAcceptResponseClass) {
  const failure:HttpFailure=safeHttpFailure({method:'POST',status:409,operation:action,requestId,inviteAcceptResponseClass});
  recordHttpFailure('HTTP 409 POST',failure);
}

function recordHttpFailure(message:string,failure:HttpFailure) {
  if(!report&&startupHttpErrors.size<5){
    const safeMessage=redactDiagnostic(message);
    startupHttpErrors.set(JSON.stringify([safeMessage,failure.operation,failure.signInStep,failure.inviteAcceptResponseClass]),{message:safeMessage,failure});
  }
  reportClientIssue('http_error',message,failure);
}
