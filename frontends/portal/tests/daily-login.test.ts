import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalStore} from '../src/core';
import {AccountRepository} from '../src/core/repository';
import type {Account} from '../src/core/types';

const today='2026-11-20',tomorrow='2026-11-21';
function account(id:string,verified=true):Account{return {id,password:`${id}-synthetic-secret`,display_name:id,linked:verified?[{kind:'email'}]:[],is_verified:verified,token_balance:10,free_tokens_granted:verified?10:0,last_token_grant_day:'2026-11-03'};}
function fixture(accounts:Account[],onClaim?:(id:string,profile:any)=>Promise<any>){
  const values:Record<string,string>={};
  Object.defineProperties(values,{getItem:{value:(key:string)=>values[key]??null},setItem:{value:(key:string,value:string)=>{values[key]=String(value);}},removeItem:{value:(key:string)=>{delete values[key];}}});
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:values});
  values['game-platform.accounts.v1']=JSON.stringify(accounts);values['game-platform.current-account.v1']=accounts[0].id;
  const profiles=Object.fromEntries(accounts.map(item=>[item.id,{id:item.id,display_name:item.display_name,token_balance:item.token_balance??0,free_tokens_granted:item.free_tokens_granted??0,last_token_grant_day:item.last_token_grant_day,is_verified:item.is_verified}]));
  const claims:string[]=[],original=globalThis.fetch;
  let onProfileRead:(()=>Promise<void>)|undefined;
  globalThis.fetch=(async(input:RequestInfo|URL,init:RequestInit={})=>{
    const url=new URL(String(input)),id=(init.headers as Record<string,string>)?.['X-User-Id'];let value:any=[];
    if(url.pathname==='/auth/daily-login'){
      claims.push(id);value=onClaim?await onClaim(id,profiles[id]):{...profiles[id],token_balance:profiles[id].token_balance+10,free_tokens_granted:profiles[id].free_tokens_granted+10,last_token_grant_day:new Date().toISOString().slice(0,10)};profiles[id]=value;
    }else if(url.pathname==='/i18n/locales')value={locales:[{code:'en',direction:'ltr'}]};
    else if(url.pathname.startsWith('/i18n/bundle/'))value={catalog:{messages:{}}};
    else if(url.pathname==='/storage/capabilities')value={pagination:false};
    else if(url.pathname==='/auth/config')value={};
    else if(url.pathname==='/users/me/notifications')value={items:[],next_cursor:null,unread_count:0};
    else if(url.pathname===`/users/${id}`){
      if(init.method==='PATCH')Object.assign(profiles[id],JSON.parse(String(init.body)));
      value={...profiles[id]};
      if(init.method==='GET')await onProfileRead?.();
    }
    else if(url.pathname==='/matches/m')value={id:'m',game_id:'bundled-tictactoe',game_version:1,status:'ongoing',state:{board:[]},players:[],turn_of_player_indices:[0],move_count:0};
    return new Response(JSON.stringify(value),{status:200,headers:url.pathname==='/auth/daily-login'
      ? {'X-BuildPlay-Tokens-Credited':id==='alice'?'10':'5'} : undefined});
  }) as typeof fetch;
  return {store:new PortalStore(),profiles,claims,delayProfileRead:(fn:typeof onProfileRead)=>{onProfileRead=fn;},restore:()=>{globalThis.fetch=original;}};
}

test('retained verified sessions claim once per visit day, including nonconsecutive days',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});const f=fixture([account('alice')]);
  try{
    await f.store.bootstrap('https://local.test');assert.deepEqual(f.claims,['alice']);assert.equal(f.store.getSnapshot().profile.token_balance,20);
    await f.store.actions.refresh();await f.store.actions.refresh();assert.deepEqual(f.claims,['alice']);
    t.mock.timers.setTime(Date.parse('2026-11-25T12:00:00Z'));await f.store.actions.refresh();
    assert.deepEqual(f.claims,['alice','alice']);assert.equal(f.store.getSnapshot().profile.token_balance,30);assert.equal(f.store.getSnapshot().account!.last_token_grant_day,'2026-11-25');
  }finally{f.restore();}
});

for(const refresh of ['refresh','refreshMatch'] as const)test(`a late profile poll preserves the daily credit and current profile during ${refresh}`,async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  const f=fixture([{...account('alice'),last_token_grant_day:today}]);
  let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  try{
    await f.store.bootstrap('https://local.test');
    if(refresh==='refreshMatch')await f.store.actions.selectMatch('m');
    // Both the poll and the claim see a profile updated on another device.
    Object.assign(f.profiles.alice,{id:'primary',display_name:'New name',picture_url:'/new.png'});
    const store=f.store as any,cache=store.cache.bind(store);
    store.cache=async(path:string,value:any)=>{
      const saved=await cache(path,value);
      if(path==='/users/alice'){
        store.cache=cache;
        entered();
        await gate;
      }
      return saved;
    };
    const poll=f.store.actions.refreshProfile();
    await started;
    t.mock.timers.setTime(Date.parse(`${tomorrow}T12:00:00Z`));
    await f.store.actions[refresh]();
    assert.deepEqual(f.claims,['alice']);
    release();
    await poll;
    assert.equal(f.store.getSnapshot().profile.token_balance,20);
    assert.equal(f.store.getSnapshot().profile.last_token_grant_day,tomorrow);
    assert.equal(f.store.getSnapshot().profile.display_name,'New name');
    assert.equal(f.store.getSnapshot().account?.canonical_user_id,'primary');
    assert.equal(f.store.getSnapshot().account?.picture_url,'/new.png');
    const saved=await new AccountRepository('https://local.test').read('alice');
    assert.equal(saved.responses['/users/alice'].token_balance,20);
    assert.equal(saved.responses['/users/alice'].display_name,'New name');
  }finally{release();f.restore();}
});

for(const survivor of ['poll','claim'])test(`daily login keeps the merged identity and wallet from the ${survivor}`,async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  const merged={id:'primary',replaced_user_ids:['alice'],display_name:'Primary',picture_url:'/primary.png',theme:'fun',
    token_balance:50,free_tokens_granted:40,last_token_grant_day:tomorrow,is_verified:true};
  const f=fixture([{...account('alice'),last_token_grant_day:today}],async(_id,profile)=>{
    const response=survivor==='claim'?merged:{...profile,token_balance:20,free_tokens_granted:20,last_token_grant_day:tomorrow};
    entered();
    await gate;
    return response;
  });
  try{
    await f.store.bootstrap('https://local.test');
    t.mock.timers.setTime(Date.parse(`${tomorrow}T12:00:00Z`));
    const refresh=f.store.actions.refresh();
    await started;
    if(survivor==='poll')Object.assign(f.profiles.alice,merged);
    await f.store.actions.refreshProfile();
    release();
    await refresh;
    const checkMerged=async(store:PortalStore,expected:typeof merged)=>{
      const state=store.getSnapshot(),saved=await new AccountRepository('https://local.test').read('alice');
      const logins=[state.account,state.accounts.find(item=>item.id==='alice')];
      for(const login of logins){
        assert.equal(login?.id,'alice');
        assert.equal(login?.canonical_user_id,'primary');
        assert.equal(login?.password,account('alice').password);
      }
      const cached=saved.responses['/users/alice'];
      assert.equal(state.profile.id,'primary');
      assert.equal(cached.id,'primary');
      for(const item of [...logins,state.profile,cached]){
        assert.equal(item.display_name,expected.display_name);
        assert.equal(item.picture_url,expected.picture_url);
        assert.equal(item.theme,expected.theme);
        assert.equal(item.token_balance,expected.token_balance);
        assert.equal(item.free_tokens_granted,expected.free_tokens_granted);
        assert.equal(item.last_token_grant_day,tomorrow);
      }
    };
    await checkMerged(f.store,merged);
    const offline=new PortalStore();
    await offline.bootstrap('https://local.test',true);
    await checkMerged(offline,merged);
    // A same-day poll can have newer survivor details than the cached claim.
    const latest={...merged,display_name:'Updated',picture_url:'/updated.png',theme:'',token_balance:45};
    Object.assign(f.profiles.alice,latest);
    const online=new PortalStore();
    await online.bootstrap('https://local.test');
    await checkMerged(online,latest);
    assert.deepEqual(f.claims,['alice']);
  }finally{release();f.restore();}
});

for(const delay of ['response','publication'])test(`a delayed notification poll ${delay} cannot undo a same-day merged login refresh`,async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  const alias=account('alice'),f=fixture([alias]);
  const merged={id:'primary',replaced_user_ids:['alice'],display_name:'Primary',picture_url:'/primary.png',theme:'fun',
    token_balance:50,free_tokens_granted:40,last_token_grant_day:today,is_verified:true};
  Object.assign(f.profiles.alice,merged);
  let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  try{
    await f.store.bootstrap('https://local.test');
    if(delay==='response'){
      f.delayProfileRead(async()=>{entered();await gate;});
    }else{
      const store=f.store as any,cache=store.cache.bind(store);
      store.cache=async(path:string,value:any)=>{
        const saved=await cache(path,value);
        if(path==='/users/alice'){
          store.cache=cache;
          entered();
          await gate;
        }
        return saved;
      };
    }
    const background=f.store.actions.refreshNotifications();
    await started;
    f.delayProfileRead(undefined);
    const latest={...merged,display_name:'Updated',picture_url:'/new.png',theme:'',token_balance:45};
    Object.assign(f.profiles.alice,latest);
    await f.store.actions.refreshProfile();
    assert.deepEqual(f.store.getSnapshot().profile,latest);
    release();
    await background;
    const state=f.store.getSnapshot(),saved=await new AccountRepository('https://local.test').read('alice');
    for(const login of [state.account,state.accounts.find(item=>item.id===alias.id)]){
      assert.equal(login?.id,alias.id);
      assert.equal(login?.password,alias.password);
      assert.equal(login?.canonical_user_id,latest.id);
      assert.equal(login?.display_name,latest.display_name);
      assert.equal(login?.picture_url,latest.picture_url);
      assert.equal(login?.theme,latest.theme);
      assert.equal(login?.token_balance,latest.token_balance);
      assert.equal(login?.free_tokens_granted,latest.free_tokens_granted);
      assert.equal(login?.last_token_grant_day,today);
    }
    assert.deepEqual(state.profile,latest);
    assert.deepEqual(saved.responses['/users/alice'],latest);
    assert.deepEqual(f.claims,[]);
  }finally{release();f.restore();}
});

for(const change of ['unchanged poll','confirmed edit'] as const)test(`a delayed daily credit keeps the latest profile after a concurrent ${change}`,async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const started=new Promise<void>(resolve=>{entered=resolve;});
  const f=fixture([{...account('alice'),last_token_grant_day:today}],async(_id,profile)=>{
    const granted={...profile,display_name:'Remote',picture_url:'/remote.png',theme:'fun',
      token_balance:20,free_tokens_granted:20,last_token_grant_day:tomorrow};
    entered();
    await gate;
    return granted;
  });
  try{
    await f.store.bootstrap('https://local.test');
    t.mock.timers.setTime(Date.parse(`${tomorrow}T12:00:00Z`));
    const refresh=f.store.actions.refresh();
    await started;
    if(change==='confirmed edit'){
      await f.store.actions.updateProfile({display_name:'Edited',picture_url:'/edited.png',theme:''});
    }else{
      // The poll still has the pre-claim snapshot from before the remote edit.
      const before=f.store.getSnapshot().profile;
      await f.store.actions.refreshProfile();
      assert.deepEqual(f.store.getSnapshot().profile,before);
    }
    release();
    await refresh;
    const saved=await new AccountRepository('https://local.test').read('alice');
    const picture=change==='confirmed edit'?'/edited.png':'/remote.png';
    const state=f.store.getSnapshot();
    const logins=[state.account,state.accounts.find(item=>item.id==='alice')];
    for(const login of logins)assert.equal(login?.canonical_user_id,'alice');
    for(const profile of [...logins,state.profile,saved.responses['/users/alice']]){
      assert.equal(profile.id,'alice');
      assert.equal(profile.display_name,change==='confirmed edit'?'Edited':'Remote');
      assert.equal(profile.picture_url,picture);
      assert.equal(profile.theme,change==='confirmed edit'?'':'fun');
      assert.equal(profile.token_balance,20);
      assert.equal(profile.free_tokens_granted,20);
      assert.equal(profile.last_token_grant_day,tomorrow);
    }
  }finally{release();f.restore();}
});

test('guests, offline launches, already claimed days and lifetime cap skip daily claims',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  for(const [saved,localOnly]of [[account('guest',false),false],[account('offline'),true],[{...account('claimed'),last_token_grant_day:today},false],[{...account('capped'),free_tokens_granted:100},false]] as const){
    const f=fixture([saved]);try{await f.store.bootstrap('https://local.test',localOnly);await f.store.actions.refresh();assert.deepEqual(f.claims,[],saved.id);}finally{f.restore();}
  }
});

test('older saved credentials use the own profile to establish verified eligibility',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});
  const f=fixture([{...account('legacy'),linked:undefined,is_verified:undefined}]);f.profiles.legacy.is_verified=true;
  try{await f.store.bootstrap('https://local.test');assert.deepEqual(f.claims,['legacy']);assert.equal(f.store.getSnapshot().profile.token_balance,20);}finally{f.restore();}
});

test('failed daily claims retry later without blocking the portal or every poll',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});let attempts=0;
  const f=fixture([account('alice')],async(_id,profile)=>{if(++attempts===1)throw new TypeError('Temporary network failure');return {...profile,token_balance:20,free_tokens_granted:20,last_token_grant_day:today};});
  try{
    await f.store.bootstrap('https://local.test');assert.equal(f.store.getSnapshot().ready,true);assert.equal(f.store.getSnapshot().error,null);
    await f.store.actions.refresh();assert.equal(attempts,1);t.mock.timers.tick(60001);await f.store.actions.refresh();assert.equal(attempts,2);assert.equal(f.store.getSnapshot().profile.token_balance,20);
  }finally{f.restore();}
});

test('simultaneous match and page polls share one daily claim across midnight',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});let release!:()=>void,started!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;}),begin=new Promise<void>(resolve=>{started=resolve;});
  const f=fixture([{...account('alice'),last_token_grant_day:today}],async(_id,profile)=>{started();await held;return {...profile,token_balance:20,free_tokens_granted:20,last_token_grant_day:tomorrow};});
  try{
    await f.store.bootstrap('https://local.test');await f.store.actions.selectMatch('m');t.mock.timers.setTime(Date.parse(`${tomorrow}T00:00:01Z`));
    const page=f.store.actions.refresh(),match=f.store.actions.refreshMatch();await begin;assert.deepEqual(f.claims,['alice']);release();await Promise.all([page,match]);assert.equal(f.store.getSnapshot().profile.token_balance,20);
  }finally{release();f.restore();}
});

test('a delayed reward claim cannot overwrite the next account wallet',async t=>{
  t.mock.timers.enable({apis:['Date'],now:Date.parse(`${today}T12:00:00Z`)});let release!:()=>void,started!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;}),begin=new Promise<void>(resolve=>{started=resolve;});
  const f=fixture(['alice','bob'].map(id=>({...account(id),last_token_grant_day:today})),async(id,profile)=>{if(id==='alice'){started();await held;}return {...profile,token_balance:id==='alice'?99:20,free_tokens_granted:20,last_token_grant_day:tomorrow};});
  try{
    await f.store.bootstrap('https://local.test');t.mock.timers.setTime(Date.parse(`${tomorrow}T00:00:01Z`));const old=assert.rejects(f.store.actions.refresh(),/Account changed/);await begin;
    await f.store.actions.switchAccount('bob');release();await old;assert.equal(f.store.getSnapshot().account!.id,'bob');assert.equal(f.store.getSnapshot().profile.token_balance,20);assert.deepEqual(f.claims,['alice','bob']);
    assert.deepEqual(f.store.getSnapshot().tokenRewards?.map(item=>item.amount),[5]);
  }finally{release();f.restore();}
});
