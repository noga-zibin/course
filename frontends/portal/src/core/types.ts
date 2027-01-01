import type {ComputerDifficulty} from "./computer-difficulty";

import type {MatchDisplay} from '../game/matchBoardLayout';
export type JSONValue = null | boolean | number | string | JSONValue[] | { [key: string]: JSONValue };
import type {MatchReaction} from './reactions';
// Backend records evolve independently; named fields below are the shared client contract.
export interface Account { id: string; password: string; display_name: string; picture_url?: string; locale?: string; linked?: any[]; is_verified?: boolean; free_tokens_granted?: number; last_token_grant_day?: string | null; canonical_user_id?: string; deletion_requested_at?: string | null; deletion_scheduled_at?: string | null; deletion_started_at?: string | null; [key: string]: any }
export interface Player { player_index: number; kind: 'human' | 'computer'; user_id: string | null; id: string; active?: boolean; vacant?: boolean; name?: string; rating?: number | null }
export interface Game { id: string; game_code?: string; version: number; name: string; alternative_names?: string[]; hidden_alternative_names?: string[]; category?: string; description: string; allowed_player_counts: number[]; supported_match_kinds?: MatchKind[]; all_state_public?: boolean; public_rules_state?: boolean; pass_and_play_handoff?: boolean; match_display?: MatchDisplay | null; renderer_type?: string; declarative_ui?: any; server_code?: string; game_schemas?: any; interactive_tutorial?: import('../game/tutorial').TutorialData; walkthrough?: { player_count?: number; seed?: number; vary_seed?: boolean; steps: { text?: string | null; move?: Record<string, any> | null }[] } | null; [key: string]: any }
export type MatchKind = 'computer' | 'pass_and_play' | 'multiplayer';
export type ReportedOutcome = {kind: 'win'; winner_indices: number[]} | {kind: 'draw' | 'loss' | 'finished'};
export interface MatchTiming {
  ready_seconds: number;
  turn_seconds: number | null;
  bank_seconds: number | null;
  increment_seconds: number;
  delay_seconds: number;
}
export interface Match { timing?: MatchTiming; ready_by?: string; ready_player_indices?: number[]; id: string; tournament_id?: string; club_match?: boolean; game_id: string; game_version: number; owner_user_id: string; match_kind?: MatchKind; computer_difficulty?: ComputerDifficulty; target_player_count?: number | null; random_opponent?: boolean; community_match?: boolean; community_player_index?: number; matchmaking_paused?: boolean; status: string; state?: any; outcome?: ReportedOutcome | null; players: Player[]; turn_of_player_indices: number[] | null; move_count: number; created_at: string; invite_code?: string | null; cloud_revision?: number; cloud_pending?: boolean; saving_on_device?: boolean; single_player_state?: LocalMatch | null; recent_reactions?: MatchReaction[] | null; [key: string]: any }
export interface LocalMatch extends Match { localMode: 'pass' | 'computer'; logicState: any; practiceSeed: number; moves: any[]; initialState: any; initialTurn: number[] | null; awaitingHandoff?: boolean; local_revision?: number; synced_local_revision?: number; cloud_inflight?: {snapshot: LocalMatch; local_revision: number; expected_revision: number}; dailySeed?: {date: string; ranked: boolean} }
export interface PracticeOptions { computerDifficulty?: ComputerDifficulty; humans?: number; computers?: number; names?: string[]; humanSeat?: number; presentOpening?: boolean; fromGameDetail?: boolean; matchId?: string; practiceSeed?: number; dailySeed?: {date: string; ranked: boolean} }
export interface QueueEntry { requestId: string; body: { move: any; expected_move_count: number }; baseState: any; baseTurn: number[] | null; savedAt?: string }
export interface Conflict { message: string; code?: string; remote?: Match | null }
export interface ChatDraft { id:string; room:string; stamp:number; text:string; attachment?:string; error?:string }
export interface AccountData { chatDrafts?:ChatDraft[]; version: 1; responses: Record<string, any>; responseRecency?: Record<string, number>; cacheClock?: number; queues: Record<string, QueueEntry[]>; creations?: Record<string,{requestId: string; body: any; compatibility_retried?: boolean}>; conflicts: Record<string, Conflict>; local: Record<string, LocalMatch>; archives: any[]; archivedMatches: any[]; selectedId: string | null; imported?: boolean; visitor_claimed_by?: string }
export interface InAppNotification {
  id: string; event: string; title: string; body: string; url: string; created_at: string;
  read_at: string | null; match_id?: string | null; tournament_starts_at?: string | null;
}
export type MatchRow = 'your-turn'|'opponent-turn'|'waiting'|'finished'|'pass_and_play'|'computer';
export type MatchCursors = Partial<Record<MatchRow,string|null>>;
export type MatchRowCounts = Partial<Record<MatchRow,{total:number;nonTournamentTotal:number}>>;
export type ListKind = 'games' | 'myMatches' | 'savedGames';
export type CategoryCarousel = `category-${string}`;
export type GameCarousel = 'recentGames' | 'popularGames' | CategoryCarousel;
export type GameCategory = {id: string; title: string; titles?: Record<string,string>; custom?: boolean; has_games?: boolean};
export type MatchDeletion = {done: number; total: number; deleted: number; failures: number; running: boolean};
export interface PublicAppearance {
  showcased_badges?: string[];
  picture_url?: string;
  frame?: string;
  name_color?: string;
  name_effect?: string;
  background?: string;
}
export interface SavedAddressBook {
  found: (PublicAppearance & {id: string; name: string})[];
  unmatched: {name: string; identifiers: string[]}[];
}
export type AttentionCounts = {matches: number; feedback: number; approvals?: number; chats?: number; calls?: number; streak?: number};
export interface LinkDecision {merge_ticket: string; display_name: string; token_balance: number}
export interface BlockedMatchSave {
  id: string;
  count: number;
  kind: 'single_player' | 'move' | 'lobby';
  reason: string;
  hasConflictWithServer: boolean;
  canOpen: boolean;
  game?: Pick<Match, 'game_id'> & {game_version?: number; game_name?: string};
}
export interface PortalState {
  blockedMatchSaves: BlockedMatchSave[];
  blockedSaves: number;
  syncingSaves: boolean;
  saveSyncIssue: 'retry' | 'storage' | null;
  matchRowCounts?: MatchRowCounts;
  missingMatchWarning?: {id: string; message: string};
  liveUpdates?: boolean;
  personalTournaments?: boolean;
  // Linking a login can replace the session while keeping the same account ID.
  accountGeneration?: number;
  tokenRewards?: readonly {id: number; amount: number}[];
  presentation?: import("./presentation").Presentation; pendingLink?: LinkDecision | null; attentionCounts: AttentionCounts | null; chatDrafts?:ChatDraft[]; savedAddressBook?: SavedAddressBook; supportsSavedContacts?:boolean; analyticsAvailable?:boolean; messengerAvailable?:boolean; personalAgent?:boolean; sendingMoveIds: readonly string[]; retryingMatchIds: readonly string[]; blockedReactionMatchIds: readonly string[]; creatingMatchIds: readonly string[]; deletingMatchIds?: readonly string[]; matchDeletion: MatchDeletion | null; ready: boolean; baseUrl: string; account: Account | null; accounts: Account[]; profile: any; deletionUpdating: boolean; profiles: Record<string, any>; authConfig: any; authConfigReady?: boolean; games: Game[]; popularGames: Game[]; recentGames: Game[]; gameCategories: GameCategory[]; categoryGames: Record<CategoryCarousel, Game[]>; matchCursors?: MatchCursors; myMatches: Match[]; matchGames: Record<string, Game>; savedGames: Game[]; savedGamesReady: boolean; recentGamesReady: boolean; catalogRowsReady: boolean; matchIndexReady: boolean; notificationsReady?: boolean; notifications: InAppNotification[]; notificationCursor: string | null; unreadNotifications: number; notificationPrompt: boolean; notificationTurnUnchanged?: boolean; creationReminder: boolean; notificationPromptReady: boolean; localMatches: LocalMatch[]; selectedMatch: Match | null; matchLinkLoading: boolean; selected: Match | null; selectedGame: Game | null; game: Game | null; selectedGameId: string | null; selectedGameLoading: boolean; history: any; replayIndex: number | null; pending: number; conflicts: Record<string, Conflict>; network: boolean; loading: boolean; statusMessage: string; error: string | null; storageError: string | null; locale: string; query: string; cursors: Partial<Record<ListKind | GameCarousel, string | null>> }
