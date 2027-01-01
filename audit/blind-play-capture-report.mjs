// Post-run inventory for the disposable current-host smoke only. Never put
// private setup, checkpoint contents, account identities or view text here.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {verifyCapturedFrames} from './blind-play-evidence.mjs';

const root = process.argv[2];
const lanes = [
  ['computer', 'computer', true],
  ['mobile-computer', 'computer', true],
  ['pass_and_play', 'pass_and_play', true],
  ['multiplayer', 'multiplayer', true],
  ['mobile-scroll', 'pass_and_play', false],
  ['mobile-scroll-roster', 'multiplayer', false],
];
if (process.env.BLIND_PLAY_CHECK_LESSON === '1') lanes.push(['interactive-lesson', 'pass_and_play', false]);
if (process.env.BLIND_PLAY_CHECK_RESUME === '1') {
  lanes.push(['resume-segment-1', 'multiplayer', false], ['resume-segment-2', 'multiplayer', true]);
}

const report = {};
for (const [name, mode, expectResult] of lanes) {
  const directory = path.join(root, name);
  const raw = await readFile(path.join(directory, 'events.jsonl'));
  assert.equal(raw.at(-1), 10, 'Unclosed host event line');
  const events = raw.toString('utf8').slice(0, -1).split('\n').map(JSON.parse);
  const [setup] = events;
  assert.equal(setup.kind, 'setup');
  assert.equal(setup.mode, mode);
  assert.equal(setup.players, name === 'mobile-scroll-roster' ? 4 : 2);
  const capture = await verifyCapturedFrames(directory, events);
  assert(capture.delivered > 0, 'Missing delivered observations');
  const boards = capture.milestones.filter(item => item.kind === 'finished_board');
  // A closed browser, successful setup or saved segment cannot stand in
  // for a result. The final board must be for the match that ended.
  const results = new Set(events.filter(item => item.kind === 'match_finished').map(item => item.match));
  assert.equal(results.size, Number(expectResult), 'Unexpected number of finished matches');
  assert.deepEqual(new Set(boards.map(item => item.match)), results, 'Missing final board');
  if (name === 'pass_and_play') {
    assert(capture.milestones.some(item => item.kind === 'walkthrough_finished'), 'Missing walkthrough frame');
  }
  if (name === 'interactive-lesson') {
    // The interactive lesson ends at Begin play, without a match or
    // walkthrough_finished event. Bind its own six citations separately.
    const source = await readFile(path.join(directory, 'steps.json'));
    const steps = JSON.parse(source.toString('utf8'));
    assert.deepEqual(steps.map(step => step.page), [1, 2, 3, 3, 3, 3]);
    const frames = events.filter(item => item.kind === 'observation');
    let previous = 0;
    for (const step of steps) {
      const frame = frames[step.ordinal - 1];
      assert(frame && frame.ordinal === step.ordinal && frame.ordinal > previous &&
        frame.delivered !== false && frame.metadata_synchronized &&
        frame.image === step.image && frame.digest === step.digest &&
        frame.controls.some(control => control.label === step.control && !control.disabled),
      'Uncorroborated interactive lesson step');
      previous = frame.ordinal;
    }
    capture.steps_sha256 = createHash('sha256').update(source).digest('hex');
    capture.lesson_frames = steps.map(step => step.ordinal);
  }
  report[name] = {mode, players: setup.players, events_sha256: createHash('sha256').update(raw).digest('hex'),
    ...capture};
}
await writeFile(path.join(root, 'capture-report.json'), JSON.stringify(report, null, 2) + '\n', {flag: 'wx'});
