import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalStore} from '../src/core';
import {inAppDestination, matchCodeFromInput, matchInviteUrl, playerLink} from '../src/core/links';
import {rememberUrlAttribution, newAccountAttribution} from '../src/core/attribution';
import {notificationTarget} from '../src/core/notifications';
import {notificationData} from '../src/platform/notifications-shared';

const base='https://buildplay.fun';
test('match entry accepts typed codes and trusted match links only',()=>{
  assert.equal(matchCodeFromInput('  AbCd  ',base),'abcd');
  assert.equal(matchCodeFromInput('abcde',base),'abcde');
  for(const raw of ['/match/abcd','https://www.buildplay.fun/match/abcd/?lang=fr','buildplay://match/abcd'])
    assert.equal(matchCodeFromInput(raw,base),'abcd');
  for(const raw of ['','abc','ab12','abcd/ef','https://other.test/match/abcd','/user/abcd','/game/abcd','/portal#match=abcd'])
    assert.equal(matchCodeFromInput(raw,base),null,raw);
});

test('canonical invite URLs work for browser history, universal links and custom scheme events',()=>{
  for(const raw of [`${base}/match/abcd`,`${base}/match/abcd/`,'https://www.buildplay.fun/match/abcd','buildplay://match/abcd','buildplay:///match/abcd'])assert.deepEqual(playerLink(raw,base),{kind:'invite',id:'abcd'},raw);
  assert.equal(matchInviteUrl('abcd',base),`${base}/match/abcd`);
  assert.deepEqual(playerLink(`${base}/portal#match=match-id`,base),{kind:'match',id:'match-id'});
  assert.deepEqual(playerLink('https://www.buildplay.fun/portal/#game=tictactoe',base),{kind:'game',id:'tictactoe'});
  assert.deepEqual(playerLink(`${base}/static/portal.html#match=match-id`,'https://www.buildplay.fun'),{kind:'match',id:'match-id'});
  assert.equal(playerLink('https://www.buildplay.fun/portal#game=tictactoe','https://local.test'),null);
  assert.equal(playerLink('https://www.buildplay.fun:444/portal#game=tictactoe',base),null);
  for(const raw of [`${base}/match/ABCd`,`${base}/match/abcd/extra`,'https://other.test/match/abcd','https://user:password@buildplay.fun/match/abcd','javascript:alert(1)'])assert.equal(playerLink(raw,base),null,raw);
  assert.equal(matchInviteUrl('Abcd',base),null);
  assert.deepEqual(playerLink(`${base}/i/legacy-token`,base),{kind:'invite',id:'legacy-token'});
});

test('bare and retired Portal routes open games and explicit matches still resolve',()=>{
  for(const fragment of ['settings','invites','removed-screen'])assert.deepEqual(playerLink(`${base}/portal#${fragment}`,base),{kind:'screen',id:'games'},fragment);
  for(const screen of ['games','matches','local'])assert.deepEqual(playerLink(`${base}/portal#${screen}`,base),{kind:'screen',id:screen},screen);
  for(const raw of [base,`${base}/portal`,`${base}/portal#`,`${base}/portal?utm_source=saved`])assert.deepEqual(playerLink(raw,base),{kind:'screen',id:'games'},raw);
  for(const raw of [`${base}/admin#settings`,`${base}/match/ABCd#settings`,'https://other.test/portal#settings','https://user:password@buildplay.fun/portal#settings','javascript:alert(1)#settings'])assert.equal(playerLink(raw,base),null,raw);
  assert.deepEqual(playerLink(`${base}/portal?invite=abcd#settings`,base),{kind:'invite',id:'abcd'});
  assert.deepEqual(playerLink(`${base}/portal#match=match-id`,base),{kind:'match',id:'match-id'});
});

test('short invite attribution survives navigation and supports notification taps',async()=>{
  const values=new Map<string,string>(),storage={async getItem(key:string){return values.get(key)??null;},async setItem(key:string,value:string){values.set(key,value);},async removeItem(key:string){values.delete(key);}};
  await rememberUrlAttribution('https://www.buildplay.fun/match/abcd',base,[],storage);
  await rememberUrlAttribution(`${base}/portal#games`,base,[],storage);
  assert.deepEqual(await newAccountAttribution([],storage),{invite_token:'abcd'});
  assert.deepEqual(notificationTarget('/match/abcd',base),{kind:'invite',id:'abcd'});
  assert.equal(notificationData({url:'/match/abcd'},base,'viewer')?.url,`${base}/match/abcd`);
});

async function fixture(signedIn=false,savedAccount=false){
  const values:Record<string,string>={};
  const storage={getItem:(key:string)=>values[key]??null,setItem:(key:string,value:string)=>{values[key]=String(value);},removeItem:(key:string)=>{delete values[key];}};
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:storage});
  if(signedIn||savedAccount){values['game-platform.accounts.v1']=JSON.stringify([{id:'viewer',password:'synthetic-password',display_name:'Viewer'}]);values['game-platform.current-account.v1']=signedIn?'viewer':'visitor';}
  const original=globalThis.fetch,calls:{method:string;url:URL;headers:Record<string,string>;body:any}[]=[];
  let shareFailure=false;
  let invitationConflict:{code:string;detail:string}|null=null;
  let matchUnavailable=false;
  let usable=false;
  let hold:(()=>Promise<void>)|null=null,holdMatch:(()=>Promise<void>)|null=null,holdProfiles:(()=>Promise<void>)|null=null,holdAcceptance:(()=>Promise<void>)|null=null;
  const match={id:'invite-match',game_id:'bundled-tictactoe',game_version:1,owner_user_id:'host',status:'waiting_for_players',private:true,invite_code:'abcd',players:[{id:'host',user_id:'host',player_index:0,kind:'human'},{id:'opponent',user_id:'opponent',player_index:1,kind:'human'}],turn_of_player_indices:null,move_count:0,created_at:'2026-01-01T00:00:00Z'};
  globalThis.fetch=(async(input:string|URL|Request,init:RequestInit={})=>{
    const url=new URL(String(input)),method=init.method||'GET';calls.push({method,url,headers:(init.headers as Record<string,string>)||{},body:init.body?JSON.parse(init.body as string):undefined});if(shareFailure&&url.pathname.endsWith('/share'))throw new TypeError('Analytics offline');let response:any=[];
    if(url.pathname==='/storage/capabilities')response={pagination:true};
    else if(url.pathname==='/auth/config')response={};
    else if(url.pathname==='/i18n/locales')response={locales:[{code:'en',direction:'ltr'}]};
    else if(url.pathname.startsWith('/i18n/bundle/'))response={catalog:{messages:{}}};
    else if(url.pathname==='/invites/abcd'){if(hold&&!(init.headers as Record<string,string>)['X-User-Id'])await hold();response={match,usable,token:'abcd'};}
    else if(url.pathname==='/invites/abcd/accept'||url.pathname==='/matches/invite-match/invite-opponent'){
      await holdAcceptance?.();
      if(invitationConflict)return Response.json(invitationConflict,{status:409});
      response=match;
    }
    else if(url.pathname==='/matches/invite-match'){
      if(matchUnavailable)return Response.json({detail:'Temporarily unavailable'},{status:503});
      if(holdMatch&&!(init.headers as Record<string,string>)['X-User-Id'])await holdMatch();
      response=match;
    }
    else if(url.pathname==='/v2/matches/invite-match/history')response={items:[],initial_state:null,initial_turn_player_indices:null,total:0,next_start:null};
    else if(url.pathname==='/users'&&url.searchParams.has('ids'))await holdProfiles?.();
    else if(url.pathname==='/users/viewer')response={id:'viewer',display_name:'Viewer',token_balance:0};
    else if(url.pathname.startsWith('/v2/')||url.pathname==='/users/me/notifications')response={items:[],next_cursor:null};
    return new Response(JSON.stringify(response),{status:200});
  }) as typeof fetch;
  const store=new PortalStore();await store.bootstrap(base);
  return {store,match,calls,failShare:()=>{shareFailure=true;},failInvitation:(code='match_full',detail='the match is full')=>{invitationConflict={code,detail};},allowJoining:(fn?:()=>Promise<void>)=>{usable=true;holdAcceptance=fn??null;},holdMatch:(fn:()=>Promise<void>)=>{holdMatch=fn;},hold:(fn:()=>Promise<void>)=>{hold=fn;},holdProfiles:(fn:()=>Promise<void>)=>{holdProfiles=fn;},restore:()=>{globalThis.fetch=original;},
    failMatch:()=>{matchUnavailable=true;},
    restoreAdmission:()=>{invitationConflict=null;matchUnavailable=false;}};
}

test('opening a usable invitation while signed in loads only the accepted board', {timeout:3000}, async()=>{
  const f=await fixture(true);
  let release!:()=>void, entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  f.allowJoining(async()=>{entered();await gate;});
  try {
    const opening=f.store.actions.openInvite('abcd',{joinSignedIn:true});
    await started;
    assert.equal(f.store.getSnapshot().selectedMatch,null);
    f.match.status='ongoing';
    release();
    const result=await opening;
    assert.equal(result?.joined,true);
    assert.equal(f.store.getSnapshot().selectedMatch?.status,'ongoing');
  } finally {
    release();
    f.restore();
  }
});

test('reopening an invitation during acceptance opens the joined board with one POST', {timeout:3000}, async()=>{
  const f=await fixture(true);
  f.match.players=f.match.players.filter(player=>player.user_id==='host');
  let release!:()=>void, entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  f.allowJoining(async()=>{entered();await gate;});
  try {
    const first=f.store.actions.openInvite('abcd',{joinSignedIn:true});
    await started;
    const reopened=f.store.actions.openInvite('abcd',{joinSignedIn:true});
    // Let the second lookup reach acceptance while the POST is still held.
    await new Promise<void>(resolve=>setImmediate(resolve));
    assert.equal(f.calls.filter(call=>call.method==='GET'&&call.url.pathname==='/invites/abcd').length,2);
    f.match.status='ongoing';
    f.match.players.push({id:'viewer',user_id:'viewer',player_index:1,kind:'human'});
    release();
    assert.equal(await first,null);
    const result=await reopened;
    assert.equal(result?.joined,true);
    assert.equal(result?.match.id,f.match.id);
    const selected=f.store.getSnapshot().selectedMatch;
    assert.equal(selected?.status,'ongoing');
    assert.ok(selected?.players.some(player=>player.user_id==='viewer'));
    assert.equal(f.calls.filter(call=>call.method==='POST'&&call.url.pathname==='/invites/abcd/accept').length,1);
  } finally {
    release();
    f.restore();
  }
});

test('an invitation can open and be accepted while match profiles are loading', {timeout:3000},async()=>{
  const f=await fixture(true);
  let release!:()=>void, entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  f.holdProfiles(async()=>{entered();await gate;});
  try {
    const opening=f.store.actions.openInvite('abcd');
    await started;
    assert.equal((await opening)?.match.id,f.match.id);
    assert.equal((await f.store.actions.acceptInvite('abcd'))?.id,f.match.id);
    assert.ok(f.calls.some(call=>call.method==='POST'&&call.url.pathname==='/invites/abcd/accept'));
  } finally {
    release();
    f.restore();
  }
});

test('known invitation conflicts refresh the selected match and show the server explanation',async()=>{
  const f=await fixture(true);
  try {
    await f.store.actions.openInvite('abcd');
    f.failInvitation();
    f.match.status='ongoing';
    for(const action of [
      ()=>f.store.actions.acceptInvite('abcd'),
      ()=>f.store.actions.matchAction('join'),
      ()=>f.store.actions.matchAction('invite-opponent',{user_id:'opponent'}),
    ]){
      f.calls.length=0;
      await assert.rejects(action(),/the match is full/);
      assert.ok(f.calls.some(call=>call.method==='GET'&&call.url.pathname==='/matches/invite-match'));
      assert.equal(f.store.getSnapshot().selectedMatch?.status,'ongoing');
      assert.equal(f.store.getSnapshot().error,'the match is full');
    }
  } finally {f.restore();}
});

test('an unrecognized invite conflict keeps the preview available for retry',async()=>{
  const f=await fixture(true);
  f.allowJoining();
  f.failInvitation('unknown','concurrent update; reload and retry');
  f.failMatch();
  try {
    await assert.rejects(f.store.actions.openInvite('abcd',{joinSignedIn:true}),/Something went wrong/);
    assert.equal(f.store.getSnapshot().selectedMatch?.id,f.match.id);
    assert.equal(f.store.getSnapshot().error,'Something went wrong');
    assert.equal(f.calls.some(call=>call.url.pathname==='/matches/invite-match'),false);

    f.restoreAdmission();
    f.match.status='ongoing';
    assert.equal((await f.store.actions.acceptInvite('abcd'))?.status,'ongoing');
    assert.equal(f.store.getSnapshot().error,null);
  } finally {f.restore();}
});

test('legacy audience flags do not restrict visitor polling or history after opening an invite',async()=>{
  const f=await fixture();try{
    await f.store.actions.openInvite('abcd');assert.equal(f.store.getSnapshot().selectedMatch?.id,f.match.id);
    assert.equal(f.calls.some(call=>call.method==='POST'&&call.url.pathname.endsWith('/accept')),false);
    await f.store.actions.refreshMatch();await f.store.actions.loadHistory();
    for(const call of f.calls.filter(call=>call.url.pathname.startsWith('/matches/invite-match')||call.url.pathname.startsWith('/v2/matches/invite-match')))assert.equal(call.url.searchParams.has('invite'),false);
    assert.equal(f.calls.some(call=>call.url.pathname==='/users/me/invites'),false);
  }finally{f.restore();}
});

test('accepting a full invitation preserves its spectator result without a redundant detail reload',async()=>{
  const f=await fixture(true);try{
    await f.store.actions.openInvite('abcd');f.calls.length=0;
    const result=await f.store.actions.acceptInvite('abcd');
    assert.equal(result?.id,f.match.id);assert.equal(f.store.getSnapshot().selectedMatch?.players.length,2);
    assert.equal(f.store.getSnapshot().selectedMatch?.players.some(player=>player.user_id==='viewer'),false);
    assert.equal(f.calls.some(call=>call.url.pathname==='/matches/invite-match'),false);
  }finally{f.restore();}
});

test('an invite response arriving after navigation cannot reopen that match',async()=>{
  const f=await fixture();let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;}),started=new Promise<void>(resolve=>{entered=resolve;});
  try{
    f.hold(async()=>{entered();await gate;});const opening=f.store.actions.openInvite('abcd');await started;
    f.store.actions.clearGame();release();assert.equal(await opening,null);assert.equal(f.store.getSnapshot().selectedMatch,null);
  }finally{release();f.restore();}
});


test('opening a match or invitation marks navigation without marking its polling requests',async()=>{
  const f=await fixture();try{
    await f.store.actions.selectMatch('invite-match');
    const opened=f.calls.find(call=>call.url.pathname==='/matches/invite-match');assert.equal(opened?.headers['X-Link-Open'],'1');
    f.calls.length=0;await f.store.actions.refreshMatch();const polled=f.calls.find(call=>call.url.pathname==='/matches/invite-match');assert.equal(polled?.headers['X-Link-Open'],undefined);
    await f.store.actions.openInvite('abcd');assert.equal(f.calls.find(call=>call.url.pathname==='/invites/abcd')?.headers['X-Link-Open'],'1');
  }finally{f.restore();}
});


test('share analytics sends only the channel and stays silent if the connection fails',async()=>{
  const f=await fixture(true);try{
    await f.store.actions.recordInviteShare('invite-match','copy_code');
    const sent=f.calls.find(call=>call.url.pathname==='/matches/invite-match/share');assert.deepEqual(sent?.body,{channel:'copy_code'});assert.equal(sent?.headers['X-User-Id'],'viewer');assert.ok(sent?.headers['X-Visitor-Id']);
    f.failShare();await f.store.actions.recordInviteShare('invite-match','share_link');assert.equal(f.store.getSnapshot().error,null);
  }finally{f.restore();}
});


test('saved-account login authenticates the opened ordinary match without recording a second navigation',async()=>{
  const f=await fixture(false,true);try{
    await f.store.actions.rememberAttribution(`${base}/portal#match=invite-match`);await f.store.actions.selectMatch('invite-match');
    await f.store.actions.switchAccount('viewer');
    const reads=f.calls.filter(call=>call.method==='GET'&&call.url.pathname==='/matches/invite-match');
    assert.equal(reads.filter(call=>call.headers['X-Link-Open']==='1').length,1);
    assert.equal(reads.at(-1)?.headers['X-User-Id'],'viewer');assert.equal(reads.at(-1)?.headers['X-Link-Open'],'0');assert.equal(f.store.getSnapshot().selectedMatch?.id,'invite-match');
  }finally{f.restore();}
});


for(const kind of ['match','invite'] as const)test(`saved-account login completes the ${kind} handoff while its anonymous response is still pending`,async()=>{
  const f=await fixture(false,true);let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;}),started=new Promise<void>(resolve=>{entered=resolve;});
  try{
    await f.store.actions.rememberAttribution(kind==='match'?`${base}/portal#match=invite-match`:`${base}/match/abcd`);
    const hold=async()=>{entered();await gate;};if(kind==='match')f.holdMatch(hold);else f.hold(hold);
    const opening=(kind==='match'?f.store.actions.selectMatch('invite-match'):f.store.actions.openInvite('abcd')).catch(error=>error);
    await started;assert.equal(f.store.getSnapshot().selectedMatch,null);
    await f.store.actions.switchAccount('viewer');
    assert.equal(f.store.getSnapshot().selectedMatch?.id,'invite-match');assert.equal(f.store.getSnapshot().account?.id,'viewer');
    const authenticated=f.calls.filter(call=>call.headers['X-User-Id']==='viewer');
    if(kind==='match')assert.ok(authenticated.some(call=>call.url.pathname==='/matches/invite-match'&&call.headers['X-Link-Open']==='0'));
    else assert.equal(authenticated.filter(call=>call.method==='POST'&&call.url.pathname==='/invites/abcd/accept').length,1);
    assert.equal(f.calls.filter(call=>call.headers['X-Link-Open']==='1').length,1);
    release();await opening;
  }finally{release();f.restore();}
});

test('an explicit watch choice survives saved login without accepting the invitation',async()=>{
  const f=await fixture(false,true);try{
    await f.store.actions.rememberAttribution(`${base}/match/abcd`);await f.store.actions.openInvite('abcd');f.store.actions.watchInvite();await f.store.actions.switchAccount('viewer');
    assert.equal(f.store.getSnapshot().selectedMatch?.id,'invite-match');assert.equal(f.calls.some(call=>call.method==='POST'&&call.url.pathname.endsWith('/accept')),false);
    assert.equal(f.calls.filter(call=>call.url.pathname==='/invites/abcd').length,1);
    assert.equal(f.calls.filter(call=>call.headers['X-Link-Open']==='1').length,1);
  }finally{f.restore();}
});

test('overlapping App and core invitation accepts share one request',async()=>{
  const f=await fixture(true);try{await f.store.actions.openInvite('abcd');f.calls.length=0;const [one,two]=await Promise.all([f.store.actions.acceptInvite('abcd'),f.store.actions.acceptInvite('abcd')]);assert.equal(one?.id,two?.id);assert.equal(f.calls.filter(call=>call.method==='POST'&&call.url.pathname.endsWith('/accept')).length,1);}finally{f.restore();}
});

test('public links work on both domains and only pass a language to the reader',()=>{
  for(const host of [base,'https://www.buildplay.fun']){
    for(const id of ['/privacy','/delete-account','/terms','/support','/child-safety','/game-index']){
      assert.deepEqual(playerLink(host+id,base),{kind:'public',id});
      assert.deepEqual(inAppDestination(host+id+'/?lang=he&campaign=abc#chat=abc',base),{kind:'public',id,lang:'he'});
    }
    for(const id of ['/privacy','/delete-account']){
      assert.deepEqual(playerLink(host+'/static'+id+'.html?lang=invalid',base),{kind:'public',id});
    }
    assert.deepEqual(inAppDestination(host+'/portal#build',base),{kind:'screen',id:'build'});
    assert.deepEqual(inAppDestination(host+'/portal#calls',base),{kind:'screen',id:'calls'});
    assert.deepEqual(inAppDestination(host+'/portal#chat=abc',base),{kind:'chat',id:'abc'});
    assert.deepEqual(inAppDestination(host+'/invite/old-code',base),{kind:'invite',id:'old-code'});
  }
});

test('public documents and chat cannot invoke account handoffs or open arbitrary pages inside the player',()=>{
  for(const path of ['/support/private','/admin','/v2/games','/.well-known/assetlinks.json',
    '/auth/app-login#app-login=abc','/portal#app-login=abc','/portal#link-email=abc',
    '/portal#link-oauth=abc&ticket=example','/auth/oauth/apple/callback']){
    assert.equal(inAppDestination(base+path,base),null,path);
  }
  for(const url of ['https://buildplay.fun.example/privacy','https://user@buildplay.fun/support',
    'https://buildplay.fun:444/privacy','buildplay:///portal#build','javascript:alert(1)']){
    assert.equal(inAppDestination(url,base),null,url);
  }
});
