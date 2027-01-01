import type {Json} from './types';

export type PresentationSnapshot = {
  view: Json;
  move_count: number;
  last_move_player_index?: number | null;
  turn_of_player_indices?: number[] | null;
  opening?: boolean;
};

// The host needs the next turn and opening marker to play the queue. The
// reducer's bounded history has a smaller, fixed set of permitted fields.
export function reducerHistory(snapshots: readonly PresentationSnapshot[]) {
  return snapshots.slice(-12).map(({view,move_count,last_move_player_index})=>({
    view,move_count,...(last_move_player_index===undefined?{}:{last_move_player_index}),
  }));
}
