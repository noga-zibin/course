import {t} from '../platform/i18n';
import type {Json, StateMessage} from './types';

/* Guided walkthroughs: a game's declared script of blurbs and
 * moves, played on its real board one step at a time. The script was
 * already replayed server-side at publication (see game_walkthrough.py),
 * so every move here is legal in sequence; the local rules runner remains
 * the authority on each position, exactly as in offline practice. This
 * module is the pure step machine: it talks to the game's rules only
 * through an injected async call(name, args, moveCount), the same
 * contract the practice runner fills. */

export interface WalkthroughStep {
  text?: string | null;
  move?: Record<string, Json> | null;
}

export interface WalkthroughData {
  steps: WalkthroughStep[];
}

export interface WalkthroughPlayerInfo {
  id: string;
  kind: 'human';
  name: string;
  player_index: number;
}

export type WalkthroughCall = (name: string, args: unknown[], moveCount: number) => Promise<any>;

export interface WalkthroughSnapshot {
  state: any;
  turn: string[] | null;
  moveCount: number;
  view: any;
  lastMovePlayerIndex: number | null;
}

export interface WalkthroughCurrent {
  index: number;
  total: number;
  progress: {n: number; total: number} | null;
  skipAheadIndex: number | null;
  totalMoves: number;
  text: string | null;
  view: any;
  turn: string[] | null;
  moveCount: number;
  lastMovePlayerIndex: number | null;
  status: 'ongoing' | 'over';
  isFirst: boolean;
  isLast: boolean;
  nextPlaysMove: boolean;
}

/* Catalog summaries and pre-walkthrough cached versions can omit the script. */
export function walkthroughOf(game: {walkthrough?: unknown} | null | undefined): WalkthroughData | null {
  const raw = game?.walkthrough as any;
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.steps) || !raw.steps.length) return null;
  const steps: WalkthroughStep[] = [];
  for (const step of raw.steps) {
    if (!step || typeof step !== 'object') return null;
    if (step.text != null && (typeof step.text !== 'string' || !step.text.trim())) return null;
    if (step.text == null && step.move == null) return null;
    if (step.move !== undefined && step.move !== null && (typeof step.move !== 'object' || Array.isArray(step.move))) return null;
    steps.push({text: step.text ?? null, move: step.move ?? null});
  }
  return {steps};
}

/* The synthetic seats the publication gate replayed against: the smallest
 * allowed player count, all human, with the same ids. */
export function walkthroughPlayers(count: number): WalkthroughPlayerInfo[] {
  return Array.from({length: count}, (_, seat) => ({
    id: `walkthrough-player-${seat + 1}`,
    kind: 'human' as const,
    name: `Player ${seat + 1}`,
    player_index: seat,
  }));
}

export class WalkthroughMachine {
  private steps: WalkthroughStep[];
  private readonly stops = new Map<number, {n: number; skipAheadIndex: number | null}>();
  private index = -1;
  private readonly totalMoves: number;
  private snapshots: (WalkthroughSnapshot | undefined)[] = [];

  constructor(
    steps: WalkthroughStep[],
    private players: WalkthroughPlayerInfo[],
    private call: WalkthroughCall,
    private resolveText: (text: string) => string = (text) => text,
  ) {
    this.totalMoves = steps.filter(step => step.move != null).length;
    if (!steps.length) throw new Error(t('ui.walkthrough.no_steps', {}, 'Walkthrough has no steps'));
    // Caption first: pause on the position each explanation describes.
    // Next plays its move on the real board, so readers see the position,
    // then the change, instead of both landing in the same frame.
    this.steps = steps.flatMap(step => step.move != null && step.text
      ? [{text: step.text}, {move: step.move}]
      : [step]);
    // In a replay with consecutive moves, count explanations and the end
    // once each. A demo of individually explained moves keeps its numbering.
    const hasRun = this.steps.some((step, i) => step.move != null && this.steps[i + 1]?.move != null);
    const stops = this.steps.flatMap((step, i) =>
      !hasRun || step.text || i === this.total - 1 ? [i] : []);
    stops.forEach((index, i) => {
      const next = stops[i + 1];
      // Only offer a shortcut across two or more moves to a real caption.
      const skipAheadIndex = next != null && next > index + 2 && this.steps[next].text ? next : null;
      this.stops.set(index, {n: i + 1, skipAheadIndex});
    });
  }

  get total(): number {
    return this.steps.length;
  }

  /* The position a step shows: the initial state with the moves of steps
   * 0..index applied in order. Snapshots are computed once, in order, and
   * kept, so stepping back restores the earlier position exactly and never
   * re-runs a move (a random draw can never come up different the second
   * time a step is shown). */
  private async snapshot(index: number): Promise<WalkthroughSnapshot> {
    const existing = this.snapshots[index];
    if (existing) return existing;
    let state: any, turn: string[] | null, moveCount: number;
    let lastMovePlayerIndex: number | null = null;
    if (index === 0) {
      const result = await this.call('newMatch', [], 0);
      state = result.state;
      turn = result.turn ?? null;
      moveCount = 0;
    } else {
      const previous = await this.snapshot(index - 1);
      state = previous.state;
      turn = previous.turn;
      moveCount = previous.moveCount;
      lastMovePlayerIndex = previous.lastMovePlayerIndex;
    }
    const move = this.steps[index].move;
    if (move != null) {
      if (!turn || !turn.length)
        throw new Error(t('ui.walkthrough.move_after_end', {step: index + 1},
          `Walkthrough step ${index + 1} plays a move after the game has ended`));
      const mover = turn[0];
      const result = await this.call('applyMove', [state, mover, move], moveCount);
      state = result.state;
      turn = result.turn ?? null;
      moveCount += 1;
      lastMovePlayerIndex = this.players.findIndex((player) => player.id === mover);
      if (lastMovePlayerIndex < 0) lastMovePlayerIndex = null;
    }
    const view = await this.call('viewFor', [state, this.players[0].id], moveCount);
    const snapshot: WalkthroughSnapshot = {state, turn, moveCount, view, lastMovePlayerIndex};
    this.snapshots[index] = snapshot;
    return snapshot;
  }

  // Include the preceding caption so the remote can seek back to it, but
  // end on the last silent move: autoplay must not cross into the next
  // explanation on its own. The reader taps Next to read it.
  silentRange(index: number): {start: number; end: number} | null {
    if (this.steps[index]?.text || !this.steps[index] || index === this.total - 1) return null;
    let start = index, end = index;
    while (start > 0 && !this.steps[start].text) start--;
    while (end + 1 < this.total && !this.steps[end + 1].text) end++;
    return {start, end};
  }

  // The next explanation after a silent run, or the final step when the
  // rest of the script is silent. Chapter skip lands on its pre-move
  // caption position because text+move steps were split above.
  nextCaptionIndex(index: number): number {
    for (let next = index + 1; next < this.total; next++)
      if (this.steps[next].text) return next;
    return this.total - 1;
  }

  // Practice may put the learner in a different seat for each independent
  // exercise. Project only that seat's view, including on the result screen.
  async practice(index: number, after: boolean, alive: () => boolean) {
    const before = await this.seek(index, alive);
    const actor = this.players.find(player => player.id === before.turn?.[0]);
    if (!actor) throw new Error(t('ui.walkthrough.no_steps', {}, 'Walkthrough has no steps'));
    const frame = after ? await this.seek(index + 1, alive) : before;
    const snapshot = this.snapshots[frame.index]!;
    const view = actor.player_index === 0 ? frame.view
      : await this.call('viewFor', [snapshot.state, actor.id], frame.moveCount);
    return {frame: {...frame, view}, seat: actor.player_index};
  }

  async seek(index: number, alive = () => true): Promise<WalkthroughCurrent> {
    const target = Math.max(0, Math.min(index, this.total - 1));
    for (let i = this.snapshots.length; i <= target; i++) {
      if (!alive()) throw new Error('Cancelled');
      await this.snapshot(i);
    }
    this.index = target;
    return this.current()!;
  }

  async start(): Promise<WalkthroughCurrent> {
    if (this.index < 0) {
      await this.snapshot(0);
      this.index = 0;
    }
    return this.current()!;
  }

  async next(): Promise<WalkthroughCurrent> {
    if (this.index < this.total - 1) {
      const index = this.index + 1;
      await this.snapshot(index);
      this.index = index;
    }
    return this.current()!;
  }

  async back(): Promise<WalkthroughCurrent> {
    if (this.index > 0) this.index -= 1;
    return this.current()!;
  }

  current(): WalkthroughCurrent | null {
    const snapshot = this.snapshots[this.index];
    if (!snapshot) return null;
    const stop = this.stops.get(this.index);
    return {
      index: this.index,
      total: this.total,
      progress: stop ? {n: stop.n, total: this.stops.size} : null,
      skipAheadIndex: stop?.skipAheadIndex ?? null,
      totalMoves: this.totalMoves,
      text: this.steps[this.index].text ? this.resolveText(this.steps[this.index].text!) : null,
      view: snapshot.view,
      turn: snapshot.turn,
      moveCount: snapshot.moveCount,
      lastMovePlayerIndex: snapshot.lastMovePlayerIndex,
      status: snapshot.turn && snapshot.turn.length ? 'ongoing' : 'over',
      isFirst: this.index === 0,
      isLast: this.index === this.total - 1,
      nextPlaysMove: this.steps[this.index + 1]?.move != null,
    };
  }
}

/* The presentation message for one walkthrough position: seat 0's view of
 * the real board, watched rather than played — the acting seat stays null,
 * so the renderer offers no moves. */
export function walkthroughMessage(
  players: WalkthroughPlayerInfo[],
  current: WalkthroughCurrent,
  strings: Record<string, string>,
  locale: string,
  direction: 'ltr' | 'rtl',
): StateMessage {
  const turnIndices = (current.turn ?? [])
    .map((id) => players.findIndex((player) => player.id === id))
    .filter((seat) => seat >= 0);
  return {
    type: 'state_changed',
    state: current.view,
    view: current.view,
    players: players.map((player) => ({
      player_index: player.player_index,
      player_id: player.id,
      kind: player.kind,
      active: true,
      name: player.name,
      picture_url: '',
    })),
    turn_of_player_indices: turnIndices,
    turn_of_player_index: turnIndices[0] ?? null,
    my_player_index: 0,
    acting_for_player_index: null,
    status: current.status,
    end_reason: current.status === 'over' ? 'finished' : null,
    local_play_mode: null,
    move_count: current.moveCount,
    last_move_player_index: current.lastMovePlayerIndex,
    token_pot: 0,
    replay: {index: current.moveCount, total: current.totalMoves},
    presentation_history: [],
    locale,
    direction,
    strings,
  } as StateMessage;
}
