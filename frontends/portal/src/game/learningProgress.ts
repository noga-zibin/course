import * as storage from '../platform/storage';
import type {Game} from '../core/types';

export type Position = {index: number; solved: boolean};
export const beginning: Position = {index: 0, solved: false};

export function progressKey(base: string, user: string | undefined, game: Game, mode: 'walkthrough' | 'tutorial') {
  return 'buildplay.learning.v1.' + JSON.stringify([base, user ?? null, game.id, mode]);
}

// Store a small edit fingerprint, never a hand, a position, or a player's moves.
// A content-only edit can replace a script without incrementing the rules version.
export function scriptRevision(version: number, script: unknown) {
  const source = JSON.stringify(script);
  let value = 0;
  for (let i = 0; i < source.length; i++) value = (Math.imul(value, 31) + source.charCodeAt(i)) | 0;
  return version + '.' + value;
}

export async function loadPosition(key: string, revision: string, total: number): Promise<Position> {
  try {
    const saved = JSON.parse(await storage.getItem(key) || 'null');
    if (saved?.revision === revision && Number.isInteger(saved.index) && saved.index >= 0 && saved.index < total)
      return {index: saved.index, solved: saved.solved === true};
  } catch { /* Storage can be unavailable in a private browser. */ }
  return beginning;
}

export async function savePosition(key: string, revision: string, position: Position) {
  try { await storage.setItem(key, JSON.stringify({...position, revision})); }
  catch { /* A full device must still allow practice. */ }
}
