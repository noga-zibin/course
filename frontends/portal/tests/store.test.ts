import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
import { PortalStore, type Match } from '../src/core';
import { hintLabelSource, localFeedbackSource, presentationSource, rulesSource } from '../src/game/runtimeSource';
import { AccountRepository } from '../src/core/repository';
import { redactedArchive } from '../src/core/redaction';
import { setLocale, localizeGame, gameTexts, getDirection, t } from '../src/platform/i18n';
import { AccountScopeChangedError, visibleErrorMessage } from '../src/core/account-scope';
import { ApiError, PortalApi } from '../src/core/api';
import { REACTION_COOLDOWN_MS } from '../src/core/reactions';
import { matchOutcome } from '../src/core/results';
import { singlePlayerSnapshot } from '../src/core/single-player';
import { presentationSteps } from '../src/game/interactions';
import { localFeedbackInput, permitsProjectionFeedback } from '../src/game/localProjectionFeedback';
import type { LocalProjectionFeedback, LocalProjectionFeedbackConfig } from '../src/game/matchBoardLayout';

function browserStorage(signedInGuest = false) {
  const values: Record<string,string> = {};
  Object.defineProperties(values, {
    getItem: { value: (key: string) => Object.hasOwn(values, key) ? values[key] : null },
    setItem: { writable: true, configurable: true, value: (key: string, value: string) => { values[key] = String(value); } },
    removeItem: { value: (key: string) => { delete values[key]; } },
  });
  if (signedInGuest) { values['game-platform.accounts.v1']=JSON.stringify([{id:'visitor',password:'synthetic-guest-credential',display_name:''}]);values['game-platform.current-account.v1']='visitor'; }
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: values }); return values;
}
function mockedFetch(extra: (url: URL, init: RequestInit) => any = () => undefined) {
  const original = globalThis.fetch;
  const cloud = new Map<string, any>();
  globalThis.fetch = (async (input: string | URL | Request, init: RequestInit = {}) => {
    const url = new URL(String(input)); let value = await extra(url, init);
    if (value instanceof Response) return value;
    if (value === undefined) {
      if (url.pathname === '/matches/single-player-sync') { const body=JSON.parse(init.body as string), previous=cloud.get(body.match.id); value={...body.match,cloud_revision:(previous?.cloud_revision || 0)+1,single_player_state:body.match}; cloud.set(value.id,value); }
      else if (url.pathname === '/matches' && init.method === 'GET') value=[...cloud.values()];
      else if (url.pathname.startsWith('/matches/local-') && cloud.has(url.pathname.slice('/matches/'.length))) value=cloud.get(url.pathname.slice('/matches/'.length));
      else if (url.pathname === '/i18n/locales') value = { locales: [{ code: 'en', name: 'English', direction: 'ltr' }] };
      else if (url.pathname.startsWith('/i18n/bundle/')) value = { catalog: { messages: {}, direction: 'ltr' }, games: {} };
      else if (url.pathname === '/storage/capabilities') value = { pagination: false };
      else if (url.pathname === '/auth/config') value = {
        google_client_id: '', google_redirect_origins: [], oauth_providers: [],
        email_login_enabled: false, phone_login_enabled: false, phone_call_enabled: false,
      };
      else if (/^\/users\/[^/]+$/.test(url.pathname)) value = { id: 'alice', token_balance: 100 };
      else value = [];
    }
    if (url.pathname === '/matches' && init.method === 'POST' && value?.id) cloud.set(value.id,value);
    return new Response(JSON.stringify(value), { status: 200 });
  }) as typeof fetch;
  return () => { globalThis.fetch = original; };
}
function testRuntime(): NonNullable<ConstructorParameters<typeof PortalStore>[0]> {
  return async (game, name, args, ctx, seed, now, timeout = 3000) => {
    assert.doesNotMatch(JSON.stringify({ game, args, ctx }), /credential-never-in-game/);
    const result = JSON.parse(vm.runInNewContext(rulesSource(game, name, args, ctx, seed, now), {}, { timeout }));
    if (!result.ok) throw new Error(result.message); return result.result;
  };
}

for (const [difficulty, budget] of [['easy', 1000], ['medium', 2000], ['hard', 4000]] as const) {
  test(`computer practice passes ${difficulty} to the rules and limits only the bot turn`, async () => {
    browserStorage();
    const restore = mockedFetch();
    try {
      const execute = testRuntime();
      const calls: {name: string; timeout?: number}[] = [];
      const store = new PortalStore(async (...args) => {
        const [, name, , ctx, , , timeout] = args;
        assert.equal((ctx as {computer_difficulty: string}).computer_difficulty, difficulty);
        calls.push({name, timeout});
        return execute(...args);
      });
      await store.bootstrap('https://local.test', true);
      const match = await store.actions.startPractice('bundled-tictactoe', {humanSeat: 1, computerDifficulty: difficulty});
      assert.equal(match.computer_difficulty, difficulty);
      assert.deepEqual(calls, [
        {name: 'newMatch', timeout: undefined},
        {name: 'computerMove', timeout: budget},
        {name: 'applyMove', timeout: undefined},
      ]);
    } finally {
      restore();
    }
  });
}

test('a computer opening from game details saves without taking back a newer match selection', async () => {
  browserStorage();
  const restore = mockedFetch();
  try {
    const base = 'https://local.test';
    const repository = new AccountRepository(base);
    const execute = testRuntime();
    let duringOpening: () => Promise<void>;
    const store = new PortalStore(async (...args) => {
      if (args[1] === 'computerMove') await duringOpening();
      return execute(...args);
    });
    await store.bootstrap(base, true);
    const game = 'bundled-tictactoe';
    const options = {fromGameDetail: true, computerDifficulty: 'medium'} as const;
    await store.actions.selectGame(game);
    const first = await store.actions.startPractice(game, {...options, humanSeat: 0});
    assert.equal(store.getSnapshot().selectedMatch?.id, first.id);
    assert.equal((await repository.read('visitor')).selectedId, first.id);

    // Return to the first board while the second match is computing its opening.
    await store.actions.selectGame(game);
    duringOpening = () => store.actions.selectMatch(first.id);
    const second = await store.actions.startPractice(game, {...options, humanSeat: 1});
    const saved = await repository.read('visitor');
    assert.notEqual(second.id, first.id);
    assert.equal(saved.local[first.id].move_count, 0);
    assert.equal(saved.local[second.id].move_count, 1);
    assert.ok(store.getSnapshot().localMatches.some(match => match.id === second.id));
    assert.equal(saved.selectedId, first.id);
    assert.equal(store.getSnapshot().selectedMatch?.id, first.id);
  } finally { restore(); }
});

test('the daily computer mission picks a played title and then resumes it on the human turn', async () => {
  browserStorage(true);
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const first = {...fixture, id: 'played-first', renderer_type: 'declarative'};
  const second = {...first, id: 'played-second'};
  const unsupported = {...first, id: 'played-with-friends', supported_match_kinds: ['multiplayer']};
  const packageRequests: string[] = [];
  const restore = mockedFetch(url => {
    if (url.pathname === '/users/me/recent-games') return [first, second, unsupported];
    if (url.pathname.startsWith('/games/played-')) {
      packageRequests.push(url.pathname);
      if (url.pathname === '/games/played-second') return {...second, version: 2};
    }
  });
  const originalRandom = Math.random;
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    Math.random = () => 0.9;
    const started = await store.actions.playDailyMission('computer_finish');
    assert.equal(started?.game_id, second.id);
    assert.equal(started?.game_version, 2);
    assert.deepEqual(started?.turn_of_player_indices, [0]);
    const resumed = await store.actions.playDailyMission('computer_finish');
    assert.equal(resumed?.id, started?.id);
    assert.equal(store.getSnapshot().localMatches.length, 1);
    assert.equal(packageRequests.filter(path => path === '/games/played-second').length, 1);
    assert.ok(!packageRequests.includes('/games/played-with-friends'));
  } finally {
    Math.random = originalRandom;
    restore();
  }
});

test('the different-games mission prefers eligible history, including later pages, before trying popular games', async () => {
  browserStorage(true);
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const today = {...fixture, id: 'played-today', renderer_type: 'declarative'};
  const older = {...today, id: 'played-earlier'};
  const popular = {...today, id: 'popular-new'};
  const friends = {...today, id: 'friends-only', supported_match_kinds: ['multiplayer']};
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return {pagination: true, game_carousels: true};
    if (url.pathname === '/v2/games/popular') return {items: [today, popular], next_cursor: null};
    if (url.pathname === '/v2/users/me/recent-games') return url.searchParams.has('cursor')
      ? {items: [older], next_cursor: null} : {items: [today, friends], next_cursor: 'older'};
    if (url.pathname.startsWith('/v2/')) return {items: [], next_cursor: null};
    if (url.pathname === '/games/played-today') return today;
    if (url.pathname === '/games/popular-new') return popular;
    if (url.pathname === '/games/played-earlier') return older;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const started = await store.actions.playDailyMission('games', [today.id]);
    assert.equal(started?.game_id, older.id);
    assert.equal(started?.match_kind, 'computer');
    assert.equal((await store.actions.playDailyMission('games', [today.id]))?.id, started?.id);
    assert.equal((await store.actions.playDailyMission('games', [today.id, older.id]))?.game_id, popular.id);
    assert.equal(await store.actions.playDailyMission('games', [today.id, older.id, popular.id]), undefined);
    assert.equal(store.getSnapshot().localMatches.length, 2);
  } finally { restore(); }
});

for (const mission of ['games', 'people_finish'] as const) {
  test(`the ${mission} mission finds later popular games after restoring a cached first page`, async () => {
    browserStorage(true);
    const base = 'https://local.test';
    const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
    const solo = {...fixture, id: 'solo', allowed_player_counts: [1], supported_match_kinds: ['pass_and_play']};
    const playable = {...fixture, id: 'playable'};
    await new AccountRepository(base).cache('visitor', '/games/popular', [solo]);
    const pages: (string | null)[] = [];
    const restore = mockedFetch((url, init) => {
      if (url.pathname === '/storage/capabilities') return {pagination: true, game_carousels: true, catalog_carousels: true};
      if (url.pathname === '/v2/games/carousels') return [{id: 'board', title: 'Board games'}];
      if (url.pathname === '/v2/games/popular') {
        pages.push(url.searchParams.get('cursor'));
        return url.searchParams.has('cursor') ? {items: [playable], next_cursor: null} : {items: [solo], next_cursor: 'more'};
      }
      if (url.pathname.startsWith('/v2/')) return {items: [], next_cursor: null};
      if (url.pathname === '/games/solo') return solo;
      if (url.pathname === '/games/playable') return playable;
      if (url.pathname === '/matches/random-opponent') return {
        id: 'lobby', game_id: JSON.parse(init.body as string).game_id, game_version: playable.version,
        match_kind: 'multiplayer', status: 'waiting_for_players', players: [], move_count: 0,
      };
    });
    try {
      const store = new PortalStore(testRuntime());
      await store.bootstrap(base);
      assert.deepEqual(store.getSnapshot().popularGames.map(game => game.id), [solo.id]);
      assert.deepEqual(pages, []);
      const started = await store.actions.playDailyMission(mission, []);
      assert.equal(started?.game_id, playable.id);
      assert.equal(started?.match_kind, mission === 'games' ? 'computer' : 'multiplayer');
      assert.deepEqual(pages, [null, 'more']);
    } finally { restore(); }
  });
}

test('the different-games mission resumes a pass-and-play save on the second human turn', async () => {
  browserStorage(true);
  const restore = mockedFetch();
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const saved = await store.actions.startPractice('bundled-tictactoe', {humans: 2, computers: 0});
    await store.actions.practiceMove({cell: 0}, {waitForSave: true});
    store.actions.clearMatch();

    // A previous day's game is still playable even though only seat 0 has a user ID.
    const resumed = await store.actions.playDailyMission('games', ['played-today']);
    assert.equal(resumed?.id, saved.id);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, 1);
    await store.actions.practiceMove({cell: 1}, {waitForSave: true});
    assert.equal(store.getSnapshot().selectedMatch?.move_count, 2);
    assert.equal(store.getSnapshot().localMatches.length, 1);
  } finally { restore(); }
});

test('the daily move shortcut opens the multiplayer match where the player can move', async () => {
  browserStorage(true);
  const players: Match['players'] = [
    {player_index: 0, id: 'visitor', user_id: 'visitor', kind: 'human'},
    {player_index: 1, id: 'opponent', user_id: 'opponent', kind: 'human'},
  ];
  const match: Match = {id: 'my-turn', game_id: 'bundled-tictactoe', game_version: 3, match_kind: 'multiplayer',
    owner_user_id: 'visitor', players, status: 'ongoing', turn_of_player_indices: [0],
    created_at: '2026-12-20T00:00:00Z', move_count: 2};
  const restore = mockedFetch(url => {
    if (url.pathname === '/users/visitor') return {id: 'visitor', token_balance: 100};
    if (url.pathname === '/matches') return [{...match, id: 'their-turn', turn_of_player_indices: [1]}, match];
    if (url.pathname === '/matches/my-turn') return match;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const resumed = await store.actions.playDailyMission('moves');
    assert.equal(resumed?.id, match.id);
    assert.equal(store.getSnapshot().game?.version, match.game_version);
    assert.deepEqual(store.getSnapshot().localMatches, []);
  } finally { restore(); }
});

test('the multiplayer finish mission skips a ready tournament turn against only a computer', async () => {
  browserStorage(true);
  const tournament: Match = {id: 'solo-table', tournament_id: 'cup', game_id: 'bundled-tictactoe', game_version: 3,
    match_kind: 'multiplayer', owner_user_id: 'visitor', status: 'ongoing', turn_of_player_indices: [0],
    created_at: '2026-12-20T00:00:00Z', move_count: 4, players: [
      {player_index: 0, id: 'seat-0', user_id: 'visitor', kind: 'human'},
      {player_index: 1, id: 'seat-1', user_id: null, kind: 'computer'},
    ]};
  const paired: Match = {...tournament, id: 'paired-table', tournament_id: 'another-cup', players: [
    tournament.players[0], {player_index: 1, id: 'seat-1', user_id: 'opponent', kind: 'human'},
  ]};
  const restore = mockedFetch(url => {
    if (url.pathname === '/users/visitor') return {id: 'visitor', token_balance: 100};
    if (url.pathname === '/matches') return [tournament, paired];
    if (url.pathname === '/matches/solo-table') return tournament;
    if (url.pathname === '/matches/paired-table') return paired;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    assert.equal((await store.actions.playDailyMission('moves'))?.id, tournament.id);
    assert.equal((await store.actions.playDailyMission('people_finish'))?.id, paired.id);
    assert.equal(store.getSnapshot().selectedMatch?.id, paired.id);
  } finally { restore(); }
});

test('offline startup does not turn an uncached catalog into a service error', async () => {
  browserStorage();
  const restore = mockedFetch();
  const navigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', {configurable: true, value: {onLine: false}});
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const state = store.getSnapshot();
    assert.equal(state.network, false);
    assert.equal(state.catalogRowsReady, true);
    assert.equal(state.error, null);
  } finally {
    restore();
    if (navigator) Object.defineProperty(globalThis, 'navigator', navigator);
    else Reflect.deleteProperty(globalThis, 'navigator');
  }
});

test('match reactions wait for the server acknowledgement and the full cooldown', async t => {
  browserStorage(true);
  const match = {
    id: 'reaction-match', game_id: 'bundled-tictactoe', game_version: 1,
    owner_user_id: 'visitor', match_kind: 'multiplayer', status: 'ongoing',
    players: [{id: 'visitor', user_id: 'visitor', player_index: 0, kind: 'human'},
      {id: 'opponent', user_id: 'opponent', player_index: 1, kind: 'human'}],
    state: {}, move_count: 0, turn_of_player_indices: [0],
  };
  let posts = 0;
  let start!: () => void;
  let acknowledge!: () => void;
  const firstRequest = new Promise<void>(resolve => { start = resolve; });
  const firstResponse = new Promise<void>(resolve => { acknowledge = resolve; });
  const restore = mockedFetch(async url => {
    if (url.pathname === '/matches/reaction-match') return match;
    if (url.pathname === '/matches/reaction-match/reactions') {
      if (++posts === 1) {
        start();
        await firstResponse;
      }
      return {emote: '🦊'};
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    t.mock.timers.enable({apis: ['setTimeout']});
    const first = store.actions.sendMatchReaction(match.id, '🦊');
    await firstRequest;
    t.mock.timers.tick(119);
    assert.deepEqual(store.getSnapshot().blockedReactionMatchIds, [match.id]);
    assert.equal(await store.actions.sendMatchReaction(match.id, '🦊'), false);
    acknowledge();
    assert.equal(await first, true);

    t.mock.timers.tick(REACTION_COOLDOWN_MS - 34);
    assert.equal(await store.actions.sendMatchReaction(match.id, '🦊'), false);
    assert.equal(posts, 1);
    t.mock.timers.tick(34);
    assert.deepEqual(store.getSnapshot().blockedReactionMatchIds, []);
    assert.equal(await store.actions.sendMatchReaction(match.id, '🦊'), true);
    assert.equal(posts, 2);
  } finally {
    t.mock.timers.reset();
    restore();
  }
});

test('signed-out users must sign in before creating any match',async()=>{
  browserStorage();const restore=mockedFetch();
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await assert.rejects(store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0}),/Log in/);
    await assert.rejects(store.actions.createMatch({game_id:'bundled-tictactoe'}),/Log in/);
    assert.equal(store.getSnapshot().localMatches.length,0);
  } finally {restore();}
});

test('a not-yet-deployed save route backs off without parking the save or marking working networking offline',async()=>{
  browserStorage(true);let deployed=false,posts=0;const restore=mockedFetch(url=>{
    if(url.pathname==='/matches/single-player-sync'){posts++;if(!deployed)throw new ApiError(404,'Not Found');}
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    await store.actions.refresh();await store.actions.refresh();
    const id=store.getSnapshot().selectedMatch!.id,data=await new AccountRepository('https://local.test').read('visitor');
    assert.equal(posts,1);assert.equal(data.conflicts[id],undefined);assert.ok(data.local[id].cloud_inflight);assert.equal(store.getSnapshot().network,true);
    deployed=true;(store as any).syncCompatibilityRetryAfter=0;await store.actions.refresh();
    assert.equal(posts,2);assert.equal(store.getSnapshot().selectedMatch!.cloud_pending,false);
  } finally {restore();}
});

test('login refresh keeps verified methods across empty responses, reload and unchanged versions', async () => {
  browserStorage();
  const config = {google_client_id:'fixture', email_login_enabled:true};
  const version = 'a'.repeat(32);
  let reply = () => Response.json(config, {headers:{'X-BuildPlay-Version':version}});
  const requestedVersions: (string|null)[] = [];
  const restore = mockedFetch((url, init) => {
    if (url.pathname === '/auth/config') {
      requestedVersions.push(new Headers(init.headers).get('X-BuildPlay-Version'));
      return reply();
    }
  });
  try {
    const base = 'https://local.test';
    const store = new PortalStore(testRuntime());
    await store.bootstrap(base);
    assert.deepEqual(store.getSnapshot().authConfig, config);
    for (const bad of [
      () => new Response(null, {status:204, headers:{'X-BuildPlay-Version':version}}),
      () => new Response(null, {status:204}),
      () => new Response(''),
      () => Response.json({}, {headers:{'X-BuildPlay-Version':'b'.repeat(32)}}),
      () => Response.json({google_client_id:42}),
    ]) {
      reply = bad;
      requestedVersions.length = 0;
      await store.actions.refresh();
      const unmatched = bad().status === 204 && !bad().headers.has('X-BuildPlay-Version');
      assert.deepEqual(requestedVersions, unmatched ? [version, null] : [version]);
      assert.deepEqual(store.getSnapshot().authConfig, config);
    }
    const reopened = new PortalStore(testRuntime());
    await reopened.bootstrap(base);
    assert.deepEqual(reopened.getSnapshot().authConfig, config);
    reply = () => Response.json({email_login_enabled:false, google_client_id:'', oauth_providers:[]});
    await reopened.actions.refresh();
    assert.equal(reopened.getSnapshot().authConfig.email_login_enabled, false);
    assert.equal(reopened.getSnapshot().authConfig.google_client_id, '');
  } finally { restore(); }
});

test('a failed device write cannot roll back the current login methods on refresh', async () => {
  const saved = browserStorage();
  const base = 'https://quota-login.test';
  const repo = new AccountRepository(base);
  const key = repo.key('visitor');
  const set = (saved as any).setItem;
  let writes = 0;
  let response = () => Response.json({google_client_id:'old'});
  const restore = mockedFetch(url => url.pathname === '/auth/config' ? response() : undefined);
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap(base);
    assert.equal((await repo.read('visitor')).responses['/auth/config'].google_client_id, 'old');
    (saved as any).setItem = (name:string,value:string) => {
      if (name === key) { writes++; throw new DOMException('quota exceeded','QuotaExceededError'); }
      set(name,value);
    };
    response = () => Response.json({google_client_id:'fresh'});
    await store.actions.retryLoginMethods();
    assert.ok(writes > 0);
    assert.equal(store.getSnapshot().authConfig.google_client_id,'fresh');
    response = () => new Response(null,{status:503});
    await store.actions.retryLoginMethods();
    assert.equal(store.getSnapshot().authConfig.google_client_id,'fresh');
  } finally { restore(); }
});

for (const pagination of [true, false]) test(`only the first signed-in catalog pages get startup priority (pagination=${pagination})`, async t => {
  const saved = browserStorage();
  saved['game-platform.accounts.v1'] = JSON.stringify([{id:'alice', password:'fixture', display_name:'Alice'}]);
  saved['game-platform.current-account.v1'] = 'alice';
  const promoted: string[] = [];
  const request = PortalApi.prototype.request;
  t.mock.method(PortalApi.prototype, 'request', function(this: PortalApi, ...args: Parameters<PortalApi['request']>) {
    if (args[7] === 'catalog') promoted.push(args[1]);
    return request.apply(this, args);
  });
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return {pagination, game_carousels:true, catalog_carousels:true};
    if (url.pathname === '/v2/games/carousels') return [{id:'board', title:'Board games'}];
    if (url.pathname.startsWith('/v2/')) return {items:[], next_cursor:null};
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    assert.deepEqual(promoted.sort(), [
      '/v2/games/carousels', '/v2/users/me/recent-games?limit=10',
      pagination ? '/v2/users/me/saved-games?limit=50' : '/users/me/saved-games',
    ].sort());
    promoted.length = 0;
    await store.actions.prefetchGamesCarousel('category-board');
    await store.refresh();
    assert.deepEqual(promoted, []);
  } finally { restore(); }
});

test('public gateway timeouts leave independent catalog reads available', async () => {
  browserStorage();
  let authAttempts = 0;
  let manifestAttempts = 0;
  let boardAttempts = 0;
  let cardAttempts = 0;
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return {pagination:true,catalog_carousels:true};
    if (url.pathname === '/auth/config') {
      if (++authAttempts === 1) throw new ApiError(504,'Gateway Timeout');
      return undefined;
    }
    if (url.pathname === '/v2/games/carousels') {
      if (++manifestAttempts <= 2) throw new ApiError(504,'Gateway Timeout');
      return [{id:'board',title:'Board games'},{id:'cards',title:'Card games'}];
    }
    if (url.pathname === '/v2/games/carousels/board') {
      if (++boardAttempts === 1) throw new ApiError(504,'Gateway Timeout');
      return {items:[],next_cursor:null};
    }
    if (url.pathname === '/v2/games/carousels/cards') {
      cardAttempts++;
      return {items:[],next_cursor:null};
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    assert.equal(authAttempts,1);
    assert.equal(manifestAttempts,3);
    assert.deepEqual(store.getSnapshot().gameCategories.map(category => category.id),['board','cards']);
    assert.equal(store.getSnapshot().error,null);
    assert.equal(store.getSnapshot().network,true);
    await assert.rejects(store.actions.prefetchGamesCarousel('category-board'), error =>
      error instanceof ApiError && error.status === 504);
    assert.equal(store.getSnapshot().network,true);
    await store.actions.prefetchGamesCarousel('category-cards');
    await store.actions.prefetchGamesCarousel('category-board');
    assert.equal(cardAttempts,1);
    assert.equal(boardAttempts,2);
  } finally {
    restore();
  }
});

test('a cold catalog falls back to popular games when category retries are exhausted', async () => {
  browserStorage();
  let manifestAttempts = 0;
  let popularAttempts = 0;
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return {pagination:true,game_carousels:true,catalog_carousels:true};
    if (url.pathname === '/auth/config') throw new ApiError(504,'Gateway Timeout');
    if (url.pathname === '/v2/games/carousels') {
      manifestAttempts++;
      throw new ApiError(504,'Gateway Timeout');
    }
    if (url.pathname === '/v2/games/popular') {
      popularAttempts++;
      return {items:[{id:'catalog-fixture',name:'Catalog fixture'}],next_cursor:null};
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    assert.equal(manifestAttempts,3);
    assert.equal(popularAttempts,1);
    assert.deepEqual(store.getSnapshot().popularGames.map(game => game.id),['catalog-fixture']);
    assert.equal(store.getSnapshot().error,null);
    assert.equal(store.getSnapshot().network,true);
  } finally {
    restore();
  }
});

test('an explicit local-only native test launch plays and resumes without an account or network calls',async()=>{
  browserStorage();let requests=0;const restore=mockedFetch(()=>{requests++;});
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test',true);
    assert.equal(store.getSnapshot().account,null);assert.equal(store.getSnapshot().network,false);
    const match=await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    await store.actions.practiceMove({cell:0});
    assert.equal(store.getSnapshot().selectedMatch!.move_count,1);
    assert.equal(store.getSnapshot().selectedMatch!.state.board[0],0);
    assert.deepEqual(store.getSnapshot().selectedMatch!.turn_of_player_indices,[1]);
    const restarted=new PortalStore(testRuntime());await restarted.bootstrap('https://local.test',true);
    assert.equal(restarted.getSnapshot().account,null);assert.deepEqual(restarted.getSnapshot().accounts,[]);
    assert.equal(restarted.getSnapshot().selectedMatch!.id,match.id);
    assert.equal(restarted.getSnapshot().selectedMatch!.move_count,1);
    assert.equal(restarted.getSnapshot().selectedMatch!.state.board[0],0);
    assert.equal(requests,0);
  } finally {restore();}
});

test('web local rules allow an overlapping save and commit only against the same board', {timeout: 5000}, async () => {
  browserStorage();
  const restore = mockedFetch();
  const base = 'https://local.test';
  const repository = new AccountRepository(base);
  const execute = testRuntime();
  let updateDuringMove: () => Promise<void>;
  try {
    const store = new PortalStore(async (...args) => {
      if (args[1] === 'applyMove') await updateDuringMove();
      return execute(...args);
    });
    await store.bootstrap(base, true);
    const match = await store.actions.startPractice('bundled-tictactoe', {humans: 2, computers: 0});
    updateDuringMove = () => repository.mutate('visitor', data => {
      data.local[match.id].cloud_revision = 2;
      data.local[match.id].synced_local_revision = 1;
      data.local[match.id].cloud_pending = false;
    });
    await store.actions.practiceMove({cell: 0});
    const played = (await repository.read('visitor')).local[match.id];
    assert.equal(played.move_count, 1);
    assert.equal(played.cloud_revision, 2);
    assert.equal(played.synced_local_revision, 1);
    assert.equal(played.cloud_pending, true);

    updateDuringMove = () => repository.mutate('visitor', data => {
      const current = data.local[match.id];
      data.local[match.id] = {...current, status: 'over', turn_of_player_indices: null,
        local_revision: 3, outcome: {kind: 'loss'}};
    });
    await store.actions.practiceMove({cell: 1});
    const saved = (await repository.read('visitor')).local[match.id];
    assert.equal(saved.status, 'over');
    assert.equal(saved.move_count, 1);
    assert.equal(store.getSnapshot().selectedMatch!.status, 'over');
  } finally { restore(); }
});

test('a local board recovers its saved match before a move and stops polling if that save disappears',async()=>{
  browserStorage(true);
  const repo=new AccountRepository('https://local.test');
  let id='',matchReads=0;
  const restore=mockedFetch(url=>{
    if(id&&url.pathname===`/matches/${id}`){matchReads++;throw new ApiError(404,'Match not found');}
    if(url.pathname==='/matches/single-player-sync')throw new ApiError(404,'Not Found');
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const started=await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    id=started.id;
    // A stale in-memory account view can still have an open board.
    (store as any).data.local={};
    await store.actions.submitMove({cell:0});
    assert.equal(store.getSnapshot().selectedMatch!.move_count,1);
    assert.equal((await repo.read('visitor')).local[id].state.board[0],0);
    assert.equal(matchReads,0);
    // Simulate reloading the account after the device save was removed.
    await repo.mutate('visitor',data=>{delete data.local[id];});
    (store as any).data.local={};
    await store.actions.refreshMatch();
    await store.actions.refreshMatch();
    assert.equal(store.getSnapshot().selectedMatch,null);
    assert.equal(matchReads,0);
  } finally {restore();}
});

test('a stale browser tab loads the shared board without applying its old move', async () => {
  browserStorage();
  const restore = mockedFetch();
  try {
    const first = new PortalStore(testRuntime());
    const second = new PortalStore(testRuntime());
    await first.bootstrap('https://local.test', true);
    await first.actions.startPractice('bundled-tictactoe', {humans: 2, computers: 0});
    await second.bootstrap('https://local.test', true);
    await first.actions.submitMove({cell: 0});
    assert.equal(second.getSnapshot().selectedMatch!.move_count, 0);

    await second.actions.submitMove({cell: 1});
    const updated = second.getSnapshot().selectedMatch!;
    assert.equal(updated.move_count, 1);
    assert.equal(updated.state.board[0], 0);
    assert.equal(updated.state.board[1], -1);
    assert.equal(second.getSnapshot().error, null);

    await second.actions.submitMove({cell: 1});
    await first.actions.refreshLocalMatchFromStorage('unrelated-storage-key');
    assert.equal(first.getSnapshot().selectedMatch!.move_count, 1);
    await first.actions.refreshLocalMatchFromStorage(new AccountRepository('https://local.test').key('visitor'));
    assert.equal(first.getSnapshot().selectedMatch!.move_count, 2);
    assert.equal(first.getSnapshot().selectedMatch!.state.board[1], 1);
  } finally {restore();}
});

test('multiplayer creation is durable before POST and retries a lost acknowledgement using the same match id',async()=>{
  browserStorage(true);const repository=new AccountRepository('https://local.test');let remote:any,first=true;const ids:string[]=[];
  const restore=mockedFetch(async(url,init)=>{
    if(url.pathname==='/matches'&&init.method==='POST') {
      const body=JSON.parse(init.body as string);ids.push(body.client_match_id);
      const durable=await repository.read('visitor');assert.ok(durable.creations?.[body.client_match_id]);assert.equal(durable.responses[`/matches/${body.client_match_id}`].match_kind,'multiplayer');
      remote ||= {...durable.responses[`/matches/${body.client_match_id}`],cloud_pending:false,invite_code:'abcd'};
      if(first){first=false;throw new TypeError('response lost after creation');}
      return remote;
    }
    if(remote&&url.pathname===`/matches/${remote.id}`)return remote;
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const created=await store.actions.createMatch({game_id:'bundled-tictactoe',bet_per_player:0});await store.actions.refresh();
    assert.equal(created.match_kind,'multiplayer');assert.ok((await repository.read('visitor')).creations?.[created.id]);
    const restarted=new PortalStore(testRuntime());await restarted.bootstrap('https://local.test');
    assert.equal(store.getSnapshot().notificationPrompt,false);
    assert.equal(restarted.getSnapshot().creationReminder,true);
    assert.deepEqual(ids,[created.id,created.id]);assert.deepEqual((await repository.read('visitor')).creations,{});
    assert.equal(restarted.getSnapshot().selectedMatch!.id,created.id);assert.equal(restarted.getSnapshot().selectedMatch!.invite_code,'abcd');
  } finally {restore();}
});

test('a multiplayer lobby can persist its intent when the rules package only fits in memory',async()=>{
  const saved=browserStorage(true);
  const repository=new AccountRepository('https://local.test');
  const bundled=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const game={...bundled,id:'large-lobby-package',version:7,server_code:bundled.server_code+'\n/*'+'x'.repeat(120000)+'*/'};
  const key=repository.key('visitor');
  const set=(saved as any).setItem;
  (saved as any).setItem=(item:string,value:string)=>{
    if(item===key&&value.length>100000)throw new DOMException('Quota exceeded','QuotaExceededError');
    set(item,value);
  };
  let posts=0;
  let created:Record<string,unknown>|undefined;
  const restore=mockedFetch(async(url,init)=>{
    if(url.pathname===`/games/${game.id}`||url.pathname===`/games/${game.id}/versions/${game.version}`)return game;
    if(url.pathname==='/matches'&&init.method==='POST'){
      posts++;
      const body=JSON.parse(init.body as string),data=await repository.read('visitor');
      assert.equal(data.creations?.[body.client_match_id].requestId,body.client_match_id);
      assert.equal(data.responses[`/games/${game.id}/versions/${game.version}`],undefined);
      created={...data.responses[`/matches/${body.client_match_id}`],cloud_pending:false,invite_code:'abcd'};
      return created;
    }
    if(created&&url.pathname===`/matches/${created.id}`)return created;
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const lobby=await store.actions.createMatch({game_id:game.id});
    await store.actions.refresh();
    assert.equal(posts,1);
    const persisted=await repository.read('visitor');
    assert.deepEqual(persisted.creations,{});
    assert.equal(persisted.responses[`/matches/${lobby.id}`].invite_code,'abcd');
  }finally{restore();}
});

test('a failed initial local save prevents a multiplayer creation request',async()=>{
  const saved=browserStorage(true);let posts=0;const restore=mockedFetch((url,init)=>{if(url.pathname==='/matches'&&init.method==='POST')posts++;});
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const set=(saved as any).setItem;(saved as any).setItem=(key:string,value:string)=>{if(key===new AccountRepository('https://local.test').key('visitor'))throw new DOMException('Quota exceeded','QuotaExceededError');set(key,value);};
    await assert.rejects(store.actions.createMatch({game_id:'bundled-tictactoe'}),error=>(error as Error).name==='QuotaExceededError');
    assert.equal(posts,0);assert.equal(store.getSnapshot().selectedMatch,null);
  } finally {restore();}
});

test('a clean cloud mirror deleted on another device is removed from the match list',async()=>{
  browserStorage(true);let deleted=false,id='';const restore=mockedFetch(url=>{
    if(deleted&&url.pathname===`/matches/${id}`)throw new ApiError(404,'Match deleted');
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});await store.actions.refresh();
    id=store.getSnapshot().selectedMatch!.id;assert.equal(store.getSnapshot().selectedMatch!.cloud_pending,false);
    deleted=true;await store.actions.refreshMatch();
    const data=await new AccountRepository('https://local.test').read('visitor');assert.equal(data.local[id],undefined);
    assert.deepEqual(data.archivedMatches.find(item=>item.id===id),{id});assert.equal(store.getSnapshot().selectedMatch,null);
    assert.ok(!store.getSnapshot().localMatches.some(match=>match.id===id));assert.ok(!store.getSnapshot().myMatches.some(match=>match.id===id));
  } finally {restore();}
});

test('a deleted cloud match with unsent turns keeps its complete local branch for conflict review',async()=>{
  browserStorage(true);let deleted=false,id='';const restore=mockedFetch((url,init)=>{
    if(deleted&&url.pathname==='/matches/single-player-sync')throw new ApiError(409,'Match deleted');
    if(deleted&&url.pathname===`/matches/${id}`)throw new ApiError(404,'Match deleted');
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});await store.actions.refresh();id=store.getSnapshot().selectedMatch!.id;
    deleted=true;await store.actions.submitMove({cell:0});await store.actions.refresh();await store.actions.refreshMatch();
    const data=await new AccountRepository('https://local.test').read('visitor');assert.equal(data.local[id].move_count,1);
    assert.equal(data.local[id].moves.length,1);assert.match(data.conflicts[id].message,/preserved/);
    assert.ok(!data.archivedMatches.some(item=>item.id===id));assert.equal(store.getSnapshot().selectedMatch!.id,id);
    assert.equal(store.actions.presentationMessage().acting_for_player_index,1);
  } finally {restore();}
});

test('refresh completes without requesting retired match discovery endpoints', async()=>{
  browserStorage();const paths:string[]=[];
  const restore=mockedFetch(url=>{
    paths.push(url.pathname);
    if(['/matches/open','/v2/matches/open','/matchmaking/quick-match'].includes(url.pathname)) throw new Error('Retired match discovery');
  });
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.refresh();
    assert.equal(store.getSnapshot().error,null);
    assert.ok(paths.includes('/games'));
    assert.ok(!paths.some(path=>path.includes('/matches/open')||path.includes('/quick-match')));
  }finally{restore();}
});

test('cold launch restores the saved locale and catalog while server configuration is pending',async()=>{
  const saved=browserStorage();
  saved['game-platform.locale.v1']='ar';
  saved['game-platform.i18n-bundle.v1:ar']=JSON.stringify({data:{direction:'rtl',messages:{welcome:'أهلاً'}}});
  await new AccountRepository('https://local.test').cache('visitor','/games',[{id:'cached',name:'Cached game'}]);
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const calls:string[]=[];
  const restore=mockedFetch(async url=>{
    calls.push(url.pathname);
    if(url.pathname.startsWith('/i18n/')||url.pathname==='/storage/capabilities')await gate;
  });
  const store=new PortalStore(testRuntime());
  let ready!:()=>void;
  const restored=new Promise<void>(resolve=>{ready=resolve;});
  const unsubscribe=store.subscribe(()=>{if(store.getSnapshot().ready)ready();});
  const boot=store.bootstrap('https://local.test');
  let timer:ReturnType<typeof setTimeout>|undefined;
  try{
    await Promise.race([restored,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Local restore waited for the network')),1500);})]);
    assert.equal(getDirection(),'rtl');
    assert.equal(store.getSnapshot().games[0].id,'cached');
    const refresh=store.actions.refresh();
    release();await Promise.all([boot,refresh]);
    assert.equal(calls.filter(path=>path==='/auth/config').length,1);
    assert.equal(calls.filter(path=>path==='/games').length,1);
  }finally{clearTimeout(timer);release();await boot;unsubscribe();restore();}
});

for(const signedIn of [false,true])test(`bootstrap releases its initial loading state for ${signedIn?'a saved account':'a visitor'}`,async()=>{
  const saved=browserStorage(),restore=mockedFetch();
  if(signedIn){saved['game-platform.accounts.v1']=JSON.stringify([{id:'alice',password:'synthetic-secret',display_name:'Alice'}]);saved['game-platform.current-account.v1']='alice';}
  try{
    const store=new PortalStore(testRuntime());await store.actions.bootstrap('https://local.test');
    assert.equal(store.getSnapshot().ready,true);
    assert.equal(store.getSnapshot().account?.id??null,signedIn?'alice':null);
    assert.equal(store.getSnapshot().loading,false);
  }finally{restore();}
});

test('an older account operation cannot clear the current account loading state',async()=>{
  const saved=browserStorage();
  saved['game-platform.accounts.v1']=JSON.stringify(['alice','bob'].map(id=>({id,password:id,display_name:id})));
  saved['game-platform.current-account.v1']='alice';
  let releaseOld!:()=>void,releaseNew!:()=>void,oldStarted!:()=>void,newStarted!:()=>void;
  const oldGate=new Promise<void>(resolve=>{releaseOld=resolve;}),newGate=new Promise<void>(resolve=>{releaseNew=resolve;});
  const oldBegin=new Promise<void>(resolve=>{oldStarted=resolve;}),newBegin=new Promise<void>(resolve=>{newStarted=resolve;});
  const fixture=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const restore=mockedFetch(async url=>{
    if(url.pathname==='/games/older'){oldStarted();await oldGate;return {...fixture,id:'older'};}
    if(url.pathname==='/games/newer'){newStarted();await newGate;return {...fixture,id:'newer'};}
  });
  try{
    const store=new PortalStore(testRuntime());await store.actions.bootstrap('https://local.test');
    const old=assert.rejects(store.actions.selectGame('older'), error=>{
      assert.ok(error instanceof AccountScopeChangedError);
      assert.equal(visibleErrorMessage(error),null);
      return true;
    });await oldBegin;
    await store.actions.switchAccount('bob');
    const current=store.actions.selectGame('newer');await newBegin;assert.equal(store.getSnapshot().loading,true);
    releaseOld();await old;assert.equal(store.getSnapshot().loading,true);assert.equal(store.getSnapshot().error,null);
    releaseNew();await current;assert.equal(store.getSnapshot().loading,false);
    assert.equal(store.getSnapshot().selectedGameId,'newer');
  }finally{releaseOld();releaseNew();restore();}
});

test('RAM-only downloads cannot regress a match and optional quota failures do not become storage banners',async()=>{
  const saved=browserStorage(),restore=mockedFetch();
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const original=(saved as any).setItem;
    (saved as any).setItem=(key:string,value:string)=>{if(key.startsWith('buildplay.shared.v1.'))throw new DOMException('quota exceeded','QuotaExceededError');original(key,value);};
    const fresh=await (store as any).cache('/matches/observed',{id:'observed',move_count:5,state:'newest'});
    assert.equal(fresh.move_count,5);assert.equal(store.getSnapshot().storageError,null);
    await (store as any).cache('/users/unrelated',{id:'unrelated'});
    assert.equal((store as any).data.responses['/matches/observed'].move_count,5);
    const stale=await (store as any).cache('/matches/observed',{id:'observed',move_count:4,state:'stale'});
    assert.equal(stale.move_count,5);assert.equal((store as any).data.responses['/matches/observed'].state,'newest');assert.equal(store.getSnapshot().storageError,null);
    (saved as any).setItem=original;
    await new AccountRepository('https://local.test').mutate('visitor',data=>{data.responses['/matches/observed']={id:'observed',move_count:4,state:'durable queue base'};data.queues.observed=[{requestId:'another-tab-key',body:{move:{cell:2},expected_move_count:4},baseState:'durable queue base',baseTurn:[0]}];});
    const queued=await (store as any).cache('/matches/observed',{id:'observed',move_count:6,state:'must not replace queued base'});assert.equal(queued.state,'durable queue base');
    await (store as any).reloadData();assert.equal((store as any).data.responses['/matches/observed'].state,'durable queue base');
  }finally{restore();}
});

test('a RAM-only cloud save refreshes a stale private board and preserves unsent turns',async()=>{
  const storage=browserStorage(true),restore=mockedFetch();
  try {
    const store=new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    await store.actions.refresh();
    const id=store.getSnapshot().selectedMatch!.id;
    const repo=new AccountRepository('https://local.test');
    const base=(await repo.read('visitor')).local[id];
    assert.ok(base.cloud_revision);
    const next={...base,move_count:1,state:{...base.state,board:[0,-1,-1,-1,-1,-1,-1,-1,-1]}};
    const cloud={...next,cloud_revision:base.cloud_revision!+1,single_player_state:next};
    const write=storage.setItem as unknown as (key:string,value:string)=>void;
    Object.defineProperty(storage,'setItem',{value:(key:string,value:string)=>{
      if(key===repo.key('visitor'))throw new DOMException('Quota exceeded','QuotaExceededError');
      write(key,value);
    }});
    await (store as any).cache('/matches/'+id,cloud);
    await (store as any).reloadData();
    assert.equal(store.getSnapshot().selectedMatch!.state.board[0],0);
    assert.equal((await repo.read('visitor')).local[id].move_count,0);
    assert.equal(store.getSnapshot().storageError,null);

    Object.defineProperty(storage,'setItem',{value:write});
    await repo.mutate('visitor',data=>{
      data.local[id]={...base,local_revision:(base.synced_local_revision||1)+1,move_count:1,
        state:{...base.state,board:[-1,0,-1,-1,-1,-1,-1,-1,-1]}};
    });
    await (store as any).reloadData();
    assert.deepEqual(store.getSnapshot().selectedMatch!.state.board.slice(0,2),[-1,0]);
  } finally {restore();}
});

test('a quota failure updating a pinned pending download only skips optional cache metadata',async()=>{
  const saved=browserStorage(),restore=mockedFetch();
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');const repo=new AccountRepository('https://local.test');
    await repo.mutate('visitor',data=>{data.responses['/matches/pending']={id:'pending',game_id:'g',game_version:7,move_count:0,state:'exact base'};data.responses['/games/g/versions/7']={id:'g',version:7,server_code:'exact rules'};data.queues.pending=[{requestId:'exact-request',body:{move:{cell:2},expected_move_count:0},baseState:'exact base',baseTurn:[0]}];});
    await (store as any).reloadData();const original=saved[repo.key('visitor')],set=(saved as any).setItem;
    (saved as any).setItem=(key:string,value:string)=>{if(key===repo.key('visitor'))throw new DOMException('quota exceeded','QuotaExceededError');set(key,value);};
    const result=await (store as any).cache('/matches/pending',{id:'pending',move_count:2,state:'must not replace queued base'});
    assert.equal(result.state,'exact base');assert.equal(saved[repo.key('visitor')],original);assert.equal(store.getSnapshot().storageError,null);
  }finally{restore();}
});

test('full device storage still opens online matches and games while keeping saved play intact',async()=>{
  const saved=browserStorage(true);
  const game={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'online-quota-game',version:7};
  const match={id:'online-quota-match',game_id:game.id,game_version:game.version,players:[],status:'ongoing',state:{exact:true},turn_of_player_indices:[0],move_count:0};
  let serverMatch=match;
  const restore=mockedFetch(url=>url.pathname===`/matches/${match.id}`?serverMatch:url.pathname.startsWith(`/games/${game.id}`)?game:undefined);
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    const localId=store.getSnapshot().selectedMatch!.id,repo=new AccountRepository('https://local.test');
    await repo.mutate('visitor',data=>{
      data.responses[`/matches/${match.id}`]=match;
      data.responses['/matches/pending']={...match,id:'pending'};
      data.queues.pending=[{requestId:'keep-exact-request',body:{move:{cell:2},expected_move_count:0},baseState:{exact:true},baseTurn:[0]}];
    });
    const original=saved[repo.key('visitor')],set=(saved as any).setItem;
    (saved as any).setItem=(key:string,value:string)=>{if(key===repo.key('visitor'))throw new DOMException('The quota has been exceeded.','QuotaExceededError');set(key,value);};
    serverMatch={...match,move_count:1};
    await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().selectedMatch!.id,match.id);assert.equal(store.getSnapshot().game!.id,game.id);
    assert.equal(store.getSnapshot().selectedMatch?.move_count,1);
    serverMatch=match;
    await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().selectedMatch?.move_count,1);
    assert.equal(store.getSnapshot().error,null);assert.equal(store.getSnapshot().storageError,null);assert.equal(store.getSnapshot().network,true);
    await store.actions.selectGame(game.id);
    assert.equal(store.getSnapshot().selectedMatch,null);assert.equal(store.getSnapshot().game!.id,game.id);assert.equal(store.getSnapshot().error,null);
    assert.equal(saved[repo.key('visitor')],original);
    const durable=await repo.read('visitor');assert.ok(durable.local[localId]);assert.equal(durable.queues.pending[0].requestId,'keep-exact-request');
    // New local play still requires a durable save; optional navigation cannot
    // turn a failed game or move write into apparent success.
    await assert.rejects(store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0}),error=>(error as Error).name==='QuotaExceededError');
    assert.equal(saved[repo.key('visitor')],original);
  }finally{restore();}
});

test('an exact RAM-only package is committed atomically with a durable pending action',async()=>{
  const saved=browserStorage();saved['game-platform.accounts.v1']=JSON.stringify([{id:'alice',password:'alice-secret',display_name:'Alice'}]);saved['game-platform.current-account.v1']='alice';
  const game={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'quota-package',version:7};
  const match={id:'m',game_id:game.id,game_version:7,owner_user_id:'alice',players:[{id:'alice',user_id:'alice',kind:'human',player_index:0}],status:'ongoing',state:{exact:true},turn_of_player_indices:[0],move_count:0,created_at:'2026-01-01T00:00:00Z'};
  const path=`/games/${game.id}/versions/7`,repo=new AccountRepository('https://local.test'),set=(saved as any).setItem;
  (saved as any).setItem=(key:string,value:string)=>{if(key===repo.key('alice')){const data=JSON.parse(value);if(data.responses[path]&&!data.queues.m?.length)throw new DOMException('quota exceeded','QuotaExceededError');}set(key,value);};
  const restore=mockedFetch((url,init)=>{if(url.pathname==='/matches/m/moves'&&init.method==='POST')throw new TypeError('offline');if(url.pathname==='/matches/m')return match;if(url.pathname===path)return game;});
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.selectMatch('m');assert.equal((await repo.read('alice')).responses[path],undefined);assert.equal(store.getSnapshot().storageError,null);
    await store.actions.submitMove({cell:2});const durable=await repo.read('alice');assert.deepEqual(durable.responses[path],game);assert.equal(durable.queues.m.length,1);assert.deepEqual(durable.queues.m[0].baseState,{exact:true});assert.ok(durable.queues.m[0].requestId);
  }finally{restore();}
});

test('one multiplayer move can be sent while history and another match remain usable', {timeout: 5000}, async () => {
  browserStorage(true);
  const initial = {board: Array(9).fill(null)};
  const match = {
    id: 'sending-match', game_id: 'bundled-tictactoe', game_version: 1, match_kind: 'multiplayer', status: 'ongoing',
    players: [{id: 'visitor', user_id: 'visitor', kind: 'human', player_index: 0}],
    state: {board: [null,0,...Array(7).fill(null)]}, turn_of_player_indices: [0], move_count: 1,
  };
  const other = {...match,id:'other-match'};
  const updated = {...match,move_count:2,state:{board:[0,0,...Array(7).fill(null)]}};
  let started!: () => void, release!: () => void, posts = 0;
  const requestStarted = new Promise<void>(resolve => {started = resolve;});
  const responseReady = new Promise<void>(resolve => {release = resolve;});
  const restore = mockedFetch(async (url, init) => {
    if (url.pathname === '/matches/sending-match/moves' && init.method === 'POST') {
      posts++;
      started();
      await responseReady;
      return updated;
    }
    if (url.pathname === '/matches/sending-match/history')
      return {initial_state:initial,initial_turn_player_indices:[0],moves:[]};
    if (url.pathname === '/matches/sending-match') return match;
    if (url.pathname === '/matches/other-match') return other;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    const sending = store.actions.submitMove({cell: 0});
    await requestStarted;
    assert.deepEqual(store.getSnapshot().sendingMoveIds, [match.id]);
    assert.equal(store.getSnapshot().loading, false);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);
    await assert.rejects(store.actions.submitMove({cell: 2}), /Sending move/);
    await assert.rejects(store.actions.matchAction('maybeLeave'), /Sending move/);
    assert.equal(await store.actions.replay(0), 0);
    assert.deepEqual(store.actions.presentationMessage().state, initial);
    await store.actions.selectMatch(other.id);
    assert.equal(store.getSnapshot().selectedMatch?.id, other.id);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, 0);
    release();
    await sending;
    assert.equal(posts, 1);
    assert.deepEqual(store.getSnapshot().sendingMoveIds, []);
    assert.equal(store.getSnapshot().selectedMatch?.id, other.id);
    const saved = await new AccountRepository('https://local.test').read('visitor');
    assert.equal(saved.responses[`/matches/${match.id}`].move_count, 2);
  } finally {
    release();
    restore();
  }
});

test('a refused move is visibly retrying and stays queued until the server accepts it', async t => {
  browserStorage(true);
  const match = {
    id:'busy-match',game_id:'bundled-tictactoe',game_version:1,match_kind:'multiplayer',status:'ongoing',
    players:[{id:'visitor',user_id:'visitor',kind:'human',player_index:0}],
    state:{board:Array(9).fill(null)},turn_of_player_indices:[0],move_count:0,
  };
  const keys: (string|null)[] = [];
  const restore = mockedFetch((url, init) => {
    if (url.pathname === '/matches/busy-match/moves' && init.method === 'POST') {
      keys.push(new Headers(init.headers).get('Idempotency-Key'));
      if (keys.length === 1) return new Response('{}',{status:429,headers:{
        'X-BuildPlay-Busy':'1','Retry-After':'1',
      }});
      return {...match,move_count:1,turn_of_player_indices:[1]};
    }
    if (url.pathname === '/matches/busy-match') return match;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    t.mock.timers.enable({apis:['setTimeout']});
    const visible = new Promise<void>(resolve => {
      const stop = store.subscribe(() => {
        if (store.getSnapshot().retryingMatchIds.includes(match.id)) { stop(); resolve(); }
      });
    });
    const sending = store.actions.submitMove({cell:0});
    await visible;
    assert.deepEqual(store.getSnapshot().sendingMoveIds,[match.id]);
    assert.equal(store.getSnapshot().network,true);
    t.mock.timers.tick(1250);
    await sending;
    assert.equal(keys.length,2);
    assert.ok(keys[0]);
    assert.equal(keys[1],keys[0]);
    assert.equal(store.getSnapshot().selectedMatch?.move_count,1);
    assert.deepEqual(store.getSnapshot().retryingMatchIds,[]);
  } finally { restore(); }
});

test('gateway errors back off a durable move and retry with the same request key', async t => {
  t.mock.timers.enable({apis: ['Date'], now: Date.parse('2026-12-01T12:00:00Z')});
  browserStorage(true);
  const match = {
    id: 'gateway-match', game_id: 'bundled-tictactoe', game_version: 1, status: 'ongoing',
    players: [{id: 'visitor', user_id: 'visitor', kind: 'human', player_index: 0}],
    state: {board: Array(9).fill(null)}, turn_of_player_indices: [0], move_count: 0,
  };
  const requestKeys: string[] = [];
  let healthy = false, reads = 0;
  const restore = mockedFetch((url, init) => {
    if (url.pathname === '/matches/gateway-match/moves' && init.method === 'POST') {
      requestKeys.push(new Headers(init.headers).get('Idempotency-Key')!);
      if (!healthy) throw new ApiError(502, 'Bad Gateway');
      return {...match, move_count: 1, turn_of_player_indices: [1]};
    }
    if (url.pathname === '/matches/gateway-match') {
      reads++;
      return match;
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    const readsBeforeMove = reads;
    await store.actions.submitMove({cell: 0});
    const repo = new AccountRepository('https://local.test');
    const [pending] = (await repo.read('visitor')).queues[match.id];
    assert.ok(pending.requestId);
    assert.equal(store.getSnapshot().network, false);
    assert.deepEqual(store.getSnapshot().sendingMoveIds, []);
    assert.match(store.getSnapshot().error || '', /saved on this device/i);
    await store.actions.refreshMatch();
    await store.actions.refreshMatch();
    assert.match(store.getSnapshot().error || '', /saved on this device/i);
    assert.equal(reads, readsBeforeMove);
    assert.deepEqual(requestKeys, [pending.requestId]);

    healthy = true;
    t.mock.timers.tick(10001);
    await store.actions.refreshMatch();
    assert.equal(reads, readsBeforeMove + 1);
    assert.deepEqual(requestKeys, [pending.requestId, pending.requestId]);
    assert.equal((await repo.read('visitor')).queues[match.id], undefined);
    assert.equal(store.getSnapshot().error, null);
    assert.equal(store.getSnapshot().selectedMatch?.move_count, 1);
  } finally { restore(); }
});

for (const update of ['refresh','reopen'] as const) test(`an unsaved move unblocks on ${update} after the server match advances`, async () => {
  const saved = browserStorage(true);
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const game = {...fixture, id: 'uncertain-game', version: 1};
  const match = {id: 'uncertain-match', game_id: game.id, game_version: game.version,
    players: [{id: 'visitor', user_id: 'visitor', kind: 'human', player_index: 0}],
    status: 'ongoing', state: {initial: true}, turn_of_player_indices: [0], move_count: 0};
  let serverMatch = match, posts = 0;
  const restore = mockedFetch((url, init) => {
    if (url.pathname === '/matches/uncertain-match/moves' && init.method === 'POST') {
      posts++;
      throw new TypeError('Response was lost');
    }
    if (url.pathname === '/matches/uncertain-match') return serverMatch;
    if (url.pathname === '/games/uncertain-game/versions/1') return game;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    const accountKey = new AccountRepository('https://local.test').key('visitor');
    const set = (saved as any).setItem;
    (saved as any).setItem = (key: string, value: string) => {
      if (key === accountKey) throw new DOMException('Quota exceeded', 'QuotaExceededError');
      set(key, value);
    };
    await assert.rejects(store.actions.submitMove({cell: 0}), /Response was lost/);
    await store.actions.refreshMatch();
    assert.match(store.getSnapshot().conflicts[match.id].message, /outcome.*unknown/);
    await assert.rejects(store.actions.submitMove({cell: 1}), /outcome.*unknown/);
    assert.equal(posts, 1);

    serverMatch = {...match, move_count: 1};
    if (update === 'refresh') await store.actions.refreshMatch();
    else await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().conflicts[match.id], undefined);
    assert.equal(store.getSnapshot().selectedMatch!.move_count, 1);
  } finally {restore();}
});

test('an incomplete pinned game cannot strand offline startup on its loading screen', async () => {
  const saved = browserStorage();
  const base = 'https://local.test';
  const repository = new AccountRepository(base);
  const {description, ...game} = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  assert.equal(typeof description, 'string');
  game.id = 'saved-game';
  game.version = 4;
  const match = {id:'saved-match', game_id:game.id, game_version:4, players:[], status:'ongoing', turn_of_player_indices:[0], move_count:0};
  saved[repository.key('visitor')] = JSON.stringify({
    ...await repository.read('visitor'), selectedId:match.id,
    responses:{['/matches/'+match.id]:match, ['/games/'+game.id+'/versions/4']:game},
  });
  const store = new PortalStore(testRuntime());
  await store.bootstrap(base, true);
  assert.equal(store.getSnapshot().ready, true);
  assert.equal(store.getSnapshot().selectedMatch?.id, match.id);
  assert.equal(store.getSnapshot().game, null);
  assert.equal((await repository.read('visitor')).selectedId, match.id);
});

test('a cold match requests both resources concurrently and only saves the matching immutable package',async()=>{
  for (const matching of [true,false]) {
    browserStorage();
    const game={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'opening-game',version:4};
    const match={id:'opening',game_id:game.id,game_version:4,players:[],status:'ongoing',state:{},turn_of_player_indices:[0],move_count:0};
    let resume!:()=>void, canonicalReads=0, matchReads=0;
    const matchGate=new Promise<void>(resolve=>{resume=resolve;});
    const restore=mockedFetch(async url=>{
      if(url.pathname==='/matches/opening'){matchReads++;await matchGate;return match;}
      if(url.pathname==='/matches/opening/game'){resume();return matching?game:{...game,version:5};}
      if(url.pathname==='/games/opening-game/versions/4'){canonicalReads++;return game;}
    });
    try {
      const store=new PortalStore(testRuntime());
      await store.bootstrap('https://local.test',false,Promise.resolve('buildplay:///#match=opening'),true);
      assert.equal(store.getSnapshot().selectedMatch?.id,match.id);
      assert.equal(store.getSnapshot().game?.version,game.version);
      assert.equal(matchReads,1);
      assert.equal(canonicalReads,matching?0:1);
      const saved=await new AccountRepository('https://local.test').read('visitor');
      assert.equal(saved.responses['/games/opening-game/versions/5'],undefined);
    } finally {resume();restore();}
  }
});

test('offline cached reads update recency and a recovered cache write publishes its trimmed response set',async()=>{
  const saved=browserStorage();let offline=false;const restore=mockedFetch(()=>{if(offline)throw new TypeError('offline');});
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await (store as any).cache('/read-again','a'.repeat(100000));await (store as any).cache('/cold','b'.repeat(100000));
    const repo=new AccountRepository('https://local.test'),before=(await repo.read('visitor')).responseRecency!['/read-again'];
    offline=true;assert.equal((await (store as any).read('/read-again')).length,100000);assert.ok((await repo.read('visitor')).responseRecency!['/read-again']>before);
    const original=(saved as any).setItem,limit=Object.values(saved).reduce((n,value)=>n+value.length,0)+100;
    (saved as any).setItem=(key:string,value:string)=>{if(key.startsWith('buildplay.shared.v1.')&&Object.entries(saved).filter(([item])=>item!==key).reduce((n,[,text])=>n+text.length,0)+value.length>limit)throw new DOMException('quota exceeded','QuotaExceededError');original(key,value);};
    await (store as any).cache('/new','c'.repeat(80000));
    assert.equal((store as any).data.responses['/cold'],undefined);assert.ok((store as any).data.responses['/read-again']);assert.equal(store.getSnapshot().storageError,null);
  }finally{restore();}
});

test('public bundled rules support continuous pass-and-play, win, restart and replay', async () => {
  browserStorage(true); const restore = mockedFetch();
  try {
    const runRules = testRuntime();
    const runPublicRules: typeof runRules = async (...args) => {
      assert.notEqual(args[1], 'viewFor');
      return runRules(...args);
    };
    const store = new PortalStore(runPublicRules); await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0, names: ['Alex', 'Sam'] });
    const id = store.getSnapshot().selectedMatch!.id;
    await store.actions.submitMove({ cell: 0 }); assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, false);
    assert.deepEqual(store.actions.presentationMessage().presentation_history, []);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, 1);
    const restarted = new PortalStore(runPublicRules); await restarted.bootstrap('https://local.test');
    assert.equal(restarted.getSnapshot().selectedMatch!.id, id); assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, false); assert.equal(restarted.getSnapshot().selectedMatch!.players[1].name, 'Sam');
    assert.equal(restarted.actions.presentationMessage().acting_for_player_index, 1);
    await restarted.actions.replay(1); assert.equal(restarted.getSnapshot().replayIndex, 1); await restarted.actions.replay(null);
    for (const cell of [3,1,4,2]) await restarted.actions.submitMove({ cell });
    const match = restarted.getSnapshot().selectedMatch!; assert.equal(match.status, 'over'); assert.equal(match.state.winner, 0); assert.equal(match.move_count, 5);
    await restarted.actions.replay(0);
    for (let frame = 1; frame <= match.move_count; frame++) {
      assert.equal(await restarted.actions.replay(frame), frame);
      assert.equal(restarted.actions.presentationMessage().acting_for_player_index, null);
    }
    assert.deepEqual(restarted.actions.presentationMessage().view, match.state);
    await restarted.actions.loadHistory(); await restarted.actions.replay(2); const message = restarted.actions.presentationMessage(); assert.equal(message.replay.index, 2); assert.equal(message.acting_for_player_index, null); assert.equal(message.last_move_player_index,1); assert.equal(message.state.board[1], -1);
    await assert.rejects(restarted.actions.submitMove({ cell: 8 }), /live board/);
  } finally { restore(); }
});
function checkHintDifficulty(): ReturnType<typeof testRuntime> {
  const execute=testRuntime();
  return async (...args)=>{
    const [,name,inputs,context,,,timeout]=args;
    const ctx=context as {players:{id:string;kind:string}[];computer_difficulty?:string;computer_move_budget_ms?:number};
    if(name==='computerMove' && ctx.players.find(player=>player.id===inputs[1])?.kind==='human'){
      assert.equal(ctx.computer_difficulty,'hard');
      assert.equal(ctx.computer_move_budget_ms,4000);
      assert.equal(timeout,4000);
    }
    return execute(...args);
  };
}

for(const [difficulty,budget] of [['easy',1000],['medium',2000],['hard',4000]] as const){
  test(`a Hard hint leaves the ${difficulty} opponent and preview rules unchanged`,async()=>{
    browserStorage();
    const restore=mockedFetch();
    try{
      const execute=checkHintDifficulty(),decisions:string[]=[];
      const store=new PortalStore(async(...args)=>{
        const [,name,inputs,context,,,timeout]=args;
        const ctx=context as {players:{id:string;kind:string}[];computer_difficulty:string};
        if(name==='computerMove'){
          const actor=ctx.players.find(player=>player.id===inputs[1])!;
          decisions.push(actor.kind);
          if(actor.kind==='computer'){
            assert.equal(ctx.computer_difficulty,difficulty);
            assert.equal(timeout,budget);
          }
        }else{
          assert.equal(ctx.computer_difficulty,difficulty);
          assert.equal(timeout,undefined);
        }
        return execute(...args);
      });
      await store.bootstrap('https://local.test',true);
      await store.actions.startPractice('bundled-tictactoe',{humanSeat:0,computerDifficulty:difficulty});
      const hint=await store.actions.suggestMove();
      assert.equal(hint.message.view.board[4],0);
      await hint.accept();
      assert.deepEqual(decisions,['human','computer']);
      assert.equal(store.getSnapshot().selectedMatch!.computer_difficulty,difficulty);
    }finally{restore();}
  });
}

test('a suggestion previews one human move without saving or advancing the computer', async () => {
  for(const computers of [0,1]){
    browserStorage(true);const restore=mockedFetch();
    try {
      const store=new PortalStore(checkHintDifficulty());
      await store.bootstrap('https://local.test');
      await store.actions.startPractice('bundled-tictactoe',{humans:2-computers,computers});
      const before=JSON.stringify(store.getSnapshot().selectedMatch);
      const preview=await store.actions.suggestMove();
      assert.equal(JSON.stringify(store.getSnapshot().selectedMatch),before);
      assert.equal(preview.message.move_count,1);
      assert.equal(preview.message.acting_for_player_index,null);
      const cell=preview.message.view.board.indexOf(0);
      assert.ok(cell>=0);
      await preview.accept();
      const match=store.getSnapshot().selectedMatch!;
      assert.equal(match.move_count,1+computers);
      assert.equal(match.state.board[cell],0);
      await assert.rejects(async()=>preview.accept(),/live board/);
      await store.actions.replay(0);
      await assert.rejects(store.actions.suggestMove(),/turn/);
    }finally{restore();}
  }
});
test('online hints show an offered action without forecasting a random draw',async()=>{
  const game={server_code:`const game={applyMove(s,id,m,ctx){return {state:{draw:ctx.random()},turn:[id]};}};`};
  const result=await testRuntime()(game,'previewMove',[{},'visitor',{draw:true}],{players:[]},123,0);
  assert.equal(result,null);
  const code=`const gameUI={reduce(input){
    if(input.event)return {scene:{},make_move:{draw:true}};
    return {scene:{controls:[{id:'help',local_only:true,label:'Help'},{id:'draw',label:'Draw a card'}]}};
  }};`;
  const label=(move:{draw:boolean})=>JSON.parse(vm.runInNewContext(hintLabelSource(code,{},move),{},{timeout:1000}));
  assert.equal(label({draw:true}),'Draw a card');
  assert.equal(label({draw:false}),null);
});

test('practice guides point to an actual gesture from the current selection, without leaking labels', () => {
  const code = `const gameUI={reduce({event},local){
    if(event.type==='drop')return {scene:{},make_move:{place:local.choice}};
    if(event.id==='select')return {scene:{controls:[{id:'confirm',label:'OK'}]},local_state:{choice:2}};
    return {scene:{},make_move:{place:local.choice}};
  }};`;
  const hint = (current: Parameters<typeof hintLabelSource>[3]) =>
    JSON.parse(vm.runInNewContext(hintLabelSource(code, {}, {place:2}, current), {}, {timeout:1000}));
  const position = {x:0,y:0};
  assert.deepEqual(hint({scene:{pieces:[{id:'source',board:'b',position,type:'counter',actions:['move'],
    aria_label:'Row 15',move_targets:['end']}],targets:[{id:'end',board:'b',position,aria_label:'Row 13'}]},
    local_state:{choice:2}}), {type:'drop',id:'source',piece_id:'source',target_id:'end'});
  assert.deepEqual(hint({scene:{targets:[{id:'select',board:'b',position}]}}), {type:'tap',id:'select'});
  assert.deepEqual(hint({scene:{controls:[{id:'confirm',kind:'button',label:'OK'}]},local_state:{choice:2}}),
    {type:'tap',id:'confirm'});
  assert.equal(hint({scene:{}}), null);
});

test('practice guides follow ordered selections within 64 trials and require an exact confirmation', () => {
  const controls = Array.from({length:25}, (_,i) => ({id:'pick-'+i,kind:'button' as const,label:'Option '+i}));
  const code = `let trials=0;
  const options=${JSON.stringify(controls)};
  const gameUI={reduce({event},local){
    if(++trials>64)throw new Error('Exceeded the gesture search budget');
    if(event.id==='shortcut')return {scene:{},make_move:{order:[19,12,24],commit:true}};
    if(event.id==='confirm')return {scene:{},make_move:{order:local.picks,commit:true}};
    const picks=[...local.picks,Number(event.id.slice(5))];
    const controls=picks.length===3?[{id:'confirm',kind:'button',label:'Apply'}]:options;
    return {scene:{controls},local_state:{picks,unrelated:[8,9,10]}};
  }};`;
  const hint = (picks: number[], commit = true, buttons = controls) => {
    const current = {scene:{controls:buttons},local_state:{picks}};
    const source = hintLabelSource(code, {}, {order:[19,12,24],commit}, current);
    return JSON.parse(vm.runInNewContext(source, {}, {timeout:1000}));
  };
  // Check all 25 direct actions, then use 13 + 25 trials and one confirmation.
  assert.deepEqual(hint([]), {type:'tap',id:'pick-19'});
  assert.deepEqual(hint([19]), {type:'tap',id:'pick-12'});
  assert.deepEqual(hint([19,12]), {type:'tap',id:'pick-24'});
  assert.equal(hint([19], false), null);
  const withShortcut = [...controls, {id:'shortcut',kind:'button' as const,label:'Apply preset'}];
  assert.deepEqual(hint([], true, withShortcut), {type:'tap',id:'shortcut'});
});

test('practice revisits an ordered selection when a preset leaves enough steps to confirm', () => {
  const pick = {id:'pick', label:'Pick next', kind:'button' as const};
  const preset = {id:'preset', label:'Pick first four', kind:'button' as const};
  const code = `const gameUI={reduce({event},local){
    if(event.id==='confirm')return {scene:{},make_move:{order:local.picks}};
    const picks=event.id==='preset'?[1,2,3,4]:[...local.picks,local.picks.length+1];
    const id=picks.length===5?'confirm':'pick';
    return {scene:{controls:[{id,label:id,kind:'button'}]},local_state:{picks}};
  }};`;
  const hint = (controls: typeof pick[]) => {
    const current = {scene:{controls},local_state:{picks:[]}};
    const source = hintLabelSource(code, {}, {order:[1,2,3,4,5]}, current);
    return JSON.parse(vm.runInNewContext(source, {}, {timeout:1000}));
  };
  assert.equal(hint([pick]), null);
  assert.deepEqual(hint([pick,preset]), {type:'tap',id:'preset'});
});

test('a rejected online hint still reports the error after sending dismisses the prompt', async () => {
  browserStorage(true);
  const players=['visitor','opponent'].map((id,player_index)=>({id,user_id:id,kind:'human',player_index}));
  const match={id:'hint-race',game_id:'bundled-tictactoe',game_version:4,match_kind:'multiplayer',
    status:'ongoing',players,created_at:'2026-12-01T00:00:00Z',turn_of_player_indices:[0],move_count:0,
    state:{board:Array(9).fill(-1),turn:0,turns:0,over:false,winner:-1}};
  const path='/matches/'+match.id;
  let posts=0;
  const restore=mockedFetch(url=>{
    if(url.pathname===path)return match;
    if(url.pathname===path+'/moves')posts++;
  });
  try {
    const store=new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    const hint=await store.actions.suggestMove();
    // A second tab advances the durable board before this one receives its refresh.
    const repo=new AccountRepository('https://local.test');
    await repo.cache('visitor',path,{...match,move_count:1,turn_of_player_indices:[1],state:hint.message.view});
    await assert.rejects(hint.accept(),/another window/);
    assert.match(store.getSnapshot().error ?? '',/another window/);
    assert.deepEqual(store.getSnapshot().sendingMoveIds,[]);
    assert.equal(posts,0);
  } finally { restore(); }
});

for(const mode of ['multiplayer','community','tournament','private','linked-private']){
  test(`${mode} hints preview the acting seat and submit only on confirmation`,async()=>{
    browserStorage(true);
    const community=mode==='community',linked=mode==='linked-private',projected=mode==='private'||linked;
    const game=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
    const players=['opponent',linked?'alice':'visitor'].map((id,player_index)=>({id,kind:'human',user_id:community?null:id,player_index}));
    const board=[0,-1,-1,-1,-1,-1,-1,-1,-1];
    const match={id:'shared',game_id:game.id,game_version:projected?1:4,status:'ongoing',players,
      match_kind:'multiplayer',community_match:community,community_player_index:community?1:undefined,
      tournament_id:mode==='tournament'?'round':undefined,created_at:'2026-12-01T00:00:00Z',
      turn_of_player_indices:[1],move_count:1,state:{board,turn:1,turns:1,over:false,winner:-1,
        ...(projected?{legal:[{cell:2},{cell:6}]}:{})}};
    let current=match,allowHint=false;
    const posts:any[]=[];
    const restore=mockedFetch((url,init)=>{
      if(url.pathname==='/matches/shared')return current;
      if(url.pathname==='/matches/shared/hint'){
        assert.equal(url.searchParams.get('expected_move_count'),'1');
        return {move:allowHint?{cell:6}:null};
      }
      if(url.pathname==='/matches/shared/moves'&&init.method==='POST'){
        const body=JSON.parse(init.body as string);
        posts.push(body);
        current={...match,move_count:2,turn_of_player_indices:[0],state:{...match.state,turn:0,
          board:board.map((v,i)=>i===body.move.cell?1:v)}};
        return current;
      }
    });
    try{
      const store=new PortalStore(checkHintDifficulty(),undefined,undefined,undefined,async(code,state,move)=>
        JSON.parse(vm.runInNewContext(hintLabelSource(code,state,move),{},{timeout:1000})));
      await store.bootstrap('https://local.test');
      await store.actions.selectMatch(match.id);
      if(linked){
        await store.actions.refreshProfile();
        assert.equal(store.getSnapshot().account?.id,'visitor');
        assert.equal(store.getSnapshot().account?.canonical_user_id,'alice');
        assert.equal(store.actions.presentationMessage().acting_for_player_index,1);
      }
      if(projected){
        await assert.rejects(store.actions.suggestMove(),/No hint/);
        allowHint=true;
      }
      const hint=await store.actions.suggestMove();
      const cell=projected?6:hint.message.view.board.indexOf(1);
      assert.ok(cell>0);
      if(projected){assert.equal(hint.label,'Cell 7');assert.equal(hint.message,null);}
      else assert.equal(hint.message.last_move_player_index,1);
      assert.equal(store.getSnapshot().selectedMatch!.move_count,1);
      assert.equal(posts.length,0);
      await hint.accept();
      assert.deepEqual(posts,[{move:{cell},expected_move_count:1}]);
      await assert.rejects(async()=>hint.accept(),/live board/);
      await assert.rejects(store.actions.suggestMove(),/turn/);
    }finally{restore();}
  });
}

test('Daily Challenge practice sizes its roster from the fresh rules after a pinned preview', async () => {
  browserStorage(true);
  const preview = {id:'daily-roster', version:1, name:'Roster fixture', description:'', allowed_player_counts:[2],
    declarative_ui:{format:'buildplay-ui', version:1, ui_code:'const gameUI = {};'},
    server_code:`const game={
      newMatch(ctx){return {state:{seats:ctx.players.length},turn:[ctx.players[0].id]};},
      viewFor(state){return state;}
    };`};
  const restore = mockedFetch(url => {
    if (url.pathname === '/games/daily-roster/versions/1') return preview;
    if (url.pathname === '/games/daily-roster') return {...preview, version:2, allowed_player_counts:[3,4]};
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const game = await store.actions.dailyChallengeGame(preview.id, preview.version);
    assert.deepEqual(game.allowed_player_counts, [2]);
    const dailySeed = {date:'2026-12-18', ranked:false};
    const match = await store.actions.startPractice(game.id, {humans:1, computerDifficulty:'medium', dailySeed});
    assert.equal(match.game_version, 2);
    assert.deepEqual(match.players.map(player => player.kind), ['human','computer','computer']);
    assert.equal(match.state.seats, 3);
    assert.deepEqual(match.dailySeed, dailySeed);
  } finally {restore();}
});

test('ranked Daily Challenge allows hints and the computer still replies to confirmed moves', async () => {
  browserStorage(true);const restore=mockedFetch();
  try {
    const store=new PortalStore(checkHintDifficulty());
    await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{dailySeed:{date:'2026-12-18',ranked:true}});
    const hint=await store.actions.suggestMove();
    assert.equal(store.getSnapshot().selectedMatch!.move_count,0);
    await hint.accept();
    assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
    assert.equal((await store.actions.suggestMove()).message.move_count,3);
  }finally{restore();}
});
test('real bundled computer turns advance using the same shared offline engine', async () => {
  browserStorage(true); const restore = mockedFetch();
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.startPractice('bundled-tictactoe', { humans: 1, computers: 1 });
    await store.actions.submitMove({ cell: 4 }); const match = store.getSnapshot().selectedMatch!;
    assert.equal(match.move_count, 2); assert.deepEqual(match.turn_of_player_indices, [0]); assert.equal(match.state.board.filter((v: number) => v !== -1).length, 2);
    assert.equal(match.awaitingHandoff, false); assert.equal(store.actions.presentationMessage().acting_for_player_index, 0);
  } finally { restore(); }
});
test('local computer batches deliver every accepted intermediate view before publishing the final board', async () => {
  for (const [players, actions] of [[2, 4], [4, 4], [2, 200]]) {
    browserStorage(true);
    const fixture = {id:'local-batch',version:1,name:'Local batch',description:'',allowed_player_counts:[players],renderer_type:'declarative',
      declarative_ui:{format:'buildplay-ui',version:1,viewport:{width:400,height:300},boards:[],piece_types:{},ui_code:'const gameUI={reduce(){return {scene:{}};}};'},
      server_code:`const game={
        newMatch(ctx){return {state:{n:0,seat:0,left:0},turn:[ctx.players[0].id]};},
        applyMove(s,id,m,ctx){
          if(id!==ctx.players[s.seat].id||m.go!==true)throw new InvalidMove('Wrong player');
          s.n++;s.left--;
          if(s.seat===0||s.left===0){s.seat=(s.seat+1)%ctx.players.length;s.left=${actions};}
          return {state:s,turn:[ctx.players[s.seat].id]};
        },
        viewFor(s,id){return {...s,private_for:id};},computerMove(){return {go:true};}
      };`};
    const restore=mockedFetch(url=>url.pathname.startsWith('/games/local-batch')?fixture:undefined);
    try {
      const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
      await store.actions.startPractice(fixture.id,{humans:1,computers:players-1});
      const previous=store.actions.presentationMessage(),published:any[]=[];
      const unsubscribe=store.subscribe(()=>{const message=store.actions.presentationMessage();if(message?.move_count>0)published.push(message);});
      await store.actions.submitMove({go:true});unsubscribe();
      const next=store.actions.presentationMessage(),total=1+(players-1)*actions;
      assert.equal(next.move_count,total);assert.equal(next.view.private_for,'local-player-0');
      assert.ok(published.length);
      for(const message of published){
        assert.ok(message.presentation_history.length<=12);
        assert.ok(message.presentation_history.every((item:object)=>!Object.hasOwn(item,'turn_of_player_indices')));
        const steps=presentationSteps(previous,message,store.actions.presentationHistory());
        assert.deepEqual(steps.map(step=>step.move_count),Array.from({length:total-1},(_,i)=>i+1));
        assert.ok(steps.every(step=>step.acting_for_player_index===null&&(step.view as any).private_for==='local-player-0'));
        assert.ok(steps.every(step=>(step.presentation_history as unknown[]).length<=12));
        assert.deepEqual(steps.map(step=>step.turn_of_player_index),Array.from({length:total-1},(_,i)=>1+Math.floor(i/actions)));
        assert.deepEqual(steps.map(step=>step.last_move_player_index),Array.from({length:total-1},(_,i)=>i===0?0:1+Math.floor((i-1)/actions)));
      }
      const saved=await new AccountRepository('https://local.test').read('visitor');
      assert.equal(saved.local[store.getSnapshot().selectedMatch!.id].moves!.length,total);
    } finally {restore();}
  }
});
test('computer practice keeps the chosen human view, identity and turn through restart and history', async () => {
  const fixture = { id: 'practice-seats', version: 1, name: 'Practice seats', description: '', allowed_player_counts: [2,3,4], renderer_type: 'declarative',
    declarative_ui: {format:'buildplay-ui',version:1,viewport:{width:400,height:300},boards:[{id:'board',kind:'zone',x:0,y:0,width:400,height:300}],piece_types:{},ui_code:'const gameUI={reduce(){return {scene:{}};}};'}, server_code: `
    const game={
      newMatch(ctx){return {state:{turn:0,moves:[],winner:-1},turn:[ctx.players[0].id]};},
      applyMove(s,id,m,ctx){if(id!==ctx.players[s.turn].id||m.go!==true)throw new InvalidMove('Wrong player');s.moves.push(s.turn);s.turn=(s.turn+1)%ctx.players.length;const done=s.moves.length===ctx.players.length;if(done)s.winner=ctx.players.length-1;return {state:s,turn:done?null:[ctx.players[s.turn].id]};},
      viewFor(s,id,ctx){return {...s,private_for:id};},computerMove(){return {go:true};}
    };` };
  for (const count of [2,3,4]) for (const humanSeat of [0,count-1]) for (const signedIn of [false,true]) {
    const saved=browserStorage(true);
    if(signedIn){saved['game-platform.accounts.v1']=JSON.stringify([{id:'alice',password:'credential-never-in-game',display_name:'Alice'}]);saved['game-platform.current-account.v1']='alice';}
    const restore=mockedFetch(url=>url.pathname.startsWith('/games/practice-seats')?fixture:undefined);
    try {
      const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
      await store.actions.startPractice(fixture.id,{humans:1,computers:count-1,humanSeat});
      const match=store.getSnapshot().selectedMatch!,id=match.id;
      assert.equal(match.players[humanSeat].kind,'human');assert.equal(match.players[humanSeat].user_id,signedIn?'alice':'visitor');
      assert.equal(match.players[humanSeat].name,signedIn?'Alice':`Player ${humanSeat+1}`);
      assert.equal(match.players.filter(player=>player.kind==='computer').length,count-1);
      assert.equal(match.move_count,humanSeat);assert.equal(match.state.private_for,`local-player-${humanSeat}`);
      assert.equal(store.actions.presentationMessage().my_player_index,humanSeat);assert.equal(store.actions.presentationMessage().acting_for_player_index,humanSeat);
      const restarted=new PortalStore(testRuntime());await restarted.bootstrap('https://local.test');
      assert.equal(restarted.getSnapshot().selectedMatch!.id,id);assert.equal(restarted.actions.presentationMessage().acting_for_player_index,humanSeat);
      await restarted.actions.submitMove({go:true});const ended=restarted.getSnapshot().selectedMatch!;
      assert.equal(ended.status,'over');assert.equal(ended.move_count,count);assert.equal(ended.state.private_for,`local-player-${humanSeat}`);
      assert.equal(matchOutcome(ended,signedIn?'alice':'visitor')?.kind,humanSeat===count-1?'win':'loss');
      await restarted.actions.replay(0);assert.equal(restarted.actions.presentationMessage().acting_for_player_index,null);
      assert.equal(restarted.actions.presentationMessage().view.private_for,`local-player-${humanSeat}`);
      for(const frame of (ended as any).moves)assert.equal(frame.new_state.private_for,`local-player-${humanSeat}`);
    } finally {restore();}
  }
});
test('pass-and-play replay attributes each saved private view to its historical human seat after restart',async()=>{
  const fixture={id:'private-replay',version:1,name:'Private replay fixture',description:'',allowed_player_counts:[2,3,4],renderer_type:'declarative',
    declarative_ui:{format:'buildplay-ui',version:1,viewport:{width:400,height:300},boards:[{id:'board',kind:'zone',x:0,y:0,width:400,height:300}],piece_types:{},ui_code:'const gameUI={reduce(){return {scene:{}};}};'},server_code:`const game={
    newMatch(ctx){return {state:{step:0},turn:[ctx.players[0].id]};},
    applyMove(s,id,m,ctx){if(id!==ctx.players[s.step].id||m.go!==true)throw new InvalidMove('Wrong player');s.step++;return s.step===ctx.players.length?{state:s,turn:null,outcome:{kind:'win',winner_ids:[ctx.players[0].id]}}:{state:s,turn:[ctx.players[s.step].id]};},
    viewFor(s,id,ctx){const seat=ctx.players.findIndex(p=>p.id===id);return {...s,private_for:id,hand_counts:ctx.players.map((p,i)=>i+1),your_hand:Array.from({length:seat+1},()=>seat)};}
  };`};
  for(const count of [2,3,4]){
    browserStorage(true);const restore=mockedFetch(url=>url.pathname.startsWith('/games/private-replay')?fixture:undefined);
    try{
      const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.startPractice(fixture.id,{humans:count,computers:0});
      const id=store.getSnapshot().selectedMatch!.id;
      for(let seat=0;seat<count;seat++){
        await store.actions.revealLocal();
        await store.actions.submitMove({go:true});
      }
      const finished=store.actions.presentationMessage();
      assert.equal(finished.my_player_index,count-1);
      assert.equal(finished.view.private_for,`local-player-${count-1}`);
      assert.equal(finished.acting_for_player_index,null);
      assert.deepEqual(matchOutcome(store.getSnapshot().selectedMatch!,null),{kind:'winner',winner:0});
      const repo=new AccountRepository('https://local.test');
      const portable=singlePlayerSnapshot((await repo.read('visitor')).local[id],'visitor');
      assert.equal(portable.moves.at(-1).viewer_player_index,count-1);
      const restarted=new PortalStore(testRuntime());await restarted.bootstrap('https://local.test');assert.equal(restarted.getSnapshot().selectedMatch!.id,id);
      for(let frame=0;frame<=count;frame++){
        await restarted.actions.replay(frame);const m=restarted.actions.presentationMessage(),expected=Math.min(frame,count-1);
        assert.equal(m.my_player_index,expected,`frame ${frame} of ${count}`);assert.equal(m.view.private_for,`local-player-${expected}`);
        assert.equal(m.view.your_hand.length,m.view.hand_counts[m.my_player_index]);assert.equal(m.acting_for_player_index,null);
      }
      await restarted.actions.replay(null);assert.equal(restarted.actions.presentationMessage().my_player_index,count-1);assert.equal(restarted.getSnapshot().selectedMatch!.move_count,count);
      // Pre-change saves contain the first seat's view even when another seat acted last.
      await repo.mutate('visitor',data=>{
        const saved=data.local[id],last=saved.moves.at(-1);
        delete last.viewer_player_index;
        saved.state=last.new_state={...saved.state,private_for:'local-player-0',your_hand:[0]};
      });
      const legacy=new PortalStore(testRuntime());await legacy.bootstrap('https://local.test',true);
      assert.equal(legacy.actions.presentationMessage().my_player_index,0);
      await legacy.actions.replay(count);
      assert.equal(legacy.actions.presentationMessage().my_player_index,0);
      assert.equal(legacy.actions.presentationMessage().view.private_for,'local-player-0');
    }finally{restore();}
  }
});
test('invalid local counts and human positions cannot create a saved match',async()=>{
  browserStorage(true);const restore=mockedFetch();
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    for(const options of [{humans:0,computers:2},{humans:1.5,computers:.5},{humans:1,computers:-1},{humans:1,computers:1,humanSeat:-1},{humans:1,computers:1,humanSeat:2},{humans:1,computers:1,humanSeat:.5}]){
      await assert.rejects(store.actions.startPractice('bundled-tictactoe',options),/valid local player counts and a human seat/);
      assert.equal(store.getSnapshot().localMatches.length,0);
    }
  }finally{restore();}
});
for (const publicState of [false, undefined, 'true']) test(`private or unknown state (${publicState}) preserves handoff and history protection after restart`, async () => {
  browserStorage(true);
  const fixture = { ...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8')), id: 'private-handoff', all_state_public: publicState };
  const restore = mockedFetch(url => url.pathname.startsWith('/games/private-handoff') ? fixture : undefined);
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test');
    await store.actions.startPractice(fixture.id, { humans: 2, computers: 0 });
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);
    await store.actions.revealLocal();
    await store.actions.submitMove({ cell: 0 }); assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);
    await assert.rejects(store.actions.submitMove({ cell: 1 }), /next player is ready/);
    const restarted = new PortalStore(testRuntime()); await restarted.bootstrap('https://local.test');
    assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, true);
    await assert.rejects(restarted.actions.replay(1), /next player.*ready/i);
    assert.equal(restarted.getSnapshot().replayIndex, null);
    await restarted.actions.revealLocal(); await restarted.actions.replay(1); assert.equal(restarted.getSnapshot().replayIndex, 1);
    await restarted.actions.replay(null); await restarted.actions.submitMove({ cell: 1 });
    assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, true);
  } finally { restore(); }
});
test('a private final frame uses the mover projection and finishes before handoff', async () => {
  browserStorage(true);
  const fixture = {...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8')),
    id:'private-final-frame',all_state_public:false};
  const restore = mockedFetch(url=>url.pathname.startsWith('/games/private-final-frame') ? fixture : undefined);
  const runtime = testRuntime();
  const store = new PortalStore(async (...args)=>{
    const value = await runtime(...args);
    return args[1]==='viewFor' ? {...value,viewer:args[2][1]} : value;
  });
  try {
    await store.bootstrap('https://local.test');
    const match = await store.actions.startPractice(fixture.id,{humans:2,computers:0});
    await store.actions.revealLocal();
    const frames:unknown[]=[];
    await store.actions.practiceMove({cell:0},{beforeHandoff:{actor:0,moveCount:0,show:async (view,seat)=>{
      frames.push([(view as any).viewer,seat,store.getSnapshot().selectedMatch?.awaitingHandoff]);
    }}});
    assert.deepEqual(frames,[[match.players[0].id,1,false]]);
    assert.equal(store.getSnapshot().selectedMatch?.awaitingHandoff,true);
    await store.actions.revealLocal();
    assert.equal(store.actions.presentationMessage().view.viewer,match.players[1].id);
    await store.actions.practiceMove({cell:1},{beforeHandoff:{actor:0,moveCount:0,show:async ()=>{frames.push(['stale']);}}});
    assert.equal(frames.length,1);
    assert.equal(store.getSnapshot().selectedMatch?.awaitingHandoff,true);
  } finally { restore(); }
});
test('the outgoing seat can read its own turn feedback before showing the pass screen', async () => {
  browserStorage(true);
  const fixture = {
    ...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8')),
    id: 'private-turn-feedback',
    all_state_public: false,
    match_display: {
      turn_feedback:[{string_key:'selected',when:{kind:'selection'},parameters:['item']}],
      feedback_strings:{en:{selected:'You selected {item}.'}},
    },
  };
  const restore = mockedFetch(url => url.pathname.startsWith('/games/private-turn-feedback') ? fixture : undefined);
  const runtime = testRuntime();
  const feedback = {kind:'selection', item:'private receipt marker'};
  const store = new PortalStore(async (...args) => {
    const result = await runtime(...args);
    return args[1] === 'applyMove' ? {...result,local_turn_feedback:feedback} : result;
  });
  try {
    await store.bootstrap('https://local.test');
    const match = await store.actions.startPractice(fixture.id, {humans:2, computers:0});
    const repo = new AccountRepository('https://local.test');
    assert.equal(store.actions.localTurnFeedback(), null);
    await store.actions.revealLocal();
    await store.actions.submitMove({cell:0});
    assert.equal(store.actions.localTurnFeedback(), 'You selected private receipt marker.');
    await store.actions.refresh();
    await repo.mutate('visitor', data => {
      const local = data.local[match.id];
      local.synced_local_revision = local.local_revision;
      local.cloud_pending = false;
    });
    await (store as any).reloadData();
    assert.equal(store.actions.localTurnFeedback(), 'You selected private receipt marker.');
    assert.doesNotMatch(JSON.stringify((await repo.read('visitor')).local[match.id]), /private receipt marker/);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);
    assert.equal(store.actions.presentationMessage().local_play_mode, 'pass');
    await store.actions.revealLocal();
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);

    const restarted = new PortalStore(testRuntime());
    await restarted.bootstrap('https://local.test');
    assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, true);
    assert.equal(restarted.actions.localTurnFeedback(), null);

    store.actions.dismissLocalTurnFeedback();
    store.actions.dismissLocalTurnFeedback();
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
    await store.actions.revealLocal();
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, false);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, 1);

    await store.actions.submitMove({cell:1});
    assert.equal(store.actions.localTurnFeedback(), 'You selected private receipt marker.');
    await store.actions.refresh();
    await repo.mutate('visitor', data => {
      const local = data.local[match.id];
      local.players = local.players.map(player => player.player_index === 1 ? {...player, active:false} : player);
    });
    await (store as any).reloadData();
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
    await repo.mutate('visitor', data => {
      const local = data.local[match.id];
      local.players = local.players.map(player => player.player_index === 1 ? {...player, active:true} : player);
    });
    await (store as any).reloadData();
    assert.equal(store.actions.localTurnFeedback(), null);
    await store.actions.revealLocal();

    await store.actions.submitMove({cell:2});
    assert.equal(store.actions.localTurnFeedback(), 'You selected private receipt marker.');
    await store.actions.refresh();
    await repo.mutate('visitor', data => {
      const local = data.local[match.id];
      local.synced_local_revision = local.local_revision;
      local.cloud_pending = false;
    });
    const saved = (await repo.read('visitor')).local[match.id];
    const state = {...saved.state, board:[0,1,-1,0,-1,-1,-1,-1,-1]};
    const replacement = {...saved, state, logicState:state, moves:saved.moves.map((move,index) =>
      index === saved.moves.length-1 ? {...move,new_state:state,move:{cell:3}} : move)};
    await (store as any).cache('/matches/'+match.id, {
      ...replacement, cloud_revision:(saved.cloud_revision ?? 0)+1, single_player_state:replacement,
    });
    await (store as any).reloadData();
    assert.equal(store.getSnapshot().selectedMatch!.id, match.id);
    assert.equal(store.getSnapshot().selectedMatch!.move_count, saved.move_count);
    assert.equal((await repo.read('visitor')).local[match.id].local_revision, 1);
    assert.equal(store.getSnapshot().selectedMatch!.state.board[3], 0);
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);

    await store.actions.revealLocal();
    await store.actions.practiceMove({cell:2}, {waitForSave:true});
    assert.equal(store.actions.localTurnFeedback(), 'You selected private receipt marker.');
    const beforeReplacement = (await repo.read('visitor')).local[match.id];
    assert.deepEqual(beforeReplacement.moves.at(-1)?.move, {cell:2});
    await repo.mutate('visitor', data => {
      const local = data.local[match.id];
      const state = {...local.state, board:[0,1,-1,0,1,-1,-1,-1,-1]};
      data.local[match.id] = {...local, state, logicState:state, moves:local.moves.map((move,index) =>
        index === local.moves.length-1 ? {...move,new_state:state,move:{cell:4}} : move)};
    });
    await (store as any).reloadData();
    const afterReplacement = store.getSnapshot().localMatches.find(local => local.id === match.id)!;
    assert.equal(afterReplacement.id, beforeReplacement.id);
    assert.equal(afterReplacement.move_count, beforeReplacement.move_count);
    assert.equal(afterReplacement.local_revision, beforeReplacement.local_revision);
    assert.deepEqual(afterReplacement.moves.at(-1)?.move, {cell:4});
    assert.equal(afterReplacement.state.board[2], -1);
    assert.equal(afterReplacement.state.board[4], 1);
    assert.equal(afterReplacement.awaitingHandoff, true);
    assert.equal(store.actions.localTurnFeedback(), null);
  } finally { restore(); }
});

test('opted-in private feedback receives selected outgoing-player values and expires on branch changes', {timeout:5000}, async () => {
  browserStorage(true);
  const bundled = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const ui = `const gameUI = {
    reduce() { return {scene:{}}; },
    localTurnFeedback({before, after}) {
      if (before.card === null && after.card) return {kind:'projection', item:after.card + '-receipt'};
      return null;
    }
  };`;
  const fixture = {...bundled, id:'private-projection-feedback', all_state_public:false,
    declarative_ui:{...bundled.declarative_ui,ui_code:ui},
    match_display:{
      local_projection_feedback:{
        when_move:[{cell:0},{cell:2},{cell:0}],
        before:{card:['grids','$next','$move:cell']}, after:{card:['grids','$next','$move:cell']},
      },
      turn_feedback:[{string_key:'learned',when:{kind:'projection'},parameters:['item']}],
      feedback_strings:{en:{learned:'You learned {item}.'}},
    },
  };
  const online = {id:'online-projection',game_id:fixture.id,game_version:fixture.version,
    match_kind:'multiplayer',status:'ongoing',players:[
      {id:'visitor',user_id:'visitor',kind:'human',player_index:0},
      {id:'guest',user_id:'guest',kind:'human',player_index:1},
    ],state:{board:Array(9).fill(-1)},turn_of_player_indices:[0],move_count:0,
    created_at:'2026-01-01T00:00:00Z'};
  const uploads: string[] = [], onlinePosts: unknown[] = [];
  const restore = mockedFetch((url, init) => {
    if (url.pathname.startsWith('/games/private-projection-feedback')) return fixture;
    if (url.pathname === '/matches/single-player-sync') uploads.push(String(init.body));
    if (url.pathname === '/matches/online-projection') return online;
    if (url.pathname === '/matches/online-projection/moves' && init.method === 'POST') {
      onlinePosts.push(JSON.parse(String(init.body)));
      return {...online,move_count:1,turn_of_player_indices:[1]};
    }
  });
  const execute = testRuntime();
  const calls: unknown[] = [];
  let pause: Promise<void> | undefined, pauseBefore: Promise<void> | undefined, entered: (() => void) | undefined;
  let projectionError = false, outgoingViews = 0;
  let release = () => {};
  const store = new PortalStore(async (...args) => {
    const result = await execute(...args);
    if (args[1] === 'applyMove' && (args[2][2] as {cell:number}).cell === 1) {
      return {...result,local_turn_feedback:{kind:'projection',item:'legacy'}};
    }
    if (args[1] !== 'viewFor') return result;
    const players = (args[3] as {players: {id: string}[]}).players;
    const seat = players.findIndex(player => player.id === args[2][1]);
    const board = result.board as number[];
    if (seat === 0) {
      outgoingViews++;
      if (board.every(piece => piece === -1)) await pauseBefore;
    }
    const grids = [0,1].map(grid => board.map(piece =>
      piece >= 0 && seat === piece && grid !== seat ? 'outgoing-only' : null));
    return {...result,grids,ignored:'not-selected-for-feedback'};
  }, undefined, undefined, async (code, input) => {
    calls.push(input);
    entered?.();
    if (projectionError) throw new Error('Optional projection fixture fault');
    await pause;
    return JSON.parse(vm.runInNewContext(localFeedbackSource(code, input), {}, {timeout:100}));
  });
  try {
    await store.bootstrap('https://local.test');
    const match = await store.actions.startPractice(fixture.id, {humans:2,computers:0});
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.deepEqual(calls, []);
    await store.actions.revealLocal();
    await assert.rejects(store.actions.submitMove({cell:0, projection_feedback:true}), /Illegal move/);
    assert.deepEqual(calls, []);
    await store.actions.submitMove({cell:0});
    assert.deepEqual(JSON.parse(JSON.stringify(calls)), [{actor:0,next:1,before:{card:null},after:{card:'outgoing-only'}}]);
    assert.equal(store.actions.localTurnFeedback(), 'You learned outgoing-only-receipt.');
    assert.equal(store.actions.presentationMessage().acting_for_player_index, null);
    assert.doesNotMatch(JSON.stringify(store.actions.presentationMessage()), /outgoing-only/);
    await store.actions.refresh();
    assert.ok(uploads.some(body => JSON.parse(body).match.move_count === 1));
    assert.ok(uploads.every(body => !body.includes('outgoing-only')));
    const local = (await new AccountRepository('https://local.test').read('visitor')).local[match.id];
    assert.doesNotMatch(JSON.stringify(local), /outgoing-only/);
    assert.equal(store.actions.localTurnFeedback(), 'You learned outgoing-only-receipt.');
    await store.actions.revealLocal();
    assert.equal(store.actions.localTurnFeedback(), 'You learned outgoing-only-receipt.');
    store.actions.dismissLocalTurnFeedback();
    await store.actions.revealLocal();
    assert.equal(store.actions.localTurnFeedback(), null);
    await store.actions.replay(1);
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.doesNotMatch(JSON.stringify(store.actions.presentationMessage()), /outgoing-only/);
    await store.actions.replay(null);
    await store.actions.submitMove({cell:1});
    assert.equal(calls.length, 1);
    assert.equal(store.actions.localTurnFeedback(), 'You learned legacy.');

    const fresh = await store.actions.startPractice(fixture.id, {humans:2,computers:0});
    await store.actions.revealLocal();
    pause = new Promise<void>(resolve => { release = resolve; });
    const waiting = new Promise<void>(resolve => { entered = resolve; });
    const submitting = store.actions.submitMove({cell:0});
    await Promise.race([waiting, submitting.then(() => { throw new Error('Feedback was not invoked'); })]);
    store.actions.clearMatch();
    release();
    await submitting;
    assert.equal(store.actions.localTurnFeedback(), null);
    assert.equal((await new AccountRepository('https://local.test').read('visitor')).local[fresh.id].move_count, 0);

    await store.actions.selectMatch(online.id);
    await store.actions.submitMove({cell:0});
    assert.deepEqual(onlinePosts, [{move:{cell:0},expected_move_count:0}]);
    assert.equal(calls.length, 2);
    assert.equal(store.actions.localTurnFeedback(), null);

    const newPrivateTurn = async () => {
      await store.actions.startPractice(fixture.id, {humans:2,computers:0});
      await store.actions.revealLocal();
    };
    const acceptedWithoutFeedback = async () => {
      // Await the ordinary commit while the optional worker is still unresolved.
      await store.actions.submitMove({cell:0});
      const match = store.getSnapshot().selectedMatch!;
      assert.equal(match.move_count, 1);
      assert.equal(match.awaitingHandoff, true);
      assert.equal(store.actions.localTurnFeedback(), null);
    };

    entered = undefined;
    pause = undefined;
    await newPrivateTurn();
    const outgoingBeforeDeadline = outgoingViews;
    pauseBefore = new Promise<void>(resolve => { release = resolve; });
    await acceptedWithoutFeedback();
    assert.equal(outgoingViews, outgoingBeforeDeadline + 1);
    assert.equal(calls.length, 2);
    release();
    pauseBefore = undefined;
    await new Promise<void>(resolve => setImmediate(resolve));
    assert.equal(outgoingViews, outgoingBeforeDeadline + 1);
    assert.equal(calls.length, 2);

    await newPrivateTurn();
    pause = new Promise<void>(resolve => { release = resolve; });
    await acceptedWithoutFeedback();
    assert.equal(calls.length, 3);
    release();
    pause = undefined;
    await new Promise<void>(resolve => setImmediate(resolve));
    assert.equal(store.actions.localTurnFeedback(), null);

    await newPrivateTurn();
    projectionError = true;
    await acceptedWithoutFeedback();
    assert.equal(calls.length, 4);

    projectionError = false;
    await newPrivateTurn();
    await store.actions.submitMove({cell:2});
    assert.equal(calls.length, 5);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1))), {actor:0,next:1,before:{card:null},after:{card:'outgoing-only'}});
    assert.equal(store.actions.localTurnFeedback(), 'You learned outgoing-only-receipt.');
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, true);
  } finally {
    release();
    restore();
  }
});

test('projection feedback move selectors require a complete bounded scalar match', () => {
  const allows = (when: unknown, move: unknown) =>
    permitsProjectionFeedback({when_move:when as LocalProjectionFeedback['when_move'],after:{}},move);
  const move = {kind:'first',exact:true};
  assert.equal(allows({kind:'first',exact:true},move),true);
  assert.equal(allows({kind:'first',exact:1},move),false);
  assert.equal(allows([{kind:'first',exact:true},{kind:'second'}],move),true);
  assert.equal(allows([{kind:'first',exact:true},{kind:'second'}],{kind:'first',exact:false}),false);
  assert.equal(allows([{kind:'first'},{kind:'second'}],Object.create(move)),false);
  const boundary = '🙂'.repeat(80);
  const oversized = boundary + '🙂';
  assert.equal(allows([{[boundary]:boundary},{kind:'second'}],{[boundary]:boundary}),true);
  assert.equal(allows([{kind:'first',limit:Number.MAX_SAFE_INTEGER},{kind:'second'}],
    {kind:'first',limit:Number.MAX_SAFE_INTEGER}),true);
  assert.equal(allows([{kind:'first',exact:true},{kind:'second'}],{kind:'first',exact:1}),false);
  const invalid = ['', 1.5, Number.MAX_SAFE_INTEGER + 1, oversized, '\uD800'];
  for (const value of invalid) assert.equal(allows([{kind:'first'},{late:value}],move),false);
  for (const when of [[],[{kind:'first'}],Array.from({length:5},()=>({kind:'first'})),
    [{kind:'first'},{}],[{kind:'first'},{kind:null}],[{kind:'first'},{kind:{value:'second'}}],
    [{kind:'first'},{[oversized]:true}], [{kind:'first'},{'':true}],
    [{kind:'first'},{['\uD800']:true}], [{kind:'first'},Object.create({late:true})]]) {
    assert.equal(allows(when,move),false);
  }
});

test('branch-specific projection ignores an absent sibling and requires one eligible branch', () => {
  const own = {when_move:{cell:0},before:{target:['rows','$actor','$move:cell']},
    after:{target:['rows','$actor','$move:cell']}};
  const sibling = {when_move:{cell:1},before:{target:['rows','$next','$move:cell']},
    after:{target:['rows','$next','$move:cell']}};
  const config = {branches:[own,sibling]};
  const select = (cell: number, actor: number, before: unknown, after: unknown,
      options: LocalProjectionFeedbackConfig = config) =>
    localFeedbackInput(options,{cell},actor,1-actor,before,after);
  const before = {rows:[[null,null],[]]};
  const firstAfter = {rows:[['first',null],[]]};
  const secondAfter = {rows:[[null,'second'],[]]};
  const first = select(0,0,before,firstAfter);
  const second = select(1,1,before,secondAfter);
  assert.deepEqual(first && JSON.parse(JSON.stringify(first)),{actor:0,next:1,before:{target:null},after:{target:'first'}});
  assert.deepEqual(second && JSON.parse(JSON.stringify(second)),{actor:1,next:0,before:{target:null},after:{target:'second'}});
  assert.equal(select(0,1,before,firstAfter),null);
  assert.equal(select(2,0,before,firstAfter),null);
  assert.equal(select(0,0,before,firstAfter,{branches:[own,{...sibling,when_move:{cell:0}}]}),null);
  assert.equal(select(0,0,before,firstAfter,{branches:[own,{...sibling,after:{target:['']}}]}),null);
  assert.equal(permitsProjectionFeedback({branches:[own,{...sibling,when_move:{cell:0}}]},{cell:0}),false);
  assert.equal(permitsProjectionFeedback({branches:[own,{...sibling,after:{target:['']}}]},{cell:0}),false);
  for (const paths of [{after:{target:['rows','$unknown']}},{before:{target:['rows','$move:']}}]) {
    const malformed = {branches:[own,{...sibling,...paths}]};
    assert.equal(permitsProjectionFeedback(malformed,{cell:0}),false);
    assert.equal(select(0,0,before,firstAfter,malformed),null);
  }
  assert.equal(permitsProjectionFeedback({...config, when_move:{cell:0}, after:own.after},{cell:0}),false);
});

test('local branch feedback runs once per eligible accepted human turn and keeps the next actor covered', {timeout:5000}, async () => {
  browserStorage(true);
  const bundled = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const own = {when_move:{cell:0},before:{item:['rows','$actor','$move:cell']},
    after:{item:['rows','$actor','$move:cell']}};
  const sibling = {when_move:{cell:1},before:{item:['rows','$next','$move:cell']},
    after:{item:['rows','$next','$move:cell']}};
  const missing = {when_move:{cell:2},before:{item:['rows','$next','$move:cell']},
    after:{item:['rows','$next','$move:cell']}};
  const fixture = {...bundled,id:'branch-private-projection',all_state_public:false,
    match_display:{
      local_projection_feedback:{branches:[own,sibling,missing]},
      turn_feedback:[{string_key:'learned',when:{kind:'projection'},parameters:['item']}],
      feedback_strings:{en:{learned:'You learned {item}.'}},
    },
  };
  const restore = mockedFetch(url => url.pathname.startsWith('/games/'+fixture.id) ? fixture : undefined);
  const execute = testRuntime();
  const calls: unknown[] = [];
  const store = new PortalStore(async (...args) => {
    const result = await execute(...args);
    if (args[1] !== 'viewFor') return result;
    const players = (args[3] as {players:{id:string}[]}).players;
    const seat = players.findIndex(player => player.id === args[2][1]);
    const first = seat === 0 && result.board[0] === 0 ? 'actor-one-only' : null;
    const second = seat === 1 && result.board[1] === 1 ? 'actor-two-only' : null;
    return {...result,rows:[[first,second],[]]};
  }, undefined, undefined, async (_code,input) => {
    calls.push(input);
    return {kind:'projection',item:input.after.item};
  });
  try {
    await store.bootstrap('https://local.test');
    await store.actions.startPractice(fixture.id,{humans:2,computers:0});
    await store.actions.revealLocal();
    await store.actions.submitMove({cell:0});
    assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{actor:0,next:1,before:{item:null},after:{item:'actor-one-only'}}]);
    assert.equal(store.actions.localTurnFeedback(),'You learned actor-one-only.');
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff,true);
    assert.doesNotMatch(JSON.stringify(store.actions.presentationMessage()),/actor-one-only/);
    store.actions.dismissLocalTurnFeedback();
    await store.actions.revealLocal();
    assert.equal(store.actions.localTurnFeedback(),null);
    await store.actions.submitMove({cell:1});
    assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff,true);
    assert.equal(calls.length,2);
    assert.deepEqual(JSON.parse(JSON.stringify(calls[1])),{actor:1,next:0,before:{item:null},after:{item:'actor-two-only'}});
    assert.equal(store.actions.localTurnFeedback(),'You learned actor-two-only.');
    assert.doesNotMatch(JSON.stringify(store.actions.presentationMessage()),/actor-two-only/);
    store.actions.dismissLocalTurnFeedback();
    await store.actions.revealLocal();
    await store.actions.submitMove({cell:2});
    assert.equal(store.getSnapshot().selectedMatch!.move_count,3);
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff,true);
    assert.equal(store.actions.localTurnFeedback(),null);
    assert.equal(calls.length,2);
  } finally { restore(); }
});

test('projection feedback preserves selected field names in the presentation runtime', () => {
  const input = localFeedbackInput({
    when_move:{cell:0}, after:{['__proto__']:['item']},
  }, {cell:0}, 0, 1, {}, {item:'outgoing'});
  assert.ok(input);
  const ui = `const gameUI = {
    localTurnFeedback({after}) {
      return Object.hasOwn(after, '__proto__') ? {item:after['__proto__']} : null;
    }
  };`;
  const result = vm.runInNewContext(localFeedbackSource(ui, input), {}, {timeout:100});
  assert.deepEqual(JSON.parse(result), {item:'outgoing'});
});

test('projection feedback uses a bounded scalar result and never runs in ordinary presentation', () => {
  const input = {actor:0,next:1,before:{item:null},after:{item:'private'}};
  const run = (source: string) => JSON.parse(vm.runInNewContext(source, {}, {timeout:100}));
  const ui = `const gameUI={reduce(){return {scene:{}}},localTurnFeedback(){return {nested:{value:'private'}}}};`;
  assert.deepEqual(run(presentationSource(ui,{type:'state_changed',view:{}},null)), {scene:{}});
  assert.equal(run(localFeedbackSource(ui,input)), null);
  assert.equal(run(localFeedbackSource(ui.replace("{nested:{value:'private'}}","{item:'s'.repeat(81)}"),input)), null);
  assert.throws(() => run(localFeedbackSource(ui.replace("return {nested:{value:'private'}}","throw new Error('fixture failure')"),input)), /fixture failure/);
});

for (const [gameId, visibility] of [
  ['bundled-tictactoe', {all_state_public: true}],
  ['downloaded-public', {all_state_public: true}],
  ['shared-board-hidden-rules', {all_state_public: false, pass_and_play_handoff: false}],
] as const) test(`${gameId} matches skip handoff at opening, on turns and after restart`, async () => {
  browserStorage(true);
  // Restarts must share saved turns only within this case, even if a
  // previous store is still checkpointing its last turn.
  const base = `https://handoff-${gameId}.test`;
  const fixture = { ...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8')), id: gameId, ...visibility };
  const restore = mockedFetch(url => url.pathname.startsWith(`/games/${gameId}`) ? fixture : undefined);
  try {
    const runtime = testRuntime();
    const calls: string[] = [];
    const store = new PortalStore((...args) => {
      calls.push(args[1]);
      return runtime(...args);
    });
    await store.bootstrap(base);
    await store.actions.startPractice(gameId, { humans: 2, computers: 0 });
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, false);
    assert.equal(store.actions.presentationMessage().acting_for_player_index, 0);
    await store.actions.submitMove({ cell: 0 }); const id = store.getSnapshot().selectedMatch!.id;
    assert.equal(store.getSnapshot().selectedMatch!.awaitingHandoff, false);
    if (!visibility.all_state_public) assert.ok(calls.includes('viewFor'));
    const repository = new AccountRepository(base);
    await repository.mutate('visitor', data => { data.local[id].awaitingHandoff = true; });
    const restarted = new PortalStore(testRuntime()); await restarted.bootstrap(base);
    assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, false);
    assert.equal(restarted.actions.presentationMessage().acting_for_player_index, 1);
    await restarted.actions.replay(1); await restarted.actions.replay(null);
    await restarted.actions.submitMove({ cell: 1 });
    assert.equal(restarted.getSnapshot().selectedMatch!.move_count, 2);
    assert.equal(restarted.getSnapshot().selectedMatch!.awaitingHandoff, false);
  } finally { restore(); }
});
test('local-only launch loads accounts and resumes local play while making zero network calls', async () => {
  const saved=browserStorage(true); saved['game-platform.accounts.v1']=JSON.stringify([{id:'alice',password:'saved-credential',display_name:'Alice'}]); saved['game-platform.current-account.v1']='alice';
  const original=globalThis.fetch; let requests=0; globalThis.fetch=(async()=>{requests++;throw new Error('Unexpected network request');}) as typeof fetch;
  try {
    const store=new PortalStore(testRuntime()); await store.actions.bootstrap('https://must-not-contact.test',true); assert.equal(store.getSnapshot().ready,true); assert.equal(store.getSnapshot().network,false); assert.equal(store.getSnapshot().account!.id,'alice');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0}); await store.actions.submitMove({cell:4}); const id=store.getSnapshot().selectedMatch!.id; await store.actions.refresh(); await store.actions.refreshMatch();
    const restarted=new PortalStore(testRuntime()); await restarted.actions.bootstrap('https://must-not-contact.test',true); assert.equal(restarted.getSnapshot().selectedMatch!.id,id); assert.equal(restarted.getSnapshot().selectedMatch!.move_count,1); assert.equal(restarted.getSnapshot().network,false);
    await assert.rejects(restarted.actions.request('GET','/health'),/entirely on this device/); await assert.rejects(restarted.actions.guest('Unexpected guest'),/entirely on this device/); await assert.rejects(restarted.actions.browserLogin(),/entirely on this device/); assert.equal(requests,0);
  } finally {globalThis.fetch=original;}
});
test('native visitor loads login once and defers catalog requests until sign-in from an invite',async()=>{
  browserStorage();
  const calls:string[]=[];
  const restore=mockedFetch((url,init)=>{
    calls.push(url.pathname);
    if(url.pathname==='/auth/config')return {email_login_enabled:true};
    if(url.pathname==='/users'&&init.method==='POST'){
      assert.equal(JSON.parse(init.body as string).invite_token,'invitation-token');
      return {id:'new-guest',password:'synthetic-credential',display_name:'Guest'};
    }
  });
  try{
    const store=new PortalStore(testRuntime());
    await store.bootstrap('https://local.test',false,Promise.resolve('https://local.test/portal#invite=invitation-token'),true);
    assert.equal(store.getSnapshot().authConfigReady,true);
    assert.equal(store.getSnapshot().authConfig.email_login_enabled,true);
    assert.equal(calls.filter(path=>path==='/auth/config').length,1);
    assert.deepEqual(calls.filter(path=>path.startsWith('/games')||path.startsWith('/matches')),[]);
    await store.actions.guest('Guest');
    assert.equal(store.getSnapshot().account?.id,'new-guest');
    assert.ok(calls.includes('/games'));
  }finally{restore();}
});

test('initial URL attribution reaches signup before the route changes and is forgotten after login',async()=>{
  const saved=browserStorage();let signup:any=null;const restore=mockedFetch((url,init)=>{
    if(url.pathname==='/users'&&init.method==='POST'){signup={body:JSON.parse(init.body as string),headers:init.headers};return {id:'new-guest',password:'new-guest-credential',display_name:'Guest'};}
  });
  try{
    const store=new PortalStore(testRuntime());await store.actions.bootstrap('https://local.test',false,'https://local.test/portal?ref=12345&campaign=class-a#invite=invitation-token');
    await store.actions.rememberAttribution('https://local.test/portal#games');await store.actions.guest('Guest');
    assert.equal(signup.headers['X-Campaign-Code'],'class-a');assert.equal(signup.body.invited_by_user_id,undefined);assert.equal(signup.body.invite_token,'invitation-token');assert.equal(signup.body.campaign,undefined);
    assert.equal(saved['game-platform.invited-by.v1'],undefined);assert.equal(saved['game-platform.invite-token.v1'],undefined);assert.equal(saved['game-platform.experiment-campaign.v1'],'class-a');
  }finally{restore();}
});
test('ordinary match attribution reaches every signup method and reopens the match with authenticated headers',async()=>{
  for(const method of ['guest','google','email','phone'] as const){
    const saved=browserStorage();saved['game-platform.invited-by.v1']='retired-inviter';let signup:any=null;const matchReads:{account:string;linkOpen:string|undefined}[]=[];
    const match={id:'shared-match',game_id:'bundled-tictactoe',game_version:1,match_kind:'multiplayer',owner_user_id:'host',players:[{id:'host',user_id:'host',kind:'human',player_index:0}],status:'waiting_for_players',state:null,turn_of_player_indices:null,move_count:0,created_at:'2026-01-01T00:00:00Z'};
    const restore=mockedFetch((url,init)=>{
      if(init.method==='POST'&&(url.pathname==='/users'||url.pathname==='/auth/google'||url.pathname.endsWith('/verify'))){signup=JSON.parse(init.body as string);return {id:'new-account',password:'new-credential',display_name:'Player'};}
      if(url.pathname==='/matches/shared-match'){matchReads.push({account:(init.headers as Record<string,string>)['X-User-Id']||'anonymous',linkOpen:(init.headers as Record<string,string>)['X-Link-Open']});return match;}
    });
    try{
      const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test',false,'https://local.test/portal?ref=12345#match=shared-match');await store.actions.selectMatch('shared-match');
      if(method==='guest')await store.actions.guest('Player');else if(method==='google')await store.actions.google('synthetic-token');else await store.actions.verifyCode(method,'verification','123456');
      assert.equal(signup.invite_match_id,'shared-match');assert.equal(signup.invite_token,undefined);assert.equal(signup.invited_by_user_id,undefined);assert.equal(saved['game-platform.invited-by.v1'],undefined);assert.equal(saved['game-platform.invite-match.v1'],undefined);
      assert.equal(store.getSnapshot().selectedMatch?.id,'shared-match');assert.equal(matchReads.at(-1)?.account,'new-account');assert.equal(matchReads.at(-1)?.linkOpen,'0');assert.equal(matchReads.filter(read=>read.linkOpen==='1').length,1);
    }finally{restore();}
  }
});

test('bootstrap removes retired personal codes from cached accounts while retaining the saved login',async()=>{
  const saved=browserStorage();saved['game-platform.accounts.v1']=JSON.stringify([{id:'saved-account',password:'saved-password',display_name:'Saved',referral_code:'12345'}]);saved['game-platform.current-account.v1']='saved-account';saved['game-platform.invited-by.v1']='retired-inviter';const restore=mockedFetch();
  try{const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');assert.equal(store.getSnapshot().account?.id,'saved-account');assert.equal(Object.hasOwn(store.getSnapshot().account!,'referral_code'),false);assert.equal(JSON.parse(saved['game-platform.accounts.v1'])[0].referral_code,undefined);assert.equal(saved['game-platform.invited-by.v1'],undefined);}finally{restore();}
});

test('phone verification validates local numbers and preserves explicit country codes for voice delivery',async()=>{
  browserStorage();
  const requests:unknown[]=[];
  const restore=mockedFetch((url,init)=>{
    if(url.pathname==='/auth/phone/start'){
      requests.push(JSON.parse(init.body as string));
      return {verification_id:'synthetic-code'};
    }
  });
  try{
    const store=new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await assert.rejects(store.actions.requestCode('phone','123','sms','GB'),/country code/);
    await assert.rejects(store.actions.requestCode('phone','020 7946 0958','sms'),/country code/);
    assert.deepEqual(requests,[]);
    const result=await store.actions.requestCode('phone','020 7946 0958','sms','GB');
    assert.equal(result.phone_number,'+442079460958');
    await store.actions.requestCode('phone','+1 (202) 555-0123','call','GB');
    await store.actions.requestCode('phone','+44 20 7946 0958','sms');
    assert.deepEqual(requests,[
      {phone_number:'+442079460958',delivery_method:'sms'},
      {phone_number:'+12025550123',delivery_method:'call'},
      {phone_number:'+442079460958',delivery_method:'sms'},
    ]);
  }finally{restore();}
});

test('a newer live update can resume after the last painted frame with each recovered turn', async () => {
  browserStorage();
  const match={id:'remote-batch',game_id:'bundled-tictactoe',game_version:1,owner_user_id:'alice',status:'ongoing',
    players:['alice','bob'].map((id,player_index)=>({id,user_id:id,kind:'human',player_index})),created_at:'2026-01-01T00:00:00Z'};
  const moves=Array.from({length:4},(_,i)=>({move_number:i+1,player_index:i%2,new_state:{step:i+1},next_turn_player_indices:[(i+1)%2]}));
  let count=2;
  const restore=mockedFetch(url=>{
    if(url.pathname==='/matches/remote-batch')return {...match,move_count:count,state:moves[count-1].new_state,
      last_move_player_index:moves[count-1].player_index,turn_of_player_indices:moves[count-1].next_turn_player_indices};
    if(url.pathname==='/matches/remote-batch/moves')return moves.slice(0,count);
  });
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await store.actions.selectMatch(match.id);
    // The first two observations come from history, then two single-update appends.
    count=3;await store.actions.refreshMatch();
    count=4;await store.actions.refreshMatch();
    const live=store.actions.presentationMessage();
    const steps=presentationSteps({...live,move_count:0},live,store.actions.presentationHistory());
    assert.deepEqual(steps.map(step=>[step.move_count,step.last_move_player_index,step.turn_of_player_index,
      step.turn_of_player_indices,step.acting_for_player_index]),[[1,0,1,[1],null],[2,1,0,[0],null],[3,0,1,[1],null]]);
    assert.deepEqual(live.presentation_history,moves.map(move=>({view:move.new_state,move_count:move.move_number,last_move_player_index:move.player_index})));
  } finally {restore();}
});

test('rapid remote replay choices discard late responses, preserve the historical actor, and retry a timeout', async t => {
  browserStorage(); const bundled=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const match={id:'remote',game_id:bundled.id,game_version:1,owner_user_id:'alice',players:[{id:'alice',user_id:'alice',kind:'human',player_index:0},{id:'bob',user_id:'bob',kind:'human',player_index:1}],status:'ongoing',state:{step:2},turn_of_player_indices:[0],move_count:2,created_at:'2026-01-01T00:00:00Z'};
  const moves=[{move_number:1,player_index:0,new_state:{step:1},next_turn_player_indices:[1]},{move_number:2,player_index:1,new_state:{step:2},next_turn_player_indices:[0]}];
  const gates=new Map<string,{promise:Promise<unknown>;resolve:(value:any)=>void}>(); const addGate=(key:string)=>{let resolve!:(value:any)=>void;const promise=new Promise(value=>{resolve=value;});gates.set(key,{promise,resolve});}; addGate('0');addGate('1');
  let fetchTimedOut=false,attempts=0,started!:()=>void;
  const restore=mockedFetch((url,init)=>{
    if(url.pathname==='/storage/capabilities')return {pagination:true};
    if(url.pathname==='/matches/remote')return match;
    if(url.pathname==='/v2/matches/remote/history'){
      if(url.searchParams.get('limit')!=='1')return {items:moves,total:2,initial_state:{step:0},initial_turn_player_indices:[0]};
      if(!fetchTimedOut)return gates.get(url.searchParams.get('start')!)!.promise;
      if(++attempts>1)return response(1);
      return new Promise((_resolve,reject)=>{
        init.signal!.addEventListener('abort',()=>reject(new Error('Fetch request has been canceled')),{once:true});
        started();
      });
    }
    if(url.pathname.startsWith('/v2/'))return {items:[],next_cursor:null};
  });
  const response=(index:number)=>({items:[moves[index]],total:2,initial_state:{step:0},initial_turn_player_indices:[0]});
  try {
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.selectMatch('remote');
    assert.deepEqual(store.actions.presentationHistory().map(item=>item.turn_of_player_indices),[[1],[0]]);
    const old=store.actions.replay(1),latest=store.actions.replay(2);gates.get('1')!.resolve(response(1));await latest;gates.get('0')!.resolve(response(0));await old;
    assert.equal(store.getSnapshot().replayIndex,2);assert.equal(store.actions.presentationMessage().state.step,2);assert.equal(store.actions.presentationMessage().last_move_player_index,1);
    addGate('0');const pending=store.actions.replay(1);await store.actions.replay(null);gates.get('0')!.resolve(response(0));await pending;assert.equal(store.getSnapshot().replayIndex,null);
    fetchTimedOut=true;
    t.mock.timers.enable({apis:['setTimeout']});
    const firstRead=new Promise<void>(resolve=>{started=resolve;});
    const replay=store.actions.replay(2);
    await firstRead;
    t.mock.timers.tick(8000);
    assert.equal(await replay,2);
    assert.equal(attempts,2);
  } finally {t.mock.timers.reset();restore();}
});
test('history begun during a delayed account-storage transition never enters the new account cache', async () => {
  const saved=browserStorage();saved['game-platform.accounts.v1']=JSON.stringify([{id:'alice',password:'alice-secret',display_name:'Alice'},{id:'bob',password:'bob-secret',display_name:'Bob'}]);saved['game-platform.current-account.v1']='alice';
  const bundled=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const match={id:'private',game_id:bundled.id,game_version:1,owner_user_id:'alice',players:[{id:'alice',user_id:'alice',kind:'human',player_index:0},{id:'bob',user_id:'bob',kind:'human',player_index:1}],status:'ongoing',state:{secret:'alice-private-current'},turn_of_player_indices:[0],move_count:2,created_at:'2026-01-01T00:00:00Z'};
  const moves=[{move_number:1,player_index:0,new_state:{secret:'alice-private-history'},next_turn_player_indices:[1]},{move_number:2,player_index:1,new_state:match.state,next_turn_player_indices:[0]}];
  let finishWrite!:()=>void,finishHistory!:(value:any)=>void;const writeGate=new Promise<void>(resolve=>{finishWrite=resolve;}),historyGate=new Promise(resolve=>{finishHistory=resolve;});let initiatingAccount='';
  const restore=mockedFetch((url,init)=>{
    if(url.pathname==='/storage/capabilities')return {pagination:true};
    if(url.pathname==='/matches/private')return match;
    if(url.pathname==='/v2/matches/private/history'){
      if(url.searchParams.get('limit')==='1'){initiatingAccount=(init.headers as any)['X-User-Id'];return historyGate;}
      return {items:moves,total:2,initial_state:null,initial_turn_player_indices:[0]};
    }
    if(url.pathname.startsWith('/v2/'))return {items:[],next_cursor:null};
  });
  try{
    const store=new PortalStore(testRuntime(),undefined,async id=>{if(id==='bob')await writeGate;saved['game-platform.current-account.v1']=id;});
    await store.bootstrap('https://local.test');await store.actions.selectMatch('private');
    const switching=store.actions.switchAccount('bob');assert.equal(store.getSnapshot().account!.id,'alice');
    const late=assert.rejects(store.actions.replay(1),/Account changed/);finishWrite();await switching;assert.equal(store.getSnapshot().account!.id,'bob');
    finishHistory({items:[moves[0]],total:2,initial_state:null,initial_turn_player_indices:[0]});await late;
    assert.equal(initiatingAccount,'alice');assert.equal(store.getSnapshot().history,null);assert.equal(store.getSnapshot().selectedMatch,null);
    const bob=await new AccountRepository('https://local.test').read('bob');assert.equal(Object.keys(bob.responses).some(path=>path.includes('/private/history')),false);assert.doesNotMatch(JSON.stringify(bob),/alice-private-history/);
  }finally{restore();}
});
test('an earlier delayed account switch cannot replace a newer selection or persisted choice', async()=>{
  const saved=browserStorage();saved['game-platform.accounts.v1']=JSON.stringify(['alice','bob','charlie'].map(id=>({id,password:id,display_name:id})));saved['game-platform.current-account.v1']='alice';
  let release!:()=>void;const gate=new Promise<void>(resolve=>{release=resolve;});
  const store=new PortalStore(testRuntime(),undefined,async id=>{if(id==='bob')await gate;saved['game-platform.current-account.v1']=id;});await store.bootstrap('https://local.test',true);
  const older=assert.rejects(store.actions.switchAccount('bob'),/Account changed/);await Promise.resolve();await Promise.resolve();const latest=store.actions.switchAccount('charlie');release();await latest;await older;
  assert.equal(store.getSnapshot().account!.id,'charlie');assert.equal(saved['game-platform.current-account.v1'],'charlie');
});

test('inline reward reads reject without publishing or clearing a global error',async()=>{
  browserStorage(true);
  const store=new PortalStore(testRuntime());
  await store.actions.bootstrap('https://local.test',true);
  await assert.rejects(store.actions.request('GET','/me/record',undefined,'inline'),/entirely on this device/);
  assert.equal(store.getSnapshot().error,null);
  await assert.rejects(store.actions.request('GET','/users/me/store'),/entirely on this device/);
  const banner=store.getSnapshot().error;
  assert.match(banner||'',/entirely on this device/);
  const published:(string|null)[]=[];
  const stop=store.subscribe(()=>published.push(store.getSnapshot().error));
  try{
    await assert.rejects(store.actions.request('GET','/users/me/store/collections',undefined,'inline'),/entirely on this device/);
    assert.equal(store.getSnapshot().error,banner);
    assert.ok(published.every(value=>value===banner));
  }finally{stop();}
});

test('a late API failure cannot publish the previous account private error to the next account',async()=>{
  const saved=browserStorage();
  saved['game-platform.accounts.v1']=JSON.stringify(['alice','bob'].map(id=>({id,password:`${id}-secret`,display_name:id})));
  saved['game-platform.current-account.v1']='alice';
  let release!:()=>void,started!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;}),begin=new Promise<void>(resolve=>{started=resolve;});
  const restore=mockedFetch(async(url,init)=>{
    if(url.pathname==='/private-action'){
      assert.equal((init.headers as any)['X-User-Id'],'alice');started();await gate;
      throw new ApiError(400,'alice-private-error-and-hand');
    }
  });
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    const pending=store.actions.request('POST','/private-action');
    await begin;await store.actions.switchAccount('bob');release();
    await assert.rejects(pending,/Account changed/);
    assert.equal(store.getSnapshot().account!.id,'bob');
    assert.doesNotMatch(store.getSnapshot().error||'',/alice-private/);
  }finally{restore();}
});
test('starter package runs through shared practice and persists a legal move', async () => {
  browserStorage(true);
  const source = JSON.parse(readFileSync(new URL('../../../games/declarative/tictactoe.json', import.meta.url), 'utf8'));
  const game = { ...source, id: 'practice-fixture', version: 4, renderer_type: 'declarative', game_schemas: Object.fromEntries(['state','move','view'].map(key => [key, source.unit_tests[`${key}_schema`]])) };
  const restore = mockedFetch(url => url.pathname === '/games/practice-fixture' ? game : undefined);
  try {
    const runtime = testRuntime(); const store = new PortalStore(runtime); await store.bootstrap('https://local.test');
    await store.actions.startPractice(game.id, { humans: 2, computers: 0 });
    const before = store.getSnapshot().selectedMatch!; const actor = before.turn_of_player_indices![0];
    const ctx = { players: before.players.map(p => ({ id: p.id, kind: p.kind, display_name: p.name, max_loss: 0, active: true })), pot: 0, move_count: before.move_count };
    const move = await runtime(game, 'randomMove', [before.logicState, before.players[actor].id], ctx, (before.practiceSeed + before.move_count) >>> 0, Date.parse(before.created_at));
    await store.actions.submitMove(move); const after = store.getSnapshot().selectedMatch!;
    assert.equal(after.move_count, 1); assert.equal(after.game_version, 4); assert.notDeepEqual(after.logicState, before.logicState);
    const restarted = new PortalStore(runtime); await restarted.bootstrap('https://local.test');
    assert.deepEqual(restarted.getSnapshot().selectedMatch!.state, after.state); assert.equal(restarted.getSnapshot().game!.version, 4);
  } finally { restore(); }
});
test('an open local match can move with its exact in-memory rules after a cache miss', async () => {
  browserStorage(true);
  const game = {...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'local-package-miss',version:7};
  const path = `/games/${game.id}/versions/${game.version}`;
  let downloads = 0;
  const restore = mockedFetch(url => {
    if (url.pathname === `/games/${game.id}` || url.pathname === path) {
      downloads++;
      return game;
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const match = await store.actions.startPractice(game.id,{humans:2,computers:0});
    const repo = new AccountRepository('https://local.test');
    await repo.mutate('visitor', data => {delete data.responses[path];});
    assert.equal((await repo.read('visitor')).responses[path],undefined);
    await store.actions.submitMove({cell:0});
    assert.equal(store.getSnapshot().selectedMatch?.move_count,1);
    const saved = await repo.read('visitor');
    assert.equal(saved.local[match.id].move_count,1);
    assert.equal(saved.responses[path].version,game.version);
    assert.equal(downloads,1);
  } finally {restore();}
});
test('poll refresh preserves already loaded pages and their next cursor', async () => {
  browserStorage();
  const game = (id: number) => ({ id: String(id), name: `Game ${id}`, description: '', version: 1, allowed_player_counts: [2] });
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return { pagination: true };
    if (url.pathname === '/v2/games') return url.searchParams.get('cursor') === 'next' ? { items: Array.from({ length: 25 }, (_, i) => game(i + 50)), next_cursor: 'last' } : { items: Array.from({ length: 50 }, (_, i) => game(i)), next_cursor: 'next' };
    if (url.pathname.startsWith('/v2/')) return { items: [], next_cursor: null };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); assert.equal(store.getSnapshot().games.length, 50);
    await store.actions.loadMore('games'); assert.equal(store.getSnapshot().games.length, 75); assert.equal(store.getSnapshot().cursors.games, 'last');
    await store.actions.refresh(); assert.equal(store.getSnapshot().games.length, 75); assert.equal(store.getSnapshot().cursors.games, 'last');
    await store.actions.searchGames('new'); assert.equal(store.getSnapshot().games.length, 50); assert.equal(store.getSnapshot().cursors.games, 'next');
  } finally { restore(); }
});
test('slow poll cache cannot roll back a confirmed newer state or replace queued base', async () => {
  browserStorage(); const repository = new AccountRepository('https://local.test');
  await repository.cache('alice', '/matches/m', { id: 'm', move_count: 3, state: 'confirmed' });
  const result = await repository.cache('alice', '/matches/m', { id: 'm', move_count: 2, state: 'stale' }); assert.equal(result.state, 'confirmed');
  await repository.mutate('alice', data => { data.queues.m = [{ requestId: 'stable', body: { move: {}, expected_move_count: 3 }, baseState: 'confirmed', baseTurn: [0] }]; });
  await repository.cache('alice', '/matches/m', { id: 'm', move_count: 4, state: 'remote while queued' }); assert.equal((await repository.read('alice')).responses['/matches/m'].state, 'confirmed');
  await repository.mutate('alice',data=>{delete data.queues.m;data.conflicts.m={message:'Archived intent needs review'};});
  await repository.cache('alice','/matches/m',{id:'m',move_count:5,state:'remote while conflicted'});assert.equal((await repository.read('alice')).responses['/matches/m'].state,'confirmed');
});
test('opening a game URL synchronously detaches the restored match before its package download', async () => {
  browserStorage(true); let finish!: (value: any) => void; const download = new Promise(resolve => { finish = resolve; });
  const restore = mockedFetch(url => url.pathname === '/games/new-game' ? download : undefined);
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0 });
    const pinned = store.getSnapshot().game!; await store.actions.loadHistory(); await store.actions.replay(0);
    const opening = store.actions.selectGame('new-game');
    assert.equal(store.getSnapshot().selectedMatch, null); assert.equal(store.getSnapshot().game, null); assert.equal(store.getSnapshot().history, null); assert.equal(store.getSnapshot().replayIndex, null);
    finish({ ...pinned, id: 'new-game', version: 6 }); await opening;
    assert.equal(store.getSnapshot().game!.id, 'new-game'); assert.equal(store.getSnapshot().selectedMatch, null); assert.equal((await new AccountRepository('https://local.test').read('visitor')).selectedId, null);
    const restarted = new PortalStore(testRuntime()); await restarted.bootstrap('https://local.test'); assert.equal(restarted.getSnapshot().selectedMatch, null);
  } finally { restore(); }
});
test('a game-specific service outage leaves the next catalog selection online', async () => {
  browserStorage();
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const restore = mockedFetch(url => {
    if (url.pathname === '/games/unavailable') throw new ApiError(503, 'Service unavailable');
    if (url.pathname === '/games/available') return {...fixture, id:'available', version:1};
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await assert.rejects(store.actions.selectGame('unavailable'), error => error instanceof ApiError && error.status === 503);
    assert.equal(store.getSnapshot().network, true);
    assert.equal(store.getSnapshot().selectedGameLoading, false);
    await store.actions.selectGame('available');
    assert.equal(store.getSnapshot().game?.id, 'available');
  } finally { restore(); }
});
test('an unavailable game link returns to the catalog after detaching an old match', async () => {
  browserStorage(true); const restore = mockedFetch(url => { if (url.pathname === '/games/missing') throw new ApiError(404, 'Game not found'); });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0 });
    await store.actions.selectGame('missing');
    const snapshot = store.getSnapshot();
    assert.match(snapshot.error ?? '', /This game is unavailable/);
    assert.equal(snapshot.selectedMatch, null); assert.equal(snapshot.game, null); assert.equal(snapshot.selectedGameId, null); assert.equal(snapshot.history, null); assert.equal((await new AccountRepository('https://local.test').read('visitor')).selectedId, null);
  } finally { restore(); }
});
test('a deleted game cannot open from the catalog, but its pinned match still opens', async () => {
  browserStorage(true);
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json', import.meta.url), 'utf8'));
  const game = {...fixture, id: 'deleted-game', version: 1, deleted: true};
  const match = {id: 'historical-match', game_id: game.id, game_version: game.version,
    players: [], status: 'over', state: {}, turn_of_player_indices: null, move_count: 1};
  const restore = mockedFetch(url => {
    if (url.pathname === '/matches/historical-match') return match;
    if (['/games/deleted-game', '/games/deleted-game/versions/1'].includes(url.pathname)) return game;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    await store.actions.selectGame(game.id);
    assert.equal(store.getSnapshot().game, null);
    assert.equal(store.getSnapshot().error, game.name + ' was removed from the catalog. Choose another game.');
    await assert.rejects(store.actions.startPractice(game.id), /Game not found/);
    await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().selectedMatch!.id, match.id);
    assert.equal(store.getSnapshot().game!.version, 1);
  } finally {restore();}
});
test('a missing version of a remembered match cannot block cold-start readiness', async () => {
  browserStorage();
  const base = 'https://local.test', repository = new AccountRepository(base);
  const match = {id:'remembered',game_id:'withdrawn',game_version:4,players:[],status:'ongoing',move_count:0};
  const packagePath = '/games/withdrawn/versions/4';
  await repository.mutate('visitor', data => {
    data.selectedId = match.id;
    data.responses['/matches/remembered'] = match;
    data.responses[packagePath] = {id:'withdrawn',version:4};
  });
  let available = false;
  const source = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const catalog = [{id:'another-game',name:'Another game',version:1}];
  const restore = mockedFetch(url => {
    if(url.pathname === '/matches/remembered') return match;
    if(url.pathname === packagePath || url.pathname === '/matches/remembered/game') {
      if(available) return {...source,id:'withdrawn',version:4};
      throw new ApiError(404,'game version not found');
    }
    if(url.pathname === '/games') return catalog;
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap(base);
    const snapshot = store.getSnapshot();
    assert.equal(snapshot.ready,true);
    assert.equal(snapshot.account,null);
    assert.equal(snapshot.selectedMatch,null);
    assert.equal(snapshot.selectedGameId,null);
    assert.deepEqual(snapshot.games.map(game => game.id),['another-game']);
    assert.match(snapshot.error ?? '', /This game is unavailable/);
    assert.deepEqual((await repository.read('visitor')).responses['/matches/remembered'],match);
    available = true;
    await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().game?.version,4);
    assert.equal(store.getSnapshot().error,null);
  } finally { restore(); }
});
for (const via of ['start', 'poll'] as const) test(`a lobby changing rules via ${via} never renders the started board with the old package`, async () => {
  browserStorage(true);
  const fixture = JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  const lobby: Match = {id:'updated-lobby', game_id:'updated-rules', game_version:1, owner_user_id:'visitor',
    match_kind:'multiplayer', status:'waiting_for_players', state:null, turn_of_player_indices:null,
    players:['visitor','guest'].map((id,player_index)=>({id,user_id:id,player_index,kind:'human' as const,active:true})),
    move_count:0, created_at:'2026-12-01T00:00:00Z'};
  const started = {...lobby, game_version:2, status:'ongoing', state:{board:[]}, turn_of_player_indices:[0]};
  const restore = mockedFetch(url => {
    if (url.pathname === '/matches/updated-lobby/start' || url.pathname === '/matches/updated-lobby') return started;
    if (url.pathname === '/games/updated-rules/versions/1') return {...fixture,id:lobby.game_id,version:1};
    if (url.pathname === '/games/updated-rules/versions/2') return {...fixture,id:lobby.game_id,version:2};
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.actions.bootstrap('https://local.test');
    await store.actions.selectMatch(lobby.id, lobby);
    assert.equal(store.getSnapshot().game?.version, 1);
    const versions = new Set<number|null>();
    const unsubscribe = store.subscribe(() => {
      const {selectedMatch, game} = store.getSnapshot();
      if (selectedMatch?.status === 'ongoing') versions.add(game?.version ?? null);
    });
    if (via === 'start') await store.actions.matchAction('start');
    else await store.actions.refreshMatch();
    unsubscribe();
    assert.equal(store.getSnapshot().selectedMatch?.game_version, 2);
    assert.equal(store.getSnapshot().game?.version, 2);
    assert.deepEqual([...versions], [null, 2]);
  } finally {restore();}
});

test('match polling reuses prepared artwork until the pinned game version changes',async()=>{
  browserStorage();
  const source=JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8'));
  let version=1;
  const downloads:string[]=[];
  const restore=mockedFetch(url=>{
    if(url.pathname==='/matches/opening')return {id:'opening',game_id:'paired-game',game_version:version,
      players:[],status:'ongoing',turn_of_player_indices:[0],move_count:0};
    if(url.pathname.startsWith('/games/paired-game/versions/')){
      downloads.push(url.pathname);
      return {...source,id:'paired-game',version};
    }
  });
  try {
    const store=new PortalStore();
    await store.bootstrap('https://local.test');
    await store.actions.selectMatch('opening');
    const artwork=store.getSnapshot().game!.declarative_ui;
    await store.refreshMatch();
    assert.strictEqual(store.getSnapshot().game!.declarative_ui,artwork);
    version=2;
    await store.refreshMatch();
    assert.equal(store.getSnapshot().game!.version,2);
    assert.notStrictEqual(store.getSnapshot().game!.declarative_ui,artwork);
    assert.deepEqual(downloads,['/games/paired-game/versions/1','/games/paired-game/versions/2']);
  } finally {restore();}
});
test('visitors load an unpublished match’s pinned package and keep it for offline reopening',async()=>{
  browserStorage();
  const game={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'withdrawn-game',version:7};
  const match={id:'public-archive',game_id:game.id,game_version:game.version,owner_user_id:'host',players:[],status:'ongoing',state:{board:[]},turn_of_player_indices:[0],move_count:0};
  const paths:string[]=[];
  const restore=mockedFetch((url,init)=>{
    paths.push(url.pathname);
    if(url.pathname===`/matches/${match.id}`)return match;
    if(url.pathname===`/games/${game.id}/versions/7`||url.pathname===`/games/${game.id}`)throw new ApiError(404,'Game version not found');
    if(url.pathname===`/matches/${match.id}/game`){assert.equal((init.headers as any)['X-User-Id'],undefined);assert.equal(url.search,'');return game;}
  });
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await store.actions.selectMatch(match.id);
    assert.equal(store.getSnapshot().account,null);assert.equal(store.getSnapshot().game!.id,game.id);assert.equal(store.getSnapshot().game!.version,7);
    assert.ok(paths.includes(`/matches/${match.id}/game`));
    const saved=await new AccountRepository('https://local.test').read('visitor');assert.equal(saved.responses[`/games/${game.id}/versions/7`].id,game.id);
    const before=paths.length,offline=new PortalStore(testRuntime());await offline.bootstrap('https://local.test',true);await offline.actions.selectMatch(match.id);
    assert.equal(offline.getSnapshot().game!.version,7);assert.equal(paths.length,before);
    const packageCalls=paths.filter(path=>path===`/matches/${match.id}/game`).length;
    await store.actions.selectGame(game.id);
    assert.equal(store.getSnapshot().selectedGameId,null);
    assert.match(store.getSnapshot().error ?? '',/This game is unavailable/);
    assert.equal(paths.filter(path=>path===`/matches/${match.id}/game`).length,packageCalls);
  }finally{restore();}
});
for(const mismatch of [{id:'another-game',version:7},{id:'withdrawn-game',version:8}])test(`a match package with the wrong ${mismatch.id==='another-game'?'identity':'version'} cannot replace its pinned game`,async()=>{
  browserStorage();const game={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),...mismatch};
  const restore=mockedFetch(url=>{
    if(url.pathname==='/matches/public-archive')return {id:'public-archive',game_id:'withdrawn-game',game_version:7,players:[],status:'ongoing',turn_of_player_indices:[0],move_count:0};
    if(url.pathname==='/games/withdrawn-game/versions/7')throw new ApiError(404,'Game version not found');
    if(url.pathname==='/matches/public-archive/game')return game;
  });
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');await assert.rejects(store.actions.selectMatch('public-archive'),/wrong version/);
    assert.equal(store.getSnapshot().game,null);assert.equal((await new AccountRepository('https://local.test').read('visitor')).responses['/games/withdrawn-game/versions/7'],undefined);
  }finally{restore();}
});
test('opening another match never pairs its private view with the previous game package', async () => {
  browserStorage(true);
  let release!: (value: any) => void, started!: () => void;
  const download = new Promise(resolve => { release = resolve; });
  const downloading = new Promise<void>(resolve => { started = resolve; });
  const restore = mockedFetch(url => {
    if (url.pathname === '/matches/other') return { id: 'other', game_id: 'other-game', game_version: 3, players: [], status: 'ongoing', state: { private: 'other game view' }, turn_of_player_indices: [0], move_count: 1 };
    if (url.pathname === '/games/other-game/versions/3') { started(); return download; }
  });
  let opening: Promise<unknown> | undefined;
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0 });
    const previous = store.getSnapshot().game!;
    opening = store.actions.selectMatch('other'); await downloading;
    try {
      assert.equal(store.getSnapshot().selectedMatch!.id, 'other');
      assert.equal(store.getSnapshot().game, null, 'a pending package must not expose another game reducer to this view');
    } finally { release({ ...previous, id: 'other-game', version: 3 }); await opening; }
    assert.equal(store.getSnapshot().game!.id, 'other-game');
  } finally { restore(); }
});
test('a delayed removePlayer response cannot reopen a match after navigation', async () => {
  browserStorage(); let release!: (value: any) => void;
  const response = new Promise(resolve => { release = resolve; });
  const match = (id: string) => ({ id, game_id: 'bundled-tictactoe', game_version: 1, players: [], status: 'waiting_for_players', state: null, turn_of_player_indices: [], move_count: 0 });
  const restore = mockedFetch((url, init) => {
    if (init.method === 'DELETE') return response;
    if (url.pathname === '/matches/first') return match('first');
    if (url.pathname === '/matches/second') return match('second');
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch('first');
    const pending = store.actions.removePlayer('someone');
    await store.actions.selectMatch('second'); release(match('first')); await pending;
    assert.equal(store.getSnapshot().selectedMatch!.id, 'second');
  } finally { restore(); }
});
test('a missing archived history frame cannot be presented as the live board', async () => {
  browserStorage();
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return { pagination: true };
    if (url.pathname.startsWith('/v2/') && !url.pathname.endsWith('/history')) return { items: [], next_cursor: null };
    if (url.pathname === '/matches/archived') return { id: 'archived', game_id: 'bundled-tictactoe', game_version: 1, players: [], status: 'ongoing', state: { private: 'live view' }, turn_of_player_indices: [0], move_count: 4 };
    if (url.pathname === '/v2/matches/archived/history') return { items: [], total: 4, initial_state: {}, initial_turn_player_indices: [0] };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch('archived');
    await assert.rejects(store.actions.replay(2), /history.*(?:unavailable|not available)/i);
    assert.equal(store.getSnapshot().replayIndex, null);
  } finally { restore(); }
});
test('hiding an online match cannot silently discard its durable pending move', async () => {
  browserStorage(); const restore = mockedFetch();
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test', true);
    const repository = new AccountRepository('https://local.test');
    const pending = { requestId: 'original-retry-key', body: { move: { cell: 4 }, expected_move_count: 0 }, baseState: {}, baseTurn: [0] };
    await repository.mutate('visitor', data => { data.responses['/matches/pending'] = { id: 'pending', game_id: 'game', game_version: 1 }; data.queues.pending = [pending]; });
    await store.actions.refresh();
    await assert.rejects(store.actions.archiveMatch('pending'), /pending action|sync/i);
    const saved = await repository.read('visitor'); assert.deepEqual(saved.queues.pending, [pending]); assert.equal(saved.archivedMatches.length, 0);
  } finally { restore(); }
});

for (const scenario of [
  { name: 'finished host', status: 'over', account: 'alice', active: true, method: 'DELETE', suffix: '', removes: true },
  { name: 'finished guest', status: 'over', account: 'bob', active: true, method: 'DELETE', suffix: '', removes: true },
  { name: 'finished departed guest', status: 'over', account: 'bob', active: false, method: 'DELETE', suffix: '', removes: true },
  { name: 'waiting host', status: 'waiting_for_players', account: 'alice', active: true, method: 'DELETE', suffix: '', removes: true },
  { name: 'waiting guest', status: 'waiting_for_players', account: 'bob', active: true, method: 'POST', suffix: '/leave', removes: true },
  { name: 'ongoing guest', status: 'ongoing', account: 'bob', active: true, method: 'POST', suffix: '/playerLeft', removes: false },
]) test(`Leave match handles a ${scenario.name}`, async () => {
  const saved = browserStorage();
  saved['game-platform.accounts.v1'] = JSON.stringify([{ id: scenario.account, password: 'synthetic-secret', display_name: scenario.account }]);
  saved['game-platform.current-account.v1'] = scenario.account;
  const match = {
    id: 'leave-me', game_id: 'bundled-tictactoe', game_version: 1, owner_user_id: 'alice', status: scenario.status,
    players: [{ id: 'alice', user_id: 'alice', kind: 'human', player_index: 0 }, { id: 'bob', user_id: 'bob', kind: 'human', player_index: 1, active: scenario.active }],
    state: {}, turn_of_player_indices: scenario.status === 'over' ? null : [0], move_count: 0, created_at: '2026-01-01T00:00:00Z',
  };
  const other = { ...match, id: 'keep-me' };
  const result = { ...match, status: 'over', turn_of_player_indices: null, players: match.players.map(player => player.user_id === scenario.account ? { ...player, active: false } : player), move_count: 1 };
  const mutations: string[] = [];
  const restore = mockedFetch((url, init) => {
    if (url.pathname.startsWith('/matches/leave-me') && init.method !== 'GET') { mutations.push(`${init.method} ${url.pathname}`); return result; }
    if (url.pathname === '/matches/leave-me') return match;
    if (url.pathname === '/matches') return [match, other];
    if (url.pathname === `/users/${scenario.account}`) return { id: scenario.account, token_balance: 100 };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch(match.id);
    await store.actions.leaveMatch();
    assert.deepEqual(mutations, [`${scenario.method} /matches/leave-me${scenario.suffix}`]);
    const durable = await new AccountRepository('https://local.test').read(scenario.account);
    if (scenario.removes) {
      assert.equal(store.getSnapshot().selectedMatch, null);
      assert.deepEqual(store.getSnapshot().myMatches.map(item => item.id), ['keep-me']);
      assert.equal(durable.responses['/matches/leave-me'], undefined);
      assert.deepEqual(durable.responses['/matches'].map((item: any) => item.id), ['keep-me']);
      assert.equal(durable.selectedId, null);
      assert.equal(durable.archivedMatches.length, scenario.name === 'waiting guest' ? 0 : 1);
      assert.deepEqual(durable.archives, scenario.name === 'waiting host' ? [{kind:'deleted-match',id:match.id}] : []);
    } else {
      assert.equal(store.getSnapshot().selectedMatch!.status, 'over');
      assert.equal(store.getSnapshot().selectedMatch!.players[1].active, false);
      assert.equal(durable.responses['/matches/leave-me'].move_count, 1);
      assert.equal(durable.archivedMatches.length, 0);
    }
  } finally { restore(); }
});

test('a guest who leaves a waiting lobby can rejoin and see it in their matches again', async () => {
  const saved = browserStorage(); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'bob', password: 'synthetic-secret', display_name: 'Bob' }]); saved['game-platform.current-account.v1'] = 'bob';
  let joined = true, listReads = 0;
  let startDownload!: () => void, finishDownload!: () => void;
  const downloadStarted = new Promise<void>(resolve => { startDownload = resolve; });
  const downloadGate = new Promise<void>(resolve => { finishDownload = resolve; });
  const alice = { id: 'alice', user_id: 'alice', kind: 'human', player_index: 0 }, bob = { id: 'bob', user_id: 'bob', kind: 'human', player_index: 1 };
  const match = () => ({ id: 'rejoin-lobby', game_id: 'bundled-tictactoe', game_version: 1, owner_user_id: 'alice', status: 'waiting_for_players', players: joined ? [alice, bob] : [alice], state: null, turn_of_player_indices: null, move_count: 0, created_at: '2026-01-01T00:00:00Z' });
  const restore = mockedFetch(async (url, init) => {
    if (url.pathname === '/matches/rejoin-lobby/leave' && init.method === 'POST') { joined = false; return match(); }
    if (url.pathname === '/matches/rejoin-lobby/join' && init.method === 'POST') { joined = true; return match(); }
    if (url.pathname === '/matches/rejoin-lobby') return match();
    if (url.pathname === '/matches') {
      const snapshot = joined ? [match()] : [];
      if (++listReads === 2) { startDownload(); await downloadGate; }
      return snapshot;
    }
    if (url.pathname === '/users/bob') return { id: 'bob', token_balance: 100 };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch('rejoin-lobby');
    await (store as any).offlineDownloadPromise;
    (store as any).offlineDownloadAfter = 0;
    (store as any).startOfflineDownloads();
    await downloadStarted;
    const downloading = (store as any).offlineDownloadPromise;
    await store.actions.leaveMatch();
    finishDownload();
    await downloading;
    assert.deepEqual(store.getSnapshot().myMatches, []);
    const left = await new AccountRepository('https://local.test').read('bob');
    assert.deepEqual(left.responses['/matches'], []);
    assert.equal(left.responses['/matches/rejoin-lobby'], undefined);
    await store.actions.selectMatch('rejoin-lobby'); await store.actions.matchAction('join'); store.actions.clearMatch(); await store.actions.refresh();
    assert.deepEqual(store.getSnapshot().myMatches.map(item => item.id), ['rejoin-lobby']);
    const durable = await new AccountRepository('https://local.test').read('bob');
    assert.deepEqual(durable.responses['/matches'].map((item: any) => item.id), ['rejoin-lobby']);
    assert.equal(durable.archivedMatches.length, 0);
  } finally { finishDownload(); restore(); }
});

test('a refused Leave match keeps the match selected and saved', async () => {
  const saved = browserStorage(); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'synthetic-secret', display_name: 'Alice' }]); saved['game-platform.current-account.v1'] = 'alice';
  const match = { id: 'refused-leave', game_id: 'bundled-tictactoe', game_version: 1, owner_user_id: 'alice', status: 'over', players: [{ id: 'alice', user_id: 'alice', kind: 'human', player_index: 0 }], state: {}, turn_of_player_indices: null, move_count: 0, created_at: '2026-01-01T00:00:00Z' };
  const restore = mockedFetch((url, init) => {
    if (url.pathname === '/matches/refused-leave' && init.method === 'DELETE') throw new ApiError(403, 'Leaving was refused');
    if (url.pathname === '/matches/refused-leave') return match;
    if (url.pathname === '/matches') return [match];
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch(match.id);
    await assert.rejects(store.actions.leaveMatch(), /Leaving was refused/);
    assert.equal(store.getSnapshot().selectedMatch!.id, match.id);
    assert.deepEqual(store.getSnapshot().myMatches.map(item => item.id), [match.id]);
    const durable = await new AccountRepository('https://local.test').read('alice');
    assert.equal(durable.responses['/matches/refused-leave'].id, match.id);
    assert.equal(durable.archivedMatches.length, 0);
  } finally { restore(); }
});

test('a late Leave match response cannot remove another account saved match', async () => {
  const saved = browserStorage(); saved['game-platform.accounts.v1'] = JSON.stringify(['alice', 'bob'].map(id => ({ id, password: `${id}-secret`, display_name: id }))); saved['game-platform.current-account.v1'] = 'alice';
  const match = { id: 'shared-finished', game_id: 'bundled-tictactoe', game_version: 1, owner_user_id: 'alice', status: 'over', players: [{ id: 'alice', user_id: 'alice', kind: 'human', player_index: 0 }, { id: 'bob', user_id: 'bob', kind: 'human', player_index: 1 }], state: {}, turn_of_player_indices: null, move_count: 0, created_at: '2026-01-01T00:00:00Z' };
  let release!: () => void, started!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; }), begin = new Promise<void>(resolve => { started = resolve; });
  const restore = mockedFetch(async (url, init) => {
    if (url.pathname === '/matches/shared-finished' && init.method === 'DELETE') { assert.equal((init.headers as any)['X-User-Id'], 'alice'); started(); await gate; return null; }
    if (url.pathname === '/matches/shared-finished') return match;
    if (url.pathname === '/matches') return [match];
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch(match.id);
    const pending = assert.rejects(store.actions.leaveMatch(), /Account changed/);
    await begin; await store.actions.switchAccount('bob'); await store.actions.selectMatch(match.id); release(); await pending;
    assert.equal(store.getSnapshot().account!.id, 'bob');
    assert.equal(store.getSnapshot().selectedMatch!.id, match.id);
    assert.deepEqual(store.getSnapshot().myMatches.map(item => item.id), [match.id]);
    const durable = await new AccountRepository('https://local.test').read('bob');
    assert.equal(durable.responses['/matches/shared-finished'].id, match.id);
    assert.equal(durable.archivedMatches.length, 0);
  } finally { release(); restore(); }
});

test('a delayed language download cannot replace a newer language selection', async () => {
  browserStorage(); let release!: (value: any) => void, started!: () => void;
  const delayed = new Promise(resolve => { release = resolve; }); const downloading = new Promise<void>(resolve => { started = resolve; });
  const restore = mockedFetch(url => {
    if (url.pathname === '/i18n/bundle/ar') { started(); return delayed; }
    if (url.pathname === '/i18n/bundle/es') return { direction: 'ltr', catalog: { messages: { 'audit.language': 'Español' } }, games: {} };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test');
    const older = store.actions.setLocale('ar'); await downloading;
    await store.actions.setLocale('es'); release({ direction: 'rtl', catalog: { messages: { 'audit.language': 'Arabic' } }, games: {} }); await older;
    assert.equal(store.getSnapshot().locale, 'es'); assert.equal(getDirection(), 'ltr'); assert.equal(t('audit.language'), 'Español');
  } finally { restore(); }
});
test('replay starts at the first retained move when the initial frame is unavailable', async () => {
  browserStorage();
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return { pagination: true };
    if (url.pathname.endsWith('/history')) return { items: [{ new_state: { frame: 'first move' }, next_turn_player_indices: [1] }], total: 3, initial_state: null, initial_turn_player_indices: null };
    if (url.pathname.startsWith('/v2/')) return { items: [], next_cursor: null };
    if (url.pathname === '/matches/older') return { id: 'older', game_id: 'bundled-tictactoe', game_version: 1, players: [], status: 'ongoing', state: { frame: 'live' }, turn_of_player_indices: [0], move_count: 3 };
  });
  try {
    const store = new PortalStore(testRuntime()); await store.bootstrap('https://local.test'); await store.actions.selectMatch('older');
    assert.equal(await store.actions.replay(0), 1); assert.equal(store.getSnapshot().replayIndex, 1);
    assert.deepEqual(store.actions.presentationMessage().state, { frame: 'first move' });
  } finally { restore(); }
});
test('language selection guards a delayed response body from an older download', async () => {
  browserStorage(); const original = globalThis.fetch;
  let release!: (data: any) => void, started!: () => void;
  const decoding = new Promise<void>(resolve => { started = resolve; });
  const data = new Promise(resolve => { release = resolve; });
  globalThis.fetch = (async input => String(input).endsWith('/ar')
    ? { ok: true, json: () => { started(); return data; } }
    : new Response(JSON.stringify({ direction: 'ltr', catalog: { messages: { 'audit.language': 'Español' } }, games: {} }))) as typeof fetch;
  try {
    const first = setLocale('ar'); await decoding; await setLocale('es');
    release({ direction: 'rtl', catalog: { messages: { 'audit.language': 'Arabic' } }, games: {} });
    assert.equal(await first, false); assert.equal(getDirection(), 'ltr'); assert.equal(t('audit.language'), 'Español');
  } finally { globalThis.fetch = original; }
});
test('an account archive redacts credentials including copies in serialized values', () => {
  const archive=redactedArchive({id:'a',password:'test-password',notes:'saved with test-password',match:'Saved game'});
  assert.doesNotMatch(archive,/test-password/);
  assert.match(archive,/Saved game/);
});
test('native browser account linking proves both accounts and stores the canonical survivor', async () => {
  const saved = browserStorage();
  saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'guest-secret', display_name: 'Guest' }]); saved['game-platform.current-account.v1'] = 'alice';
  const calls: string[] = [];
  const verified = { user_id: 'bob', password: 'verified-secret', display_name: 'Verified', linked_accounts: [{ kind: 'discord' }] };
  const restore = mockedFetch((url, init) => {
    assert.doesNotMatch(url.href, /guest-secret|verified-secret/);
    if (url.pathname === '/auth/link/browser') {
      calls.push('link');
      assert.equal(init.method, 'POST');
      assert.equal((init.headers as any)['X-User-Id'], 'alice');
      assert.equal((init.headers as any)['X-User-Password'], 'guest-secret');
      assert.deepEqual(JSON.parse(init.body as string), {user_id: 'bob', password: 'verified-secret'});
      return {...verified, merged_from_user_id: 'alice'};
    }
  });
  try {
    const store = new PortalStore(testRuntime(), async base => { assert.equal(base, 'https://local.test'); return verified; }); await store.bootstrap('https://local.test'); await store.actions.browserLogin(true,undefined,true);
    assert.deepEqual(calls, ['link']); assert.equal(store.getSnapshot().account!.id, 'bob'); assert.deepEqual(store.getSnapshot().accounts.map(a => a.id), ['bob']);
    assert.equal(JSON.parse(saved['game-platform.accounts.v1'])[0].linked[0].kind, 'discord');
  } finally { restore(); }
});
test('account switch while browser login is open cannot merge or replace the new account', async () => {
  const saved = browserStorage(); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'a', display_name: 'A' }, { id: 'charlie', password: 'c', display_name: 'C' }]); saved['game-platform.current-account.v1'] = 'alice';
  let complete!: (value: any) => void; const browser = new Promise(resolve => { complete = resolve; });
  let merges = 0; const restore = mockedFetch(url => { if (url.pathname === '/auth/link/browser') merges++; });
  try {
    const store = new PortalStore(testRuntime(), () => browser); await store.bootstrap('https://local.test'); const pending = store.actions.browserLogin(true);
    await store.actions.switchAccount('charlie'); complete({ user_id: 'bob', password: 'b', display_name: 'B' }); await assert.rejects(pending, /Account changed/);
    assert.equal(merges, 0); assert.equal(store.getSnapshot().account!.id, 'charlie');
  } finally { restore(); }
});
test('backend merge refusal retains the original account and both sides remain recoverable', async () => {
  const saved = browserStorage(); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'guest-secret', display_name: 'Guest' }]); saved['game-platform.current-account.v1'] = 'alice';
  const restore = mockedFetch(url => { if (url.pathname === '/auth/link/browser') throw new ApiError(409, 'Wait until shared matches end before merging'); });
  try {
    const store = new PortalStore(testRuntime(), async () => ({ user_id: 'bob', password: 'verified-secret', display_name: 'Verified' })); await store.bootstrap('https://local.test');
    await assert.rejects(store.actions.browserLogin(true), /shared matches end/); assert.equal(store.getSnapshot().account!.id, 'alice'); assert.equal(saved['game-platform.current-account.v1'], 'alice');
  } finally { restore(); }
});
test('linked local practice remains visible and resumes after a canonical-account restart', async () => {
  const saved = browserStorage(true); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'guest-secret', display_name: 'Guest' }]); saved['game-platform.current-account.v1'] = 'alice';
  const verified = { user_id: 'bob', password: 'verified-secret', display_name: 'Verified' };
  const restore = mockedFetch(url => url.pathname === '/auth/link/browser' ? {...verified,merged_from_user_id:'alice'} : undefined);
  try {
    const store = new PortalStore(testRuntime(), async () => verified); await store.bootstrap('https://local.test'); await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0 });
    await store.actions.refresh(); const id = store.getSnapshot().selectedMatch!.id; const originalPlayers = store.getSnapshot().selectedMatch!.players;
    const sourceKey = new AccountRepository('https://local.test').key('alice'); const sourceBytes = saved[sourceKey];
    await store.actions.browserLogin(true); assert.equal(store.getSnapshot().account!.id, 'bob'); assert.ok(store.getSnapshot().localMatches.some(m => m.id === id)); assert.equal(saved[sourceKey], sourceBytes);
    const restarted = new PortalStore(testRuntime()); await restarted.bootstrap('https://local.test'); assert.equal(restarted.getSnapshot().account!.id, 'bob'); assert.equal(restarted.getSnapshot().selectedMatch!.id, id); assert.deepEqual(restarted.getSnapshot().selectedMatch!.players, originalPlayers);
    await restarted.actions.submitMove({ cell: 4 }); assert.equal(restarted.getSnapshot().selectedMatch!.move_count, 1); assert.equal(saved[sourceKey], sourceBytes);
  } finally { restore(); }
});
test('failed canonical data commit keeps the original account selectable and all original saves untouched', async () => {
  const saved = browserStorage(true); saved['game-platform.accounts.v1'] = JSON.stringify([{ id: 'alice', password: 'guest-secret', display_name: 'Guest' }]); saved['game-platform.current-account.v1'] = 'alice';
  const verified = { user_id: 'bob', password: 'verified-secret', display_name: 'Verified' }; const repository = new AccountRepository('https://local.test');
  const restore = mockedFetch(url => url.pathname === '/auth/link/browser' ? {...verified,merged_from_user_id:'alice'} : undefined);
  try {
    const store = new PortalStore(testRuntime(), async () => verified); await store.bootstrap('https://local.test'); await store.actions.startPractice('bundled-tictactoe', { humans: 2, computers: 0 });
    await store.actions.refresh(); const originalSource = saved[repository.key('alice')], originalAccounts = saved['game-platform.accounts.v1'];
    (saved as any).setItem = (key: string, value: string) => { if (key === repository.key('bob')) throw new Error('disk full'); saved[key] = String(value); };
    await assert.rejects(store.actions.browserLogin(true), /disk full/); assert.equal(store.getSnapshot().account!.id, 'alice'); assert.ok(store.getSnapshot().accounts.some(a => a.id === 'alice')); assert.equal(saved['game-platform.accounts.v1'], originalAccounts); assert.equal(saved[repository.key('alice')], originalSource); assert.match(store.getSnapshot().storageError!, /remains selectable/);
  } finally { restore(); }
});
test('localization uses a matching catalog version and pinned-package strings for old matches', async () => {
  browserStorage(); const original = globalThis.fetch;
  globalThis.fetch = (async () => new Response(JSON.stringify({ locale: 'ar', direction: 'rtl', catalog: { messages: {} }, games: { g: { version: 7, name: 'Latest Arabic', description: 'Latest', strings: { roll: 'latest roll' } } } }))) as typeof fetch;
  try {
    await setLocale('ar'); assert.equal(getDirection(), 'rtl');
    const latest = { id: 'g', version: 7, name: 'Source latest', description: 'Source' }; assert.equal(localizeGame(latest).name, 'Latest Arabic');
    const pinned = { id: 'g', version: 3, name: 'Original', description: 'Original description', translations: { ar: { name: 'Pinned Arabic', description: 'Pinned description', client_strings: { roll: 'pinned roll' } } } };
    assert.equal(localizeGame(pinned).name, 'Pinned Arabic'); assert.equal(gameTexts(pinned).strings.roll, 'pinned roll');
  } finally { globalThis.fetch = original; }
});

test('starting practice refreshes an open game page and keeps an earlier match pinned', async () => {
  browserStorage(true);
  const fixture = {...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),
    id:'loaded-practice-game',version:7};
  let current=fixture, downloads=0;
  const restore=mockedFetch(url=>{
    if(url.pathname===`/games/${fixture.id}`){downloads++;return current;}
  });
  try {
    const store=new PortalStore(testRuntime());
    await store.actions.bootstrap('https://local.test');
    const original=await store.actions.startPractice(fixture.id,{humans:2,computers:0});
    await store.actions.selectGame(fixture.id);
    assert.equal(store.getSnapshot().game?.version,fixture.version);
    current={...fixture,version:8};
    const match=await store.actions.startPractice(fixture.id,{humans:2,computers:0});
    assert.equal(downloads,3);
    assert.equal(match.game_version,current.version);
    assert.equal(store.getSnapshot().selectedMatch?.id,match.id);
    assert.equal(store.getSnapshot().localMatches.find(saved=>saved.id===original.id)?.game_version,fixture.version);
  } finally {restore();}
});

test('choosing pass and play while the details download creates one match from the shared download',async()=>{
  browserStorage(true);
  const fixture={...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),id:'still-downloading',version:7};
  let release!:(game:typeof fixture)=>void,requested!:()=>void,downloads=0;
  const download=new Promise<typeof fixture>(resolve=>{release=resolve;});
  const firstRequest=new Promise<void>(resolve=>{requested=resolve;});
  const restore=mockedFetch(url=>{
    if(url.pathname==='/games/'+fixture.id){downloads++;requested();return download;}
  });
  try {
    const store=new PortalStore(testRuntime());
    await store.actions.bootstrap('https://local.test');
    const details=store.actions.selectGame(fixture.id);
    await firstRequest;
    const starting=store.actions.startPractice(fixture.id,{humans:2,computers:0});
    release(fixture);
    const [,match]=await Promise.all([details,starting]);
    assert.equal(downloads,1);
    assert.equal(match.game_version,fixture.version);
    assert.deepEqual(store.getSnapshot().localMatches.filter(saved=>saved.game_id===fixture.id).map(saved=>saved.id),[match.id]);
  } finally {release(fixture);restore();}
});

test('game details can use the cached rules when a shared practice download fails', async () => {
  browserStorage(true);
  const fixture = {...JSON.parse(readFileSync(new URL('../src/core/bundled-tictactoe.json',import.meta.url),'utf8')),
    id:'cached-practice-details',version:7};
  let release!: () => void, requested!: () => void, downloads = 0;
  const pending = new Promise<void>(resolve => {release = resolve;});
  const requestStarted = new Promise<void>(resolve => {requested = resolve;});
  const restore = mockedFetch(async url => {
    if (url.pathname !== '/games/' + fixture.id) return;
    if (++downloads === 1) return fixture;
    requested();
    await pending;
    return new Response(null, {status:503});
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.actions.bootstrap('https://local.test');
    assert.equal((await store.actions.selectGame(fixture.id))?.version, fixture.version);

    const starting = assert.rejects(store.actions.startPractice(fixture.id, {humans:2,computers:0}),
      {status:503});
    await requestStarted;
    const details = store.actions.selectGame(fixture.id);
    await new Promise<void>(resolve => setImmediate(resolve));
    release();

    const [game] = await Promise.all([details, starting]);
    assert.equal(game?.version, fixture.version);
    assert.equal(store.getSnapshot().game?.id, fixture.id);
    assert.deepEqual(store.getSnapshot().localMatches, []);
    assert.equal(downloads, 2);
  } finally {release();restore();}
});

test('native checker input publishes consecutive turns while the journal and full-account transaction are blocked',async()=>{
  const storage=browserStorage();
  const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test',true);
  await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
  const repo=(store as any).repository as AccountRepository,accountKey=repo.key('visitor');
  const id=store.getSnapshot().selectedMatch!.id,accountText=storage[accountKey];
  const old=repo.adapter,values=new Map<string,string>();let reads=0,writes=0;
  let openJournal!:()=>void,openAccount!:()=>void;
  const journalGate=new Promise<void>(done=>{openJournal=done;});
  const accountGate=new Promise<void>(done=>{openAccount=done;});
  const adapter={...old,getItem:async(key:string)=>{if(key===accountKey)reads++;return old.getItem(key);},
    setItem:async(key:string,value:string)=>{if(key===accountKey)writes++;await old.setItem(key,value);},
    exclusive:<T>(key:string,run:()=>Promise<T>)=>old.exclusive(key,async()=>{await accountGate;return run();}),
    turnStorage:{getItem:async(key:string)=>values.get(key)??null,
      setItem:async(key:string,value:string)=>{await journalGate;values.set(key,value);},
      removeItem:async(key:string)=>{values.delete(key);}}};
  repo.adapter=adapter;
  const stale=await repo.read('visitor');reads=0;
  const blocked=repo.lock('visitor',async()=>{});
  const ui=async()=>{
    await store.actions.practiceMove({cell:0},{waitForSave:false});
    await store.actions.practiceMove({cell:1},{waitForSave:false});
  };
  try {
    await Promise.race([ui(),new Promise((_,reject)=>setTimeout(()=>reject(new Error('Board waited for storage')),500))]);
    assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
    assert.equal(store.getSnapshot().selectedMatch!.saving_on_device,true);
    assert.deepEqual([reads,writes],[0,0]);assert.equal(storage[accountKey],accountText);
    (store as any).publishData(stale);assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
    openJournal();await repo.deviceTurns('visitor')!.persist();
    assert.equal(store.getSnapshot().selectedMatch!.saving_on_device,false);
    // Restart from a copy of just the durable account and journal. The old
    // process's whole-account write has still never entered its transaction.
    const disk=new Map(values);
    const restored=new AccountRepository('https://local.test',{...adapter,getItem:async()=>accountText,
      setItem:async()=>{},turnStorage:{getItem:async k=>disk.get(k)??null,setItem:async(k,v)=>{disk.set(k,v);},removeItem:async k=>{disk.delete(k);}}});
    const replay=(await restored.read('visitor')).local[id];
    assert.deepEqual(replay.moves.map(frame=>frame.move),[{cell:0},{cell:1}]);assert.equal(replay.local_revision,3);
    openAccount();await blocked;await Promise.all([repo.checkpointTurns('visitor'),restored.checkpointTurns('visitor')]);
    assert.equal(JSON.parse(storage[accountKey]).local[id].move_count,2);assert.equal(values.size,0);
    (store as any).publishData(stale);assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
  }finally{openJournal();openAccount();await blocked;}
});

test('native move journal failures keep the board in memory and retry on the next refresh',async()=>{
  const disk=browserStorage();
  const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test',true);
  await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
  const repo=(store as any).repository as AccountRepository,accountKey=repo.key('visitor'),id=store.getSnapshot().selectedMatch!.id;
  const values=new Map<string,string>();let fail=true;
  repo.adapter={...repo.adapter,turnStorage:{getItem:async k=>values.get(k)??null,
    setItem:async(k,v)=>{if(fail)throw Error('device full');values.set(k,v);},removeItem:async k=>{values.delete(k);}}};
  await assert.rejects(store.actions.practiceMove({cell:0}),/device full/);
  assert.equal(store.getSnapshot().selectedMatch!.move_count,1);assert.equal(store.getSnapshot().selectedMatch!.saving_on_device,true);
  assert.match(store.getSnapshot().storageError!,/in memory/);
  assert.equal((await repo.read('visitor')).local[id].move_count,0);assert.equal(JSON.parse(disk[accountKey]).local[id].move_count,0);
  fail=false;await store.actions.refreshMatch();await repo.checkpointTurns('visitor');
  assert.equal(store.getSnapshot().storageError,null);assert.equal(store.getSnapshot().selectedMatch!.saving_on_device,false);
  assert.deepEqual(JSON.parse(disk[accountKey]).local[id].moves.map((m:any)=>m.move),[{cell:0}]);
});

test('signed-in sync waits for the move journal while the selected board accepts input',async()=>{
  browserStorage(true);
  const uploaded:number[]=[];
  const restore=mockedFetch((url,init)=>{
    if(url.pathname==='/matches/single-player-sync')uploaded.push(JSON.parse(String(init.body)).match.move_count);
  });
  let releaseJournal!:()=>void,startedWrite!:()=>void;
  const gate=new Promise<void>(resolve=>{releaseJournal=resolve;});
  const writing=new Promise<void>(resolve=>{startedWrite=resolve;});
  try{
    const store=new PortalStore(testRuntime());await store.bootstrap('https://local.test');
    await store.actions.startPractice('bundled-tictactoe',{humans:2,computers:0});
    await store.actions.refresh();assert.deepEqual(uploaded,[0]);
    const repo=(store as any).repository as AccountRepository,records=new Map<string,string>();
    repo.adapter={...repo.adapter,turnStorage:{getItem:async k=>records.get(k)??null,
      setItem:async(k,v)=>{startedWrite();await gate;records.set(k,v);},removeItem:async k=>{records.delete(k);}}};
    await store.actions.practiceMove({cell:0},{waitForSave:false});await writing;
    await store.actions.practiceMove({cell:1},{waitForSave:false});
    const sync=(store as any).sync() as Promise<void>;
    await new Promise(resolve=>setTimeout(resolve,25));
    assert.equal(store.getSnapshot().selectedMatch!.move_count,2);
    assert.equal(store.getSnapshot().selectedMatch!.saving_on_device,true);assert.deepEqual(uploaded,[0]);
    releaseJournal();await sync;await repo.checkpointTurns('visitor');await store.actions.refresh();
    assert.deepEqual(uploaded,[0,2]);
    assert.equal(store.getSnapshot().selectedMatch!.cloud_pending,false);
  }finally{releaseJournal();restore();}
});

test('startup overlaps the public capabilities request with local restoration', async () => {
  browserStorage(true);
  const calls: string[] = [];
  const restore = mockedFetch((url, init) => {
    calls.push(url.pathname);
    if (url.pathname === '/storage/capabilities') {
      assert.equal(new Headers(init.headers).has('X-User-Id'), false);
      return {pagination:true};
    }
    if (url.pathname === '/v2/users/me/saved-games') return {items:[],next_cursor:null};
    if (url.pathname === '/v2/matches' || url.pathname === '/v2/games') return {items:[],next_cursor:null};
  });
  let release!: (url: string | null) => void;
  const incoming = new Promise<string | null>(resolve => { release = resolve; });
  const store = new PortalStore(testRuntime());
  const boot = store.bootstrap('https://local.test', false, incoming);
  try {
    await new Promise<void>(resolve => setImmediate(resolve));
    assert.deepEqual(calls, ['/storage/capabilities']);
    release(null);
    await boot;
    assert.equal(calls.filter(path => path === '/storage/capabilities').length, 1);
    assert.ok(calls.includes('/v2/users/me/saved-games'));
  } finally {
    release(null);
    await boot;
    restore();
  }
});

test('an unfamiliar category and its page size come from the server', async () => {
  browserStorage();
  const category = {id:'weekend', title:'Weekend', titles:{es:'Fin de semana'}, custom:true};
  const limits: string[] = [];
  const restore = mockedFetch(url => {
    if (url.pathname === '/storage/capabilities') return {
      pagination:true, catalog_carousels:true, portal:{menu:['games'],hidden:['calls'],carouselPageSize:17},
    };
    if (url.pathname === '/v2/games/carousels') return [category];
    if (url.pathname === '/v2/games/carousels/weekend') {
      limits.push(url.searchParams.get('limit') ?? '');
      return {items:[],next_cursor:null};
    }
  });
  try {
    const store = new PortalStore(testRuntime());
    await store.bootstrap('https://local.test');
    const state = store.getSnapshot();
    assert.deepEqual(state.gameCategories,[category]);
    assert.equal(state.presentation?.menu[0],'games');
    assert.equal(state.presentation?.menu.includes('calls'),false);
    await store.actions.prefetchGamesCarousel('category-weekend');
    assert.deepEqual(limits,['17']);
  } finally {restore();}
});
