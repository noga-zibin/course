import {reportHttpError,safeRequestId} from '../core/reporting';
import {recordDiagnosticEvent} from '../core/diagnostics';

const publicRead=/^https:\/\/buildplay\.fun\/(?:auth\/config|storage\/capabilities|i18n\/(?:locales|bundle\/[a-z0-9-]+)|v2\/games(?:\/(?:popular|carousels(?:\/[a-z0-9-]+)?))?|games(?:\/(?:popular|ratings)|\/[a-f0-9-]{36}\/versions\/\d+\/cover)?)(?:[?#]|$)/i;

function httpMetadata(method:string,status:number,url:string,responseUrl:string,readHeader:(name:string)=>string|null){
  if(status===429&&readHeader('X-BuildPlay-Busy')==='1')return {busy:true};
  if(status===409&&method.toUpperCase()==='GET'&&responseUrl&&
     new URL(url,'https://buildplay.invalid').origin==='https://buildplay.fun'&&
     new URL(responseUrl,'https://buildplay.invalid').origin==='https://buildplay.fun'){
    return {conflictId:safeRequestId(readHeader('X-BuildPlay-Conflict-Id'))};
  }
}

function gatewayResponse(response:Response){
  const requestId=response.headers.get('x-request-id');
  return {
    status:response.status,
    requestId:requestId&&/^[a-f0-9]{16}$/i.test(requestId)?requestId:undefined,
    caddy:/\bCaddy\b/i.test(response.headers.get('via')||''),
    cacheOnly:/\bonly-if-cached\b/i.test(response.statusText),
  };
}

function waitToRetry(delay:number,signal?:AbortSignal|null):Promise<boolean>{
  if(signal?.aborted)return Promise.resolve(false);
  return new Promise(resolve=>{
    const done=(retry:boolean)=>{
      clearTimeout(timer);
      signal?.removeEventListener('abort',abort);
      resolve(retry);
    };
    const abort=()=>done(false);
    const timer=setTimeout(()=>done(true),delay);
    signal?.addEventListener('abort',abort,{once:true});
  });
}

export function observeHttpResponses(transport:typeof fetch,retryGatewayTimeout=false):typeof fetch {
  return async(input,options)=>{
    let response=await transport(input,options);
    try {
      if(response.status>=400&&response.status<600){
        const url=typeof input==='string'||input instanceof URL?String(input):input.url;
        const method=options?.method||(typeof input==='object'&&'method' in input?input.method:'GET');
        if(retryGatewayTimeout&&response.status===504&&method.toUpperCase()==='GET'){
          const signal=options?.signal??(typeof input==='object'&&'signal' in input?input.signal:null);
          if(publicRead.test(url)&&await waitToRetry(150,signal)&&!signal?.aborted){
            const first=gatewayResponse(response);
            let retry:ReturnType<typeof gatewayResponse>|null=null;
            let revalidated:ReturnType<typeof gatewayResponse>|null=null;
            // Force the Android HTTP cache to consult the network on the first
            // retry, including when it returned a synthetic only-if-cached 504.
            const requestHeaders=typeof input==='object'&&'headers' in input?input.headers:undefined;
            const headers=new Headers(options?.headers??requestHeaders);
            headers.set('Cache-Control','no-cache');
            const revalidate:RequestInit={...options,headers,cache:'no-store'};
            try {response=await transport(input,revalidate);retry=gatewayResponse(response);}
            catch {/* Retain the original gateway response if the retry cannot connect. */}
            // An unmarked response can come from outside our proxy. Keep the
            // normal quick retry, then revalidate once if both responses lack
            // origin markers. Never replay writes or retry proxy-marked errors again.
            if(retry?.status===504&&!first.caddy&&!first.requestId&&!retry.caddy&&!retry.requestId&&
                await waitToRetry(900,signal)&&!signal?.aborted){
              try {
                response=await transport(input,revalidate);
                revalidated=gatewayResponse(response);
              } catch {/* Keep the received 504 when the final attempt cannot connect. */}
            }
            recordDiagnosticEvent('public_read_gateway_retry',{
              status:response.status,first,retry,...(revalidated?{revalidated}:{}),
            });
          }
        }
        if(response.status>=400&&response.status<600)reportHttpError(method,url,response.status,
          httpMetadata(method,response.status,url,response.url,name=>response.headers.get(name)));
      }
    }catch{/* Diagnostics must not change the outcome of the request. */}
    return response;
  };
}

export function installNativeHttpDiagnostics(retryGatewayTimeout=false) {
  const transport=globalThis.fetch;
  let startingFetch=false;
  globalThis.fetch=observeHttpResponses((...args)=>{
    // React Native's fetch polyfill sends its XHR synchronously. Let the
    // fetch observer report the final response after any retries.
    startingFetch=true;
    try {return transport(...args);}
    finally {startingFetch=false;}
  },retryGatewayTimeout);

  const open=XMLHttpRequest.prototype.open;
  const send=XMLHttpRequest.prototype.send;
  const requests=new WeakMap<XMLHttpRequest,{method:string;url:string}>();
  XMLHttpRequest.prototype.open=function(this:XMLHttpRequest,...args:[method:string,url:string|URL,async?:boolean,username?:string|null,password?:string|null]){
    Reflect.apply(open,this,args);
    requests.set(this,{method:args[0],url:String(args[1])});
  };
  XMLHttpRequest.prototype.send=function(this:XMLHttpRequest,...args:Parameters<typeof send>){
    const request=requests.get(this);
    if(!request||startingFetch)return send.apply(this,args);
    const completed=()=>{
      try {reportHttpError(request.method,request.url,this.status,
        httpMetadata(request.method,this.status,request.url,this.responseURL,name=>this.getResponseHeader(name)));}
      catch {/* Diagnostics must not interrupt app callbacks. */}
    };
    this.addEventListener('loadend',completed,{once:true});
    try {send.apply(this,args);}
    catch(error){this.removeEventListener('loadend',completed);throw error;}
  };
}
