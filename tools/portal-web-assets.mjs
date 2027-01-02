import {copyFileSync,readFileSync,readdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import path from 'node:path';
import httpReporting from '../static/shared/bug-report-outbox.js';

// Keep these versions aligned with site_pages.REPORTING_VERSION and the
// manual capture loader in static/site-bug-report.js.
const reportingAssets=[
  '/static/shared/device-storage.js?v=1',
  '/static/shared/bug-report-outbox.js?v=17',
  '/static/site-bug-report.js?v=27',
  '/static/site-bug-report.css?v=27',
  '/static/app/site-bug-capture.js?v=2',
];
const filesIn=directory=>readdirSync(directory,{withFileTypes:true}).flatMap(item=>item.isDirectory()
  ?filesIn(path.join(directory,item.name)):[path.join(directory,item.name)]);

/** Put the lazy capture bundle inside the shipped app artifact, and include
 * every reporter dependency in the service worker's revision and precache. */
export function preparePortalWebAssets({output,staticDirectory}){
  copyFileSync(path.join(staticDirectory,'app/site-bug-capture.js'),path.join(output,'site-bug-capture.js'));
  const files=filesIn(output).filter(file=>!file.endsWith('.map')&&path.basename(file)!=='worker.js').sort();
  const revision=createHash('sha256');
  for(const file of files)revision.update(path.relative(output,file)).update('\0').update(readFileSync(file));
  for(const url of reportingAssets){
    const source=path.join(staticDirectory,url.split('?')[0].slice('/static/'.length));
    revision.update(url).update('\0').update(readFileSync(source));
  }
  const assets=files.map(file=>'/static/app/'+path.relative(output,file).split(path.sep).join('/'))
    .filter(url=>url!=='/static/app/site-bug-capture.js');
  return {cache:'buildplay-shared-'+revision.digest('hex').slice(0,16),assets,versionedAssets:[...reportingAssets]};
}

export function renderPortalServiceWorker({cache,assets,versionedAssets}){
  return `
const CACHE=${JSON.stringify(cache)},ASSETS=${JSON.stringify(assets)},VERSIONED_ASSETS=${JSON.stringify(versionedAssets)};
// Use the shared route classifier without a runtime worker dependency.
${['operations','signInSteps','invitationActions'].map(name=>`const ${name}=[${httpReporting[name].map(([route,label])=>`[${route},${JSON.stringify(label)}]`).join(',')}];`).join('\n')}
${['httpMethods','operationLabels','signInStepLabels','invitationLabels'].map(name=>`const ${name}=new Set(${JSON.stringify([...httpReporting[name]])});`).join('\n')}
${httpReporting.safeRequestId}
${httpReporting.safeHttpFailure}
${httpReporting.classifyHttpFailure}
${httpReporting.invitationConflictAction}
const VERSIONED_PATHS=new Set(VERSIONED_ASSETS.map(value=>value.split('?')[0]));
const SHELL='/static/app/index.html', COVER_CACHE='buildplay-public-covers-v1', COVER_LIMIT=32;
const HOME_NETWORK_TIMEOUT_MS=1500;
self.addEventListener('install',event=>event.waitUntil((async()=>{const cache=await caches.open(CACHE);await cache.addAll([...ASSETS,...VERSIONED_ASSETS]);await self.skipWaiting();})()));
self.addEventListener('activate',event=>event.waitUntil((async()=>{for(const key of await caches.keys())if((key.startsWith('buildplay-shared-')||key.startsWith('playroom-portal-shell-'))&&key!==CACHE)await caches.delete(key);await self.clients.claim();})()));

function readShell(){
  return caches.open(CACHE).then(cache=>cache.match(SHELL)).catch(()=>undefined);
}

async function readHomePage(request){
  const saved=await readShell();
  if(!saved)return fetch(request,{cache:'no-cache'});
  // The installed shell is for offline and slow connections. An online launch
  // should pick up the current release even while the old worker controls it.
  const controller=new AbortController();
  // Startup recovery reloads after confirming the installed entry was replaced.
  // Give that request time to finish even on a slow connection.
  const reload=request.cache==='reload'||request.cache==='no-cache';
  const timeout=reload?undefined:setTimeout(()=>controller.abort(),HOME_NETWORK_TIMEOUT_MS);
  try{
    const reply=await fetch(request,{cache:'no-cache',signal:controller.signal});
    return reply.ok?reply:saved;
  }catch{
    return saved;
  }finally{
    clearTimeout(timeout);
  }
}

function freshPublicCover(response){
  if(!response||response.status!==200||response.redirected||
     response.headers.get('Content-Type')?.split(';')[0]!=='image/svg+xml')return false;
  // Match the public cover endpoint's policy. CacheStorage does not apply
  // HTTP freshness rules itself. Subtract upstream Age conservatively.
  const policy=/^public, max-age=(\\d+)$/.exec(response.headers.get('Cache-Control')||'');
  const date=Date.parse(response.headers.get('Date'));
  const age=Number(response.headers.get('Age')||0);
  const elapsed=Date.now()-date;
  return !!policy&&age>=0&&elapsed>=0&&elapsed+age*1000<Math.min(Number(policy[1]),3600)*1000;
}

// Serialize eviction and writes across concurrent catalog requests.
let coverWrites=Promise.resolve();
function saveCover(cache,request,response){
  coverWrites=coverWrites.then(async()=>{
    const keys=await cache.keys();
    await cache.delete(request,{ignoreVary:true});
    const others=keys.filter(key=>key.url!==request.url);
    for(const key of others.slice(0,Math.max(0,others.length-COVER_LIMIT+1)))await cache.delete(key,{ignoreVary:true});
    await cache.put(request,response);
  }).catch(()=>{}); // Storage restrictions or quota must not block rendering.
  return coverWrites;
}

self.addEventListener('fetch',event=>{
  const {request}=event;
  const url=new URL(request.url);
  if(url.origin!==location.origin)return;

  if(url.pathname==='/portal/share'&&request.method==='POST'){
    event.respondWith((async()=>{
      const cache=await caches.open('buildplay-incoming');
      for(const key of await cache.keys()){
        if(Number(new URL(key.url).searchParams.get('at'))<Date.now()-86400000)await cache.delete(key);
      }
      const key='/portal/share/'+crypto.randomUUID()+'?at='+Date.now();
      await cache.put(key,new Response(request.body,{headers:{'Content-Type':request.headers.get('Content-Type')}}));
      return Response.redirect(new URL('/portal?incoming='+encodeURIComponent(key)+'#chats',url),303);
    })());
    return;
  }
  const navigation=request.mode==='navigate';
  const page=navigation&&(['/','/portal','/static/portal.html','/static/welcome.html','/static/app/','/static/app/index.html'].includes(url.pathname)||new RegExp('^/(?:match/[a-z]+|user/[a-z]{4,}|game/[A-Za-z0-9_-]{1,128})/?$').test(url.pathname));
  if(page&&request.method==='GET'){
    const home=!url.search&&(url.pathname==='/'||url.pathname==='/portal');
    event.respondWith(home?readHomePage(request):fetch(request,{cache:'no-cache'}).catch(()=>readShell()));
    return;
  }

  // Fetch/XHR use an empty destination. Navigations and browser-loaded
  // subresources follow the existing caching rules.
  const observe=!navigation&&request.destination===''&&event.clientId&&
    !/^\\/(?:bug-reports|client-errors)\\/?$/.test(url.pathname);
  const key=VERSIONED_PATHS.has(url.pathname)?url.pathname+url.search:url.pathname;
  let cacheHit=false,response;
  if(request.method==='GET'&&(VERSIONED_ASSETS.includes(key)||ASSETS.includes(key))){
    response=caches.open(CACHE).then(async cache=>{
      const saved=await cache.match(key);
      if(saved){cacheHit=true;return saved;}
      return fetch(request);
    });
  }else if(observe&&request.method==='GET'&&request.cache==='default'&&
    /^\\/games\\/[A-Za-z0-9_-]+\\/versions\\/\\d+\\/cover$/.test(url.pathname)&&/^\\?v=[0-9a-f]{64}$/.test(url.search)){
    let saving;
    response=(async()=>{
      const cache=await caches.open(COVER_CACHE).catch(()=>null);
      const saved=await cache?.match(request).catch(()=>undefined);
      if(freshPublicCover(saved)){cacheHit=true;return saved;}
      const result=await fetch(request);
      if(cache&&freshPublicCover(result))saving=saveCover(cache,request,result.clone());
      return result;
    })();
    event.waitUntil(response.then(()=>saving).catch(()=>{}));
  }else if(observe)response=fetch(request);
  else return;

  event.respondWith(response);
  if(observe)event.waitUntil(response.then(async result=>{
    if(cacheHit||result.status<400||result.status===404||result.status>=600)return;
    if(invitationConflictAction(request.method,url.pathname,result.status))return;
    if(result.status===429&&result.headers.get('X-BuildPlay-Busy')==='1')return;
    const client=await self.clients.get(event.clientId);
    const readConflict=result.status===409&&request.method==='GET';
    const idHeader=readConflict?'X-BuildPlay-Conflict-Id':result.status===403&&request.method==='POST'?'X-Request-Id':undefined;
    const requestId=idHeader&&result.url&&new URL(result.url).origin===url.origin?result.headers.get(idHeader):undefined;
    const failure=classifyHttpFailure(request.method,url.pathname,result.status,{requestId});
    const path=url.pathname.replace(/(\\/(?:invites|match|app-sessions)\\/)\\S+/g,'$1[redacted]');
    client?.postMessage({type:'buildplay-http-error',path,...failure});
  }).catch(()=>{}));
});
self.addEventListener('push',event=>{if(!event.data)return;let data;try{data=event.data.json();}catch{return;}event.waitUntil((async()=>{await self.registration.showNotification(data.title||'BuildPlay',{body:data.body||'',tag:data.tag,icon:'/static/portal-icon-192.png',data:{url:data.url||'/portal',user_id:data.user_id,notification_id:data.notification_id}});
  const {delivery_proof,...notification}=data;
  if(delivery_proof){
    const fragment=new URLSearchParams(new URL(data.url,location.origin).hash.slice(1));
    await fetch('/messenger/push-delivered',{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({proof:delivery_proof,recipient:data.user_id,room:fragment.get('chat'),sender:fragment.get('sender'),id:fragment.get('message')})}).catch(()=>{});
  }
  for(const client of await self.clients.matchAll({type:'window',includeUncontrolled:true}))client.postMessage({type:'buildplay-notification',...notification});})());});
self.addEventListener('notificationclick',event=>{event.notification.close();let target;try{target=new URL(event.notification.data?.url||'/portal',location.origin);if(target.origin!==location.origin)target=new URL('/portal',location.origin);}catch{target=new URL('/portal',location.origin);}event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(clients=>{const client=clients.find(item=>new URL(item.url).origin===location.origin);return client?client.focus().then(()=>client.navigate(target.href)):self.clients.openWindow(target.href);}));});
`;
}
