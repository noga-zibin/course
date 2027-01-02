import {validAuthConfig, type PassTierState, type RecordData} from './feature-bundle';
import {COMPUTER_MOVE_BUDGET_MS, type ComputerDifficulty} from './computer-difficulty';
import {playModeVisible, presentation} from './presentation';
import {readTurnFeedback, turnFeedbackText, type TurnFeedback} from '../game/matchBoardLayout';
import {reducerHistory, type PresentationSnapshot} from '../game/presentationHistory';
import {localFeedbackInput, permitsProjectionFeedback, readLocalProjectionFeedback, type LocalFeedbackInput} from '../game/localProjectionFeedback';
import {requiresPassAndPlayHandoff, usesPublicRulesState} from './public-game-state';
import {isAccountUser, matchPlayerLabel, onlinePlayerIndex} from './player-label';
import {AccountScopeChangedError,visibleErrorMessage} from './account-scope';
import {deviceTurn} from './device-turns';
import {resolveRulesOutcome} from './results';
import {InvalidLocalMoveError} from '../game/invalidLocalMove';
import {playerLink} from './links';
import type {CountryCode} from './phone-login';
import {loadPhoneLogin} from '../platform/portalSiteLoader';
import {waitForWebStartupPaint} from '../platform/startup-paint';
import {clientPlatform} from '../platform/client-platform';
import {bulkTargets, deleteMatchesBulk, type BulkTarget} from '../ui/match-bulk-delete';
import {matchKind,matchRow,matchSection,waitingForRandomOpponents} from '../ui/match-kind';
import type {InviteShareChannel} from './invite-sharing';
import {withoutPersonalReferral} from './account-data';
import { useSyncExternalStore } from 'react';
import { PortalApi, ApiError, ApiTimeoutError, GameplayBusyError, InactiveSignInError, InvitationStateConflict, OfflineReadError } from './api';
import type {RequestPriority} from './request-pacing';
import {REACTION_COOLDOWN_MS} from './reactions';
import {diagnosticPath,recordDiagnosticEvent,setDiagnosticScope} from './diagnostics';
import { AccountRepository, emptyAccountData, equal, requestId } from './repository';
import {protectedResponsePaths, matchRetentionPriority} from './cache-policy';
import {gameSearchWords,gameSuggestionMatches,gameSuggestions} from './game-search';
import {isValidDownloadedGame, presentationHistoryPath} from './offline-match-data';
import {isQuotaError,utf8Size} from '../platform/recoverable-cache';
import {reportCacheFailure} from '../platform/cache-diagnostics';
import {deliverChatDrafts,forgetChatFile,saveChatFile} from './chat-outbox';
import { syncAccount } from './sync';
import {RetryableSyncCompatibilityError} from './sync-compatibility';
import {DELETED_MATCH, deletedMatch, hiddenMatchIds, hydrateSinglePlayer, localRevision, needsCloudSave, removedSavedMatch, savedMatchBranch, singlePlayerKind} from './single-player';
import {chatReceipt,handsTurnToOpponent, pendingNotifications} from './notifications';
import {cachedMatchIds, cachedMatchId, legacyClubSave, newerMatch, reconcileMatchCache, removeCachedMatches, retireSavedMatch} from './match-cache';
import * as storage from '../platform/storage';
import { backUpLogin, forgetLogin } from '../platform/browser-session';
import { loadAccounts, saveAccounts, loadSavedLogin, saveCurrentAccount } from '../platform/credentials';
import { isOnline, watchConnectivity } from '../platform/connectivity';
import { refreshInterface, configureI18n, setLocale, getLocale, getDirection, gameTexts, localizeGame, subscribeI18n, t, copyText } from '../platform/i18n';
import bundledV1 from './bundled-tictactoe.json';
import bundledUpdate from './bundled-tictactoe-outcome.json';
import bundledPublic from './bundled-tictactoe-public.json';
import bundledDifficulty from './bundled-tictactoe-difficulty.json';
import { browserLogin } from '../platform/browser-login';
import { rememberUrlAttribution, newAccountAttribution, appLoginAttribution, forgetMatchAttribution, purgePersonalAttribution,type MatchAttribution } from './attribution';
import {beginAdVisit, recordWebsiteVisit, webPlacement, websiteSource} from './web-acquisition';
import type {PhoneContact} from '../platform/contact-book';
import type { Account, AccountData, JSONValue, BlockedMatchSave, CategoryCarousel, Game, GameCarousel, GameCategory, Match, LocalMatch, MatchRow, MatchCursors, MatchRowCounts, ListKind, PortalState, PracticeOptions } from './types';
export * from './types';

type Achievement = Pick<PassTierState, 'id' | 'category'>;
type AchievementRecord = Pick<RecordData, 'user_id' | 'played_games' | 'badges'>;
type MatchMission = 'moves' | 'games' | 'computer_finish' | 'people_finish';
type MatchRowPage = {items:Match[];next_cursor:string|null;total?:number;non_tournament_total?:number};
function matchRowCounts(rows:Record<string,MatchRowPage>):MatchRowCounts {
  return Object.fromEntries(Object.entries(rows).flatMap(([section,{total,non_tournament_total}])=>
    typeof total==='number' && Number.isSafeInteger(total) && total>=0 &&
    typeof non_tournament_total==='number' && Number.isSafeInteger(non_tournament_total) &&
    non_tournament_total>=0 && non_tournament_total<=total ? [[section,{total,nonTournamentTotal:non_tournament_total}] as const] : []));
}
export { t } from '../platform/i18n';

const queuedMoveMessage = 'Action saved on this device. It will sync after reconnecting.';
const queuedBusyMoveMessage = 'The server is busy. Your move is saved and will retry automatically.';
const initial = (): PortalState => ({ tokenRewards: [], pendingLink: null, attentionCounts: null, chatDrafts:[], savedAddressBook: undefined, sendingMoveIds: [], retryingMatchIds: [], blockedReactionMatchIds: [], creatingMatchIds: [], deletingMatchIds: [], matchDeletion: null, ready: false, baseUrl: '', account: null, accounts: [], profile: null, deletionUpdating: false, profiles: {}, authConfig: {}, games: [], popularGames: [], recentGames: [], gameCategories: [], categoryGames: {}, myMatches: [], matchGames: {}, savedGames: [], savedGamesReady: false, recentGamesReady: false, catalogRowsReady: false, matchIndexReady: false, matchCursors:undefined, notificationsReady: false, notifications: [], notificationCursor: null, unreadNotifications: 0, notificationPrompt: false, creationReminder: false, notificationPromptReady: false, localMatches: [], selectedMatch: null, matchLinkLoading: false, selected: null, selectedGame: null, game: null, selectedGameId: null, selectedGameLoading: false, history: null, replayIndex: null, pending: 0, blockedSaves: 0, blockedMatchSaves: [], syncingSaves: false, saveSyncIssue: null, conflicts: {}, network: isOnline(), loading: false, statusMessage: '', error: null, storageError: null, locale: 'en', query: '', cursors: {} });
const listPaths: Record<ListKind, string> = { games: '/games', myMatches: '/matches', savedGames: '/users/me/saved-games' };
type ListFormat = 'paged' | 'array';
function rulesPosition(result:any,players:Match['players']){
  const ids=players.map(player=>player.id);
  if(!result || !Object.hasOwn(result,'state') || !(result.turn===null || Array.isArray(result.turn) &&
     result.turn.length && new Set(result.turn).size===result.turn.length && result.turn.every((id:string)=>ids.includes(id))))
    throw new Error('Local game returned an invalid state or turn');
  return {
    outcome:resolveRulesOutcome(result.outcome,result.turn,players),
    turn_of_player_indices:result.turn===null?null:result.turn.map((id:string)=>ids.indexOf(id)),
    status:result.turn===null?'over':'ongoing',end_reason:result.turn===null?'finished':null,
  };
}
function moveLabel(move:unknown):string {
  if(Array.isArray(move))return move.map(moveLabel).join(', ');
  if(move && typeof move==='object')return Object.entries(move).map(([field,value])=>
    ['type','action','kind'].includes(field)?moveLabel(value):field.replaceAll('_',' ')+' '+moveLabel(value)).join(' · ');
  return String(move).replaceAll('_',' ');
}
function sameTurn(previous: Match | null, current: Match | null | undefined) {
  return previous?.status === 'ongoing' && current?.status === 'ongoing'
    && previous.id === current.id && previous.move_count === current.move_count
    && Boolean(previous.matchmaking_paused) === Boolean(current.matchmaking_paused)
    && equal(previous.turn_of_player_indices, current.turn_of_player_indices);
}
const validList = (value: any, format: ListFormat) => {
  const items = format === 'paged' ? value?.items : value;
  return Array.isArray(items) && items.every(item => typeof item?.id === 'string');
};
class InvalidListResponse extends Error {
  constructor() { super(copyText('Could not load this list. Try again.')); }
}
const legacyCarouselPaths = {
  popularGames: '/games/popular',
  recentGames: '/users/me/recent-games',
};
const categoryManifestPath = '/v2/games/carousels';
const discoveryRetryDelays = [250, 500];
const isTransientCatalogError = (error: unknown) =>
  (error instanceof ApiError && error.status === 504) ||
  (error instanceof TypeError && !(error instanceof OfflineReadError) && isOnline());
export const CAROUSEL_PAGE_SIZE = 10;
export const categoryKey = (id: string): CategoryCarousel => `category-${id}`;
const isCategory = (kind: GameCarousel): kind is CategoryCarousel => kind.startsWith('category-');
const carouselPath = (kind: GameCarousel) => isCategory(kind)
  ? `/games/carousels/${encodeURIComponent(kind.slice('category-'.length))}`
  : legacyCarouselPaths[kind];
const unique = <T extends { id?: string; token?: string }>(values: T[]): T[] => [...new Map(values.map(v => [v.id || v.token, v])).values()];
const savedList = <T>(value: unknown): T[] => Array.isArray(value) ? value : [];
function retainedBlockedSaveBoard(data: AccountData, id: string): Match | undefined {
  const conflict = data.conflicts[id];
  if (!conflict) return;
  // Prefer the board with the player's pending work over the server copy.
  return data.local[id] ?? data.responses[`/matches/${encodeURIComponent(id)}`] ?? conflict.remote ?? undefined;
}
const savedGameSummary = (game: Game): Game => localizeGame({
  id: game.id, version: game.version, name: game.name, description: game.description,
  allowed_player_counts: game.allowed_player_counts ?? [], alternative_names: game.alternative_names ?? [],
  hidden_alternative_names: game.hidden_alternative_names ?? [], category: game.category,
  cover_url: game.cover_url, renderer_type: game.renderer_type, translations: game.translations,
  _sourceText: game._sourceText,
});
function cachedCarousels(responses: AccountData['responses'], signedIn: boolean) {
  const gameCategories = savedList<GameCategory>(responses[categoryManifestPath]);
  return {
    gameCategories,
    categoryGames: Object.fromEntries(gameCategories.map(row => {
      const key = categoryKey(row.id);
      return [key, savedList<Game>(responses[carouselPath(key)]).map(localizeGame)];
    })),
    popularGames: savedList<Game>(responses[carouselPath('popularGames')]).map(localizeGame),
    recentGames: signedIn ? savedList<Game>(responses[carouselPath('recentGames')]).map(localizeGame) : [],
  };
}
const localHumanSeat = (match: Match) => match.players.find(player => player.kind === 'human' && player.active !== false)?.player_index ?? 0;
const bundledV2 = { ...bundledV1, version: bundledUpdate.version, server_code: bundledV1.server_code + bundledUpdate.server_code_suffix };
const bundledV3 = { ...bundledV1, ...bundledPublic, game_schemas: {...bundledV1.game_schemas, view: bundledV1.game_schemas.state} };
const bundled = {...bundledV3, version: bundledDifficulty.version, public_rules_state: true,
  server_code: bundledV3.server_code + bundledDifficulty.server_code_suffix};
const bundledPackages = [bundledV1, bundledV2, bundledV3, bundled];
const bundledPackage = (id: string, version: number) => bundledPackages.find(game => game.id === id && game.version === version);
const LOCAL_COMPUTER_MOVE_LIMIT = 200;
class RemovedSavedMatchError extends Error {
  constructor(){super(copyText('This saved copy was removed from this device.'));}
}

export class MatchNoLongerExistsError extends Error {
  constructor(){super(copyText('This match no longer exists, so it was removed from your list.'));}
}

// Only a server 404 proves a match is gone. Network and server failures say
// nothing about the match, so callers must keep the local entry for those.
function isMatchNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

type PracticeMoveOptions = {
  waitForSave?: boolean;
  beforeHandoff?: import('../game/types').HandoffPresentation;
};
type LocalTurnFeedbackReceipt = {
  matchId: string; gameId: string; gameVersion: number; moveCount: number; revision: number;
  actor: number; actorId: string; nextSeat: number; nextPlayerId: string;
  selection: number; generation: number; feedback: TurnFeedback;
};

type PackageFreshness = {required:boolean; fallback?:{error:unknown}};

const LOCAL_PROJECTION_FEEDBACK_DEADLINE_MS = 300;

export class PortalStore {
  constructor(private rulesExecutor: (game: { server_code: string; game_schemas?: unknown }, name: string, args: unknown[], ctx: unknown, seed: number | string, now: number, timeoutMs?: number) => Promise<any> = async (...args) => (await import('../game/runtime')).executeGame(...args), private loginBrowser: (baseUrl: string, attribution?: MatchAttribution) => Promise<any> = browserLogin, private writeCurrentAccount: (id: string, base?: string) => Promise<void> = saveCurrentAccount,
    private projectionFeedbackExecutor: (code: string, input: LocalFeedbackInput) => Promise<unknown> = async (...args) => (await import('../game/runtime')).runLocalProjectionFeedback(...args),
    private hintLabelExecutor: typeof import('../game/runtime').hintLabel = async (...args) => (await import('../game/runtime')).hintLabel(...args)) {}
  private state = initial();
  private listeners = new Set<() => void>();
  private data = emptyAccountData();
  private generation = 0;
  private profileRevision = 0;
  private profilePoll = 0;
  private acceptedProfilePoll = 0;
  private rewardId = 0;
  private enqueueReward(accountId: string, amount: number) {
    if (this.state.account?.id !== accountId || !Number.isSafeInteger(amount) || amount <= 0) return;
    this.patch({tokenRewards: [...(this.state.tokenRewards ?? []), {id: ++this.rewardId, amount}]});
  }
  private creditTotals = new Map<string, number>();
  // The same credit can arrive in a move response, a later profile poll or
  // both. A monotonic total also catches prizes that arrive while away, even
  // if the player spent some tokens before this device came back online.
  private observeCredits(accountId: string, amount: number, total?: number, owner = this.turnIdentity()) {
    if (accountId !== this.state.account?.id) return;
    if (typeof total !== 'number' || !Number.isSafeInteger(total) || total < amount) {
      this.enqueueReward(accountId, amount);
      return;
    }
    const key = 'buildplay.token-credits:' + JSON.stringify([this.state.baseUrl, owner]);
    if ((this.creditTotals.get(key) ?? -1) >= total) return;
    const generation = this.generation;
    void storage.exclusive(key, async () => {
      const saved = await storage.getItem(key).catch(() => null);
      if (generation !== this.generation) return;
      const previous = Math.max(this.creditTotals.get(key) ?? -1,
        saved !== null && Number.isSafeInteger(Number(saved)) ? Number(saved) : -1);
      if (previous >= total) {
        this.creditTotals.set(key, previous);
        return;
      }
      this.creditTotals.set(key, total);
      // First observation establishes a baseline. Keep the current action
      // separate from earlier earnings so its exact amount stays visible.
      const unseen = previous < 0 ? amount : total - previous;
      if (unseen > amount) this.enqueueReward(accountId, unseen - amount);
      this.enqueueReward(accountId, Math.min(unseen, amount));
      await storage.setItem(key, String(total)).catch(() => {});
    }).catch(() => {
      if (generation === this.generation) this.enqueueReward(accountId, amount);
    });
  }
  private matchIndexRevision = 0;
  private randomOpponentRequest?: {scope: string; id: string};
  private selection = 0;
  private localTurnFeedback: LocalTurnFeedbackReceipt | null = null;
  private replaySelection = 0;
  private localOnly = false;
  private accountSelectionWrites: Promise<void> = Promise.resolve();
  private paginated = false;
  private messengerDelta = false;
  private matchRows = false;
  private rowRequests = new Map<string, Promise<void>>();
  private membershipQueue:Promise<unknown> = Promise.resolve();
  private serializeMembership<T>(read:()=>Promise<T>):Promise<T>{
    const guard=this.capture();
    const result=this.membershipQueue.then(()=>{guard();return read();});
    this.membershipQueue=result.catch(()=>{});
    return result;
  }
  private addressBookRevision = 0;
  private paginatedCarousels = false;
  private categoryCarousels = false;
  private refreshPresentation?: () => Promise<void>;
  private presentationAfter = 0;
  private carouselCapabilitiesKnown = false;
  private categoryRefresh: {generation: number; after: number} | undefined;
  private carouselRequests = new Map<string, {cursor: string | null; load: Promise<void>}>();
  private visibleCarousels = new Set<GameCarousel>();
  private carouselRefresh = new Map<GameCarousel, {generation: number; after: number}>();
  private expandedCarouselGeneration: Partial<Record<GameCarousel, number>> = {};
  private refreshPromise: Promise<void> | null = null;
  private pendingPackages = new Map<string,{promise:Promise<Game>; priority:{foreground:boolean}; freshness:PackageFreshness}>();
  private preparedPackage?: {generation:number; owner:string; game:Game; online:boolean};
  private offlineDownloadPromise: Promise<void> | null = null;
  private matchIndexSync: Promise<void> | null = null;
  private offlineDownloadScope = '';
  private offlineDownloadAfter = 0;
  private syncPromise: Promise<void> | null = null;
  private pendingSaveAttempt?: {current: () => boolean; promise: Promise<void>; retryAfter: number};
  private attentionRequest = 0;
  private notificationPromise: Promise<void> | null = null;
  private deliveredChatNotifications=new Set<string>();
  private dismissedNotificationIds = new Set<string>();
  private dailyLoginPromise: {key:string; promise:Promise<void>} | null = null;
  private dailyLoginDays = new Map<string,string>();
  private dailyLoginRetryAfter = new Map<string,number>();
  private notificationPromptClaim: Promise<void> | null = null;
  private offeredNotificationPrompt = new Set<string>();
  private bootstrapPromise: Promise<void> | null = null;
  private stopConnectivity?: () => void;
  private observations = new Map<string, PresentationSnapshot[]>();
  private selectedInvite: {matchId: string; token: string} | null = null;
  private requestedLink:{kind:'match'|'invite'|'game';id:string;fromLink?:boolean}|null=null;
  private inviteMatchIds=new Map<string,string>();
  private inviteAcceptance:{key:string;selection:number;response:Promise<Match>;pending:Promise<Match|null>}|null=null;
  private retryAfter = 0;
  private syncCompatibilityRetryAfter = 0;
  private api = new PortalApi('', getLocale, fetch, id => this.watchGameplayRetry(id));
  private repository = new AccountRepository();
  private turnCheckpoint?:Promise<void>;
  private get turnSaveError(){return copyText('Move is in memory. Device storage could not save it yet. Keep the app open while it retries.');}
  private volatileResponses = new Map<string,Map<string,any>>();
  private sendingMoves = new Map<string, symbol>();
  private retryingMatches = new Map<symbol, string>();
  private moveRetry?: {generation: number; timer: ReturnType<typeof setTimeout>; at: number};
  private deletingMatches = new Map<string, Promise<void>>();
  private unknownOnlineMoves = new Map<string,{moveCount:number;message:string}>();
  getSnapshot = () => this.state;
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; };
  private patch(update: Partial<PortalState>) {
    // Pre-split downloads can survive offline launches and an unchanged sync cursor.
    if (this.state.account?.account_type !== 'club' && update.myMatches?.some(match => match.club_match)) {
      update.myMatches = update.myMatches.filter(match => !match.club_match);
    }
    if (Object.hasOwn(update, 'selectedMatch')) {
      update.selected = update.selectedMatch;
      // A lobby can change rules without changing its match ID. A cache
      // refresh can expose the new board before its package finishes loading.
      const match = update.selectedMatch;
      if (match && match.id === this.state.selectedMatch?.id && match.game_version !== this.state.selectedMatch.game_version) {
        this.observations.delete(match.id);
        if (!Object.hasOwn(update, 'game') && this.state.game?.version !== match.game_version) update.game = null;
      }
      // A lost reply may be reconciled by a background refresh, with no new
      // user action to clear the notice. Never clear an unrelated failure.
      if ((this.state.error === queuedMoveMessage || this.state.error === copyText(queuedBusyMoveMessage)) &&
          !Object.hasOwn(update, 'error') &&
          (update.selectedMatch?.id !== this.state.selectedMatch?.id || !update.selectedMatch?.pending || update.selectedMatch.conflict)) {
        update.error = null;
      }
      // Keep an unclaimed reminder queued until the player leaves the board.
      if (this.state.notificationTurnUnchanged && update.selectedMatch && !sameTurn(this.state.selectedMatch, update.selectedMatch)) {
        update.notificationTurnUnchanged = undefined;
      }
      // Publishing cached data also projects null onto an already closed board.
      // That is not a turn change and must not dismiss the off-board reminder.
      if (this.state.notificationPromptReady && !this.state.creationReminder &&
          (this.state.selectedMatch || update.selectedMatch) && !sameTurn(this.state.selectedMatch, update.selectedMatch)) {
        update.notificationPrompt = false;
        update.notificationPromptReady = false;
      }
    }
    if (Object.hasOwn(update, 'game')) update.selectedGame = update.game;
    this.state = { ...this.state, ...update };
    setDiagnosticScope(JSON.stringify([this.state.baseUrl, this.identity()]));
    this.listeners.forEach(fn => fn());
  }
  private localize() { this.patch({ locale: getLocale(), matchGames:this.downloadedGameNames(),
    categoryGames: Object.fromEntries(Object.entries(this.state.categoryGames).map(([key, games]) => [key, games.map(localizeGame)])), games: this.state.games.map(localizeGame), savedGames: this.state.savedGames.map(localizeGame), popularGames: this.state.popularGames.map(localizeGame), recentGames: this.state.recentGames.map(localizeGame), game: this.state.game ? localizeGame(this.state.game) : null }); }
  private identity() { return this.state.account?.id || 'visitor'; }
  private turnIdentity() { return this.state.profile?.id || this.state.account?.canonical_user_id || this.identity(); }
  private downloadedGameNames(): Record<string, Game> {
    const names = {...this.data.responses['/portal/match-games']};
    for (const [path, game] of Object.entries(this.data.responses)) {
      if (/^\/games\/[^/]+\/versions\/\d+$/.test(path) && game?.id && game?.name) names[`${game.id}@${game.version}`] = game;
    }
    for (const game of bundledPackages) names[`${game.id}@${game.version}`] = game;
    return Object.fromEntries(Object.entries(names).filter(([,game]) => game && typeof (game as Game).name === 'string').map(([key,game]) => [key,localizeGame(game as Game)]));
  }
  private async rememberMatchGame(game: Game) {
    if (!game?.id || !game.name || !Number.isSafeInteger(game.version)) return;
    const translations = Object.fromEntries(Object.entries(game.translations || {}).map(([locale, value]: [string, any]) =>
      [locale,Object.fromEntries(['name','display_name'].filter(key => typeof value?.[key] === 'string').map(key => [key,value[key]]))]));
    const metadata = {id:game.id,...(game.game_code ? {game_code:game.game_code} : {}),
      version:game.version,name:game._sourceText?.name || game.name,description:'',allowed_player_counts:game.allowed_player_counts || [],translations};
    const key = `${game.id}@${game.version}`, names = this.data.responses['/portal/match-games'] || {};
    if (!equal(names[key],metadata)) await this.cache('/portal/match-games',{...names,[key]:metadata});
    this.patch({matchGames:this.downloadedGameNames()});
  }
  private capture() { const epoch = this.generation, account = this.identity(), base = this.state.baseUrl; return () => { if (epoch !== this.generation || account !== this.identity() || base !== this.state.baseUrl) throw new AccountScopeChangedError(); }; }
  private async perform<T>(run: () => Promise<T>, loading = true, errorDisplay: 'global' | 'inline' = 'global'): Promise<T> {
    // Bootstrap adopts its origin and initial account within this operation.
    // Explicit account transitions advance generation and own the new UI state.
    const epoch=this.generation;
    const guard=()=>{if(epoch!==this.generation)throw new AccountScopeChangedError();};
    if (loading) this.patch({ loading: true }); this.patch({ error: null });
    try { return await run(); }
    catch (error) {
      guard();
      // The board already shows the rules rejection next to the attempted move.
      // Still reject the action so the renderer re-enables the player's controls.
      const message=visibleErrorMessage(error);
      if(errorDisplay==='global' && message!==null && !(error instanceof InactiveSignInError) && !(error instanceof InvalidLocalMoveError) && !(error instanceof MatchNoLongerExistsError)){
        this.patch({error:message});
      }
      throw error;
    }
    finally { if (loading) { try { guard(); this.patch({ loading: false }); } catch { /* The new account owns its loading state. */ } } }
  }
  private watchGameplayRetry(id: string) {
    const selected = this.state.selectedMatch?.id;
    const opening = this.requestedLink?.kind === 'match' ? this.requestedLink.id : undefined;
    if (![selected,opening].some(matchId => matchId && encodeURIComponent(matchId) === id)) return;
    const generation = this.generation;
    const token = Symbol();
    return (active: boolean) => {
      if (generation !== this.generation) return;
      if (active) this.retryingMatches.set(token,id);
      else this.retryingMatches.delete(token);
      this.patch({retryingMatchIds: [...new Set(this.retryingMatches.values())]});
    };
  }
  private startSendingMove(id: string) {
    const token = Symbol();
    this.sendingMoves.set(id, token);
    this.patch({sendingMoveIds: [...this.sendingMoves.keys()]});
    return () => {
      if (this.sendingMoves.get(id) !== token) return;
      this.sendingMoves.delete(id);
      this.patch({sendingMoveIds: [...this.sendingMoves.keys()]});
    };
  }
  private requireNoSendingMove(id: string) {
    if (this.sendingMoves.has(id)) throw new Error(copyText('Sending move…'));
  }
  private awaitingLocalHandoff(match: LocalMatch | undefined, data = this.data): boolean {
    if (!match?.awaitingHandoff) return false;
    const game = bundledPackage(match.game_id, match.game_version) ??
      this.exactPackage(match.game_id, match.game_version, data);
    return requiresPassAndPlayHandoff(game);
  }
  private decorate(match: Match | null): Match | null {
    if (!match) return null;
    const local = this.data.local[match.id];
    const cloud: Match | undefined = local ? this.data.responses[`/matches/${encodeURIComponent(match.id)}`] : undefined;
    const cloudPlayers = cloud?.players;
    const players = local && Array.isArray(cloudPlayers) ? local.players.map(player => {
      if (!player.user_id) return player;
      const rating = cloudPlayers.find(seat => seat.user_id === player.user_id)?.rating;
      return rating == null ? player : {...player, rating};
    }) : (local || match).players;
    return {...match, ...(local || {}), players, ...(local ? {...(cloud?.invite_code ? {invite_code:cloud.invite_code} : {}), match_kind: singlePlayerKind(local)!, cloud_pending: needsCloudSave(local), saving_on_device:this.repository.deviceTurns(this.identity())?.isSaving(local.id)??false, awaitingHandoff: this.awaitingLocalHandoff(local)} : {cloud_pending:!!this.data.creations?.[match.id]}),
      pending: this.data.queues[match.id]?.length || 0, conflict: this.data.conflicts[match.id] || this.unknownOnlineMoves.get(match.id) || null};
  }
  private publishData(data: AccountData, feedbackCommit?: LocalMatch) {
    const receipt = this.localTurnFeedback;
    const previous = receipt ? (feedbackCommit ?? this.data.local[receipt.matchId]) : undefined;
    data=this.repository.deviceTurns(this.identity())?.display(data)??data;
    this.mergeVolatile(data);
    if (receipt) this.discardReplacedLocalTurnFeedback(data.local[receipt.matchId], previous);
    this.data = data; const selected = this.state.selectedMatch;
    const retired = selected && (removedSavedMatch(data,selected.id) || deletedMatch(data,selected.id)), hidden = hiddenMatchIds(data);
    // Another tab can retire the selected device branch. Do not retain its
    // old board, but preserve any newer navigation to an unrelated match.
    if(retired){this.selectedInvite=null;++this.replaySelection;}
    const next = selected && !retired ? data.local[selected.id] || data.responses[`/matches/${selected.id}`] || selected : null;
    const myMatches = this.state.myMatches.filter(row=>!hidden.has(row.id)).map(row => {
      const board = data.responses[`/matches/${encodeURIComponent(row.id)}`];
      const pending = data.queues[row.id]?.length || data.conflicts[row.id];
      return this.decorate(board && (pending || !newerMatch(row,board)) ? board : row)!;
    });
    // Restore an absent profile, without replacing confirmed edits with older cached data.
    const ownProfile = this.state.account ? data.responses[`/users/${encodeURIComponent(this.state.account.id)}`] : undefined;
    const profiles: Record<string, any> = {};
    for (const [path,value] of Object.entries(data.responses)) {
      if (/^\/users\/[^/?]+$/.test(path) && value?.id) profiles[value.id] = value;
      else if (path.startsWith('/users?ids=') && Array.isArray(value)) for (const profile of value) if (profile?.id) profiles[profile.id] = profile;
    }
    let pending = (data.chatDrafts ?? []).filter(row => !row.error).length;
    const conflicts = {...Object.fromEntries(this.unknownOnlineMoves), ...data.conflicts};
    for (const id of Object.keys(conflicts)) {
      if (legacyClubSave(data, id, this.state.account)) delete conflicts[id];
    }
    const blockedByMatch = new Map<string, number>();
    const countMatchSaves = (id: string, count: number) => {
      pending += count;
      if (count && data.conflicts[id]) {
        blockedByMatch.set(id, (blockedByMatch.get(id) ?? 0) + count);
      }
    };
    for (const [id, queue] of Object.entries(data.queues)) {
      if (!legacyClubSave(data, id, this.state.account)) countMatchSaves(id, queue.length);
    }
    for (const match of Object.values(data.local)) if (needsCloudSave(match)) countMatchSaves(match.id, 1);
    for (const id of Object.keys(data.creations || {})) countMatchSaves(id, 1);
    const blockedMatchSaves: BlockedMatchSave[] = Array.from(blockedByMatch, ([id, count]) => {
      const conflict = data.conflicts[id], creation = data.creations?.[id], local = data.local[id];
      const board = retainedBlockedSaveBoard(data, id);
      const gameId = board?.game_id ?? creation?.body?.game_id;
      const gameVersion = board?.game_version ?? creation?.body?.game_version;
      const game = typeof gameId === 'string' && gameId
        ? {game_id: gameId, game_version: gameVersion, game_name: board?.game_name}
        : undefined;
      return {id, count, kind: local ? 'single_player' : creation ? 'lobby' : 'move', game,
        reason: conflict.message, hasConflictWithServer: !!conflict.remote, canOpen: !!board};
    });
    const blockedSaves = blockedMatchSaves.reduce((total, save) => total + save.count, 0);
    this.patch({chatDrafts:data.chatDrafts??[],matchGames:this.downloadedGameNames(),profiles:{...profiles,...this.state.profiles},
      ...(this.state.storageError===this.turnSaveError&&!this.repository.deviceTurns(this.identity())?.hasPending?{storageError:null}:{}),
      ...(ownProfile && !this.state.profile && !this.state.deletionUpdating ? this.loginProfile(ownProfile, 'cache') : {}), ...(retired ? {history:null,replayIndex:null} : {}), localMatches: Object.values(data.local).map(match => this.decorate(match) as LocalMatch), conflicts, pending, blockedSaves, blockedMatchSaves, ...(!pending ? {saveSyncIssue: null} : {}), selectedMatch: this.decorate(next), myMatches: equal(myMatches,this.state.myMatches) ? this.state.myMatches : myMatches });
  }
  private mergeVolatile(data: AccountData) {
    const pending=this.volatileResponses.get(this.identity());if(!pending)return;
    for (const [path,value] of pending) {
      const matchId=/^\/matches\/([^/]+)$/.exec(path)?.[1],saved=data.responses[path];
      if (matchId && deletedMatch(data,value?.id)) {pending.delete(path);continue;}
      if (matchId&&(data.queues[matchId]?.length||data.conflicts[matchId])) continue;
      if (equal(saved,value)||matchId&&saved&&newerMatch(saved,value)) {
        pending.delete(path);
        continue;
      }
      data.responses[path]=value;
      // A cloud save that could not be written still supplies the current
      // board. Hydration protects any unsent device branch.
      if (matchId && value?.single_player_state && matchId === encodeURIComponent(value.id)) {
        hydrateSinglePlayer(data,value);
      }
    }
  }
  private rememberVolatile(path:string,value:any,persisted:any) {
    const id=this.identity();let pending=this.volatileResponses.get(id);if(!pending){pending=new Map();this.volatileResponses.set(id,pending);}
    pending.delete(path);if(!equal(value,persisted))pending.set(path,value);
    const pinned=protectedResponsePaths(this.data,this.state.selectedGameId?{id:this.state.selectedGameId,version:this.state.game?.version}:undefined);
    let bytes=[...pending.values()].reduce((n,item)=>n+utf8Size(JSON.stringify(item)),0);
    for(const [key,item]of pending){if(pending.size<=64&&bytes<=1000000)break;if(key===path||pinned.has(key))continue;pending.delete(key);delete this.data.responses[key];bytes-=utf8Size(JSON.stringify(item));}
  }
  private async reloadData() { const id = this.identity(); const guard = this.capture(); try { const data = await this.repository.read(id); guard(); this.publishData(data); } catch (error) { guard(); if(isQuotaError(error))reportCacheFailure('read',error);else this.patch({ storageError: `Saved data is unavailable: ${(error as Error).message}. Existing saves were kept.` }); } }
  private async cache(path: string, value: any) {
    const id=this.identity(), guard=this.capture(), matchId=/^\/matches\/([^/]+)$/.exec(path)?.[1], matchPath=!!matchId;
    const preserve=(previous:any,next:any)=>matchPath&&previous&&(this.data.queues[matchId!]?.length||this.data.conflicts[matchId!]||newerMatch(previous,next))?previous:next;
    const previous=this.data.responses[path];
    value=preserve(previous,value);
    this.repository.protectGame(id,this.state.selectedGameId,this.state.game?.version);
    this.repository.prioritizeMatches(id,this.turnIdentity());
    try {
      const saved=await this.repository.cacheData(id,path,value);guard();value=saved.value;
      // A later request can finish while storage is awaiting its lock. Keep a
      // newer RAM-only observation even when the older download persisted.
      const durableBranch=matchId&&(saved.data.queues[matchId]?.length||saved.data.conflicts[matchId]);
      if(!durableBranch)value=preserve(this.data.responses[path],value);
      const persisted=saved.data.responses[path];this.mergeVolatile(saved.data);
      this.data.responses=saved.data.responses;this.data.responseRecency=saved.data.responseRecency;this.data.cacheClock=saved.data.cacheClock;
      const local = (this.repository.deviceTurns(id)?.display(saved.data)??saved.data).local;
      const receipt = this.localTurnFeedback;
      if (receipt) this.discardReplacedLocalTurnFeedback(local[receipt.matchId], this.data.local[receipt.matchId]);
      this.data.local=local;
      if (matchId && this.data.local[matchId]) this.patch({localMatches:Object.values(this.data.local).map(match => this.decorate(match) as LocalMatch)});
      this.rememberVolatile(path,value,persisted);
    } catch(error) {guard();value=preserve(this.data.responses[path],value);this.rememberVolatile(path,value,this.data.responses[path]);reportCacheFailure('download',error);}
    guard();this.data.responses[path]=value;return value;
  }
  private async cached(path: string): Promise<any> {const value=this.data.responses[path],guard=this.capture();await this.repository.touch(this.identity(),path);guard();return this.data.responses[path]??value;}
  private exactPackage(id:string,version:number,data=this.data):Game|undefined {
    const game=data.responses[`/games/${id}/versions/${version}`]||data.responses[`/games/${encodeURIComponent(id)}/versions/${version}`]||bundledPackage(id,version);
    return game?.id===id&&game.version===version?game:undefined;
  }
  async request(method: string, path: string, body?: any,linkOpen?:boolean,timeoutMs?:number,priority:RequestPriority=false): Promise<any> { if (this.localOnly) throw new Error('This test launch runs entirely on this device.'); const guard = this.capture(); try { const result = await this.api.request(method, path, body, this.state.account,undefined,linkOpen,timeoutMs,priority); guard(); return result; } catch (error) { guard(); throw error; } }
  private preserveOwnDeletion(path: string, value: any, revision: number) {
    if (revision === this.profileRevision || !path.startsWith('/users') || !this.state.account) return value;
    const own = this.state.profile, ids = new Set([this.state.account.id, this.state.account.canonical_user_id, own?.id].filter(Boolean));
    if (!own) return value;
    const fields = {deletion_requested_at: own.deletion_requested_at ?? null, deletion_scheduled_at: own.deletion_scheduled_at ?? null, deletion_started_at: own.deletion_started_at ?? null};
    return Array.isArray(value) ? value.map(item => ids.has(item?.id) ? {...item,...fields} : item) : ids.has(value?.id) ? {...value,...fields} : value;
  }
  private async read(path: string, allowCached = true,linkOpen?:boolean, save = true, retryTimeout?:()=>boolean, listFormat?:ListFormat): Promise<any> {
    const guard = this.capture(), ownProfile = !!this.state.account && path === `/users/${encodeURIComponent(this.state.account.id)}`, revision = this.profileRevision;
    const poll = this.profilePoll;
    const matchPath = /^\/matches\/([^/]+)$/.exec(path);
    const matchId = matchPath && decodeURIComponent(matchPath[1]);
    const unknown = matchId ? this.unknownOnlineMoves.get(matchId) : undefined;
    const cachedResponse = () => {
      if (!allowCached || !Object.hasOwn(this.data.responses, path)) return;
      if (!listFormat || validList(this.data.responses[path], listFormat)) return this.cached(path);
    };
    if (this.localOnly) { const cached = cachedResponse(); if (cached) return cached; throw new TypeError('This device launch is offline.'); }
    try {
      if (!isOnline() || Date.now() < this.retryAfter) throw new OfflineReadError('Offline');
      let result;
      try {
        // On a cold web sign-in, profile, push and daily reads can otherwise
        // take several paced sends before the first playable rows even start.
        const firstCatalog = clientPlatform === 'web' && this.state.account && !this.state.selectedGameId &&
          !this.state.matchLinkLoading && !this.state.catalogRowsReady && !this.state.gameCategories.length &&
          !this.state.popularGames.length && (path === categoryManifestPath ||
            path === listPaths.savedGames || path === legacyCarouselPaths.recentGames ||
            /^\/v2\/users\/me\/(?:saved|recent)-games\?limit=\d+$/.test(path));
        result=await this.api.request('GET',path,undefined,this.state.account,undefined,linkOpen,retryTimeout?8000:undefined,
          firstCatalog ? 'catalog' : false);
      } catch(error) {
        guard();
        // Only replay opts in. A timed-out read can be retried within the
        // regular 20-second budget without sending a stale request after a seek.
        if(!(error instanceof ApiTimeoutError)||!retryTimeout?.()||!isOnline())throw error;
        result=await this.api.request('GET',path,undefined,this.state.account,undefined,linkOpen,12000);
      }
      guard();
      if (ownProfile && result?.id) this.observeCredits(this.identity(), 0, result.token_credit_total, result.id);
      if (listFormat && !validList(result, listFormat)) throw new InvalidListResponse();
      if (ownProfile) {
        // A background notification poll can return after a post-purchase
        // refresh. Retire it before it can replace the offline login, too.
        if (poll < this.acceptedProfilePoll || revision !== this.profileRevision) return this.state.profile;
        this.acceptedProfilePoll = poll;
      }
      this.retryAfter = 0;
      const online=isOnline();
      if(this.state.network!==online)this.patch({network:online});
      // An unchanged board may have been read before the move reached the server.
      if (matchId && unknown && this.unknownOnlineMoves.get(matchId) === unknown && result?.id === matchId &&
        (result.move_count > unknown.moveCount || result.status === 'over')) this.unknownOnlineMoves.delete(matchId);
      if (!save) return result;
      let saved = await this.cache(path, this.preserveOwnDeletion(path,result,revision));
      guard();
      if (ownProfile && revision !== this.profileRevision && this.state.profile) return this.state.profile;
      const latest = this.preserveOwnDeletion(path,saved,revision);
      if (!equal(saved,latest)) {saved = await this.cache(path,latest); guard();}
      return saved;
    } catch (error) {
      guard();
      if (listFormat && (error instanceof InvalidListResponse || error instanceof ApiError && error.status >= 200 && error.status < 300)) {
        recordDiagnosticEvent('invalid_list_response', {method: 'GET', path: diagnosticPath(path), format: listFormat});
        const cached = cachedResponse();
        if (cached) return cached;
        throw new InvalidListResponse();
      }
      if ((retryTimeout && !retryTimeout()) || error instanceof GameplayBusyError ||
          (error instanceof ApiError && error.status < 500)) throw error;
      // Startup reads can recover independently. A transport failure on
      // typed search still needs the offline fallback for downloaded titles.
      // Profile polling outlives the startup spinner. One dropped poll must
      // not discard loaded covers or suppress unrelated catalog requests.
      const catalogProfile = ownProfile && !this.state.selectedMatch;
      const isolatedDiscoveryFailure = isTransientCatalogError(error) &&
        (error instanceof ApiError || !/[?&]q=/.test(path)) &&
        (catalogProfile || /^\/(?:auth\/config|(?:v2\/)?(?:users\/me\/(?:saved|recent)-games|games(?:\/(?:popular|suggestions|carousels(?:\/[^/?]+)?))?))(?:\?|$)/.test(path));
      // A live match update can succeed while the optional player names
      // fail. Keep the match usable and let the next refresh retry the names.
      const optionalProfiles = path.startsWith('/users?ids=') && isOnline() && !(error instanceof OfflineReadError);
      if (!isolatedDiscoveryFailure && !optionalProfiles) {
        if (Date.now() >= this.retryAfter) this.retryAfter = Date.now() + 10000;
        this.patch({network: false});
      }
      const cached = cachedResponse();
      if (cached) return cached;
      throw error;
    }
  }
  private readList(path: string, paged: boolean, save = true): Promise<any> {
    return this.read(path, true, undefined, save, undefined, paged ? 'paged' : 'array');
  }
  private async list(kind: ListKind, more = false): Promise<void> {
    const guard = this.capture(); const search = this.state.query; const query = new URLSearchParams(); query.set('limit', '50');
    const matchIndexRevision = this.matchIndexRevision;
    if (more && !this.state.cursors[kind]) return;
    if (kind === 'games' && this.state.query) query.set('q', this.state.query);
    if (more && this.state.cursors[kind]) query.set('cursor', this.state.cursors[kind]!);
    const path = this.paginated ? `/v2${listPaths[kind]}?${query}` : listPaths[kind];
    // Let Favorites render and request its covers while the fresh page is
    // written to the account cache. The cached page still backs offline reads.
    const deferPageCache = kind === 'savedGames' && this.paginated;
    const readPage = () => this.readList(path, this.paginated, !deferPageCache && (kind !== 'myMatches' || this.paginated));
    const result = kind === 'savedGames' && !more ? await this.retryDiscovery(readPage) : await readPage();
    guard();
    if (kind === 'games' && search !== this.state.query) return;
    if (kind === 'myMatches' && matchIndexRevision !== this.matchIndexRevision) return;
    let items = this.paginated ? result.items : result;
    if (!this.paginated && kind === 'games' && this.state.query) items = items.filter((g: Game) => [g.name,g.description,...(g.alternative_names??[])].join(' ').toLowerCase().includes(this.state.query.toLowerCase()));
    const preserveTail = !more && this.paginated && this.state[kind].length > 50;
    if (more || kind === 'myMatches') items = unique([...(this.state[kind] as any[]), ...items]);
    else if (preserveTail) items = unique([...items, ...(this.state[kind] as any[]).slice(50)]);
    if (kind === 'myMatches') items = items.map((m: Match) => this.decorate(m));
    if (kind === 'games' || kind === 'savedGames') items = items.map(localizeGame);
    if (kind === 'myMatches') { const archived = hiddenMatchIds(this.data); items = items.filter((m: Match) => !archived.has(m.id)); }
    this.patch({ [kind]: items, ...(kind === 'savedGames' && {savedGamesReady: true}), cursors: { ...this.state.cursors, [kind]: preserveTail ? this.state.cursors[kind] : result.next_cursor || null } });
    // Each cache write serializes the full account and may trigger quota
    // recovery. Avoid rewriting unchanged Favorites on every refresh.
    if (deferPageCache && !equal(this.data.responses[path], result)) {
      await this.cache(path, result);
      guard();
    }
    if (kind === 'myMatches' && more && this.data.responses['/messenger/match-index']) {
      const checkpoint = this.data.responses['/messenger/match-index'];
      await this.cache('/matches',this.matchSummaries(items));
      await this.cache('/messenger/match-index',{...checkpoint,older:result.next_cursor || null});
    }
    // Stable aliases restore useful lists when the next launch is offline.
    if (!deferPageCache || !equal(this.data.responses[listPaths[kind]], items)) {
      await this.cache(listPaths[kind], kind === 'myMatches' ? this.matchSummaries(items) : items);
    }
  }
  private async retryDiscovery<T>(read: () => Promise<T>): Promise<T> {
    const guard = this.capture();
    for (let attempt = 0; ; attempt++) {
      try {
        return await read();
      } catch (error) {
        if (!isTransientCatalogError(error)) throw error;
        const delay = discoveryRetryDelays[attempt];
        if (delay === undefined) throw error;
        await new Promise(resolve => setTimeout(resolve, delay));
        guard();
      }
    }
  }

  private async loadCatalogCarousels(): Promise<void> {
    if (!this.categoryCarousels) return;
    const generation = this.generation;
    if (this.categoryRefresh?.generation === generation && this.categoryRefresh.after > Date.now()) return;
    const guard = this.capture();
    let rows: GameCategory[];
    try {
      rows = await this.retryDiscovery(() => this.read(categoryManifestPath, true, undefined, false));
    } catch (error) {
      guard();
      if (!isTransientCatalogError(error) || this.state.gameCategories.length) throw error;
      // The catalog already renders Popular games when categories are unavailable.
      await this.loadCarousel('popularGames').catch(() => {});
      guard();
      if (this.state.popularGames.length) return;
      throw error;
    }
    guard();
    if (!Array.isArray(rows)) throw new Error('Invalid game category response');
    const activeRows = new Set(rows.map(row => categoryKey(row.id)));
    const categoryGames = Object.fromEntries(Object.entries(this.state.categoryGames)
      .filter(([key]) => activeRows.has(key as CategoryCarousel)));
    this.patch({gameCategories: rows, categoryGames, catalogRowsReady: true});
    this.categoryRefresh = {generation, after: Date.now() + 60_000};
    if (!equal(rows, this.data.responses[categoryManifestPath])) await this.cache(categoryManifestPath, rows);
  }

  private async refreshCarousel(kind: GameCarousel): Promise<void> {
    if (!this.carouselCapabilitiesKnown || this.localOnly || !this.state.network) return;
    if (kind === 'popularGames' && this.categoryCarousels) return;
    if (kind === 'recentGames' && !this.state.account) return;
    if (isCategory(kind) && !this.state.gameCategories.some(row => categoryKey(row.id) === kind)) return;
    const generation = this.generation;
    const refresh = this.carouselRefresh.get(kind);
    if (refresh?.generation === generation && refresh.after > Date.now()) return;
    await this.loadCarousel(kind);
    if (generation === this.generation) this.carouselRefresh.set(kind, {generation, after: Date.now() + 60_000});
  }

  private loadCarousel(kind: GameCarousel, more = false): Promise<void> {
    if (more && (!this.state.cursors[kind] || !this.state.network)) return Promise.resolve();
    const key = `${this.generation}:${kind}`;
    const cursor = more ? this.state.cursors[kind] ?? null : null;
    const pending = this.carouselRequests.get(key);
    if (pending) {
      if (!more || pending.cursor === cursor) return pending.load;
      const guard = this.capture();
      return pending.load.then(() => {
        guard();
        if (this.state.cursors[kind] === cursor) return this.loadCarousel(kind, true);
      });
    }
    const load = this.readCarousel(kind, more).finally(() => this.carouselRequests.delete(key));
    this.carouselRequests.set(key, {cursor, load});
    return load;
  }

  private async readCarousel(kind: GameCarousel, more: boolean): Promise<void> {
    const guard = this.capture();
    const category = isCategory(kind) ? kind : null;
    const paged = category !== null || this.paginatedCarousels;
    const path = carouselPath(kind);
    const previous = isCategory(kind) ? this.state.categoryGames[kind] ?? [] : this.state[kind];
    let cursor = more ? this.state.cursors[kind] : null;
    let items: Game[];
    if (!paged) {
      items = await this.read(path);
    } else {
      const visited = new Set<string | null | undefined>();
      const existing = new Set(more ? previous.map(game => game.id) : []);
      // A page can contain no visible titles. Follow its cursor until a
      // card can be added or the server signals the end.
      do {
        visited.add(cursor);
        const params = new URLSearchParams({limit: String(this.state.presentation?.carouselPageSize ?? CAROUSEL_PAGE_SIZE)});
        if (cursor) params.set('cursor', cursor);
        const response = await this.read(`/v2${path}?${params}`, false, undefined, false);
        guard();
        items = response.items;
        cursor = visited.has(response.next_cursor) ? null : response.next_cursor;
      } while (cursor && Array.isArray(items) && items.every(game => existing.has(game.id)));
    }
    guard();
    if (!Array.isArray(items)) throw new Error('Invalid game carousel response');
    // Rolling rows can lose cards from any previously loaded page.
    const rolling = this.state.presentation?.rollingRows.some(id=>kind===categoryKey(id));
    const keepTail = !more && paged && !rolling &&
      this.expandedCarouselGeneration[kind] === this.generation;
    const refreshedIds = new Set(items.map(game => game.id));
    const games = (more ? unique([...previous, ...items]) :
      keepTail ? [...items, ...previous.filter(game => !refreshedIds.has(game.id))] : items).map(localizeGame);
    if (more) this.expandedCarouselGeneration[kind] = this.generation;
    const gameLists = category ? {categoryGames: {...this.state.categoryGames, [category]: games}} : {[kind]: games};
    this.patch({...gameLists, cursors: {...this.state.cursors,
      [kind]: keepTail ? this.state.cursors[kind] : cursor ?? null}});
    if (paged) await this.cache(path, games);
  }

  private async suggestGames(query: string): Promise<Game[]> {
    const guard=this.capture();
    const games=[...this.state.recentGames,...this.state.popularGames,...Object.values(this.state.categoryGames).flat(),...this.state.games,...this.state.savedGames];
    if(!gameSearchWords(query).length||this.localOnly)return gameSuggestions(games,query);
    try{
      const params=new URLSearchParams({q:query});
      const remote:Game[]=await this.read(`/games/suggestions?${params}`,false,undefined,false,undefined,'array');
      guard();
      return gameSuggestionMatches(games,query,6,remote.map(localizeGame)).map(({game})=>game);
    }catch(error){
      guard();
      if (!(error instanceof ApiError && (error.status === 404 || error.status === 504)) &&
        (error instanceof ApiError && error.status < 500 || this.state.network)) throw error;
      return gameSuggestions(games,query);
    }
  }
  private matchSummaries(matches: Match[]) {
    return matches.map(({state: _state, single_player_state: _snapshot, pending: _pending, conflict: _conflict, ...summary}) => summary);
  }
  private async saveMatchIndex(matches: Match[]) {
    const hidden = hiddenMatchIds(this.data);
    const combined = new Map<string,Match>();
    // A match disappearing from a server page must not hide a pending action.
    for (const id of new Set([...Object.keys(this.data.queues),...Object.keys(this.data.creations || {}),...Object.keys(this.data.conflicts)])) {
      const match = this.data.responses[`/matches/${encodeURIComponent(id)}`];
      if (match) combined.set(id,match);
    }
    for (const match of matches) {
      const saved = this.data.responses[`/matches/${encodeURIComponent(match.id)}`];
      combined.set(match.id,saved && (this.data.queues[match.id]?.length || this.data.conflicts[match.id] || newerMatch(saved,match)) ? saved : match);
    }
    const items = [...combined.values()].filter(match => !hidden.has(match.id)).sort((a,b) => matchRetentionPriority(b,this.turnIdentity())-matchRetentionPriority(a,this.turnIdentity()));
    this.patch({myMatches:items.map(match => this.decorate(match)!),cursors:{...this.state.cursors,myMatches:null}});
    await this.cache('/matches',this.matchSummaries(items));
  }
  private async refreshMatchList() {
    if (!this.messengerDelta) return this.list('myMatches');
    const guard = this.capture();
    // Don't let an older sync swallow a change received while it was in flight.
    if (this.offlineDownloadPromise) await this.offlineDownloadPromise;
    guard();
    this.offlineDownloadAfter = 0;
    await this.startOfflineDownloads();
    guard();
    // The index can add a new opponent before the board is cached. Offline
    // downloads only fetch profiles for the boards they actually download.
    await this.loadProfiles().catch(() => {});
  }
  /** Downloads use the same account-scoped cache and pending-action guards as
   * opening a match, without changing the selected screen or blocking it. */
  private startOfflineDownloads() {
    if (this.localOnly || !this.state.account || !isOnline()) return;
    const scope = JSON.stringify([this.state.baseUrl,this.identity(),this.generation]);
    if (scope === this.offlineDownloadScope && (this.offlineDownloadPromise || Date.now() < this.offlineDownloadAfter)) return this.matchIndexSync;
    this.offlineDownloadScope = scope;
    this.offlineDownloadAfter = Date.now()+60000;
    const guardAccount = this.capture(), generation = this.generation, matchIndexRevision = this.matchIndexRevision;
    const guard = () => {
      guardAccount();
      if (matchIndexRevision !== this.matchIndexRevision) throw new Error('Match membership changed during download');
    };
    const membership = this.serializeMembership(()=>this.syncMatchIndex(guard));
    this.matchIndexSync = membership.catch(() => []).then(() => {
      if (generation === this.generation) this.patch({matchIndexReady:true});
    });
    const pending = membership.then(matches => this.downloadOwnMatches(
      this.matchRows ? matches.filter(match=>!!this.data.responses[`/matches/${encodeURIComponent(match.id)}`]) : matches,guard)).catch(() => {
      // Optional downloads never turn a working online view into an error.
      if (scope === this.offlineDownloadScope) this.offlineDownloadAfter = Date.now()+15000;
    }).finally(() => {if (this.offlineDownloadPromise === pending) this.offlineDownloadPromise = null;});
    this.offlineDownloadPromise = pending;
    return this.matchIndexSync;
  }
  private async syncMatchIndex(guard: () => void): Promise<Match[]> {
    if (this.messengerDelta) {
      const saved = this.data.responses['/messenger/match-index'];
      const baseline = this.data.responses['/matches'];
      if (saved && Array.isArray(baseline) && !!saved.rows===this.matchRows) {
        this.patch({matchCursors:saved.rows});
        let cursor = saved.stamp;
        const all = new Map<string, Match>(baseline.map((m: Match) => [m.id, m]));
        const removed = new Set<string>();
        const changed = new Map<string, Match>();
        for (;;) {
          const page = await this.request('GET', `/messenger/match-changes?after=${cursor}`);
          guard();
          for (const id of page.removed) { all.delete(id); changed.delete(id); removed.add(id); }
          for (const match of page.items) { all.set(match.id,match); changed.set(match.id,match); removed.delete(match.id); }
          cursor = page.cursor;
          if (!page.more) break;
        }
        // If totals are unavailable, apply the journal and retry totals on the next sync.
        const counts=this.matchRows && (cursor!==saved.stamp || !this.state.matchRowCounts)
          ? await this.request('GET','/v2/match-rows?limit=1').then(matchRowCounts).catch(()=>undefined)
          : this.state.matchRowCounts;
        guard();
        if (cursor===saved.stamp) {
          this.patch({matchRowCounts:counts,cursors:{...this.state.cursors,myMatches:saved.older??null}});
          return [];
        }
        await this.repository.mutate(this.identity(), data => {
          guard();
          const retained = new Set([...all.keys(), ...data.archivedMatches.map(m=>m.id).filter(id=>!removed.has(id))]);
          reconcileMatchCache(data,removed,retained);
        });
        await this.reloadData();guard();
        await this.saveMatchIndex([...all.values()]);guard();
        const older = this.data.responses['/messenger/match-index']?.older ?? null;
        await this.cache('/messenger/match-index',{stamp:cursor,older,rows:saved.rows});guard();
        this.patch({matchRowCounts:counts,cursors:{...this.state.cursors,myMatches:older}});
        return [...changed.values()];
      }
      const checkpoint = await this.request('GET','/messenger/match-changes');guard();
      const owner=this.identity(),ids=[...cachedMatchIds(this.data)];
      const rows:Record<string,MatchRowPage>|undefined=this.matchRows
        ? await this.request('GET','/v2/match-rows?limit=3') : undefined;
      const page=rows?{items:Object.values(rows).flatMap(row=>row.items),next_cursor:null}
        :await this.request('GET','/v2/matches?limit=50');guard();
      const matchCursors=rows&&Object.fromEntries(Object.entries(rows).map(([key,row])=>[key,row.next_cursor]));
      const all=new Map<string,Match>((Array.isArray(baseline)?baseline:[]).map((m:Match)=>[m.id,m]));
      const changed=new Map<string,Match>(),removed=new Set<string>();
      for(const match of page.items){all.set(match.id,match);changed.set(match.id,match);}
      const olderIds=ids.filter(id=>!changed.has(id));
      for(let offset=0;offset<olderIds.length;offset+=50){
        const versions=Object.fromEntries(olderIds.slice(offset,offset+50).map(id=>[id,all.get(id)?.updated_at??null]));
        const diff=await this.request('POST','/messenger/match-changes',{versions});guard();
        for(const match of diff.items){all.set(match.id,match);changed.set(match.id,match);}
        for(const id of diff.removed){removed.add(id);all.delete(id);}
      }
      if(removed.size){
        await this.repository.mutate(owner,data=>{guard();reconcileMatchCache(data,removed,new Set([...all.keys(),...data.archivedMatches.map(m=>m.id).filter(id=>!removed.has(id))]));});
        await this.reloadData();guard();
      }
      await this.saveMatchIndex([...all.values()]);guard();
      await this.cache('/messenger/match-index',{stamp:checkpoint.latest,older:page.next_cursor,rows:matchCursors});guard();
      this.patch({matchCursors,matchRowCounts:rows&&matchRowCounts(rows),cursors:{...this.state.cursors,myMatches:page.next_cursor}});
      return [...changed.values()];
    }
    return this.fullMatchIndex(guard);
  }
  private loadMatchRow(section:MatchRow) {
    const cursor=this.state.matchCursors?.[section];
    if(!this.state.network||!this.state.matchIndexReady||!cursor)return Promise.resolve();
    const key=JSON.stringify([this.generation,section,cursor]);
    const existing=this.rowRequests.get(key);
    if(existing)return existing;
    const guard=this.capture();
    const load=this.serializeMembership(async()=>{
      if(this.state.matchCursors?.[section]!==cursor)return;
      const revision=this.matchIndexRevision;
      const query=new URLSearchParams({section,cursor,limit:'5'});
      const rows=await this.request('GET','/v2/match-rows?'+query);guard();
      if(revision!==this.matchIndexRevision)return;
      const page=rows[section];
      if(!Array.isArray(page?.items)||cursor===page.next_cursor)throw new Error('Invalid match page');
      const matchCursors:MatchCursors={...this.state.matchCursors,[section]:page.next_cursor||null};
      const checkpoint=this.data.responses['/messenger/match-index'];
      // Keep newer journal changes and pending actions when a page overlaps.
      const known=new Set(this.state.myMatches.map(m=>m.id));
      const added:Match[]=page.items.filter((match:Match)=>!known.has(match.id));
      await this.saveMatchIndex([...this.state.myMatches,...added]);guard();
      if(revision!==this.matchIndexRevision)return;
      if(checkpoint)await this.cache('/messenger/match-index',{...checkpoint,rows:matchCursors});
      guard();
      this.patch({matchCursors,matchRowCounts:{...this.state.matchRowCounts,...matchRowCounts({[section]:page})}});
    }).finally(()=>this.rowRequests.delete(key));
    this.rowRequests.set(key,load);
    return load;
  }
  private async fullMatchIndex(guard: () => void) {
    const candidates = cachedMatchIds(this.data);
    const selectedAtStart = this.state.selectedMatch?.id;
    const ownSelection = this.state.myMatches.some(row => row.id === selectedAtStart) || !!this.data.local[selectedAtStart || ''];
    const all = new Map<string,Match>();
    const cursors = new Set<string>();
    let cursor: string | null = null;
    do {
      guard();
      const query = new URLSearchParams({limit:'100'});
      if (cursor) query.set('cursor',cursor);
      const page = await this.request('GET',this.paginated ? `/v2/matches?${query}` : '/matches');
      guard();
      const items = this.paginated ? page?.items : page;
      if (!Array.isArray(items) || this.paginated && page.next_cursor != null && typeof page.next_cursor !== 'string')
        throw new Error('Invalid match page');
      for (const match of items) {
        if (typeof match?.id !== 'string' || typeof match.game_id !== 'string' || !Number.isSafeInteger(match.game_version) || !Array.isArray(match.players)) throw new Error('Invalid match list entry');
        all.set(match.id,match);
      }
      cursor = this.paginated ? page.next_cursor || null : null;
      if (cursor && cursors.has(cursor)) throw new Error('Repeated match cursor');
      if (cursor) cursors.add(cursor);
    } while (cursor);
    const server = new Set(all.keys());
    const owner = this.identity();
    const stale = [...candidates].some(id => !server.has(id));
    if (stale || this.data.archives.length || this.data.archivedMatches.length) {
      const removed = await this.repository.mutate(owner, data => {
        guard();
        return reconcileMatchCache(data,candidates,server);
      });
      guard();
      const volatile = this.volatileResponses.get(owner);
      if (volatile) for (const path of volatile.keys()) {
        const id = cachedMatchId(path);
        if (id && removed.has(id) || /^\/(?:v2\/)?matches(?:\?|$)/.test(path)) volatile.delete(path);
      }
      if (ownSelection && selectedAtStart && removed.has(selectedAtStart) && this.state.selectedMatch?.id === selectedAtStart) this.clearMatch();
      await this.reloadData();guard();
    }
    await this.saveMatchIndex([...all.values()]);guard();
    await this.repository.clearLegacyMatchStorage(owner);guard();
    return [...all.values()].sort((a,b) => matchRetentionPriority(b,this.turnIdentity())-matchRetentionPriority(a,this.turnIdentity()));
  }
  private preparingMatches=new Set<string>();
  private preparation=Promise.resolve();
  private prepareMatches(matches:Match[]){
    const guard=this.capture(),revision=this.matchIndexRevision;
    for(const match of matches){
      const key=JSON.stringify([this.generation,match.id,match.updated_at,match.move_count]);
      if(this.preparingMatches.has(key))continue;
      const saved=this.data.responses[`/matches/${encodeURIComponent(match.id)}`];
      if(saved&&saved.updated_at===match.updated_at&&isValidDownloadedGame(
          this.exactPackage(match.game_id,match.game_version),match.game_id,match.game_version))continue;
      this.preparingMatches.add(key);
      this.preparation=this.preparation.then(async()=>{
        const check=()=>{
          guard();
          if(revision!==this.matchIndexRevision)throw new Error('Match membership changed during download');
        };
        check();
        await this.downloadOwnMatches([match],check);
      }).catch(()=>{}).finally(()=>this.preparingMatches.delete(key));
    }
  }
  private async downloadOwnMatches(matches: Match[], guard: () => void) {
    let failed = false;
    const download = async (match: Match) => {
      guard(); if (!isOnline()) throw new TypeError('Offline');
      if (hiddenMatchIds(this.data).has(match.id)) return;
      let snapshot: Match;
      try {
        snapshot = Object.hasOwn(match,'state') ? await this.cache(`/matches/${encodeURIComponent(match.id)}`,match) : await this.read(`/matches/${encodeURIComponent(match.id)}`);
        guard();
        const cached = this.exactPackage(snapshot.game_id,snapshot.game_version);
        const game = isValidDownloadedGame(cached,snapshot.game_id,snapshot.game_version) ? cached : await this.pinnedGame(snapshot.game_id,snapshot.game_version,snapshot.id); guard();
        await this.rememberMatchGame(game);guard();
        if (!isValidDownloadedGame(game,snapshot.game_id,snapshot.game_version)) throw new Error('Incomplete downloaded game');
      } catch (error) {guard();failed=true;if (!isOnline() || !this.state.network) throw error;return;}
      // Recent filtered history restores animation/dice presentation offline.
      // Full replay histories are fetched only when the player requests them.
      const historyPath = presentationHistoryPath(snapshot,this.paginated);
      if (historyPath && !Object.hasOwn(this.data.responses,historyPath)) try {await this.read(historyPath);guard();} catch {guard();failed=true;}
    };
    for (const match of matches) {await download(match);guard();}
    const ids = [...new Set(matches.flatMap(match => match.players.map(player => player.user_id).filter((id): id is string => !!id)))];
    for (let start=0;start<ids.length;start+=100) {
      guard();
      try {
        const profiles = await this.request('GET',`/users?ids=${encodeURIComponent(ids.slice(start,start+100).join(','))}`);guard();
        if (Array.isArray(profiles)) for (const profile of profiles) {
          if (typeof profile?.id !== 'string') continue;
          if (profile.id === this.identity() || profile.id === this.turnIdentity()) continue;
          await this.cache(`/users/${encodeURIComponent(profile.id)}`,profile);guard();
          this.patch({profiles:{...this.state.profiles,[profile.id]:profile}});
        }
      } catch {guard();failed=true;}
    }
    // A later ordinary refresh retries partial downloads without discarding any
    // already usable snapshot, package, or compact game-name metadata.
    this.offlineDownloadAfter = Date.now()+(failed ? 15000 : 60000);
  }
  private loginFirst = false;
  private backUpCurrentLogin(account: Account, switching = false) {
    if (this.localOnly) return;
    const generation = this.generation;
    void backUpLogin(account, this.state.baseUrl, switching).then(failure => {
      if (!failure || generation !== this.generation || this.state.account?.id !== account.id) return;
      recordDiagnosticEvent('browser_recovery_save_failed', failure);
    });
  }
  private async fetchAuth(early?:Promise<Record<string,unknown>|null>) {
    const guard=this.capture();
    try {
      const prefetched=await early;
      guard();
      const fromStartup = validAuthConfig(prefetched);
      // A public provider list can be used before optional storage finishes.
      // On failure retain the current selection, even if disk is older.
      const authConfig = fromStartup ? prefetched : await this.read('/auth/config',false,undefined,false);
      guard();
      if (!validAuthConfig(authConfig)) { this.patch({authConfigReady:true}); return; }
      this.patch({authConfig, authConfigReady:true});
      const saving=this.cache('/auth/config',authConfig).catch(()=>{});
      if (!fromStartup) await saving;
    } catch(error) {
      guard();this.patch({authConfigReady:true});throw error;
    }
  }
  async bootstrapClub(matchId:string|null):Promise<void>{
    if(this.bootstrapPromise)return this.bootstrapPromise;
    this.bootstrapPromise=this.perform(async()=>{
      const base=location.origin;
      const [id,raw]=await Promise.all([storage.getItem('buildplay.clubs.current-account.v1'),
        storage.getItem('buildplay.clubs.accounts.v1')]);
      const account:Account|undefined=JSON.parse(raw||'[]').find((a:Account)=>a.id===id&&a.account_type==='club'&&a.password);
      if(!account)throw new Error('Sign in to Clubs to continue.');
      this.repository=new AccountRepository(base+'/clubs');
      this.api=new PortalApi(base,getLocale,fetch,id=>this.watchGameplayRetry(id));
      this.patch({baseUrl:base,account,accounts:[account],network:isOnline()});
      this.stopConnectivity=watchConnectivity(network=>this.patch({network}));
      await this.reloadData();
      if(matchId) {
        await this.selectMatch(matchId,undefined,undefined,false,true);
        if(!this.state.selectedMatch?.club_match)throw new Error('Club match unavailable.');
      }
      this.patch({ready:true});
    });
    return this.bootstrapPromise;
  }
  async bootstrap(baseUrl?: string, localOnly = false, initialUrl?:string|Promise<string|null>, nativeLaunch=false): Promise<void> {
    if (this.bootstrapPromise) return this.bootstrapPromise;
    this.bootstrapPromise = this.perform(async () => {
      const base = (baseUrl ?? (typeof location !== 'undefined' ? location.origin : process.env.EXPO_PUBLIC_API_URL || 'https://buildplay.fun')).replace(/\/$/, '');
      this.localOnly = localOnly;
      this.loginFirst = nativeLaunch || typeof document !== 'undefined';
      this.api = new PortalApi(base, getLocale, localOnly ? async () => { throw new Error('This test launch runs entirely on this device.'); } : fetch, id => this.watchGameplayRetry(id)); this.repository = new AccountRepository(base); this.patch({ baseUrl: base, network: !localOnly && isOnline() });
      this.api.onTokenCredit = (id, amount, total) => this.observeCredits(id, amount, total);
      // This public read can overlap local account, translation and game
      // restoration. Apply it only after restoring the cached capabilities.
      const fetchCapabilities = () => this.api.request('GET','/storage/capabilities');
      const webStartup=typeof window !== 'undefined' && typeof document !== 'undefined' && base===window.location.origin && !localOnly;
      const startupPaint=webStartup ? waitForWebStartupPaint() : undefined;
      const earlyAuth=webStartup
        ? (window as Window & {buildPlayInitialAuth?:Promise<Record<string,unknown>|null>}).buildPlayInitialAuth
        : undefined;
      const initialCapabilities = !webStartup && !localOnly && isOnline() ? fetchCapabilities().catch(() => null) : null;
      const [[accounts,id],incoming] = await Promise.all([
        loadSavedLogin(base,!localOnly).catch((error): [Account[], null]=>{
          if(isQuotaError(error))reportCacheFailure('read',error);
          else this.patch({storageError:'Saved accounts are unavailable. Reload to try again.'});
          return [[],null];
        }),
        initialUrl??(typeof location!=='undefined'?location.href:null),
      ]);
      // Only old installs without a selection may restore their first login.
      // An explicit visitor marker or a removed selected account stays out.
      const account = (id === null ? accounts[0] : accounts.find(a => a.id === id)) || null;
      this.patch({ accounts, account });
      if (webStartup && !accounts.length && incoming) {
        const url = new URL(incoming, base);
        const source = websiteSource(url, document.referrer);
        this.api.webVisitSource = source;
        this.api.webPlacement = source === 'google_ads' ? undefined : webPlacement(url, base, document.referrer);
        beginAdVisit(url,source==='google_ads');
        void recordWebsiteVisit(source, this.api.webPlacement).catch(() => {});
      }
      if(webStartup&&accounts.length&&incoming)beginAdVisit(new URL(incoming,base),false);
      if (account) this.backUpCurrentLogin(account);
      let showLocalTranslations!:()=>void;
      const localTranslations=new Promise<void>(resolve=>{showLocalTranslations=resolve;});
      const translations=configureI18n(base,account?.locale,localOnly,showLocalTranslations,startupPaint)
        .catch(()=>{}).finally(showLocalTranslations);
      const target=nativeLaunch && incoming ? playerLink(incoming,base) : null;
      const initialMatchId=target?.kind==='match'?target.id:undefined;
      await Promise.all([this.reloadData(),incoming?this.rememberAttribution(incoming):purgePersonalAttribution()]);
      const snapshot = this.data, hidden = hiddenMatchIds(snapshot);
      const carousels = cachedCarousels(snapshot.responses, !!account);
      this.categoryCarousels = carousels.gameCategories.length > 0;
      this.patch({ games: savedList(snapshot.responses['/games']), myMatches: savedList<Match>(snapshot.responses['/matches']).filter(match=>!hidden.has(match.id)), savedGames: savedList(snapshot.responses[listPaths.savedGames]), authConfig:validAuthConfig(snapshot.responses['/auth/config']) ? snapshot.responses['/auth/config'] : {}, ...carousels });
      // Auth can use the restored visitor cache immediately, even while a
      // launch link, locale or cached capabilities are still being restored.
      const visitorAuth=(nativeLaunch||webStartup)&&!account&&!localOnly ? this.fetchAuth(earlyAuth).catch(()=>{}) : undefined;
      if (!initialMatchId && (nativeLaunch || !initialUrl) && snapshot.selectedId && !hidden.has(snapshot.selectedId)) {
        const match = snapshot.local[snapshot.selectedId] || snapshot.responses[`/matches/${snapshot.selectedId}`];
        if (match && !match.club_match) {
          const token=this.selection,guard=this.capture();
          this.patch({selectedMatch:this.decorate(match),selectedGameId:match.game_id});
          // The stored package is the author's original. Restore through the
          // same presentation repair as an explicit open before mounting SVG.
          if (this.exactPackage(match.game_id,match.game_version)) {
            try {
              const game=await this.loadSelectedGame(token,match.game_id,match.game_version,match.localMode?undefined:match.id);
              guard();if(game&&token===this.selection)this.patch({game});
            } catch (error) {
              guard();
              // A cache miss with no network must leave the rest of the portal usable.
              if (this.state.network) throw error;
            }
          }
        }
      }
      // A cold native link can begin as soon as its account and attribution are
      // known. Opening the board does not depend on React mounting or the catalog.
      const opening = initialMatchId
        ? this.perform(() => this.selectMatch(initialMatchId,undefined,undefined,true,true),false).catch(() => {})
        : Promise.resolve();
      subscribeI18n(() => this.localize());
      this.paginated = Object.keys(snapshot.responses).some(key=>key.startsWith('/v2/'));
      const capabilityKey='buildplay.capabilities.'+encodeURIComponent(base);
      const applyCapabilities=(result:Record<string,unknown>)=>{
        this.paginated=result.pagination===true;
        this.messengerDelta=result.messenger_delta===true;
        this.matchRows=this.messengerDelta&&result.match_rows===true;
        this.paginatedCarousels=result.game_carousels===true;
        this.categoryCarousels=result.catalog_carousels===true;
        this.patch({
          presentation:presentation(result.portal), analyticsAvailable:result.portal_analytics===true,
          liveUpdates:result.live_updates===true, personalTournaments:result.personal_tournaments===true,
          messengerAvailable:this.messengerDelta, personalAgent:result.personal_agent===true, supportsSavedContacts:result.saved_contacts===true,
          ...(!this.categoryCarousels && {gameCategories: [], categoryGames: {}}),
        });
      };
      let receivedCapabilities=false;
      const refreshCapabilities=async(request=fetchCapabilities())=>{
        const result=await request;
        if (!result) return;
        applyCapabilities(result);
        receivedCapabilities=true;
        void storage.setItem(capabilityKey,JSON.stringify(result)).catch(()=>{});
      };
      this.refreshPresentation = async()=>{
        if(localOnly || !isOnline() || this.state.baseUrl!==base || Date.now()<this.presentationAfter)return;
        this.presentationAfter=Date.now()+60_000;
        await Promise.all([refreshCapabilities().catch(()=>{}),refreshInterface()]);
      };
      this.presentationAfter=Date.now()+60_000;
      if(!localOnly){
        try {
          const saved=await storage.getItem(capabilityKey);
          if(saved)applyCapabilities(JSON.parse(saved));
        }catch{/* An unavailable cache still permits a fresh capability request. */}
      }
      const cachedCatalog=Boolean(snapshot.responses['/games'] || carousels.gameCategories.length || carousels.popularGames.length);
      const afterCachedPaint=account&&cachedCatalog?startupPaint:undefined;
      const capabilities=localOnly?Promise.resolve():(async()=>{
        if(startupPaint&&(!account||cachedCatalog))await startupPaint;
        if(initialCapabilities) await refreshCapabilities(initialCapabilities);
        else if(isOnline()) await refreshCapabilities();
      })().catch(()=>{}).finally(()=>{this.carouselCapabilitiesKnown=true;});
      await localTranslations;
      // The local bundle may have arrived before the account snapshot.
      this.localize();
      this.patch({ready:true});
      const startupGeneration=this.generation;
      const initialRefresh=opening.then(async()=>{
        if(afterCachedPaint)await afterCachedPaint;
        // Sign-in, logout or an account switch starts its own refresh.
        if(startupGeneration!==this.generation)return;
        await this.refresh(capabilities,true,initialMatchId,visitorAuth);
      });
      if(!localOnly){
        let lastOnline=isOnline();
        this.stopConnectivity=watchConnectivity(online=>{
          const reconnected=online&&!lastOnline;lastOnline=online;
          this.patch({network:online});
          if(reconnected){
            if (this.state.account) this.backUpCurrentLogin(this.state.account);
            this.retryAfter=0;
            // A joined refresh may have already passed its outbox check.
            if(this.refreshPromise)void this.syncPendingSaves();
            const capabilities=receivedCapabilities?undefined:refreshCapabilities().catch(()=>{});
            void this.refresh(capabilities).catch(()=>{});
          }
        });
      }
      await Promise.all([translations,initialRefresh]);
    });
    return this.bootstrapPromise;
  }
  async refresh(capabilities?:Promise<void>, startup=false, freshlyOpenedId?:string, initialAuth?:Promise<void>): Promise<void> {
    if(!this.state.ready)return;
    await this.flushDeviceTurns();
    if (this.refreshPromise) return this.refreshPromise;
    const guard = this.capture(), generation = this.generation;
    const pending = (async () => {
      // Login methods do not depend on catalog capabilities. Start this read
      // before waiting for discovery and reuse it in the normal refresh.
      const visitorAuth=startup&&!this.localOnly&&!this.state.account
        ? initialAuth??this.fetchAuth().catch(()=>{}) : undefined;
      if(capabilities)await capabilities;
      if(!startup) {
        await this.reloadData();
        void this.refreshPresentation?.().catch(()=>{});
      }
      guard();
      if (this.localOnly) {
        this.patch({network:false, savedGamesReady:true, recentGamesReady:true, catalogRowsReady:true, matchIndexReady:true});
        return;
      }
      // The signed-out login screen has no catalog. Account selection starts
      // its own refresh, including the destination from any pending invite.
      if (this.loginFirst && !this.state.account && !this.state.selectedMatch) {
        await (visitorAuth??this.fetchAuth().catch(()=>{}));
        return;
      }
      // With no pending work or open board, discover the catalog before
      // re-reading the account snapshot and downloading match history.
      const catalogFirst = startup && !this.state.selectedMatch && this.state.pending === 0;
      if (!catalogFirst) await this.syncPendingSaves();
      guard();
      const updateAuth=()=>visitorAuth??this.fetchAuth();
      if (this.state.selectedMatch) {
        if (startup) await this.startOfflineDownloads();
        guard();
        this.startOfflineDownloads();
        await Promise.all([this.state.selectedMatch?.id === freshlyOpenedId ? undefined : this.refreshMatch(), startup ? updateAuth().catch(() => {}) : undefined]);
        return;
      }
      const finishDiscovery = (key: 'catalogRowsReady' | 'savedGamesReady' | 'recentGamesReady') => {
        if (generation === this.generation && !this.state[key]) this.patch({[key]:true});
      };
      const publicRows = async () => {
        if (this.categoryCarousels) await this.loadCatalogCarousels();
        else await this.retryDiscovery(() => this.refreshCarousel('popularGames'));
      };
      // Resolve which sections are present in parallel. None of these reads
      // needs profile, notification or match history data.
      const catalogJobs: Promise<unknown>[] = [
        publicRows().finally(() => finishDiscovery('catalogRowsReady')),
        ...Array.from(this.visibleCarousels).filter(kind => kind !== 'recentGames' && kind !== 'popularGames')
          .map(kind => this.refreshCarousel(kind)),
      ];
      if (!this.categoryCarousels || this.state.query) catalogJobs.push(this.list('games'));
      const auxiliaryJobs: Promise<unknown>[] = [updateAuth()];
      if (this.state.account) {
        catalogJobs.push(this.list('savedGames').finally(() => finishDiscovery('savedGamesReady')));
        if (this.state.presentation?.showRecent !== false) {
          catalogJobs.push(this.retryDiscovery(() => this.refreshCarousel('recentGames'))
            .finally(() => finishDiscovery('recentGamesReady')));
        } else finishDiscovery('recentGamesReady');
        auxiliaryJobs.push(this.refreshNotifications());
        if (!startup && !this.messengerDelta) auxiliaryJobs.push(this.list('myMatches'));
      }
      const auxiliary = Promise.allSettled(auxiliaryJobs);
      const matchIndex = startup && !catalogFirst ? this.startOfflineDownloads() : undefined;
      const results = await Promise.allSettled(catalogJobs); guard();
      const failed = isOnline() && results.some(result => result.status === 'rejected');
      const hasCatalog = this.state.games.length || this.state.gameCategories.length || this.state.popularGames.length ||
        this.state.savedGames.length || this.state.recentGames.length;
      const catalogError = copyText('Could not load games. Try again.');
      if (failed && !hasCatalog && !this.state.error) {
        this.patch({error: catalogError});
      } else if ((!failed || hasCatalog) && this.state.error === catalogError) {
        this.patch({error: null});
      }
      if (catalogFirst) {
        await this.syncPendingSaves(); guard();
        await this.startOfflineDownloads();
      }
      await Promise.all([auxiliary, matchIndex]); guard();
      await this.claimDailyLogin().catch(() => {}); guard();
      await this.loadProfiles().catch(() => {});
      guard();this.startOfflineDownloads();
    })().finally(() => { if (this.refreshPromise === pending) this.refreshPromise = null; });
    this.refreshPromise = pending; return pending;
  }
  private loginProfile(profile: any, source: 'cache' | 'poll' | 'claim') {
    const active = this.state.account!;
    const canonical_user_id = profile?.id;
    // The saved credentials still belong to the alias. On a same-day
    // restart there may be no new claim to publish the survivor's details.
    const merged = Array.isArray(profile?.replaced_user_ids) && profile.replaced_user_ids.includes(active.id);
    if (source !== 'claim' && !merged) {
      return {profile, account: {...active, canonical_user_id, ...(source === 'poll' && {
        picture_url: profile?.picture_url ?? active.picture_url, theme: profile?.theme ?? active.theme,
      })}};
    }
    const {token_balance, free_tokens_granted, last_token_grant_day, is_verified} = profile;
    const updated = {canonical_user_id, token_balance, free_tokens_granted, last_token_grant_day, is_verified,
      display_name: profile.display_name ?? active.display_name, picture_url: profile.picture_url ?? active.picture_url,
      theme: profile.theme ?? active.theme};
    return {profile, account: {...active, ...updated},
      accounts: this.state.accounts.map(item => item.id === active.id ? {...item, ...updated} : item)};
  }
  private async claimDailyLogin(): Promise<void> {
    const account=this.state.account;
    if(this.localOnly||!account||!isOnline())return;
    const guard=this.capture(),scope=JSON.stringify([this.state.baseUrl,account.id]),day=new Date().toISOString().slice(0,10);
    const profile=this.state.profile,linked=account.linked??account.linked_accounts;
    const verified=profile?.is_verified===true||account.is_verified===true||linked?.length?true:profile?.is_verified??account.is_verified;
    const lastDay=profile?.last_token_grant_day??account.last_token_grant_day,total=profile?.free_tokens_granted??account.free_tokens_granted;
    if(verified===false||lastDay>=day||typeof total==='number'&&total>=100||this.dailyLoginDays.get(scope)===day||(this.dailyLoginRetryAfter.get(scope)||0)>Date.now())return;
    const key=JSON.stringify([scope,day]);
    if(this.dailyLoginPromise?.key===key)return this.dailyLoginPromise.promise;
    const pending=(async()=>{
      try{
        if(verified!==true){
          await this.refreshProfile();guard();
          if(this.state.profile?.is_verified!==true){this.dailyLoginDays.set(scope,day);return;}
        }
        const beforeClaim=this.state.profile, revision=this.profileRevision;
        const saved=await this.request('POST','/auth/daily-login');guard();
        if(typeof saved?.id!=='string'||typeof saved.token_balance!=='number'||typeof saved.free_tokens_granted!=='number')throw new Error('Invalid daily login response');
        // A merge on another device can fall between the poll and the claim.
        // The survivor already includes the absorbed wallet, in either response order.
        const current=this.state.profile;
        const wallet=current?.replaced_user_ids?.includes(saved.id) ? current : saved;
        const fields={token_balance:wallet.token_balance,free_tokens_granted:wallet.free_tokens_granted,last_token_grant_day:wallet.last_token_grant_day,is_verified:wallet.is_verified};
        // A poll can republish the same snapshot as a fresh object. Keep
        // confirmed edits even if they restored the pre-claim values.
        const unchanged=revision===this.profileRevision && equal(current,beforeClaim);
        const own=current?.id!==saved.id ? wallet : unchanged ? {...beforeClaim,...saved}
          : {...saved,...current,...fields};
        // A startup poll can still be saving the pre-credit balance when
        // the daily claim completes. Retire that read before publishing.
        ++this.profileRevision;
        this.patch(this.loginProfile(own, 'claim'));
        await this.cache(`/users/${encodeURIComponent(account.id)}`,own);guard();
        this.dailyLoginDays.set(scope,day);this.dailyLoginRetryAfter.delete(scope);
      }catch(error){guard();this.dailyLoginRetryAfter.set(scope,Date.now()+60000);throw error;}
    })().finally(()=>{if(this.dailyLoginPromise?.promise===pending)this.dailyLoginPromise=null;});
    this.dailyLoginPromise={key,promise:pending};return pending;
  }
  private async loadAddressBook() {
    const guard = this.capture(), revision = ++this.addressBookRevision;
    const found = new Map<string, NonNullable<PortalState['savedAddressBook']>['found'][number]>();
    const unmatched: PhoneContact[] = [];
    let after: string | null = null;
    do {
      const page = await this.request('POST', '/messenger/contacts/refresh' + (after ? '?after=' + encodeURIComponent(after) : ''));
      guard();
      if (revision !== this.addressBookRevision) return;
      const matched = new Set<string>();
      for (const person of page.matches) {
        const {id, name, picture_url, frame, name_color, name_effect, background} = person;
        found.set(id, {id, name, picture_url, frame, name_color, name_effect, background});
        matched.add(person.identifier);
      }
      for (const row of page.contacts as PhoneContact[]) {
        if (!row.identifiers.some(id => matched.has(id))) unmatched.push(row);
      }
      after = page.next;
    } while (after);
    this.patch({savedAddressBook: {found: [...found.values()], unmatched}});
  }

  private async saveAddressBook(book: PhoneContact[], guard: () => void) {
    for (let i = 0; i < book.length; i += 25) {
      guard();
      const batch = {contacts: book.slice(i, i + 25)};
      try {
        await this.request('PUT', '/messenger/contacts', batch);
      } catch (error) {
        guard();
        // The same batch upserts the same records if its first response was lost.
        if (!(error instanceof ApiTimeoutError || error instanceof TypeError) || !isOnline()) throw error;
        await this.request('PUT', '/messenger/contacts', batch);
      }
    }
    guard();
    await this.loadAddressBook();
    guard();
    await this.refreshNotifications();
  }

  private async refreshAttentionCounts() {
    if (!this.state.account || this.localOnly || !isOnline()) return;
    const guard = this.capture(), revision = ++this.attentionRequest;
    const counts = await this.request('GET', '/users/me/attention');
    guard();
    const valid = (value: number) => Number.isSafeInteger(value) && value >= 0;
    if (revision === this.attentionRequest && counts && valid(counts.matches) && valid(counts.feedback) &&
        [counts.approvals, counts.chats, counts.calls, counts.streak].every(value => value === undefined || valid(value))) {
      if (!equal(counts,this.state.attentionCounts)) this.patch({attentionCounts: counts});
    }
  }

  async refreshNotifications(more = false): Promise<void> {
    if (!this.state.account || this.localOnly || !isOnline()) return;
    if (this.notificationPromise) return this.notificationPromise;
    if (more && !this.state.notificationCursor) return;
    const guard = this.capture(), cursor = more ? this.state.notificationCursor : null;
    // Once both pages are loaded, refresh the whole bounded inbox. Reusing the
    // old tail loses entries shifted across page 50 and retains evicted ones.
    const query = new URLSearchParams({limit: !more && this.state.notifications.length > 50 ? '100' : '50'}); if (cursor) query.set('cursor', cursor);
    const pending = (async () => {
      const [result] = await Promise.all([
        this.request('GET', `/users/me/notifications?${query}`),
        more ? undefined : this.refreshProfile().catch(() => {}),
      ]);
      guard();
      if (!Array.isArray(result.items)) return;
      const pendingItems = pendingNotifications(result.items, this.state.baseUrl);
      const delivered=pendingItems.filter(item=>!this.deliveredChatNotifications.has(item.id)).flatMap(item=>{
        const message=chatReceipt(item.url,this.state.baseUrl);
        return message?[{message,notification:item.id}]:[];
      });
      if(delivered.length){
        try{
          await this.request('POST','/messenger/acknowledge',{state:'delivered',messages:delivered.map(row=>row.message)});
          guard();
          this.deliveredChatNotifications=new Set([...this.deliveredChatNotifications,...delivered.map(row=>row.notification)].slice(-200));
        }catch{guard();}
      }
      const incoming = pendingItems.filter(item => !this.dismissedNotificationIds.has(item.id));
      const notifications = pendingNotifications(more ? [...this.state.notifications, ...incoming] : incoming, this.state.baseUrl).filter(item => !this.dismissedNotificationIds.has(item.id));
      const complete = !more && !result.next_cursor;
      const acknowledged = pendingItems.length - incoming.length;
      const notificationCursor = result.next_cursor || null;
      const unreadNotifications = complete || result.unread_count === undefined ? notifications.length : Math.max(notifications.length,result.unread_count-acknowledged);
      const unchanged = equal(notifications,this.state.notifications);
      if (unchanged && this.state.notificationsReady && notificationCursor === this.state.notificationCursor &&
          unreadNotifications === this.state.unreadNotifications) return;
      this.patch({notificationsReady:true,notifications:unchanged?this.state.notifications:notifications,notificationCursor,unreadNotifications});
    })().finally(() => {if (this.notificationPromise === pending) this.notificationPromise = null;});
    this.notificationPromise = pending; return pending;
  }
  async clearNotifications(throughId: string) {
    const guard = this.capture();
    const dismissed: string[] = await this.request('POST', `/users/me/notifications/${encodeURIComponent(throughId)}/clear`);
    guard();
    for (const id of dismissed) this.dismissedNotificationIds.add(id);
    const notifications = this.state.notifications.filter(item => !this.dismissedNotificationIds.has(item.id));
    this.patch({notifications, unreadNotifications: notifications.length, notificationCursor: null});
    // The server also clears the corresponding page badges, including
    // grouped messages outside the loaded notification page.
    void this.refreshAttentionCounts().catch(() => {});
    if (this.notificationPromise) await this.notificationPromise.catch(() => {});
    guard();
    await this.refreshNotifications();
  }
  async readNotification(id: string, dismiss = false) {
    const guard = this.capture();
    const item = this.state.notifications.find(entry => entry.id === id);
    const operation = dismiss ? 'dismiss' : 'read';
    const saved = await this.request('POST', `/users/me/notifications/${encodeURIComponent(id)}/${operation}`); guard();
    // The acknowledgement names the consumed snapshot and its older match
    // updates. Exact IDs preserve a newer move even when timestamps are equal.
    const dismissedIds = dismiss ? saved : saved.dismissed_notification_ids || [];
    for (const dismissed of [id, ...dismissedIds]) this.dismissedNotificationIds.add(dismissed);
    const notifications = this.state.notifications.filter(item => !this.dismissedNotificationIds.has(item.id));
    this.patch({notifications, unreadNotifications: Math.max(0, this.state.unreadNotifications - (this.state.notifications.length - notifications.length))});
    if (item?.match_id || saved.match_id || (!dismiss && saved.url && chatReceipt(saved.url, this.state.baseUrl))) {
      void this.refreshAttentionCounts().catch(() => {});
    }
    return saved;
  }
  private offerCreationReminder() {
    this.patch({notificationPrompt: true, creationReminder: true});
  }
  private async offerNotificationPrompt(before: Match, after: Match) {
    if(this.state.account?.account_type==='club')return;
    const account = this.state.account; if (!account || !handsTurnToOpponent(before, after, account.id)) return;
    const key = JSON.stringify([this.state.baseUrl, account.id]);
    if (this.offeredNotificationPrompt.has(key) || this.state.profile?.notification_prompt_seen || account.notification_prompt_seen || this.state.profile?.notifications_enabled === false || account.notifications_enabled === false) return;
    this.offeredNotificationPrompt.add(key);
    const guard = this.capture();
    try {
      await this.refreshProfile(); guard();
      if (!sameTurn(after, this.state.selectedMatch) || this.state.profile?.notification_prompt_seen || this.state.profile?.notifications_enabled === false) return;
      this.patch({notificationPrompt: true, notificationTurnUnchanged:true});
    } catch { /* Notification permission must never make an accepted move fail. */ }
  }
  private reminderStorageKey() {
    return 'buildplay.notification-reminder:' + JSON.stringify([this.state.baseUrl, this.turnIdentity()]);
  }
  private async snoozeNotificationReminder() {
    const key = this.reminderStorageKey();
    const deadline = Date.now() + 7 * 24 * 60 * 60 * 1000;
    const accountUpdate = this.updateProfile({snooze_notification_reminder: true});
    this.actions.dismissNotificationPrompt();
    // The local deadline also covers an offline dismissal or an older server.
    const saved = await Promise.allSettled([accountUpdate, storage.setItem(key, String(deadline))]);
    if (saved[0].status === 'rejected' && saved[1].status === 'rejected') throw saved[0].reason;
  }
  async claimNotificationPrompt(subscribed = false): Promise<void> {
    if (!this.state.account || !this.state.notificationPrompt || this.state.notificationPromptReady) return;
    if (this.notificationPromptClaim) return this.notificationPromptClaim;
    const guard = this.capture();
    const pending = (async () => {
      await this.refreshProfile(); guard();
      const localDeadline = Number(await storage.getItem(this.reminderStorageKey()).catch(() => null));
      guard();
      const profile = this.state.profile;
      if (Math.max(localDeadline || 0, profile?.notification_reminder_after_ms ?? 0) > Date.now()
          || (subscribed && profile?.notifications_enabled !== false)) {
        this.actions.dismissNotificationPrompt(); return;
      }
      if (!this.state.creationReminder) {
        if (profile?.notification_prompt_seen || profile?.notifications_enabled === false) {
          this.actions.dismissNotificationPrompt(); return;
        }
        await this.updateProfile({notification_prompt_seen: true}); guard();
      }
      if (this.state.notificationPrompt) this.patch({notificationPromptReady: true});
    })().finally(() => {if (this.notificationPromptClaim === pending) this.notificationPromptClaim = null;});
    this.notificationPromptClaim = pending; return pending;
  }
  private async loadProfiles() {
    const guard = this.capture(); const ids = [...new Set([...this.state.myMatches, ...(this.state.selectedMatch ? [this.state.selectedMatch] : [])].flatMap(m => m.players || []).map(p => p.user_id).filter(Boolean))].filter(id => !this.state.profiles[id!]).slice(0, 200);
    if (!ids.length) return; const profiles = await this.read(`/users?ids=${encodeURIComponent(ids.join(','))}`); guard(); this.patch({ profiles: { ...this.state.profiles, ...Object.fromEntries(profiles.map((p: any) => [p.id, p])) } });
  }
  private async recoverOpenLocalMatch(id:string):Promise<boolean> {
    const token=this.selection,guard=this.capture();
    await this.reloadData();guard();
    if(token!==this.selection||this.state.selectedMatch?.id!==id)return false;
    if(this.data.local[id])return true;
    // An old rendered snapshot cannot supply a save or a multiplayer match ID.
    this.clearMatch();
    return false;
  }
  async refreshLocalMatchFromStorage(changedKey?:string|null) {
    const match=this.state.selectedMatch;
    const owner=this.identity(),repository=this.repository;
    if(!match?.localMode||repository.deviceTurns(owner))return;
    if(changedKey!==undefined&&changedKey!==null&&changedKey!==repository.key(owner))return;
    const guard=this.capture(),token=this.selection;
    const data=await repository.read(owner);
    guard();if(token!==this.selection||this.state.selectedMatch?.id!==match.id)return;
    const current=this.data.local[match.id],saved=data.local[match.id];
    if(saved&&(!current||localRevision(saved)>localRevision(current)||
      (localRevision(saved)===localRevision(current)&&saved.move_count>current.move_count)))this.publishData(data);
  }
  async refreshMatch(expectedSelection?: number) {
    await this.flushDeviceTurns();
    if (expectedSelection !== undefined && expectedSelection !== this.selection) return;
    const selected = this.state.selectedMatch; if (!selected) return;
    const guard = this.capture(); const token = this.selection;
    const stillSelected = () => token === this.selection && this.state.selectedMatch?.id === selected.id;
    const usesSharedSave = !!selected.localMode && !this.repository.deviceTurns(this.identity());
    if (usesSharedSave) {
      // A browser tab can see a newer device turn even while a cloud request is pending.
      await this.reloadData(); guard(); if (!stillSelected()) return;
    }
    if(this.state.account?.account_type!=='club'){
      this.startOfflineDownloads();
      await this.claimDailyLogin().catch(() => {}); guard(); if (!stillSelected()) return;
    }
    if(this.data.creations?.[selected.id]) {
      await this.sync(undefined,selected.id).catch(()=>{});guard();
      await this.reloadData();guard();
      if(this.data.creations?.[selected.id])return;
    }
    if (selected.localMode || this.data.local[selected.id]) {
      if (!this.data.local[selected.id] && !await this.recoverOpenLocalMatch(selected.id)) return;
      if (!this.localOnly && this.state.account && isOnline()) {
        await this.sync(undefined,selected.id).catch(() => {}); guard();
        if (this.data.local[selected.id] && !needsCloudSave(this.data.local[selected.id]) && !this.data.conflicts[selected.id]) {
          try {await this.read(`/matches/${encodeURIComponent(selected.id)}`);}
          catch(error) {
            guard();
            if(error instanceof ApiError && error.status===404)await this.archiveMatch(selected.id,{deleted:true,onlySynced:true});
          }
          guard();
        }
      }
      await this.reloadData(); return;
    }
    let match: Match;
    if (this.data.queues[selected.id]?.length) { await this.sync().catch(() => {}); guard(); match = this.data.responses[`/matches/${selected.id}`] || selected; }
    else if (selected.match_kind === 'multiplayer' && selected.status === 'waiting_for_players' && !selected.random_opponent) {
      try {
        const waiting = await this.readMatchForOpen(selected.id,stillSelected);
        if (!waiting || !stillSelected()) return;
        match = await this.cache(`/matches/${encodeURIComponent(selected.id)}`, waiting);
      } catch (error) {
        guard();
        if (!stillSelected() || deletedMatch(this.data,selected.id)) return;
        if (!(error instanceof MatchNoLongerExistsError)) throw error;
        this.clearMatch();
        const warningSelection = this.selection;
        await this.purgeMissingMatch(selected.id);
        guard();
        if (warningSelection === this.selection && !deletedMatch(this.data,selected.id)) {
          this.patch({missingMatchWarning:{id:selected.id,message:error.message}});
        }
        return;
      }
    }
    else {
      try {
        match = await this.read(`/matches/${encodeURIComponent(selected.id)}`);
      } catch (error) {
        guard();
        if (error instanceof ApiError && error.status === 404) {
          if (!stillSelected() || deletedMatch(this.data,selected.id)) return;
          if (selected.random_opponent && selected.status === 'waiting_for_players') {
            ++this.matchIndexRevision;
            await this.archiveMatch(selected.id, {deleted:true, hidePermanently:false});
          }
        }
        throw error;
      }
    }
    await this.reloadData();guard(); if (!stillSelected() || removedSavedMatch(this.data,selected.id)) return;
    this.patch({ selectedMatch: this.decorate(match) });
    const game = await this.loadSelectedGame(token,match.game_id,match.game_version,match.localMode?undefined:match.id);
    if (!game) return;
    await this.reloadData();guard(); if (!stillSelected() || this.state.selectedMatch?.game_version !== match.game_version || removedSavedMatch(this.data,selected.id)) return;
    this.patch({ game, selectedGameId: game.id }); await this.loadProfiles().catch(() => {}); guard(); if (!stillSelected()) return;
    await this.recoverPresentation(match, selected).catch(() => {});
    if (match.status !== selected.status || match.token_pot !== selected.token_pot || !equal(match.token_payouts, selected.token_payouts)) await this.refreshProfile().catch(() => {});
  }
  private pinnedGame(id: string, version?: number, matchId?: string, prefetched?:Promise<Game|undefined>, openingBoard=false, requireOnline=false): Promise<Game> {
    const generation=this.generation,owner=this.identity(),prepared=this.preparedPackage;
    const online=!this.localOnly&&isOnline();
    if (requireOnline && id!==bundled.id && !online) {
      return Promise.reject(new Error(copyText('Connect to the internet to start a new match.')));
    }
    // Reuse artwork on polls. A package prepared offline gets another
    // chance to pick up current display settings when the device reconnects.
    if(version!==undefined&&prepared?.generation===generation&&prepared.owner===owner&&
      prepared.game.id===id&&prepared.game.version===version&&this.exactPackage(id,version)&&
      (prepared.online||!online||id===bundled.id))
      return Promise.resolve(localizeGame(prepared.game));
    const key=JSON.stringify([generation,this.state.baseUrl,owner,id,version,matchId]);
    const current=this.pendingPackages.get(key);
    if(current){
      if(openingBoard)current.priority.foreground=true;
      if (!requireOnline || id===bundled.id) return current.promise;
      // A details request may fall back to its cache. Share its download
      // only if the server confirmed the package.
      const guard = this.capture();
      return current.promise.then(game => {
        guard();
        const fallback = current.freshness.fallback;
        if (!fallback) return game;
        if (current.freshness.required) throw fallback.error;
        return this.pinnedGame(id, version, matchId, prefetched, openingBoard, true);
      });
    }
    const priority={foreground:openingBoard};
    const freshness:PackageFreshness={required:requireOnline};
    const promise=this.loadPinnedGame(id,version,matchId,prefetched,priority,false,freshness).then(game=>{
      if(this.generation===generation&&this.identity()===owner)this.preparedPackage={generation,owner,game,online};
      return game;
    }).finally(()=>this.pendingPackages.delete(key));
    this.pendingPackages.set(key,{promise,priority,freshness});
    return requireOnline ? promise.then(game => {
      if (freshness.fallback) throw freshness.fallback.error;
      return game;
    }) : promise;
  }
  private async loadSelectedGame(token: number, id: string, version?: number, matchId?: string, prefetched?: Promise<Game|undefined>, openingBoard=false, fromLink=false): Promise<Game|undefined> {
    const guard = this.capture();
    try {
      if (fromLink && id !== bundled.id && id.length <= 64 && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)) {
        try { return await this.loadPinnedGame(id, undefined, undefined, undefined, false, true); }
        catch (error) {
          guard();
          if (!(error instanceof ApiError) || error.status !== 404) throw error;
          // Older links may contain an ID with the same syntax as a code.
        }
      }
      return await this.pinnedGame(id,version,matchId,prefetched,openingBoard);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 404) throw error;
      guard();
      if (token === this.selection && (!matchId || this.state.selectedMatch?.id === matchId)) {
        this.clearGame();
        this.patch({error:error.detail?.retired
          ? copyText('{game} was removed from the catalog. Choose another game.', {game:error.detail.name})
          : copyText('This game is unavailable. Open it again to retry, or choose another game.')});
      }
      return undefined;
    }
  }
  private async loadPinnedGame(id: string, version?: number, matchId?: string, prefetched?:Promise<Game|undefined>, priority:RequestPriority=false, byCode=false, freshness?:PackageFreshness): Promise<Game> {
    if (id === bundled.id) {
      const game = version === undefined ? bundled : bundledPackage(id, version);
      if (game) return localizeGame(game as Game);
    }
    const guard = this.capture();
    const path = byCode ? `/games/by-code/${encodeURIComponent(id)}`
      : version === undefined ? `/games/${encodeURIComponent(id)}` : `/games/${encodeURIComponent(id)}/versions/${version}`;
    const matchesReference = (value: Game) => byCode ? value?.game_code === id : value?.id === id;
    const cached = version !== undefined && isValidDownloadedGame(this.data.responses[path],id,version);
    let game: Game;
    if (cached) {
      game = await this.cached(path);
      // Match display settings are game-wide. Refresh them independently
      // of the immutable rules package, and keep the download usable offline.
      if (!this.localOnly && isOnline() && Date.now() >= this.retryAfter) {
        const displayPath = `/games/${encodeURIComponent(id)}/match-display`;
        const display = await this.api.request('GET',displayPath,undefined,this.state.account,
          undefined,false,1000,priority).catch(() => undefined);
        guard();
        if (display?.game_id === id && Object.hasOwn(display, 'match_display') &&
            !equal(game.match_display, display.match_display)) {
          game = {...game, match_display: display.match_display};
          await this.cache(path,game);
        }
      }
    } else {
      // Verify identity and completeness before saving: a partial response or a
      // different version must never become an immutable offline package.
      try {
        if (this.localOnly || !isOnline() || (!freshness?.required && Date.now() < this.retryAfter)) throw new TypeError('Offline');
        const candidate=prefetched ? await prefetched : undefined;
        guard();
        if (candidate && version!==undefined && isValidDownloadedGame(candidate,id,version)) game=candidate;
        else try { game = await this.request('GET',path,undefined,undefined,undefined,priority); }
        catch (error) {
          guard();
          // A catalog withdrawal does not hide the package needed to watch an
          // existing public match. This route returns only that pinned version.
          if (!(error instanceof ApiError) || error.status !== 404 || !matchId || version === undefined) throw error;
          game = await this.request('GET',`/matches/${encodeURIComponent(matchId)}/game`,undefined,undefined,undefined,priority);
        }
        guard();
        this.retryAfter = 0;this.patch({network:isOnline()});
      } catch (error) {
        guard();if (error instanceof ApiError && error.status < 500) throw error;
        // A server error opening a catalog entry can be specific to that
        // game. Keep Back to games and other downloads available immediately.
        // Transport failures and pinned match downloads retain their backoff.
        if (version !== undefined || !(error instanceof ApiError)) {
          this.retryAfter = Date.now()+10000;this.patch({network:false});
        }
        // Older installs may only have the code in the cached detail package.
        const savedDetail = byCode ? Object.entries(this.data.responses).find(([key, value]) =>
          value?.game_code === id && typeof value.id === 'string' &&
          key === `/games/${encodeURIComponent(value.id)}` &&
          isValidDownloadedGame(value,value.id,value.version)) : undefined;
        const cachedPath = savedDetail?.[0] ?? path;
        const previous = this.data.responses[cachedPath];
        if (!matchesReference(previous) || !isValidDownloadedGame(previous,previous?.id,version ?? previous?.version)) {
          if (byCode && !(error instanceof ApiError)) return this.pinnedGame(id);
          throw error;
        }
        game = await this.cached(cachedPath);guard();
        if (freshness) freshness.fallback = {error};
      }
      if (version === undefined && game?.deleted === true) throw new ApiError(404, 'Game not found', {retired:true, name:game.name});
      if (!game?.declarative_ui) throw new Error('This game uses an earlier renderer. Open a current game to play.');
      if (!matchesReference(game) || !isValidDownloadedGame(game,game.id,version ?? game.version)) throw new Error('The downloaded game package is incomplete or has the wrong version.');
    }
    const packagePath=byCode ? `/games/${encodeURIComponent(game.id)}` : path;
    if (!cached) await this.cache(packagePath,game);
    await this.rememberMatchGame(game);
    const exactPath=`/games/${game.id}/versions/${game.version}`;
    if (!cached && packagePath !== exactPath) await this.cache(exactPath, game);
    // The player can switch languages while these storage writes are pending.
    return localizeGame(game);
  }
  async selectGame(id: string, fromLink = false) {
    this.patch({missingMatchWarning:undefined});
    this.requestedLink={kind:'game',id,fromLink};
    const token = ++this.selection; const guard = this.capture(); const owner = this.identity();
    this.repository.protectGame(owner,id);
    // Clear the previous match before any await. A restored match must never be
    // displayed with the unrelated package requested by an incoming game URL.
    this.patch({ selectedMatch: null, selectedGameId: id, selectedGameLoading: true, game: null, history: null, replayIndex: null });
    try {
      // Remembering the last open view is optional. A full device must still
      // display downloaded content without discarding saved games or moves.
      try { await this.repository.mutate(owner, data => { guard(); if (token === this.selection) data.selectedId = null; },{optionalCache:true}); }
      catch (error) { guard(); reportCacheFailure('selection',error); }
      guard(); if (token !== this.selection) return;
      const game = await this.loadSelectedGame(token,id,undefined,undefined,undefined,false,fromLink); guard();
      if (game && token === this.selection) {
        this.repository.protectGame(owner,game.id);
        this.patch({ selectedGameId: game.id, game });
        return game;
      }
    } finally {
      if (token === this.selection) this.patch({ selectedGameLoading: false });
    }
  }
  private async rememberAttribution(url:string){
    const target=playerLink(url,this.state.baseUrl);
    this.requestedLink=target&&(target.kind==='match'||target.kind==='invite'||target.kind==='game')
      ? {kind:target.kind,id:target.id,fromLink:target.kind==='game'} : null;
    if(target?.kind!=='user'||!this.state.account)await rememberUrlAttribution(url,this.state.baseUrl,this.state.accounts);
  }
  async openInvite(token: string, {joinSignedIn = false} = {}) {
    this.patch({missingMatchWarning:undefined});
    const knownMatch = this.inviteMatchIds.get(token);
    if (knownMatch && deletedMatch(this.data,knownMatch)) return null;
    this.requestedLink={kind:'invite',id:token};
    const guard = this.capture(), selection = ++this.selection;
    const local = Object.values(this.data.local).find(match => match.invite_code === token);
    if (local) {
      await this.selectMatch(local.id, undefined, local, false);
      return null;
    }
    if (!isOnline()) {
      await this.reloadData(); guard();
      if (selection !== this.selection) return null;
      const saved = Object.values(this.data.local).find(match => match.invite_code === token)
        ?? Object.entries(this.data.responses).find(([path, match]) =>
          /^\/matches\/[^/]+$/.test(path) && match?.invite_code === token)?.[1] as Match | undefined;
      if (saved) {
        await this.selectMatch(saved.id, undefined, saved, false, true);
        return null;
      }
    }
    const preview = await this.request('GET', `/invites/${encodeURIComponent(token)}`,undefined,true).catch(error=>{
      guard(); if(selection===this.selection && !(knownMatch && deletedMatch(this.data,knownMatch)))throw error;
      return null;
    });
    guard(); if (!preview || selection !== this.selection || deletedMatch(this.data,preview.match.id)) return null;
    this.inviteMatchIds.set(token,preview.match.id);
    if (joinSignedIn && this.state.account && preview.usable) {
      // The accepted result contains the board. Loading the preview first
      // would put package, storage and presentation work ahead of the join.
      const match = await this.acceptInvite(token, preview.match);
      guard();
      return match ? {...preview, match, joined:true} : null;
    }
    await this.selectMatch(preview.match.id, token, preview.match); guard();
    return preview;
  }
  async acceptInvite(token:string, preview?: Match):Promise<Match|null>{
    const key=JSON.stringify([this.generation,this.state.baseUrl,this.state.account?.id,token]);
    const knownMatch=this.inviteMatchIds.get(token);
    if(knownMatch && deletedMatch(this.data,knownMatch))return null;
    const previous=this.inviteAcceptance?.key===key?this.inviteAcceptance:null;
    if(previous?.selection===this.selection)return previous.pending;
    // Reopening the link supersedes the old selection but can use its join response.
    const response=previous?.response??this.request('POST', `/invites/${encodeURIComponent(token)}/accept`);
    const pending=this.acceptInviteNow(token,response,preview);
    this.inviteAcceptance={key,selection:this.selection,response,pending};
    try{return await pending;}finally{if(this.inviteAcceptance?.pending===pending)this.inviteAcceptance=null;}
  }
  private async acceptInviteNow(token: string, response: Promise<Match>, preview?: Match) {
    this.patch({missingMatchWarning:undefined});
    const guard = this.capture(), selection = ++this.selection;
    const knownMatch=this.inviteMatchIds.get(token);
    const current=()=>{guard();return selection===this.selection && !(knownMatch && deletedMatch(this.data,knownMatch));};
    const match = await response.catch(async error=>{
      if(!current())return null;
      if(preview && this.state.selectedMatch?.id !== preview.id){
        // Restore the lobby on a failed direct join. After a conflict the
        // server may have a newer board than the invitation preview.
        const fallback = error instanceof InvitationStateConflict ? undefined : preview;
        const opening = this.selectMatch(preview.id, token, fallback, false);
        const fallbackSelection = this.selection;
        if(this.inviteAcceptance?.response===response)this.inviteAcceptance.selection=fallbackSelection;
        await opening.catch(() => {});
        guard();
        if(fallbackSelection === this.selection && !deletedMatch(this.data,preview.id))throw error;
      }else{
        await this.refreshAfterInvitationConflict(error,selection,knownMatch);
        if(current())throw error;
      }
      return null;
    });
    if (!match || !current() || deletedMatch(this.data,match.id)) return null;
    const opening=this.selectMatch(match.id,token,match);
    const acceptedSelection=this.selection;
    if(this.inviteAcceptance?.response===response)this.inviteAcceptance.selection=acceptedSelection;
    await opening; guard();
    return acceptedSelection===this.selection && !deletedMatch(this.data,match.id) ? match : null;
  }
  private async readMatchForOpen(id: string, current:()=>boolean, trackOpen?: boolean): Promise<Match | undefined> {
    const path = `/matches/${encodeURIComponent(id)}`;
    try { return await this.read(path, true, trackOpen, false); }
    catch (error) {
      if (!isMatchNotFound(error)) throw error;
    }
    if(!current())return;
    try { return await this.read(path, false, trackOpen, false); }
    catch (error) {
      if (!isMatchNotFound(error)) throw error;
      throw new MatchNoLongerExistsError();
    }
  }
  async selectMatch(id: string, inviteToken?: string, initialMatch?: Match,trackOpen=true,alreadyHydrated=false) {
    if(deletedMatch(this.data,id))return;
    this.patch({missingMatchWarning:undefined});
    this.requestedLink=inviteToken?{kind:'invite',id:inviteToken}:{kind:'match',id};
    if (inviteToken) this.inviteMatchIds.set(inviteToken,id);
    const token = ++this.selection; const guard = this.capture();
    const current=()=>{guard();return token===this.selection && !deletedMatch(this.data,id);};
    if(!alreadyHydrated)await this.reloadData();
    if(!current())return;
    if(removedSavedMatch(this.data,id))throw new RemovedSavedMatchError();
    // A regular login gets a 404 for a reserved club seat. Do not mistake
    // that denial for deletion and purge the player's retained move.
    if(legacyClubSave(this.data,id,this.state.account))throw new Error('Sign in to Clubs to continue.');
    const matchPath=`/matches/${encodeURIComponent(id)}`;
    // Both endpoints enforce the viewer's access. A known match already tells
    // us which immutable package to reuse from the offline cache.
    const prefetched = !initialMatch && !this.data.local[id] && !this.data.responses[matchPath]
      && !this.data.creations?.[id] && !this.localOnly && isOnline() && Date.now()>=this.retryAfter
      ? this.request('GET',matchPath+'/game',undefined,undefined,undefined,true).catch(()=>undefined) : undefined;
    let fetched: Match | undefined;
    try {
      fetched = initialMatch || this.data.local[id] || (this.data.creations?.[id] ? this.data.responses[matchPath] : await this.readMatchForOpen(id,current,trackOpen));
    } catch(error) {
      if(!current())return;
      if(!(error instanceof MatchNoLongerExistsError))throw error;
      if(this.state.selectedMatch?.id===id)this.clearMatch();
      const warningSelection=this.selection;
      const stillOpening=()=>{guard();return warningSelection===this.selection && !deletedMatch(this.data,id);};
      try { await this.purgeMissingMatch(id); }
      catch (purgeError) { if(stillOpening())throw purgeError; return; }
      if(!stillOpening())return;
      if(this.state.selectedMatch)this.clearMatch();
      this.patch({missingMatchWarning:{id,message:error.message}});
      throw error;
    }
    if(!current() || !fetched)return;
    if(fetched.club_match && this.state.account?.account_type!=='club')throw new Error('Sign in to Clubs to continue.');
    const candidate=fetched;
    let board=candidate;
    let match = this.data.local[id] || candidate;
    let retired=false;
    try { await this.repository.mutate(this.identity(), data => { if (current()) {
      if(deletedMatch(data,id)){retired=true;return;}
      if(removedSavedMatch(data,id))throw new RemovedSavedMatchError();
      const saved = data.responses[matchPath];
      // The device may already know a newer board that did not fit in storage.
      const observed = this.data.responses[matchPath];
      board = observed && newerMatch(observed,candidate) ? observed : candidate;
      if(saved && (data.queues[id]?.length || data.conflicts[id] || newerMatch(saved,board)))board=saved;
      data.selectedId = id;
      if(!data.local[id] || initialMatch?.single_player_state)data.responses[matchPath]=board;
      match = hydrateSinglePlayer(data,board) ?? data.local[id] ?? board;
    } },{optionalCache:true}); }
    catch (error) {
      if(!current())return;
      if(error instanceof RemovedSavedMatchError)throw error;
      const observed = this.data.responses[matchPath];
      // The reload after loading the game would otherwise restore the older
      // durable board and discard the match we just opened.
      if(!retired && (!this.data.local[id] || initialMatch?.single_player_state)
        && !equal(board,observed) && !(observed && newerMatch(observed,board))){
        this.rememberVolatile(matchPath,board,observed);
      }
      reportCacheFailure('selection',error);
    }
    if(!current() || retired)return;
    const packageMatches = this.state.game?.id === match.game_id && this.state.game.version === match.game_version;
    // A denied open leaves the previous board and its Join action in place.
    if (inviteToken) this.selectedInvite = {matchId: id, token: inviteToken};
    else if (this.selectedInvite?.matchId !== id) this.selectedInvite = null;
    this.patch({ selectedMatch: this.decorate(match), game: packageMatches ? this.state.game : null, selectedGameId: match.game_id, replayIndex: null, history: null });
    this.repository.protectGame(this.identity(),match.game_id,match.game_version);
    const game = await this.loadSelectedGame(token,match.game_id,match.game_version,match.localMode?undefined:match.id,prefetched,true).catch(error=>{
      if(current())throw error;
    });
    if (!game) return;
    await this.reloadData();if (!current() || this.state.selectedMatch?.game_version !== match.game_version || removedSavedMatch(this.data,id)) return;
    this.patch({ game, selectedGameId: game.id });
    // Invitation previews and unsent lobbies can proceed while names and avatars load.
    const profiles = this.loadProfiles().catch(() => {});
    if (!inviteToken && !this.data.creations?.[id]) await profiles;
    if (token === this.selection) await this.recoverPresentation(match).catch(() => {});
  }
  clearMatch() { this.requestedLink=null;this.selectedInvite = null; ++this.selection; this.patch({ missingMatchWarning:undefined, selectedMatch: null, matchLinkLoading: false, selectedGameLoading: false, history: null, replayIndex: null }); void this.repository.mutate(this.identity(), data => { data.selectedId = null; },{optionalCache:true}).catch(error => reportCacheFailure('selection',error)); }
  clearGame() { this.clearMatch(); this.repository.protectGame(this.identity(),null);this.patch({ selectedGameId: null, game: null }); }
  private writeSelection(id:string,guard:()=>void) {
    const write=this.accountSelectionWrites.then(async()=>{
      guard();const previous=this.identity(),base=this.state.baseUrl;
      await this.writeCurrentAccount(id,base);
      try{guard();}catch(error){
        // A closed sign-in form must not leave a late persisted selection.
        // Newer switches/logout wait behind this rollback and write last.
        await this.writeCurrentAccount(previous,base).catch(()=>{});throw error;
      }
    });
    this.accountSelectionWrites=write.catch(()=>{});return write;
  }
  private async unlinkLogin(kind: string, identifier: string) {
    const account = this.state.account, guard = this.capture();
    if (!account) throw new Error('Log in first');
    const result = await this.request('POST', '/auth/unlink', {kind, identifier});
    guard();
    if (!Array.isArray(result.linked_accounts)) throw new Error('Invalid account response');
    const fields = {linked: result.linked_accounts, linked_accounts: result.linked_accounts, is_verified: result.is_verified};
    const accounts = this.state.accounts.map(a => a.id === account.id ? {...a, ...fields} : a);
    this.patch({accounts, account: {...this.state.account!, ...fields},
      profile: this.state.profile && {...this.state.profile, is_verified: result.is_verified}});
    try { await saveAccounts(accounts, this.state.baseUrl); }
    catch { guard(); this.patch({storageError: copyText('Login removed. This device could not save the change.')}); }
  }

  private async resolveLink(action: 'keep' | 'switch' | 'merge') {
    const {pendingLink, account} = this.state;
    if (!account || !pendingLink) return;
    const body = {ticket: pendingLink.merge_ticket, action};
    if (action === 'keep') {
      this.patch({pendingLink: null});
      // Dismissing works offline too. Unused tickets expire on the server.
      void this.request('POST', '/auth/link/resolve', body).catch(() => {});
      return;
    }
    const response = await this.request('POST', '/auth/link/resolve', body);
    if (this.state.pendingLink !== pendingLink) return;
    await this.saveLogin(response, undefined, action === 'switch');
  }

  private async saveLogin(response: any, intentGuard?:()=>void, signOutPrevious = false) {
    if(response?.account_type==='club')throw new Error('Sign in to Clubs separately.');
    let selectionCommitted=false;
    const sessionGuard = this.capture(),guard=()=>{sessionGuard();if(!selectionCommitted)intentGuard?.();};guard();
    if (this.state.account && response?.merge_ticket) {
      const {merge_ticket, display_name, token_balance} = response;
      this.patch({pendingLink: {merge_ticket, display_name, token_balance}});
      return false;
    }
    const matchAttribution=await this.attribution();guard();
    const id = response.user_id || response.id; if (!id || !response.password) throw new Error('Invalid account response');
    const {tokens_credited = 0, token_credit_total, ...credentials} = response;
    const account: Account = { ...withoutPersonalReferral(credentials), id, linked: response.linked_accounts ?? response.linked ?? [] };
    // Switching signs out the previous account without transferring any of
    // its local matches, queued moves or credentials into the new account.
    const previous = this.state.account;
    const signOut = (a: Account) => signOutPrevious && previous &&
      (a.canonical_user_id || a.id) === (previous.canonical_user_id || previous.id);
    const merged = signOutPrevious ? null : response.merged_from_user_id;
    const sourceIds = [...new Set([merged, ...(merged && previous ? [previous.id] : []), ...(!this.state.account ? ['visitor'] : [])].filter((value): value is string => typeof value === 'string' && !!value && value !== id))];
    // This durable write precedes removing an alias from either account index.
    // A failed write leaves the old login and every original namespace intact.
    try { await this.repository.preserveMergedAccounts(id, sourceIds); } catch (error) { guard(); this.patch({ storageError: 'Linked account data could not be copied. The previous account remains selectable and its saved games and pending actions were kept.' }); throw error; }
    guard();
    const accounts = [...this.state.accounts.filter(a => a.id !== id && !sourceIds.includes(a.id) && !signOut(a)), account];
    try {
      if (sourceIds.length) {
        // Keep aliases during the two-key credential/index commit. Failure at
        // any point leaves them selectable until the next successful login.
        await saveAccounts([...this.state.accounts.filter(a => a.id !== id), account], this.state.baseUrl); guard(); await this.writeSelection(id,guard);selectionCommitted=true;guard();await saveAccounts(accounts, this.state.baseUrl);
      } else { await saveAccounts(accounts, this.state.baseUrl); guard(); await this.writeSelection(id,guard);selectionCommitted=true; }
    } catch (error) {
      guard();
      if (sourceIds.length) { this.patch({ storageError: 'Linked credentials could not be saved. Previous account entries and their saved data remain available.' }); throw error; }
      this.patch({ storageError: 'Credentials could not be saved on this device. Keep the app open to retain this online session.' });
    }
    guard();this.patch({ accounts });await this.switchAccount(id,undefined,matchAttribution,{amount:tokens_credited,total:token_credit_total});
  }
  async switchAccount(id: string,intentGuard?:()=>void,loginAttribution?:MatchAttribution,loginCredit?: {amount: number; total?: number}) {
    intentGuard?.();
    const account = this.state.accounts.find(a => a.id === id); if (!account) throw new Error('Account not found on this device');
    const gameLink=!this.state.account&&this.requestedLink?.kind==='game'?this.requestedLink:null;
    const matchLink=!this.state.account&&this.requestedLink?.kind==='match'?this.requestedLink:null;
    this.api.clearRefreshCache();
    this.localTurnFeedback = null;
    const transition = ++this.generation; ++this.selection; this.refreshPromise = null; this.syncPromise = null; this.notificationPromise = null; this.dismissedNotificationIds.clear(); this.deliveredChatNotifications.clear(); this.notificationPromptClaim = null; this.observations.clear();
    const current=()=>{if(transition!==this.generation)throw new AccountScopeChangedError();intentGuard?.();};
    await this.writeSelection(id,current).catch(()=>{});current();
    const target=loginAttribution??await newAccountAttribution(this.state.accounts);current();
    const switching = this.state.account?.id !== id;
    const { ready, baseUrl, accounts, authConfig, locale, storageError, presentation } = this.state;
    this.unknownOnlineMoves.clear(); this.sendingMoves.clear(); this.retryingMatches.clear(); this.deletingMatches.clear();
    // Keep the requested destination visible while the new account loads its
    // own data. The account reset clears the visitor's match and game data.
    const pendingGame = this.requestedLink === gameLink ? gameLink : null;
    const pendingMatch = !!matchLink&&this.requestedLink===matchLink&&target.invite_match_id===matchLink.id;
    this.data = emptyAccountData();
    this.patch({ ...initial(), ready, baseUrl, accounts, authConfig, account, accountGeneration: transition, locale, storageError, presentation, missingMatchWarning:undefined, matchRowCounts:undefined,
      network: !this.localOnly && isOnline(), selectedGameId: pendingGame?.id ?? null, selectedGameLoading: !!pendingGame,
      matchLinkLoading: pendingMatch });
    if (loginCredit) this.observeCredits(id, loginCredit.amount, loginCredit.total);
    this.backUpCurrentLogin(account, switching);
    const guard = this.capture();
    try {
      await this.reloadData(); guard();
      this.patch({ games: savedList(this.data.responses['/games']), myMatches: savedList(this.data.responses['/matches']), savedGames: savedList<Game>(this.data.responses[listPaths.savedGames]).map(localizeGame), ...cachedCarousels(this.data.responses, true) }); await this.refresh(); guard();
      const linkCompleted = await this.completeLinkLogin(target);guard();
      if(pendingGame&&this.requestedLink===pendingGame){await this.selectGame(pendingGame.id,pendingGame.fromLink);guard();}
      const latest=await newAccountAttribution(this.state.accounts);guard();
      if(linkCompleted&&equal(latest,target))await forgetMatchAttribution();
    } finally {
      if(pendingGame&&transition===this.generation&&this.requestedLink===pendingGame)this.patch({selectedGameLoading:false});
      if(pendingMatch&&transition===this.generation)this.patch({matchLinkLoading:false});
    }
  }
  private async acceptChatInvite(code: string): Promise<string | null> {
    const ownInvite = () => {
      this.actions.notifyStatus(copyText('You can’t invite yourself. Send this link to a friend instead.'));
      return null;
    };
    if (code === this.state.profile?.user_code || code === this.state.account?.user_code) return ownInvite();

    // The profile may still be loading, or the link may use a merged account's code.
    const path = '/friends/' + encodeURIComponent(code);
    try {
      const sender = await this.request('POST', path).catch(error => {
        // An OTA update can reach the app before the matching server release.
        if (!(error instanceof ApiError) || error.status !== 405) throw error;
        return this.request('PUT', path);
      });
      return sender.self_invite || sender.id === this.turnIdentity() ? ownInvite() : sender.id;
    } catch (error) {
      if (error instanceof ApiError && error.status === 400 && error.code === 'choose_another_player_code') return ownInvite();
      throw error;
    }
  }
  private async completeLinkLogin(target:MatchAttribution){
    const guard=this.capture();
    try{
      if(target.invite_user_code){
        await this.acceptChatInvite(target.invite_user_code);
      }else if(target.invite_token){
        const token=target.invite_token,active=this.requestedLink?.kind==='invite'&&this.requestedLink.id===token;
        if(active){
          // The App may already be accepting the same invitation. Share that
          // request, and finish the handoff even when its React effect is absent.
          const selected=this.state.selectedMatch,ownIds=[this.state.account?.id,this.state.account?.canonical_user_id,this.state.profile?.id];
          if(!(this.selectedInvite?.token===token&&selected?.players.some(player=>player.active!==false&&ownIds.includes(player.user_id))))await this.acceptInvite(token);
        }else{
          const matchId=this.inviteMatchIds.get(token);
          if(matchId){const match=await this.read(`/matches/${encodeURIComponent(matchId)}`,true,false);guard();if(this.requestedLink?.kind==='match'&&this.requestedLink.id===matchId)await this.selectMatch(matchId,undefined,match,false);}
          else await this.request('GET',`/invites/${encodeURIComponent(token)}`,undefined,false);
        }
      }else if(target.invite_match_id){
        const id=target.invite_match_id,match=await this.read(`/matches/${encodeURIComponent(id)}`,true,false);guard();
        // Account selection can happen before the anonymous detail fetch has
        // completed. Restore the requested target, not just rendered state.
        if(this.requestedLink?.kind==='match'&&this.requestedLink.id===id)await this.selectMatch(id,undefined,match,false);
      }
      return true;
    }catch(error){
      guard();
      // Clear invalid links, but keep a chat invite if the request can be retried.
      return !target.invite_user_code || error instanceof ApiError && [400,403,404,422].includes(error.status);
    }
  }
  async logout(id = this.state.account?.id) {
    const accounts = this.state.accounts.filter(a => a.id !== id);
    if(id!==this.state.account?.id){const guard=this.capture();await saveAccounts(accounts,this.state.baseUrl);guard();this.patch({accounts});return;}
    this.api.clearRefreshCache();
    this.localTurnFeedback = null;
    const transition = ++this.generation; ++this.selection; this.refreshPromise = null; this.syncPromise = null; this.notificationPromise = null; this.dismissedNotificationIds.clear(); this.deliveredChatNotifications.clear(); this.notificationPromptClaim = null; this.observations.clear();
    const guard=()=>{if(transition!==this.generation)throw new AccountScopeChangedError();};
    const warning=()=>{guard();this.patch({storageError:'Device storage could not be updated. This session was logged out; saved credentials may remain on this device.'});};
    forgetLogin(this.state.baseUrl);
    await saveAccounts(accounts,this.state.baseUrl).catch(warning);guard();
    // Follow any older selection write; it must not resurrect another login.
    await this.writeSelection('visitor',guard).catch(warning);guard();const { ready, baseUrl, authConfig, locale,storageError,presentation } = this.state;
    this.unknownOnlineMoves.clear(); this.sendingMoves.clear(); this.retryingMatches.clear(); this.deletingMatches.clear();
    this.data = emptyAccountData(); this.patch({ ...initial(), ready, baseUrl, accounts,authConfig, authConfigReady:true, locale,storageError, presentation, missingMatchWarning:undefined, matchRowCounts:undefined, network: !this.localOnly && isOnline() }); await this.reloadData();guard();this.patch(cachedCarousels(this.data.responses, false));await this.refresh();guard();
  }
  private async attribution(): Promise<MatchAttribution> {if(this.bootstrapPromise&&!this.state.ready)await this.bootstrapPromise;return newAccountAttribution(this.state.accounts);}
  private async signupAttribution():Promise<MatchAttribution> {
    const saved=await this.attribution();
    return (typeof location!=='undefined'&&appLoginAttribution(location.href,this.state.baseUrl,this.state.accounts))||saved;
  }
  async guest(name: string,intentGuard?:()=>void) { const guard = this.capture();intentGuard?.(); const attribution = await this.signupAttribution(); guard();intentGuard?.(); const result = await this.api.request('POST', '/users', { display_name: name.trim() || 'Player', locale: getLocale(), ...attribution }); guard();intentGuard?.(); return this.saveLogin(result,intentGuard); }
  async requestCode(method: 'email' | 'phone', value: string, delivery = 'sms', country?: CountryCode) {
    if(method==='email')return this.api.request('POST','/auth/email/start',{email:value});
    const guard=this.capture();
    const {phoneLoginNumber}=await loadPhoneLogin();
    guard();
    const number=phoneLoginNumber(value,country);
    if(!number)throw new Error(copyText('Enter a valid phone number. For another country, include + and the country code.'));
    const result=await this.api.request('POST','/auth/phone/start',{phone_number:number,delivery_method:delivery});
    return {...result,phone_number:number};
  }
  async verifyCode(method: 'email' | 'phone', verificationId: string, code: string, name?: string, link = false,intentGuard?:()=>void) { const guard = this.capture();intentGuard?.();const account = this.state.account; const attribution = await this.signupAttribution(); guard();intentGuard?.(); const result = await this.api.request('POST', `/auth/${method}/verify`, { verification_id: verificationId, code, ...(name ? { display_name: name } : {}), ...attribution }, link ? account : null); guard();intentGuard?.(); return this.saveLogin(result,intentGuard); }
  async google(idToken: string, link = false,intentGuard?:()=>void) { const guard = this.capture();intentGuard?.(); const account = this.state.account; const attribution = await this.signupAttribution(); guard();intentGuard?.(); const result = await this.api.request('POST', '/auth/google', { id_token: idToken, ...attribution }, link ? account : null); guard();intentGuard?.(); return this.saveLogin(result,intentGuard); }
  async browserLogin(link = false,intentGuard?:()=>void,verifiedOnly=false) {
    if (this.localOnly) throw new Error('This test launch runs entirely on this device.');
    const guard = this.capture();intentGuard?.(); const previous = this.state.account;
    const attribution = await this.attribution(); guard();intentGuard?.();
    let response = await this.loginBrowser(this.state.baseUrl, attribution); guard();intentGuard?.();
    const id = response.user_id || response.id;
    if (!id || typeof response.password !== 'string' || !response.password) throw new Error('Invalid browser account response');
    const linked=response.linked_accounts??response.linked;
    if(verifiedOnly&&(!Array.isArray(linked)||!linked.length))throw new Error(copyText('Use a verified login in your browser to continue.'));
    if (link && previous && (previous.canonical_user_id || previous.id) !== id) {
      response = await this.request('POST', '/auth/link/browser', {user_id: id, password: response.password});
      guard();intentGuard?.();
    }
    return this.saveLogin(response,intentGuard);
  }
  async updateProfile(patch: any) {
    const guard = this.capture(), account = this.state.account;
    if (!account) throw new Error('Log in first');
    const path = `/users/${encodeURIComponent(account.id)}`;
    const profile = await this.request('PATCH', path, patch);
    guard();
    const accounts = this.state.accounts.map(a => a.id === account.id
      ? {...a, ...profile, id: a.id, password: a.password, canonical_user_id: profile.id} : a);
    await saveAccounts(accounts, this.state.baseUrl);
    guard();
    // A profile poll can still be saving its pre-edit response when the
    // server confirms this change. Retire that poll and replace its cache.
    ++this.profileRevision;
    this.patch({account: accounts.find(a => a.id === account.id)!, accounts, profile});
    await this.cache(path, profile);
  }
  private async refreshProfile() {
    const account = this.state.account;
    if (!account) return;
    const guard = this.capture(), revision = this.profileRevision, poll = ++this.profilePoll;
    const profile = await this.read(`/users/${encodeURIComponent(account.id)}`);
    guard();
    if (revision === this.profileRevision && poll >= this.acceptedProfilePoll) this.patch(this.loginProfile(profile, 'poll'));
  }
  async changeAccountDeletion(schedule: boolean) {
    const account = this.state.account, guard = this.capture(), canonicalId = this.state.profile?.id || this.state.account?.canonical_user_id || this.state.account?.id;
    if (!account) throw new Error('Log in first');
    if (!this.state.network || !isOnline() || this.localOnly) throw new Error(copyText('Connect to the internet to update account deletion.'));
    if (this.state.deletionUpdating) throw new Error(copyText('Account deletion is already being updated.'));
    this.patch({deletionUpdating: true});
    try {
      const profile = await this.request(schedule ? 'POST' : 'DELETE', '/users/me/deletion-request', schedule ? {confirmed: true} : undefined); guard();
      if (!profile?.id || ![account.id,canonicalId].includes(profile.id)) throw new Error('Invalid account deletion response');
      const ownIds = new Set([account.id,profile.id]);
      const fields = {canonical_user_id: profile.id, deletion_requested_at: profile.deletion_requested_at ?? null, deletion_scheduled_at: profile.deletion_scheduled_at ?? null, deletion_started_at: profile.deletion_started_at ?? null};
      ++this.profileRevision;
      const own = {...profile, ...fields};
      this.patch({profile: own, account: {...this.state.account!, ...fields}, accounts: this.state.accounts.map(item => ownIds.has(item.id) ? {...item, ...fields} : item), profiles: {...this.state.profiles, [account.id]: {...this.state.profiles[account.id], ...own}, [profile.id]: {...this.state.profiles[profile.id], ...own}}});
      // Update every cached representation of this user, including batched
      // profile responses. Keep all other users and namespaces untouched.
      const paths = Object.entries(this.data.responses).filter(([path,value]) => path.startsWith('/users') && (ownIds.has(value?.id) || Array.isArray(value) && value.some(item => ownIds.has(item?.id))));
      for (const [path,value] of paths) {guard(); await this.cache(path, Array.isArray(value) ? value.map(item => ownIds.has(item?.id) ? {...item, ...fields} : item) : {...value, ...fields});}
      guard(); await this.cache(`/users/${encodeURIComponent(account.id)}`, own); guard();
      try {
        const saved = await loadAccounts(this.state.baseUrl); guard();
        await saveAccounts(saved.map(item => ownIds.has(item.id) ? {...item, ...fields} : item), this.state.baseUrl); guard();
      } catch (error) {guard(); this.patch({storageError: copyText('Account deletion was updated on the server, but this device could not save its status. Refresh when connected to check it.')});}
      return own;
    } finally {try {guard(); this.patch({deletionUpdating: false});} catch { /* The selected account owns its state. */ }}
  }
  async createMatch(options: any) {
    const account=this.state.account;if(!account)throw new Error(copyText('Log in to save your matches in the cloud.'));
    const guard=this.capture();
    const game=await this.pinnedGame(options.game_id,undefined,undefined,undefined,true);
    guard();
    if(game.supported_match_kinds&&!game.supported_match_kinds.includes('multiplayer')){
      throw new Error('This game version does not support multiplayer.');
    }
    if(!game.allowed_player_counts.some(count=>count>=2))throw new Error(copyText('Single-player games use pass and play.'));
    const id=requestId(),owner=this.turnIdentity();
    const match:Match={id,game_id:game.id,game_version:game.version,owner_user_id:owner,match_kind:'multiplayer',
      target_player_count:options.target_player_count, timing:options.timing,
      status:'waiting_for_players',state:null,players:[{id:owner,user_id:owner,player_index:0,kind:'human',active:true,name:account.display_name}],
      turn_of_player_indices:null,move_count:0,created_at:new Date().toISOString(),cloud_pending:true,bet_per_player:options.bet_per_player || 0,token_pot:0};
    const body={...options,match_kind:'multiplayer',num_computer_opponents:0,client_match_id:id};
    // Creating a lobby needs a durable intent, but its rules download is
    // replaceable. Do not reinsert a package that only fit in the RAM cache.
    await this.repository.mutate(account.id, data => {
      guard();
      data.creations ||= {};
      data.creations[id] = {requestId:id,body};
      data.responses[`/matches/${id}`] = match;
      const listed = savedList<Match>(data.responses['/matches']);
      data.responses['/matches'] = [match,...listed.filter(item=>item.id!==id)];
      data.selectedId = id;
    });
    guard();
    this.patch({myMatches:unique([match,...this.state.myMatches])});
    // Selecting the new lobby already reloads the committed account snapshot.
    await this.selectMatch(id,undefined,match);
    if(!this.localOnly&&isOnline())void this.sync().catch(()=>{});
    return this.decorate(match)!;
  }
  async matchRandomOpponent(gameId: string, playerCount: number) {
    if (!this.state.account) throw new Error(copyText('Log in to save your matches in the cloud.'));
    const guard = this.capture();
    const scope = JSON.stringify([this.state.baseUrl, this.identity(), gameId, playerCount]);
    const request = this.randomOpponentRequest?.scope === scope
      ? this.randomOpponentRequest : {scope, id:requestId()};
    this.randomOpponentRequest = request;
    let match: Match;
    try {
      match = await this.request('POST', '/matches/random-opponent', {
        game_id: gameId, target_player_count: playerCount, request_id: request.id,
      });
    } catch (error) {
      if (error instanceof ApiError && error.status < 500 && this.randomOpponentRequest === request)
        this.randomOpponentRequest = undefined;
      throw error;
    }
    guard();
    const knownMatch = this.state.myMatches.some(item => item.id === match.id);
    await this.selectMatch(match.id, undefined, match, false);
    guard();
    if (this.randomOpponentRequest === request) this.randomOpponentRequest = undefined;
    ++this.matchIndexRevision;
    this.patch({myMatches:unique([match, ...this.state.myMatches])});
    if (!knownMatch && match.owner_user_id === this.turnIdentity()) this.offerCreationReminder();
    return match;
  }
  async matchCommunity(gameId: string, playerCount: number) {
    if (!this.state.account) throw new Error(copyText('Log in to play.'));
    const guard = this.capture();
    const match: Match = await this.request('POST', '/matches/community', {
      game_id: gameId, target_player_count: playerCount,
    });
    guard();
    await this.selectMatch(match.id, undefined, match, false);
    return match;
  }
  private async refreshAfterInvitationConflict(error: unknown, selection: number, matchId?: string) {
    if (error instanceof InvitationStateConflict && selection === this.selection &&
        matchId && this.state.selectedMatch?.id === matchId) {
      await this.refreshMatch(selection).catch(() => {});
    }
  }
  private async requestMatchAction(match: Match, action: string, body?: any) {
    this.requireNoSendingMove(match.id);
    const token = this.selection, guard = this.capture();
    const path=action==='join'&&!match.awaiting_rematch_confirmation&&!match.can_accept_opponent_invite&&this.selectedInvite?.matchId===match.id
      ? `/invites/${encodeURIComponent(this.selectedInvite.token)}/accept` : `/matches/${encodeURIComponent(match.id)}/${action}`;
    const result = await this.request('POST', path, body).catch(async error=>{
      await this.refreshAfterInvitationConflict(error,token,match.id);
      guard();
      throw error;
    });
    if (result?.id === match.id && result.game_version !== match.game_version &&
        token === this.selection && this.state.selectedMatch?.id === match.id) {
      await this.selectMatch(match.id, this.selectedInvite?.token, result, false);
    } else if (result?.id) {
      await this.cache(`/matches/${result.id}`, result);
      if (token === this.selection && this.state.selectedMatch?.id === match.id) this.patch({ selectedMatch: this.decorate(result) });
    }
    await this.refreshProfile().catch(() => {});
    return result;
  }
  async matchAction(action: string, body?: any) { const match = this.state.selectedMatch; if (!match) throw new Error('Choose a match first'); return this.requestMatchAction(match,action,body); }
  async sendMatchReaction(matchId: string, emote: string) {
    if (this.state.selectedMatch?.id !== matchId || this.state.blockedReactionMatchIds.includes(matchId)) return false;
    if (!this.state.account) throw new Error('Log in first');
    const generation = this.generation;
    const unblock = () => {
      if (generation === this.generation) {
        this.patch({blockedReactionMatchIds: this.state.blockedReactionMatchIds.filter(id => id !== matchId)});
      }
    };
    this.patch({blockedReactionMatchIds: [...this.state.blockedReactionMatchIds, matchId]});
    try {
      // Start the cooldown after acknowledgement so server processing time
      // cannot leave the picker ready before the server accepts another send.
      await this.request('POST', `/matches/${encodeURIComponent(matchId)}/reactions`, {emote});
      setTimeout(unblock, REACTION_COOLDOWN_MS);
      return true;
    } catch (error) {
      if (error instanceof ApiError && error.status === 429 && error.code === 'reaction_cooldown') {
        setTimeout(unblock, REACTION_COOLDOWN_MS);
      } else {
        unblock();
      }
      throw error;
    }
  }
  async removePlayer(userId: string) { const match = this.state.selectedMatch; if (!match) return; const token = this.selection; const result = await this.request('DELETE', `/matches/${encodeURIComponent(match.id)}/players/${encodeURIComponent(userId)}`); await this.cache(`/matches/${result.id}`, result); if (token === this.selection) this.patch({ selectedMatch: this.decorate(result) }); }
  async archiveMatch(id: string, { deleted = false, hidePermanently = true, onlySynced = false, cloudOnly = false, retire = false }: { deleted?: boolean; hidePermanently?: boolean; onlySynced?: boolean; cloudOnly?: boolean; retire?: boolean } = {}) {
    const guard = this.capture(), owner = this.identity(), token = this.selection;
    ++this.matchIndexRevision;
    const archived=await this.repository.mutate(owner, data => {
      guard();
      // Another tab can save a reserved turn while the 404 is in flight.
      if (deleted && legacyClubSave(data, id, this.state.account)) throw new Error('Sign in to Clubs to continue.');
      // A turn may have been saved while the deletion-check GET was in flight.
      // Recheck under the storage lock before retiring a clean cloud mirror.
      if(onlySynced && (!data.local[id] || needsCloudSave(data.local[id]) || data.conflicts[id] || data.queues[id]?.length))return false;
      if (cloudOnly && (data.local[id] || data.conflicts[id] || data.queues[id]?.length)) {
        throw new Error(copyText('Sync or resolve pending actions before hiding this match.'));
      }
      if (!deleted && !data.local[id] && (data.queues[id]?.length || data.conflicts[id] || this.data.conflicts[id])) throw new Error(copyText('Sync or resolve pending actions before hiding this match.'));
      if (hidePermanently) data.archivedMatches.push({id});
      if (retire && !deletedMatch(data,id)) data.archives.push({kind:DELETED_MATCH,id});
      delete data.queues[id]; delete data.conflicts[id];
      removeCachedMatches(data,new Set([id]));
      return true;
    });
    if(!archived)return;
    guard();
    const activeLink=this.requestedLink;
    const targetsDeleted=activeLink?.kind==='match'&&activeLink.id===id || activeLink?.kind==='invite'&&this.inviteMatchIds.get(activeLink.id)===id;
    if(retire && !deletedMatch(this.data,id))this.data.archives.push({kind:DELETED_MATCH,id});
    if (this.state.selectedMatch?.id === id && (retire ? targetsDeleted || !activeLink : token === this.selection)) this.clearMatch();
    else if(retire && targetsDeleted){this.requestedLink=null;++this.selection;}
    if(retire && this.state.missingMatchWarning?.id===id)this.patch({missingMatchWarning:undefined});
    this.volatileResponses.get(owner)?.delete(`/matches/${encodeURIComponent(id)}`);
    await this.reloadData(); guard(); this.patch({ myMatches: this.state.myMatches.filter(m => m.id !== id) });
  }
  // The server has already lost this match (deleted on another device, an
  // expired lobby, a cloud copy that never landed). A delete or open can then
  // only succeed locally: retire the device entry exactly like a completed
  // delete so no zombie row survives to fail
  // the same way on every later tap.
  private async purgeMissingMatch(id: string, retire = false) {
    ++this.matchIndexRevision;
    await this.archiveMatch(id, { deleted: true, retire });
  }
  async deleteMatchCategory(category: MatchRow) {
    if (this.state.matchDeletion?.running) return;
    const guard = this.capture(), owner = this.identity();
    const progress = {done:0,total:0,deleted:0,failures:0,running:true};
    this.patch({matchDeletion:progress});
    try {
      await this.serializeMembership(async () => {
        await this.flushDeviceTurns();
        guard();
        const identity = this.turnIdentity();
        const pending = bulkTargets(this.state.myMatches, this.state.localMatches).some(({match}) =>
          !match.tournament_id && matchRow(match, identity) === category &&
          (match.cloud_pending || match.saving_on_device || match.pending || match.conflict));
        if (pending) throw new Error(copyText('Sync or resolve pending actions before leaving or deleting this match.'));
        const result: {removed_ids:string[];failures:number} =
          await this.request('POST','/matches/remove-category',{category},undefined,120000);
        guard();
        ++this.matchIndexRevision;
        const ids = new Set(result.removed_ids);
        const cached = cachedMatchIds(this.data);
        const singlePlayer = category === 'computer' || category === 'pass_and_play';
        const removed = await this.repository.mutate(owner, data => {
          guard();
          const clean = new Set([...ids].filter(id => {
            const local = data.local[id];
            return !data.creations?.[id] && !data.queues[id]?.length && !data.conflicts[id] &&
              !this.unknownOnlineMoves.has(id) && !(local && (needsCloudSave(local) || local.cloud_inflight)) &&
              !this.repository.deviceTurns(owner)?.isSaving(id);
          }));
          if (singlePlayer) {
            for (const id of clean) {
              if (cached.has(id) && !deletedMatch(data,id)) data.archives.push({kind:DELETED_MATCH,id});
            }
          }
          removeCachedMatches(data,clean);
          return clean;
        });
        guard();
        for (const id of removed) this.volatileResponses.get(owner)?.delete(`/matches/${encodeURIComponent(id)}`);
        if (this.state.selectedMatch && removed.has(this.state.selectedMatch.id)) this.clearMatch();
        await this.reloadData();
        guard();
        this.patch({myMatches:this.state.myMatches.filter(match=>!removed.has(match.id)),
          matchDeletion:{done:ids.size+result.failures,total:ids.size+result.failures,
            deleted:ids.size,failures:result.failures,running:false}});
      });
      await this.refreshMatchList();
      guard();
    } catch (error) {
      guard();
      if (this.state.matchDeletion?.running) this.patch({matchDeletion:null});
      // A lost response can follow successful server commits.
      await this.refreshMatchList().catch(()=>{});
      guard();
      throw error;
    }
  }
  async deleteSelectedMatches(targets: BulkTarget[]) {
    if (!targets.length || this.state.matchDeletion?.running) return;
    const guard = this.capture();
    const progress = {done:0,total:targets.length,deleted:0,failures:0,running:true};
    this.patch({matchDeletion:progress});
    try {
      const cloud = targets.filter(({match,local}) => typeof match.updated_at === 'string' &&
        (local || match.status !== 'ongoing') &&
        !this.data.local[match.id] && !this.data.queues[match.id]?.length && !this.data.conflicts[match.id]);
      let serverProcessed = 0, serverDeleted = 0;
      const handled = new Set<string>();
      for (let offset=0;offset<cloud.length;offset+=12) {
        const matches = cloud.slice(offset,offset+12)
          .filter(({match})=>!this.data.local[match.id] && !this.data.queues[match.id]?.length && !this.data.conflicts[match.id])
          .map(({match})=>({id:match.id,updated_at:match.updated_at}));
        if (!matches.length) continue;
        guard();
        let results: {id:string;removed:boolean;hide_permanently:boolean}[];
        try {
          results = await this.request('POST','/matches/bulk-remove',{matches});
        } catch (error) {
          if (error instanceof ApiError && (error.status === 404 || error.status === 405)) break;
          throw error;
        }
        guard();
        const byId = new Map(results.map(row=>[row.id,row]));
        for (const {id} of matches) {
          handled.add(id);
          serverProcessed++;
          const result = byId.get(id);
          if (!result?.removed) {
            // bulk-remove reports a missing match exactly like a forbidden or
            // stale one, and only the missing kind may be purged locally.
            // Ask the server which one this is: a 404 retires the row as a
            // completed delete, anything else keeps today's failure.
            try { await this.request('GET',`/matches/${encodeURIComponent(id)}`); guard(); }
            catch (error) {
              guard();
              if (!isMatchNotFound(error)) continue;
              ++this.matchIndexRevision;
              try {
                await this.archiveMatch(id,{deleted:true,cloudOnly:true,retire:true});
                guard();
                serverDeleted++;
              } catch (archiveError) {
                guard();
                reportCacheFailure('bulk-match-archive',archiveError);
              }
            }
            continue;
          }
          ++this.matchIndexRevision;
          try {
            const target=cloud.find(({match})=>match.id===id)?.match;
            await this.archiveMatch(id,{deleted:true,hidePermanently:result.hide_permanently,cloudOnly:true,
              retire:result.hide_permanently && !!target && (!!singlePlayerKind(target) || target.status!=='over')});
            guard();
            serverDeleted++;
          } catch (error) {
            guard();
            reportCacheFailure('bulk-match-archive',error);
          }
        }
        this.patch({matchDeletion:{...progress,done:serverProcessed}});
      }
      const result = await deleteMatchesBulk(targets.filter(({match})=>!handled.has(match.id)), {
        deleteLocal:id=>{guard();return this.deleteSinglePlayer(id);},
        leaveMatch:id=>{guard();return this.leaveMatch(id,true);},
      }, done=>{guard();this.patch({matchDeletion:{...progress,done:serverProcessed+done}});});
      guard();
      const deleted = serverDeleted + result.deletedIds.length;
      this.patch({matchDeletion:{...progress,done:targets.length,deleted,
        failures:targets.length-deleted,running:false}});
      await this.refresh(); guard();
    } catch (error) {
      guard();
      if (this.state.matchDeletion?.running) this.patch({matchDeletion:null});
      throw error;
    }
  }
  private requireSyncedForLeave(id: string) {
    if (this.data.queues[id]?.length || this.data.conflicts[id] || this.unknownOnlineMoves.has(id) || this.data.creations?.[id]) {
      throw new Error(copyText('Sync or resolve pending actions before leaving or deleting this match.'));
    }
  }
  async leaveMatch(id?: string, bulk = false) {
    const guard = this.capture();
    if (id) this.requireSyncedForLeave(id);
    let match: Match | null | undefined;
    if (id) {
      try { match = await this.request('GET', `/matches/${encodeURIComponent(id)}`) as Match; }
      catch (error) { guard(); if (isMatchNotFound(error)) { await this.purgeMissingMatch(id,true); return; } throw error; }
    } else match = this.state.selectedMatch;
    guard(); if (!match) return;
    this.requireNoSendingMove(match.id);
    this.requireSyncedForLeave(match.id);
    const waiting = match.status === 'waiting_for_players', over = match.status === 'over';
    if (over || waiting && !match.random_opponent && match.owner_user_id === this.state.account?.id) {
      // The existing endpoint hides a finished match for this player, or
      // cancels a waiting lobby and refunds its players when the host leaves.
      try { await this.request('DELETE', `/matches/${encodeURIComponent(match.id)}`); }
      catch (error) { guard(); if (isMatchNotFound(error)) { await this.purgeMissingMatch(match.id,true); return; } throw error; }
      guard();
      await this.archiveMatch(match.id, { deleted: true, retire:!over });
      return;
    }
    let result: any;
    try {
      if (bulk && match.status === 'ongoing') {
        if (match.token_pot !== 0) throw new Error(copyText('Preview leaving'));
        // The bulk dialog already confirms leaving free matches. The server
        // still needs a current preview before it will release the seat.
        await this.request('POST', `/matches/${encodeURIComponent(match.id)}/maybeLeave`);
        guard();
        this.requireSyncedForLeave(match.id);
      }
      result = await this.requestMatchAction(match,waiting ? 'leave' : 'playerLeft');
      if (bulk && result?.status === 'over') {
        await this.request('DELETE', `/matches/${encodeURIComponent(match.id)}`);
        guard();
        await this.archiveMatch(match.id, { deleted: true });
        return;
      }
    }
    catch (error) { guard(); if (isMatchNotFound(error)) { await this.purgeMissingMatch(match.id); return; } throw error; }
    guard();
    // A guest can rejoin this lobby later, so the server's membership list
    // should decide its visibility instead of a permanent local hide record.
    if (waiting) {
      // Do not let a list or background download started before this leave
      // restore the lobby from a snapshot that still includes the guest.
      ++this.matchIndexRevision;
      await this.archiveMatch(match.id, { deleted: true, hidePermanently: false });
    }
    else if (id) {await this.reloadData();guard();}
    return result;
  }
  private async queueChat(room:string,id:string,text:string,file?:Blob) {
    const account=this.state.account,guard=this.capture();
    if(!account)throw new Error('Log in first');
    if(file)await saveChatFile(id,file);
    let data:AccountData;
    try {
      data=await this.repository.mutate(account.id,current=>{
        guard();
        const drafts=(current.chatDrafts ??= []);
        if(!drafts.some(row=>row.id===id))drafts.push({room,id,text,stamp:Date.now(),attachment:file?(file.type||'application/octet-stream'):undefined});
        return current;
      });
    }catch(error){if(file)await forgetChatFile(id).catch(()=>{});throw error;}
    guard();this.publishData(data);
    if(isOnline())void this.flushChat().catch(()=>{});
  }
  private async blockedSaveBoard(id: string): Promise<Match | undefined> {
    const account = this.state.account, guard = this.capture();
    if (!account) return;
    const data = await this.repository.read(account.id);
    guard();
    // Open the retained board first. A missing cloud match must not cause
    // navigation to retire its pending device actions before review.
    if (legacyClubSave(data, id, account)) return;
    return retainedBlockedSaveBoard(data, id);
  }
  private async retryBlockedSave(id: string, reviewedReason: string) {
    const account = this.state.account, guard = this.capture();
    if (!account || this.localOnly || !isOnline()) throw new Error(copyText('Connect to the internet to retry this save.'));
    await this.repository.mutate(account.id, data => {
      guard();
      const conflict = data.conflicts[id];
      if (!conflict || conflict.message !== reviewedReason || conflict.remote || legacyClubSave(data, id, account)) return;
      // Reopen the queue without changing its snapshot, revision, or request
      // ID. The normal sync path checks the server before accepting the save.
      delete data.conflicts[id];
    });
    guard();
    await this.reloadData();
    guard();
    await this.syncPendingSaves(true);
  }
  private async syncPendingSaves(manual = false) {
    const {account, baseUrl} = this.state;
    if (!this.state.pending || this.localOnly || !account || !isOnline()) return;
    const generation = this.generation;
    const previous = this.pendingSaveAttempt;
    if (previous?.current()) {
      if (this.state.syncingSaves) return previous.promise;
      if (!manual && Date.now() < previous.retryAfter) return;
    }
    const current = () => generation === this.generation && account.id === this.state.account?.id
      && baseUrl === this.state.baseUrl;
    const attempt = {current, promise: Promise.resolve(), retryAfter: 0};
    this.pendingSaveAttempt = attempt;
    this.patch({syncingSaves: true});
    attempt.promise = (async () => {
      await this.flushDeviceTurns();
      if (!current()) return;
      const count = this.state.pending;
      const results = await Promise.allSettled([this.sync(), this.flushChat()]);
      if (!current()) return;
      const failures = results.flatMap((result, index) =>
        result.status === 'rejected' ? [{queue: index === 0 ? 'matches' : 'chat', error: result.reason}] : []);
      if (failures.length) await this.reloadData();
      if (!current()) return;
      const storageFailed = failures.some(({error}) => isQuotaError(error) || error?.name === 'SecurityError');
      for (const {queue, error} of failures) {
        recordDiagnosticEvent('pending_save_sync_failed', {
          queue, pending: this.state.pending, blocked: this.state.blockedSaves,
          reason: isQuotaError(error) ? 'quota' : error?.name === 'SecurityError' ? 'storage_permission'
            : error instanceof ApiError ? 'api' : error instanceof RetryableSyncCompatibilityError ? 'compatibility' : 'other',
          status: error instanceof ApiError ? error.status : undefined,
        });
      }
      // A skipped conflict may be resolved before the next refresh. Only
      // back off after an error, leaving newly eligible saves ready to upload.
      const madeProgress = this.state.pending < count;
      if (failures.length) attempt.retryAfter = Date.now() + 10_000;
      if (this.state.pending > this.state.blockedSaves && failures.length) {
        this.patch({saveSyncIssue: storageFailed ? 'storage' : 'retry'});
      } else if (madeProgress || this.state.pending === this.state.blockedSaves) {
        this.patch({saveSyncIssue: null});
      }
    })().catch(() => {
      if (current()) {
        attempt.retryAfter = Date.now() + 10_000;
        this.patch({saveSyncIssue: 'retry'});
      }
    }).finally(() => {
      if (current()) this.patch({syncingSaves: false});
    });
    return attempt.promise;
  }
  private async flushChat(){
    const account=this.state.account,guard=this.capture();
    if(!account||!this.data.chatDrafts?.some(row=>!row.error)||!isOnline())return;
    try { await deliverChatDrafts(this.api,this.repository,account,guard); }
    finally { guard(); await this.reloadData(); }
  }
  private async removeChatDraft(id:string){
    const account=this.state.account,guard=this.capture();
    if(!account)return;
    const item=await this.repository.mutate(account.id,current=>{
      guard();
      const draft=current.chatDrafts?.find(row=>row.id===id && row.error);
      if(draft)current.chatDrafts=current.chatDrafts?.filter(row=>row!==draft);
      return draft;
    });
    if(item?.attachment)await forgetChatFile(id).catch(()=>{});
    guard();await this.reloadData();
  }
  private scheduleMoveRetry(error: GameplayBusyError) {
    const generation = this.generation;
    const delay = Math.max(5000,error.retryAfter) + Math.random() * 500;
    const at = Date.now() + delay;
    if (this.moveRetry?.generation === generation && this.moveRetry.at >= at) return;
    if (this.moveRetry) clearTimeout(this.moveRetry.timer);
    const timer = setTimeout(() => {
      this.moveRetry = undefined;
      if (generation === this.generation) void this.sync().catch(() => {});
    }, Math.min(delay,2_147_483_647));
    this.moveRetry = {generation,timer,at};
  }
  private async sync(freshRequestId?: string, matchId?: string, finishFreshMove?: () => void): Promise<void> {
    if (!freshRequestId && this.moveRetry?.generation === this.generation && Date.now() < this.moveRetry.at) return;
    if (this.localOnly || !this.state.account || !isOnline() || (!freshRequestId && Date.now() < Math.max(this.retryAfter,this.syncCompatibilityRetryAfter))) return;
    if (this.syncPromise) { await this.syncPromise; return this.sync(freshRequestId,matchId,finishFreshMove); }
    const account = this.state.account; const guard = this.capture();
    const confirmed: {before: Match; after: Match}[] = [];
    const finishSending = new Map<string, () => void>();
    const creating = new Set<string>();
    if (matchId && finishFreshMove) finishSending.set(matchId, finishFreshMove);
    const finishSyncFeedback = () => {
      for (const finish of finishSending.values()) finish();
      finishSending.clear();
      if (creating.size) {
        creating.clear();
        try {guard();} catch {return;}
        this.patch({creatingMatchIds: []});
      }
    };
    const pending = syncAccount(this.api, this.repository, account, {
      paginated: this.paginated, guard, freshRequestId, matchId,
      onCreated: () => this.offerCreationReminder(),
      onCreating: id => {creating.add(id);this.patch({creatingMatchIds: [...creating]});},
      onSending: id => { if (!this.sendingMoves.has(id)) finishSending.set(id, this.startSendingMove(id)); },
      onConfirmed: (before, after) => confirmed.push({before, after}),
    }).then(async data => {
      guard();
      const previous = this.state.selectedMatch;
      this.syncCompatibilityRetryAfter=0;
      this.patch({network: isOnline()});
      this.publishData(data);
      finishSyncFeedback();
      const selected = this.state.selectedMatch;
      if (selected && selected.move_count !== previous?.move_count) {
        await this.recoverPresentation(selected, previous || undefined).catch(() => {});
        guard();
        await this.refreshProfile().catch(() => {});
      }
      for (const {before, after} of confirmed) {guard(); await this.offerNotificationPrompt(before, after);}
    }).catch(error => {
      guard();
      if (error instanceof GameplayBusyError) {
        this.scheduleMoveRetry(error);
      } else if (error instanceof RetryableSyncCompatibilityError) {
        this.syncCompatibilityRetryAfter = Date.now() + 10000;
      } else {
        const unavailable = error instanceof ApiError ? error.status >= 500 :
          !isQuotaError(error) && (error instanceof TypeError || /network|fetch|offline|connection|abort/i.test(error.message || ''));
        if (unavailable) {
          this.retryAfter = Date.now() + 10000;
          this.patch({ network: false });
        }
      }
      throw error;
    }).finally(() => {
      if (this.syncPromise === pending) this.syncPromise = null;
      finishSyncFeedback();
    });
    this.syncPromise = pending;
    return pending;
  }
  async submitMove(move: any) {
    const match = this.state.selectedMatch; if (!match) return;
    if (match.localMode || this.data.local[match.id]) return this.practiceMove(move);
    const account = this.state.account; if (!account) throw new Error('Log in first');
    const unknown = this.unknownOnlineMoves.get(match.id);
    if (unknown) throw new Error(unknown.message);
    if (this.state.replayIndex !== null) throw new Error('Return to the live match before moving');
    const playerIndex = onlinePlayerIndex(match, account);
    if (playerIndex === null || match.status !== 'ongoing' || match.matchmaking_paused || !match.turn_of_player_indices?.includes(playerIndex)) throw new Error('It is not your turn');
    const guard = this.capture(); const entry = { requestId: requestId(), body: { move, expected_move_count: match.move_count }, baseState: match.state, baseTurn: match.turn_of_player_indices, savedAt: new Date().toISOString() };
    this.requireNoSendingMove(match.id);
    const finishMove = singlePlayerKind(match) ? () => {} : this.startSendingMove(match.id);
    try {
      const packagePath=`/games/${match.game_id}/versions/${match.game_version}`,gamePackage=this.exactPackage(match.game_id,match.game_version);
      try { await this.repository.mutate(account.id, data => { if (data.queues[match.id]?.length || data.conflicts[match.id]) throw new Error('Wait for the pending action to sync or resolve its conflict'); const saved = data.responses[`/matches/${match.id}`]; if (saved && saved.move_count !== match.move_count) throw new Error('The match changed in another window; refresh before moving');if(!data.responses[packagePath]){if(!gamePackage)throw new Error('Exact downloaded game rules are unavailable for an offline queue.');data.responses[packagePath]=gamePackage;} data.responses[`/matches/${match.id}`] = match; data.queues[match.id] = [entry]; }); }
      catch (error) {
        guard();
        if (!isOnline() || this.data.queues[match.id]?.length || this.data.conflicts[match.id] || !/quota|storage|disk|denied|unavailable/i.test(`${(error as Error).name} ${(error as Error).message}`) || /pending action|another window/.test((error as Error).message)) throw error;
        // Storage-denied browsers may still play online. This is one fresh POST;
        // uncertainty freezes play until the server board is reconciled.
        reportCacheFailure('online-action',error);
        let updated: Match;
        try {
          updated = await this.api.request<Match>('POST', `/matches/${encodeURIComponent(match.id)}/moves`, entry.body, account, entry.requestId);
        } catch (requestError) {
          guard();
          if (requestError instanceof GameplayBusyError) throw requestError;
          this.unknownOnlineMoves.set(match.id,{moveCount:match.move_count,
            message: 'The outcome of this unsaved action is unknown. Use the server version to continue.'});
          this.publishData(this.data);
          throw requestError;
        }
        guard(); updated = await this.cache(`/matches/${match.id}`, updated);
        if (this.state.selectedMatch?.id === match.id) this.patch({ selectedMatch: this.decorate(updated) });
        finishMove();
        await this.refreshProfile().catch(() => {});
        guard();
        if (!match.community_match) await this.offerNotificationPrompt(match, updated);
        return;
      }
      guard(); await this.reloadData();
      // A fresh online post needs no preliminary GET. Any retry reconciles history.
      try {
        await this.sync(entry.requestId, match.id, finishMove);
      } catch (error) {
        if (error instanceof ApiError && !(error instanceof GameplayBusyError) && error.status !== 409 && error.status < 500) throw error;
        guard();
        if (this.state.selectedMatch?.id === match.id && this.data.queues[match.id]?.some(item => item.requestId === entry.requestId)) {
          this.patch({ error: error instanceof GameplayBusyError ? copyText(queuedBusyMoveMessage) : queuedMoveMessage });
        }
      }
    } finally {
      finishMove();
    }
  }
  async resolveConflict(id: string) {
    this.requireNoSendingMove(id);
    const guard = this.capture(), unknown = this.unknownOnlineMoves.get(id);
    if (unknown && !this.data.conflicts[id]) {
      // The player can explicitly accept a freshly fetched server copy even
      // when the durable store is still unavailable.
      await this.read(`/matches/${encodeURIComponent(id)}`, false); guard();
      if (this.unknownOnlineMoves.get(id) === unknown) this.unknownOnlineMoves.delete(id);
      this.publishData(this.data);
      return;
    }
    const remote = await this.request('GET', `/matches/${encodeURIComponent(id)}`); guard();
    await this.repository.mutate(this.identity(), data => { data.archives.push({ id, ...(data.local[id] ? {match:data.local[id]} : {}), moves: data.queues[id] || [], conflict: data.conflicts[id], savedAt: new Date().toISOString() }); delete data.queues[id]; delete data.conflicts[id]; if (data.local[id] && remote.single_player_state) delete data.local[id]; data.responses[`/matches/${id}`] = remote; hydrateSinglePlayer(data,remote); });
    guard(); await this.reloadData();
  }
  private async callGame(game: Game, name: string, args: any[], match: Match, difficulty = match.computer_difficulty): Promise<any> {
    if (!game.server_code) throw new Error('Download the game rules before playing locally');
    const budget = difficulty && COMPUTER_MOVE_BUDGET_MS[difficulty];
    return this.rulesExecutor({ server_code: game.server_code, game_schemas: game.game_schemas }, name, args, {
      players: match.players.map(p => ({id: p.id, kind: p.kind, active: p.active !== false,
        display_name: p.name || `Player ${p.player_index + 1}`, picture_url: '', max_loss: match.max_loss ?? 0})),
      pot: match.token_pot ?? 0, move_count: match.move_count,
      ...(difficulty && budget ? {computer_difficulty: difficulty, computer_move_budget_ms: budget, public_rules_state: usesPublicRulesState(game)} : {}),
    }, ((match.practiceSeed ?? 0) + match.move_count) >>> 0, Date.parse(match.created_at), name === 'computerMove' ? budget : undefined);
  }
  private async practiceResult(game: Game, match: LocalMatch, result: any, record = true, actor: number | null = null) {
    const ids = match.players.map(p => p.id);
    Object.assign(match, rulesPosition(result,match.players));
    match.logicState = result.state;
    if (record) { match.move_count++; match.last_move_player_index = actor; }
    // A private finish has no next seat or handoff. Keep the device holder's view.
    const terminalViewer = match.localMode === 'pass' && result.turn === null && requiresPassAndPlayHandoff(game)
      ? actor : null;
    const seat = terminalViewer ?? (match.localMode === 'pass'
      ? match.turn_of_player_indices?.find(i => match.players[i].kind === 'human') ?? localHumanSeat(match)
      : localHumanSeat(match));
    match.state = usesPublicRulesState(game) ? match.logicState :
      await this.callGame(game, 'viewFor', [match.logicState, ids[seat]], match);
    if (record) match.moves = [...(match.moves || []), {
      move_number: match.move_count, player_index: actor, new_state: match.state, next_turn_player_indices: match.turn_of_player_indices,
      ...(terminalViewer !== null ? {viewer_player_index: seat} : {}),
    }];
  }
  private async practiceComputers(game: Game, match: LocalMatch) {
    for (let count = 0; match.status === 'ongoing'; count++) {
      const computer = match.turn_of_player_indices?.map(i => match.players[i]).find(p => p.kind === 'computer'); if (!computer) return;
      if (count >= LOCAL_COMPUTER_MOVE_LIMIT) throw new Error('Local game exceeded the computer move limit. The last saved board is unchanged.');
      const move = await this.callGame(game, 'computerMove', [match.logicState, computer.id], match);
      try {
        await this.practiceResult(game, match, await this.callGame(game, 'applyMove', [match.logicState, computer.id, move], match), true, computer.player_index);
      } catch (error) {
        if (error instanceof InvalidLocalMoveError) throw new Error(error.message, {cause:error});
        throw error;
      }
    }
  }
  private latestGame(gameId: string) {
    return this.pinnedGame(gameId, undefined, undefined, undefined, true, true);
  }

  private async playDailyMission(mission: MatchMission, playedGameIds?: string[]) {
    const guard = this.capture();
    // Older servers only report a count. Don't guess which game earned it.
    if (mission === 'games' && !playedGameIds) return;
    const excluded = new Set(mission === 'games' ? playedGameIds : []);
    const playable = (match: Match) => {
      if (excluded.has(match.game_id)) return false;
      const kind = matchKind(match);
      if (mission === 'computer_finish' && (kind !== 'computer' || match.dailySeed || match.single_player_state?.dailySeed)) return false;
      // Tournament tables still count as multiplayer when every opponent is a bot.
      // Finish credit requires another human account.
      if (mission === 'people_finish' && (kind !== 'multiplayer' || !match.players.some(player =>
        player.kind === 'human' && player.user_id && player.user_id !== this.turnIdentity()))) return false;
      return match.status === 'ongoing' && !match.pending && !match.conflict
        && !this.state.conflicts[match.id] && !this.state.deletingMatchIds?.includes(match.id)
        && !waitingForRandomOpponents(match)
        // Only the first pass-and-play seat has a user ID, but moves by
        // every local human count toward the owner's daily missions.
        && (kind === 'pass_and_play'
          ? match.players.some(player => player.kind === 'human' && player.active !== false
            && match.turn_of_player_indices?.includes(player.player_index))
          : matchSection(match, this.turnIdentity()) === 'your-turn'
            || kind === 'computer' && matchSection(match, this.identity()) === 'your-turn');
    };
    const search = mission === 'games' ? 'all' : mission === 'people_finish' ? 'multiplayer' : 'loaded';
    const match = await this.resumeMissionMatch(playable, search);
    guard();
    if (match) return match;
    if (mission === 'people_finish') {
      if (this.localOnly || !this.state.network || !this.state.account) return;
      return this.startMissionMultiplayer(excluded, false);
    }
    return this.startMissionPractice(mission, excluded);
  }

  private async resumeMissionMatch(playable: (match: Match) => boolean, search: 'loaded' | 'all' | 'multiplayer') {
    const guard = this.capture();
    if (!this.state.matchIndexReady) await this.startOfflineDownloads();
    guard();
    const matches = new Map([...this.state.myMatches, ...this.state.localMatches].map(match => [match.id, match]));
    const resume = async (match: Match) => {
      try {
        await this.selectMatch(match.id);
      } catch (error) {
        if (!(error instanceof MatchNoLongerExistsError || error instanceof RemovedSavedMatchError)) throw error;
        guard();
        this.patch({missingMatchWarning: undefined});
        return;
      }
      guard();
      const selected = this.state.selectedMatch;
      if (selected?.id !== match.id) return;
      if (this.state.game && playable(selected)) return selected;
      this.clearMatch();
    };
    const candidates = [...matches.values()].filter(playable);
    // Move count is a tie-breaker, since a summary cannot predict the outcome.
    if (search === 'multiplayer') candidates.sort((a,b) => b.move_count - a.move_count);
    for (const match of candidates) {
      const selected = await resume(match);
      guard();
      if (selected) return selected;
    }
    if (search === 'loaded' || !this.state.network) return;

    // The initial rows contain only a few matches and may include finished
    // computer games. Search ongoing matches before creating a duplicate.
    const rows = this.state.matchCursors;
    const turnCursor = search === 'multiplayer' ? rows?.['your-turn'] : null;
    if (rows?.['your-turn'] || (search === 'all' && (rows?.computer || rows?.pass_and_play)) || this.state.cursors.myMatches) {
      const query = turnCursor
        ? new URLSearchParams({section:'your-turn', cursor:turnCursor, limit:'10'})
        : new URLSearchParams({status:'ongoing', limit:'10'});
      const visited = new Set<string>();
      for (;;) {
        const page: MatchRowPage = turnCursor
          ? (await this.request('GET', `/v2/match-rows?${query}`))['your-turn']
          : await this.request('GET', `/v2/matches?${query}`);
        guard();
        const hidden = hiddenMatchIds(this.data);
        for (const match of page.items) {
          if (matches.has(match.id) || hidden.has(match.id) || !playable(match)) continue;
          const selected = await resume(match);
          guard();
          if (selected) return selected;
        }
        if (!page.next_cursor || visited.has(page.next_cursor)) break;
        visited.add(page.next_cursor);
        query.set('cursor', page.next_cursor);
      }
    }
  }

  private async playAchievement(badge: Achievement, record: AchievementRecord) {
    const guard = this.capture();
    if (this.localOnly || !this.state.network || !this.state.account || record.user_id !== this.turnIdentity()) return;
    // Collector advances by earning another badge. Prefer a distinct title
    // when that can earn an exploration badge in a single finish.
    const explore = badge.category === 'games' || badge.id.endsWith('-games') ||
      (badge.id === 'collector' && record.badges?.some(b => !b.done && b.category === 'games' && b.progress + 1 === b.target));
    const excluded = new Set(explore ? record.played_games.map(row => row.game_id) : []);
    const invite = badge.id === 'invite' || badge.id === 'play-friend';
    if (badge.id !== 'invite') {
      const people: {id:string; is_friend?:boolean}[] = badge.id === 'play-friend'
        ? await this.request('GET', '/messenger/people') : [];
      guard();
      const friends = new Set(people.filter(person => person.is_friend).map(person => person.id));
      const me = this.turnIdentity();
      const resumed = await this.resumeMissionMatch(match =>
        matchKind(match) === 'multiplayer' && !excluded.has(match.game_id) &&
        matchSection(match, me) === 'your-turn' && !match.pending && !match.conflict &&
        !this.state.conflicts[match.id] && !this.state.deletingMatchIds?.includes(match.id) &&
        !match.players.some(player => player.vacant) &&
        match.players.some(player => player.kind === 'human' && player.active !== false &&
          player.user_id && player.user_id !== me && (badge.id !== 'play-friend' || friends.has(player.user_id))),
      'multiplayer');
      guard();
      if (resumed) return resumed;
    }

    return this.startMissionMultiplayer(excluded, invite, record.played_games);
  }

  private async startMissionMultiplayer(excluded: Set<string>, invite: boolean, played: AchievementRecord['played_games'] = []) {
    const guard = this.capture();
    const players = (game: Game) => game.deleted || game.published === false || game.renderer_type === 'html' ||
      (game.supported_match_kinds && !game.supported_match_kinds.includes('multiplayer'))
      ? Infinity : Math.min(...game.allowed_player_counts.filter(count => count >= 2));
    const start = (game: Game) => {
      const count = players(game);
      return !invite && playModeVisible(this.state.presentation, game.game_code, 'randomOpponent')
        ? this.matchRandomOpponent(game.id, count)
        : this.createMatch({game_id:game.id, match_kind:'multiplayer', target_player_count:count, bet_per_player:0, turn_seconds:null});
    };
    // Lifetime counts cover games outside the loaded carousels. For titles
    // without competitive finishes, use frequency in the available saves.
    const counts = new Map<string, number>();
    for (const match of unique([...this.state.myMatches, ...this.state.localMatches])) {
      if (match.move_count > 0) counts.set(match.game_id, (counts.get(match.game_id) ?? 0) + 1);
    }
    const preferred = [
      ...[...played].sort((a,b) => b.matches - a.matches).map(row => row.game_id),
      ...[...counts.keys()].sort((a,b) => counts.get(b)! - counts.get(a)!),
    ];
    // Carousel summaries can outlive a withdrawal or a change in supported seats.
    const eligibleGame = async (ids: string[]) => {
      for (const id of ids) {
        if (excluded.has(id) || id === bundled.id) continue;
        excluded.add(id);
        const game = await this.latestGame(id).catch(error => {
          if (!(error instanceof ApiError && (error.status === 404 || error.status === 403))) throw error;
        });
        guard();
        if (game && Number.isFinite(players(game))) return game;
      }
    };
    const favorite = await eligibleGame(preferred);
    guard();
    if (favorite) return start(favorite);

    for (const kind of ['recentGames','popularGames'] as const) {
      const visited = new Set<string>();
      // Restored cards have no cursor until the first page is read this session.
      if (!this.state[kind].length || this.state.cursors[kind] === undefined) await this.loadCarousel(kind);
      guard();
      for (;;) {
        const game = await eligibleGame(this.state[kind].map(game => game.id));
        guard();
        if (game) return start(game);
        const cursor = this.state.cursors[kind];
        if (!cursor || visited.has(cursor)) break;
        visited.add(cursor);
        await this.loadCarousel(kind, true);
        guard();
      }
    }
  }

  private async startMissionPractice(mission: MatchMission, excluded: Set<string>) {
    const guard = this.capture();
    const options = {humans: 1, computerDifficulty: 'easy'} as const;
    const computerSeats = (game: Game) => {
      if (game.renderer_type === 'html' || game.deleted || game.published === false || game.supports_local_practice === false
          || game.supported_match_kinds && !game.supported_match_kinds.includes('computer')) return Infinity;
      return Math.min(...(game.allowed_player_counts ?? []).filter(count => count >= 2)) - 1;
    };
    if (!this.localOnly && isOnline()) {
      await this.refreshCarousel('recentGames').catch(() => {});
      guard();
      // A new player may have no history, or have already played every recent title today.
      for (const kind of ['recentGames', 'popularGames'] as const) {
        if (kind === 'popularGames') {
          if (mission !== 'games') break;
          if (!this.state.popularGames.length || this.state.cursors[kind] === undefined) await this.loadCarousel(kind);
          guard();
        }
        const visited = new Set<string>();
        for (;;) {
          const candidates = unique(this.state[kind]).filter(game =>
            !excluded.has(game.id) && Number.isFinite(computerSeats(game)));
          while (candidates.length) {
            const [candidate] = candidates.splice(Math.floor(Math.random() * candidates.length), 1);
            excluded.add(candidate.id);
            const game = await this.latestGame(candidate.id).catch(error => {
              if (!(error instanceof ApiError && (error.status === 404 || error.status === 403))) throw error;
            });
            guard();
            if (!game) continue;
            const computers = computerSeats(game);
            if (Number.isFinite(computers)) return this.startPractice(game.id, {...options, computers}, game);
          }
          const cursor = this.state.cursors[kind];
          if (mission !== 'games' || !cursor || visited.has(cursor)) break;
          visited.add(cursor);
          await this.loadCarousel(kind, true);
          guard();
        }
      }
    }
    if (mission !== 'games') return this.startPractice(bundled.id, options);
  }

  async startPractice(gameId: string, options: PracticeOptions = {}, preparedGame?: Game) {
    if (!this.state.account && !this.localOnly) throw new Error(copyText('Log in to save your matches in the cloud.'));
    const guard = this.capture();
    // A slow computer opening still saves if the player leaves the picker.
    // It must not replace the newer selection on disk or in the Portal.
    const selection = this.selection;
    const canSelect = () => !options.fromGameDetail || (selection === this.selection && this.state.selectedGameId === gameId);
    // Starting a catalog match requires a fresh response. Exact packages
    // cached on the device still serve matches that have already started.
    const game = preparedGame ?? await this.latestGame(gameId);
    guard();
    // The challenge preview can be pinned to older rules than today's practice.
    let computers = options.computers ?? 1;
    if (options.dailySeed && options.computers === undefined) {
      const counts = game.allowed_player_counts.filter(count => count >= 2);
      if (!counts.length) throw new Error(copyText('This game cannot be played against the computer.'));
      computers = Math.min(...counts) - 1;
    }
    const humans = options.humans ?? 1, humanSeat = options.humanSeat ?? 0, total = humans + computers;
    if (!Number.isInteger(humans) || humans < 1 || !Number.isInteger(computers) || computers < 0 || !Number.isInteger(humanSeat) || humanSeat < 0 || humanSeat + humans > total) throw new Error(copyText('Choose valid local player counts and a human seat.'));
    if (computers > 0 && humans !== 1) throw new Error(copyText('Computer matches have one human player. Use pass and play for several people on one device.'));
    if (!game.allowed_player_counts.includes(total)) throw new Error(`This game supports ${game.allowed_player_counts.join(', ')} players`);
    const kind = computers ? 'computer' : 'pass_and_play';
    const difficulty = computers && !options.dailySeed?.ranked ? options.computerDifficulty : undefined;
    if (game.supported_match_kinds && !game.supported_match_kinds.includes(kind)) {
      throw new Error('This game version does not support this single-player match kind.');
    }
    const id = options.matchId ?? `local-${requestId()}`; const owner = this.identity();
    const match = { id, game_id: game.id, game_version: game.version, owner_user_id: owner, players: Array.from({ length: total }, (_, i) => {
      const human = i >= humanSeat && i < humanSeat + humans;
      return { player_index: i, id: `local-player-${i}`, kind: human ? 'human' : 'computer', user_id: i === humanSeat ? owner : null, active: true, name: options.names?.[i] || (i === humanSeat ? this.state.account?.display_name || `Player ${i + 1}` : human ? `Player ${i + 1}` : `Computer ${i + 1}`) };
    }), status: 'ongoing', state: null, logicState: null, turn_of_player_indices: [0], move_count: 0, created_at: new Date().toISOString(), match_kind: kind, ...(difficulty ? {computer_difficulty: difficulty} : {}), localMode: computers ? 'computer' : 'pass', practiceSeed: options.practiceSeed ?? Math.floor(Math.random() * 4294967296), moves: [], initialState: null, initialTurn: [0], token_pot: 0, bet_per_player: 0, local_revision:1, synced_local_revision:0, cloud_revision:0, cloud_pending:true, ...(options.dailySeed ? {dailySeed: options.dailySeed} : {}) } as LocalMatch;
    await this.practiceResult(game, match, await this.callGame(game, 'newMatch', [], match), false); match.initialState = match.state; match.initialTurn = match.turn_of_player_indices; await this.practiceComputers(game, match); guard();
    // The first hand is private just like any later handoff between people.
    match.awaitingHandoff=match.localMode==='pass'&&humans>1&&requiresPassAndPlayHandoff(game)&&match.status==='ongoing';
    const gamePackage=this.exactPackage(game.id,game.version);if(!gamePackage)throw new Error('Exact downloaded game rules are unavailable for offline play.');
    const committed=await this.repository.mutate(owner, data => {
      data.local[id]=match;data.responses[`/games/${game.id}/versions/${game.version}`]=gamePackage;
      if(canSelect())data.selectedId=id;
      return data;
    });
    guard();
    const presentOpening=options.presentOpening&&computers>0&&match.move_count>0&&match.move_count<=12;
    if(presentOpening) this.observations.set(id,[
      {view:match.initialState,move_count:0,turn_of_player_indices:match.initialTurn,opening:true},
      ...match.moves.slice(0,-1).map(move=>({view:move.new_state,move_count:move.move_number,
        last_move_player_index:move.player_index,turn_of_player_indices:move.next_turn_player_indices})),
    ]);
    this.publishData(committed);
    if(canSelect()){
      ++this.selection;
      this.requestedLink={kind:'match',id};this.selectedInvite=null;this.repository.protectGame(owner,game.id,game.version);
      this.patch({selectedMatch:this.decorate(match),game,selectedGameId:game.id,history:null,replayIndex:null});
      if(match.move_count>0&&!presentOpening)await this.recoverPresentation(match);
    }
    if (!this.localOnly && this.state.account && isOnline()) void this.sync().catch(() => {}); return match;
  }
  async startDailySeedChallenge(date: string, computerDifficulty?: ComputerDifficulty) {
    const guard = this.capture();
    // Never reserve tomorrow's attempt from a dialog left open overnight.
    const start = await this.request('POST', '/daily-seed/start?expected_date='+encodeURIComponent(date));
    guard();
    if (start.ranked) {
      const existing = this.state.localMatches.find(match => match.id === start.match_id);
      if (existing || start.has_cloud_save) {
        await this.selectMatch(start.match_id, undefined, existing, false);
        guard();
        const saved = this.data.local[start.match_id];
        if (saved && !saved.dailySeed) {
          // Saves made by older clients omitted the challenge metadata.
          const data = await this.repository.mutate(this.identity(), data => {
            const local = data.local[start.match_id];
            if (local) local.dailySeed = {date: start.date, ranked: true};
            return data;
          });
          guard();
          this.publishData(data);
        }
        return this.state.selectedMatch?.id === start.match_id ? this.state.selectedMatch : null;
      }
    }
    const game = start.ranked
      ? await this.pinnedGame(start.game_id, start.game_version)
      : await this.latestGame(start.game_id);
    guard();
    return this.startPractice(game.id, {
      humans: 1,
      ...(start.ranked ? {matchId: start.match_id} : {}),
      practiceSeed: start.seed, computerDifficulty,
      dailySeed: {date: start.date, ranked: start.ranked},
    }, game);
  }
  private matchesLocalTurnFeedback(receipt: LocalTurnFeedbackReceipt, local: LocalMatch | undefined): local is LocalMatch {
    if (!local || local.id !== receipt.matchId || local.game_id !== receipt.gameId || local.game_version !== receipt.gameVersion ||
        local.localMode !== 'pass' || local.status !== 'ongoing' || !local.awaitingHandoff ||
        local.move_count !== receipt.moveCount || localRevision(local) !== receipt.revision ||
        local.last_move_player_index !== receipt.actor || local.turn_of_player_indices?.length !== 1 ||
        local.turn_of_player_indices[0] !== receipt.nextSeat ||
        this.state.selectedMatch?.id !== receipt.matchId || this.state.replayIndex !== null ||
        receipt.selection !== this.selection || receipt.generation !== this.generation) return false;
    const move = local.moves?.at(-1);
    const actor = local.players.find(player => player.player_index === receipt.actor);
    const next = local.players.find(player => player.player_index === receipt.nextSeat);
    return move?.move_number === receipt.moveCount && move.player_index === receipt.actor &&
      move.next_turn_player_indices?.length === 1 && move.next_turn_player_indices[0] === receipt.nextSeat &&
      actor?.id === receipt.actorId && actor.kind === 'human' && actor.active !== false &&
      next?.id === receipt.nextPlayerId && next.kind === 'human' && next.active !== false;
  }
  private discardReplacedLocalTurnFeedback(local: LocalMatch | undefined, previous: LocalMatch | undefined) {
    const receipt = this.localTurnFeedback;
    if (!receipt) return;
    // A storage acknowledgement may replace object identities without replacing the committed move.
    if (!previous || !this.matchesLocalTurnFeedback(receipt, local) ||
        !equal(previous.logicState, local.logicState) ||
        !equal(previous.moves?.at(-1)?.move, local.moves?.at(-1)?.move)) {
      this.localTurnFeedback = null;
    }
  }
  private currentLocalTurnFeedback() {
    const receipt = this.localTurnFeedback;
    const game = this.state.game;
    if (!receipt || !this.state.selectedMatch?.awaitingHandoff || game?.id !== receipt.gameId ||
        game.version !== receipt.gameVersion ||
        !this.matchesLocalTurnFeedback(receipt, this.data.local[receipt.matchId])) return null;
    return turnFeedbackText(game.match_display, receipt.feedback, getLocale(),
      gameTexts(game)?.strings ?? game.declarative_ui?.strings);
  }
  private keepLocalTurnFeedback(next: LocalMatch, selection: number, feedback: TurnFeedback | null) {
    if (selection !== this.selection || this.state.selectedMatch?.id !== next.id) return;
    this.localTurnFeedback = null;
    const actor = next.last_move_player_index;
    const nextSeat = next.turn_of_player_indices?.[0];
    if (!feedback || actor == null || nextSeat == null || actor === nextSeat) return;
    const actorId = next.players.find(player => player.player_index === actor)?.id;
    const nextPlayerId = next.players.find(player => player.player_index === nextSeat)?.id;
    if (!actorId || !nextPlayerId || actorId === nextPlayerId) return;
    const receipt = {matchId: next.id, gameId: next.game_id, gameVersion: next.game_version,
      moveCount: next.move_count, revision: localRevision(next), actor, actorId, nextSeat, nextPlayerId,
      selection, generation: this.generation, feedback};
    if (this.matchesLocalTurnFeedback(receipt, next)) this.localTurnFeedback = receipt;
  }
  private dismissLocalTurnFeedback() {
    if (!this.currentLocalTurnFeedback()) return;
    this.localTurnFeedback = null;
    this.patch({});
  }
  async suggestMove() {
    const guard=this.capture(),selection=this.selection;
    const match=this.state.selectedMatch,game=this.state.game;
    const message=this.presentationMessage(),actor=message?.acting_for_player_index;
    if(!match || !game?.server_code || game.id!==match.game_id || game.version!==match.game_version ||
       actor==null || match.players[actor]?.kind!=='human')throw new Error('It is not your turn');
    const local=match.localMode?this.data.local[match.id]:undefined;
    const check=()=>{
      guard();
      const current=this.state.selectedMatch;
      if(selection!==this.selection || !current || !sameTurn(match,current) ||
         !equal(match.state,current.state) || match.players.length!==current.players.length ||
         match.players.some((p,i)=>p.id!==current.players[i].id || p.active!==current.players[i].active) ||
         (local && (!this.data.local[match.id] || localRevision(this.data.local[match.id])!==localRevision(local))) ||
         this.presentationMessage()?.acting_for_player_index!==actor)
        throw new Error(copyText('Return to the live board and ask for a new move.'));
    };
    const accept=(move:unknown)=>():Promise<void>=>{
      check();
      // Sending disables the acting seat and dismisses the hint. Use the
      // normal online action so a later rejection still reaches the player.
      return local?this.practiceMove(move,{waitForSave:false}):this.actions.submitMove(move);
    };
    const playerId=match.players[actor].id;
    const board=local??match;
    const state=local?local.logicState:match.state;
    let move:JSONValue|undefined;
    if(local || usesPublicRulesState(game)){
      move=await this.callGame(game,'computerMove',[state,playerId],board,'hard');
      check();
      const result=await this.callGame(game,local?'applyMove':'previewMove',[state,playerId,move],board);
      check();
      if(result){
        const next=rulesPosition(result,match.players);
        // Keep the acting player's projection even when the next hand is private.
        const view=usesPublicRulesState(game)?result.state:
          await this.callGame(game,'viewFor',[result.state,playerId],{...board,move_count:board.move_count+1});
        check();
        const turns=next.turn_of_player_indices;
        return {
          message:{...message,view,state:view,move_count:match.move_count+1,
            status:next.status,end_reason:next.end_reason,turn_of_player_indices:turns,
            turn_of_player_index:turns?.[0]??null,last_move_player_index:actor,acting_for_player_index:null},
          accept:accept(move),
        };
      }
    }else{
      // Only the server has the rules state needed to choose a private move.
      if(!this.state.network)throw new Error(copyText('Connect to the internet to get a hint.'));
      const reply=await this.request('POST',`/matches/${encodeURIComponent(match.id)}/hint?expected_move_count=${match.move_count}`);
      check();
      const options=state?.legal_moves??state?.legal;
      move=Array.isArray(options)&&options.length?options.find(option=>equal(option,reply.move)):reply.move;
    }
    if(move==null)throw new Error(copyText('No hint is available for this turn.'));
    // Find the label for this exact move. Never substitute another action
    // if the reducer cannot describe the computer's choice.
    const label=await this.hintLabelExecutor(game.declarative_ui.ui_code,message,move).catch(()=>null);
    check();
    return {message:null,label:label??moveLabel(move),accept:accept(move)};
  }
  private async projectPracticeFeedback(game: Game, original: LocalMatch, next: LocalMatch, actor: number, move: unknown,
      isCurrent: () => boolean) {
    const display = game.match_display;
    const config = display?.local_projection_feedback;
    const code = game.declarative_ui?.ui_code;
    const nextSeat = next.turn_of_player_indices?.[0];
    const outgoing = original.players[actor];
    const incoming = nextSeat === undefined ? undefined : next.players[nextSeat];
    if (!display || !config || typeof code !== 'string' || !permitsProjectionFeedback(config, move) ||
        original.localMode !== 'pass' || original.status !== 'ongoing' || original.awaitingHandoff ||
        original.turn_of_player_indices?.length !== 1 || next.turn_of_player_indices?.length !== 1 ||
        nextSeat === undefined || nextSeat === actor || !next.awaitingHandoff ||
        outgoing?.player_index !== actor || outgoing.kind !== 'human' || outgoing.active === false ||
        incoming?.player_index !== nextSeat || incoming.kind !== 'human' || incoming.active === false ||
        outgoing.id === incoming.id || !isCurrent()) return null;
    const deadline = performance.now() + LOCAL_PROJECTION_FEEDBACK_DEADLINE_MS;
    let expired = false;
    const mayContinue = () => !expired && performance.now() < deadline && isCurrent();
    const project = async () => {
      try {
        // The ordinary saved post-move view belongs to the next viewer.
        const before = await this.callGame(game, 'viewFor', [original.logicState, outgoing.id], original);
        if (!mayContinue()) return null;
        const after = await this.callGame(game, 'viewFor', [next.logicState, outgoing.id], next);
        if (!mayContinue()) return null;
        const input = localFeedbackInput(config, move, actor, nextSeat, before, after);
        if (!input || !mayContinue()) return null;
        const result = await this.projectionFeedbackExecutor(code, input);
        return mayContinue() ? readLocalProjectionFeedback(display, result) : null;
      } catch {
        // Optional feedback must never block play or log private values.
        return null;
      }
    };
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<null>(resolve => {
      timer = setTimeout(() => { expired = true; resolve(null); }, LOCAL_PROJECTION_FEEDBACK_DEADLINE_MS);
    });
    try {
      return await Promise.race([timeout, project()]);
    } finally {
      clearTimeout(timer);
    }
  }
  private sameProjectionFeedbackBase(before: LocalMatch, current: LocalMatch) {
    return current.game_id === before.game_id && current.game_version === before.game_version &&
      current.localMode === before.localMode && current.practiceSeed === before.practiceSeed &&
      current.created_at === before.created_at && equal(current.players, before.players) &&
      equal(current.turn_of_player_indices, before.turn_of_player_indices) &&
      equal(current.moves?.at(-1)?.move, before.moves?.at(-1)?.move);
  }
  private async applyPracticeTurn(original:LocalMatch,game:Game,move:any,isCurrent:()=>boolean) {
    // The game runtime returns fresh state. Only new frames are appended so a
    // turn can reuse the in-memory history without copying every previous board.
    const next={...original};
    const actor=next.localMode==='pass'?next.turn_of_player_indices?.find(i=>next.players[i].kind==='human'):localHumanSeat(next);
    if(actor===undefined||!next.turn_of_player_indices?.includes(actor))throw new Error('It is not your turn');
    const privatePass = original.localMode === 'pass' && requiresPassAndPlayHandoff(game);
    const projection = privatePass ? game.match_display?.local_projection_feedback : undefined;
    // Use the same accepted input for rules, history and the optional feedback selector.
    const useProjection = !!projection && permitsProjectionFeedback(projection, move);
    if (useProjection) move = JSON.parse(JSON.stringify(move));
    const result = await this.callGame(game, 'applyMove', [next.logicState, next.players[actor].id, move], next);
    await this.practiceResult(game, next, result, true, actor);
    next.moves[next.moves.length-1].move=move;
    const human=performance.now();
    await this.practiceComputers(game,next);
    const computer=performance.now();
    next.awaitingHandoff=privatePass&&next.status==='ongoing'&&next.turn_of_player_indices?.[0]!==actor;
    next.local_revision=localRevision(original)+1;next.cloud_pending=true;
    const turnTrace={
      move_number:original.move_count+1,actor,
      computer_moves:next.move_count-original.move_count-1,
      next_actors:next.turn_of_player_indices,
    };
    const handoff = next.awaitingHandoff && next.move_count === original.move_count + 1 && next.last_move_player_index === actor;
    const feedback = !handoff ? null : useProjection
      ? await this.projectPracticeFeedback(game, original, next, actor, move, isCurrent)
      : readTurnFeedback(game.match_display, result.local_turn_feedback);
    return {next,human,computer,turnTrace,feedback,projectedFeedback: useProjection && !!feedback};
  }
  private observePracticeTurn(next:LocalMatch) {
    if(next.localMode==='computer')this.observations.set(next.id,(next.moves||[]).slice(-(LOCAL_COMPUTER_MOVE_LIMIT+1)).map(move=>({
      view:move.new_state,move_count:move.move_number,last_move_player_index:move.player_index,
      turn_of_player_indices:move.next_turn_player_indices,
    })));
  }
  private async saveDeviceTurns(repository:AccountRepository,owner:string) {
    const journal=repository.deviceTurns(owner)!;
    const generation=this.generation;
    const current=()=>this.generation===generation&&this.repository===repository&&this.identity()===owner;
    const start=performance.now();
    try {await journal.persist();}
    catch(error){
      if(current())this.patch({storageError:this.turnSaveError});
      throw error;
    }
    if(current()){
      recordDiagnosticEvent('local_move_journal_saved',{duration_ms:Math.round(performance.now()-start)});
      this.publishData(this.data);
      if(this.state.storageError===this.turnSaveError)this.patch({storageError:null});
    }
    const checkpoint=repository.checkpointTurns(owner);
    if(this.turnCheckpoint!==checkpoint){
      this.turnCheckpoint=checkpoint;
      void checkpoint.catch(error=>reportCacheFailure('turn-checkpoint',error)).then(()=>{
        if(current()&&!this.localOnly&&this.state.account&&isOnline())void this.sync().catch(()=>{});
      });
    }
  }
  private async flushDeviceTurns(){
    const owner=this.identity();
    if(this.repository.deviceTurns(owner)?.hasPending)await this.saveDeviceTurns(this.repository,owner);
  }
  async practiceMove(move:any,options:PracticeMoveOptions={}) {
    if(!this.state.account&&!this.localOnly)throw new Error(copyText('Log in to save your matches in the cloud.'));
    const selected=this.state.selectedMatch as LocalMatch | null;
    if(!selected)throw new Error('Choose a local match first');
    if(!this.data.local[selected.id]&&(!selected.localMode||!await this.recoverOpenLocalMatch(selected.id)))return;
    if(this.state.replayIndex!==null||this.awaitingLocalHandoff(this.data.local[selected.id]))throw new Error('Return to the live board and confirm the next player is ready');
    const guard=this.capture(),owner=this.identity(),repository=this.repository;
    const selection=this.selection, generation=this.generation;
    const feedbackIsCurrent=()=>this.selection===selection && this.generation===generation &&
      this.state.selectedMatch?.id===selected.id && this.state.replayIndex===null;
    const started=performance.now(),packagePath=`/games/${selected.game_id}/versions/${selected.game_version}`;
    const {game_id:gameId,game_version:version}=selected;
    const retained=this.exactPackage(gameId,version),displayed=this.state.game;
    const boardChanged=(data:AccountData)=>{
      const original=data.local[selected.id];
      return !original||original.game_id!==gameId||original.game_version!==version||
        original.move_count!==selected.move_count||original.status!=='ongoing'||
        this.awaitingLocalHandoff(original,data);
    };
    const apply=async(data:AccountData)=>{
      const original=data.local[selected.id];
      const stored=data.responses[packagePath];
      const packageToSave=isValidDownloadedGame(stored,gameId,version) ? stored
        : isValidDownloadedGame(retained,gameId,version) ? retained : undefined;
      // Cache writes can fail while the verified, pinned board remains open.
      // Its rules are safe to run, but its localized presentation stays in memory.
      const game=packageToSave ?? (isValidDownloadedGame(displayed,gameId,version) ? displayed : undefined);
      if(!game?.server_code)throw new Error('Download this game once before playing offline');
      const result=await this.applyPracticeTurn(original,game,move,feedbackIsCurrent);guard();
      const presentation = options.beforeHandoff;
      const {next} = result;
      const actor = next.last_move_player_index;
      const nextSeat = next.turn_of_player_indices?.[0];
      // The saved view is already for the incoming player. Keep the outgoing
      // view ephemeral and render it before publishing the handoff. The normal
      // selection and revision checks below still guard the eventual commit.
      if (presentation && next.awaitingHandoff && original.localMode === 'pass' &&
          actor != null && actor === presentation.actor && original.players[actor]?.kind === 'human' &&
          nextSeat != null && nextSeat !== actor && next.turn_of_player_indices?.length === 1 &&
          original.move_count === presentation.moveCount && next.move_count === original.move_count + 1 &&
          feedbackIsCurrent()) {
        let timer: ReturnType<typeof setTimeout> | undefined;
        let expired = false;
        const show = async () => {
          const view = await this.callGame(game, 'viewFor', [next.logicState, original.players[actor].id], next);
          if (!expired && feedbackIsCurrent()) await presentation.show(view, nextSeat);
        };
        try {
          await Promise.race([show(), new Promise<void>(resolve => {
            timer = setTimeout(() => { expired = true; resolve(); }, 1500);
          })]);
        } catch {
          // Optional presentation cannot prevent a valid turn or log private data.
        } finally {
          clearTimeout(timer);
        }
        guard();
      }
      return {...result,original,packageToSave};
    };
    const journal=repository.deviceTurns(owner);
    if(journal){
      const data=journal.display(this.data);
      if(boardChanged(data))throw new Error('Local match changed. Refresh before moving.');
      const {next,original,human,computer,turnTrace,feedback,projectedFeedback}=await apply(data);
      const current=journal.display(this.data).local[next.id];
      if(selection!==this.selection||this.state.replayIndex!==null||!current||current.status!=='ongoing'||this.awaitingLocalHandoff(current)||
        current.move_count!==original.move_count||
        localRevision(current)!==localRevision(original)||!equal(current.logicState,original.logicState))
        throw new Error('Local match changed. Refresh before moving.');
      journal.stage(deviceTurn(requestId(),original,next));
      this.keepLocalTurnFeedback(next, selection,
        projectedFeedback && !this.sameProjectionFeedbackBase(original, current) ? null : feedback);
      this.observePracticeTurn(next);
      this.publishData(this.data, next);
      recordDiagnosticEvent('local_move_timing',{...turnTrace,in_memory:true,wait_for_store_ms:0,read_ms:0,
        human_rules_and_view_ms:Math.round(human-started),computer_ms:Math.round(computer-human),
        save_ms:0,publish_ms:Math.round(performance.now()-computer)});
      const saved=this.saveDeviceTurns(repository,owner);
      if(options.waitForSave===false)void saved.catch(()=>{});
      else await saved;
      return;
    }
    const refreshChangedBoard = (data: AccountData) => {
      this.publishData(data);
      if (!data.local[selected.id] && this.state.selectedMatch?.id === selected.id) this.clearMatch();
      recordDiagnosticEvent('local_move_board_updated');
    };
    const initial = await repository.read(owner), read = performance.now();
    guard();
    if (selection !== this.selection || this.state.replayIndex !== null) return;
    if (boardChanged(initial)) {
      refreshChangedBoard(initial);
      return;
    }
    const {next,original,packageToSave,human,computer,turnTrace,feedback,projectedFeedback} = await apply(initial);
    const addedMoves = next.moves.slice(original.moves?.length ?? 0);
    const queued = performance.now();
    await repository.lock(owner, async () => {
      const acquired = performance.now(), data = await repository.read(owner), reread = performance.now();
      guard();
      if (selection !== this.selection || this.state.replayIndex !== null) return;
      const current = data.local[next.id];
      if (boardChanged(data) || localRevision(current) !== localRevision(original) ||
          current.localMode !== original.localMode || current.practiceSeed !== original.practiceSeed ||
          current.created_at !== original.created_at || !equal(current.players, original.players) ||
          !equal(current.turn_of_player_indices, original.turn_of_player_indices) ||
          !equal(current.logicState, original.logicState)) {
        refreshChangedBoard(data);
        return;
      }
      // A sync acknowledgement or cache update may have arrived while the rules ran.
      if (packageToSave && !isValidDownloadedGame(data.responses[packagePath], gameId, version)) {
        data.responses[packagePath] = packageToSave;
      }
      const committed: LocalMatch = {
        ...current, state: next.state, logicState: next.logicState, status: next.status,
        outcome: next.outcome, end_reason: next.end_reason, awaitingHandoff: next.awaitingHandoff,
        turn_of_player_indices: next.turn_of_player_indices, last_move_player_index: next.last_move_player_index,
        move_count: next.move_count, moves: [...(current.moves ?? []), ...addedMoves],
        local_revision: next.local_revision, cloud_pending: true,
      };
      data.local[next.id] = committed;
      const saving = performance.now();
      await repository.write(owner, data);
      guard();
      const saved=performance.now();
      this.keepLocalTurnFeedback(committed, selection,
        projectedFeedback && !this.sameProjectionFeedbackBase(original, current) ? null : feedback);
      this.observePracticeTurn(committed);this.publishData(data, committed);
      recordDiagnosticEvent('local_move_timing',{...turnTrace,wait_for_store_ms:Math.round(acquired-queued),read_ms:Math.round(read-started+reread-acquired),
        human_rules_and_view_ms:Math.round(human-read),computer_ms:Math.round(computer-human),save_ms:Math.round(saved-saving),
        publish_ms:Math.round(performance.now()-saved)});
    });
    if(!this.localOnly&&this.state.account&&isOnline())void this.sync().catch(()=>{});
  }
  async revealLocal() { if (this.currentLocalTurnFeedback()) return; const id = this.state.selectedMatch?.id; if (!id) return; await this.repository.mutate(this.identity(), data => { if (data.local[id]) {data.local[id].awaitingHandoff = false;data.local[id].local_revision = localRevision(data.local[id])+1;data.local[id].cloud_pending=true;} }); await this.reloadData(); if (!this.localOnly && this.state.account && isOnline()) void this.sync().catch(() => {}); }
  async resignPractice(id: string) {
    const guard=this.capture(),owner=this.identity(),selection=this.selection;
    await this.flushDeviceTurns();
    guard();
    const data=await this.repository.mutate(owner,data=>{
      guard();
      const match=data.local[id];
      if (selection!==this.selection||this.state.selectedMatch?.id!==id||
          !match||singlePlayerKind(match)!=='computer'||match.status!=='ongoing')
        throw new Error(copyText('Choose an ongoing match against the computer.'));
      data.local[id]={...match,status:'over',outcome:{kind:'loss'},end_reason:'player_left',
        turn_of_player_indices:null,local_revision:localRevision(match)+1,cloud_pending:true};
      return data;
    });
    guard();
    this.publishData(data);
    if (!this.localOnly&&this.state.account&&isOnline()) void this.sync().catch(()=>{});
  }
  async removeSavedMatch(id: string, expected: Match) {
    const guard=this.capture(),owner=this.identity(),token=this.selection;
    await this.repository.mutate(owner,data=>{
      guard();
      const match=data.local[id];
      if (!match || !singlePlayerKind(match) || !needsCloudSave(match) && !data.conflicts[id] && !data.queues[id]?.length)
        throw new Error(copyText('Choose an unsynced single-player save first.'));
      const current={...match,pending:data.queues[id]?.length || 0,conflict:data.conflicts[id] || null};
      if (expected.id !== id || !equal(savedMatchBranch(current),savedMatchBranch(expected)))
        throw new Error(copyText('This saved copy changed. Review it again before removing it.'));
      retireSavedMatch(data,id);
    });
    guard();
    const removedSelected=token===this.selection && this.state.selectedMatch?.id===id;
    if(removedSelected)this.clearMatch();
    await this.reloadData();guard();
    this.patch({myMatches:this.state.myMatches.filter(match=>match.id!==id)});
    return removedSelected && this.selection===token+1 && this.state.selectedMatch===null;
  }
  deleteSinglePlayer(id: string): Promise<void> {
    const active = this.deletingMatches.get(id);
    if (active) return active;
    const deletion = this.deleteSinglePlayerMatch(id).finally(() => {
      if (this.deletingMatches.get(id) !== deletion) return;
      this.deletingMatches.delete(id);
      this.patch({deletingMatchIds: [...this.deletingMatches.keys()]});
    });
    this.deletingMatches.set(id, deletion);
    this.patch({deletingMatchIds: [...this.deletingMatches.keys()]});
    return deletion;
  }
  private async deleteSinglePlayerMatch(id: string) {
    const guard=this.capture(),match=this.data.local[id];
    if(!match) {
      if(this.localOnly)return this.archiveMatch(id,{retire:true});
      if(!this.state.account||!isOnline())throw new Error(copyText('Connect to the internet to delete this cloud match.'));
      let remote: Match;
      try { remote=await this.request('GET',`/matches/${encodeURIComponent(id)}`); }
      catch(error) { guard(); if(isMatchNotFound(error))return this.purgeMissingMatch(id,true); throw error; }
      guard();
      if(!singlePlayerKind(remote))throw new Error(copyText('Choose a single-player match first.'));
      try { await this.request('DELETE',`/matches/${encodeURIComponent(id)}`); }
      catch(error) { guard(); if(isMatchNotFound(error))return this.purgeMissingMatch(id,true); throw error; }
      guard();
      return this.archiveMatch(id,{deleted:true,retire:true});
    }
    if (!this.localOnly) {
      if (!this.state.account || !isOnline()) throw new Error(copyText('Connect to the internet to delete this cloud match.'));
      await this.sync(undefined,id);guard();
      const latest=this.data.local[id];
      if (!latest || needsCloudSave(latest) || this.data.conflicts[id]) throw new Error(copyText('Save or resolve this match before deleting it.'));
      try { await this.request('DELETE',`/matches/${encodeURIComponent(id)}`); }
      catch(error) { guard(); if(isMatchNotFound(error))return this.purgeMissingMatch(id,true); throw error; }
      guard();
    }
    await this.archiveMatch(id,{deleted:true,retire:true});
  }
  private localHistory(match: LocalMatch) {
    return { initial_state: match.initialState, initial_turn_player_indices: match.initialTurn, moves: match.moves, total: match.move_count };
  }
  async loadHistory() {
    const match = this.state.selectedMatch; if (!match) return;
    const guard = this.capture(); const token = this.selection; const replayToken = this.replaySelection;
    const local = this.data.local[match.id]; let history: any;
    if (local) history = this.localHistory(local);
    else if (this.paginated) {
      const result = await this.read(`/v2/matches/${encodeURIComponent(match.id)}/history?start=0&limit=100`); history = { ...result, moves: result.items, nextStart: result.next_start };
    } else history = await this.read(`/matches/${encodeURIComponent(match.id)}/history`);
    guard(); if (token === this.selection && replayToken === this.replaySelection) this.patch({ history }); return history;
  }
  async replay(index: number | null) {
    const replayToken = ++this.replaySelection; const match = this.state.selectedMatch; if (!match) return; if (index === null) { this.patch({ replayIndex: null }); return; }
    const local = this.data.local[match.id];
    if (this.awaitingLocalHandoff(local)) throw new Error(copyText('Confirm the next player is ready before viewing history.'));
    const guard = this.capture(); const token = this.selection; let wanted = Math.max(0, Math.min(match.move_count, index));
    let history = this.state.history;
    // Returning live keeps the last replay snapshot, even as new moves are saved.
    if (local) history = this.localHistory(local);
    else if (this.paginated) {
      const offset=Math.max(0,wanted-1);
      const current=()=>token===this.selection&&replayToken===this.replaySelection;
      try {
        const result=await this.read(`/v2/matches/${encodeURIComponent(match.id)}/history?start=${offset}&limit=1`,
          true,undefined,true,current);
        history={...result,moves:result.items,offset,total:result.total};
      } catch(error) {
        guard();
        if(!current())return;
        if(error instanceof ApiTimeoutError)throw new ApiTimeoutError(copyText('Match history took too long to load. Try again.'));
        throw error;
      }
    } else if (!history) history = await this.loadHistory();
    guard(); if (token !== this.selection || replayToken !== this.replaySelection) return;
    if (wanted === 0 && match.move_count > 0 && history?.initial_turn_player_indices === null) wanted = 1;
    const move = wanted === 0 && history && Object.hasOwn(history, 'initial_state') ? { new_state: history.initial_state } : history?.moves?.[wanted - 1 - (history.offset || 0)];
    if (!move || !Object.hasOwn(move, 'new_state')) throw new Error(copyText('This history frame is not available. Try another move.'));
    this.patch({ history, replayIndex: wanted }); return wanted;
  }
  private async recoverPresentation(match: Match, previous?: Match) {
    const guard = this.capture(); const token = this.selection;
    const current=()=>{
      const selected=this.state.selectedMatch;
      return token===this.selection && selected?.id===match.id && selected.game_version===match.game_version &&
        selected.move_count===match.move_count && selected.status===match.status;
    };
    if (!current()) return;
    let snapshots = this.observations.get(match.id) || [];
    const delta = previous?.id === match.id ? match.move_count - previous.move_count : null;
    if (match.move_count > 0 && (delta === null || delta > 1 || delta < 0 || !snapshots.length)) {
      const start = Math.max(0, match.move_count - 12); let moves: any[] = [];
      if (this.data.local[match.id]) moves = this.data.local[match.id].moves.slice(start);
      else if (this.paginated) moves = (await this.read(`/v2/matches/${encodeURIComponent(match.id)}/history?start=${start}&limit=${match.move_count - start}`)).items;
      else if (match.move_count <= 12) moves = (await this.read(`/matches/${encodeURIComponent(match.id)}/moves`)).slice(start);
      guard(); if (!current()) return;
      if (Array.isArray(moves) && moves.length === match.move_count - start && moves.every((move, index) =>
        Object.hasOwn(move, 'new_state') && Number.isInteger(move.player_index) && move.player_index >= 0 && move.player_index <= 9 &&
        (move.move_number === start + index + 1 || this.data.local[match.id] && move.move_number === undefined))) {
        snapshots = moves.map((move, index) => ({view:move.new_state,move_count:start+index+1,
          last_move_player_index:move.player_index,turn_of_player_indices:move.next_turn_player_indices}));
      }
    }
    // A newer delivery can interrupt playback before this board is painted.
    // The current board then becomes an intermediate frame of the next batch.
    if (!snapshots.some(item => item.move_count === match.move_count)) snapshots = [...snapshots, {
      view:match.state,move_count:match.move_count,last_move_player_index:match.last_move_player_index ?? null,
      turn_of_player_indices:match.turn_of_player_indices,
    }];
    this.observations.set(match.id, snapshots.filter(item => item.move_count <= match.move_count).slice(-12)); this.patch({});
  }
  presentationHistory() {
    const match=this.state.selectedMatch;
    return match&&this.state.replayIndex===null?this.observations.get(match.id)||[]:[];
  }
  presentationMessage(): any {
    const match = this.state.selectedMatch; if (!match) return null;
    const local = this.data.local[match.id];
    const replay = this.state.replayIndex, history = this.state.history;
    const frame = replay === null ? local?.moves?.at(-1) : !history ? undefined : replay === 0
      ? {new_state: history.initial_state, next_turn_player_indices: history.initial_turn_player_indices}
      : history.moves?.[replay - 1 - (history.offset || 0)];
    let view = match, replayActor: number | null = null;
    if (replay !== null && frame) {
      view = {...match, state: frame.new_state, turn_of_player_indices: frame.next_turn_player_indices,
        move_count: replay, status: frame.next_turn_player_indices === null ? 'over' : 'ongoing'};
      replayActor = Number.isInteger(frame.player_index) ? frame.player_index : null;
    }
    // Ongoing frames follow the next human. Older finishes were projected for
    // the first human, so never infer their viewer from the last move alone.
    const terminalViewer = view.status === 'over' && Number.isInteger(frame?.viewer_player_index) &&
      frame.viewer_player_index === frame.player_index && match.players[frame.player_index]?.kind === 'human'
      ? frame.viewer_player_index : null;
    const seat = !local ? onlinePlayerIndex(match, this.state.account) : local.localMode === 'pass'
      ? view.turn_of_player_indices?.find(i => match.players[i].kind === 'human') ?? terminalViewer ?? localHumanSeat(match)
      : localHumanSeat(match);
    const allowed = replay === null && !match.matchmaking_paused && !this.sendingMoves.has(match.id) && !match.pending && (local || !match.conflict) && (!local || this.state.account || this.localOnly) && !this.awaitingLocalHandoff(local) && view.status === 'ongoing' && seat !== null && view.turn_of_player_indices?.includes(seat);
    // A departed player still saw their own projection after settlement.
    const viewer = seat ?? (match.status === 'over' && this.state.game && usesPublicRulesState(this.state.game)
      ? match.players.find(p => isAccountUser(this.state.account, p.user_id))?.player_index ?? null : null);
    const texts = this.state.game ? gameTexts(this.state.game) : null;
    return { type: 'state_changed', state: view.state ?? null, view: view.state ?? null, players: match.players.map(p => ({ player_index: p.player_index, player_id: p.id, kind: p.kind, active: p.active !== false, name: matchPlayerLabel(p,this.state), picture_url: p.user_id ? this.state.profiles[p.user_id]?.picture_url || '' : '' })), turn_of_player_indices: view.turn_of_player_indices, turn_of_player_index: view.turn_of_player_indices?.[0] ?? null, my_player_index: viewer, acting_for_player_index: allowed ? seat : null, status: view.status, end_reason: view.end_reason, local_play_mode: match.localMode ?? null, move_count: view.move_count, last_move_player_index: replay === null ? match.last_move_player_index ?? null : replayActor, token_pot: view.token_pot || 0, replay: replay === null ? null : { index: replay, total: match.move_count }, presentation_history: reducerHistory(this.presentationHistory()), locale: getLocale(), direction: getDirection(), strings: texts?.strings || this.state.game?.declarative_ui?.strings || {} };
  }
  private async clearDownloads() {
    const guard = this.capture(), owner = this.identity();
    await this.flushDeviceTurns();
    guard();
    if (this.state.account && !this.localOnly && isOnline()) {
      await Promise.allSettled([this.sync(), this.flushChat()]);
      guard();
    }
    // Stop a background download pass from immediately refilling the cache.
    ++this.matchIndexRevision;
    this.offlineDownloadAfter = Date.now() + 60000;
    await this.repository.clearDownloads(guard);
    guard();
    this.volatileResponses.delete(owner);
    await this.reloadData();
    guard();
    return this.repository.deviceStorageBytes();
  }

  actions = {
    finishTokenReward: (id: number) => {
      const queue = this.state.tokenRewards;
      if (queue?.[0]?.id === id) this.patch({tokenRewards: queue.slice(1)});
    },
    deviceStorageBytes: () => this.repository.deviceStorageBytes(),
    clearDownloads: () => this.clearDownloads(),
    flushDeviceTurns: () => this.flushDeviceTurns(),
    clearNotifications: (throughId: string) => this.clearNotifications(throughId),
    dismissNotification: (id: string) => this.readNotification(id, true),
    refreshAttentionCounts: () => this.refreshAttentionCounts(),
    refreshNotifications: (more = false) => this.refreshNotifications(more),
    readNotification: (id: string, errorDisplay: 'global' | 'inline' = 'global') =>
      this.perform(() => this.readNotification(id), false, errorDisplay),
    snoozeNotificationReminder: () => this.snoozeNotificationReminder(), claimNotificationPrompt: (subscribed = false) => this.claimNotificationPrompt(subscribed), dismissNotificationPrompt: () => this.patch({notificationPrompt: false, notificationTurnUnchanged:undefined, notificationPromptReady: false, creationReminder: false}),
    retryLoginMethods: () => this.fetchAuth().catch(() => {}),
    refreshMatchList: () => this.refreshMatchList(),
    bootstrap: (baseUrl?: string, localOnly = false,initialUrl?:string) => this.bootstrap(baseUrl, localOnly,initialUrl), refresh: () => this.refresh(), syncPendingSaves: (manual = false) => this.syncPendingSaves(manual),
    blockedSaveBoard: (id: string) => this.blockedSaveBoard(id),
    retryBlockedSave: (id: string, reason: string) => this.retryBlockedSave(id, reason),
    refreshProfile: () => this.refreshProfile(), refreshMatch: () => this.refreshMatch(),
    refreshSavedGames: () => this.list('savedGames'),
    refreshLocalMatchFromStorage: (key?:string|null) => this.refreshLocalMatchFromStorage(key),
    rememberAttribution:(url:string)=>this.rememberAttribution(url),
    acceptChatInvite:(code:string)=>this.acceptChatInvite(code),
    watchInvite:()=>{if(this.requestedLink?.kind==='invite')this.requestedLink=this.state.selectedMatch?{kind:'match',id:this.state.selectedMatch.id}:null;},
    loadSavedContacts: async () => {
      if (this.state.account && this.state.supportsSavedContacts && !this.state.savedAddressBook && this.state.network) await this.loadAddressBook();
    },
    importAddressBook: async (book: PhoneContact[]) => {
      await this.saveAddressBook(book, this.capture());
    },
    deleteAddressBook: async () => {
      const guard = this.capture();
      let more: boolean;
      do {
        const result = await this.request('DELETE', '/messenger/contacts');
        guard();
        if (typeof result?.more !== 'boolean') throw new Error('Could not confirm contact deletion.');
        more = result.more;
      } while (more);
      ++this.addressBookRevision;
      this.patch({savedAddressBook: {found: [], unmatched: []}});
    },
    queueChat:(room:string,id:string,text:string,file?:Blob)=>this.queueChat(room,id,text,file),
    removeChatDraft:(id:string)=>this.removeChatDraft(id),
    analyticsRequest: (method: 'GET'|'POST', path:string) => this.request(method,'/users/me/analytics'+path),
    messengerRequest: (method: string,path:string,body?:unknown) => this.request(method,path,body),
    // A panel handling its own errors must neither replace nor clear another
    // action's banner. request() still guards the response against account changes.
    request: (method: string, path: string, body?: any, errorDisplay: 'global' | 'inline' = 'global') =>
      errorDisplay === 'inline' ? this.request(method, path, body) : this.perform(() => this.request(method, path, body), false),
    listPreviousOpponents: (matchId: string) => this.request('GET', `/matches/${encodeURIComponent(matchId)}/previous-opponents`),
    requestRematch: async (match: Match) => {
      const guard = this.capture();
      const next: Match = await this.request('POST', `/matches/${encodeURIComponent(match.id)}/rematch`);
      guard();
      if (match.rematch_match_id !== next.id && next.owner_user_id === this.turnIdentity()) this.offerCreationReminder();
      return next;
    },
    recordInviteShare:(id:string,channel:InviteShareChannel)=>this.request('POST',`/matches/${encodeURIComponent(id)}/share`,{channel}).catch(()=>{}),
    searchGames: (query: string) => this.perform(async () => { this.patch({ query, games: [], cursors: { ...this.state.cursors, games: null } }); await this.list('games'); }),
    suggestGames: (query: string) => this.suggestGames(query),
    prefetchGamesCarousel: (kind: GameCarousel) => this.refreshCarousel(kind),
    observeGamesCarousel: (kind: GameCarousel) => {
      this.visibleCarousels.add(kind);
      void this.refreshCarousel(kind).catch(()=>{});
      return () => { this.visibleCarousels.delete(kind); };
    },
    prepareMatches:(matches:Match[])=>this.prepareMatches(matches),
    loadMatchRow: (section:MatchRow)=>this.loadMatchRow(section),
    loadMoreGames: (kind: GameCarousel) => this.loadCarousel(kind, true),
    loadMore: (kind: ListKind) => kind === 'savedGames'
      ? this.list(kind, true)
      : this.perform(() => this.list(kind, true)),
    unlinkLogin: (kind:string, identifier:string) => this.perform(() => this.unlinkLogin(kind,identifier), false),
    resolveLink: (action:'keep'|'switch'|'merge') => this.perform(() => this.resolveLink(action), false),
    completeEmailLink: (token:string) => this.perform(async()=>{
      const guard=this.capture();
      const auth=await this.request('POST','/auth/email/magic/consume?link=true',{token});
      guard();
      await this.saveLogin(auth);
    }),
    completeGoogleRedirect: (ticket: string, nonce: string, accountId: string | null) => this.perform(async () => {
      const guard = this.capture();
      const account = this.state.account;
      // A browser restart can recover the saved login during Google's
      // round trip. Discard the redundant sign-in without linking or switching.
      if (account && accountId === null) return;
      if ((account?.id ?? null) !== accountId) {
        throw new Error(copyText('This sign-in request is no longer active. Try again.'));
      }
      const attribution = await this.signupAttribution();
      guard();
      const auth = await this.api.request('POST', '/auth/google/redirect/exchange',
        {ticket, nonce, ...attribution}, account ?? null);
      guard();
      await this.saveLogin(auth);
    }),
    completeOAuthLink: (provider:string,ticket:string,intentGuard?:()=>void) => this.perform(async()=>{
      const guard=this.capture();
      intentGuard?.();
      const auth=await this.request('POST','/auth/oauth/'+encodeURIComponent(provider)+'/link/complete',{ticket});
      guard();intentGuard?.();
      return this.saveLogin(auth,intentGuard);
    }),
    selectGame: (id: string, fromLink = false) => this.perform(() => this.selectGame(id,fromLink)), selectMatch: (id: string, initialMatch?: Match) => this.perform(() => this.selectMatch(id, undefined, initialMatch)), clearMatch: () => this.clearMatch(), clearGame: () => this.clearGame(), importLogin: (response: any, mode?: 'muse-review') => this.perform(async()=>{
      if (mode === 'muse-review') {
        const [login] = Array.isArray(response?.linked_accounts) ? response.linked_accounts : [];
        if (response.linked_accounts?.length === 1 && login?.kind === 'review' &&
            /^muse(?:[1-9]|1[0-9]|20)$/.test(login.identifier)) await this.saveLogin(response);
      } else if (!this.state.account) {
        await this.saveLogin(response);
      }
    }),
    guest: (name: string,intentGuard?:()=>void) => this.perform(() => this.guest(name,intentGuard)),
    requestCode: (method: 'email' | 'phone', value: string, delivery?: string, country?: CountryCode) => this.perform(() => this.requestCode(method, value, delivery, country),true,'inline'),
    browserLogin: (link = false,intentGuard?:()=>void,verifiedOnly=false) => this.perform(() => this.browserLogin(link,intentGuard,verifiedOnly)),
    verifyCode: (method: 'email' | 'phone', id: string, code: string, name?: string, link?: boolean,intentGuard?:()=>void) => this.perform(() => this.verifyCode(method, id, code, name, link,intentGuard),true,'inline'), google: (token: string, link?: boolean,intentGuard?:()=>void) => this.perform(() => this.google(token, link,intentGuard)),
    requestAccountDeletion: () => this.perform(() => this.changeAccountDeletion(true), false), cancelAccountDeletion: () => this.perform(() => this.changeAccountDeletion(false), false),
    switchAccount: (id: string,intentGuard?:()=>void) => this.perform(() => this.switchAccount(id,intentGuard)), logout: (id?: string) => this.perform(() => this.logout(id)), updateProfile: (patch: any) => this.perform(() => this.updateProfile(patch)),
    createMatch: (options: any) => this.perform(() => this.createMatch(options)),
    matchRandomOpponent: (gameId: string, playerCount: number) => this.perform(() => this.matchRandomOpponent(gameId, playerCount)),
    matchCommunity: (gameId: string, playerCount: number) => this.perform(() => this.matchCommunity(gameId, playerCount)),
    joinCommunityLink: (gameCode:string, playerCount?:number):Promise<Match> => {
      const count = playerCount === undefined ? '' : '?player_count=' + playerCount;
      return this.request('POST', '/matches/community/' + encodeURIComponent(gameCode) + count);
    },
    matchmakingBracket: (gameId: string): Promise<{lower:number;upper:number}> =>
      this.request('GET', `/matches/random-opponent/bracket?game_id=${encodeURIComponent(gameId)}`),
    matchAction: (action: 'join' | 'start' | 'ready' | 'leave' | 'rematch' | 'decline-rematch' | 'maybeLeave' | 'playerLeft' | 'invite-opponent', body?: any) => this.perform(() => this.matchAction(action, body)), removePlayer: (id: string) => this.perform(() => this.removePlayer(id)),
    deleteMatchCategory: (category: MatchRow) => this.perform(() => this.deleteMatchCategory(category), false),
    deleteSelectedMatches: (targets: BulkTarget[]) => this.perform(() => this.deleteSelectedMatches(targets), false),
    dismissMatchDeletion: () => {if (!this.state.matchDeletion?.running) this.patch({matchDeletion:null});},
    leaveMatch: (id?: string) => this.perform(() => this.leaveMatch(id)), archiveMatch: (id: string) => this.perform(() => this.archiveMatch(id)), purgeMissingMatch: (id: string) => this.perform(() => this.purgeMissingMatch(id)), submitMove: (move: any) => this.perform(() => this.submitMove(move), false), resolveConflict: (id: string) => this.perform(() => this.resolveConflict(id)), sendMatchReaction: (matchId: string, emote: string) => this.perform(() => this.sendMatchReaction(matchId, emote), false),
    suggestMove: () => this.suggestMove(),
    playAchievement: (badge: Achievement, record: AchievementRecord) => this.perform(() => this.playAchievement(badge, record)),
    playDailyMission: (mission: MatchMission, playedGameIds?: string[]) => this.perform(() => this.playDailyMission(mission, playedGameIds)),
    startBundledPractice: (options: PracticeOptions) => this.perform(() => this.startPractice(bundled.id, options)),
    startPractice: (id: string, options?: PracticeOptions) => this.perform(() => this.startPractice(id, options), true, options?.fromGameDetail ? 'inline' : 'global'),
    practiceMove: (move:any,options?:PracticeMoveOptions) => this.perform(() => this.practiceMove(move,options),false), localTurnFeedback: () => this.currentLocalTurnFeedback(), dismissLocalTurnFeedback: () => this.dismissLocalTurnFeedback(),
    revealLocal: () => this.perform(() => this.revealLocal()), resignPractice: (id: string) => this.perform(() => this.resignPractice(id)), deleteLocal: (id: string) => this.perform(() => this.deleteSinglePlayer(id)), removeSavedMatch: (id: string, expected: Match) => this.perform(() => this.removeSavedMatch(id,expected)),
    loadHistory: () => this.perform(() => this.loadHistory()), replay: (index: number | null) => this.perform(() => this.replay(index), false), presentationMessage: () => this.presentationMessage(), presentationHistory: () => this.presentationHistory(),
    saveGame: (id: string, saved: boolean, game?: Game) => this.perform(async () => {
      const guard=this.capture();
      await this.request(saved ? 'PUT' : 'DELETE', `${this.paginated ? '/v2' : ''}/users/me/saved-games/${encodeURIComponent(id)}`);
      guard();
      // The mutation is confirmed. Refresh the saved page, but don't treat a
      // later list timeout as a failed save; reconcile locally from the game
      // summary so the star and carousel reflect the confirmed write.
      try { await this.list('savedGames'); } catch { guard(); }
      guard();
      const known=game??this.state.savedGames.find(item=>item.id===id);
      const current=this.state.savedGames;
      const savedGames=saved
        ? known ? unique([savedGameSummary(known),...current.filter(item=>item.id!==id)]) : current
        : current.filter(item=>item.id!==id);
      this.patch({savedGames});
      await this.cache(listPaths.savedGames,savedGames);
    },false),
    openInvite: (token: string, options?: {joinSignedIn?: boolean}) => this.perform(() => this.openInvite(token,options)),
    acceptInvite: (token: string) => this.perform(() => this.acceptInvite(token)),
    setLocale: (locale: string) => this.perform(async () => {
      const guard = this.capture();
      if (!await setLocale(locale)) return;
      guard();
      this.patch({ locale });
      const {account, baseUrl} = this.state;
      if (!account) return;
      if (!this.localOnly && isOnline()) return this.updateProfile({ locale });
      // Bootstrap prefers the saved account over the device default. Keep
      // an offline choice on this device without making a profile request.
      const saved = await loadAccounts(baseUrl);
      guard();
      if (getLocale() !== locale || !saved.some(item => item.id === account.id)) return;
      const withLocale = (item: Account) => item.id === account.id ? {...item, locale} : item;
      await saveAccounts(saved.map(withLocale), baseUrl);
      guard();
      if (getLocale() === locale) this.patch({account: {...this.state.account!, locale}, accounts: this.state.accounts.map(withLocale)});
    }),
    setTheme: (theme: string) => this.perform(async () => { if (this.state.account) await this.updateProfile({ theme }); }),
    dailySeedToday: () => this.read('/daily-seed/today'),
    dailySeedLeaderboard: (day: string) => this.read(`/daily-seed/leaderboard?day=${encodeURIComponent(day)}`),
    dailyChallengeGame: (id: string, version: number) => this.pinnedGame(id, version),
    startDailySeedChallenge: (date: string, difficulty?: ComputerDifficulty) => this.perform(() => this.startDailySeedChallenge(date,difficulty)),
    notifyStatus: (statusMessage: string) => this.patch({ statusMessage }),
    isDeletedMatch: (id:string) => deletedMatch(this.data,id),
    clearError: () => this.patch({ error: null, missingMatchWarning:undefined }),
  };
}
export const portal = new PortalStore();
export function usePortal() { const state = useSyncExternalStore(portal.subscribe, portal.getSnapshot, portal.getSnapshot); return { ...state, actions: portal.actions }; }
