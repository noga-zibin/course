import { test } from 'node:test';
import assert from 'node:assert/strict';
import { AccountRepository, emptyAccountData, LEGACY_ORIGIN_KEY, type StorageAdapter } from '../src/core/repository';
import { PortalApi } from '../src/core/api';
import { syncAccount } from '../src/core/sync';
import type { Account, Match } from '../src/core/types';

class MemoryStorage implements StorageAdapter {
  values = new Map<string, string>(); failWrites = false;
  async getItem(key: string) { return this.values.get(key) ?? null; }
  async setItem(key: string, value: string) { if (this.failWrites) throw new Error('disk full'); this.values.set(key, value); }
  async removeItem(key:string) { this.values.delete(key); }
  async keys() { return [...this.values.keys()]; }
  async exclusive<T>(_name: string, run: () => Promise<T>) { return run(); }
}
const account: Account = { id: 'alice', password: 'credential-never-in-game', display_name: 'Alice' };
const match: Match = { id: 'm', game_id: 'g', game_version: 3, owner_user_id: 'alice', status: 'ongoing', state: { board: [] }, players: [{ id: 'alice', user_id: 'alice', player_index: 0, kind: 'human' }], turn_of_player_indices: [0], move_count: 0, created_at: '2026-01-01T00:00:00Z' };
async function fixture() {
  const storage = new MemoryStorage(); const repository = new AccountRepository('https://buildplay.fun', storage); const data = emptyAccountData();
  data.responses['/matches/m'] = match;
  data.queues.m = [{ requestId: 'original-intent-key', body: { move: { cell: 4 }, expected_move_count: 0 }, baseState: match.state, baseTurn: [0] }];
  await repository.write(account.id, data); return { storage, repository };
}
function apiWith(respond: (method: string, path: string, init: RequestInit) => any) {
  return new PortalApi('https://buildplay.fun', () => 'en', (async (url: string | URL | Request, init: RequestInit = {}) => {
    const reply = await respond(init.method || 'GET', String(url).replace('https://buildplay.fun', ''), init);
    return new Response(reply === null ? null : JSON.stringify(reply), { status: reply === null ? 204 : 200, headers: { 'Content-Type': 'application/json' } });
  }) as typeof fetch);
}

test('browser fetch is invoked without a PortalApi receiver', async () => {
  const fetcher = function (this: unknown) { 'use strict'; assert.equal(this, undefined); return Promise.resolve(new Response('{}', { status: 200 })); };
  const api = new PortalApi('https://buildplay.fun', () => 'en', fetcher as typeof fetch);
  assert.deepEqual(await api.request('GET', '/health'), {});
});

test('opening an empty native account reads its own file without scanning storage',async()=>{
  const storage=Object.assign(new MemoryStorage(),{supportsBrowserImports:false});
  const repo=new AccountRepository('https://buildplay.fun',storage);
  const reads:string[]=[];
  storage.getItem=async key=>{reads.push(key);return null;};
  storage.keys=async()=>{throw new Error('Unexpected storage scan');};
  assert.deepEqual(await repo.read('visitor'),emptyAccountData());
  assert.deepEqual(reads,[repo.key('visitor')]);
});

test('corrupt current saves remain untouched and never become an empty account', async () => {
  const storage = new MemoryStorage(); const repository = new AccountRepository('', storage); storage.values.set(repository.key('alice'), 'not json');
  await assert.rejects(repository.mutate('alice', data => { data.selectedId = 'replacement'; })); assert.equal(storage.values.get(repository.key('alice')), 'not json');
});
test('failed durable mutation cannot publish a provisional move or discard a queue', async () => {
  const { storage, repository } = await fixture(); storage.failWrites = true;
  await assert.rejects(repository.mutate('alice', data => { delete data.queues.m; data.responses['/matches/m'].state = { lost: true }; }), /disk full/);
  const saved = await repository.read('alice'); assert.equal(saved.queues.m.length, 1); assert.deepEqual(saved.responses['/matches/m'].state, { board: [] });
});
test('accounts and nonproduction backends have independent data namespaces', async () => {
  const { storage, repository } = await fixture(); assert.deepEqual((await repository.read('bob')).queues, {});
  const otherServer = new AccountRepository('https://example.test', storage); assert.deepEqual((await otherServer.read('alice')).queues, {});
});
test('retired browser matches are never imported and cleanup respects the account and API origin',async()=>{
  const storage=new MemoryStorage(),base='game-platform.portal.v1.alice';
  storage.values.set(LEGACY_ORIGIN_KEY,'https://private.test/');
  for(const key of [base,base+'.q.m',base+'.l.m',base+'.archives',base+'.meta','game-platform.portal.v1.bob','game-platform.accounts.v1'])
    storage.values.set(key,'retired');
  const owner=new AccountRepository('https://private.test',storage),foreign=new AccountRepository('https://different.test',storage);
  assert.deepEqual(await owner.read('alice'),emptyAccountData());
  await foreign.clearLegacyMatchStorage('alice');
  assert.ok(storage.values.has(base));
  await owner.clearLegacyMatchStorage('alice');
  assert.deepEqual([...storage.values.keys()],[LEGACY_ORIGIN_KEY,'game-platform.portal.v1.bob','game-platform.accounts.v1']);
});
test('fresh action posts once using the original key and captured account headers', async () => {
  const { storage, repository } = await fixture(); const calls: string[] = [];
  let snapshotReads=0;
  const get=storage.getItem.bind(storage);
  storage.getItem=async key=>{if(key===repository.key(account.id))snapshotReads++;return get(key);};
  const api = apiWith((method, path, init) => { assert.equal(snapshotReads,1); calls.push(`${method} ${path}`); const headers = init.headers as Record<string,string>; assert.equal(headers['Idempotency-Key'], 'original-intent-key'); assert.equal(headers['X-User-Id'], 'alice'); assert.equal(headers['X-User-Password'], account.password); assert.deepEqual(JSON.parse(init.body as string), { move: { cell: 4 }, expected_move_count: 0 }); return { ...match, move_count: 1, state: { board: [4] } }; });
  await syncAccount(api, repository, account, { paginated: true, guard() {}, matchId:match.id, freshRequestId: 'original-intent-key' });
  assert.deepEqual(calls, ['POST /matches/m/moves']); assert.deepEqual((await repository.read('alice')).queues, {});
});
test('regular recovery skips pre-split club moves without blocking regular or Clubs sync', async () => {
  const {repository, storage} = await fixture();
  const club = {...match, id: 'club', club_match: true};
  await repository.mutate(account.id, data => {
    data.responses['/matches/club'] = club;
    data.queues.club = [{...data.queues.m[0], requestId: 'club-intent'}];
  });
  const calls: string[] = [];
  const api = apiWith((method, path) => {
    calls.push(`${method} ${path}`);
    const board = path.startsWith('/matches/club') ? club : match;
    return method === 'GET' ? board : {...board, move_count: 1};
  });
  const options = {paginated: true, guard() {}};
  await syncAccount(api, repository, account, options);
  assert.deepEqual(calls, ['GET /matches/m', 'POST /matches/m/moves']);
  const saved = await repository.read(account.id);
  assert.deepEqual(Object.keys(saved.queues), ['club']);
  assert.equal(saved.queues.club[0].requestId, 'club-intent');
  calls.length = 0;
  const clubs = new AccountRepository('https://buildplay.fun/clubs', storage);
  const member = {...account, id: 'member', account_type: 'club'};
  await clubs.mutate(member.id, data => {
    data.responses['/matches/club'] = club;
    data.queues.club = [{...saved.queues.club[0], requestId: 'member-intent'}];
  });
  await syncAccount(api, clubs, member, options);
  assert.deepEqual(calls, ['GET /matches/club', 'POST /matches/club/moves']);
  assert.deepEqual((await clubs.read(member.id)).queues, {});
  assert.deepEqual((await repository.read(account.id)).queues, saved.queues);
});
test('lost acknowledgement survives restart, history reconciles it without duplicate POST', async () => {
  const { storage, repository } = await fixture(); let posts = 0;
  const failing = apiWith(method => { assert.equal(method, 'POST'); posts++; throw new TypeError('response lost after acceptance'); });
  await assert.rejects(syncAccount(failing, repository, account, { paginated: true, guard() {}, freshRequestId: 'original-intent-key' }));
  assert.equal((await repository.read('alice')).queues.m[0].requestId, 'original-intent-key');
  const restarted = new AccountRepository('https://buildplay.fun', storage);
  const api = apiWith((method, path) => { assert.equal(method, 'GET'); return path.includes('/history?') ? { items: [{ made_by_user_id: 'alice', move: { cell: 4 } }] } : { ...match, move_count: 2 }; });
  await syncAccount(api, restarted, account, { paginated: true, guard() {} }); assert.equal(posts, 1); assert.deepEqual((await restarted.read('alice')).queues, {});
});
test('a linked login reconciles an accepted move under its canonical user without reposting', async () => {
  const { repository } = await fixture();
  const api = apiWith((method, path) => {
    assert.equal(method, 'GET');
    return path.includes('/history?') ? { items: [{ made_by_user_id: 'linked', move: { cell: 4 } }] } : { ...match, move_count: 1 };
  });
  const result = await syncAccount(api, repository, {...account, canonical_user_id: 'linked'}, { paginated: true, guard() {} });
  assert.deepEqual(result.queues, {});
  assert.deepEqual(result.conflicts, {});
});
test('an unrelated accepted move preserves pending action and creates an explicit conflict', async () => {
  const { repository } = await fixture();
  const api = apiWith((method, path) => { assert.equal(method, 'GET'); return path.includes('/history?') ? { items: [{ made_by_user_id: 'bob', move: { cell: 4 } }] } : { ...match, move_count: 1 }; });
  const result = await syncAccount(api, repository, account, { paginated: true, guard() {} }); assert.equal(result.queues.m.length, 1); assert.match(result.conflicts.m.message, /Another move/);
});
test('unchanged count with different state or turn conflicts before sending a move', async () => {
  const { repository } = await fixture(); let calls = 0;
  const api = apiWith(method => { calls++; assert.equal(method, 'GET'); return { ...match, turn_of_player_indices: [1] }; });
  const result = await syncAccount(api, repository, account, { paginated: false, guard() {} }); assert.equal(calls, 1); assert.equal(result.queues.m.length, 1); assert.match(result.conflicts.m.message, /state or turn changed/);
});
test('retry keeps request key when the server has not accepted the action', async () => {
  const { repository } = await fixture(); const calls: string[] = [];
  const api = apiWith((method, path, init) => { calls.push(method); if (method === 'GET') return match; assert.equal((init.headers as any)['Idempotency-Key'], 'original-intent-key'); return { ...match, move_count: 1 }; });
  await syncAccount(api, repository, account, { paginated: true, guard() {} }); assert.deepEqual(calls, ['GET', 'POST']);
});
test('account change during server fetch prevents posting and leaves old queue durable', async () => {
  const { repository } = await fixture(); let changed = false;
  const api = apiWith(method => { assert.equal(method, 'GET'); changed = true; return match; });
  await assert.rejects(syncAccount(api, repository, account, { paginated: true, guard() { if (changed) throw new Error('Account changed'); } }), /Account changed/);
  assert.equal((await repository.read('alice')).queues.m.length, 1); assert.deepEqual((await repository.read('bob')).queues, {});
});
test('cache eviction keeps game version and state required by a durable queue', async () => {
  const { repository } = await fixture(); const data = await repository.read('alice');
  data.responses['/games/g/versions/3'] = { bytes: 'pinned' }; data.responses['/recoverable-large'] = 'x'.repeat(1_100_000);
  repository.trim(data); assert.equal(data.responses['/games/g/versions/3'].bytes, 'pinned'); assert.ok(data.responses['/matches/m']); assert.equal(data.responses['/recoverable-large'], undefined);
});
test('account merge copies exact local packages and archives pending intents without replaying them', async () => {
  const { storage, repository } = await fixture();
  await repository.mutate('alice', data => {
    data.local['local-one'] = { id: 'local-one', game_id: 'g', game_version: 3, owner_user_id: 'alice', logicState: { owner: 'immutable-player' }, players: [{ id: 'immutable-player', user_id: 'alice' }], moves: [{ new_state: { exact: true } }], practiceSeed: 17 } as any;
    data.responses['/games/g/versions/3'] = { id: 'g', version: 3, server_code: 'exact pinned rules', declarative_ui: { ui_code: 'exact pinned presentation' } };
    data.conflicts.m = { message: 'Review original', remote: match }; data.selectedId = 'local-one';
    (data.queues.m[0] as any).oldCredentials = { password: 'never-archive-this-password' };
  });
  const original = storage.values.get(repository.key('alice'));
  await repository.preserveMergedAccounts('bob', ['alice']); const target = await repository.read('bob');
  assert.equal(storage.values.get(repository.key('alice')), original); assert.equal(target.local['local-one'].players[0].id, 'immutable-player'); assert.equal(target.local['local-one'].owner_user_id, 'alice'); assert.equal(target.local['local-one'].logicState.owner, 'immutable-player');
  assert.equal(target.responses['/games/g/versions/3'].server_code, 'exact pinned rules'); assert.equal(target.selectedId, 'local-one'); assert.deepEqual(target.queues, {}); assert.deepEqual(target.conflicts, {});
  const archived = target.archives.find(entry => entry.kind === 'account-merge'); assert.equal(archived.queues.m[0].requestId, 'original-intent-key'); assert.deepEqual(archived.queues.m[0].baseState, match.state); assert.equal(archived.conflicts.m.message, 'Review original'); assert.doesNotMatch(JSON.stringify(archived), /never-archive-this-password/);
});
test('merge collisions retain canonical matches/packages and preserve the source branch in the archive', async () => {
  const { repository } = await fixture();
  await repository.mutate('alice', data => { data.local['local-collision'] = { id: 'local-collision', game_id: 'g', game_version: 3, logicState: { branch: 'old' } } as any; data.responses['/games/g/versions/3'] = { server_code: 'original source rules' }; });
  await repository.mutate('bob', data => { data.local['local-collision'] = { id: 'local-collision', game_id: 'g', game_version: 3, logicState: { branch: 'canonical' } } as any; data.responses['/games/g/versions/3'] = { server_code: 'canonical rules' }; });
  await repository.preserveMergedAccounts('bob', ['alice']); const target = await repository.read('bob');
  assert.equal(target.local['local-collision'].logicState.branch, 'canonical'); assert.equal(target.responses['/games/g/versions/3'].server_code, 'canonical rules');
  assert.equal(target.archives[0].localMatches['local-collision'].logicState.branch, 'old'); assert.equal(target.archives[0].packages['/games/g/versions/3'].server_code, 'original source rules');
});

test('account merge preserves an idempotent unsent lobby creation with its rules and immutable player id',async()=>{
  const {storage,repository}=await fixture();
  await repository.mutate('alice',data=>{
    data.creations={'new-lobby':{requestId:'same-stable-request',body:{game_id:'g',client_match_id:'new-lobby',match_kind:'multiplayer'}}};
    data.responses['/matches/new-lobby']={...match,id:'new-lobby',match_kind:'multiplayer',status:'waiting_for_players'};
    data.responses['/games/g/versions/3']={id:'g',version:3,server_code:'pinned rules'};data.selectedId='new-lobby';
  });
  const original=storage.values.get(repository.key('alice'));await repository.preserveMergedAccounts('bob',['alice']);
  const merged=await repository.read('bob');assert.equal(merged.creations!['new-lobby'].requestId,'same-stable-request');
  assert.equal(merged.responses['/matches/new-lobby'].owner_user_id,'bob');assert.equal(merged.responses['/matches/new-lobby'].players[0].user_id,'bob');
  assert.equal(merged.responses['/matches/new-lobby'].players[0].id,'alice');assert.equal(merged.selectedId,'new-lobby');
  assert.equal(merged.responses['/games/g/versions/3'].server_code,'pinned rules');assert.equal(storage.values.get(repository.key('alice')),original);
});
