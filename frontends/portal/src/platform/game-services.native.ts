import Constants from 'expo-constants';
import {requireOptionalNativeModule} from 'expo-modules-core';
import {Platform} from 'react-native';
import type {GameProgressAccount, GameServices} from './game-services';
import {getItem, removeItem, setItem} from './storage';

interface NativeGameServices {
  isConfigured(): boolean;
  playerId(interactive: boolean): Promise<string | null>;
  submit(playerId: string, leaderboardId: string, wins: number | null, progress: Record<string, number>): Promise<void>;
  show(playerId: string, leaderboardId: string, leaderboard: boolean): Promise<void>;
}

interface ProfileLink {accountId: string; playerId: string}

const apple = Platform.OS === 'ios';
const native = requireOptionalNativeModule<NativeGameServices>('PortalGameServices');
const playGames = (Constants.expoConfig?.extra?.playGames ?? undefined) as
  {leaderboardId: string; badgeIds: Record<string, string>} | undefined;
const leaderboardId = apple ? 'buildplay.all_time_wins' : playGames?.leaderboardId;
const storageKey = 'buildplay.game-services.v1';
let submitted: string | undefined;
let pending: Promise<void> | undefined;

async function readLink(): Promise<ProfileLink | null> {
  const saved = await getItem(storageKey);
  return saved ? JSON.parse(saved) : null;
}

export const gameServices: GameServices | undefined = native?.isConfigured() && leaderboardId ? {
  label: apple ? 'Game Center' : 'Google Play Games',

  async linked(accountId) {
    return (await readLink())?.accountId === accountId;
  },

  async stop(accountId) {
    if ((await readLink())?.accountId === accountId) {
      await removeItem(storageKey);
      submitted = undefined;
    }
  },

  async sync(account: GameProgressAccount, view) {
    if (!account.accountId || account.baseUrl.replace(/\/$/, '') !== 'https://buildplay.fun') return;
    if (apple) view = undefined;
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
      if (autoLink && wins === null && !Object.keys(progress).length) return;
      const snapshot = JSON.stringify([accountId, playerId, wins, progress]);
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
      if (snapshot !== submitted) {
        await native.submit(playerId, leaderboardId, wins, progress);
        submitted = snapshot;
      }
      if (view && account.isCurrent()) {
        await setItem(storageKey, JSON.stringify({accountId, playerId}));
        if (account.isCurrent()) await native.show(playerId, leaderboardId, view === 'leaderboard');
      }
    };
    const work = operation();
    pending = work;
    try { await work; } finally { if (pending === work) pending = undefined; }
  },
} : undefined;
