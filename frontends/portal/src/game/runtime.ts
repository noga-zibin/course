import { evaluate } from './executor';
import { decodeResult, hintActionSource, localFeedbackSource, presentationSource, rulesSource } from './runtimeSource';
import type { LocalFeedbackInput } from './localProjectionFeedback';
import { preparePresentationResponse } from './preparePresentationResponse';
import { InvalidLocalMoveError } from './invalidLocalMove';
import type { GameFailureStage } from '../core/reporting';
import type { GameSpec, Json, PresentationResult } from './types';

export async function runPresentation(code: string, message: unknown, localState: Json = null): Promise<PresentationResult> {
  return decodeResult(await evaluate(presentationSource(code, message, localState)));
}

export async function runLocalProjectionFeedback(code: string, input: LocalFeedbackInput): Promise<unknown> {
  const text = await evaluate(localFeedbackSource(code, input), 150);
  return text.length <= 4096 ? JSON.parse(text) : null;
}

export async function runPreparedPresentation(spec: GameSpec, message: unknown, localState: Json, isCurrent: () => boolean,
  onFailure: (error: unknown, stage: GameFailureStage) => void) {
  const start=performance.now();
  let text: string;
  try {
    text = await evaluate(presentationSource(spec.ui_code, message, localState));
  } catch (error) {
    onFailure(error, 'presentation_evaluation');
    return;
  }
  const evaluated=performance.now();
  if (!isCurrent()) return;
  try {
    const prepared=await preparePresentationResponse(spec,text);
    return {...prepared,gameUiMs:evaluated-start,prepareSceneMs:performance.now()-evaluated};
  }
  catch (error) { if (isCurrent()) onFailure(error, 'scene_preparation'); }
}

export async function executeGame(game: {server_code: string; game_schemas?: unknown}, name: string,
  args: unknown[], ctx: unknown, seed: number | string, now: number, timeoutMs?: number): Promise<Json> {
  const value = JSON.parse(await evaluate(rulesSource(game, name, args, ctx, seed, now), timeoutMs));
  if (name === 'applyMove' && value?.ok === false && value.kind === 'invalid_move') {
    throw new InvalidLocalMoveError(value.message || 'Invalid move');
  }
  if (!value || value.ok !== true) throw new Error(value?.message || 'Local game rules failed');
  return value.result;
}

export async function hintAction(code: string, message: unknown, suggested?: Json): Promise<{move: Json; label: string} | null> {
  const result = JSON.parse(await evaluate(hintActionSource(code, message, suggested)));
  return result?.move != null && typeof result.label === 'string' ? result : null;
}
