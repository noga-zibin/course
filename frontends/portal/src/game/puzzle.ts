import type {Json, StateMessage} from './types';
import {InvalidLocalMoveError} from './invalidLocalMove';

export type PuzzleCard = {
  game_id: string; game_name: string; title?: string; date: string; limit: number; path: string; reset_at: string;
};
type Position = {state: Json; view: Json; index: number; turn: string[] | null};
export type Puzzle = PuzzleCard & Position & {
  version: number; seat: number; seed: number; vary: boolean; project: boolean;
  players: {id: string; display_name: string; kind: string; active: boolean}[];
  replies: Record<string, {actor: string; move: Json}>;
  bot: 'computerMove' | 'randomMove';
};
export type Attempt = Position & {
  transcript: Json[]; played: Json[]; moves: number; last: number | null; result: 'won' | 'missed' | 'unproven' | null;
};
type Rules = (name: string, args: unknown[], context: unknown, seed: number) => Promise<Json>;

export function opening(puzzle: Puzzle): Attempt {
  const {state, view, index, turn} = puzzle;
  return {state, view, index, turn, transcript: [], played: [], moves: 0, last: null, result: null};
}

export function puzzleMessage(puzzle: Puzzle, position: Attempt): StateMessage {
  const {view, index, turn, last, result} = position;
  const seats = (turn ?? []).map(id => puzzle.players.findIndex(p => p.id === id));
  return {
    type: 'state_changed', state: view, view, move_count: index, last_move_player_index: last,
    status: turn ? 'ongoing' : 'over', end_reason: turn ? null : 'finished',
    players: puzzle.players.map((p, i) => ({
      player_index: i, player_id: p.id, kind: p.kind, active: true, name: p.display_name, picture_url: '',
    })),
    turn_of_player_indices: seats, turn_of_player_index: seats[0] ?? null,
    my_player_index: puzzle.seat, acting_for_player_index: !result && seats[0] === puzzle.seat ? puzzle.seat : null,
    token_pot: 0, replay: null, local_play_mode: null, presentation_history: [],
  };
}

// Play every submitted move through the pinned rules, including alternatives
// to the generated solution. Only the solver's own moves use up the budget.
export async function advance(puzzle: Puzzle, current: Attempt, call: Rules, move?: Json,
                              verify?: (moves:Json[])=>Promise<boolean>): Promise<Attempt> {
  const {players, seat, seed, replies} = puzzle;
  const {index, state, turn} = current;
  const actor = turn?.[0], me = players[seat].id;
  if (!actor || current.result || (actor === me) !== (move !== undefined)) return current;
  const ctx = {players, pot: 0, move_count: index};
  const transcript = [...current.transcript];
  const apply = (choice: Json) => {
    transcript[current.transcript.length] = choice;
    return call('applyMove', [state, actor, choice], ctx,
      puzzle.vary ? (seed + index + 1) >>> 0 : seed);
  };
  let response: Json | undefined;
  if (move !== undefined) response = await apply(move);
  else {
    const reply = replies[index];
    if (reply?.actor === actor) {
      try { response = await apply(reply.move); }
      catch (error) {
        // An alternate line can make the recorded response illegal.
        if (!(error instanceof InvalidLocalMoveError)) throw error;
      }
    }
    if (response === undefined) {
      const choice = await call(puzzle.bot, [state, actor], ctx, (seed + 10000 + index) >>> 0);
      response = await apply(choice);
    }
  }
  const next = response as {state: Json; turn: string[] | null; outcome?: {kind:string; winner_ids?:string[]}};
  const moves = current.moves + Number(actor === me);
  const finishedAhead = !next.turn && next.outcome?.kind === 'win' && next.outcome.winner_ids?.length === 1
    && next.outcome.winner_ids[0] === me;
  const won = finishedAhead && await verify?.(transcript);
  // A last move may start a final round for the other seats. Let them finish.
  const missed = !next.turn || (moves >= puzzle.limit && next.turn[0] === me) || index + 1 - puzzle.index >= 32;
  const view = puzzle.project
    ? await call('viewFor', [next.state, me], {...ctx, move_count:index + 1}, seed) : next.state;
  return {state: next.state, view, index:index+1, turn:next.turn, moves, transcript,
    played: move === undefined ? current.played : [...current.played, move],
    last: players.findIndex(p => p.id === actor), result: won ? 'won' : finishedAhead ? 'unproven' : missed ? 'missed' : null};
}
