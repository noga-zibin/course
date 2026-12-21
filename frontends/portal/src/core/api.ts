import {CLOCK,VERSION,RefreshCache,refreshable,updateClock} from './refresh-versions';
import {clientPlatform} from '../platform/client-platform';
import {enablePacing,pacedFetch} from './request-pacing';
import {visitorId} from './visitor';
import {rememberDiagnosticSecrets,startDiagnosticRequest} from './diagnostics';
import type { Account } from './types';
import { readCampaignCode } from './attribution';
import {expectedActionRejection,isApprovalsAccessDenied,isCallGameConflict,isFriendCodeBadRequest,isMatchReactionRateLimit,reportHttpError} from './reporting';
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
export class ApiTimeoutError extends Error { name='ApiTimeoutError'; }
export class OfflineReadError extends TypeError {}
export class InactiveSignInError extends Error { name='InactiveSignInError'; }
export class PortalApi {
  private cache = new RefreshCache();
  clearRefreshCache() { this.cache = new RefreshCache(); }
  constructor(public baseUrl: string, private locale: () => string = () => 'en', public fetcher: typeof fetch = fetch) {}
  async request<T = any>(method: string, path: string, body?: any, account?: Account | null, requestId?: string, linkOpen?:boolean, timeoutMs=20000): Promise<T> {
    if (!path.startsWith('/') || path.startsWith('//') || /[\r\n]/.test(path)) throw new Error('Invalid API path');
    if(account)rememberDiagnosticSecrets([account.password]);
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
      const headers: Record<string, string> = { 'Accept-Language': this.locale(), 'X-Visitor-Id': await visitorId() };
      const campaign=await readCampaignCode();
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
      const response = await pacedFetch(fetcher, this.baseUrl, path, { method, headers, body: payload, signal: controller.signal, cache: 'no-store' });
      responseResolved=performance.now();
      const text = await response.text(); let value: any;
      received=true;finish(response.status,{...timings(performance.now()),responseBytes:text.length,requestId:response.headers.get('x-request-id')||requestId,serverTiming:response.headers.get('server-timing')?.slice(0,300)});
      const version = response.headers.get(VERSION);
      const unchanged = response.status === 204 && saved && version === saved.version;
      try {
        value = unchanged ? JSON.parse(saved.text) : text ? JSON.parse(text) : null;
        if (unchanged) {
          const clock = response.headers.get(CLOCK);
          if (clock) updateClock(path,value,clock);
        } else if (key && response.status === 200 && version && text) {
          cache.put(key,version,text);
        }
      }
      catch { throw new ApiError(response.status || 502, 'Invalid server response'); }
      finally {
        if(expectedActionRejection(method,path,response.status)||
           isCallGameConflict(method,path,response.status)||isFriendCodeBadRequest(method,path,response.status)||
           isMatchReactionRateLimit(method,path,response.status)||isApprovalsAccessDenied(method,path,response.status)){
          reportHttpError(method,path,response.status,{detail:value?.detail,code:value?.code,
            busy:response.status===429&&response.headers.get('X-BuildPlay-Busy')==='1'});
        }
      }
      if (!response.ok) { const detail = value?.detail; throw new ApiError(response.status, typeof detail === 'string' ? detail : detail?.message || response.statusText || 'Request failed', detail, typeof value?.code==='string' ? value.code : undefined); }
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
