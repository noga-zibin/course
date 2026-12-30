import type {Game, Match, PortalState} from '../core/types';

interface MatchGameSources {
  matchGames?: Record<string, Game>;
  selectedGame: Game | null;
  games: Game[];
  savedGames: Game[];
  recentGames: Game[];
  popularGames: Game[];
  categoryGames?: PortalState["categoryGames"];
}

/** Record totals span versions and are independent of the current search page. */
export function recordGameNames(sources: MatchGameSources): Map<string, string> {
  const newest = new Map<string, Game>();
  for (const game of [...sources.games, sources.selectedGame, ...sources.savedGames,
    ...sources.recentGames, ...sources.popularGames, ...Object.values(sources.categoryGames ?? {}).flat(),
    ...Object.values(sources.matchGames ?? {})]) {
    if (!game || typeof game.name !== 'string' || !game.name.trim()) continue;
    const previous = newest.get(game.id);
    if (!previous || previous.version < game.version) newest.set(game.id, game);
  }
  return new Map(Array.from(newest, ([id, game]) => [id, game.name] as const));
}

/** A match's downloaded package is independent of catalog search and pages. */
export function matchGameName(match: Pick<Match, 'game_id'> & {game_version?: number; game_name?: string}, sources: MatchGameSources, bundledName = 'Tic-tac-toe'): string | undefined {
  const candidates = [sources.matchGames?.[`${match.game_id}@${match.game_version}`], sources.selectedGame,
    ...sources.games, ...sources.savedGames, ...sources.recentGames, ...sources.popularGames, ...Object.values(sources.categoryGames ?? {}).flat()];
  const named = (game: Game | null | undefined): game is Game => game?.id === match.game_id && typeof game.name === 'string' && !!game.name.trim();
  const exact = candidates.find(game => named(game) && game.version === match.game_version);
  const game = exact || candidates.find(named);
  return game?.name || match.game_name || (match.game_id === 'bundled-tictactoe' ? bundledName : undefined);
}

type HandoffPlayer = {player_index: number; name: string};

/** Keep repeated names unambiguous without renaming anyone in the saved match. */
export function handoffRoster(players: readonly HandoffPlayer[], seatLabel: (index: number) => string): readonly HandoffPlayer[] {
  const keys = players.map(({name}) => name.normalize('NFC').trim().replace(/\s+/g, ' ').toLowerCase());
  if (new Set(keys).size === players.length) return players;
  // Prefix the whole roster so a typed name cannot collide with another
  // player's generated label. The roster order need not be the seat order.
  return players.map(({player_index, name}) => {
    const label = seatLabel(player_index);
    return {player_index, name: name === label ? label : `${label} (${name})`};
  });
}

/** Format only the public notice explicitly provided by the pinned game. */
export function matchHandoffNotice(
  notice: {key: string; values: Record<string, unknown>} | undefined,
  strings: Record<string, string>,
  players: readonly HandoffPlayer[],
): string | undefined {
  if (!notice || typeof notice.key !== 'string' || !Object.hasOwn(strings, notice.key)) return;
  const template = strings[notice.key];
  if (typeof template !== 'string' || !notice.values || typeof notice.values !== 'object') return;
  let complete = true;
  const summary = template.replace(/\{(\w+)\}/g, (_, key: string) => {
    const value = Object.hasOwn(notice.values, key) ? notice.values[key] : undefined;
    const display = (key === 'from' || key === 'to') && typeof value === 'number'
      ? players.find(player => player.player_index === value)?.name : value;
    if (typeof display === 'string' || typeof display === 'number') return String(display);
    complete = false;
    return '';
  });
  return complete ? summary : undefined;
}
