import type {GameSpec, Json, StateMessage} from './types';
import {WalkthroughMachine, walkthroughMessage, walkthroughOf, walkthroughPlayers,
  type WalkthroughCall, type WalkthroughData} from './walkthrough';

type Move = Record<string, Json>;
type Step = {text: string; view: Move; answer?: Move; hint?: string; success?: string};
export type TutorialData = {
  steps?: Step[]; declarative_ui?: GameSpec; translations?: Record<string, Record<string, string>>;
  examples?: number[];
};
type Page = {kind: 'custom'; step: Step}
  | {kind: 'goal' | 'demo' | 'practice'; before: number; text: string; move: Move};
export type TutorialFrame = {
  spec: GameSpec; message: StateMessage; text: string; answer?: Move;
  hint?: string; success?: string; kind: Page['kind'];
};

export function tutorialScript(game: {walkthrough?: unknown; interactive_tutorial?: TutorialData}) {
  const lesson = game.interactive_tutorial;
  // Older packages can receive a standalone lesson without a walkthrough.
  if (lesson?.declarative_ui && lesson.steps?.length && !lesson.examples?.length) return {steps: []};
  return walkthroughOf(game);
}

// Moves are JSON values. Object key order is immaterial, array order is part
// of the move (for example a path through multiple destinations).
export function matchesAnswer(input: Json, answer: Json): boolean {
  if (input === answer) return true;
  if (!input || !answer || typeof input !== 'object' || typeof answer !== 'object') return false;
  if (Array.isArray(input)) return Array.isArray(answer) && input.length === answer.length &&
    input.every((value, index) => matchesAnswer(value, answer[index]));
  if (Array.isArray(answer)) return false;
  return Object.keys(input).length === Object.keys(answer).length &&
    Object.keys(input).every(key => Object.hasOwn(answer, key) && matchesAnswer(input[key], answer[key]));
}

export function tutorialSession(lesson: TutorialData | undefined, walk: WalkthroughData, count: number,
  spec: GameSpec, call: WalkthroughCall, locale: string, direction: 'ltr' | 'rtl',
  strings: Record<string, string>, translate: (source: string) => string) {
  const pages: Page[] = (lesson?.steps ?? []).map(step => ({kind: 'custom', step}));
  const players = walkthroughPlayers(count);
  const moves = walk.steps.filter(step => step.move != null);
  // For a cached package predating the lesson field, use the game's own
  // explained openings. Never require playing through the intervening turns.
  const examples = lesson ? lesson.examples ?? []
    : moves.slice(0, 6).flatMap((step, i) => step.text ? [i + 1] : []).slice(0, 3);
  const opening = walk.steps[0];
  const goal = opening?.move == null ? opening?.text : null;
  for (const n of examples) {
    const step = moves[n - 1];
    if (!step?.text || !step.move) continue;
    const sample = {before: n - 1, text: translate(step.text), move: step.move};
    if (!pages.length && goal) pages.push({...sample, kind: 'goal', text: translate(goal)});
    pages.push({...sample, kind: 'demo'}, {...sample, kind: 'practice'});
  }
  // One snapshot per real move, plus an explicit starting position.
  const machine = new WalkthroughMachine([{text: ' '}, ...moves.map(({move}) => ({move}))], players, call);
  async function frame(index: number, solved: boolean, alive: () => boolean): Promise<TutorialFrame> {
    const page = pages[index];
    if (page.kind === 'custom') {
      const ui = lesson!.declarative_ui!;
      const {text, view, answer, hint, success} = page.step;
      const message: StateMessage = {
        type: 'state_changed', status: 'ongoing', my_player_index: 0,
        acting_for_player_index: answer && !solved ? 0 : null, move_count: index,
        view, state: view, locale, direction, tutorial: {index, solved},
        strings: Object.fromEntries(Object.entries(ui.strings ?? {}).map(([k, v]) => [k, translate(v)])),
      };
      return {spec: ui, message, kind: page.kind, text: translate(text), answer,
        hint: hint && translate(hint), success: success && translate(success)};
    }
    const practice = page.kind === 'practice';
    const {frame, seat} = await machine.practice(page.before, page.kind === 'demo' || solved, alive);
    const message = walkthroughMessage(players, frame, strings, locale, direction);
    delete message.replay;
    message.my_player_index = seat;
    message.acting_for_player_index = practice && !solved ? seat : null;
    return {spec, message, kind: page.kind, text: page.text, answer: practice ? page.move : undefined};
  }
  return {total: pages.length, frame};
}
