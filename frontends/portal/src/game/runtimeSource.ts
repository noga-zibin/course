import { PRACTICE_PRELUDE } from './practicePrelude';
import type { LocalFeedbackInput } from './localProjectionFeedback';
import type { Json, PresentationResult } from './types';

export const MAX_SOURCE = 1_500_000;
export const MAX_RESULT = 900_000;

function json(value: unknown): string {
  const encoded = JSON.stringify(value);
  if (encoded === undefined || encoded.length > MAX_SOURCE) throw new Error('Game input exceeds its size limit');
  return encoded;
}

// This source is executed only inside the isolated native QuickJS VM or the
// opaque browser worker, never in the application's JavaScript runtime.
export function presentationSource(code: string, message: unknown, localState: Json): string {
  if (code.length > 200_000) throw new Error('Presentation source exceeds its size limit');
  return `Math.random=()=>{throw new Error('Presentation cannot use randomness')};Date=undefined;\n${code}\n;(()=>{const message=${json(message)};const result=gameUI.reduce(message,${json(localState)});if(message.type==='state_changed'&&typeof gameUI.getLastMoveAnimations==='function')result.last_move_animations=gameUI.getLastMoveAnimations(message.view||message.state,result.scene);return JSON.stringify(result);})()`;
}

// A separate one-shot call with selected outgoing-player view fields only.
export function localFeedbackSource(code: string, input: LocalFeedbackInput): string {
  if (code.length > 200_000) throw new Error('Presentation source exceeds its size limit');
  // Parse JSON inside the VM so selected field names keep their JSON semantics.
  const encodedInput = json(json(input));
  return `Math.random=()=>{throw new Error('Presentation cannot use randomness')};Date=undefined;
${code}
;(()=>{
  if (typeof gameUI.localTurnFeedback !== 'function') return 'null';
  const result = gameUI.localTurnFeedback(JSON.parse(${encodedInput}));
  if (!result || typeof result !== 'object' || Array.isArray(result)) return 'null';
  const entries = Object.entries(result);
  if (entries.length > 8) return 'null';
  const scalar = value => typeof value === 'boolean' || typeof value === 'number' && Number.isFinite(value) ||
    typeof value === 'string' && value.length <= 80;
  if (entries.some(([key, value]) => !key || key.length > 80 || !scalar(value))) return 'null';
  return JSON.stringify(Object.fromEntries(entries));
})()`;
}

export function rulesSource(game: {server_code: string; game_schemas?: unknown}, name: string,
  args: unknown[], ctx: unknown, seed: number | string, now: number): string {
  if (game.server_code.length > 700_000) throw new Error('Rules source exceeds its size limit');
  const input = JSON.stringify({args, ctx});
  return `const __gameSchemas=${json(game.game_schemas || {})};\n${PRACTICE_PRELUDE}\n${game.server_code}\n;__invoke(${json(name)},${json(input)},${json(seed)},${json(now)})`;
}

export function decodeResult(result: string): PresentationResult {
  'worklet';
  if (typeof result !== 'string' || result.length > 256_000) throw new Error('Presentation response exceeds its size limit');
  return JSON.parse(result);
}
