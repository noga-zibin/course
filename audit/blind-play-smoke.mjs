// Exercise the same restricted protocol as a reviewer against a synthetic
// Tic-tac-toe fixture. This is an opt-in CI check, separate from live audits.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';

const [catalog, output] = process.argv.slice(2);

async function scenario(mode, mobile, {scrollOnly = false} = {}) {
  const name = scrollOnly ? 'mobile-scroll' : mode;
  const settings = path.join(output, `${name}.json`);
  const evidence = path.join(output, name);
  await writeFile(settings, JSON.stringify({
    catalog: path.resolve(catalog), mode, players: 2, width: mobile ? 390 : 1200,
    height: scrollOnly ? 667 : mobile ? 844 : 960, mobile, allowed_seats: mode === 'multiplayer' ? [1, 2] : [1],
  }));
  const child = spawn(process.execPath, ['audit/blind-play-host.mjs', settings, evidence],
    {stdio: ['pipe', 'pipe', 'inherit']});
  const ended = new Promise(resolve => child.once('exit', resolve));
  const lines = createInterface({input: child.stdout})[Symbol.asyncIterator]();
  let stage = 'launch';
  let seat = 1;
  let activeCommand;
  const eventsFrom = async () => (await readFile(path.join(evidence, 'events.jsonl'), 'utf8'))
    .trim().split('\n').map(JSON.parse);
  const terminal = events => events.find(event => event.kind === 'match_finished' && event.mode === mode && event.seats === 2);
  function act(command) {
    // One operation at a time is part of the broker protocol.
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
  async function waitControl(pattern, scroll = false) {
    for (let attempt = 0; attempt < 20; attempt++) {
      const view = await observe();
      const button = view.controls.find(control => !control.disabled && pattern.test(control.label));
      if (button) return button;
      if (scroll && attempt % 2 === 1) {
        assert.equal((await act({action: 'scroll', x: Math.floor(view.width / 2), y: view.height - 104,
          deltaX: 0, deltaY: 400})).ok, true);
      }
      await delay(250);
    }
    assert.fail(`Could not find ${pattern} at ${stage}`);
  }
  try {
    assert.equal((await act({action: 'evaluate', source: 'window.location'})).ok, false);
    assert.equal((await act({action: 'switch_seat', seat: 10})).ok, false);
    assert.equal((await act({action: 'tap', x: -2, y: 30})).ok, false);
    if (scrollOnly) {
      stage = 'reveal the below-fold pass and play button by touch scrolling';
      await waitControl(/^Walkthrough$/);
      const firstScreen = await observe();
      assert(!firstScreen.controls.some(control => control.label === 'Pass and play'));
      assert.equal((await act({action: 'scroll', x: 195, y: firstScreen.height - 104,
        deltaX: 0, deltaY: 560})).ok, true);
      await waitControl(/^Pass and play$/);
      child.stdin.end();
      assert.equal(await ended, 0);
      return;
    }
    if (mode === 'pass_and_play') {
      stage = 'walkthrough';
      await tap(await waitControl(/^Walkthrough$/));
      let complete = false;
      for (let attempt = 0; attempt < 48; attempt++) {
        const view = await observe();
        const begin = view.controls.find(control => !control.disabled && control.label === 'Begin play');
        if (begin && view.text.includes('Match finished')) {
          await tap(begin);
          complete = true;
          break;
        }
        const navigation = view.controls.find(control => !control.disabled && /^Next\b/.test(control.label));
        if (navigation) await tap(navigation);
        await delay(300);
      }
      assert(complete, 'Portal walkthrough did not reach its finished frame');
    }
    stage = `start ${mode}`;
    if (mode === 'multiplayer') {
      await tap(await waitControl(/^Invite your friends to play$/, true));
      await tap(await waitControl(/^Create invite$/));
      for (let attempt = 0; seat !== 2 && attempt < 15; attempt++) {
        if (!await switchTo(2)) await delay(250);
      }
      assert.equal(seat, 2, 'The reviewer could not switch to the invite seat');
      await tap(await waitControl(/^Join match$/, true));
    } else {
      const label = mode === 'computer' ? /^Play against the computer$/ : /^Pass and play$/;
      await tap(await waitControl(label, true));
    }
    stage = `play ${mode}`;
    const moves = [4, 1, 5, 2, 6, 3, 7, 8, 9];
    let finished = false;
    for (let attempt = 0; attempt < 70; attempt++) {
      const view = await observe();
      const attempts = view.controls.filter(control => !control.disabled);
      const next = moves.map(cell => attempts.find(control => control.label === `Cell ${cell}`)).find(Boolean);
      if (terminal(await eventsFrom())) {
        finished = true;
        break;
      }
      const handoff = attempts.find(control => /^(?:Pass the device|I.m ready)$/.test(control.label));
      if (handoff) await tap(handoff);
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
    child.stdin.end();
    assert.equal(await ended, 0);
    const events = await eventsFrom();
    if (mode === 'pass_and_play') assert(events.some(event => event.kind === 'walkthrough_finished'));
  } catch (error) {
    child.kill('SIGTERM');
    console.error(`Blind Portal smoke failed at ${stage}, last action ${activeCommand}`);
    throw error;
  }
}

await scenario('pass_and_play', true, {scrollOnly: true});
await scenario('pass_and_play', true);
await scenario('computer', false);
await scenario('multiplayer', false);
