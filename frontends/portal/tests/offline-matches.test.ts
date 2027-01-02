import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalStore} from '../src/core';
import {PortalApi} from '../src/core/api';
import {LiveChannel} from '../src/core/live';
import {NotificationHistory} from '../src/core/notifications';
import {VERSION} from '../src/core/refresh-versions';
import {AccountRepository} from '../src/core/repository';
import type {Account, Game, LocalMatch, Match} from '../src/core/types';
import {matchGameName} from '../src/ui/match-game';
import {setLocale} from '../src/platform/i18n';

const base = 'https://offline-matches.test';
const account = (id: string): Account => ({id, password: `${id}-synthetic-secret`, display_name: id, is_verified: false});
const game = (id: string, version = 7): Game => ({id, version, name: id === 'sample-board' ? 'Sample Board' : `Game ${id}`,
  description: 'Synthetic offline game', allowed_player_counts: [2], all_state_public: true,
  server_code: 'const game={applyMove(s){return {state:s,turn:null};}};',
  declarative_ui: {format: 'buildplay-ui', version: 1, ui_code: 'const gameUI={reduce(){return {scene:{}};}};'}});
const match = (id: string, status = 'ongoing', ownTurn = true, owner = 'alice'): Match => ({id, game_id: id === 'mine' ? 'sample-board' : `game-${id}`, game_version: 7,
  owner_user_id: owner, status, players: [{id: `${owner}-seat`, player_index: 0, kind: 'human', user_id: owner},
    {id: 'opponent-seat', player_index: 1, kind: 'human', user_id: 'opponent'}],
  turn_of_player_indices: status === 'ongoing' ? [ownTurn ? 0 : 1] : null, move_count: id === 'mine' ? 2 : 0,
  created_at: '2026-11-01T00:00:00Z', state: {board: [-1, 0, -1], turn: ownTurn ? 0 : 1}});
const summary = ({state: _state, ...value}: Match) => value;
type RequestRecord = {url: URL; accountId: string | undefined; method: string; version?:string};
type FixtureOptions = {
  accounts?: Account[];
  matches: Record<string, Match[]>;
  page?: (url: URL, accountId: string) => {items: unknown[]; next_cursor: string | null} | undefined;
  respond?: (request: RequestRecord) => Promise<unknown> | unknown;
};

function fixture(options: FixtureOptions) {
  const accounts = options.accounts || [account('alice')], values: Record<string, string> = {};
  Object.defineProperties(values, {getItem: {value: (key: string) => values[key] ?? null},
    setItem: {value: (key: string, value: string) => {values[key] = String(value);}},
    removeItem: {value: (key: string) => {delete values[key];}}});
  const previousStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  const originalFetch = globalThis.fetch, network = {onLine: true};
  Object.defineProperty(globalThis, 'localStorage', {configurable: true, value: values});
  Object.defineProperty(globalThis, 'navigator', {configurable: true, value: network});
  values['game-platform.accounts.v1'] = JSON.stringify(accounts);
  values['game-platform.current-account.v1'] = accounts[0].id;
  const requests: RequestRecord[] = [];
  globalThis.fetch = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    assert.equal(network.onLine, true, 'offline restoration must use saved data without fetch');
    const url = new URL(String(input)), accountId = (init.headers as Record<string, string>)?.['X-User-Id'];
    const request = {url, accountId, method: init.method || 'GET', version:new Headers(init.headers).get(VERSION)??undefined}; requests.push(request);
    let value = await options.respond?.(request);
    const ownMatches = options.matches[accountId || ''] || [];
    if (value === undefined) {
      if (url.pathname === '/storage/capabilities') value = {pagination: true};
      else if (url.pathname === '/i18n/locales') value = {locales: [{code: 'en', direction: 'ltr'}]};
      else if (url.pathname.startsWith('/i18n/bundle/')) value = {catalog: {messages: {}}};
      else if (url.pathname === '/auth/config') value = {};
      else if (url.pathname === '/users/me/notifications') value = {items: [], next_cursor: null, unread_count: 0};
      else if (url.pathname === '/v2/matches') {
        value = options.page?.(url, accountId || '') || {items: ownMatches.filter(item => !url.searchParams.has('status') || item.status === url.searchParams.get('status')).map(summary), next_cursor: null};
      } else if (url.pathname === '/v2/games') value = {items: [game('unrelated-catalog')], next_cursor: 'more-catalog'};
      else if (url.pathname === '/v2/users/me/saved-games') value = {items: [], next_cursor: null};
      else if (/^\/matches\/[^/]+$/.test(url.pathname)) value = ownMatches.find(item => item.id === decodeURIComponent(url.pathname.slice('/matches/'.length)));
      else if (/^\/games\/[^/]+\/versions\/\d+$/.test(url.pathname)) {
        const parts = url.pathname.split('/'); value = game(decodeURIComponent(parts[2]), Number(parts[4]));
      } else if (url.pathname.endsWith('/history')) value = {items: [{move_number: 1, player_index: 1, new_state: {board: [-1, -1, -1]}},
        {move_number: 2, player_index: 0, new_state: {board: [-1, 0, -1]}}], total: 2, next_start: null};
      else if (url.pathname === '/users') value = (url.searchParams.get('ids') || '').split(',').filter(Boolean).map(id => ({id, display_name: `Player ${id}`, is_verified: false}));
      else if (url.pathname === `/users/${accountId}`) value = {id: accountId, display_name: accountId, is_verified: false};
      else value = [];
    }
    return value instanceof Response ? value : new Response(JSON.stringify(value), {status: 200});
  }) as typeof fetch;
  return {store: new PortalStore(), values, requests, network, repo: new AccountRepository(base), restore() {
    globalThis.fetch = originalFetch;
    if (previousStorage) Object.defineProperty(globalThis, 'localStorage', previousStorage); else Reflect.deleteProperty(globalThis, 'localStorage');
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator); else Reflect.deleteProperty(globalThis, 'navigator');
  }};
}

const downloaded = (store: PortalStore) => (store as any).offlineDownloadPromise as Promise<void> | null;

const played = (game_id: string, matches: number) => ({game_id, matches, losses: matches, draws: 0, wins: 0});

test('Scout skips credited games and unavailable turns and resumes a qualifying match on the next page', async () => {
  const credited = match('credited'), ready = match('ready');
  const first = [credited, match('their-turn', 'ongoing', false),
    {...match('practice'), match_kind: 'pass_and_play' as const},
    {...match('vacant'), players: [ready.players[0], {...ready.players[1], vacant: true, user_id: null}]}];
  const f = fixture({matches: {alice: [...first, ready]}, respond: ({url}) => {
    if (url.pathname === '/storage/capabilities') return {pagination: true, messenger_delta: true, match_rows: true};
    if (url.pathname === '/messenger/match-changes') return {latest: 10};
    if (url.pathname === '/v2/match-rows') return {'your-turn': url.searchParams.get('cursor') === 'more'
      ? {items: [summary(ready)], next_cursor: null} : {items: first.map(summary), next_cursor: 'more'}};
  }});
  try {
    await f.store.bootstrap(base);
    const resumed = await f.store.actions.playAchievement({id:'three-games', category:'games'},
      {user_id:'alice', played_games:[played(credited.game_id, 10), played('other', 1)]});
    assert.equal(resumed?.id, ready.id);
    assert.equal(f.store.getSnapshot().selectedMatch?.id, ready.id);
    assert.ok(!f.requests.some(item => item.url.pathname === '/matches/random-opponent'));
  } finally { f.restore(); }
});

test('Almost there starts free matchmaking for the most played eligible game', async () => {
  const f = fixture({matches: {alice: []}, respond: ({url}) => {
    if (url.pathname === '/games/private') return {...game('private'), supported_match_kinds:['computer']};
    if (url.pathname === '/games/frequent') return {...game('frequent'), allowed_player_counts:[3,1,2]};
  }});
  try {
    await f.store.bootstrap(base);
    const started = match('new');
    f.store.matchRandomOpponent = async (id, players) => {
      assert.equal(id, 'frequent');
      assert.equal(players, 2);
      return started;
    };
    const selected = await f.store.actions.playAchievement({id:'first-win', category:'wins'},
      {user_id:'alice', played_games:[played('once', 1), played('private', 15), played('frequent', 9)]});
    assert.equal(selected?.id, started.id);
  } finally { f.restore(); }
});

test('Almost there skips withdrawn and solo-only recent games and uses the current seat count', async () => {
  const f = fixture({matches: {alice: []}, respond: ({url}) => {
    if (url.pathname === '/users/me/recent-games') return [game('gone'), game('solo'), game('available')];
    if (url.pathname === '/games/gone') return new Response('{}', {status: 404});
    if (url.pathname === '/games/solo') return {...game('solo', 8), supported_match_kinds: ['computer']};
    if (url.pathname === '/games/available') return {...game('available', 8), allowed_player_counts: [3]};
  }});
  try {
    await f.store.bootstrap(base);
    const started = {...match('new'), game_id: 'available', game_version: 8};
    f.store.matchRandomOpponent = async (id, players) => {
      assert.deepEqual([id, players], ['available', 3]);
      return started;
    };
    const selected = await f.store.actions.playAchievement({id:'first-match', category:'matches'},
      {user_id:'alice', played_games:[]});
    assert.equal(selected?.id, started.id);
  } finally { f.restore(); }
});

for (const path of ['/v2/users/me/recent-games', '/v2/games/popular']) {
  test(`Almost there rechecks a formerly solo-only game from ${path}`, async () => {
    const solo = {...game('updated'), allowed_player_counts: [1], supported_match_kinds: ['pass_and_play']};
    const f = fixture({matches: {alice: []}, respond: ({url}) => {
      if (url.pathname === '/storage/capabilities') return {pagination: true, game_carousels: true};
      if (url.pathname === '/v2/users/me/recent-games' || url.pathname === '/v2/games/popular')
        return {items: url.pathname === path ? [solo] : [], next_cursor: null};
      if (url.pathname === '/games/updated')
        return {...game('updated', 8), allowed_player_counts: [1, 3], supported_match_kinds: ['pass_and_play', 'multiplayer']};
    }});
    try {
      await f.store.bootstrap(base);
      f.store.matchRandomOpponent = async (id, players) => {
        assert.deepEqual([id, players], ['updated', 3]);
        return {...match('new'), game_id: id, game_version: 8};
      };
      const selected = await f.store.actions.playAchievement({id:'first-match', category:'matches'},
        {user_id:'alice', played_games:[]});
      assert.equal(selected?.game_id, 'updated');
    } finally { f.restore(); }
  });
}

test('the different-games mission finds a playable match beyond the initial rows before starting practice', async () => {
  const today = match('today'), other = match('their-turn', 'ongoing', false), ready = match('ready');
  const f = fixture({matches: {alice: [today, other, ready]}, respond: ({url}) => {
    if (url.pathname === '/storage/capabilities') return {pagination: true, messenger_delta: true, match_rows: true};
    if (url.pathname === '/messenger/match-changes') return {latest: 10};
    if (url.pathname === '/v2/match-rows') return {
      'your-turn': {items: [summary(today)], next_cursor: 'older'},
    };
  }, page: url => {
    if (url.searchParams.get('status') !== 'ongoing') return;
    return url.searchParams.has('cursor') ? {items: [summary(ready)], next_cursor: null}
      : {items: [summary(today), summary(other)], next_cursor: 'more'};
  }});
  try {
    await f.store.bootstrap(base);
    await downloaded(f.store);
    const resumed = await f.store.actions.playDailyMission('games', [today.game_id]);
    assert.equal(resumed?.id, ready.id);
    assert.equal(f.store.getSnapshot().selectedMatch?.id, ready.id);
    assert.deepEqual(f.store.getSnapshot().localMatches, []);
  } finally { f.restore(); }
});

test('the 10-second check follows the live cursor without replaying three matches or dismissed alerts',async t=>{
  const previous = ['one','two','three'].map(id=>({...match(id),updated_at:'2026-11-01T00:00:00Z'}));
  const updated = previous.map((row,i)=>({...row,updated_at:'2026-11-01T00:01:00Z',
    ...(i===0 ? {status:'over',turn_of_player_indices:null} : {move_count:1})}));
  const alerts = updated.map(row=>({id:'turn-'+row.id,match_id:row.id,event:'turn',title:'Turn',body:row.id,
    url:'/portal#match='+row.id,created_at:row.updated_at,read_at:null}));
  const cursors:number[]=[], versions:(string|undefined)[]=[];
  const tag='b'.repeat(32);
  let phase='initial';
  const f=fixture({matches:{alice:[]},respond:({url,version})=>{
    if(url.pathname==='/storage/capabilities')return {pagination:true,messenger_delta:true,match_rows:true,live_updates:true};
    if(url.pathname==='/v2/match-rows')return phase==='initial'
      ? {'your-turn':{items:previous.map(summary),next_cursor:null,total:3,non_tournament_total:3}}
      : {'your-turn':{items:[summary(updated[1])],next_cursor:'more',total:2,non_tournament_total:2},
        finished:{items:[summary(updated[0])],next_cursor:null,total:1,non_tournament_total:1}};
    if(url.pathname==='/messenger/match-changes'){
      if(!url.searchParams.has('after'))return {latest:10};
      const after=Number(url.searchParams.get('after'));
      cursors.push(after);
      return {items:after===10?updated.map(summary):[],cursor:13,removed:[],more:false};
    }
    if(url.pathname==='/users/me/notifications/turn-two/dismiss')return ['turn-two'];
    if(url.pathname==='/users/me/notifications' && phase!=='initial'){
      versions.push(version);
      if(phase==='poll')return new Response(null,{status:204,headers:{[VERSION]:tag}});
      const items=phase==='next'?[{...alerts[0],id:'next-turn'},alerts[2]]:alerts;
      return Response.json({items,unread_count:items.length,next_cursor:null},{headers:{[VERSION]:phase==='next'?'c'.repeat(32):tag}});
    }
  }});
  const {store}=f,history=new NotificationHistory(),channel=new LiveChannel();
  const socket={close(){}} as unknown as WebSocket;
  const frame=(data:string)=>socket.onmessage!({data} as MessageEvent);
  const cleanup:Array<()=>void>=[];
  try{
    await store.bootstrap(base);await downloaded(store);
    const observe=()=>history.observe(store.getSnapshot().notifications,store.getSnapshot().notificationsReady);
    assert.equal(observe().initial,true);
    t.mock.timers.enable({apis:['setTimeout']});
    cleanup.push(channel.connect(base,async()=>({token:'test'}),()=>socket));
    await Promise.resolve();
    frame('ready');
    let matches:Promise<void>|undefined,inbox:Promise<void>|undefined;
    cleanup.push(channel.poll(['matches'],()=>matches=store.actions.refreshMatchList(),Infinity,500));
    cleanup.push(channel.poll(['notifications'],()=>inbox=store.actions.refreshNotifications(),8000,500,250));
    phase='live';
    frame('matches,notifications');
    t.mock.timers.tick(250);
    await Promise.all([matches,inbox]);await downloaded(store);
    assert.deepEqual(cursors,[10]);
    assert.deepEqual(observe().fresh.map(item=>item.id),alerts.map(item=>item.id));
    // The first banner was closed without reading it. Dismiss the second
    // inbox row too, while the cached server response still contains all three.
    await store.actions.dismissNotification('turn-two');
    const {notifications,myMatches}=store.getSnapshot();
    assert.deepEqual(notifications.map(row=>row.id),['turn-one','turn-three']);
    const rows=(items:Match[])=>items.map(row=>[row.id,row.status,row.move_count]).sort();
    assert.deepEqual(rows(myMatches),rows(updated));
    assert.deepEqual(store.getSnapshot().matchRowCounts,{'your-turn':{total:2,nonTournamentTotal:2},
      finished:{total:1,nonTournamentTotal:1}});
    let flickered=false;
    cleanup.push(store.subscribe(()=>{
      const state=store.getSnapshot();
      if(phase==='poll' && (state.myMatches!==myMatches || state.notifications!==notifications || state.unreadNotifications!==2))flickered=true;
    }));
    // A separate download left older board details on this device.
    for(const row of previous)await f.repo.cache('alice','/matches/'+row.id,row);
    phase='poll';
    t.mock.timers.tick(9999);
    assert.deepEqual(cursors,[10]);
    t.mock.timers.tick(1);
    await Promise.all([matches,inbox]);await downloaded(store);
    assert.deepEqual(cursors,[10,13]);
    assert.deepEqual(versions,['0',tag]);
    await store.refresh();
    assert.equal(flickered,false);
    assert.strictEqual(store.getSnapshot().myMatches,myMatches);
    assert.strictEqual(store.getSnapshot().notifications,notifications);
    assert.equal(store.getSnapshot().unreadNotifications,2);
    assert.deepEqual(observe().fresh,[]);
    phase='next';
    frame('notifications');
    t.mock.timers.tick(250);
    await inbox;
    assert.deepEqual(observe().fresh.map(item=>item.id),['next-turn']);
  }finally{
    cleanup.reverse().forEach(stop=>stop());
    f.restore();
  }
});

test('a failed opponent lookup keeps a live match online and retries even without another change', async () => {
  const joined = match('lobby');
  const waiting = {...joined, status: 'waiting_for_players', players: joined.players.slice(0, 1), turn_of_player_indices: null};
  const cursors: string[] = [];
  let lookups = 0;
  const f = fixture({matches: {alice: []}, respond: ({url}) => {
    if (url.pathname === '/storage/capabilities') return {pagination: true, messenger_delta: true, match_rows: true};
    if (url.pathname === '/v2/match-rows') return !cursors.length
      ? {waiting: {items: [summary(waiting)], next_cursor: null, total: 1, non_tournament_total: 1}}
      : {'your-turn': {items: [summary(joined)], next_cursor: null, total: 1, non_tournament_total: 1}};
    if (url.pathname === '/messenger/match-changes') {
      const after = url.searchParams.get('after');
      if (after === null) return {latest: 10};
      cursors.push(after);
      return {items: after === '10' ? [summary(joined)] : [], cursor: 11, removed: [], more: false};
    }
    if (url.pathname === '/users' && url.searchParams.get('ids')?.split(',').includes('opponent')) {
      if (++lookups === 1) return new Response(null, {status: 503});
    }
  }});
  try {
    await f.store.bootstrap(base);
    await downloaded(f.store);
    assert.equal(f.store.getSnapshot().myMatches[0]?.status, 'waiting_for_players');
    await f.store.actions.refreshMatchList();
    assert.equal(lookups, 1);
    assert.equal(f.store.getSnapshot().myMatches[0]?.status, 'ongoing');
    assert.equal(f.store.getSnapshot().network, true);
    assert.equal(f.store.getSnapshot().profiles.opponent, undefined);
    await f.store.actions.refreshMatchList();
    assert.deepEqual(cursors, ['10', '11']);
    assert.equal(lookups, 2);
    assert.equal(f.store.getSnapshot().profiles.opponent?.display_name, 'Player opponent');
  } finally { await downloaded(f.store); f.restore(); }
});

test('match journal changes survive a failed totals request and totals recover on the next refresh',async()=>{
  const playing=match('journal-match');
  const finished={...playing,status:'over',turn_of_player_indices:null,move_count:1};
  let phase:'initial'|'failure'|'recovery'='initial';
  const cursors:number[]=[];
  const f=fixture({matches:{alice:[]},respond:({url})=>{
    if(url.pathname==='/storage/capabilities')return {pagination:true,messenger_delta:true,match_rows:true};
    if(url.pathname==='/v2/match-rows'){
      if(phase==='initial')return {'your-turn':{items:[summary(playing)],next_cursor:null,total:1,non_tournament_total:1}};
      if(phase==='failure')return new Response(null,{status:503});
      return {finished:{items:[summary(finished)],next_cursor:null,total:1,non_tournament_total:1}};
    }
    if(url.pathname==='/messenger/match-changes'){
      const after=url.searchParams.get('after');
      if(after===null)return {latest:10};
      cursors.push(Number(after));
      return {items:after==='10'?[summary(finished)]:[],cursor:11,removed:[],more:false};
    }
  }});
  try{
    await f.store.bootstrap(base);await downloaded(f.store);
    assert.equal(f.store.getSnapshot().myMatches[0]?.status,'ongoing');
    phase='failure';
    await f.store.actions.refreshMatchList();await downloaded(f.store);
    assert.equal(f.store.getSnapshot().myMatches[0]?.status,'over');
    assert.equal(f.store.getSnapshot().matchRowCounts,undefined);
    phase='recovery';
    await f.store.actions.refreshMatchList();await downloaded(f.store);
    assert.deepEqual(cursors,[10,11]);
    assert.deepEqual(f.store.getSnapshot().matchRowCounts,{finished:{total:1,nonTournamentTotal:1}});
  }finally{
    f.restore();
  }
});

test('all pages download in turn priority and a never-opened match restores and queues a move offline', async () => {
  const mine = match('mine'), other = match('other', 'ongoing', false), waiting = match('waiting', 'waiting_for_players'), finished = match('finished', 'over');
  const f = fixture({matches: {alice: [finished, other, waiting, mine]}, page: url => {
    if (url.searchParams.get('limit') === '50') return {items: [summary(finished)], next_cursor: 'unloaded-matches'};
    switch (url.searchParams.get('cursor')) {
      case null: return {items: [summary(other),summary(waiting),summary(finished)], next_cursor: 'empty-page'};
      case 'empty-page': return {items: [], next_cursor: 'your-turn-page'};
      case 'your-turn-page': return {items: [summary(mine)], next_cursor: null};
      default: throw new Error('Unexpected cursor');
    }
  }});
  try {
    await f.store.bootstrap(base); await downloaded(f.store);
    assert.deepEqual(f.requests.filter(item => /^\/matches\/[^/]+$/.test(item.url.pathname)).map(item => item.url.pathname),
      ['/matches/mine', '/matches/other', '/matches/waiting', '/matches/finished']);
    assert.ok(f.requests.some(item => item.url.searchParams.get('cursor') === 'empty-page'));
    assert.ok(f.requests.some(item => item.url.searchParams.get('cursor') === 'your-turn-page'));
    assert.equal(f.store.getSnapshot().selectedMatch, null, 'background downloads must not open a match');
    assert.equal(f.store.getSnapshot().cursors.myMatches, null);
    assert.deepEqual(f.store.getSnapshot().myMatches.map(item => item.id), ['mine', 'other', 'waiting', 'finished']);
    const saved = await f.repo.read('alice');
    assert.deepEqual(saved.responses['/games/sample-board/versions/7'], game('sample-board'));
    assert.deepEqual(saved.responses['/matches/mine'].state, mine.state);
    assert.equal(saved.responses['/v2/matches/mine/history?start=0&limit=2'].items.length, 2);
    assert.equal(saved.responses['/users/opponent'].display_name, 'Player opponent');
    assert.equal(matchGameName(mine, f.store.getSnapshot()), 'Sample Board');
    assert.ok(!f.store.getSnapshot().games.some(item => item.id === mine.game_id));
    await f.store.actions.refresh(); await downloaded(f.store);
    assert.deepEqual(f.store.getSnapshot().myMatches.map(item => item.id), ['mine', 'other', 'waiting', 'finished'],
      'an ordinary first-page poll must retain the fully downloaded personal index');

    f.network.onLine = false;
    const offline = new PortalStore(); await offline.bootstrap(base, true);
    assert.equal(offline.getSnapshot().myMatches.length, 4);
    assert.equal(matchGameName(mine, offline.getSnapshot()), 'Sample Board');
    await offline.actions.selectMatch(mine.id);
    assert.deepEqual(offline.getSnapshot().selectedMatch!.state, mine.state);
    assert.equal(offline.getSnapshot().game!.version, 7);
    await offline.actions.submitMove({cell: 2});
    const queued = await f.repo.read('alice');
    assert.deepEqual(queued.queues.mine[0].body, {move: {cell: 2}, expected_move_count: 2});
    assert.deepEqual(queued.queues.mine[0].baseState, mine.state);
    assert.deepEqual(queued.responses['/games/sample-board/versions/7'], game('sample-board'));
  } finally {await downloaded(f.store); f.restore();}
});

test('regular offline restoration skips a pre-split club list entry and selected board', async () => {
  const f = fixture({matches: {alice: []}});
  f.network.onLine = false;
  try {
    const regular = match('mine'), legacy = {...match('legacy'), club_match: true};
    await f.repo.mutate('alice', data => {
      data.responses['/matches'] = [summary(legacy), summary(regular)];
      data.responses['/matches/legacy'] = legacy;
      data.responses['/games/game-legacy/versions/7'] = game(legacy.game_id);
      data.selectedId = legacy.id;
    });
    await f.store.bootstrap(base, true);
    assert.deepEqual(f.store.getSnapshot().myMatches.map(row => row.id), [regular.id]);
    assert.equal(f.store.getSnapshot().selectedMatch, null);
    await assert.rejects(f.store.actions.selectMatch(legacy.id), /Sign in to Clubs/);
    assert.equal(f.store.getSnapshot().selectedMatch, null);
  } finally { f.restore(); }
});

test('opening an old club link online cannot purge a reserved turn as a missing match', async () => {
  let release!: () => void, began!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  const started = new Promise<void>(resolve => {began = resolve;});
  const f = fixture({matches: {alice: [match('mine')]}, respond: async ({url}) => {
    if (url.pathname === '/matches/older') {began(); await held; return match('older');}
    if (url.pathname === '/matches/legacy') return Response.json({detail: 'match not found'}, {status: 404});
  }});
  let opening: Promise<void> | undefined;
  try {
    await f.store.bootstrap(base);
    await downloaded(f.store);
    await f.store.actions.selectMatch('mine');
    const board = {...match('legacy'), club_match: true};
    await f.repo.mutate('alice', data => {
      data.responses['/matches/legacy'] = board;
      data.queues.legacy = [{requestId: 'reserved', body: {move: {cell: 2}, expected_move_count: 0},
        baseState: board.state, baseTurn: [0]}];
    });
    opening = f.store.actions.selectMatch('older');
    await started;
    await assert.rejects(f.store.actions.selectMatch('legacy'), /Sign in to Clubs/);
    release();
    await opening;
    const saved = await f.repo.read('alice');
    assert.equal(saved.queues.legacy[0].requestId, 'reserved');
    assert.deepEqual(saved.responses['/matches/legacy'], board);
    assert.equal(f.store.getSnapshot().selectedMatch?.id, 'mine');
    assert.equal(f.store.getSnapshot().missingMatchWarning, undefined);
    assert.equal(f.requests.some(({url}) => url.pathname === '/matches/legacy'), false);
  } finally { release(); await Promise.allSettled([opening, downloaded(f.store)]); f.restore(); }
});

test('regular save review omits pre-split club moves and preserves their original queues', async () => {
  const f = fixture({matches: {alice: []}});
  f.network.onLine = false;
  try {
    await f.repo.mutate('alice', data => {
      for (const id of ['pending', 'blocked', 'remote', 'regular']) {
        const board = {...match(id), club_match: id !== 'regular'};
        if (id !== 'remote') data.responses['/matches/' + id] = board;
        data.queues[id] = [{requestId: id, body: {move: {cell: 2}, expected_move_count: 0},
          baseState: board.state, baseTurn: [0]}];
        if (id !== 'pending') data.conflicts[id] = {message: 'Review move', remote: id === 'remote' ? board : null};
      }
    });
    await f.store.bootstrap(base, true);
    const state = f.store.getSnapshot();
    assert.equal(state.pending, 1);
    assert.equal(state.blockedSaves, 1);
    assert.deepEqual(state.blockedMatchSaves.map(save => save.id), ['regular']);
    assert.deepEqual(Object.keys(state.conflicts), ['regular']);
    assert.equal(await f.store.actions.blockedSaveBoard('blocked'), undefined);
    assert.equal(await f.store.actions.blockedSaveBoard('remote'), undefined);
    assert.equal((await f.store.actions.blockedSaveBoard('regular'))?.id, 'regular');
    assert.equal(Object.keys((await f.repo.read('alice')).queues).length, 4);
  } finally { f.restore(); }
});

test('blocked saves use the retained board for review and opening', async () => {
  const f = fixture({matches: {alice: []}});
  f.network.onLine = false;
  const local: LocalMatch = {...match('mine'), localMode: 'pass', logicState: {}, practiceSeed: 1,
    moves: [], initialState: {}, initialTurn: [0], game_version: 5};
  const cached = match('cached');
  const remote = {...match('remote'), game_version: 8};
  const queuedMove = {requestId: 'first', body: {move: {cell: 2}, expected_move_count: 0},
    baseState: cached.state, baseTurn: [0]};
  try {
    await f.repo.mutate('alice', data => {
      data.local[local.id] = local;
      data.responses['/matches/mine'] = match(local.id);
      data.responses['/matches/cached'] = cached;
      data.queues[cached.id] = [queuedMove, {...queuedMove, requestId: 'second'}];
      data.queues[remote.id] = [{...queuedMove, requestId: 'third'}];
      data.conflicts[local.id] = {message: 'Review local board', remote: {...remote, id: local.id}};
      data.conflicts[cached.id] = {message: 'Review queued moves', remote: {...remote, id: cached.id}};
      data.conflicts[remote.id] = {message: 'Review server board', remote};
    });
    await f.store.bootstrap(base, true);
    const {blockedMatchSaves, blockedSaves} = f.store.getSnapshot();
    assert.equal(blockedSaves, 4);
    for (const [board, count] of [[local, 1], [cached, 2], [remote, 1]] as const) {
      const save = blockedMatchSaves.find(row => row.id === board.id);
      assert.equal(save?.count, count);
      assert.equal(save?.canOpen, true);
      assert.equal(save?.game?.game_version, board.game_version);
      assert.deepEqual(await f.store.actions.blockedSaveBoard(board.id), board);
    }
    await f.repo.mutate('alice', data => {delete data.conflicts[local.id];});
    assert.equal(await f.store.actions.blockedSaveBoard(local.id), undefined);
  } finally {f.restore();}
});

test('a downloaded latest game detail can still open after going offline', async () => {
  const savedGame = game('downloaded-detail');
  const f = fixture({matches:{alice:[]},respond:({url})=>url.pathname==='/games/downloaded-detail'?savedGame:undefined});
  try {
    await f.store.bootstrap(base);await downloaded(f.store);
    await f.store.actions.selectGame(savedGame.id);
    f.network.onLine=false;
    await f.store.actions.selectGame(savedGame.id);
    assert.equal(f.store.getSnapshot().game!.name,savedGame.name);
    assert.equal(f.store.getSnapshot().game!.version,savedGame.version);
    assert.equal(f.store.getSnapshot().network,false);
  } finally {await downloaded(f.store);f.restore();}
});

test('one unavailable game does not block the remaining downloads or the portal', async () => {
  const broken = match('broken'), usable = match('usable');
  const f = fixture({matches: {alice: [broken, usable]}, respond: ({url}) => url.pathname === '/games/game-broken/versions/7'
    ? new Response(JSON.stringify({detail: 'Unavailable game'}), {status: 404}) : undefined});
  try {
    await f.store.bootstrap(base); await downloaded(f.store);
    const saved = await f.repo.read('alice');
    assert.equal(saved.responses['/games/game-broken/versions/7'], undefined);
    assert.deepEqual(saved.responses['/games/game-usable/versions/7'], game('game-usable'));
    assert.equal(f.store.getSnapshot().error, null);
    assert.equal(f.store.getSnapshot().network, true);
    assert.equal(f.store.getSnapshot().myMatches.length, 2);
  } finally {await downloaded(f.store); f.restore();}
});

for (const kind of ['incomplete', 'wrong-version'] as const) test(`${kind} cached packages can be repaired by a later background retry`, async () => {
  const own = match('retry'); let attempts = 0;
  const invalid = kind === 'incomplete' ? {...game('game-retry'), server_code: ''} : game('game-retry', 8);
  const f = fixture({matches: {alice: [own]}, respond: ({url}) => url.pathname === '/games/game-retry/versions/7' && ++attempts === 1
    ? invalid : undefined});
  try {
    await f.repo.cache('alice', '/games/game-retry/versions/7', invalid);
    await f.store.bootstrap(base); await downloaded(f.store);
    (f.store as any).offlineDownloadAfter = 0;
    await f.store.actions.refresh(); await downloaded(f.store);
    assert.equal(attempts, 2);
    assert.deepEqual((await f.repo.read('alice')).responses['/games/game-retry/versions/7'], game('game-retry'));
  } finally {await downloaded(f.store); f.restore();}
});

test('downloaded match names follow locale changes even after the full package is evicted', async () => {
  const own = match('mine');
  const f = fixture({matches: {alice: [own]}, respond: ({url}) => url.pathname === '/games/sample-board/versions/7'
    ? {...game('sample-board'), translations: {fr: {name: 'Sample Board français'}}} : undefined});
  try {
    await f.store.bootstrap(base); await downloaded(f.store);
    await f.repo.mutate('alice', data => {delete data.responses['/games/sample-board/versions/7'];});
    await (f.store as any).reloadData();
    assert.equal(matchGameName(own, f.store.getSnapshot()), 'Sample Board');
    await setLocale('fr');
    assert.equal(matchGameName(own, f.store.getSnapshot()), 'Sample Board français');
    await setLocale('en');
    assert.equal(matchGameName(own, f.store.getSnapshot()), 'Sample Board');
  } finally {await downloaded(f.store); await setLocale('en'); f.restore();}
});

test('switching accounts cancels a delayed background download before it can publish or cache data', async () => {
  let release!: () => void, began!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;}), started = new Promise<void>(resolve => {began = resolve;});
  const aliceMatch = match('alice-delayed'), bobMatch = match('bob-match', 'ongoing', true, 'bob');
  const f = fixture({accounts: [account('alice'), account('bob')], matches: {alice: [aliceMatch], bob: [bobMatch]},
    respond: async ({url, accountId}) => {
      if (url.pathname === '/matches/alice-delayed' && accountId === 'alice') {began(); await held; return aliceMatch;}
    }});
  let previous: Promise<void> | null = null;
  try {
    await f.store.bootstrap(base); previous = downloaded(f.store); await started;
    await f.store.actions.switchAccount('bob'); await downloaded(f.store);
    release(); await previous;
    assert.equal(f.store.getSnapshot().account!.id, 'bob');
    assert.deepEqual(f.store.getSnapshot().myMatches.map(item => item.id), [bobMatch.id]);
    const bob = await f.repo.read('bob'), alice = await f.repo.read('alice');
    assert.equal(bob.responses['/matches/alice-delayed'], undefined);
    assert.equal(alice.responses['/matches/alice-delayed'], undefined);
    assert.equal(bob.responses['/portal/match-games']?.['game-alice-delayed@7'], undefined);
    assert.ok(bob.responses['/games/game-bob-match/versions/7']);
    assert.ok(!f.requests.some(item => item.url.pathname === '/games/game-alice-delayed/versions/7'));
    assert.equal(f.store.getSnapshot().error, null);
  } finally {release(); await previous; await downloaded(f.store); f.restore();}
});

test('opening a match promotes its pending offline package without a second download', async t => {
  const own = match('mine');
  const packagePath = `/games/${own.game_id}/versions/${own.game_version}`;
  let release!: () => void, began!: () => void, didSelect!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  const started = new Promise<void>(resolve => {began = resolve;});
  const selected = new Promise<void>(resolve => {didSelect = resolve;});
  const priorities: Parameters<PortalApi['request']>[7][] = [];
  const request = PortalApi.prototype.request;
  t.mock.method(PortalApi.prototype, 'request', function(this: PortalApi, ...args: Parameters<PortalApi['request']>) {
    if (args[1] === packagePath) priorities.push(args[7]);
    return request.apply(this, args);
  });
  const f = fixture({matches: {alice: [own]}, respond: async ({url}) => {
    if (url.pathname === packagePath) {
      began();
      await held;
      return game(own.game_id, own.game_version);
    }
  }});
  const stop = f.store.subscribe(() => {
    if (f.store.getSnapshot().selectedMatch?.id === own.id) didSelect();
  });
  let opening: Promise<unknown> | undefined;
  try {
    await f.store.bootstrap(base);
    await started;
    const [priority] = priorities;
    assert.equal(typeof priority === 'object' ? priority.foreground : priority, false);
    opening = f.store.actions.selectMatch(own.id, own);
    const reachedBoard = await Promise.race([selected.then(() => true), opening.then(() => false)]);
    assert.equal(reachedBoard, true);
    assert.equal(typeof priority === 'object' ? priority.foreground : priority, true);
    release();
    await opening;
    assert.equal(f.store.getSnapshot().game?.version, own.game_version);
    assert.equal(priorities.length, 1);
  } finally {
    release();
    stop();
    await Promise.allSettled([opening, downloaded(f.store)]);
    f.restore();
  }
});

for (const complete of [true,false]) test(`server match cleanup requires every page (complete=${complete})`,async()=>{
  const gone=match('deleted'), f=fixture({matches:{alice:[]},respond:({url})=>{
    if (url.pathname==='/v2/matches' && !url.searchParams.has('cursor')) return {items:[],next_cursor:'last'};
    if (url.pathname==='/v2/matches' && !complete) return new Response('{}',{status:503});
  }});
  try {
    await f.repo.mutate('alice',data=>{
      data.selectedId=gone.id;
      data.responses['/matches']=[gone];
      data.responses['/matches/deleted']=gone;
      data.responses['/v2/matches/deleted/history?start=0&limit=1']={items:[{move_number:1}]};
      data.responses['/v2/matches?limit=25']={items:[gone],next_cursor:null};
      data.archives=[{source:'old app',match:gone}];
      data.local.deleted={...gone,localMode:'pass',cloud_revision:1,local_revision:1,synced_local_revision:1} as any;
    });
    await f.store.bootstrap(base);
    const data=await f.repo.read('alice');
    assert.equal(!!data.responses['/matches/deleted'],!complete);
    assert.equal(!!data.responses['/v2/matches/deleted/history?start=0&limit=1'],!complete);
    assert.equal(data.responses['/v2/matches?limit=25'].items.length,complete?0:1);
    assert.equal(!!data.local.deleted,!complete);
    assert.equal(data.archives.length,complete?0:1);
    if(complete){
      assert.equal(data.selectedId,null);
      assert.equal(f.store.getSnapshot().selectedMatch,null);
      assert.deepEqual(data.responses['/matches'],[]);
      assert.deepEqual(f.store.getSnapshot().myMatches,[]);
      assert.deepEqual(f.store.getSnapshot().localMatches,[]);
    }
  } finally {await downloaded(f.store);f.restore();}
});

test('cold match rows use summaries and coalesce concurrent requests for one section',async()=>{
  const mine=match('mine'),another=match('another'),finished=match('done','over');
  const f=fixture({matches:{alice:[mine,another,finished]},respond:({url})=>{
    if(url.pathname==='/storage/capabilities')return {pagination:true,messenger_delta:true,match_rows:true};
    if(url.pathname==='/messenger/match-changes')return {latest:123};
    if(url.pathname==='/v2/match-rows')return url.searchParams.has('cursor')
      ? {'your-turn':{items:[summary(mine),summary(another)],next_cursor:null}}
      : {'your-turn':{items:[summary(mine)],next_cursor:'continue'},finished:{items:[summary(finished)],next_cursor:'later'}};
  }});
  try{
    await f.store.bootstrap(base);await downloaded(f.store);
    assert.deepEqual(f.store.getSnapshot().myMatches.map(m=>m.id),['mine','done']);
    assert.ok(!f.requests.some(({url})=>url.pathname.startsWith('/matches/')||url.pathname==='/v2/matches'));
    await Promise.all([f.store.actions.loadMatchRow('your-turn'),f.store.actions.loadMatchRow('your-turn')]);
    assert.deepEqual(f.store.getSnapshot().myMatches.map(m=>m.id),['mine','another','done']);
    assert.equal(f.requests.filter(({url})=>url.searchParams.get('cursor')==='continue').length,1);
    assert.deepEqual(f.store.getSnapshot().matchCursors,{'your-turn':null,finished:'later'});
    assert.equal((await f.repo.read('alice')).responses['/messenger/match-index'].rows.finished,'later');
  }finally{f.restore();}
});
