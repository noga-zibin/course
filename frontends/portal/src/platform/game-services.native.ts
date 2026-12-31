import Constants from 'expo-constants';
import {requireOptionalNativeModule} from 'expo-modules-core';
import {Platform} from 'react-native';
import type {GameProgressAccount, GameServices} from './game-services';
import {getItem, removeItem, setItem} from './storage';

interface NativeGameServices {
  isConfigured(): boolean;
  playerId(interactive: boolean): Promise<string | null>;
  submit(playerId: string, leaderboardId: string, score: number | null, progress: Record<string, number>): Promise<void>;
  show(playerId: string, leaderboardId: string, leaderboard: boolean): Promise<void>;
}

interface ProfileLink {accountId: string; playerId: string; tokens?: boolean}

const apple = Platform.OS === 'ios';
const native = requireOptionalNativeModule<NativeGameServices>('PortalGameServices');
const playGames = (Constants.expoConfig?.extra?.playGames ?? undefined) as
  {leaderboardId: string; tokensLeaderboardId?: string; badgeIds: Record<string, string>} | undefined;
const leaderboardId = apple ? 'buildplay.all_time_wins' : playGames?.leaderboardId;
const tokensId = apple ? 'buildplay.all_time_tokens' : playGames?.tokensLeaderboardId;
const storageKey = 'buildplay.game-services.v1';
const submitted = new Map<string, string>();
let pending: Promise<void> | undefined;

async function readLink(): Promise<ProfileLink | null> {
  const saved = await getItem(storageKey);
  return saved ? JSON.parse(saved) : null;
}

export const gameServices: GameServices | undefined = native?.isConfigured() && leaderboardId ? {
  tokensEnabled: Boolean(tokensId),
  label: apple ? 'Game Center' : 'Google Play Games',

  async linked(accountId) {
    return (await readLink())?.accountId === accountId;
  },

  async stop(accountId) {
    if ((await readLink())?.accountId === accountId) {
      await removeItem(storageKey);
      submitted.clear();
    }
  },

  async sync(account: GameProgressAccount, view) {
    if (!account.accountId || account.baseUrl.replace(/\/$/, '') !== 'https://buildplay.fun') return;
    if (apple) view = undefined;
    if (view === 'tokens' && !tokensId) return;
    if (!view && pending) return;
    while (pending) await pending.catch(() => {});
    const operation = async () => {
      const accountId = account.accountId!;
      const link = await readLink();
      // Game Center can link silently on first use. Never reassign an
      // existing device link when the account or Game Center player changes.
      const autoLink = apple && !link;
      if (!view && !autoLink && link?.accountId !== accountId) return;
      if (!account.isCurrent()) return;
      const playerId = await native.playerId(Boolean(view));
      if (!account.isCurrent()) return;
      if (!playerId || (link?.playerId === playerId && link.accountId !== accountId)) {
        if (view) throw new Error('Could not connect this game profile.');
        return;
      }
      if (!view && !autoLink && link?.playerId !== playerId) return;

      const record = await account.load();
      if (!account.isCurrent()) return;
      if (!record.badges) throw new Error('BuildPlay badge progress is unavailable.');
      const progress: Record<string, number> = {};
      for (const badge of record.badges) {
        const id = apple ? 'buildplay.badge.' + badge.id.replace(/-/g, '_') : playGames?.badgeIds[badge.id];
        if (!id || (!badge.done && badge.progress <= 0)) continue;
        // Play Games uses absolute steps for incremental badges and unlock for one-step badges.
        if (!apple && badge.target === 1 && !badge.done) continue;
        progress[id] = apple
          ? badge.done ? 100 : 100 * Math.min(badge.progress, badge.target) / badge.target
          : badge.target === 1 ? 0 : badge.done ? badge.target : Math.min(badge.progress, badge.target);
      }
      const wins = record.matches_played ? record.wins : null;
      if (autoLink && wins === null && !record.tokens_earned && !Object.keys(progress).length) return;
      if (!view) {
        const activeLink = await readLink();
        if (activeLink?.accountId !== link?.accountId || activeLink?.playerId !== link?.playerId) return;
      }
      if (!account.isCurrent()) return;
      if (autoLink) {
        // Reserve the pair before submitting, even if the account changes in flight.
        await setItem(storageKey, JSON.stringify({accountId, playerId}));
        if (!account.isCurrent()) return;
      }
      // Keep separate receipts so an unavailable board doesn't repeat badge
      // submissions or hold up another board. Recheck the link between calls.
      const submit = async (id: string, score: number | null, badges: Record<string, number>, period = '') => {
        const snapshot = JSON.stringify([accountId, playerId, period, score, badges]);
        if (submitted.get(id) === snapshot) return;
        if (!view) {
          const active = await readLink();
          if (active?.accountId !== accountId || active.playerId !== playerId) return;
        }
        if (!account.isCurrent()) return;
        if (period) {
          // The device can resume in a new week during the link read above.
          const start = Date.parse(period + 'T00:00:00Z');
          const now = Date.now();
          if (!(now >= start && now < start + 7 * 86400000)) return;
        }
        await native.submit(playerId, id, score, badges);
        submitted.set(id, snapshot);
      };
      const requestedId = view === 'tokens' ? tokensId! : leaderboardId;
      if (wins !== null || Object.keys(progress).length) {
        await submit(leaderboardId, wins, progress).catch(error => {
          if (view && view !== 'tokens') throw error;
        });
      }
      if (tokensId && (apple || view || link?.tokens) && record.tokens_earned > 0) {
        await submit(tokensId, record.tokens_earned, {}).catch(error => {
          if (view === 'tokens') throw error;
        });
      }
      // Game Center's recurring boards run Monday to Monday. Play Games
      // uses a different reset and retains high scores on its own schedule.
      const week = record.weekly;
      if (apple && week && week.start >= '2027-01-04') {
        for (const [id, value] of [['buildplay.weekly_wins', week.wins],
                                   ['buildplay.weekly_tokens', week.tokens_earned]] as const) {
          if (value > 0) {
            await submit(id, value, {}, week.start).catch(() => {});
          }
        }
      }
      if (view && account.isCurrent()) {
        await setItem(storageKey, JSON.stringify({accountId, playerId, tokens: Boolean(tokensId)}));
        if (account.isCurrent()) await native.show(playerId, requestedId, view !== 'achievements');
      }
    };
    const work = operation();
    pending = work;
    try { await work; } finally { if (pending === work) pending = undefined; }
  },
} : undefined;
