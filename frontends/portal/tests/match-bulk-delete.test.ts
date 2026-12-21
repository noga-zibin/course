import {test} from 'node:test';
import assert from 'node:assert/strict';
import type {Match} from '../src/core/types';
import {
  breakdownByKind, bulkIdentity, bulkTargets, deleteMatchesBulk, eligibleBulkTargets, matchBulkEligible,
  type BulkTarget,
} from '../src/ui/match-bulk-delete';

const match = (id: string, fields: Partial<Match> = {}): Match => ({
  id, game_id: 'g', game_version: 1, owner_user_id: 'alice', status: 'ongoing',
  players: [], turn_of_player_indices: [0], move_count: 0,
  created_at: '2026-11-20T00:00:00Z', ...fields,
});
const seat = (user_id: string, active?: boolean) => ({id: user_id, user_id, kind: 'human' as const, player_index: 0, ...(active === undefined ? {} : {active})});

test('bulk identity mirrors the card identity for local and cloud matches', () => {
  const ids = {accountId: 'account', profileId: 'profile', canonicalUserId: 'canonical'};
  assert.equal(bulkIdentity(true, ids), 'account');
  assert.equal(bulkIdentity(false, ids), 'profile');
  assert.equal(bulkIdentity(false, {accountId: 'account', canonicalUserId: 'canonical'}), 'canonical');
  assert.equal(bulkIdentity(false, {accountId: 'account'}), 'account');
  assert.equal(bulkIdentity(true, {}), 'visitor');
  assert.equal(bulkIdentity(false, {}), 'visitor');
});

test('pending, syncing, or conflicted matches are never eligible', () => {
  for (const local of [true, false]) {
    for (const flag of [{cloud_pending: true}, {pending: true}, {conflict: {message: 'x'}}] as Partial<Match>[]) {
      assert.equal(matchBulkEligible(match('m', {status: 'over', ...flag}), local, 'alice'), false, `${local} ${JSON.stringify(flag)}`);
    }
  }
});

test('a clean local match is always eligible', () => {
  assert.equal(matchBulkEligible(match('m', {status: 'ongoing'}), true, 'alice'), true);
  assert.equal(matchBulkEligible(match('m', {status: 'waiting_for_players'}), true, 'visitor'), true);
  assert.equal(matchBulkEligible(match('m', {status: 'over'}), true, 'visitor'), true);
});

test('a finished cloud match is eligible even without a seat', () => {
  assert.equal(matchBulkEligible(match('m', {status: 'over'}), false, 'alice'), true);
  assert.equal(matchBulkEligible(match('m', {status: 'over', players: [seat('bob')]}), false, 'alice'), true);
});

test('only ongoing paid matches require an individual payout preview', () => {
  const paid = match('paid', {players:[seat('alice')], token_pot:10});
  const free = {...paid, id:'free', token_pot:0};
  const lobby = {...paid, id:'lobby', status:'waiting_for_players'};
  const finished = {...paid, id:'finished', status:'over'};
  assert.equal(matchBulkEligible(paid, false, 'alice'), false);
  const targets = eligibleBulkTargets([paid,free,lobby,finished], [], {accountId:'alice'});
  assert.deepEqual(targets.map(({match})=>match.id).sort(), ['finished','free','lobby']);
});

test('an unfinished cloud match needs an active seat', () => {
  assert.equal(matchBulkEligible(match('m', {players: [seat('alice')]}), false, 'alice'), true);
  assert.equal(matchBulkEligible(match('m', {status: 'waiting_for_players', players: [seat('alice', true)]}), false, 'alice'), true);
  assert.equal(matchBulkEligible(match('m', {players: [seat('alice', false)]}), false, 'alice'), false);
  assert.equal(matchBulkEligible(match('m', {players: [seat('bob')]}), false, 'alice'), false);
  assert.equal(matchBulkEligible(match('m'), false, 'alice'), false);
});

test('bulk targets follow the screen composition without duplicates', () => {
  const cloudCopy = match('same', {match_kind: 'computer', move_count: 1});
  const deviceCopy = match('same', {match_kind: 'computer', move_count: 4});
  const pass = match('pass', {match_kind: 'pass_and_play', created_at: '2026-11-21T00:00:00Z'});
  const multi = match('multi', {match_kind: 'multiplayer', status: 'over'});
  const targets = bulkTargets([cloudCopy, pass, multi, {...multi, status:'ongoing'}], [deviceCopy]);
  assert.deepEqual(targets.map(target => [target.match.id, target.local]), [['pass', true], ['same', true], ['multi', false]]);
  assert.equal(targets.find(target => target.match.id === 'same')?.match, deviceCopy);
});

test('eligible targets keep only card-removable matches', () => {
  const local = match('local', {match_kind: 'computer'});
  const pendingLocal = match('pending-local', {match_kind: 'computer', cloud_pending: true});
  const finished = match('finished', {match_kind: 'multiplayer', status: 'over'});
  const foreign = match('foreign', {match_kind: 'multiplayer', players: [seat('bob')]});
  const targets = eligibleBulkTargets([local, pendingLocal, finished, foreign], [], {accountId: 'alice'});
  assert.deepEqual(targets.map(target => target.match.id), ['local', 'finished']);
});

test('breakdown counts targets by kind', () => {
  const targets: BulkTarget[] = [
    {match: match('a', {match_kind: 'computer'}), local: true},
    {match: match('b', {localMode: 'computer'}), local: true},
    {match: match('c', {match_kind: 'pass_and_play'}), local: true},
    {match: match('d', {match_kind: 'multiplayer'}), local: false},
    {match: match('e'), local: false},
  ];
  assert.deepEqual(breakdownByKind(targets), {computer: 2, pass_and_play: 1, multiplayer: 2});
  assert.deepEqual(breakdownByKind([]), {computer: 0, pass_and_play: 0, multiplayer: 0});
});

test('bulk deletion routes local targets to deleteLocal and cloud targets to leaveMatch, in order', async () => {
  const calls: string[] = [];
  const targets: BulkTarget[] = [
    {match: match('one'), local: true},
    {match: match('two'), local: false},
    {match: match('three'), local: true},
  ];
  const progress: [number, number][] = [];
  const result = await deleteMatchesBulk(targets, {
    deleteLocal: async id => { calls.push(`delete:${id}`); },
    leaveMatch: async id => { calls.push(`leave:${id}`); },
  }, (done, total) => progress.push([done, total]));
  assert.deepEqual(calls, ['delete:one', 'leave:two', 'delete:three']);
  assert.deepEqual(result, {deletedIds: ['one', 'two', 'three'], failures: []});
  assert.deepEqual(progress, [[1, 3], [2, 3], [3, 3]]);
});

test('a failing target is reported and does not stop the rest', async () => {
  const calls: string[] = [];
  const targets: BulkTarget[] = [
    {match: match('one'), local: true},
    {match: match('two'), local: false},
    {match: match('three'), local: true},
  ];
  const result = await deleteMatchesBulk(targets, {
    deleteLocal: async id => { calls.push(id); },
    leaveMatch: async () => { throw new Error('Sync or resolve pending actions before leaving.'); },
  });
  assert.deepEqual(calls, ['one', 'three']);
  assert.deepEqual(result.deletedIds, ['one', 'three']);
  assert.deepEqual(result.failures, [{id: 'two', message: 'Sync or resolve pending actions before leaving.'}]);
});

test('non-error failures are stringified and an empty target list is a no-op', async () => {
  const failed = await deleteMatchesBulk([{match: match('x'), local: true}], {
    deleteLocal: async () => { throw 'plain failure'; },
    leaveMatch: async () => {},
  });
  assert.deepEqual(failed, {deletedIds: [], failures: [{id: 'x', message: 'plain failure'}]});
  const empty = await deleteMatchesBulk([], {
    deleteLocal: async () => { throw new Error('must not be called'); },
    leaveMatch: async () => { throw new Error('must not be called'); },
  });
  assert.deepEqual(empty, {deletedIds: [], failures: []});
});
