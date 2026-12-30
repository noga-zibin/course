import {expect, jest, test} from '@jest/globals';
import {Platform} from 'react-native';
import type {GameServices, GameProgressAccount} from '../../src/platform/game-services';
import type {RecordData} from '../../src/core/feature-bundle';

let mockLink: string | null = null;
const mockNative = {
  isConfigured: () => true,
  playerId: jest.fn(async (_interactive: boolean): Promise<string | null> => 'player'),
  submit: jest.fn(async (_player: string, _board: string, _wins: number | null, _progress: Record<string, number>) => {}),
  show: jest.fn(),
};
jest.mock('expo-constants', () => ({expoConfig: {extra: {playGames: {leaderboardId: 'wins', badgeIds: {}}}}}));
jest.mock('expo-modules-core', () => ({requireOptionalNativeModule: () => mockNative}));
jest.mock('../../src/platform/storage', () => ({
  getItem: async () => mockLink,
  setItem: async (_key: string, value: string) => { mockLink = value; },
}));

test('Game Center syncs silently and keeps progress tied to the same player and account', async () => {
  const service: GameServices = require('../../src/platform/game-services.native').gameServices;
  const account: GameProgressAccount = {
    baseUrl: 'https://buildplay.fun', accountId: 'first', isCurrent: () => true,
    load: jest.fn(async () => ({matches_played: 5, wins: 3,
      badges: [{id: 'ten-matches', target: 10, progress: 5, done: false}]}) as RecordData),
  };
  if (Platform.OS === 'android') {
    await service.sync(account);
    expect(mockNative.playerId).not.toHaveBeenCalled();
    return;
  }
  mockNative.playerId.mockResolvedValueOnce(null);
  await service.sync(account);
  expect(account.load).not.toHaveBeenCalled();
  await service.sync(account);
  expect(mockNative.playerId).toHaveBeenLastCalledWith(false);
  expect(mockNative.submit).toHaveBeenCalledWith('player', 'buildplay.all_time_wins', 3,
    {'buildplay.badge.ten_matches': 50});
  expect(await service.linked('first')).toBe(true);
  await service.sync(account);
  expect(mockNative.submit).toHaveBeenCalledTimes(1);
  await service.sync({...account, accountId: 'second'});
  mockNative.playerId.mockResolvedValueOnce('different-player');
  await service.sync(account);
  expect(account.load).toHaveBeenCalledTimes(2);
  expect(mockNative.show).not.toHaveBeenCalled();
});
