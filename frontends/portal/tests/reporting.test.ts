import {test} from 'node:test';
import assert from 'node:assert/strict';
import {configureReporter,createReporter,reportBrowserError,reportHttpError} from '../src/core/reporting';
import {ApiError,InvitationStateConflict,PortalApi} from '../src/core/api';
import type {BugReportBody} from '../src/core/bug-report-outbox';
import {diagnosticSnapshot} from '../src/core/diagnostics';
import {observeHttpResponses} from '../src/platform/http-diagnostics';

test('HTTP failures observed during startup reach the Portal reporter without request history', async()=>{
  const observed=observeHttpResponses(async input=>String(input).endsWith('/no-response')
    ? Response.error() : new Response('private-response-body',{status:403}));
  const response=await observed('https://example.test/auth/app-sessions/private-session/complete?token=private-token',{method:'POST'});
  assert.equal(response.status,403);
  await observed('https://example.test/auth/app-sessions/private-session/unknown?token=private-token',{method:'POST'});
  await observed('https://example.test/v2/users/me/saved-games/fixture-game?token=private-token',{method:'PUT'});
  await observed('https://example.test/v2/users/me/saved-games/fixture-game?token=private-token',{method:'DELETE'});
  assert.equal((await observed('https://example.test/no-response',{method:'POST'})).status,0);
  const reports:BugReportBody[]=[];
  configureReporter(createReporter('',()=>[],async()=>{}, {submit:async body=>{reports.push(body);}}));
  try{
    assert.deepEqual(reports.map(report=>report.diagnostics.apiCalls),[[],[],[],[]]);
    assert.deepEqual(reports.map(report=>(report.diagnostics.automatic_error as {httpFailure:unknown}).httpFailure),[
      {method:'POST',status:403,operation:'sign_in'},
      {method:'POST',status:403,operation:'unknown'},
      {method:'PUT',status:403,operation:'game_library'},
      {method:'DELETE',status:403,operation:'game_library'},
    ]);
    assert.doesNotMatch(JSON.stringify(reports),/private-session|private-token|private-response-body/);
  }finally{configureReporter(()=>{});}
});

test('diagnostic reports redact remembered credentials and URL secrets and carry no auth headers',async()=>{
  const requests:any[]=[];const report=createReporter('https://example.test',()=>['old-password','current-password'],async(...args)=>{requests.push(args);},{submit:async(body,send)=>send(body.diagnostics.automatic_error as {kind:string;message:string})});
  report('script_error',new Error('old-password current-password token=provider-token https://example.test/path?code=proof#password=hidden'));
  await new Promise(resolve=>setImmediate(resolve));
  const [url,request]=requests[0];assert.equal(url,'https://example.test/client-errors');assert.deepEqual(request.headers,{'Content-Type':'application/json'});
  const body=JSON.parse(request.body);for(const secret of ['old-password','current-password','provider-token','proof','hidden'])assert.ok(!body.message.includes(secret));assert.equal(body.page,'/portal');
});
test('web sign-in denials with the same redacted path reach the reporter by step',()=>{
  const reports:BugReportBody[]=[];
  configureReporter(createReporter('',()=>[],async()=>{}, {submit:async body=>{reports.push(body);}}));
  try {
    const failure={method:'POST',status:403,operation:'sign_in'};
    const path='/auth/app-sessions/[redacted]';
    reportHttpError('POST',path,403,undefined,'sign_in',
      {...failure,signInStep:'app_session_complete',requestId:'0123456789abcdef'});
    reportHttpError('POST',path,403,undefined,'sign_in',
      {...failure,signInStep:'app_session_complete',requestId:'fedcba9876543210'});
    reportHttpError('POST',path,403,undefined,'sign_in',
      {...failure,signInStep:'app_session_exchange',requestId:'private-header-value'});
    assert.deepEqual(reports.map(report=>(report.diagnostics.automatic_error as {httpFailure:unknown}).httpFailure),[
      {...failure,signInStep:'app_session_complete',requestId:'0123456789abcdef'},
      {...failure,signInStep:'app_session_exchange'},
    ]);
  } finally {configureReporter(()=>{});}
});
test('diagnostics deduplicate and cap requests and never throw on network failure',async()=>{
  let calls=0;const report=createReporter('',()=>[],async()=>{calls++;throw new Error('offline');},{submit:async(_,send)=>send({kind:'script_error',message:'script_error'})});
  for(let index=0;index<10;index++){report('script_error',new Error('failure '+index));report('script_error',new Error('failure '+index));}
  report('invalid-kind','failure');await new Promise(resolve=>setImmediate(resolve));assert.equal(calls,5);
});

test('unexpected errors silently create bounded automatic reports with current identity and redacted evidence',async()=>{
  const automatic:{account:string;body:BugReportBody}[]=[];
  let account='first-user';
  const jwt='eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJmaXh0dXJlLXN1YmplY3QifQ.signature';
  const report=createReporter('https://example.test',()=>['fixture-current-password'],async()=>{},
    {submit:async body=>{automatic.push({account,body});},context:()=>({screen:'match'})});
  const error=new Error(`Unexpected fixture-current-password Authorization: Basic fixture-basic ${jwt}`);
  report('script_error',error);report('script_error',error);
  account='second-user';
  report('render_error','another render failure');
  report('storage_error','a recoverable cache problem');
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(automatic.map(report=>report.account),['first-user','second-user']);
  for(const {body} of automatic){
    const diagnostics=body.diagnostics as {context:{screen:string};automatic_error:{kind:string}};
    assert.equal(body.automatic,true);assert.equal(body.screenshot,null);
    assert.equal(diagnostics.context.screen,'match');
    assert.ok(diagnostics.automatic_error.kind);
    for(const secret of ['fixture-current-password','fixture-basic',jwt])assert.ok(!JSON.stringify(body).includes(secret));
  }
});

test('automatic queue failures are swallowed without opening a user flow',async()=>{
  let calls=0;
  const report=createReporter('',()=>[],async()=>{calls++;throw new Error('offline');},{submit:async()=>{calls++;throw new Error('storage unavailable');}});
  for(let index=0;index<10;index++)report('unhandled_rejection',`failure ${index}`);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(calls,5,'the five failed reports must not trigger separate telemetry');
});

test('global ResizeObserver notifications remain local without filing automatic bug reports',async()=>{
  const reports:BugReportBody[]=[];
  const telemetry:string[]=[];
  configureReporter(createReporter('',()=>[],async(_url,options)=>{telemetry.push(JSON.parse(String(options.body)).kind);},{
    submit:async body=>{reports.push(body);},
  }));
  try{
    const message='ResizeObserver loop completed with undelivered notifications.';
    const event={error:null,message,filename:'https://example.test/portal',lineno:0,colno:0};
    reportBrowserError(event);
    reportBrowserError(event);
    reportBrowserError({...event,message:'ResizeObserver loop limit exceeded'});
    reportBrowserError({...event,error:new Error(message)});
    reportBrowserError({...event,filename:'https://example.test/app.js',lineno:12});
    reportBrowserError({...event,message:'Unexpected layout error'});
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(telemetry,[]);
    assert.deepEqual(reports.map(body=>body.text),[
      `Automatic client error (script_error): ${message}`,
      `Automatic client error (script_error): ${message} (/app.js:12:0)`,
    ]);
    const logs=diagnosticSnapshot().logs as {level:string;message:string}[];
    assert.ok(logs.some(entry=>entry.level==='warn'&&entry.message===message+' (/portal:0:0)'));
  }finally{configureReporter(()=>{});}
});

test('native fetch reports unexpected HTTP failures without consuming the response',async()=>{
  const reports:BugReportBody[]=[];
  const telemetry:string[]=[];
  configureReporter(createReporter('',()=>[],async(_url,options)=>{telemetry.push(JSON.parse(String(options.body)).message);},{
    submit:async body=>{reports.push(body);},
  }));
  try{
    const failure=new Response('server detail',{status:500});
    const observed=observeHttpResponses(async input=>{
      const url=String(input);
      if(url.endsWith('/not-found'))return new Response('missing',{status:404});
      if(url.endsWith('/offline'))throw new Error('offline');
      if(url.endsWith('/ok'))return new Response(null,{status:204});
      return failure;
    });
    assert.equal(await observed('https://example.test/missing?private=value',{method:'POST'}),failure);
    assert.equal(await failure.text(),'server detail');
    await observed('https://example.test/missing?private=different',{method:'POST'});
    await observed('https://example.test/bug-reports',{method:'POST'});
    await observed('https://example.test/client-errors',{method:'POST'});
    await observed('https://example.test/ok');
    const notFound=await observed('https://example.test/not-found');
    assert.equal(notFound.status,404);
    assert.equal(await notFound.text(),'missing');
    await assert.rejects(observed('https://example.test/offline'),/offline/);
    assert.deepEqual(reports.map(body=>body.text),['Automatic client error (http_error): HTTP 500 POST /missing']);
    assert.deepEqual(telemetry,[]);
  }finally{configureReporter(()=>{});}
});

test('ordinary login corrections and blocked conversations do not request diagnostic consent',async()=>{
  const reports:string[]=[];
  const operations:string[]=[];
  configureReporter((kind,error,failure)=>{
    if(kind==='http_error'){reports.push(String(error));operations.push(failure!.operation);}
  });
  try{
    for(const [path,status,code] of [
      ['/auth/email/start',400,'invalid_email'],
      ['/auth/email/magic/start',400,'invalid_email'],
      ['/auth/email/verify',400,'wrong_code'],
      ['/auth/phone/verify',409,'too_many_wrong_codes'],
      ['/messenger/rooms',403,'unknown'],
      ['/messenger/rooms/example',403,'unknown'],
    ] as const){
      let body={code,detail:status===403?'Conversation unavailable':'Erreur de saisie'};
      const observed=observeHttpResponses(async()=>Response.json(body,{status}));
      const api=new PortalApi('https://example.test',()=> 'fr',observed);
      await assert.rejects(api.request('POST',path),{message:body.detail});
      assert.deepEqual(reports,[]);
      body={code:'unknown',detail:'Unexpected failure'};
      await assert.rejects(api.request('POST',path),{message:body.detail});
      assert.deepEqual(reports.splice(0),['HTTP '+status+' POST '+path]);
    }
    const path='/messenger/rooms/example/attachments/private-nonce';
    let detail='Conversation unavailable';
    const api=new PortalApi('https://example.test',()=> 'en',
      observeHttpResponses(async()=>Response.json({detail},{status:403})));
    operations.length=0;
    await assert.rejects(api.request('PUT',path),{message:detail});
    assert.deepEqual(operations,[]);
    detail='Unexpected failure';
    await assert.rejects(api.request('PUT',path),{message:detail});
    assert.deepEqual(operations,['messaging']);
  }finally{configureReporter(()=>{});}
});

test('only an expected transfer conflict stays in the Clubs menu',()=>{
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try{
    reportHttpError('POST','/me/legacy-clubs',409);
    assert.deepEqual(reports,[]);
    reportHttpError('POST','/me/legacy-clubs',500);
    reportHttpError('GET','/me/legacy-clubs',409);
    assert.deepEqual(reports,['HTTP 500 POST /me/legacy-clubs','HTTP 409 GET']);
  }finally{configureReporter(()=>{});}
});

test('expected Approvals access denial stays visible without an automatic report',async()=>{
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try{
    let detail='Trusted reporter access required';
    const fetcher=observeHttpResponses(async()=>Response.json({detail},{status:403}));
    const api=new PortalApi('https://example.test',()=> 'en',fetcher);
    await assert.rejects(api.request('GET','/me/feedback-approvals'),{message:detail});
    assert.deepEqual(reports,[]);
    detail='Unexpected denial';
    await assert.rejects(api.request('GET','/me/feedback-approvals'),{message:detail});
    assert.deepEqual(reports,['HTTP 403 GET /me/feedback-approvals']);
  }finally{configureReporter(()=>{});}
});

test('native transport defers only cosmetic purchase conflicts to the Store',async()=>{
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try{
    let status=409;
    const observed=observeHttpResponses(async()=>new Response('server detail',{status}));
    const conflict=await observed('https://example.test/users/me/cosmetics/frame-bronze',{method:'POST'});
    assert.equal(conflict.status,409);
    assert.equal(await conflict.text(),'server detail');
    await observed('https://example.test/users/me/equipped/frame-bronze',{method:'PUT'});
    status=500;
    await observed('https://example.test/users/me/cosmetics/frame-bronze',{method:'POST'});
    assert.deepEqual(reports,[
      'HTTP 409 PUT /users/me/equipped/frame-bronze',
      'HTTP 500 POST /users/me/cosmetics/frame-bronze',
    ]);
  }finally{configureReporter(()=>{});}
});

test('an expired call join keeps the 410 response without filing an automatic report',async()=>{
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try{
    let status=410;
    const observed=observeHttpResponses(async()=>new Response('Call ended',{status}));
    const call='https://example.test/messenger/rooms/room/calls/call';
    const join=await observed(call+'/join',{method:'POST'});
    assert.equal(join.status,410);
    assert.equal(await join.text(),'Call ended');
    await observed(call,{method:'POST'});
    status=500;
    await observed(call+'/join',{method:'POST'});
    assert.deepEqual(reports,[
      'HTTP 410 POST /messenger/rooms/room/calls/call',
      'HTTP 500 POST /messenger/rooms/room/calls/call/join',
    ]);
  }finally{configureReporter(()=>{});}
});

test('call game launch reports unexpected conflicts and keeps the waiting response visible',async()=>{
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try{
    const path='/messenger/rooms/room/calls/call/matches';
    let detail='Wait for another player to join the call';
    const observed=observeHttpResponses(async()=>new Response(JSON.stringify({detail,code:'unknown'}),{status:409}));
    const api=new PortalApi('https://example.test',()=> 'en',observed);
    await assert.rejects(api.request('POST',path),
      error=>error instanceof ApiError&&error.status===409&&error.message===detail);
    assert.deepEqual(reports,[]);
    detail='Game request already used';
    await assert.rejects(api.request('POST',path),
      error=>error instanceof ApiError&&error.status===409&&error.message===detail);
    assert.deepEqual(reports,[`HTTP 409 POST ${path}`]);
  }finally{configureReporter(()=>{});}
});

test('admission refusal stays local while unmarked HTTP 429 still reports', async () => {
  const reports:string[]=[];
  configureReporter((kind,error)=>{if(kind==='http_error')reports.push(String(error));});
  try {
    for(const path of ['/users/me/notifications','/matches/sample/reactions']){
      const method=path.endsWith('/reactions')?'POST':'GET';
      const observed=observeHttpResponses(async()=>Response.json({detail:'Busy'},{
        status:429,headers:{'X-BuildPlay-Busy':'1'},
      }));
      const api=new PortalApi('https://example.test',()=> 'en',observed);
      await assert.rejects(api.request(method,path),error=>error instanceof ApiError&&error.status===429);
    }
    assert.deepEqual(reports,[]);
    const limited=observeHttpResponses(async()=>new Response(null,{status:429}));
    assert.equal((await limited('https://example.test/users/me/notifications')).status,429);
    assert.deepEqual(reports,['HTTP 429 GET /users/me/notifications']);
  } finally {configureReporter(()=>{});}
});

test('only a confirmed match reaction cooldown is excluded from automatic reports', async () => {
  const reports: string[] = [];
  configureReporter((kind, error) => { if (kind === 'http_error') reports.push(String(error)); });
  try {
    const path = '/matches/sample-match/reactions';
    let body = JSON.stringify({detail: 'Patientez un instant.', code: 'reaction_cooldown'});
    const observed = observeHttpResponses(async () => new Response(body, {status: 429}));
    const api = new PortalApi('https://example.test', () => 'fr', observed);
    await assert.rejects(api.request('POST', path),
      error => error instanceof ApiError && error.status === 429 && error.code === 'reaction_cooldown');
    assert.deepEqual(reports, []);
    body = 'Rate limited by the gateway';
    await assert.rejects(api.request('POST', path), /Invalid server response/);
    assert.deepEqual(reports, [`HTTP 429 POST ${path}`]);
  } finally {
    configureReporter(() => {});
  }
});

test('invite acceptance preserves known messages and reports only safe response categories',async()=>{
  const reports:BugReportBody[]=[];
  configureReporter(createReporter('',()=>[],async()=>{}, {submit:async body=>{reports.push(body);}}));
  try {
    const origin='https://example.test';
    const accept='/invites/private-invite-proof/accept';
    let body=JSON.stringify({code:'invite_expired',detail:'Ce lien d’invitation a expiré.'});
    let requestId='0123456789abcdef';
    let unreadable=false;
    const api=new PortalApi(origin,()=> 'fr',observeHttpResponses(async input=>{
      const response=new Response(body,{status:409,headers:{'X-Request-Id':requestId}});
      Object.defineProperty(response,'url',{value:String(input)});
      if(unreadable)await response.text();
      return response;
    }));
    reportHttpError('POST','/invites/[redacted]',409,undefined,'invites');
    await assert.rejects(api.request('POST',accept),error=>error instanceof InvitationStateConflict&&
      error.code==='invite_expired'&&error.message==='Ce lien d’invitation a expiré.');
    body=JSON.stringify({code:'insufficient_tokens',detail:'Un joueur n’a pas assez de jetons.'});
    await assert.rejects(api.request('POST',accept),error=>error instanceof InvitationStateConflict&&
      error.code==='insufficient_tokens'&&error.message==='Un joueur n’a pas assez de jetons.');
    for(const [code,detail] of [
      ['game_deleted','Le jeu a été supprimé.'],
      ['multiplayer_not_supported','Cette version ne prend pas en charge le mode multijoueur.'],
      ['unsupported_target_player_count','Ce nombre de joueurs n’est pas pris en charge.'],
    ]){
      body=JSON.stringify({code,detail});
      await assert.rejects(api.request('POST',accept),error=>error instanceof InvitationStateConflict&&
        error.code===code&&error.message===detail);
    }
    assert.equal(reports.length,0);

    body=JSON.stringify({code:'private-unknown-code',detail:'private-response-body private-invite-proof'});
    await assert.rejects(api.request('POST',accept),/Something went wrong/);
    await assert.rejects(api.request('POST',accept),ApiError);
    requestId='private-header-value';
    body='invalid JSON with private-response-body';
    await assert.rejects(api.request('POST',accept),/Something went wrong/);
    for(const incomplete of ['null','[]','{}','{"code":"invite_expired","detail":" "}','{"detail":"private-response-body"}']){
      body=incomplete;
      await assert.rejects(api.request('POST',accept),/Something went wrong/);
    }
    for(const empty of ['', ' \n ']){
      body=empty;
      await assert.rejects(api.request('POST',accept),/Something went wrong/);
    }
    body='private-response-body';
    unreadable=true;
    await assert.rejects(api.request('POST',accept),/Something went wrong/);
    assert.deepEqual(reports.map(report=>(report.diagnostics.automatic_error as {httpFailure:unknown}).httpFailure),[
      {method:'POST',status:409,operation:'invite_accept',inviteAcceptResponseClass:'unrecognized',requestId:'0123456789abcdef'},
      ...['malformed','incomplete','empty','unreadable'].map(inviteAcceptResponseClass=>({
        method:'POST',status:409,operation:'invite_accept',inviteAcceptResponseClass,
      })),
    ]);
    assert.doesNotMatch(JSON.stringify(reports),/private-invite-proof|private-response-body|private-unknown-code|private-header-value/);
  } finally {configureReporter(()=>{});}
});

test('self-code responses from friend previews and older invite servers do not log errors or file reports', async () => {
  const reports: BugReportBody[] = [];
  const telemetry: string[] = [];
  configureReporter(createReporter('', () => [], async (_url, options) => {
    telemetry.push(JSON.parse(String(options.body)).message);
  }, {submit: async body => { reports.push(body); }}));
  try {
    const path = '/friends/sample';
    const detail = 'Choisissez le code d’un autre joueur';
    let body = JSON.stringify({detail, code: 'choose_another_player_code'});
    const observed = observeHttpResponses(async () => new Response(body, {status: 400}));
    const api = new PortalApi('https://example.test', () => 'fr', observed);
    for (const method of ['GET','POST','PUT']) {
      await assert.rejects(api.request(method, path), (error: unknown) =>
        error instanceof ApiError && error.status === 400 && error.message === detail && error.code === 'choose_another_player_code');
    }
    const logs = diagnosticSnapshot().logs as {level: string; message: string}[];
    assert.ok(!logs.some(log => log.level === 'error' && log.message.includes(path)));
    assert.equal(reports.length, 0);
    assert.equal(telemetry.length, 0);

    body = JSON.stringify({detail, code: 'unknown'});
    await assert.rejects(api.request('POST', path), ApiError);
    body = 'Bad request from the gateway';
    await assert.rejects(api.request('GET', path), /Invalid server response/);
    assert.deepEqual(reports.map(report => report.text), ['POST','GET'].map(method =>
      `Automatic client error (http_error): HTTP 400 ${method} ${path}`));
    assert.deepEqual(telemetry, []);
  } finally {
    configureReporter(() => {});
  }
});

test('transient failures and opaque browser errors leave all five slots for real locations',async()=>{
  const reports:BugReportBody[]=[];
  configureReporter(createReporter('',()=>[],async()=>{}, {submit:async body=>{reports.push(body);}}));
  try{
    const event={error:null,message:'Script error.',filename:'',lineno:0,colno:0};
    reportBrowserError(event);
    for(const status of [408,502,503,504]){
      const response=await observeHttpResponses(async()=>new Response(null,{status}))('https://example.test/health');
      assert.equal(response.status,status);
    }
    for(let lineno=1;lineno<=5;lineno++)reportBrowserError({...event,lineno,colno:9});
    assert.equal(reports.length,5);
    assert.ok(!JSON.stringify(reports.map(r=>r.diagnostics.automatic_error)).includes(':0:0'));
  }finally{configureReporter(()=>{});}
});
