import type {PublicAppearance} from './types';
// Client contract for the feature bundle: leaderboard, daily panel, avatar
// picker, store v1 catalog, join codes and the expanded login surface. The
// shapes mirror the backend responses exactly. This module is pure data and
// helpers, so tests can pin the contract without rendering any UI.

import type {DailyStatus} from './daily';

export interface LeaderboardEntry extends PublicAppearance {
  user_id: string;
  display_name: string;
  picture_url: string;
  wins: number;
  losses: number;
  draws: number;
  matches_played: number;
  tokens_earned: number;
}

export interface LeaderboardData {
  scope: string;
  entries: LeaderboardEntry[];
}

export interface DailyChallenge {
  id: string;
  name: string;
  target: number;
  reward: number;
  progress: number;
  completed: boolean;
  rewarded: boolean;
}

export interface DailyPanelData {
  day: string;
  token_balance: number;
  unminted_reward_tokens: number;
  streak: {count: number; best: number; last_play_day: string | null};
  daily_grant: {amount: number; can_claim: boolean; lifetime_issued: number; lifetime_cap: number};
  challenges: DailyChallenge[];
}

export interface AvatarCatalogEntry {
  picture_url: string;
  owned: boolean;
  selected: boolean;
}

export interface AvatarPanelData {
  picture_url: string;
  catalog: AvatarCatalogEntry[];
}

// GET /me/record: the caller's accrued competitive record. The shape mirrors
// the backend response exactly; per-game rows arrive sorted by matches played.
export interface RecordGameEntry {
  game_id: string;
  wins: number;
  losses: number;
  draws: number;
  matches: number;
}

export interface RecordData extends PublicAppearance {
  user_id: string;
  display_name: string;
  picture_url: string;
  wins: number;
  losses: number;
  draws: number;
  matches_played: number;
  win_rate: number | null;
  tokens_earned: number;
  streak: {count: number; best: number; last_play_day: string | null};
  last_played_at: string | null;
  played_games: RecordGameEntry[];
  // The streak the player keeps alive (home badge), with its freeze/revive
  // safety nets — the same answer as GET /users/me/daily.
  daily: DailyStatus;
  // The pass track: lifetime goals with progress and claimable rewards.
  pass: PassData;
}

/** One pass rung, with the caller's progress. [reward_name] is "+5 tokens" or
 * the cosmetic's name, e.g. "Bronze frame". */
export interface PassTierState {
  id: string;
  name: string;
  target: number;
  progress: number;
  done: boolean;
  claimed: boolean;
  reward_tokens: number;
  reward_item_id: string;
  reward_name: string;
}

export interface PassData {
  tiers: PassTierState[];
  claimed: number;
  total: number;
}

export interface StoreCatalogItem {
  id: string;
  kind: string;
  name: string;
  price: number;
  picture: string;
  owned: boolean;
}

export interface StoreCatalogData {
  token_balance: number | null;
  items: StoreCatalogItem[];
}

// POST /store/purchase answers StoreOut: balance and cosmetic ownership only.
// It carries no avatar ownership field, so callers refetch the catalog or the
// avatar panel after a purchase.
export interface StoreWallet {
  token_balance: number;
  owned_cosmetic_ids: string[];
  equipped_cosmetic_ids: string[];
}

export interface JoinCodeData {
  match_id: string;
  code: string | null;
  created_at: string | null;
  expires_at: string | null;
}

export interface AuthConfigData {
  google_client_id?: string;
  google_redirect_origins?: string[];
  phone_login_enabled?: boolean;
  phone_call_enabled?: boolean;
  email_login_enabled?: boolean;
  oauth_providers?: string[];
}

// Registry order from the backend oauth_providers module: the order providers
// are listed by GET /auth/config and shown in the portal.
export const OAUTH_PROVIDER_ORDER = [
  'instagram', 'facebook', 'apple', 'microsoft', 'github',
  'x', 'discord', 'tiktok', 'linkedin', 'wechat',
] as const;

export const OAUTH_PROVIDER_LABELS: Record<string, string> = {
  instagram: 'Instagram',
  facebook: 'Facebook',
  apple: 'Apple',
  microsoft: 'Microsoft',
  github: 'GitHub',
  x: 'X',
  discord: 'Discord',
  tiktok: 'TikTok',
  linkedin: 'LinkedIn',
  wechat: 'WeChat',
};

// A provider button exists only when GET /auth/config lists the provider.
// Unconfigured providers are never listed by the server, so the portal can
// never render a dead login button.
export function configuredOAuthProviders(
  config: AuthConfigData | null | undefined,
): {name: string; label: string}[] {
  const listed = Array.isArray(config?.oauth_providers) ? config.oauth_providers : [];
  return OAUTH_PROVIDER_ORDER
    .filter(name => listed.includes(name))
    .map(name => ({name, label: OAUTH_PROVIDER_LABELS[name]}));
}

export function oauthStartUrl(baseUrl: string, provider: string): string {
  return new URL(`/auth/oauth/${encodeURIComponent(provider)}/start`, baseUrl).href;
}

export const AUTH_RESPONSE_STORAGE_KEY = 'game-platform.auth-response';
export const AUTH_HANDOFF_MESSAGE_TYPE = 'buildplay-auth';

// An AuthResponse is usable only with a user id and a password credential.
export function validAuthResponse(value: any): any | null {
  const id = value?.user_id || value?.id;
  return id && typeof value?.password === 'string' && value.password ? value : null;
}

// The OAuth callback page and the magic link handoff page deliver the session
// two ways: a postMessage of type buildplay-auth to the opener window, and
// the same payload in localStorage under game-platform.auth-response.
export function authFromHandoffMessage(data: any, origin: string, baseUrl: string): any | null {
  if (!data || data.type !== AUTH_HANDOFF_MESSAGE_TYPE || !data.auth) return null;
  try {
    if (new URL(baseUrl).origin !== origin) return null;
  } catch {
    return null;
  }
  return validAuthResponse(data.auth);
}

export function authFromStorageValue(raw: string | null): any | null {
  if (!raw) return null;
  try {
    return validAuthResponse(JSON.parse(raw));
  } catch {
    return null;
  }
}

// GET join-code answers code and time fields all null when no code is live.
// Callers poll that endpoint instead of caching a create response.
export function joinCodeLive(data: JoinCodeData | null | undefined, now: number = Date.now()): boolean {
  if (!data?.code) return false;
  if (!data.expires_at) return true;
  const expiry = Date.parse(data.expires_at);
  return Number.isNaN(expiry) || expiry > now;
}

export function storePurchaseBody(itemId: string, idempotencyKey: string): {item_id: string; idempotency_key: string} {
  return {item_id: itemId, idempotency_key: idempotencyKey};
}
