const {test}=require('node:test');
const assert=require('node:assert/strict');
const {mkdtempSync,mkdirSync,readFileSync,writeFileSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const path=require('node:path');
const vm=require('node:vm');

test('the web artifact carries capture code and revises its cache when any reporter dependency changes',async()=>{
  const {preparePortalWebAssets}=await import('../../tools/portal-web-assets.mjs');
  const directory=mkdtempSync(path.join(tmpdir(),'buildplay-worker-'));
  try{
    const output=path.join(directory,'export'),staticDirectory=path.join(directory,'static');
    mkdirSync(output);mkdirSync(path.join(staticDirectory,'app'),{recursive:true});
    mkdirSync(path.join(staticDirectory,'shared'));
    writeFileSync(path.join(staticDirectory,'shared/device-storage.js'),'storage-v1');
    writeFileSync(path.join(staticDirectory,'shared/bug-report-outbox.js'),'outbox-v1');
    writeFileSync(path.join(output,'index.html'),'<html><body>Public app shell</body></html>');
    writeFileSync(path.join(output,'index-abcd1234.js'),'console.log("public bundle");');
    writeFileSync(path.join(staticDirectory,'app/site-bug-capture.js'),'capture-v1');
    writeFileSync(path.join(staticDirectory,'site-bug-report.js'),'runtime-v1');
    writeFileSync(path.join(staticDirectory,'site-bug-report.css'),'styles-v1');
    const prepare=()=>preparePortalWebAssets({output,staticDirectory});
    let manifest=prepare();
    assert.equal(readFileSync(path.join(output,'site-bug-capture.js'),'utf8'),'capture-v1');
    assert.ok(manifest.versionedAssets.includes('/static/app/site-bug-capture.js?v=2'));
    assert.ok(manifest.versionedAssets.includes('/static/site-bug-report.js?v=26'));
    assert.ok(manifest.versionedAssets.includes('/static/site-bug-report.css?v=26'));
    assert.ok(manifest.versionedAssets.includes('/static/shared/device-storage.js?v=1'));
    assert.ok(manifest.versionedAssets.includes('/static/shared/bug-report-outbox.js?v=16'));
    assert.ok(manifest.assets.includes('/static/app/index-abcd1234.js'));
    for(const file of ['shared/device-storage.js','shared/bug-report-outbox.js','app/site-bug-capture.js','site-bug-report.js','site-bug-report.css']){
      writeFileSync(path.join(staticDirectory,file),`changed-${file}`);
      const next=prepare();assert.notEqual(next.cache,manifest.cache,file);manifest=next;
    }
    assert.equal(readFileSync(path.join(output,'site-bug-capture.js'),'utf8'),'changed-app/site-bug-capture.js');
  }finally{rmSync(directory,{recursive:true,force:true});}
});

test('offline reporter assets match exact versions while admin documents and APIs stay on the network',async()=>{
  const {renderPortalServiceWorker}=await import('../../tools/portal-web-assets.mjs');
  const listeners={},saved=new Map(),precache=[];
  const assets=['/static/app/index.html','/static/app/_expo/static/js/web/index-abcd1234.js'];
  const versionedAssets=['/static/shared/device-storage.js?v=1','/static/shared/bug-report-outbox.js?v=16','/static/site-bug-report.js?v=26','/static/site-bug-report.css?v=26','/static/app/site-bug-capture.js?v=2'];
  const cache={async addAll(urls){for(const url of urls){precache.push(url);saved.set(url,{body:`cached:${url}`,headers:new Headers()});}},async match(key){return saved.get(key);}};
  vm.runInNewContext(renderPortalServiceWorker({cache:'buildplay-shared-fixture',assets,versionedAssets}),{
    URL,AbortController,setTimeout,clearTimeout,location:{origin:'https://buildplay.test'},caches:{async open(){return cache;}},
    fetch:async()=>{throw new Error('offline');},
    self:{addEventListener(name,listener){listeners[name]=listener;},async skipWaiting(){},clients:{}},
  });
  let installed;listeners.install({waitUntil(value){installed=value;}});await installed;
  assert.deepEqual(precache,[...assets,...versionedAssets]);
  const request=async(url,{method='GET',mode='cors'}={})=>{
    let response;
    listeners.fetch({request:{url:new URL(url,'https://buildplay.test').href,method,mode},respondWith(value){response=Promise.resolve(value);}});
    return response===undefined?null:await response;
  };
  for(const url of versionedAssets)assert.equal((await request(url)).body,`cached:${url}`);
  for(const url of versionedAssets){
    assert.equal(await request(url.replace(/v=\d+$/,'v=0')),null);
    assert.equal(await request(url+'&cache-bust=other'),null);
    assert.equal(await request(url.split('?')[0]),null);
  }
  assert.equal((await request(assets[1]+'?existing-cache-bust=1')).body,`cached:${assets[1]}`);
  assert.equal((await request('/portal',{mode:'navigate'})).body,'cached:/static/app/index.html');
  assert.equal((await request('/match/abcdef',{mode:'navigate'})).body,'cached:/static/app/index.html');
  assert.equal((await request('/user/abcdef',{mode:'navigate'})).body,'cached:/static/app/index.html');
  for(const url of ['/admin','/static/admin.html','/admin/bug-reports','/auth/admin-session'])
    assert.equal(await request(url,{mode:'navigate'}),null,url);
  assert.equal(await request('/bug-reports',{method:'POST'}),null);
  assert.equal(await request('https://other.test/static/site-bug-report.js?v=26'),null);
});

test('online launches load the current page and keep the installed shell for offline use',async()=>{
  const {renderPortalServiceWorker}=await import('../../tools/portal-web-assets.mjs');
  const origin='https://buildplay.test',listeners={},covers=new Map(),network=[];
  const installedAt=Date.UTC(2026,0,1);
  let now=installedAt,networkReply=()=>new Response('network page'),shellAvailable=true;
  const coverCache={
    async match(request){return covers.get(request.url);},
    async keys(){return [...covers.keys()].map(url=>new Request(url));},
    async delete(request){covers.delete(request.url);},
    async put(request,response){covers.set(request.url,response);},
  };
  vm.runInNewContext(renderPortalServiceWorker({cache:'shell',assets:[],versionedAssets:[]}),{
    URL,AbortController,setTimeout:callback=>setTimeout(callback,5),clearTimeout,
    Date:{now:()=>now,parse:Date.parse},location:{origin},
    caches:{async open(name){
      if(name==='buildplay-public-covers-v1')return coverCache;
      assert.equal(name,'shell');
      return {async match(key){if(shellAvailable&&key==='/static/app/index.html')return new Response('installed page',{headers:{Date:new Date(installedAt).toUTCString()}});}};
    }},
    fetch:async (request,options)=>{network.push(new URL(request.url).pathname);return networkReply(options);},
    self:{addEventListener(name,listener){listeners[name]=listener;},clients:{}},
  });
  async function dispatch(path,mode='cors',cache='default'){
    let response;
    const background=[];
    listeners.fetch({
      request:{url:origin+path,method:'GET',mode,destination:'',cache},clientId:'tab',
      respondWith(value){response=value;},waitUntil(value){background.push(value);},
    });
    const result=await response;
    await Promise.all(background);
    return result&&result.clone().text();
  }
  assert.equal(await dispatch('/','navigate'),'network page');
  assert.equal(await dispatch('/portal','navigate'),'network page');
  assert.deepEqual(network,['/','/portal']);
  assert.equal(await dispatch('/portal','navigate','reload'),'network page');
  assert.equal(await dispatch('/','navigate','no-cache'),'network page');
  networkReply=()=>{throw new Error('offline');};
  assert.equal(await dispatch('/portal','navigate','reload'),'installed page');
  networkReply=({signal})=>new Promise((_,reject)=>{
    signal.addEventListener('abort',()=>reject(signal.reason),{once:true});
  });
  assert.equal(await dispatch('/portal','navigate'),'installed page');
  // The installed entry may be missing. Both automatic recovery and the
  // Reload page button must be able to outwait the normal launch timeout.
  networkReply=({signal})=>new Promise((resolve,reject)=>{
    signal.addEventListener('abort',()=>reject(signal.reason),{once:true});
    setTimeout(()=>resolve(new Response('recovered page')),20);
  });
  assert.equal(await dispatch('/portal','navigate','reload'),'recovered page');
  assert.equal(await dispatch('/','navigate','no-cache'),'recovered page');
  networkReply=()=>new Response('unavailable',{status:503});
  assert.equal(await dispatch('/','navigate'),'installed page');
  networkReply=()=>{throw new Error('offline');};
  assert.equal(await dispatch('/portal','navigate'),'installed page');
  now=installedAt;
  networkReply=()=>new Response('network page');
  assert.equal(await dispatch('/match/example','navigate'),'network page');
  assert.equal(await dispatch('/portal?incoming=example','navigate'),'network page');
  shellAvailable=false;
  assert.equal(await dispatch('/portal','navigate'),'network page');

  const path='/games/fixture/versions/1/cover', first=path+'?v='+'a'.repeat(64), second=path+'?v='+'b'.repeat(64);
  function cover(body,policy='public, max-age=3600',age=0){
    return new Response(body,{headers:{'Content-Type':'image/svg+xml','Cache-Control':policy,
      Date:new Date(installedAt).toUTCString(),Age:String(age)}});
  }
  networkReply=()=>cover('first');
  assert.equal(await dispatch(first),'first');
  networkReply=()=>cover('second');
  assert.equal(await dispatch(first),'first');
  assert.equal(await dispatch(second),'second');
  assert.equal(network.filter(entry=>entry===path).length,2);

  now+=3600000;
  networkReply=()=>cover('account-only','private, no-store');
  assert.equal(await dispatch(first),'account-only');
  assert.equal(await dispatch(first),'account-only');
  assert.equal(await covers.get(origin+first).clone().text(),'first');
  assert.equal(network.filter(entry=>entry===path).length,4);

  now=installedAt+3000;
  networkReply=()=>cover('already stale','public, max-age=3600',3599);
  const third=path+'?v='+'c'.repeat(64);
  assert.equal(await dispatch(third),'already stale');
  assert.equal(covers.has(origin+third),false);

  networkReply=()=>cover('fresh');
  await Promise.all(Array.from({length:34},(_,index)=>dispatch('/games/fixture/versions/'+(index+2)+'/cover?v='+'d'.repeat(64))));
  assert.equal(covers.size,32);
  coverCache.put=async()=>{throw new Error('quota');};
  assert.equal(await dispatch(third),'fresh');
  assert.equal(covers.has(origin+third),false);
});

test('the worker forwards HTTP errors for script requests to the initiating client',async()=>{
  const {renderPortalServiceWorker}=await import('../../tools/portal-web-assets.mjs');
  const origin='https://buildplay.test',listeners={},messages=[];
  let next;
  vm.runInNewContext(renderPortalServiceWorker({cache:'buildplay-shared-test',assets:[],versionedAssets:[]}),{
    URL,location:{origin},
    fetch:async()=>{if(next instanceof Error)throw next;return next;},
    self:{addEventListener(name,listener){listeners[name]=listener;},
      clients:{async get(id){assert.equal(id,'source');return {postMessage:message=>messages.push({...message})};}}},
  });
  async function dispatch(path,status,options={},headers={}){
    next=status instanceof Error?status:{status,url:new URL(path,origin).href,headers:new Headers(headers)};
    let response,background;
    listeners.fetch({
      request:{url:new URL(path,origin).href,method:'GET',mode:'cors',destination:'',...options},
      clientId:'source',respondWith(value){response=value;},waitUntil(value){background=value;},
    });
    await background;
    return response;
  }
  assert.equal((await dispatch('/missing?private=value#secret',404)).status,404);
  assert.equal((await dispatch('/invites/private-invite/accept',503,{method:'POST'})).status,503);
  assert.equal((await dispatch('/invites/private-invite/accept',409,{method:'POST'})).status,409);
  assert.equal((await dispatch('/matches/private-match/invite-opponent',409,{method:'POST'})).status,409);
  assert.equal((await dispatch('/auth/app-sessions/private-session/complete?token=private-token',403,{method:'POST'},
    {'X-Request-Id':'0123456789abcdef'})).status,403);
  assert.equal((await dispatch('/auth/app-sessions/private-session/unknown?token=private-token',403,{method:'POST'})).status,403);
  assert.equal((await dispatch('/auth/browser-session/forget',403,{method:'POST'}, {'X-Request-Id':'private-value'})).status,403);
  assert.equal((await dispatch('/v2/live-ticket?token=private-token',403,{method:'POST'})).status,403);
  assert.equal((await dispatch('/personal-agent/decision',403,{method:'POST'})).status,403);
  assert.equal((await dispatch('/v2/match-rows?cursor=private-cursor',409,{},
    {'X-BuildPlay-Conflict-Id':'0123456789abcdef'})).status,409);
  assert.equal((await dispatch('/v2/users/me/invites',409,{},
    {'X-BuildPlay-Conflict-Id':'private-header'})).status,409);
  assert.equal((await dispatch('/unmatched',409,{},
    {'X-BuildPlay-Conflict-Id':'0123456789abcdef'})).status,409);
  assert.equal((await dispatch('/busy',429,{}, {'X-BuildPlay-Busy':'1'})).status,429);
  assert.equal((await dispatch('/unexpected-limit',429)).status,429);
  assert.equal((await dispatch('/ok',204)).status,204);
  assert.equal((await dispatch('/conditional',304)).status,304);
  await assert.rejects(dispatch('/offline',new Error('offline')),/offline/);
  for(const [url,options] of [
    ['/typed-invalid-url',{mode:'navigate',destination:'document'}],
    ['/missing-image',{destination:'image'}],
    ['/bug-reports',{method:'POST'}],['/client-errors',{method:'POST'}],
  ])assert.equal(await dispatch(url,500,options),undefined);
  assert.deepEqual(messages,[
    {type:'buildplay-http-error',method:'POST',path:'/invites/[redacted]',status:503,operation:'invites'},
    {type:'buildplay-http-error',method:'POST',path:'/auth/app-sessions/[redacted]',status:403,operation:'sign_in',
      signInStep:'app_session_complete',requestId:'0123456789abcdef'},
    {type:'buildplay-http-error',method:'POST',path:'/auth/app-sessions/[redacted]',status:403,operation:'unknown'},
    {type:'buildplay-http-error',method:'POST',path:'/auth/browser-session/forget',status:403,operation:'sign_in',
      signInStep:'browser_session_forget'},
    {type:'buildplay-http-error',method:'POST',path:'/v2/live-ticket',status:403,operation:'live_updates'},
    {type:'buildplay-http-error',method:'POST',path:'/personal-agent/decision',status:403,operation:'personal_agent'},
    {type:'buildplay-http-error',method:'GET',path:'/v2/match-rows',status:409,operation:'matches',
      requestId:'0123456789abcdef'},
    {type:'buildplay-http-error',method:'GET',path:'/v2/users/me/invites',status:409,operation:'invites'},
    {type:'buildplay-http-error',method:'GET',path:'/unmatched',status:409,operation:'unknown'},
    {type:'buildplay-http-error',method:'GET',path:'/unexpected-limit',status:429,operation:'unknown'},
  ]);
});

test('an incoming PWA share carries text, a link and files into a local draft',async()=>{
  const {renderPortalServiceWorker}=await import('../../tools/portal-web-assets.mjs');
  const origin='https://buildplay.test',listeners={},saved=new Map();
  const cache={keys:async()=>[],put:async(key,response)=>saved.set(key,response)};
  vm.runInNewContext(renderPortalServiceWorker({cache:'shell',assets:[],versionedAssets:[]}),{
    URL,Response,crypto:require('node:crypto').webcrypto,location:{origin},
    caches:{open:async name=>{assert.equal(name,'buildplay-incoming');return cache;}},
    self:{addEventListener(name,fn){listeners[name]=fn;}},
  });
  const form=new FormData();
  form.set('text','Watch this');form.set('url','https://example.org/watch');
  form.append('files',new Blob(['movie'],{type:'video/mp4'}),'movie.mp4');
  let result;
  listeners.fetch({request:new Request(origin+'/portal/share',{method:'POST',body:form}),
    respondWith(response){result=response;}});
  const redirect=await result;
  assert.equal(redirect.status,303);
  const url=new URL(redirect.headers.get('Location'));
  assert.equal(url.origin+url.pathname,origin+'/portal');
  const draft=await saved.get(url.searchParams.get('incoming')).formData();
  assert.equal(draft.get('text'),'Watch this');
  assert.equal(draft.get('url'),'https://example.org/watch');
  assert.equal(draft.get('files').name,'movie.mp4');
  assert.equal(await draft.get('files').text(),'movie');
});
