// Trusted host process. The reviewer receives only the JSON-lines interface;
// neither its setup file nor its private evidence is visible to the reviewer.
import {spawn} from 'node:child_process';
import {createHash, randomBytes} from 'node:crypto';
import {createRequire} from 'node:module';
import {appendFile, lstat, mkdir, mkdtemp, readFile, rename, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createInterface} from 'node:readline';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {isDeepStrictEqual} from 'node:util';
import {
  observePage, participantName, recheckTerminalObservation, recheckTurnObservation, recheckWalkthroughObservation,
  visibleTurnReady, visibleWalkthroughEnd, waitForComputerStage, waitForScrollLayout,
} from './blind-play-observation.mjs';

const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('../', import.meta.url));
const modes = new Set(['computer', 'pass_and_play', 'multiplayer']);
const keys = new Set([
  'Tab', 'Shift+Tab', 'Enter', 'Space', 'Escape', 'ArrowUp', 'ArrowDown',
  'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'Home', 'End',
]);
const childEnvironment = Object.fromEntries(
  Object.entries(process.env).filter(([key]) => ['PATH', 'LANG', 'TZ'].includes(key)),
);
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const nanoseconds = value => typeof value === 'string' && /^[1-9][0-9]*$/.test(value);
const fail = () => { throw new Error('Blind play request unavailable'); };
const bounded = (value, min, max) => Number.isInteger(value) && value >= min && value <= max;
const gameId = value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,96}$/.test(value);
const inviteCode = value => typeof value === 'string' && /^[a-z]{4,32}$/.test(value);
let diagnostics = false;
let starting = 'trusted setup';

class UnsupportedSetup extends Error {}
class DisposableStartupError extends Error {}

async function limitPlaywrightDispatchers(choice, setupPath, evidence) {
  if (choice === undefined || choice === false) return;
  if (choice !== true) throw new UnsupportedSetup('limit_playwright_dispatchers must be a boolean.');

  const cgroup = await readFile('/proc/self/cgroup', 'utf8').catch(() => '');
  const stockScope = /^0::\/buildplay\.slice\/buildplay-audits\.slice\/buildplay-blind-play-[a-f0-9]{24}\.service$/;
  if (!stockScope.test(cgroup.trim()) || path.resolve(root) !== '/run/blind/repo' ||
      setupPath !== '/run/blind/input/setup.json' || evidence !== '/run/blind/output/receipt') {
    throw new UnsupportedSetup('Bounded browser memory is available only through the isolated VM blind-review launcher.');
  }

  try {
    const packagePath = require.resolve('playwright/package.json');
    const playwright = createRequire(packagePath);
    const bundle = playwright.resolve('playwright-core/lib/coreBundle');
    if (packagePath !== '/run/blind/node/playwright/package.json' ||
        bundle !== '/run/blind/node/playwright-core/lib/coreBundle.js' ||
        playwright(packagePath).version !== '1.64.1' || playwright('playwright-core/package.json').version !== '1.64.1' ||
        digest(await readFile(bundle)) !== '829521b67ed7be90c7d6d6098ff39f2241562d47e4ad7ccab13710924a56001d') {
      throw new Error('Unverified Playwright audit dependency');
    }
    // Use the exact bundle measured in the hosted pair. The override is
    // process-local and applies to every dispatcher bucket in this host.
    playwright(bundle).server.setMaxDispatchersForTest(256);
  } catch {
    throw new UnsupportedSetup('Bounded browser memory requires the verified Playwright 1.64.1 bundle in the VM audit depot.');
  }
}

function setupOf(settings, game) {
  const {mode, players, width = 390, height = 844, mobile = true} = settings;
  const allowed = settings.allowed_seats ?? [1];
  const waitForTurn = settings.wait_for_turn === true;
  const seats = mode === 'multiplayer' ? players : 1;
  if (!modes.has(mode) || !bounded(players, 1, 10) ||
      !game.allowed_player_counts?.includes(players) || (mode !== 'pass_and_play' && players < 2) ||
      (game.supported_match_kinds && !game.supported_match_kinds.includes(mode))) {
    throw new UnsupportedSetup('The pinned game does not offer the assigned match kind and roster.');
  }
  if (!gameId(game.id) || !bounded(game.version, 1, Number.MAX_SAFE_INTEGER) ||
      game.renderer_type !== 'declarative' ||
      !bounded(width, 300, 1920) || !bounded(height, 300, 1200) || typeof mobile !== 'boolean' ||
      !Array.isArray(allowed) || !allowed.includes(1) || new Set(allowed).size !== allowed.length ||
      allowed.some(seat => !bounded(seat, 1, seats))) fail();
  if ((settings.wait_for_turn !== undefined && typeof settings.wait_for_turn !== 'boolean') ||
      (settings.native_request_evidence !== undefined && typeof settings.native_request_evidence !== 'boolean') ||
      (waitForTurn && (mode !== 'multiplayer' || allowed.length !== players))) fail();
  const deadline = settings.native_deadline_ns;
  if (deadline !== undefined && (!nanoseconds(deadline) || !settings.native_request_evidence ||
      mode !== 'multiplayer' || !settings.checkpoint)) fail();
  return {mode, players, width, height, mobile, seats, allowed,
    ...(waitForTurn ? {wait_for_turn: true} : {}),
    ...(deadline && {native_deadline_ns: deadline}),
    ...(settings.native_request_evidence ? {native_request_evidence: true} : {})};
}

async function checkpointSettings(settings, setupPath, setup, game, catalog, asset) {
  const checkpoint = settings.checkpoint;
  if (checkpoint === undefined) return null;
  const {chain, segment, resume} = checkpoint ?? {};
  if (typeof chain !== 'string' || !/^[a-f0-9]{32}$/.test(chain) ||
      !bounded(segment, 1, Number.MAX_SAFE_INTEGER) ||
      Object.keys(checkpoint).length !== (segment === 1 ? 2 : 3) ||
      setup.mode !== 'multiplayer' ||
      !isDeepStrictEqual(setup.allowed, Array.from({length: setup.players}, (_, index) => index + 1)) ||
      (segment === 1 ? resume !== undefined
        : typeof resume?.checkpoint_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(resume.checkpoint_sha256) ||
          !bounded(resume.moves, 1, Number.MAX_SAFE_INTEGER) || Object.keys(resume).length !== 2)) {
    throw new UnsupportedSetup('Invalid trusted blind-checkpoint setup.');
  }
  const binding = {
    chain, segment, game: game.id, version: game.version, catalog_sha256: digest(catalog),
    portal_assets_sha256: digest(asset), players: setup.players, ...(resume && {resume}),
  };
  let input;
  if (resume) {
    const source = path.join(path.dirname(setupPath), 'checkpoint.json');
    const stat = await lstat(source);
    if (!stat.isFile() || stat.size > 64 * 1024 * 1024 || (stat.mode & 0o077)) fail();
    input = await readFile(source);
    if (digest(input) !== resume.checkpoint_sha256) fail();
  }
  return {binding, input};
}

function startDisposableServer(catalog, directory, checkpoint, deadline) {
  const ready = path.join(directory, 'ready');
  const child = spawn(process.env.E2E_PYTHON || 'python3', ['e2e/start-server.py'], {
    cwd: root,
    detached: true,
    stdio: ['ignore', diagnostics ? 'inherit' : 'ignore', diagnostics ? 'inherit' : 'pipe'],
    env: {...childEnvironment, HOME: directory, TMPDIR: directory, PYTHONDONTWRITEBYTECODE: '1',
      E2E_BLIND_PLAY: '1', E2E_GAME_CATALOG: catalog, E2E_READY_FILE: ready,
      ...(deadline && {E2E_BLIND_DEADLINE_NS: deadline}),
      ...(checkpoint && {E2E_BLIND_CHECKPOINT_DIR: directory})},
  });
  const completed = new Promise(resolve => child.once('close', resolve));
  let exited = false;
  let lastError = '';
  child.stderr?.on('data', chunk => { lastError = (lastError + chunk.toString()).slice(-8000); });
  child.once('error', error => {
    lastError += `\n${error.code || error.name}\n`;
    exited = true;
  });
  child.once('exit', () => { exited = true; });
  const stop = () => {
    if (!exited) {
      exited = true;
      try { process.kill(-child.pid, 'SIGTERM'); } catch {}
    }
    return completed;
  };
  async function origin() {
    const deadline = Date.now() + 60_000;
    while (!exited && Date.now() < deadline) {
      try {
        const port = Number(await readFile(ready, 'ascii'));
        if (!bounded(port, 1, 65535)) fail();
        const origin = `http://127.0.0.1:${port}`;
        const health = await fetch(origin + '/health', {signal: AbortSignal.timeout(1000), redirect: 'error'});
        if (health.ok) return origin;
      } catch {}
      await delay(150);
    }
    // Staff-only launch diagnostics use exception types and exact missing
    // runtime dependencies, never full tracebacks from live game content.
    const dependency = lastError.match(/ModuleNotFoundError: No module named '((?:game_platform\.)?[a-zA-Z_][\w.]*)'/)?.[1];
    const asset = lastError.match(/FileNotFoundError:.*'(\/run\/blind\/repo\/[A-Za-z0-9_./-]+)'/)?.[1];
    const code = lastError.match(/^\s*([A-Za-z]+Error|ENOENT|EACCES)(?::|\s*$)/m)?.[1];
    const detail = dependency || asset || code;
    throw new DisposableStartupError(detail ? `Disposable server startup failed (${detail}).`
      : exited ? 'The disposable server exited before becoming healthy.'
        : 'The disposable server did not become healthy before its startup deadline.');
  }
  async function checkpointAfterDrain(value) {
    if (exited || (!value && !deadline)) fail();
    // A terminal segment drains the same server without requesting a save.
    const request = path.join(directory, value ? 'checkpoint-close.json' : 'native-close');
    await writeFile(request + '.pending', JSON.stringify(value), {mode: 0o600, flag: 'wx'});
    await rename(request + '.pending', request);
    const code = await Promise.race([completed, delay(20_000, null, {ref: false})]);
    if (code !== 0) fail();
    return value ? readFile(path.join(directory, 'checkpoint-output.json')) : null;
  }
  return {origin, stop, checkpointAfterDrain};
}

// Compare the drained fixture log with the browser receipts by opaque ID.
// The command target can differ from the account that sent the request.
async function nativeTiming(directory, expected, deadline) {
  const file = path.join(directory, 'native-timing.jsonl');
  const info = await lstat(file);
  if (!info.isFile() || info.nlink !== 1 || info.uid !== process.getuid() ||
      (info.mode & 0o777) !== 0o600 || !expected.size || info.size > expected.size * 1024) fail();
  const text = await readFile(file, 'utf8');
  if (!text.endsWith('\n')) fail();
  const rows = text.slice(0, -1).split('\n');
  if (rows.length !== expected.size) fail();
  return rows.map(line => {
    // All seven scalar fields are decimal or ASCII identifiers. Counting
    // separators also rejects duplicate JSON keys hidden by JSON.parse.
    const row = JSON.parse(line);
    const {id, start_ns, end_ns, ...fields} = row;
    const receipt = expected.get(id);
    // Linux hrtime and the fixture's monotonic_ns share CLOCK_MONOTONIC.
    if (!receipt || line.split(':').length !== 8 ||
        !isDeepStrictEqual(fields, receipt.fields) || !nanoseconds(start_ns) || !nanoseconds(end_ns) ||
        BigInt(start_ns) < receipt.sent || BigInt(end_ns) > receipt.observed ||
        BigInt(start_ns) > BigInt(end_ns) || BigInt(end_ns) >= BigInt(deadline)) fail();
    expected.delete(id);
    return {kind: 'native_timing', ...row, seat: receipt.seat};
  });
}

export async function validateLoadedGame(origin, game) {
  const response = await fetch(`${origin}/games/${game.id}/versions/${game.version}`, {
    signal: AbortSignal.timeout(10_000), redirect: 'error',
  });
  if (!response.ok) fail();
  const loaded = await response.json();
  const fields = [
    'id', 'version', 'name', 'description', 'server_code', 'code', 'game_schemas',
    'declarative_ui', 'allowed_player_counts', 'supported_match_kinds', 'all_state_public',
    'pass_and_play_handoff', 'walkthrough', 'translations', 'game_logic_rules',
    'game_ui_rules', 'tutorial_html', 'tutorial_text', 'interactive_tutorial', 'match_display',
  ];
  const mismatches = fields.filter(field => !isDeepStrictEqual(loaded[field] ?? null, game[field] ?? null));
  if (mismatches.length) {
    if (diagnostics) process.stderr.write(`Mismatched disposable package fields: ${mismatches.join(', ')}\n`);
    fail();
  }
}

async function validateResumedSeats(origin, resumed, binding) {
  const accounts = new Set(resumed.accounts.map(account => account?.id));
  if (accounts.size !== binding.players || [...accounts].some(id => !gameId(id))) fail();
  for (const user of resumed.accounts) {
    if (typeof user.password !== 'string') fail();
    const response = await fetch(origin + '/matches/' + resumed.id, {
      headers: {'x-user-id': user.id, 'x-user-password': user.password},
      signal: AbortSignal.timeout(10_000), redirect: 'error',
    });
    if (!response.ok) fail();
    const match = await response.json();
    if (match.id !== resumed.id || match.game_id !== binding.game || match.game_version !== binding.version ||
        match.match_kind !== 'multiplayer' || match.status !== 'ongoing' ||
        match.target_player_count !== binding.players || match.move_count !== binding.resume.moves ||
        match.owner_user_id !== resumed.accounts[0].id || match.invite_code !== resumed.code ||
        !isDeepStrictEqual(new Set(match.players.map(player => player.user_id)), accounts)) fail();
  }
}

// Identify broker attempts before validation can refuse them. Keep arbitrary
// tool names, arguments and unassigned seat numbers out of the receipt.
export function identifyHostCommand(command, seat, allowed) {
  const action = command?.action;
  if (action === 'switch_seat' || action === 'probe_waiting_seat') {
    if (!allowed.includes(command.seat)) return null;
    seat = command.seat;
  } else if (!['observe', 'tap', 'drag', 'scroll', 'key'].includes(action)) return null;
  return {command: action, command_seat: seat, active: true};
}

function gesture(command, width, height) {
  function point(value) {
    if (value === null || typeof value !== 'object' ||
        !bounded(value.x, 0, width - 1) || !bounded(value.y, 0, height - 1)) fail();
    return {x: value.x, y: value.y};
  }
  const {action} = command;
  if (action === 'tap') return {action, ...point(command)};
  if (action === 'drag') return {action, from: point(command.from), to: point(command.to)};
  if (action === 'scroll') {
    if (!bounded(command.deltaX, -1200, 1200) || !bounded(command.deltaY, -1200, 1200)) fail();
    return {action, ...point(command), deltaX: command.deltaX, deltaY: command.deltaY};
  }
  if (action === 'key' && keys.has(command.key)) return {action, key: command.key};
  fail();
}

async function drag(page, touch, from, to) {
  if (!touch) {
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    try {
      await page.mouse.move(to.x, to.y, {steps: 8});
    } finally {
      await page.mouse.up();
    }
    return;
  }
  const send = (type, points) => touch.send('Input.dispatchTouchEvent', {type, touchPoints: points});
  await send('touchStart', [{...from, id: 1}]);
  try {
    for (let step = 1; step <= 8; step++) {
      await send('touchMove', [{
        x: from.x + (to.x - from.x) * step / 8,
        y: from.y + (to.y - from.y) * step / 8,
        id: 1,
      }]);
    }
  } finally {
    await send('touchEnd', []);
  }
}

// Private examiner metadata only. The Portal runs all automatic opening
// turns before its first save. A move count alone cannot distinguish them
// from a human move. Never copy a board, move payload or account ID here.
export function computerOpening(match, owner, seats) {
  const save = match.single_player_state;
  if (!save || !owner || match.owner_user_id !== owner || !Array.isArray(match.players) ||
      match.players.length !== seats || match.cloud_revision !== 1 || match.match_kind !== 'computer' ||
      match.status !== 'ongoing' || !['easy', 'medium', 'hard'].includes(save.computer_difficulty) ||
      ['id', 'game_id', 'game_version', 'match_kind', 'status', 'move_count', 'owner_user_id']
        .some(key => save[key] !== match[key]) ||
      !Array.isArray(save.moves) || save.moves.length > 200 || save.moves.length !== match.move_count ||
      !Array.isArray(save.players) || save.players.length !== match.players.length) return null;

  const human = save.players.findIndex(player => player?.kind === 'human');
  if (human < 0 || !save.players.every((player, index) => {
    const seat = match.players[index];
    return player?.player_index === index && seat?.player_index === index &&
      player.kind === (index === human ? 'human' : 'computer') && seat.kind === player.kind &&
      (index !== human || (player.user_id === match.owner_user_id && seat.user_id === player.user_id));
  })) return null;

  const actors = [];
  let turn = save.initialTurn;
  for (const move of save.moves) {
    // Mirror Portal practiceComputers, including its 200-move ceiling.
    if (!Array.isArray(turn) || !turn.every(index => bounded(index, 0, seats - 1)) ||
        move?.move_number !== actors.length + 1 ||
        !bounded(move.player_index, 0, save.players.length - 1) ||
        turn.find(index => index !== human) !== move.player_index) return null;
    actors.push(move.player_index);
    turn = move.next_turn_player_indices;
  }
  if (![turn, save.turn_of_player_indices, match.turn_of_player_indices]
    .every(indices => isDeepStrictEqual(indices, [human]))) return null;
  return {difficulty: save.computer_difficulty, human_index: human, computer_indices: actors};
}

export function computerDifficultyTargets({synchronized, text, controls}) {
  if (!synchronized || !/^Computer\s+difficulty$/m.test(text)) return [];
  const labels = ['Easy', 'Medium', 'Hard'];
  const choices = controls.filter(control => control.role === 'button' && labels.includes(control.label));
  if (choices.length !== labels.length || new Set(choices.map(control => control.label)).size !== labels.length) return [];
  return choices.filter(control => !control.disabled);
}

export async function perform(session, command) {
  const {page, touch, difficultyTargets} = session;
  // Only the next physical gesture can use the delivered picker geometry.
  session.difficultyTargets = undefined;
  session.waitForOpening = false;
  if (command.action === 'tap') {
    await (touch ? page.touchscreen.tap(command.x, command.y) : page.mouse.click(command.x, command.y));
    if (difficultyTargets?.some(({x, y, width, height}) =>
      Math.abs(command.x - x) < width / 2 && Math.abs(command.y - y) < height / 2)) {
      session.waitForOpening = true;
    }
  } else if (command.action === 'drag') {
    await drag(page, touch, command.from, command.to);
  } else if (command.action === 'key') {
    await page.keyboard.press(command.key);
  } else if (touch) {
    const {width, height} = page.viewportSize();
    const from = {x: command.x, y: command.y};
    const to = {
      x: Math.min(width - 1, Math.max(0, from.x - command.deltaX)),
      y: Math.min(height - 1, Math.max(0, from.y - command.deltaY)),
    };
    // A stationary touch sequence can activate the control under the finger.
    if (from.x === to.x && from.y === to.y) return;
    session.scrollPoint = from;
    await drag(page, touch, from, to);
    await waitForScrollLayout(page, from);
  } else {
    await page.mouse.move(command.x, command.y);
    await page.mouse.wheel(command.deltaX, command.deltaY);
  }
}

export async function observeSession(session, readMilestones) {
  if (session.waitForOpening) {
    session.waitForOpening = false;
    await waitForComputerStage(session.page);
  }
  return observePage(session.page, session.scrollPoint, readMilestones);
}

// Evaluated only in the outer Portal. The result banner and Share action
// stay mounted while the player steps through earlier positions.
export function liveFinishedPosition({moves, requirePaintedCount}) {
  const stage = document.querySelector('[data-testid="finished-match"] [data-testid="game-stage"]');
  if (!stage || !Number.isSafeInteger(moves) || moves < 1) return false;
  const painted = stage.getAttribute('data-painted-move-count');
  if (painted !== null) return painted === String(moves);
  // Older Portal bundles predate painted counts. Require positive evidence
  // of a live toolbar. A missing or focused toolbar cannot rule out replay.
  return !requirePaintedCount && Boolean(document.querySelector('button[data-testid="history-previous"]:enabled')) &&
    !document.querySelector('[data-testid="history-status"], [data-testid="history-end"], ' +
      '[data-testid="history-next"], [data-testid^="history-"][aria-busy="true"]');
}

// Local play can paint the final shell before the sync response is recorded.
// Wait inside the screenshot bracket, once per match. A later receipt cannot
// certify an already delivered frame, even if its pixels stay identical.
export function verifiedFinishReader(mode, verifiedFinishes, visibleFinish) {
  const waited = new Set();
  return async page => {
    const id = await visibleFinish(page);
    if (!gameId(id)) return null;
    if (verifiedFinishes.has(id)) return id;
    if (mode === 'multiplayer' || waited.has(id)) return null;
    waited.add(id);
    const deadline = performance.now() + 600;
    while (!verifiedFinishes.has(id)) {
      const remaining = deadline - performance.now();
      if (remaining <= 0) return null;
      await delay(Math.min(20, remaining));
    }
    return await visibleFinish(page) === id ? id : null;
  };
}

async function run({browser, origin, setup, game, record, evidence, checkpoint, resumed, native}) {
  const {width, height, mobile, seats, allowed, wait_for_turn} = setup;
  const sessions = new Map();
  const observedMatches = new Map();
  const verifiedFinishes = new Set();
  let hasPaintedCounts = false;
  const savedMoves = new Set();
  const uiMilestones = new Set();
  const pending = new Set();
  const startupRequests = new Map();
  const accounts = new Map();
  const accepted = new Map();
  const startingMoves = checkpoint?.binding.resume?.moves ?? 0;
  let lobby = resumed ? {id: resumed.id, code: resumed.code} : null;
  if (resumed) {
    observedMatches.set(lobby.id, {count: startingMoves, seats, status: 'ongoing', code: lobby.code});
  }
  let seat = 1;
  let screenshotNumber = 0;
  let sequence = 0;
  let evidenceError;
  let recordStartup = true;

  // Only accepted match rows carry these snapshots. Playwright object
  // identity binds each response to its own request, even across commands.
  const requestStarts = setup.native_request_evidence ? new WeakMap() : null;
  const requestIds = native && new WeakMap();
  let hostCommand;

  function commandSnapshot() {
    // sequence stays on the last command between calls. Its target can differ
    // from the browser emitting the POST (event.seat). Neither identifies an actor.
    return {sequence, ...(hostCommand ?? {command: null, command_seat: null, active: false})};
  }

  function captureStartupRequest(request, status) {
    if (!recordStartup) return;
    const url = new URL(request.url());
    const route = url.origin !== origin ? 'external'
      : url.pathname.startsWith('/static/app/') ? 'Portal assets'
        : url.pathname.startsWith('/games/') ? 'game'
          : url.pathname.startsWith('/i18n/') ? 'locale'
            : url.pathname === '/portal' ? 'Portal'
              : 'other';
    const key = `${route} ${request.resourceType()} ${status}`;
    startupRequests.set(key, (startupRequests.get(key) || 0) + 1);
  }

  function isMatchPost(request, url) {
    return url.origin === origin && request.method() === 'POST' &&
      /^\/(?:matches(?:\/single-player-sync|\/[^/]+\/(?:moves|join))?|invites\/[^/]+\/accept)$/.test(url.pathname);
  }

  function watchMatchResponse(response, participant, owner) {
    const url = new URL(response.url());
    if (!isMatchPost(response.request(), url) || !response.ok()) return;
    const observed = native && process.hrtime.bigint();
    const actionNumber = sequence;
    const timing = requestStarts && {
      request_start: requestStarts.get(response.request()) ?? null,
      response_observed: commandSnapshot(),
    };
    const task = (async () => {
      const match = await response.json().catch(() => null);
      if (!match || match.game_id !== game.id || match.game_version !== game.version ||
          match.match_kind !== setup.mode || !gameId(match.id) ||
          !Array.isArray(match.players) || !bounded(match.move_count, 0, Number.MAX_SAFE_INTEGER)) return;
      if (setup.mode === 'multiplayer' && match.target_player_count === setup.players &&
          participant === 1 && url.pathname === '/matches' && inviteCode(match.invite_code)) {
        if (checkpoint && lobby && lobby.id !== match.id) fail();
        lobby = {id: match.id, code: match.invite_code};
      }
      if (setup.mode === 'multiplayer' && match.id !== lobby?.id) return;
      const operation = url.pathname.endsWith('/moves') ? 'move'
        : url.pathname === '/matches' ? 'create'
          : url.pathname.endsWith('/single-player-sync') ? 'sync' : 'join';
      const prior = observedMatches.get(match.id);
      const moveKey = `${match.id}:${participant}:${match.move_count}`;
      if (operation === 'move' && savedMoves.has(moveKey)) return;
      if (operation !== 'move' && prior && (prior.count > match.move_count ||
          (prior.count === match.move_count && prior.seats === match.players.length &&
           prior.status === match.status))) return;
      if (operation === 'move') {
        savedMoves.add(moveKey);
        if (checkpoint) {
          if (match.move_count <= startingMoves || accepted.has(match.move_count)) fail();
          accepted.set(match.move_count, participant);
        }
      }
      if (!prior || prior.count <= match.move_count) {
        observedMatches.set(match.id, {
          count: match.move_count, seats: match.players.length, status: match.status,
          code: inviteCode(match.invite_code) ? match.invite_code : null,
        });
      }
      const finished = match.status === 'over' && match.end_reason === 'finished' &&
        match.move_count > 0 && match.players.length === setup.players;
      const matchHash = digest(match.id).slice(0, 20);
      if (native) {
        const {id, sent} = requestIds.get(response.request()) ?? {};
        if (native.get(id) !== null || !timing.request_start || operation === 'sync') fail();
        native.set(id, {seat: participant, sent, observed, fields: {
          operation, account: digest(accounts.get(participant)).slice(0, 20), match: matchHash, moves: match.move_count,
        }});
        timing.native_id = id;
      }
      await record({
        kind: finished ? 'match_finished' : 'match_update',
        match: matchHash, mode: match.match_kind, seats: match.players.length,
        moves: match.move_count, status: match.status, sequence: actionNumber, seat: participant, operation,
        ...timing,
        ...(requestStarts && !prior && operation === 'sync' && setup.mode === 'computer'
          ? {computer_opening: computerOpening(match, owner, setup.players)} : {}),
        ...(finished && typeof match.outcome?.kind === 'string' ? {outcome: match.outcome.kind} : {}),
      });
      if (finished && typeof match.outcome?.kind === 'string') verifiedFinishes.add(match.id);
    })();
    pending.add(task);
    void task.catch(error => { evidenceError = error; }).finally(() => pending.delete(task));
  }

  async function displayedMatch(page) {
    // The Portal owns the outer history. The game iframe cannot supply the
    // identity of the finished board through its labels or reducer state.
    const id = await page.evaluate(() => window.history.state?.buildPlayMatchId ?? null);
    if (gameId(id)) return id;
    const url = new URL(page.url());
    const fallback = new URLSearchParams(url.hash.slice(1)).get('match');
    if (gameId(fallback)) return fallback;
    const code = url.pathname.match(/^\/match\/([a-z]{4,32})$/)?.[1];
    return code ? [...observedMatches].find(([, match]) => match.code === code)?.[0] : null;
  }

  const verifiedFinish = verifiedFinishReader(setup.mode, verifiedFinishes, async page => {
    const shell = page.getByTestId('finished-match');
    // Remember support across captures and seats. A replay suppresses the
    // count on current bundles and must never enable the legacy fallback.
    if (!hasPaintedCounts && await page.locator('[data-testid="game-stage"][data-painted-move-count]').count() > 0) {
      hasPaintedCounts = true;
    }
    const finalActions = shell.getByRole('button', {name: 'Share match', exact: true});
    if (!await finalActions.first().isVisible()) return null;
    const board = await shell.getByTestId('game-stage').boundingBox();
    if (!board || board.x + board.width <= 0 || board.x >= width ||
        board.y + board.height <= 0 || board.y >= height) return null;
    return displayedMatch(page);
  });

  async function settledMatch(page) {
    const id = await verifiedFinish(page);
    const match = observedMatches.get(id);
    if (match?.status !== 'over' || !verifiedFinishes.has(id)) return null;
    return await page.evaluate(liveFinishedPosition, {moves: match.count, requirePaintedCount: hasPaintedCounts})
      ? id : null;
  }

  async function saveObservation(observation, delivered = true) {
    const {
      screenshot, synchronized, milestones: position, disputedFinishedMatch, disputedWalkthroughPage,
      disputedTurnPage, ...view
    } = observation;
    const ordinal = screenshotNumber + 1;
    const image = `frame-${String(ordinal).padStart(5, '0')}.jpg`;
    const events = [{kind: 'observation', seat, sequence, ordinal, image, digest: digest(screenshot),
      metadata_synchronized: synchronized, ...(delivered ? {} : {delivered: false}), ...view}];
    const milestones = [];
    const walkthroughTag = `walkthrough_finished:${seat}`;
    if (delivered && position?.walkthroughFinished && !uiMilestones.has(walkthroughTag)) {
      milestones.push(walkthroughTag);
      events.push({kind: 'walkthrough_finished', seat, sequence, ordinal, image});
    }
    const finishedMatch = position?.finishedMatch;
    const milestone = `finished_board:${seat}:${finishedMatch}`;
    if (delivered && finishedMatch && !uiMilestones.has(milestone)) {
      milestones.push(milestone);
      events.push({kind: 'finished_board', match: digest(finishedMatch).slice(0, 20), seat, sequence, ordinal, image});
    }
    try {
      await writeFile(path.join(evidence, image), screenshot, {mode: 0o600, flag: 'wx'});
      await record(events);
    } catch (error) {
      evidenceError = error;
      throw error;
    }
    screenshotNumber = ordinal;
    for (const tag of milestones) uiMilestones.add(tag);
    if (delivered) {
      if (setup.mode === 'computer') sessions.get(seat).difficultyTargets = computerDifficultyTargets(observation);
      return {seat, seats, ordinal, ...view, screenshot: {mime_type: 'image/jpeg', data: screenshot.toString('base64')}};
    }
  }

  async function probeWaitingSeat(session, participant) {
    // An unresponsive page must not accumulate outstanding readiness probes.
    if (session.waitProbe) return false;
    const probe = session.page.evaluate(visibleTurnReady, participantName(participant)).catch(() => false);
    session.waitProbe = probe;
    void probe.then(() => { session.waitProbe = undefined; });
    let timer;
    try {
      return await Promise.race([
        probe, new Promise(resolve => { timer = setTimeout(() => resolve(false), 250); }),
      ]);
    } finally {
      clearTimeout(timer);
    }
  }

  async function openSession(participant, destination) {
    let user;
    if (resumed) {
      user = resumed.accounts[participant - 1];
      if (!gameId(user?.id) || typeof user.password !== 'string') fail();
    } else {
      const response = await fetch(origin + '/users', {
        method: 'POST', headers: {'content-type': 'application/json'}, redirect: 'error',
        body: JSON.stringify({display_name: participantName(participant)}), signal: AbortSignal.timeout(10_000),
      });
      if (!response.ok) fail();
      user = await response.json();
    }
    if (native && (!gameId(user.id) || accounts.has(participant) ||
        [...accounts.values()].some(id => digest(id).slice(0, 20) === digest(user.id).slice(0, 20)))) fail();
    if (checkpoint) accounts.set(participant, user.id);
    const context = await browser.newContext({
      viewport: {width, height}, hasTouch: mobile, isMobile: mobile,
      locale: 'en-US', deviceScaleFactor: 1, serviceWorkers: 'block', acceptDownloads: false,
    });
    await context.route('**/*', route => {
      const request = route.request();
      const url = new URL(request.url());
      if (native && isMatchPost(request, url)) {
        const id = randomBytes(16).toString('hex');
        if (native.has(id) || requestIds.has(request)) fail();
        requestIds.set(request, {id, sent: process.hrtime.bigint()});
        native.set(id, null);
        return route.continue({headers: {...request.headers(), 'x-blind-request-id': id}});
      }
      return url.origin === origin || ['blob:', 'data:'].includes(url.protocol) ? route.continue() : route.abort();
    });
    await context.routeWebSocket('**/*', socket => {
      const url = new URL(socket.url());
      if (`http://${url.host}` === origin && url.protocol === 'ws:' && url.pathname === '/v2/live') {
        socket.connectToServer();
      } else socket.close();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10_000);
    context.on('page', popup => { if (popup !== page) void popup.close().catch(() => {}); });
    page.on('dialog', dialog => { void dialog.dismiss().catch(() => {}); });
    const setupPage = origin + '/__blind_play_account_setup__';
    await page.route(setupPage, route => route.fulfill({contentType: 'text/html', body: '<!doctype html>'}),
      {times: 1});
    await page.goto(setupPage, {waitUntil: 'domcontentloaded'});
    await page.addScriptTag({url: origin + '/static/shared/device-storage.js'});
    await page.evaluate(async account => {
      await window.BuildPlayStorage.setItem('game-platform.accounts.v1', JSON.stringify([account]));
      await window.BuildPlayStorage.setItem('game-platform.current-account.v1', account.id);
    }, user);
    if (requestStarts) page.on('request', request => {
      if (isMatchPost(request, new URL(request.url()))) requestStarts.set(request, commandSnapshot());
    });
    page.on('response', resp => {
      if (participant === 1) captureStartupRequest(resp.request(), resp.status());
      watchMatchResponse(resp, participant, user.id);
    });
    page.on('requestfailed', request => {
      if (participant === 1) captureStartupRequest(request, 'failed');
    });
    await page.addInitScript(allowedOrigin => {
      // Chromium sees the isolated loopback-only network as offline. Its
      // disposable API is reachable and browser routes still limit all traffic.
      if (window === window.top && window.location.origin === allowedOrigin && !navigator.onLine) {
        Object.defineProperty(navigator, 'onLine', {get: () => true});
      }
    }, origin);
    await page.goto(origin + destination, {waitUntil: 'domcontentloaded'});
    const touch = mobile ? await context.newCDPSession(page) : null;
    sessions.set(participant, {page, touch});
    return page;
  }

  if (resumed) {
    const destination = `/portal#match=${lobby.id}`;
    for (const participant of allowed) {
      await openSession(participant, destination);
    }
    await record({
      kind: 'checkpoint_resumed', chain: checkpoint.binding.chain, segment: checkpoint.binding.segment,
      match: digest(lobby.id).slice(0, 20), moves: startingMoves,
      checkpoint_sha256: checkpoint.binding.resume.checkpoint_sha256,
    });
  } else {
    await openSession(1, `/portal#game=${game.id}`);
  }
  try {
    if (!resumed) {
      await sessions.get(1).page.locator('[data-testid="play-pass"],[data-testid="play-computer"],[data-testid="play-online"]')
        .first().waitFor({state: 'attached', timeout: 30_000});
    }
  } catch (error) {
    const summary = {error: error.name, requests: Object.fromEntries(startupRequests)};
    await writeFile(path.join(evidence, 'startup.json'), JSON.stringify(summary) + '\n', {mode: 0o600});
    await sessions.get(1).page.screenshot({path: path.join(evidence, 'startup.jpg'), type: 'jpeg', scale: 'css', timeout: 5000})
      .catch(() => {});
    throw error;
  } finally {
    recordStartup = false;
  }
  const deadline = native && BigInt(setup.native_deadline_ns);
  for await (const line of createInterface({input: process.stdin, crlfDelay: Infinity})) {
    const received = native && process.hrtime.bigint();
    if (native && received >= deadline) fail();
    sequence++;
    hostCommand = null;
    let reply;
    try {
      if (line.length > 4096 || evidenceError) fail();
      const command = JSON.parse(line);
      if (requestStarts) hostCommand = identifyHostCommand(command, seat, allowed);
      if (command.action === 'probe_waiting_seat') {
        if (!wait_for_turn || !allowed.includes(command.seat)) fail();
        const session = sessions.get(command.seat);
        if (!session || new URL(session.page.url()).origin !== origin) fail();
        const ready = await probeWaitingSeat(session, command.seat);
        reply = {ok: true, ready};
      } else if (command.action === 'switch_seat') {
        const next = command.seat;
        if (!allowed.includes(next)) fail();
        if (!sessions.has(next)) {
          if (!lobby) fail();
          // Use the participant view for the invite. Joining still requires
          // the reviewer to use the Portal button.
          await openSession(next, `/portal#match=${lobby.id}`);
        }
        seat = next;
        await sessions.get(seat).page.bringToFront();
        await record({kind: 'switch_seat', seat, sequence});
        reply = {ok: true};
      } else if (command.action === 'observe') {
        const participant = seat;
        const session = sessions.get(participant);
        const {page} = session;
        if (new URL(page.url()).origin !== origin) fail();
        const readMilestones = async () => {
          const caption = page.getByTestId('walkthrough-text');
          const captionFinished = await caption.isVisible() &&
            await caption.textContent() === 'Match finished' && await page.getByTestId('walkthrough-exit-end').isVisible();
          const route = new URL(page.url());
          const onGameWalkthrough = route.pathname === '/portal' && route.hash === '#game=' + encodeURIComponent(game.id);
          const walkthroughEnd = onGameWalkthrough ? await page.evaluate(visibleWalkthroughEnd) : null;
          const walkthroughFinished = captionFinished || Boolean(walkthroughEnd?.lastStep);
          const milestones = {walkthroughFinished, walkthroughEnd, finishedMatch: await settledMatch(page)};
          if (setup.mode === 'multiplayer' && !milestones.finishedMatch && !walkthroughFinished && !walkthroughEnd?.atEnd) {
            const ready = await page.evaluate(visibleTurnReady, {player: participantName(participant), activeOnly: true});
            milestones.activeTurn = ready ? participant : null;
          }
          return milestones;
        };
        const observation = await observeSession(session, readMilestones);
        let settled;
        if (observation.disputedFinishedMatch) {
          settled = await recheckTerminalObservation(page, observation, readMilestones,
            match => verifiedFinishes.has(match) && !uiMilestones.has(`finished_board:${seat}:${match}`));
        } else if (setup.mode === 'multiplayer' && observation.disputedTurnPage) {
          settled = await recheckTurnObservation(page, observation, readMilestones, participant);
        } else if (!uiMilestones.has(`walkthrough_finished:${seat}`)) {
          settled = await recheckWalkthroughObservation(page, observation, readMilestones);
        }
        session.scrollPoint = undefined;
        if (new URL(page.url()).origin !== origin) fail();
        if (settled) await saveObservation(observation, false);
        const view = await saveObservation(settled ?? observation);
        reply = {ok: true, view};
      } else {
        const session = sessions.get(seat);
        if (new URL(session.page.url()).origin !== origin) fail();
        const input = gesture(command, width, height);
        await record({kind: 'gesture', seat, sequence, input});
        await perform(session, input);
        reply = {ok: true};
      }
    } catch (error) {
      if (diagnostics) process.stderr.write(`Smoke browser command failed: ${error.stack || error}\n`);
      reply = {ok: false};
    } finally {
      if (hostCommand) hostCommand.active = false;
    }
    const frame = JSON.stringify(reply) + '\n';
    if (!native) {
      process.stdout.write(frame);
      continue;
    }
    // One private receipt for every line, including denied tools, readiness
    // probes and failed switches. A pipe write is not a reviewer delivery.
    // Keep output errors outside the command handler: never send a second reply.
    if (process.hrtime.bigint() >= deadline) fail();
    const written = await new Promise((resolve, reject) => {
      process.stdout.write(frame, error => error ? reject(error) : resolve(process.hrtime.bigint()));
    });
    await record({
      kind: 'host_reply', ...commandSnapshot(), ok: reply.ok, ordinal: reply.view?.ordinal ?? null,
      received_ns: String(received), written_ns: String(written),
      command_sha256: digest(line + '\n'), reply_sha256: digest(frame),
    });
    if (written >= deadline) fail();
  }
  await Promise.allSettled([...pending]);
  if (native) {
    // Closing pages can itself deliver response callbacks. Freeze the set
    // before deciding which segment can be saved or reported as finished.
    await browser.close();
    await Promise.allSettled([...pending]);
    if ([...native.values()].includes(null)) fail();
    await record({kind: 'host_pipe_closed', commands: sequence, seats, deadline_ns: setup.native_deadline_ns});
  }
  if (evidenceError) fail();
  const current = lobby && observedMatches.get(lobby.id);
  if (native && (!current || accepted.size !== current.count - startingMoves)) fail();
  if (checkpoint && current?.status === 'ongoing' && current.count > startingMoves) {
    if (accounts.size !== seats || current.seats !== seats || accepted.size !== current.count - startingMoves) fail();
    return {
      id: lobby.id, moves: current.count, accounts: allowed.map(participant => accounts.get(participant)),
      accepted: [...accepted].sort(([first], [second]) => first - second),
    };
  }
  return null;
}

async function main() {
  process.umask(0o077);
  if (process.argv.length !== 4) fail();
  const setupPath = path.resolve(process.argv[2]);
  const evidence = path.resolve(process.argv[3]);
  const settings = JSON.parse(await readFile(setupPath, 'utf8'));
  // The operator archives this trusted setup with the review evidence.
  // An explicit true records the choice before the host starts.
  await limitPlaywrightDispatchers(settings.limit_playwright_dispatchers, setupPath, evidence);
  const input = await readFile(path.resolve(path.dirname(setupPath), settings.catalog));
  if (input.length > 2_000_000) fail();
  const catalog = JSON.parse(input);
  if (!Array.isArray(catalog) || catalog.length !== 1) fail();
  const [game] = catalog;
  diagnostics = game.id === 'blind-smoke-tictactoe' && process.env.BLIND_PLAY_CI_DIAGNOSTICS === '1';
  const setup = setupOf(settings, game);
  const assetPath = path.join(root, 'static/app/entry.json');
  const earlyAsset = settings.checkpoint === undefined ? null : await readFile(assetPath);
  const checkpoint = await checkpointSettings(settings, setupPath, setup, game, input, earlyAsset);
  await mkdir(evidence, {mode: 0o700});
  const record = value => appendFile(path.join(evidence, 'events.jsonl'),
    [].concat(value).map(entry => JSON.stringify(entry) + '\n').join(''), {mode: 0o600});
  const directory = await mkdtemp(path.join(tmpdir(), 'blind-play-'));
  let server;
  let browser;
  const stop = () => {
    process.exitCode = 1;
    server?.stop();
    process.stdin.destroy();
    void browser?.close().catch(() => {});
  };
  process.once('SIGTERM', stop);
  process.once('SIGINT', stop);
  try {
    const fixed = path.join(directory, 'catalog.json');
    await writeFile(fixed, input, {mode: 0o600, flag: 'wx'});
    if (checkpoint) {
      await writeFile(path.join(directory, 'checkpoint-binding.json'), JSON.stringify(checkpoint.binding),
        {mode: 0o600, flag: 'wx'});
      if (checkpoint.input) {
        await writeFile(path.join(directory, 'checkpoint-input.json'), checkpoint.input, {mode: 0o600, flag: 'wx'});
      }
    }
    starting = 'disposable server';
    server = startDisposableServer(fixed, directory, checkpoint, setup.native_deadline_ns);
    const origin = await server.origin();
    starting = 'pinned package';
    await validateLoadedGame(origin, game);
    let resumed;
    if (checkpoint?.binding.resume) {
      const accountFile = path.join(directory, 'resume-accounts.json');
      resumed = JSON.parse(await readFile(accountFile, 'utf8'));
      await rm(accountFile);
      if (!gameId(resumed.id) || !inviteCode(resumed.code) || !Array.isArray(resumed.accounts) ||
          resumed.accounts.length !== setup.players) fail();
      await validateResumedSeats(origin, resumed, checkpoint.binding);
    }
    starting = 'browser';
    const {chromium} = require('playwright');
    browser = await chromium.launch({env: {
      ...childEnvironment, HOME: directory, TMPDIR: directory,
      XDG_CACHE_HOME: directory, XDG_CONFIG_HOME: directory,
    }});
    const asset = earlyAsset ?? await readFile(assetPath);
    await record({kind: 'setup', game: game.id, version: game.version, catalog_sha256: digest(input),
      staged_inputs_hash: game.staged_inputs_hash, snapshot_source_sha256: game.snapshot_source_sha256,
      portal_assets_sha256: digest(asset), ...setup});
    starting = 'Portal session and evidence';
    const native = setup.native_deadline_ns ? new Map() : null;
    const closed = await run({browser, origin, setup, game, record, evidence, checkpoint, resumed, native});
    if (native) browser = undefined;
    if ((closed || native) && !process.exitCode) {
      starting = 'private checkpoint';
      await browser?.close();
      browser = undefined;
      const saved = await server.checkpointAfterDrain(closed);
      if (native) await record(await nativeTiming(directory, native, setup.native_deadline_ns));
      if (!saved) return;
      const checkpointFile = path.join(evidence, 'checkpoint.json');
      await writeFile(checkpointFile, saved, {mode: 0o600, flag: 'wx'});
      await record({
        kind: 'checkpoint_saved', chain: checkpoint.binding.chain, segment: checkpoint.binding.segment,
        match: digest(closed.id).slice(0, 20), moves: closed.moves, checkpoint_sha256: digest(saved),
      });
    }
  } finally {
    try { await browser?.close(); } finally {
      // The disposable server still uses this directory as HOME and TMPDIR
      // during shutdown. Wait for close even if a signal already requested it.
      await server?.stop();
      process.off('SIGTERM', stop);
      process.off('SIGINT', stop);
      await rm(directory, {recursive: true, force: true});
    }
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch(error => {
    // Only the trusted launcher sees failures on stderr. Reviewer protocol
    // errors remain generic and never include Playwright/network diagnostics.
    process.stderr.write((error instanceof UnsupportedSetup || error instanceof DisposableStartupError
      ? error.message : `Blind Portal host could not complete ${starting}.`) + '\n');
    if (diagnostics) process.stderr.write(`${error.stack || error}\n`);
    process.exitCode = 1;
  });
}
