import type {Game, Match, MatchKind, MatchRow} from '../core/types';
import {requiresPassAndPlayHandoff} from '../core/public-game-state';

export function matchKind(match: Match): MatchKind {
  if (match.match_kind === 'computer' || match.match_kind === 'pass_and_play' || match.match_kind === 'multiplayer') return match.match_kind;
  if (match.localMode === 'pass') return 'pass_and_play';
  if (match.localMode === 'computer' || match.players.some(player => player.kind === 'computer')) return 'computer';
  return 'multiplayer';
}

export function isSinglePlayerMatch(match: Match): boolean { return matchKind(match) !== 'multiplayer'; }

export function displayedTurnSeats(
  match: Match | null, game: Game | null, painted: {move:number; seats:number[] | null} | null,
) {
  if (!match || !painted || match.awaitingHandoff) return match?.turn_of_player_indices;
  // Ready remounts a private board. The last painted scene still belongs to
  // the outgoing seat until the new renderer delivers its first frame.
  if (match.localMode === 'pass' && painted.move !== match.move_count &&
      requiresPassAndPlayHandoff(game ?? undefined)) return match.turn_of_player_indices;
  // In particular, keep the label in sync with animated computer replies.
  return painted.seats;
}

export function supportsRematch(match: Match): boolean {
  return !match.club_match && !match.tournament_id;
}

export function hasPlatformResignation(match: Match): boolean {
  return Boolean(match.tournament_id || (match.club_match && match.players.length === 2));
}

export function waitingForRandomOpponents(match: Match, turns = match.turn_of_player_indices): boolean {
  return match.status === 'ongoing' && (Boolean(match.matchmaking_paused)
    || match.players.some(player => player.vacant && turns?.includes(player.player_index)));
}

export function isUnmatchedRandomOpening(match: Match): boolean {
  return match.status === 'ongoing' && Boolean(match.random_opponent)
    && match.players.some(player => player.vacant)
    && match.players.filter(player => player.kind === 'human' && player.user_id && player.active !== false).length === 1;
}

export function singlePlayerMatches(cloud: Match[], device: Match[]): Match[] {
  const matches = new Map<string, Match>();
  for (const match of [...cloud, ...device]) if (isSinglePlayerMatch(match)) matches.set(match.id, match);
  return [...matches.values()].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id));
}

// Overlapping pages may include different snapshots of the same match.
// A lobby can start and a match can finish without changing the move count.
function preferSnapshot(next: Match, current: Match): boolean {
  if (next.status !== current.status) return next.status === 'over' || current.status === 'waiting_for_players';
  if (next.move_count !== current.move_count) return next.move_count > current.move_count;
  return (next.updated_at ?? '') >= (current.updated_at ?? '');
}

export function multiplayerMatches(cloud: Match[]): Match[] {
  const matches = new Map<string, Match>();
  for (const match of cloud) {
    if (isSinglePlayerMatch(match)) continue;
    const previous = matches.get(match.id);
    if (!previous || preferSnapshot(match, previous)) matches.set(match.id, match);
  }
  return [...matches.values()];
}

export type MatchSection = 'your-turn' | 'opponent-turn' | 'finished' | 'waiting';

export function matchSection(match: Match, identity: string): MatchSection {
  if (match.status === 'over') return 'finished';
  if (match.status === 'waiting_for_players') return 'waiting';
  const yourTurn = !match.matchmaking_paused && match.players.some(player => player.user_id === identity && player.active !== false &&
    match.turn_of_player_indices?.includes(player.player_index));
  return yourTurn ? 'your-turn' : 'opponent-turn';
}

export function matchRow(match: Match, identity: string): MatchRow {
  const kind = matchKind(match);
  return kind === 'multiplayer' ? matchSection(match, identity) : kind;
}
