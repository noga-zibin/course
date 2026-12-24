import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createMatchDiagnostics, matchDiagnosticScope} from '../src/core/match-diagnostics';

const ALICE = matchDiagnosticScope('https://example.test', 'fixture-alice')!;
const BOB = matchDiagnosticScope('https://example.test', 'fixture-bob')!;

function memoryStorage() {
  let value: string | null = null;
  return {
    getItem: async () => value,
    setItem: async (_key: string, next: string) => { value = next; },
    removeItem: async () => { value = null; },
  };
}

test('retains its last durable match/chat state across a restart without a shutdown event', async () => {
  const storage = memoryStorage();
  let now = 1000;
  const first = createMatchDiagnostics(storage, () => now);
  await first.setScope(ALICE);
  await first.record(ALICE, 'match_enter');
  await first.record(ALICE, 'chat_open_requested');
  await first.record(ALICE, 'chat_open');
  now += 10_000;
  await first.record(ALICE, 'foreground_tick');
  now += 10_000;
  await first.record(ALICE, 'foreground_tick');
  assert.deepEqual(first.previousRun(ALICE), []);

  const relaunched = createMatchDiagnostics(storage, () => now);
  await relaunched.setScope(ALICE);
  assert.deepEqual(relaunched.previousRun(ALICE), [
    {at: 1000, kind: 'match_enter'}, {at: 1000, kind: 'chat_open_requested'},
    {at: 1000, kind: 'chat_open'}, {at: now, kind: 'foreground_tick'},
  ]);
  now += 24 * 60 * 60 * 1000;
  assert.deepEqual(relaunched.previousRun(ALICE), []);
});

test('scope changes discard prior data and reject delayed old-owner callbacks', async () => {
  assert.equal(matchDiagnosticScope('https://example.test/path?ignored=secret', 'fixture-alice'), ALICE);
  assert.equal(matchDiagnosticScope('https://example.test'), null);
  const storage = memoryStorage();
  const first = createMatchDiagnostics(storage);
  await first.setScope(ALICE);
  await first.record(ALICE, 'chat_open');
  const otherOrigin = createMatchDiagnostics(storage);
  await otherOrigin.setScope(matchDiagnosticScope('https://other.test', 'fixture-alice'));
  assert.deepEqual(otherOrigin.previousRun(ALICE), []);
  await first.record(ALICE, 'chat_closed');
  const relaunched = createMatchDiagnostics(storage);
  const opening = relaunched.setScope(ALICE);
  void relaunched.setScope(BOB);
  void relaunched.record(ALICE, 'chat_open');
  await opening;
  assert.deepEqual(relaunched.previousRun(BOB), []);
  assert.equal(await storage.getItem(), null);
});

test('keeps a bounded allowlisted history, without classifying normal background and resume as a hang', async () => {
  const storage = memoryStorage();
  const recorder = createMatchDiagnostics(storage, () => 1000);
  await recorder.setScope(ALICE);
  for (let count = 0; count < 30; count++) await recorder.record(ALICE, 'chat_open');
  await recorder.record(ALICE, 'chat_close_requested');
  await recorder.record(ALICE, 'chat_closed');
  await recorder.record(ALICE, 'app_background');
  await recorder.record(ALICE, 'app_active');
  const saved = JSON.parse((await storage.getItem())!);
  assert.equal(saved.entries.length, 24);
  saved.entries.at(-1).unexpected = 'not part of the public breadcrumb';
  saved.entries.push({at: 1000, kind: 'not_allowlisted'});
  await storage.setItem('', JSON.stringify(saved));

  const relaunched = createMatchDiagnostics(storage, () => 1000);
  await relaunched.setScope(ALICE);
  const events = relaunched.previousRun(ALICE);
  assert.deepEqual(events.slice(-4).map(event => event.kind), ['chat_close_requested', 'chat_closed', 'app_background', 'app_active']);
  assert.deepEqual(events.at(-1), {at: 1000, kind: 'app_active'});
});
