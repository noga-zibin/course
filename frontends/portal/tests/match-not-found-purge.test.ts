import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalStore,type LocalMatch,type Match} from '../src/core';
import {AccountRepository} from '../src/core/repository';

// The user's ruling: when the server says a match is not found, the local
// entry is a zombie — purge it and treat the delete/open as done instead of
// surfacing "match not found" / "failure to delete!" forever. Genuine
// failures (5xx, conflicts, stale bulk rows) keep the entry and the error.
const base='https://match-not-found.test';
const copy=<T>(value:T):T=>JSON.parse(JSON.stringify(value));

function localSynced(id:string):LocalMatch {
  return {id,game_id:'bundled-tictactoe',game_version:1,owner_user_id:'alice',match_kind:'computer',localMode:'computer',
    players:[{id:'human',player_index:0,kind:'human',user_id:'alice'},{id:'computer',player_index:1,kind:'computer',user_id:null}],
    state:{n:9},logicState:{n:9},initialState:{n:0},initialTurn:[0],practiceSeed:3,
    turn_of_player_indices:null,status:'over',move_count:9,moves:[{move_number:9,new_state:{n:9},next_turn_player_indices:null}],
    created_at:'2026-11-19T00:00:00Z',local_revision:10,cloud_revision:1,synced_local_revision:10,cloud_pending:false};
}
function cloudMatch(id:string,kind:'computer'|'multiplayer'='multiplayer'):Match {
  return {id,game_id:'bundled-tictactoe',game_version:1,owner_user_id:'alice',match_kind:kind,status:'over',
    players:kind==='computer'
      ?[{id:'human',user_id:'alice',kind:'human',player_index:0},{id:'computer',user_id:null,kind:'computer',player_index:1}]
      :[{id:'a',user_id:'alice',kind:'human',player_index:0},{id:'b',user_id:'bob',kind:'human',player_index:1}],
    state:{},turn_of_player_indices:null,move_count:9,created_at:'2026-01-01T00:00:00Z',updated_at:'2026-01-02T00:00:00Z'} as Match;
}

async function fixture() {
  const previousStorage=Object.getOwnPropertyDescriptor(globalThis,'localStorage'),previousFetch=globalThis.fetch;
  const saved:Record<string,any>={'game-platform.accounts.v1':JSON.stringify(['alice','bob'].map(id=>({id,password:'synthetic',display_name:id}))),'game-platform.current-account.v1':'alice'};
  Object.defineProperties(saved,{getItem:{value:(key:string)=>saved[key]??null},setItem:{value:(key:string,value:string)=>{saved[key]=String(value);}},removeItem:{value:(key:string)=>{delete saved[key];}}});
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:saved});
  // Server-side truth the test can change mid-flight: `registry` holds the
  // matches the server still has; losing one is what makes its id "gone".
  const registry=new Map<string,Match>(),gone=new Set<string>(),deleteStatus=new Map<string,number>(),bulkStale=new Set<string>(),calls:string[]=[];
  const leavePreviews=new Set<string>();
  const missingOnce=new Set<string>();
  const invites=new Map<string,Match>();
  const beforeRead=new Map<string,()=>Promise<void>>();
  globalThis.fetch=(async(input:string|URL|Request,init:RequestInit={})=>{
    const url=new URL(String(input)),method=init.method||'GET';calls.push(method+' '+url.pathname);
    let value:any=[],status=200;
    const detail=/^\/matches\/([^/]+)$/.exec(url.pathname),id=detail?decodeURIComponent(detail[1]):null;
    if(url.pathname==='/storage/capabilities')value={pagination:false};
    else if(url.pathname==='/auth/config')value={};
    else if(url.pathname==='/i18n/locales')value={locales:[{code:'en',direction:'ltr'}]};
    else if(url.pathname.startsWith('/i18n/bundle/'))value={catalog:{messages:{},direction:'ltr'},games:{}};
    else if(/^\/users\/[^/]+$/.test(url.pathname))value={id:url.pathname.split('/').at(-1),token_balance:0};
    else if(url.pathname.startsWith('/invites/')&&method==='GET'){
      const match=invites.get(url.pathname.split('/').at(-1)!);
      if(match)value={match,usable:match.status==='waiting_for_players'};else{status=404;value={detail:'invite not found'};}
    }
    else if(method==='POST'&&url.pathname.endsWith('/accept')&&url.pathname.startsWith('/invites/'))value=invites.get(url.pathname.split('/')[2]);
    else if(url.pathname==='/matches'&&method==='GET')value=[...registry.values()].filter(match=>!gone.has(match.id));
    else if(url.pathname==='/matches/bulk-remove'&&method==='POST'){
      const body=JSON.parse(String(init.body));
      value=body.matches.map((target:any)=>{
        if(gone.has(target.id)||bulkStale.has(target.id))return {id:target.id,removed:false,hide_permanently:false};
        registry.delete(target.id);return {id:target.id,removed:true,hide_permanently:true};
      });
    }
    else if(method==='POST'&&url.pathname.endsWith('/maybeLeave')){
      const matchId=url.pathname.split('/')[2];
      leavePreviews.add(matchId);
      value=registry.get(matchId);
    }
    else if(method==='POST'&&url.pathname.endsWith('/playerLeft')){
      const matchId=url.pathname.split('/')[2];
      if(leavePreviews.delete(matchId)){
        value={...registry.get(matchId)!,status:'over',turn_of_player_indices:null};
        registry.set(matchId,value);
      }
      else{status=409;value={detail:'preview it with maybeLeave first'};}
    }
    else if(id&&method==='GET'){
      await beforeRead.get(id)?.();
      const match=registry.get(id);if(match&&!gone.has(id)&&!missingOnce.delete(id))value=match;else{status=404;value={detail:'match not found'};}
    }
    else if(id&&method==='DELETE'){
      if(deleteStatus.has(id)){status=deleteStatus.get(id)!;value={detail:'server error'};}
      else if(gone.has(id)||!registry.has(id)){status=404;value={detail:'match not found'};}
      else{registry.delete(id);value=null;}
    }
    else if(url.pathname.startsWith('/matches/')){status=404;value={detail:'match not found'};}
    return new Response(JSON.stringify(value),{status});
  }) as typeof fetch;
  const repository=new AccountRepository(base);
  const store=new PortalStore(async()=>({}));
  return {saved,repository,store,calls,registry,gone,deleteStatus,bulkStale,missingOnce,invites,beforeRead,
    async bootstrap(){await store.bootstrap(base);},
    restore(){globalThis.fetch=previousFetch;if(previousStorage)Object.defineProperty(globalThis,'localStorage',previousStorage);else delete(globalThis as any).localStorage;}};
}

test('deleting a synced local match the server has lost purges the device copy instead of failing',async()=>{
  const f=await fixture();
  try{
    await f.repository.mutate('alice',data=>{data.local['gone-local']=localSynced('gone-local');});
    f.registry.set('gone-local',cloudMatch('gone-local','computer'));
    await f.bootstrap();
    assert.ok(f.store.getSnapshot().localMatches.some(match=>match.id==='gone-local'));
    f.gone.add('gone-local'); // server cleanup after startup
    await f.store.actions.deleteLocal('gone-local');
    assert.ok(f.calls.includes('DELETE /matches/gone-local'));
    const after=await f.repository.read('alice');
    assert.equal(after.local['gone-local'],undefined);
    assert.deepEqual(after.archivedMatches.find(entry=>entry.id==='gone-local'),{id:'gone-local'});
    assert.equal(f.store.getSnapshot().localMatches.some(match=>match.id==='gone-local'),false);
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-local'),false);
  }finally{f.restore();}
});

test('deleting a cloud-only single-player match the server has lost purges its list entry',async()=>{
  const f=await fixture();
  try{
    f.registry.set('gone-cloud',cloudMatch('gone-cloud','computer'));
    await f.bootstrap();
    assert.ok(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-cloud'));
    f.gone.add('gone-cloud');
    await f.store.actions.deleteLocal('gone-cloud');
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-cloud'),false);
    const after=await f.repository.read('alice');
    assert.equal((after.responses['/matches'] as Match[]).some(match=>match.id==='gone-cloud'),false);
  }finally{f.restore();}
});

test('a genuine delete failure keeps the synced local match and surfaces the error',async()=>{
  const f=await fixture();
  try{
    await f.repository.mutate('alice',data=>{data.local['kept-local']=localSynced('kept-local');});
    f.registry.set('kept-local',cloudMatch('kept-local','computer'));
    f.deleteStatus.set('kept-local',500);
    await f.bootstrap();
    await assert.rejects(f.store.actions.deleteLocal('kept-local'),/server error/);
    const after=await f.repository.read('alice');
    assert.deepEqual(after.local['kept-local'],localSynced('kept-local'));
    assert.ok(f.store.getSnapshot().localMatches.some(match=>match.id==='kept-local'));
  }finally{f.restore();}
});

test('opening a match the server has lost purges it and reports the removal instead of the raw 404',async()=>{
  const f=await fixture();
  try{
    f.registry.set('gone-open',cloudMatch('gone-open'));
    await f.bootstrap();
    assert.ok(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-open'));
    f.gone.add('gone-open');
    await assert.rejects(f.store.actions.selectMatch('gone-open'),/no longer exists, so it was removed from your list/);
    assert.equal(f.calls.filter(call=>call==='GET /matches/gone-open').length,2);
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-open'),false);
    assert.equal(f.store.getSnapshot().selectedMatch,null);
    assert.match(f.store.getSnapshot().missingMatchWarning?.message ?? '',/no longer exists/);
    const invited={...cloudMatch('invited'),status:'ongoing',turn_of_player_indices:[0]} as Match;
    f.invites.set('join-code',invited);
    await f.store.actions.openInvite('join-code');
    assert.equal(f.store.getSnapshot().selectedMatch?.id,invited.id);
    assert.equal(f.store.getSnapshot().missingMatchWarning,undefined);
  }finally{f.restore();}
});

for(const scenario of ['deleted open','superseded open','deleted refresh'] as const)test(`a delayed 404 from a ${scenario} cannot warn on an invite board`,async()=>{
  const f=await fixture();
  let releaseRead=()=>{};
  try{
    const old=cloudMatch('old-board','computer');
    const invited={...cloudMatch('invited-board'),status:'ongoing',turn_of_player_indices:[0]} as Match;
    f.registry.set(old.id,old);
    f.registry.set(invited.id,invited);
    f.invites.set('active-invite',invited);
    await f.bootstrap();
    assert.ok(f.store.getSnapshot().myMatches.some(match=>match.id===old.id));
    const refreshing=scenario==='deleted refresh',deleted=scenario!=='superseded open';
    if(refreshing)await f.store.actions.selectMatch(old.id);
    else f.missingOnce.add(old.id);
    const held=new Promise<void>(resolve=>{releaseRead=resolve;});
    const confirming=new Promise<void>(resolve=>{
      let reads=0;
      f.beforeRead.set(old.id,async()=>{if(++reads===(refreshing?1:2)){resolve();await held;}});
    });
    const opening=refreshing?f.store.actions.refreshMatch():f.store.actions.selectMatch(old.id);
    await confirming;
    if(deleted)await f.store.actions.deleteLocal(old.id);
    else f.gone.add(old.id);
    await f.store.actions.openInvite('active-invite');
    const assertInvite=()=>{
      const state=f.store.getSnapshot();
      assert.equal(state.selectedMatch?.id,invited.id);
      assert.deepEqual(state.selectedMatch?.turn_of_player_indices,[0]);
      assert.equal(state.game?.id,invited.game_id);
      assert.equal(state.error,null);
      assert.equal(state.missingMatchWarning,undefined);
    };
    assertInvite();
    releaseRead();
    await opening;
    assertInvite();
    if(deleted){
      assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id===old.id),false);
      const initialReads=f.calls.filter(call=>call===`GET /matches/${old.id}`).length;
      await f.store.actions.selectMatch(old.id,old);
      assertInvite();
      const restoredStore=new PortalStore(async()=>({}));
      await restoredStore.bootstrap(base);
      await restoredStore.actions.selectMatch(old.id);
      assert.equal(restoredStore.getSnapshot().missingMatchWarning,undefined);
      assert.equal(f.calls.filter(call=>call===`GET /matches/${old.id}`).length,initialReads);
    }
  }finally{releaseRead();f.restore();}
});

test('a denied open preserves a late Clubs turn and the current lobby invitation',async()=>{
  const f=await fixture();
  try{
    const lobby={...cloudMatch('mine'),owner_user_id:'bob',players:[{id:'b',user_id:'bob',kind:'human' as const,player_index:0}],
      invite_code:'abcd',status:'waiting_for_players',move_count:0,target_player_count:2};
    f.invites.set('abcd',lobby);
    await f.bootstrap();
    await f.store.actions.openInvite('abcd');
    const board={...cloudMatch('legacy'),club_match:true,status:'ongoing',turn_of_player_indices:[0]};
    const turn={requestId:'reserved',body:{move:{cell:2},expected_move_count:board.move_count},
      baseState:board.state,baseTurn:board.turn_of_player_indices};
    f.beforeRead.set(board.id,async()=>{
      f.beforeRead.delete(board.id);
      await f.repository.mutate('alice',data=>{
        data.responses['/matches/legacy']=board;
        data.queues.legacy=[turn];
      });
    });
    await assert.rejects(f.store.actions.selectMatch(board.id),/Sign in to Clubs/);
    const saved=await f.repository.read('alice');
    assert.deepEqual(saved.queues.legacy,[turn]);
    assert.deepEqual(saved.responses['/matches/legacy'],board);
    assert.equal(saved.archivedMatches.some(row=>row.id===board.id),false);
    assert.equal(f.store.getSnapshot().selectedMatch?.id,'mine');
    assert.equal(f.store.getSnapshot().missingMatchWarning,undefined);
    f.invites.set('abcd',{...lobby,status:'ongoing',turn_of_player_indices:[0],
      players:[...lobby.players,{id:'a',user_id:'alice',kind:'human',player_index:1}]});
    await f.store.actions.matchAction('join');
    assert.ok(f.calls.includes('POST /invites/abcd/accept'));
    assert.equal(f.store.getSnapshot().selectedMatch?.status,'ongoing');
  }finally{f.restore();}
});

test('a late Clubs denial during purge cannot report a sign-in error on a newer invite',async()=>{
  const f=await fixture();
  try{
    await f.bootstrap();
    f.invites.set('next',cloudMatch('newer'));
    const archive=f.store.archiveMatch.bind(f.store);
    f.store.archiveMatch=async(id,options)=>{
      // Navigation and another tab's save both win the race to the write lock.
      await f.store.actions.openInvite('next');
      await f.repository.mutate('alice',data=>{
        data.responses['/matches/legacy']={...cloudMatch('legacy'),club_match:true};
      });
      return archive(id,options);
    };
    await f.store.actions.selectMatch('legacy');
    const state=f.store.getSnapshot();
    assert.equal(state.selectedMatch?.id,'newer');
    assert.equal(state.error,null);
    assert.equal(state.missingMatchWarning,undefined);
    assert.equal((await f.repository.read('alice')).responses['/matches/legacy']?.club_match,true);
  }finally{f.restore();}
});

test('opening a match retries a transient 404 without removing the match',async()=>{
  const f=await fixture();
  try{
    f.registry.set('still-playing',{...cloudMatch('still-playing'),status:'ongoing',turn_of_player_indices:[0]});
    await f.bootstrap();
    f.missingOnce.add('still-playing');
    await f.store.actions.selectMatch('still-playing');
    assert.equal(f.calls.filter(call=>call==='GET /matches/still-playing').length,2);
    assert.equal(f.store.getSnapshot().selectedMatch?.id,'still-playing');
    assert.ok(f.store.getSnapshot().myMatches.some(match=>match.id==='still-playing'));
    const saved=await f.repository.read('alice');
    assert.equal(saved.archivedMatches.some(match=>match.id==='still-playing'),false);
  }finally{f.restore();}
});

test('an open private lobby disappears with a notice when the host cancels it',async()=>{
  const f=await fixture();
  try{
    const waiting={...cloudMatch('waiting'),status:'waiting_for_players' as const,move_count:0};
    f.registry.set(waiting.id,waiting);
    await f.bootstrap();
    await f.store.actions.selectMatch(waiting.id);
    assert.equal(f.store.getSnapshot().selectedMatch?.id,waiting.id);

    f.missingOnce.add(waiting.id);
    await f.store.actions.refreshMatch();
    assert.equal(f.store.getSnapshot().selectedMatch?.id,waiting.id);
    assert.equal(f.store.getSnapshot().missingMatchWarning,undefined);

    f.gone.add(waiting.id);
    await f.store.actions.refreshMatch();
    const state=f.store.getSnapshot();
    assert.equal(state.selectedMatch,null);
    assert.equal(state.myMatches.some(match=>match.id===waiting.id),false);
    assert.equal(state.missingMatchWarning?.id,waiting.id);
    assert.match(state.missingMatchWarning?.message??'',/no longer exists/);
  }finally{f.restore();}
});

test('an open private lobby retains the started board after refreshing',async()=>{
  const f=await fixture();
  try{
    const waiting={...cloudMatch('waiting'),status:'waiting_for_players' as const,move_count:0};
    f.registry.set(waiting.id,waiting);
    await f.bootstrap();
    await f.store.actions.selectMatch(waiting.id);
    assert.equal(f.store.getSnapshot().selectedMatch?.status,'waiting_for_players');

    const started={...waiting,status:'ongoing' as const,turn_of_player_indices:[0],updated_at:'2026-01-03T00:00:00Z'};
    f.registry.set(waiting.id,started);
    await f.store.actions.refreshMatch();

    assert.equal(f.store.getSnapshot().selectedMatch?.status,'ongoing');
    assert.deepEqual(f.store.getSnapshot().selectedMatch?.turn_of_player_indices,[0]);
    const saved=await f.repository.read('alice');
    assert.equal(saved.responses[`/matches/${waiting.id}`].status,'ongoing');
  }finally{f.restore();}
});

test('leaving a finished match the server has lost purges it instead of failing',async()=>{
  const f=await fixture();
  try{
    f.registry.set('gone-leave',cloudMatch('gone-leave'));
    await f.bootstrap();
    f.gone.add('gone-leave');
    await f.store.actions.leaveMatch('gone-leave');
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-leave'),false);
  }finally{f.restore();}
});

test('a bulk delete counts a server-lost match as deleted, not as a failure',async()=>{
  const f=await fixture();
  try{
    f.registry.set('gone-bulk',cloudMatch('gone-bulk'));
    await f.bootstrap();
    const target=copy(f.store.getSnapshot().myMatches.find(match=>match.id==='gone-bulk')!);
    f.gone.add('gone-bulk'); // bulk-remove now reports removed:false for it, like the real endpoint
    await f.store.actions.deleteSelectedMatches([{match:target,local:false}]);
    const deletion=f.store.getSnapshot().matchDeletion;
    assert.equal(deletion?.deleted,1);assert.equal(deletion?.failures,0);assert.equal(deletion?.running,false);
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id==='gone-bulk'),false);
  }finally{f.restore();}
});

test('a bulk delete still fails a match that exists but could not be removed',async()=>{
  const f=await fixture();
  try{
    f.registry.set('stale-bulk',cloudMatch('stale-bulk'));
    await f.bootstrap();
    const target=copy(f.store.getSnapshot().myMatches.find(match=>match.id==='stale-bulk')!);
    f.bulkStale.add('stale-bulk'); // bulk-remove refuses (stale), but the match itself is still there
    await f.store.actions.deleteSelectedMatches([{match:target,local:false}]);
    const deletion=f.store.getSnapshot().matchDeletion;
    assert.equal(deletion?.deleted,0);assert.equal(deletion?.failures,1);
    assert.ok(f.store.getSnapshot().myMatches.some(match=>match.id==='stale-bulk'));
  }finally{f.restore();}
});

test('bulk removal previews a free ongoing match and leaves a staked match for individual review',async()=>{
  const f=await fixture();
  try{
    const free={...cloudMatch('free'),status:'ongoing',token_pot:0};
    const paid={...cloudMatch('paid'),status:'ongoing',token_pot:10};
    f.registry.set(free.id,free);
    f.registry.set(paid.id,paid);
    await f.bootstrap();
    await f.store.actions.deleteSelectedMatches([free,paid].map(match=>({match,local:false})));
    assert.deepEqual(f.calls.filter(call=>/^POST \/matches\/(free|paid)\//.test(call)),[
      'POST /matches/free/maybeLeave','POST /matches/free/playerLeft',
    ]);
    assert.ok(f.calls.indexOf('DELETE /matches/free')>f.calls.indexOf('POST /matches/free/playerLeft'));
    assert.equal(f.store.getSnapshot().myMatches.some(match=>match.id===free.id),false);
    assert.equal(f.store.getSnapshot().matchDeletion?.deleted,1);
    assert.equal(f.store.getSnapshot().matchDeletion?.failures,1);
    assert.ok(f.registry.has(paid.id));
  }finally{f.restore();}
});
