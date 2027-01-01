// Offline checks for one closed host segment. Delivery here is the host's
// observation flag, not a broker receipt, a match grade or a completion claim.
import {createHash} from 'node:crypto';
import {readdir, readFile} from 'node:fs/promises';
import path from 'node:path';

function check(condition, message) {
  if (!condition) throw new Error(message);
}

async function frameFiles(evidence) {
  try {
    const entries = await readdir(evidence, {withFileTypes: true});
    return new Map(entries.filter(entry => entry.name.startsWith('frame-') && entry.name.endsWith('.jpg'))
      .map(entry => [entry.name, entry.isFile()]));
  } catch {
    throw new Error('Cannot enumerate blind play frames');
  }
}

async function frameDigest(evidence, image) {
  let bytes;
  try {
    bytes = await readFile(path.join(evidence, image));
  } catch {
    throw new Error('Cannot read blind play frame');
  }
  check(bytes.length > 0, 'Empty blind play frame');
  return createHash('sha256').update(bytes).digest('hex');
}

export async function verifyCapturedFrames(evidence, events) {
  check(Array.isArray(events) && events[0]?.kind === 'setup', 'Missing blind play setup');
  const {mode, players, seats, allowed} = events[0];
  check(['computer', 'pass_and_play', 'multiplayer'].includes(mode) &&
    Number.isSafeInteger(players) && players >= (mode === 'pass_and_play' ? 1 : 2) && players <= 10 &&
    seats === (mode === 'multiplayer' ? players : 1) && Array.isArray(allowed) && allowed.includes(1) &&
    new Set(allowed).size === allowed.length &&
    allowed.every(seat => Number.isSafeInteger(seat) && seat >= 1 && seat <= seats), 'Invalid blind play roster');

  const files = await frameFiles(evidence);
  const finishes = new Map();
  const seen = new Set();
  const milestones = [];
  let observations = 0;
  let delivered = 0;
  let viewer = 1;
  let lastCommand = 0;
  let recapture = false;
  let frame;

  for (let i = 1; i < events.length; i++) {
    const event = events[i];
    check(typeof event?.kind === 'string' && event.kind !== 'setup', 'Invalid blind play event');
    const {kind, seat, sequence, ordinal, image, match} = event;
    // The host writes a frame and its markers in one batch. A later match
    // response cannot certify a screenshot taken before that response.
    const marker = kind === 'walkthrough_finished' || kind === 'finished_board';
    if (!marker) frame = undefined;
    // Network callbacks can interleave with captures and originate from a
    // different seat. Only the foreground commands change the active view.
    if (kind === 'match_finished') {
      finishes.set(match, event);
      continue;
    }
    if (kind === 'match_update') continue;
    if (recapture) {
      check(kind === 'observation' && seat === viewer && sequence === lastCommand &&
        event.delivered !== false && event.metadata_synchronized === true, 'Invalid disputed frame replacement');
    }
    if (kind === 'switch_seat' || kind === 'gesture' || kind === 'observation') {
      check(Number.isSafeInteger(sequence) && (recapture || sequence > lastCommand), 'Invalid capture sequence');
      lastCommand = sequence;
      if (kind === 'switch_seat') {
        check(allowed.includes(seat), 'Invalid capture seat switch');
        viewer = seat;
      }
      check(seat === viewer, 'Inconsistent capture seat');
      if (kind !== 'observation') continue;

      observations++;
      const name = `frame-${String(observations).padStart(5, '0')}.jpg`;
      check(ordinal === observations && image === name && files.get(name), 'Invalid capture file or ordinal');
      files.delete(name);
      const digest = await frameDigest(evidence, name);
      check(event.digest === digest, 'Capture checksum mismatch');
      check(typeof event.metadata_synchronized === 'boolean' &&
        (!Object.hasOwn(event, 'delivered') || typeof event.delivered === 'boolean'), 'Invalid capture metadata');
      recapture = event.delivered === false;
      check(!recapture || !event.metadata_synchronized, 'Unexpected withheld synchronized frame');
      if (!recapture) delivered++;
      if (event.metadata_synchronized) frame = {seat, ordinal, image, digest, sequence};
      continue;
    }
    if (!marker) continue;
    check(frame && frame.ordinal === ordinal && frame.seat === seat && frame.sequence === sequence &&
      frame.image === image && sequence === lastCommand, 'Uncorroborated capture milestone');
    const milestone = {kind, ...frame};
    if (kind === 'finished_board') {
      const end = finishes.get(match);
      check(typeof match === 'string' && /^[a-f0-9]{20}$/.test(match) && end &&
        end.mode === mode && end.seats === players && end.status === 'over' &&
        Number.isSafeInteger(end.sequence) && end.sequence >= 0 && end.sequence <= sequence &&
        allowed.includes(end.seat) && Number.isSafeInteger(end.moves) && end.moves > 0 &&
        typeof end.outcome === 'string' && end.outcome.trim(), 'Uncorroborated finished match');
      Object.assign(milestone, {match, moves: end.moves, outcome: end.outcome});
      frame = undefined;
    }
    const key = `${kind}:${seat}:${milestone.match ?? ''}`;
    check(!seen.has(key), 'Duplicate capture milestone');
    seen.add(key);
    milestones.push(milestone);
  }
  check(!recapture, 'Missing disputed frame replacement');
  check(files.size === 0, 'Unaccounted capture file');
  return {observations, delivered, milestones};
}
