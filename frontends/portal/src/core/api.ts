import {validAuthConfig} from './feature-bundle';
import {CLOCK,VERSION,RefreshCache,refreshable,updateClock} from './refresh-versions';
import {clientPlatform} from '../platform/client-platform';
import {admissionBusy,enablePacing,gameplayMatchId,pacedFetch,retryAfterMs} from './request-pacing';
import type {RequestPriority} from './request-pacing';
import {visitorId} from './visitor';
import {rememberDiagnosticSecrets,startDiagnosticRequest} from './diagnostics';
import type { Account } from './types';
import { readCampaignCode } from './attribution';
import {expectedActionRejection,invitationConflictAction,isApprovalsAccessDenied,isCallGameConflict,isFriendCodeBadRequest,isMatchReactionRateLimit,reportHttpError,reportInvitationConflict,safeRequestId} from './reporting';
import type {InviteAcceptResponseClass} from './reporting';
import {copyText,t} from '../platform/i18n';
export function portalDimensions(){
  const headers:Record<string,string>={'X-Portal-Platform':clientPlatform};
  try {
    const locale=globalThis.navigator?.language || Intl.DateTimeFormat().resolvedOptions().locale;
    const region=new Intl.Locale(locale).region;
    if(region)headers['X-Portal-Country']=region;
  } catch { /* Older runtimes may have no explicit region. */ }
  return headers;
}

export class ApiError extends Error { constructor(public status: number, message: string, public detail?: any, public code?: string) { super(message); } }
export class GameplayBusyError extends ApiError {
  constructor(status: number, public retryAfter: number) {
    super(status, copyText('The server is busy. Try again shortly.'));
  }
}
export class InvitationStateConflict extends ApiError {}
export class InviteAcceptConflict extends InvitationStateConflict {}
export class UnrecognizedInviteAcceptConflict extends ApiError {}
export class ApiTimeoutError extends Error { name='ApiTimeoutError'; }
export class OfflineReadError extends TypeError {}
export class InactiveSignInError extends Error { name='InactiveSignInError'; }

const inviteConflictReasons:Record<string,ReadonlySet<string>> = {
  invite_accept: new Set([
    'invite_revoked', 'invite_expired', 'invite_used_up', 'match_over',
    'match_full', 'join_not_allowed', 'game_no_longer_published', 'insufficient_tokens',
    'game_deleted', 'multiplayer_not_supported', 'unsupported_target_player_count',
    'legacy_computer_match_no_join', 'rematch_seats_held',
  ]),
  invite_opponent: new Set(['opponent_invite_lobby_required', 'match_full', 'game_no_longer_published']),
  invite_revoke: new Set(['match_link_permanent']),
};

function invitationConflictError(action:string, value:unknown, requestId?:string,
    responseClass?:InviteAcceptResponseClass):ApiError {
  if(value && typeof value==='object' && 'code' in value && typeof value.code==='string' &&
     value.code.trim() && 'detail' in value && typeof value.detail==='string' && value.detail.trim()){
    if(inviteConflictReasons[action]?.has(value.code)){
      const Conflict = action === 'invite_accept' ? InviteAcceptConflict : InvitationStateConflict;
      return new Conflict(409,value.detail,undefined,value.code);
    }
    responseClass='unrecognized';
  }
  reportInvitationConflict(action,requestId,action==='invite_accept'?responseClass??'incomplete':undefined);
  const Conflict = action === 'invite_accept' ? UnrecognizedInviteAcceptConflict : ApiError;
  return new Conflict(409,t('ui.error_page.title_error',{},'Something went wrong'));
}

export class PortalApi {
  private cache = new RefreshCache();
  webVisitSource?: string;
  webPlacement?: string;
  onTokenCredit?: (accountId: string, amount: number, total?: number) => void;
  clearRefreshCache() { this.cache = new RefreshCache(); }
  constructor(public baseUrl: string, private locale: () => string = () => 'en', public fetcher: typeof fetch = fetch,
    private watchGameplayRetry?: (matchId: string) => ((active: boolean) => void) | undefined) {}
  async request<T = any>(method: string, path: string, body?: any, account?: Account | null, requestId?: string, linkOpen?:boolean, timeoutMs=20000, priority:RequestPriority=false): Promise<T> {
    if (!path.startsWith('/') || path.startsWith('//') || /[\r\n]/.test(path)) throw new Error('Invalid API path');
    if(account)rememberDiagnosticSecrets([account.password]);
    const gameplay = gameplayMatchId(method,path);
    const watchRetry = gameplay ? this.watchGameplayRetry?.(gameplay) : undefined;
    const cache=this.cache;
    const started=performance.now();
    const payload=body===undefined?undefined:JSON.stringify(body);
    const finish=startDiagnosticRequest(method,path,{authenticated:Boolean(account),requestId,requestBytes:payload?.length??0});
    let received=false;
    let fetchStarted:number|undefined,responseResolved:number|undefined;
    const timings=(finished:number)=>({
      prepareMs:Math.round((fetchStarted??finished)-started),
      fetchMs:fetchStarted===undefined?undefined:Math.round((responseResolved??finished)-fetchStarted),
      readMs:responseResolved===undefined?undefined:Math.round(finished-responseResolved),
    });
    const controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const club=account?.account_type==='club';
      const headers: Record<string, string> = { 'Accept-Language': this.locale() };
      if(!club)headers['X-Visitor-Id']=await visitorId();
      if (this.webVisitSource && !account && method === 'POST' && (path === '/users' || path.startsWith('/auth/'))) {
        headers['X-Web-Visit-Source'] = this.webVisitSource;
        if (this.webPlacement) headers['X-Web-Placement'] = this.webPlacement;
      }
      if (gameplay || path === '/storage/capabilities' || path.startsWith('/v2/users/me/tournaments') ||
          path.startsWith('/users/me/notifications') || path.startsWith('/tournaments/')) headers['X-Portal-Platform'] = clientPlatform;
      const campaign=club?null:await readCampaignCode();
      if(campaign&&campaign!==account?.password)headers['X-Campaign-Code']=campaign;
      if (account) { headers['X-User-Id'] = account.id; headers['X-User-Password'] = account.password; }
      if (account && method === 'POST' && /^\/(matches|messenger|invites|users\/me\/analytics)(\/|$)/.test(path)) {
        Object.assign(headers,portalDimensions());
      }
      if (requestId) headers['Idempotency-Key'] = requestId;
      if (linkOpen!==undefined) headers['X-Link-Open'] = linkOpen?'1':'0';
      if (body !== undefined) headers['Content-Type'] = 'application/json';
      // Browser fetch is a Web IDL function: invoking it as this.fetcher binds
      // the PortalApi instance and throws Illegal invocation before networking.
      const key = refreshable(method,path)
        ? JSON.stringify([this.baseUrl,account?.id,headers['Accept-Language'],method,path,payload]) : '';
      const saved = key ? cache.get(key) : undefined;
      if (key) headers[VERSION] = saved?.version ?? '0';
      const fetcher = this.fetcher;
      fetchStarted=performance.now();
      const send = (requestHeaders: Record<string, string>) => pacedFetch(fetcher, this.baseUrl, path,
        {method, headers:requestHeaders, body:payload, signal:controller.signal, cache:'no-store', ...(club?{credentials:'omit' as const}:{})}, priority, watchRetry);
      let response = await send(headers);
      let canReuse = true;
      if (method === 'GET' && path === '/auth/config' && response.status === 204) {
        // Only validated 200s enter this cache. An unmatched 204 cannot
        // supply login methods. Retry once within the original timeout.
        canReuse = !!saved && response.headers.get(VERSION) === saved.version;
        if (!canReuse) {
          const {[VERSION]: _validator, ...unconditional} = headers;
          response = await send(unconditional);
        }
      }
      responseResolved=performance.now();
      const invitationAction=invitationConflictAction(method,new URL(path,'https://buildplay.invalid').pathname,response.status);
      let invitationResponseClass:InviteAcceptResponseClass|undefined;
      const text = await response.text().catch(error=>{
        if(!invitationAction)throw error;
        invitationResponseClass='unreadable';
        return '';
      });
      if(invitationAction&&!invitationResponseClass&&!text.trim())invitationResponseClass='empty';
      let value: any;
      const responseRequestId=response.headers.get('x-request-id');
      const invitationRequestId=invitationAction && response.url &&
        new URL(response.url).origin===new URL(this.baseUrl||globalThis.location?.origin||'https://buildplay.invalid').origin
        ? safeRequestId(responseRequestId) : undefined;
      received=true;finish(response.status,{...timings(performance.now()),responseBytes:text.length,
        requestId:invitationAction?invitationRequestId:responseRequestId||requestId,
        serverTiming:invitationAction?undefined:response.headers.get('server-timing')?.slice(0,300)});
      if (gameplay && admissionBusy(response)) throw new GameplayBusyError(response.status,retryAfterMs(response));
      const version = response.headers.get(VERSION);
      const unchanged = canReuse && response.status === 204 && saved && version === saved.version;
      try {
        value = unchanged ? JSON.parse(saved.text) : text ? JSON.parse(text) : null;
        // A version-matched 204 reuses saved JSON. Reject other empty
        // successes before either the version cache or device storage sees them.
        if (response.ok && path === '/auth/config' && !validAuthConfig(value)) {
          throw new Error('Invalid login configuration');
        }
        if (unchanged) {
          const clock = response.headers.get(CLOCK);
          if (clock) updateClock(path,value,clock);
        } else if (key && response.status === 200 && version && text) {
          cache.put(key,version,text);
        }
      }
      catch {
        if(!invitationAction)throw new ApiError(response.status || 502, 'Invalid server response');
        invitationResponseClass??='malformed';
      }
      finally {
        if(expectedActionRejection(method,path,response.status)||
           isCallGameConflict(method,path,response.status)||isFriendCodeBadRequest(method,path,response.status)||
           isMatchReactionRateLimit(method,path,response.status)||isApprovalsAccessDenied(method,path,response.status)){
          reportHttpError(method,path,response.status,{detail:value?.detail,code:value?.code,
            busy:response.status===429&&response.headers.get('X-BuildPlay-Busy')==='1'});
        }
      }
      if(invitationAction)throw invitationConflictError(invitationAction,value,invitationRequestId,invitationResponseClass);
      if (!response.ok) { const detail = value?.detail; throw new ApiError(response.status, typeof detail === 'string' ? detail : detail?.message || response.statusText || 'Request failed', detail, typeof value?.code==='string' ? value.code : undefined); }
      // The refresh cache is replaced on every account transition. Ignore
      // late receipts, including those from a previous login with the same ID.
      if (account && cache === this.cache) {
        const amount = Number(response.headers.get('X-BuildPlay-Tokens-Credited'));
        if (amount > 0 && Number.isSafeInteger(amount)) {
          const total = response.headers.get('X-BuildPlay-Token-Credit-Total');
          this.onTokenCredit?.(account.id, amount, total === null ? undefined : Number(total));
        }
      }
      if (path === '/storage/capabilities' && value?.paced_requests === true) enablePacing(fetcher, this.baseUrl);
      return value;
    } catch(error) {
      const failure=controller.signal.aborted&&!received
        ? new ApiTimeoutError('The server did not respond in time. Try again.')
        : error;
      if(!received)finish(null,{...timings(performance.now()),error:failure instanceof Error?failure.name:'RequestError'});
      throw failure;
    } finally { clearTimeout(timeout); }
  }
}
