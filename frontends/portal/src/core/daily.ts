import type {PublicAppearance} from './types';
// Daily missions, streaks and leaderboards: the server's answers and the wording
// chosen from them. Kept free of React so it can be tested directly.

export interface Mission { id: string; target: number; reward: number; progress: number; done: boolean }

/** GET /users/me/daily */
export interface DailyStatus {
  played_game_ids?: string[];
  activity?: string[]; day: string; streak: number; best_streak: number; counted_today: boolean;
  freezes: number; max_freezes: number; freeze_price: number;
  lost_streak: number; revive_until: string | null; revive_price: number;
  missions: Mission[]; token_balance: number; rewards_eligible: boolean;
  weekly_social: { progress: number; target: number; reward: number; paid: boolean };
  bonus: { reward: number; done: boolean; paid: boolean };
}

/** GET /games/{id}/leaderboard */
export interface Leaderboard {
  game_id: string; placement_matches: number;
  entries: (PublicAppearance & { rank: number; display_name: string; picture_url: string; rating: number; matches: number; you: boolean })[];
  you: { rank: number | null; rating: number | null; matches: number } | null;
}

/** GET /leaderboards/weekly. [friends] and [you] are null for visitors. */
export interface WeeklyRow extends PublicAppearance { rank: number; display_name: string; picture_url: string; points: number; you: boolean }
export interface WeeklyBoard {
  week_start: string; everyone: WeeklyRow[]; friends: WeeklyRow[] | null;
  you: { rank: number | null; points: number } | null;
}

type Format = (source: string, params?: Record<string, any>) => string;

export function missionLabel(mission: Pick<Mission, 'id' | 'target'>, format: Format): string {
  if (mission.id === 'moves') return format('Make {count} moves', {count: mission.target});
  if (mission.id === 'games') return format('Play {count} different games', {count: mission.target});
  if (mission.id === 'computer_finish') return format('Finish a match against the computer');
  if (mission.id === 'challenge_finish') return format('Finish today’s Daily Challenge');
  if (mission.id === 'computer_win') return format('Beat the computer');
  if (mission.id === 'people_finish') return format('Finish a multiplayer match');
  if (mission.id === 'people_win') return format('Win a multiplayer match');
  return mission.id;
}

export function streakStatusLabel(daily: DailyStatus, format: Format): string {
  if (daily.counted_today) return format('Streak saved for today.');
  if (daily.missions.some(mission => mission.done)) return format('Make a move today to keep your streak.');
  return format('Complete any one mission to keep your streak.');
}

/** The line for the extra reward for finishing every mission. */
export function bonusLabel(daily: Pick<DailyStatus, 'bonus' | 'rewards_eligible'>, format: Format): string {
  if (daily.bonus.paid) return daily.bonus.done
    ? format('All missions done! Bonus +{count} earned.', {count: daily.bonus.reward})
    : format('Claimed');
  if (daily.bonus.done) return format('All missions done!');
  return daily.rewards_eligible ? format('Finish every mission for a +{count} token bonus.', {count: daily.bonus.reward})
    : format('Finish every mission to complete the day.');
}

/** Whether the account can pay [price], and may buy at all. */
export function canBuyFreeze(daily: DailyStatus): boolean {
  return daily.freezes < daily.max_freezes && daily.token_balance >= daily.freeze_price;
}

export function canRevive(daily: DailyStatus): boolean {
  return daily.lost_streak > 0 && daily.token_balance >= daily.revive_price;
}

export function reviveLabel(daily: Pick<DailyStatus, 'streak' | 'lost_streak'>, format: Format): string {
  if (daily.streak > 0) {
    return format('Add your previous {count}-day streak to reach {total} days.', {
      count: daily.lost_streak, total: daily.streak + daily.lost_streak,
    });
  }
  return format('You lost your {count}-day streak.', {count: daily.lost_streak});
}

/** Local-storage key holding the server day the welcome-back popup last showed. */
export const WELCOME_BACK_SHOWN_KEY = 'welcome-back-shown-day';

/** Whether the welcome-back popup may show for this daily answer.
 * Guests have no linked accounts, so no streak to welcome back; a signed-in
 * player with neither a streak nor a lost streak has nothing to come back to.
 * [shownDay] is the server day the popup last showed, or null. */
export function shouldShowWelcomeBack(
  daily: Pick<DailyStatus, 'day' | 'streak' | 'lost_streak' | 'rewards_eligible'>, shownDay: string | null,
): boolean {
  if (!daily.rewards_eligible) return false;
  if (daily.streak <= 0 && daily.lost_streak <= 0) return false;
  return shownDay !== daily.day;
}

/** The line about where the player stands, or null for visitors. */
export function standing(board: Leaderboard, format: Format): string | null {
  if (!board.you) return null;
  if (board.you.rank) return format('You are ranked #{rank}.', {rank: board.you.rank});
  const left = board.placement_matches - board.you.matches;
  return left > 0 ? format('Play {count} more rated matches to be ranked.', {count: left}) : null;
}
