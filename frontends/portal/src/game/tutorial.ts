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

// Older walkthrough captions include a generated action log before the
// explanation. It can contain invisible board indices or accessibility text.
// Identify that format in the source, then trim the localized caption so the
// translation lookup still uses the complete original key.
export function exampleCaption(source: string, translated: string): string {
  const firstLine = source.split('\n', 1)[0];
  const header = firstLine.split('. ', 1)[0];
  // A bare coordinate label ends at the number. In a sentence such as
  // "Move the pawn 2 spaces forward", the number describes the move.
  if (!/[·→]|^Player \d+$|\b(?:row|column|point|position|cell|spot|pawn|pit) #?\d+\.?\s*$/i.test(header))
    return translated;
  // Some action names themselves contain periods. Prefer the original
  // line break, otherwise look past the gesture sequence for the prose.
  if (source.includes('\n') && translated.includes('\n'))
    return translated.slice(translated.indexOf('\n') + 1).trim() || translated;
  const offset = firstLine.includes('→') ? translated.indexOf('→') + 1 : 0;
  const rest = translated.slice(offset);
  const separator = /\.\s+|[。।]\s*/u.exec(rest);
  return separator ? rest.slice(separator.index + separator[0].length).trim() || translated : translated;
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
    // A lesson may supply its own teaching copy for a walkthrough move.
    // That copy has no generated prefix, even if the original log did.
    const translated = translate(step.text);
    const text = lesson?.translations?.[locale]?.[step.text] ? translated : exampleCaption(step.text, translated);
    const sample = {before: n - 1, text, move: step.move};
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
      // Keep the objective with the first teaching diagram without inserting
      // another page or shifting saved exercise indices.
      const intro = index === 0 && goal && goal !== text && !answer ? translate(goal) + '\n\n' : '';
      return {spec: ui, message, kind: page.kind, text: intro + translate(text), answer,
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
