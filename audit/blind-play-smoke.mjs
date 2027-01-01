// Exercise the same restricted protocol as a reviewer against a synthetic
// Tic-tac-toe fixture. This is an opt-in CI check, separate from live audits.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';
import {pathToFileURL} from 'node:url';
import {perform} from './blind-play-host.mjs';

const [catalog, output] = process.argv.slice(2);
// Archived builds predate the game detail button renames. Keep current smoke labels strict.
const archived = process.env.BLIND_PLAY_ARCHIVED_PORTAL === '1';
const rulesLabel = archived ? /^(?:Read rules|How to play)$/ : /^Read rules$/;
const tutorialLabel = archived ? /^(?:Start tutorial|Walkthrough)$/ : /^Walkthrough$/;

export async function checkObservationOrdinal(previous, view, eventsFrom, evidence) {
  assert(Number.isSafeInteger(view.ordinal) && view.ordinal > previous, 'Observation ordinals must increase');
  if (view.ordinal === previous + 1) return;
  const skipped = (await eventsFrom()).filter(event =>
    event.kind === 'observation' && event.ordinal > previous && event.ordinal < view.ordinal);
  assert.equal(skipped.length, view.ordinal - previous - 1, 'Skipped observations must be archived');
  for (const [index, event] of skipped.entries()) {
    assert.equal(event.ordinal, previous + index + 1);
    assert.equal(event.seat, view.seat);
    assert.equal(event.delivered, false);
    if (evidence) {
      assert.equal(event.image, `frame-${String(event.ordinal).padStart(5, '0')}.jpg`);
      const pixels = await readFile(path.join(evidence, event.image));
      assert.equal(createHash('sha256').update(pixels).digest('hex'), event.digest);
    }
  }
}

async function testStationaryMobileScroll() {
  const touchEvents = [];
  const session = {
    page: {viewportSize: () => ({width: 390, height: 667}), evaluate: async () => 'stable'},
    touch: {send: async (_method, event) => { touchEvents.push(event.type); }},
  };
  for (const command of [
    {x: 195, y: 333, deltaX: 0, deltaY: 0},
    {x: 0, y: 666, deltaX: 80, deltaY: -80},
  ]) {
    await perform(session, {action: 'scroll', ...command});
    assert.deepEqual(touchEvents, [], 'A scroll with no travel must not send a tap');
    assert.equal(session.scrollPoint, undefined);
  }
}

async function scenario(mode, mobile, {scrollOnly = false, rosterCatalog, lessonCatalog, handoffCatalog, waitForTurn = false} = {}) {
  const name = handoffCatalog ? 'private-handoff' : lessonCatalog ? 'interactive-lesson' : rosterCatalog ? 'mobile-scroll-roster' : scrollOnly ? 'mobile-scroll'
    : mobile && mode === 'computer' ? 'mobile-computer' : mode;
  const settings = path.join(output, `${name}.json`);
  const evidence = path.join(output, name);
  const checkRequests = (name === 'multiplayer' || mode === 'computer') &&
    process.env.BLIND_PLAY_CHECK_REQUEST_EVIDENCE === '1';
  const commands = [];
  const participants = rosterCatalog && !archived ? [1, 2, 3, 4] : mode === 'multiplayer' && !rosterCatalog ? [1, 2] : [1];
  await writeFile(settings, JSON.stringify({
    catalog: path.resolve(handoffCatalog ?? lessonCatalog ?? rosterCatalog ?? catalog), mode, players: rosterCatalog ? 4 : 2, width: mobile ? 390 : 1200,
    height: scrollOnly ? 667 : mobile ? 844 : 960, mobile, allowed_seats: participants,
    ...(waitForTurn ? {wait_for_turn: true} : {}),
    ...(checkRequests ? {native_request_evidence: true} : {}),
  }));
  const child = spawn(process.execPath, ['audit/blind-play-host.mjs', settings, evidence],
    {stdio: ['pipe', 'pipe', 'inherit']});
  const ended = new Promise(resolve => child.once('exit', resolve));
  const lines = createInterface({input: child.stdout})[Symbol.asyncIterator]();
  let stage = 'launch';
  let seat = 1;
  let activeCommand;
  let observationOrdinal = 0;
  const eventsFrom = async () => (await readFile(path.join(evidence, 'events.jsonl'), 'utf8'))
    .trim().split('\n').map(JSON.parse);
  const terminal = events => events.find(event => event.kind === 'match_finished' && event.mode === mode && event.seats === 2);
  function act(command) {
    // One operation at a time is part of the broker protocol.
    if (checkRequests) commands.push({command: command.action, command_seat: command.seat ?? seat});
    activeCommand = JSON.stringify(command);
    child.stdin.write(activeCommand + '\n');
    return lines.next().then(({value, done}) => {
      assert(!done, `Host exited at ${stage}`);
      return JSON.parse(value);
    });
  }
  async function observe() {
    const result = await act({action: 'observe'});
    assert(result.ok, `Observation failed at ${stage}`);
    assert.equal(result.view.seat, seat);
    await checkObservationOrdinal(observationOrdinal, result.view, eventsFrom, evidence);
    observationOrdinal = result.view.ordinal;
    assert(!Object.hasOwn(result.view, 'metadata_synchronized'));
    assert.equal(result.view.screenshot.mime_type, 'image/jpeg');
    assert.equal(Buffer.from(result.view.screenshot.data, 'base64').subarray(0, 2).toString('hex'), 'ffd8');
    return result.view;
  }
  async function tap(control) {
    assert.equal((await act({action: 'tap', x: control.x, y: control.y})).ok, true);
  }
  async function switchTo(next) {
    const result = await act({action: 'switch_seat', seat: next});
    if (result.ok) seat = next;
    return result.ok;
  }
  async function checkOpeningTable() {
    // Use only the opening position. The synthetic roster extends the lobby,
    // not the number of sides in Tic-tac-toe.
    for (const guest of participants.slice(1)) {
      stage = 'join the mobile table as participant ' + guest;
      assert(await switchTo(guest));
      await tap(await waitControl(/^Join match$/, 400));
      const joined = e => e.kind === 'match_update' && e.operation === 'join' && e.seat === guest
        && e.seats === guest && e.moves === 0 && e.status === (guest === 4 ? 'ongoing' : 'waiting_for_players');
      let accepted = false;
      for (let attempt = 0; !accepted && attempt < 30; attempt++) {
        accepted = (await eventsFrom()).some(joined);
        if (!accepted) await delay(200);
      }
      assert(accepted, 'Missing lobby update for participant ' + guest);
    }
    // When the invite fills, the last guest opens and the earlier arrivals
    // move down one board position. Account order alone is not a seat number.
    for (const participant of participants) {
      stage = 'read the opening status as participant ' + participant;
      assert(await switchTo(participant));
      const expected = participant === 4 ? 'Current turn · Guest D'
        : `Waiting for Guest D · You (Seat ${participant + 1})`;
      let found = false;
      for (let attempt = 0; !found && attempt < 20; attempt++) {
        const view = await observe();
        const decline = view.controls.find(c => !c.disabled && /^Don[’']t send$/.test(c.label));
        if (decline) await tap(decline);
        else if (view.text.replace(/\s+/g, ' ').includes(expected)) {
          const ready = await act({action: 'probe_waiting_seat', seat: participant});
          assert.equal(ready.ok, true);
          if (participant !== 4) assert.equal(ready.ready, false);
          found = ready.ready === (participant === 4);
        }
        if (!found) await delay(250);
      }
      assert(found, 'Missing visible status or wrong turn readiness: ' + expected);
    }
  }
  async function waitControl(pattern, scroll = 0) {
    for (let attempt = 0; attempt < 20; attempt++) {
      const view = await observe();
      const button = view.controls.find(control => !control.disabled && pattern.test(control.label));
      if (button) return button;
      if (scroll && attempt % 2 === 1) {
        const deltaY = typeof scroll === 'function' ? scroll(view) : scroll;
        assert.equal((await act({action: 'scroll', x: Math.floor(view.width / 2), y: view.height - 104,
          deltaX: 0, deltaY})).ok, true);
      }
      await delay(250);
    }
    assert.fail(`Could not find ${pattern} at ${stage}`);
  }
  try {
    assert.equal((await act({action: 'evaluate', source: 'window.location'})).ok, false);
    assert.equal((await act({action: 'switch_seat', seat: 10})).ok, false);
    assert.equal((await act({action: 'probe_waiting_seat', seat: waitForTurn ? 10 : 1})).ok, false);
    assert.equal((await act({action: 'tap', x: -2, y: 30})).ok, false);
    if (lessonCatalog) {
      // The explicit single example has three pages. A dropped lesson would
      // use several fallback examples and must not pass this check.
      const steps = [];
      async function lessonStep(page, label, feedback = '') {
        stage = `interactive lesson: ${page}, ${label}`;
        for (let attempt = 0; attempt < 20; attempt++) {
          const view = await observe();
          const button = view.controls.find(control => !control.disabled && label.test(control.label));
          const text = view.text.replace(/\s+/g, ' ');
          if (button && text.includes(`Step ${page} of 3`) && text.includes(feedback)) {
            const frame = (await eventsFrom()).find(event =>
              event.kind === 'observation' && event.ordinal === view.ordinal);
            if (frame?.metadata_synchronized && frame.delivered !== false) {
              steps.push({page, control: button.label, ordinal: view.ordinal, image: frame.image, digest: frame.digest});
              await tap(button);
              return;
            }
          }
          await delay(250);
        }
        assert.fail(`Missing visible lesson step at ${stage}`);
      }
      stage = 'open the interactive tutorial';
      await tap(await waitControl(/^Start tutorial$/));
      await lessonStep(1, /^Next\b/);
      await lessonStep(2, /^Next\b/);
      await lessonStep(3, /^Cell 1$/, 'Your turn');
      await lessonStep(3, /^Retry$/, 'not the move for this step');
      await lessonStep(3, /^Cell 5$/, 'Your turn');
      await lessonStep(3, /^Begin play$/, 'Done');
      await waitControl(/^Pass and play$/, 160);
      child.stdin.end();
      assert.equal(await ended, 0);
      assert(!(await eventsFrom()).some(event => ['match_update', 'match_finished'].includes(event.kind)));
      await writeFile(path.join(evidence, 'steps.json'), JSON.stringify(steps, null, 2));
      return;
    }
    if (rosterCatalog) {
      stage = 'select the below-fold four-player roster immediately after a touch scroll';
      await tap(await waitControl(rulesLabel));
      const firstScreen = await observe();
      assert(!firstScreen.controls.some(control => control.label === 'Players: 4'));
      assert.equal((await act({action: 'scroll', x: 209, y: 733, deltaX: 0, deltaY: 540})).ok, true);
      // Touch inertia can leave the viewport inside the rules or carry it
      // past the picker. Tap on the first frame that shows the picker.
      let roster;
      for (let correction = 0; correction <= 4; correction++) {
        const screen = await observe();
        roster = screen.controls.find(control => control.label === 'Players: 4' && !control.disabled);
        if (roster || correction === 4) break;
        const belowPicker = screen.controls.some(control =>
          ['Play against the computer', 'Invite your friends to play', 'Pass and play', 'Random opponent', 'Community match'].includes(control.label));
        const inRules = screen.text.replace(/\s+/g, ' ').includes('Take your turn by choosing an open square.');
        assert(belowPicker || inRules, 'Cannot locate the roster relative to the visible rules or play options');
        assert.equal((await act({action: 'scroll', x: 195, y: belowPicker ? 300 : 733,
          deltaX: 0, deltaY: belowPicker ? -120 : 300})).ok, true);
      }
      assert(roster, 'Could not bring the four-player roster back into view');
      await tap(roster);
      // The first card below the invitation identifies touch-scroll overshoot.
      // Use a short physical correction before trying the invitation again.
      await tap(await waitControl(/^Invite your friends to play$/, view => view.controls.some(control =>
        ['Pass and play', 'Random opponent', 'Community match'].includes(control.label)) ? -120 : 120));
      await tap(await waitControl(/^Create invite$/));
      // The host only records this lobby when its target is the assigned four.
      let created = false;
      for (let attempt = 0; attempt < 20 && !created; attempt++) {
        created = (await eventsFrom()).some(event => event.kind === 'match_update' && event.operation === 'create');
        if (!created) await delay(100);
      }
      assert(created, 'The observed roster control did not select a four-player invite');
      if (!archived) await checkOpeningTable();
      child.stdin.end();
      assert.equal(await ended, 0);
      return;
    }
    if (scrollOnly) {
      stage = 'reveal the below-fold pass and play button by touch scrolling';
      await waitControl(tutorialLabel);
      const firstScreen = await observe();
      assert(!firstScreen.controls.some(control => control.label === 'Pass and play'));
      assert.equal((await act({action: 'scroll', x: 195, y: firstScreen.height - 104,
        deltaX: 0, deltaY: 160})).ok, true);
      await waitControl(/^Pass and play$/, 160);
      child.stdin.end();
      assert.equal(await ended, 0);
      return;
    }
    if (mode === 'pass_and_play' && !handoffCatalog) {
      stage = 'walkthrough';
      await tap(await waitControl(tutorialLabel));
      let complete = false;
      for (let attempt = 0; attempt < 48; attempt++) {
        const view = await observe();
        const begin = view.controls.find(control => !control.disabled && control.label === 'Begin play');
        if (begin && view.text.includes('Match finished')) {
          await tap(begin);
          complete = true;
          break;
        }
        const navigation = view.controls.find(control => !control.disabled &&
          (control.label === 'Show move' || /^Next\b/.test(control.label)));
        if (navigation) await tap(navigation);
        await delay(300);
      }
      assert(complete, 'Portal walkthrough did not reach its finished frame');
    }
    stage = `start ${mode}`;
    if (mode === 'multiplayer') {
      await tap(await waitControl(/^Invite your friends to play$/, 400));
      await tap(await waitControl(/^Create invite$/));
      for (let attempt = 0; seat !== 2 && attempt < 15; attempt++) {
        if (!await switchTo(2)) await delay(250);
      }
      assert.equal(seat, 2, 'The reviewer could not switch to the invite seat');
      await tap(await waitControl(/^Join match$/, 400));
      if (waitForTurn) {
        stage = 'measure the visible opener without switching its browser';
        let firstSeat = 0;
        for (let attempt = 0; !firstSeat && attempt < 20; attempt++) {
          const first = await act({action:'probe_waiting_seat', seat:1});
          const second = await act({action:'probe_waiting_seat', seat:2});
          assert.equal(first.ok && second.ok, true);
          assert.equal(Object.keys(first).sort().join(','), 'ok,ready');
          assert(!(first.ready && second.ready), 'Two alternating seats cannot both be ready');
          if (first.ready || second.ready) firstSeat = first.ready ? 1 : 2;
          else {
            const view = await observe();
            const decline = view.controls.find(control => !control.disabled && /^Don[’']t send$/.test(control.label));
            if (decline) await tap(decline);
            else assert.equal(await switchTo(seat === 1 ? 2 : 1), true);
            await delay(250);
          }
        }
        assert(firstSeat, 'The visible readiness probe did not identify the active seat');
        await observe(); // observe() verifies that probes did not switch the selected viewport.
        stage = 'check readiness while the Portal notifications dialog blocks the active board';
        assert.equal(await switchTo(firstSeat), true);
        await tap(await waitControl(/^Notifications$/));
        const closeDialog = await waitControl(/^Close dialog$/);
        assert.deepEqual(await act({action:'probe_waiting_seat', seat:firstSeat}), {ok: true, ready: false});
        await tap(closeDialog);
        let ready = false;
        for (let attempt = 0; !ready && attempt < 20; attempt++) {
          const result = await act({action:'probe_waiting_seat', seat:firstSeat});
          assert.equal(result.ok, true);
          ready = result.ready;
          if (!ready) await delay(250);
        }
        assert(ready, 'Closing the Portal notifications dialog did not restore readiness');
        if (!archived) {
          stage = 'check readiness while a move hint locks the online board';
          await tap(await waitControl(/^Suggest a move$/));
          const cancel = await waitControl(/^Cancel$/);
          assert.deepEqual(await act({action:'probe_waiting_seat', seat:firstSeat}), {ok: true, ready: false});
          await tap(cancel);
          await waitControl(/^Suggest a move$/);
          assert.deepEqual(await act({action:'probe_waiting_seat', seat:firstSeat}), {ok: true, ready: true});
          // Observe the other browser immediately while the opening move propagates.
          stage = 'observe the first online turn change';
          await tap(await waitControl(/^Cell 4$/));
          assert.equal(await switchTo(firstSeat === 1 ? 2 : 1), true);
          await observe();
        }
      }
    } else {
      const label = mode === 'computer' ? /^Play against the computer$/ : /^Pass and play$/;
      await tap(await waitControl(label, mode === 'pass_and_play' ? 160 : 400));
      if (mode === 'computer') {
        stage = 'choose Medium computer difficulty';
        await tap(await waitControl(/^Medium$/));
      }
      if (mode === 'pass_and_play') await tap(await waitControl(/^Start match$/, 160));
    }
    stage = `play ${mode}`;
    const moves = [4, 1, 5, 2, 6, 3, 7, 8, 9];
    let finished = false;
    const readyFrames = [];
    let expectedTurn;
    let previousTurn;
    for (let attempt = 0; attempt < 70; attempt++) {
      const view = await observe();
      const attempts = view.controls.filter(control => !control.disabled);
      const next = moves.map(cell => attempts.find(control => control.label === `Cell ${cell}`)).find(Boolean);
      if (mode === 'computer' && attempt === 0) {
        const events = await eventsFrom();
        const tap = events.findLast(event => event.kind === 'gesture');
        const opening = events.find(event => event.kind === 'observation' && event.ordinal === view.ordinal);
        assert.equal(tap.input.action, 'tap');
        assert.equal(opening.sequence, tap.sequence + 1);
        assert(opening.metadata_synchronized && next, 'First Computer observation must show a playable board');
      }
      if (terminal(await eventsFrom())) {
        finished = true;
        break;
      }
      const declineReports = mode === 'multiplayer' && view.text.includes('Send automatic error reports?')
        && attempts.find(control => /^Don[’']t send$/.test(control.label));
      const handoff = attempts.find(control => /^(?:Pass the device|I.m ready)$/.test(control.label));
      if (handoffCatalog) {
        const turn = /^Current turn · (.+)$/m.exec(view.text)?.[1];
        if (expectedTurn && turn) assert.equal(turn, expectedTurn, 'Outgoing seat returned after Ready');
        if (handoff && /^I.m ready$/.test(handoff.label)) {
          // The private board is concealed even before move one. Mobile
          // wraps the last word of the incoming player's prompt.
          const incoming = /^(Guest A|Player 2)\s+should\s+hold\s+the\s+device$/m.exec(view.text)?.[1];
          assert(incoming && incoming !== previousTurn);
          assert.equal(turn, incoming, 'Turn header disagrees with the concealed board');
          assert(!view.controls.some(control => /^Cell [1-9]$/.test(control.label)));
          if (expectedTurn) {
            // A delayed reveal can repeat the same curtain. Never tap twice.
            assert.equal(incoming, expectedTurn);
            await delay(325);
            continue;
          }
          readyFrames.push(view.ordinal);
          expectedTurn = incoming;
        } else if (next) {
          assert(turn, 'Playable board without current turn');
          assert.equal(turn, expectedTurn, 'Missing or mismatched handoff');
          previousTurn = turn;
          expectedTurn = undefined;
        }
      }
      if (declineReports) await tap(declineReports);
      else if (handoff) await tap(handoff);
      else if (next) await tap(next);
      else if (mode === 'multiplayer') assert.equal(await switchTo(seat === 1 ? 2 : 1), true);
      await delay(325);
    }
    assert(finished, `No finished board for ${mode}`);
    let settled = false;
    for (let attempt = 0; attempt < 20; attempt++) {
      await observe();
      const events = await eventsFrom();
      const end = terminal(events);
      if (end?.outcome && events.some(event => event.kind === 'finished_board' && event.match === end.match)) {
        settled = true;
        break;
      }
      await delay(250);
    }
    assert(settled, `No acknowledged result and settled Portal frame for ${mode}`);
    if (mode === 'computer' && !archived) {
      stage = 'open a Computer rematch from the finished board';
      await tap(await waitControl(/^Play again$/));
      await tap(await waitControl(/^Easy$/));
      const rematch = await observe();
      const events = await eventsFrom();
      const opening = events.find(event => event.kind === 'observation' && event.ordinal === rematch.ordinal);
      assert.equal(opening.sequence, events.findLast(event => event.kind === 'gesture').sequence + 1);
      assert(opening.metadata_synchronized && rematch.controls.some(control =>
        !control.disabled && /^Cell [1-9]$/.test(control.label)), 'First rematch observation must show a playable board');
    }
    child.stdin.end();
    assert.equal(await ended, 0);
    const events = await eventsFrom();
    const updates = events.filter(event => ['match_update', 'match_finished'].includes(event.kind));
    if (checkRequests) {
      assert.equal(events[0].native_request_evidence, true);
      if (mode === 'computer') {
        const matches = [...new Set(updates.map(event => event.match))];
        assert.equal(matches.length, 2);
        for (const [i, match] of matches.entries()) {
          const [first, ...rest] = updates.filter(event => event.match === match);
          assert.equal(first.operation, 'sync');
          const opening = first.computer_opening;
          assert.equal(opening?.difficulty, i === 0 ? 'medium' : 'easy');
          assert([0, 1].includes(opening.human_index));
          assert.deepEqual(opening.computer_indices, Array(first.moves).fill(1 - opening.human_index));
          assert.deepEqual(Object.keys(opening).sort(), ['computer_indices', 'difficulty', 'human_index']);
          assert(rest.every(event => !Object.hasOwn(event, 'computer_opening')));
        }
      } else {
        for (const operation of ['create', 'join', 'move']) assert(updates.some(event => event.operation === operation));
        assert(updates.every(event => !Object.hasOwn(event, 'computer_opening')));
      }
      for (const {request_start: start, response_observed: response, sequence} of updates) {
        assert(start && response && start.sequence > 0 && start.sequence <= sequence);
        assert.equal(response.sequence, sequence);
        for (const snapshot of [start, response]) {
          assert.equal(typeof snapshot.active, 'boolean');
          const sent = commands[snapshot.sequence - 1];
          assert(sent);
          assert.deepEqual(snapshot, {sequence: snapshot.sequence, ...sent, active: snapshot.active});
        }
      }
    } else {
      assert(!Object.hasOwn(events[0], 'native_request_evidence'));
      assert(updates.every(event => !Object.hasOwn(event, 'request_start') && !Object.hasOwn(event, 'response_observed')));
    }
    if (mode === 'pass_and_play' && !handoffCatalog) assert(events.some(event => event.kind === 'walkthrough_finished'));
    const snapshots = new Map(events.filter(event => event.kind === 'observation').map(event => [event.ordinal, event]));
    if (handoffCatalog) {
      assert.equal(readyFrames.length, 5, 'Opening curtain plus four changes of player');
      assert.equal(terminal(events).moves, 5);
      for (const ordinal of readyFrames) assert(snapshots.get(ordinal)?.metadata_synchronized);
    }
    for (const event of events.filter(event => ['finished_board', 'walkthrough_finished'].includes(event.kind))) {
      const snapshot = snapshots.get(event.ordinal);
      assert(snapshot?.metadata_synchronized && snapshot.seat === event.seat && snapshot.image === event.image);
    }
  } catch (error) {
    child.kill('SIGTERM');
    console.error(`Blind Portal smoke failed at ${stage}, last action ${activeCommand}`);
    throw error;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await testStationaryMobileScroll();
  // Archived hosts predate this private receipt. Exercise a longer automatic
  // prefix separately from the live two-seat Tic-tac-toe fixture.
  if (process.env.BLIND_PLAY_CHECK_REQUEST_EVIDENCE === '1') {
    const {computerOpening} = await import('./blind-play-host.mjs');
    const players = ['computer', 'human', 'computer'].map((kind, player_index) => ({
      kind, player_index, user_id: kind === 'human' ? 'owner' : null,
    }));
    const actors = [2, 0, 2, 2, 0, 0];
    const moves = actors.map((player_index, i) => ({move_number: i + 1, player_index,
      next_turn_player_indices: [actors[i + 1] ?? 1], new_state: {private: true}}));
    const match = {id: 'local', owner_user_id: 'owner', game_id: 'fixture', game_version: 1,
      match_kind: 'computer', status: 'ongoing', players, turn_of_player_indices: [1], move_count: moves.length};
    const save = {...match, initialTurn: [2], computer_difficulty: 'medium', moves};
    const response = {...match, cloud_revision: 1, single_player_state: save};
    const receipt = data => computerOpening(data, 'owner', 3);
    assert.equal(computerOpening(response, 'other', 3), null);
    assert.equal(computerOpening(response, 'owner', 4), null);
    assert.deepEqual(receipt(response), {difficulty: 'medium', human_index: 1, computer_indices: actors});
    assert.equal(receipt({...response, cloud_revision: 2}), null);
    for (const changed of [{moves: moves.slice(1)}, {initialTurn: [0]}, {initialTurn: [0, 2]},
      {turn_of_player_indices: [0]},
      {moves: [{...moves[0], player_index: 1}, ...moves.slice(1)], initialTurn: [1]}]) {
      assert.equal(receipt({...response, single_player_state: {...save, ...changed}}), null);
    }
  }

  const [boardFixture] = JSON.parse(await readFile(catalog, 'utf8'));
  if (process.env.BLIND_PLAY_CHECK_LESSON === '1') {
    const lessonCatalog = path.join(output, 'lesson-catalog.json');
    await writeFile(lessonCatalog, JSON.stringify([{
      ...boardFixture, interactive_tutorial: {examples: [1]},
    }]));
    await scenario('pass_and_play', true, {lessonCatalog});
  }
  if (process.env.BLIND_PLAY_CHECK_HANDOFF === '1') {
    // Exercise the private handoff UI on the same disposable Tic-tac-toe
    // rules. No hidden game data is needed to check the curtain and header.
    const handoffCatalog = path.join(output, 'handoff-catalog.json');
    await writeFile(handoffCatalog, JSON.stringify([{
      ...boardFixture, id: 'blind-smoke-handoff', all_state_public: false,
      public_rules_state: false, pass_and_play_handoff: true,
    }]));
    await scenario('pass_and_play', true, {handoffCatalog});
  }
  const rosterCatalog = path.join(output, 'roster-catalog.json');
  const gameRules = Array.from({length: 13}, () =>
    'Take your turn by choosing an open square. You can review the board and rules whenever you need them.',
  ).join('\n\n');
  await writeFile(rosterCatalog, JSON.stringify([{
    ...boardFixture, id: 'blind-smoke-roster', name: 'Roster selection fixture',
    allowed_player_counts: [2, 3, 4], game_logic_rules: gameRules,
  }]));

  await scenario('multiplayer', true, {rosterCatalog, waitForTurn: !archived});
  await scenario('pass_and_play', true, {scrollOnly: true});
  await scenario('pass_and_play', true);
  await scenario('computer', false);
  await scenario('computer', true);
  await scenario('multiplayer', false, {waitForTurn:true});
}
