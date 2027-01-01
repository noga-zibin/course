// Hosted-only exercise of the same visible Portal controls as the ordinary blind smoke.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createHash, randomBytes} from 'node:crypto';
import {lstat, mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';
import {checkObservationOrdinal} from './blind-play-smoke.mjs';

const [catalog, output] = process.argv.slice(2).map(value => path.resolve(value));
const chain = randomBytes(16).toString('hex');
const moves = [4, 1, 5, 2, 6];
const checkTiming = process.env.BLIND_PLAY_CHECK_NATIVE_TIMING === '1';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const accepted = events => events.filter(event =>
  ['match_update', 'match_finished'].includes(event.kind) && event.operation === 'move');
const json = value => JSON.stringify(value) + '\n';

async function eventsFrom(evidence) {
  const text = await readFile(path.join(evidence, 'events.jsonl'), 'utf8');
  return text.trim().split('\n').filter(Boolean).map(JSON.parse);
}

async function start(name, checkpoint, {game = catalog, players = 2, prior, withheld = [], timing} = {}) {
  // Evidence remains at the same depth as ordinary smoke artifacts. The input
  // checkpoint is kept in a sibling directory omitted from artifact globs.
  const setup = path.join(output, `${name}-input`);
  const evidence = path.join(output, name);
  await mkdir(setup, {mode: 0o700});
  const configured = path.join(setup, 'setup.json');
  // The Linux runner and the disposable Python fixture share CLOCK_MONOTONIC.
  const opened = process.hrtime.bigint();
  const deadline = String(opened + 300_000_000_000n);
  await writeFile(configured, json({catalog: game, mode: 'multiplayer', players,
    ...(checkTiming && (timing ?? {native_request_evidence: true, native_deadline_ns: deadline})),
    width: 1200, height: 960, mobile: false,
    allowed_seats: Array.from({length: players}, (_, i) => i + 1), wait_for_turn: true, checkpoint}),
  {mode: 0o600});
  if (prior) await writeFile(path.join(setup, 'checkpoint.json'), prior, {mode: 0o600});

  const child = spawn(process.execPath, ['audit/blind-play-host.mjs', configured, evidence],
    {stdio: ['pipe', 'pipe', 'inherit']});
  const ended = new Promise((resolve, reject) => {
    child.once('exit', (code, signal) => resolve({code, signal}));
    child.once('error', reject);
  });
  const lines = createInterface({input: child.stdout})[Symbol.asyncIterator]();
  let ordinal = 0;
  let seat = 1;
  const receipts = [];

  async function act(command) {
    child.stdin.write(json(command));
    const response = await lines.next();
    assert(!response.done, `${name} host exited at ${command.action}`);
    const reply = JSON.parse(response.value);
    if (checkTiming) {
      const known = ['switch_seat', 'probe_waiting_seat', 'observe', 'tap', 'drag', 'scroll', 'key'].includes(command.action);
      receipts.push({
        kind: 'host_reply', sequence: receipts.length + 1, active: false,
        command: known ? command.action : null, command_seat: known ? command.seat ?? seat : null,
        ok: reply.ok, ordinal: reply.view?.ordinal ?? null,
        command_sha256: sha256(json(command)), reply_sha256: sha256(response.value + '\n'),
      });
    }
    return reply;
  }

  async function observe() {
    const response = await act({action: 'observe'});
    assert.equal(response.ok, true);
    assert.deepEqual(Object.keys(response).sort(), ['ok', 'view']);
    const {view} = response;
    assert.deepEqual(Object.keys(view).sort(),
      ['controls', 'height', 'ordinal', 'screenshot', 'seat', 'seats', 'text', 'width']);
    assert.equal(view.seat, seat);
    assert.equal(view.seats, players);
    assert.equal(view.screenshot.mime_type, 'image/jpeg');
    const visibleMetadata = JSON.stringify({text: view.text, controls: view.controls});
    assert(![chain, deadline, ...withheld].some(value => visibleMetadata.includes(value)), 'Private checkpoint data reached a reviewer');
    await checkObservationOrdinal(ordinal, view, () => eventsFrom(evidence));
    ordinal = view.ordinal;
    return view;
  }

  return {
    child, ended, evidence, lines, act, observe, opened, deadline, receipts,
    tap: async ({x, y}) => assert.deepEqual(await act({action: 'tap', x, y}), {ok: true}),
    switchTo: async next => {
      const result = await act({action: 'switch_seat', seat: next});
      if (result.ok) seat = next;
      return result.ok;
    },
    currentSeat: () => seat,
    events: () => eventsFrom(evidence),
    finish: async () => {
      child.stdin.end();
      assert.deepEqual(await ended, {code: 0, signal: null});
      return eventsFrom(evidence);
    },
  };
}

async function control(host, pattern, scroll = false) {
  for (let attempt = 0; attempt < 24; attempt++) {
    const view = await host.observe();
    const button = view.controls.find(item => !item.disabled && pattern.test(item.label));
    if (button) return button;
    if (scroll && attempt % 2 === 1) {
      assert.deepEqual(await host.act({action: 'scroll', x: 600, y: 850, deltaX: 0, deltaY: 400}), {ok: true});
    }
    await delay(250);
  }
  assert.fail(`No visible control ${pattern}`);
}

async function play(host, first, last) {
  for (let index = first; index < last; index++) {
    let played = false;
    for (let attempt = 0; attempt < 32 && !played; attempt++) {
      const view = await host.observe();
      const decline = view.controls.find(item => !item.disabled && /^Don[’']t send$/.test(item.label));
      const cell = view.controls.find(item => !item.disabled && item.label === `Cell ${moves[index]}`);
      if (decline) await host.tap(decline);
      else if (cell) {
        await host.tap(cell);
        // The server receipt can arrive shortly after the physical gesture.
        for (let flush = 0; flush < 12 && !played; flush++) {
          played = accepted(await host.events()).some(event => event.moves === index + 1);
          if (!played) await delay(100);
        }
      } else assert.equal(await host.switchTo(host.currentSeat() === 1 ? 2 : 1), true);
      if (!played) await delay(240);
    }
    assert(played, `Expected native acceptance of move ${index + 1}`);
  }
}

async function noCheckpointTool(host) {
  for (const action of ['checkpoint', 'checkpoint_save', 'checkpoint_resume', 'read_file']) {
    assert.deepEqual(await host.act({action}), {ok: false});
  }
}

async function rejectResume(name, checkpoint, options) {
  const host = await start(`resume-invalid-${name}`, checkpoint, options);
  try {
    // Queue an ordinary action to distinguish startup refusal from a tool
    // rejection after a browser has loaded. No protocol response is allowed.
    host.child.stdin.on('error', error => { if (error.code !== 'EPIPE') throw error; });
    host.child.stdin.end(json({action: 'observe'}));
    assert.equal((await host.lines.next()).done, true, `${name} opened a tool session`);
    const {code, signal} = await host.ended;
    assert(Number.isInteger(code) && code > 0 && signal === null, `${name} did not exit with a startup error`);
    for (const file of ['frame-00001.jpg', 'checkpoint.json']) {
      await assert.rejects(lstat(path.join(host.evidence, file)), {code: 'ENOENT'});
    }
  } finally {
    if (host.child.exitCode === null) host.child.kill('SIGTERM');
  }
}

function verifyTiming(host, events, accounts, operations) {
  const replies = events.filter(event => event.kind === 'host_reply');
  assert.equal(replies.length, host.receipts.length);
  const endings = events.filter(event => event.kind === 'host_pipe_closed');
  assert.deepEqual(endings, [{kind: 'host_pipe_closed', commands: replies.length, seats: 2, deadline_ns: host.deadline}]);
  assert(events.indexOf(endings[0]) > events.indexOf(replies.at(-1)));
  let previous = host.opened;
  for (const [index, {received_ns, written_ns, ...receipt}] of replies.entries()) {
    assert.deepEqual(receipt, host.receipts[index]);
    assert(previous <= BigInt(received_ns) && BigInt(received_ns) <= BigInt(written_ns));
    assert(BigInt(written_ns) < BigInt(host.deadline));
    previous = BigInt(written_ns);
  }
  const updates = events.filter(event => ['match_update', 'match_finished'].includes(event.kind));
  const rows = events.filter(event => event.kind === 'native_timing');
  assert.equal(events[0].native_deadline_ns, host.deadline);
  assert.equal(events[0].native_request_evidence, true);
  assert.deepEqual(updates.map(event => event.operation), operations);
  assert.equal(rows.length, updates.length);
  assert.equal(new Set(updates.map(event => event.native_id)).size, updates.length);
  for (const update of updates) {
    assert.match(update.native_id, /^[a-f0-9]{32}$/);
    assert(update.request_start && update.response_observed);
    const row = rows.find(item => item.id === update.native_id);
    assert(row, 'Each accepted match response needs exactly one fixture receipt');
    assert.deepEqual(row, {
      kind: 'native_timing', id: update.native_id, seat: update.seat, operation: update.operation,
      account: sha256(accounts[update.seat - 1]).slice(0, 20), match: update.match, moves: update.moves,
      start_ns: row.start_ns, end_ns: row.end_ns,
    });
    assert.match(row.start_ns, /^[1-9][0-9]*$/);
    assert.match(row.end_ns, /^[1-9][0-9]*$/);
    assert(host.opened <= BigInt(row.start_ns) && BigInt(row.start_ns) <= BigInt(row.end_ns));
    assert(BigInt(row.end_ns) < BigInt(host.deadline) && BigInt(row.end_ns) <= process.hrtime.bigint());
  }
}

async function verifyResume() {
  // The ordinary workflow step ran without the opt-in on the same product.
  const ordinary = path.join(output, 'multiplayer');
  assert(!(await eventsFrom(ordinary)).some(event => event.kind.startsWith('checkpoint_') ||
    ['native_timing', 'host_reply', 'host_pipe_closed'].includes(event.kind) ||
    Object.hasOwn(event, 'native_id') || Object.hasOwn(event, 'native_deadline_ns')));
  await assert.rejects(lstat(path.join(ordinary, 'checkpoint.json')), {code: 'ENOENT'});

  const [fixture] = JSON.parse(await readFile(catalog, 'utf8'));
  const testCatalog = path.join(output, 'checkpoint-catalog.json');
  const wrongTitle = path.join(output, 'checkpoint-different-title.json');
  // Permit the negative roster case to pass ordinary catalog setup checks.
  const roster = {...fixture, allowed_player_counts: [2, 3]};
  await writeFile(testCatalog, json([roster]));
  await writeFile(wrongTitle, json([{...roster, id: 'blind-smoke-different-title'}]));

  const first = await start('resume-segment-1', {chain, segment: 1}, {game: testCatalog});
  let prefix;
  try {
    await noCheckpointTool(first);
    if (checkTiming) {
      // A refused gesture still has to pair with the broker's action and seat.
      assert.deepEqual(await first.act({action: 'tap', x: -2, y: 30}), {ok: false});
      assert.equal(await first.switchTo(2), false, 'No invitation yet');
      assert.deepEqual(await first.act({action: 'probe_waiting_seat', seat: 2}), {ok: false});
    }
    await first.tap(await control(first, /^Players: 2$/));
    await first.tap(await control(first, /^Invite your friends to play$/, true));
    await first.tap(await control(first, /^Create invite$/));
    for (let attempt = 0; first.currentSeat() !== 2 && attempt < 15; attempt++) {
      if (!await first.switchTo(2)) await delay(250);
    }
    assert.equal(first.currentSeat(), 2);
    await first.tap(await control(first, /^Join match$/, true));
    await play(first, 0, 2);
    prefix = await first.finish();
  } finally {
    if (first.child.exitCode === null) first.child.kill('SIGTERM');
  }
  const saved = prefix.at(-1);
  const priorPath = path.join(first.evidence, 'checkpoint.json');
  const prior = await readFile(priorPath);
  const checkpointDigest = sha256(prior);
  assert.equal((await lstat(priorPath)).mode & 0o077, 0);
  const stored = JSON.parse(prior);
  assert.deepEqual(Object.keys(stored).sort(), ['accounts', 'binding', 'format', 'match']);
  assert.equal(stored.format, 1);
  assert.equal(stored.binding.catalog_sha256, sha256(await readFile(testCatalog)));
  assert.equal(stored.binding.game, fixture.id);
  assert.equal(stored.binding.version, fixture.version);
  assert.equal(stored.binding.players, 2);
  assert.equal(stored.accounts.length, 2);
  assert(stored.accounts.every(account => typeof account === 'string' && account.length > 0));
  assert.equal(new Set(stored.accounts).size, 2);
  assert.deepEqual(stored.match.moves.map(move => [move.move_number, stored.accounts.indexOf(move.made_by_user_id) + 1]),
    accepted(prefix).map(move => [move.moves, move.seat]));
  assert(!/"(?:password|access_token|refresh_token|cookies|storageState|origin)"\s*:/.test(prior.toString()),
    'Checkpoint retained credentials or browser session state');
  assert.deepEqual(saved, {kind: 'checkpoint_saved', chain, segment: 1,
    match: sha256(stored.match.id).slice(0, 20), moves: 2, checkpoint_sha256: checkpointDigest});
  assert(!prefix.some(event => event.kind === 'match_finished'));

  const resume = {chain, segment: 2, resume: {checkpoint_sha256: checkpointDigest, moves: 2}};
  const source = {game: testCatalog, prior};
  if (checkTiming) {
    await rejectResume('deadline-format', resume, {...source, timing: {native_request_evidence: true, native_deadline_ns: '01'}});
    await rejectResume('deadline-alone', resume, {...source, timing: {native_deadline_ns: '123456789'}});
  }
  const wrongDigest = `${checkpointDigest[0] === '0' ? '1' : '0'}${checkpointDigest.slice(1)}`;
  await rejectResume('digest', {...resume, resume: {...resume.resume, checkpoint_sha256: wrongDigest}}, source);
  await rejectResume('title', resume, {...source, game: wrongTitle});
  await rejectResume('roster', resume, {...source, players: 3});
  await rejectResume('segment', {...resume, segment: 3}, source);
  // Preserve every other byte, including server integers beyond JS precision.
  const accountField = `"accounts":${JSON.stringify(stored.accounts)}`;
  const checkpointText = prior.toString('utf8');
  assert.equal(checkpointText.split(accountField).length, 2, 'Expected exactly one serialized account list');
  const wrongAccounts = Buffer.from(checkpointText.replace(accountField,
    `"accounts":${JSON.stringify([...stored.accounts].reverse())}`));
  await rejectResume('accounts', {...resume, resume: {...resume.resume, checkpoint_sha256: sha256(wrongAccounts)}},
    {...source, prior: wrongAccounts});

  const next = await start('resume-segment-2', resume, {...source, withheld: [checkpointDigest, ...stored.accounts]});
  let suffix;
  try {
    await noCheckpointTool(next);
    assert.equal(await next.switchTo(2), true, 'Guest account is available immediately without a second join');
    await play(next, 2, moves.length);
    let finished = false;
    for (let attempt = 0; attempt < 24 && !finished; attempt++) {
      await next.observe();
      finished = (await next.events()).some(event => event.kind === 'finished_board' && event.match === saved.match);
      if (!finished) await delay(250);
    }
    assert(finished, 'No synchronized terminal screenshot after resume');
    suffix = await next.finish();
  } finally {
    if (next.child.exitCode === null) next.child.kill('SIGTERM');
  }
  assert.deepEqual(suffix.filter(event => event.kind === 'checkpoint_resumed'),
    [{...saved, kind: 'checkpoint_resumed', segment: 2}]);
  assert.equal(suffix[1].kind, 'checkpoint_resumed', 'Resume evidence must precede reviewer actions');
  if (checkTiming) {
    verifyTiming(first, prefix, stored.accounts, ['create', 'join', 'move', 'move']);
    verifyTiming(next, suffix, stored.accounts, ['move', 'move', 'move']);
  }
  assert(!suffix.some(event => event.kind === 'checkpoint_saved' || ['create', 'join'].includes(event.operation)));
  await assert.rejects(lstat(path.join(next.evidence, 'checkpoint.json')), {code: 'ENOENT'});
  assert.equal(sha256(await readFile(priorPath)), checkpointDigest);
  const history = [...accepted(prefix), ...accepted(suffix)];
  assert.deepEqual(history.map(event => event.moves), [1, 2, 3, 4, 5]);
  assert(history.every(event => event.match === saved.match && event.seats === 2));
  assert.deepEqual(history.map(event => event.seat), Array.from({length: 5}, (_, i) => history[i % 2].seat));
  assert.notEqual(history[0].seat, history[1].seat);
  assert.equal(history.at(-1).kind, 'match_finished');
  assert.equal(history.at(-1).status, 'over');
  assert(history.at(-1).outcome, 'Final accepted move did not carry a native result');
  const terminal = suffix.find(event => event.kind === 'finished_board' && event.match === saved.match);
  const frame = suffix.find(event => event.kind === 'observation' && event.ordinal === terminal.ordinal);
  assert(frame?.metadata_synchronized && frame.seat === terminal.seat && frame.image === terminal.image);
  for (const events of [prefix, suffix]) {
    const publicObservations = JSON.stringify(events.filter(event => event.kind === 'observation'));
    assert(!stored.accounts.some(account => publicObservations.includes(account)) && !publicObservations.includes(chain),
      'Archived screenshot metadata revealed private checkpoint data');
  }
}

await verifyResume();
