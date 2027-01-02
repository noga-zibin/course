import {test,type TestContext} from 'node:test';
import assert from 'node:assert/strict';
import {rememberUrlAttribution,newAccountAttribution,readCampaignCode,forgetMatchAttribution,INVITE_KEY,MATCH_KEY,CAMPAIGN_KEY} from '../src/core/attribution';
import {PortalApi} from '../src/core/api';
import {adAllowed,adClick,beginAdVisit,setAdAllowed,webPlacement,websiteSource,recordWebsiteVisit} from '../src/core/web-acquisition';
function memory(){const values=new Map<string,string>();return {values,async getItem(key:string){return values.get(key)??null;},async setItem(key:string,value:string){values.set(key,value);},async removeItem(key:string){values.delete(key);}};}
const base='https://buildplay.fun';
test('website source recognizes tagged traffic, referring sites and shared links',()=>{
  const classify=(path:string,referrer='')=>websiteSource(new URL(path,base),referrer);
  assert.equal(classify('/game/chess','https://www.google.co.uk/'),'google_search');
  assert.equal(classify('/?utm_source=Google&utm_medium=cpc','https://www.google.com/'),'google_ads');
  assert.equal(classify('/?utm_source=fb','https://www.google.com/'),'facebook');
  assert.equal(classify('/portal?campaign=fall-sale','https://l.facebook.com/'),'facebook');
  assert.equal(classify('/portal?campaign=fall-sale'),'campaign_link');
  assert.equal(classify('/portal?utm_source=private@example.test'),'other_campaign');
  assert.equal(classify('/portal','https://facebook.com.evil.test/'),'other_referral');
  assert.equal(classify('/match/abcd'),'shared_link');
  assert.equal(classify('/portal',base+'/game/chess'),'direct');
});
test('latest match or invitation replaces the previous target while the first campaign survives navigation',async()=>{
  const store=memory();await rememberUrlAttribution(`${base}/portal?campaign=class-a#invite=first-token`,base,[],store);
  await rememberUrlAttribution(`${base}/portal?campaign=class-b#match=second-match`,base,[],store);await rememberUrlAttribution(`${base}/portal#games`,base,[],store);
  assert.equal(store.values.get(INVITE_KEY),undefined);assert.equal(store.values.get(MATCH_KEY),'second-match');assert.equal(await readCampaignCode(store),'class-a');assert.deepEqual(await newAccountAttribution([],store),{invite_match_id:'second-match'});
  await rememberUrlAttribution(`${base}/match/abcd`,base,[],store);assert.equal(store.values.get(MATCH_KEY),undefined);assert.deepEqual(await newAccountAttribution([],store),{invite_token:'abcd'});
  await forgetMatchAttribution(store);assert.deepEqual(await newAccountAttribution([],store),{});assert.equal(await readCampaignCode(store),'class-a');
});
test('retired personal referrals are ignored and old attribution is purged',async()=>{
  const store=memory();store.values.set('game-platform.invited-by.v1','alice');
  await rememberUrlAttribution(`${base}/portal?ref=12345#ref=another-user`,base,[],store);
  assert.equal(store.values.has('game-platform.invited-by.v1'),false);assert.deepEqual(await newAccountAttribution([],store),{});
});
test('plain native screen links clean up legacy attribution without taking the account storage lock',async()=>{
  const store=memory();
  const legacyKey='game-platform.invited-by.v1';
  store.values.set(legacyKey,'alice');
  store.values.set(CAMPAIGN_KEY,'class-a');
  store.values.set(MATCH_KEY,'shared-match');
  const reads:string[]=[],locks:string[]=[];
  await rememberUrlAttribution('buildplay://portal#local',base,[],{
    ...store,
    async getItem(key){reads.push(key);return store.getItem(key);},
    async exclusive(name,run){locks.push(name);return run();},
  });
  assert.deepEqual(locks,[]);
  assert.deepEqual(reads,[]);
  assert.deepEqual(store.values,new Map([[CAMPAIGN_KEY,'class-a'],[MATCH_KEY,'shared-match']]));
});
test('known credentials are never remembered or sent as attribution',async()=>{
  const store=memory(),accounts=[{id:'alice',display_name:'Alice',password:'known-password'}];
  await rememberUrlAttribution(`${base}/portal?campaign=known-password#invite=known-password`,base,accounts,store);assert.equal(store.values.size,0);
  await rememberUrlAttribution(`${base}/portal#match=known-password`,base,accounts,store);assert.deepEqual(await newAccountAttribution(accounts,store),{});
});
test('only bounded typed values from this server or the app scheme are accepted',async()=>{
  for(const url of [`https://evil.test/portal?campaign=evil#match=outside`,`https://user:password@buildplay.fun/portal?campaign=evil`,`javascript:alert(1)`,`${base}/portal?campaign=BadCampaign#invite=with%20spaces`,`${base}/portal?campaign=${'x'.repeat(51)}`]){const store=memory();await rememberUrlAttribution(url,base,[],store);assert.equal(store.values.size,0,url);}
  const store=memory();await rememberUrlAttribution('buildplay://portal?campaign=class-native#match=native-match',base,[],store);assert.equal(await readCampaignCode(store),'class-native');assert.deepEqual(await newAccountAttribution([],store),{invite_match_id:'native-match'});
});
test('login return URLs preserve only same-server match and invitation targets',async()=>{
  for(const [next,expected] of [['/static/portal.html#invite=old-token',{invite_token:'old-token'}],['/portal#match=shared-match',{invite_match_id:'shared-match'}]] as const){const store=memory();await rememberUrlAttribution(`${base}/?${new URLSearchParams({next})}`,base,[],store);assert.deepEqual(await newAccountAttribution([],store),expected);}
  const foreign=memory();await rememberUrlAttribution(`${base}/?${new URLSearchParams({next:'https://evil.test/portal#invite=foreign-token'})}`,base,[],foreign);assert.equal(foreign.values.size,0);
});
test('unavailable storage leaves attribution optional and never blocks authentication',async()=>{
  const denied={async getItem(_key:string):Promise<string|null>{throw new Error('denied');},async setItem(_key:string,_value:string){throw new Error('denied');},async removeItem(_key:string){throw new Error('denied');}};
  await rememberUrlAttribution(`${base}/portal?campaign=class-a#match=shared-match`,base,[],denied);assert.deepEqual(await newAccountAttribution([],denied),{});assert.equal(await readCampaignCode(denied),null);await forgetMatchAttribution(denied);
});
test('transport sends only a validated campaign header and never copies credential URL fields',async()=>{
  const store=memory();Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>store.values.get(key)??null,setItem:(key:string,value:string)=>store.values.set(key,value),removeItem:(key:string)=>store.values.delete(key)}});
  const headers:Record<string,string>[]=[];const api=new PortalApi(base,()=> 'en',(async(_url:string|URL|Request,init:RequestInit)=>{headers.push(init.headers as Record<string,string>);return new Response('{}',{status:200});}) as typeof fetch);
  store.values.set(CAMPAIGN_KEY,'class-a');await api.request('GET','/health');assert.equal(headers.at(-1)!['X-Campaign-Code'],'class-a');
  store.values.set(CAMPAIGN_KEY,'class-a\r\nX-User-Password: injected');await api.request('GET','/health');assert.equal(headers.at(-1)!['X-Campaign-Code'],undefined);
  store.values.set(CAMPAIGN_KEY,'known-password');await api.request('GET','/health',undefined,{id:'alice',display_name:'Alice',password:'known-password'});assert.equal(headers.at(-1)!['X-Campaign-Code'],undefined);
});
test('a chat invite survives navigation until signup and supersedes a match link',async()=>{
  const store=memory();
  await rememberUrlAttribution(base+'/match/abcd',base,[],store);
  await rememberUrlAttribution(base+'/user/friend',base,[],store);
  await rememberUrlAttribution(base+'/portal#chats',base,[],store);
  assert.deepEqual(await newAccountAttribution([],store),{invite_user_code:'friend'});
  await forgetMatchAttribution(store);
  assert.deepEqual(await newAccountAttribution([],store),{});
});

test('ad measurement only offers valid click identifiers from the pilot',()=>{
  const campaign='bp-niche-02-test';
  for(const kind of ['gclid','gbraid','wbraid']){
    const url=new URL('/?campaign='+campaign+'&'+kind+'=example_-1',base);
    assert.deepEqual(adClick(url),{kind,campaign,click:'example_-1'});
    url.searchParams.set(kind,'name@example.test');
    assert.equal(adClick(url),undefined);
  }
  assert.equal(adClick(new URL('/?campaign=other&gclid=example_-1',base)),undefined);
  assert.equal(adClick(new URL('/?campaign='+campaign,base)),undefined);
});

function adBrowser(t:TestContext,locks?:unknown){
  t.mock.timers.enable({apis:['setTimeout']});
  const storage:Record<string,string>={};
  Object.defineProperties(storage,{
    getItem:{value:(key:string)=>storage[key]??null},
    setItem:{value:(key:string,value:string)=>{storage[key]=value;}},
    removeItem:{value:(key:string)=>{delete storage[key];}},
  });
  for(const [key,value] of Object.entries({localStorage:storage,location:{href:base},navigator:{locks}})){
    const previous=Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{value,configurable:true});
    t.after(()=>{
      if(previous)Object.defineProperty(globalThis,key,previous);
      else Reflect.deleteProperty(globalThis,key);
    });
  }
  return (click:string)=>beginAdVisit(new URL('/?campaign=bp-niche-test&gclid='+click,base),true);
}

test('a rejected second click preserves the first click’s withdrawal control',async t=>{
  const visit=adBrowser(t,{request:(_name:string,run:()=>Promise<unknown>)=>run()});
  const choices:string[]=[];
  t.mock.method(globalThis,'fetch',async(path:string,init:RequestInit)=>{
    if(path==='/analytics/website-visit')return new Response(null,{status:204});
    assert.equal(path,'/analytics/ad-measurement');
    const headers=new Headers(init.headers);
    choices.push(headers.get('X-Ad-Choice')!);
    return new Response(null,{status:headers.get('X-Ad-Click')==='second-click'?400:204});
  });
  visit('first-click');
  await setAdAllowed(true);
  assert.equal(await adAllowed(),true);
  visit('second-click');
  await assert.rejects(setAdAllowed(true));
  assert.equal(await adAllowed(),true);
  await setAdAllowed(false);
  assert.equal(await adAllowed(),false);
  assert.deepEqual(choices,['allow','allow','withdraw']);
});

test('without Web Locks a late rejection cannot roll back another tab’s accepted click',async t=>{
  const visit=adBrowser(t);
  let started!:()=>void,release!:()=>void;
  const pending=new Promise<void>(resolve=>{started=resolve;});
  const delayed=new Promise<void>(resolve=>{release=resolve;});
  const choices:string[]=[];
  t.mock.method(globalThis,'fetch',async(path:string,init:RequestInit)=>{
    if(path==='/analytics/website-visit')return new Response(null,{status:204});
    assert.equal(path,'/analytics/ad-measurement');
    const headers=new Headers(init.headers);
    const choice=headers.get('X-Ad-Click')??headers.get('X-Ad-Choice')!;
    choices.push(choice);
    if(choice==='late-rejection'){
      started();
      await delayed;
      return new Response(null,{status:400});
    }
    return new Response(null,{status:204});
  });
  visit('late-rejection');
  const first=setAdAllowed(true);
  await pending;
  visit('accepted-click');
  await setAdAllowed(true);
  release();
  await assert.rejects(first);
  assert.equal(await adAllowed(),true);
  await setAdAllowed(false);
  assert.equal(await adAllowed(),false);
  assert.deepEqual(choices,['late-rejection','accepted-click','withdraw']);
  visit('late-rejection');
  await assert.rejects(setAdAllowed(true));
  assert.equal(await adAllowed(),false,'a rejected offer alone must leave no deadline');
});

test('outreach links keep public placement fields only, with the same header on early signup',async t=>{
  adBrowser(t);
  const query=new URLSearchParams({utm_source:'facebook',utm_medium:'social',
    utm_campaign:'community_match_promotion',facebook_group:'Games & café / 棋',utm_id:'dot-20270102-01'});
  const path='/community/tic-tac-toe/2';
  const placement=webPlacement(new URL(path+'?'+query+'&token=private&gclid=secret#invite=hidden',base),base,'');
  assert.ok(placement);
  assert.deepEqual(Object.fromEntries(new URLSearchParams(placement)),{path,...Object.fromEntries(query)});
  const api=new PortalApi(base);
  const sent:Headers[]=[];
  const fetcher:typeof fetch=async(_url,init)=>{
    sent.push(new Headers(init?.headers));
    return new Response(null,{status:204});
  };
  t.mock.method(globalThis,'fetch',fetcher);
  api.fetcher=fetcher;
  api.webVisitSource='facebook';
  api.webPlacement=placement;
  await recordWebsiteVisit('facebook',placement);
  await api.request('POST','/users',{display_name:'Guest'});
  await api.request('GET','/health');
  assert.deepEqual(sent.map(h=>h.get('X-Web-Placement')),[placement,placement,null]);
});

test('referral hosts are separate evidence when a directory strips tags',()=>{
  const landing=(path:string,from='')=>webPlacement(new URL(path,base),base,from);
  const game='/game/tic-tac-toe';
  assert.deepEqual(Object.fromEntries(new URLSearchParams(landing(game,'https://site.test/private?token=secret'))),
    {path:game,referrer_host:'site.test'});
  for(const from of ['https://www.buildplay.fun/','http://127.0.0.1/','https://me:password@example.test/',''])
    assert.equal(landing(game,from),undefined);
  const tags='?utm_source=reddit&utm_medium=social&utm_campaign=multiplayer_game_promotion&utm_content=r-games';
  assert.equal(new URLSearchParams(landing(game+tags)).get('utm_content'),'r-games');
  assert.equal(landing('/match/private'+tags),undefined);
  assert.equal(landing('https://other.test'+game+tags),undefined);
  assert.equal(landing('/auth/app-login'+tags),undefined);
});
