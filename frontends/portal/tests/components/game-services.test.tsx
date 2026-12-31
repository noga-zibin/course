import {expect, jest, test} from '@jest/globals';
import {Platform} from 'react-native';
import type {GameServices, GameProgressAccount} from '../../src/platform/game-services';
import type {RecordData} from '../../src/core/feature-bundle';

let mockLink: string | null = null;
const mockReadLink = jest.fn(async (): Promise<string | null> => mockLink);
const mockNative = {
  isConfigured: () => true,
  playerId: jest.fn(async (_interactive: boolean): Promise<string | null> => 'player'),
  submit: jest.fn(async (_player: string, _board: string, _wins: number | null, _progress: Record<string, number>) => {}),
  show: jest.fn(),
};
jest.mock('expo-constants', () => ({expoConfig: {extra: {playGames: {leaderboardId: 'wins', tokensLeaderboardId: 'tokens', badgeIds: {}}}}}));
jest.mock('expo-modules-core', () => ({requireOptionalNativeModule: () => mockNative}));
jest.mock('../../src/platform/storage', () => ({
  getItem: () => mockReadLink(),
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

test('native scores use earned tokens, independent board IDs and fresh Game Center weeks', async () => {
  const service: GameServices = require('../../src/platform/game-services.native').gameServices;
  mockLink = null;
  mockNative.submit.mockClear();
  mockNative.show.mockClear();
  const weekly = {start: '2027-01-04', wins: 2, draws: 1, losses: 3, tokens_earned: 10};
  const account: GameProgressAccount = {
    baseUrl: 'https://buildplay.fun', accountId: 'ranked', isCurrent: () => true,
    load: async () => ({wins: 7, matches_played: 13, tokens_earned: 44, weekly, badges: []}) as unknown as RecordData,
  };
  if (Platform.OS === 'android') {
    await service.sync(account, 'tokens');
    expect(mockNative.submit.mock.calls).toEqual([['player', 'wins', 7, {}], ['player', 'tokens', 44, {}]]);
    expect(mockNative.show).toHaveBeenCalledWith('player', 'tokens', true);
    await service.sync(account, 'wins');
    expect(mockNative.show).toHaveBeenLastCalledWith('player', 'wins', true);
    expect(mockNative.submit).toHaveBeenCalledTimes(2);
    return;
  }
  const clock = jest.spyOn(Date, 'now').mockReturnValue(Date.parse('2027-01-05T01:00:00Z'));
  try {
    await service.sync(account);
    expect(mockNative.submit.mock.calls).toEqual([
      ['player', 'buildplay.all_time_wins', 7, {}], ['player', 'buildplay.all_time_tokens', 44, {}],
      ['player', 'buildplay.weekly_wins', 2, {}], ['player', 'buildplay.weekly_tokens', 10, {}],
    ]);
    clock.mockReturnValue(Date.parse('2027-01-11T00:00:00Z'));
    weekly.wins++;
    await service.sync(account);
    expect(mockNative.submit).toHaveBeenCalledTimes(4);
    weekly.start = '2027-01-11';
    await service.sync(account);
    expect(mockNative.submit).toHaveBeenCalledTimes(6);
    expect(mockNative.show).not.toHaveBeenCalled();
  } finally {
    clock.mockRestore();
  }
});

test('Game Center skips a score when the week rolls over during the final link read', async () => {
  if (Platform.OS !== 'ios') return;
  const service: GameServices = require('../../src/platform/game-services.native').gameServices;
  mockLink = null;
  mockNative.submit.mockClear();
  const weekly = {start: '2027-01-04', wins: 3, draws: 0, losses: 0, tokens_earned: 0};
  const account: GameProgressAccount = {
    baseUrl: 'https://buildplay.fun', accountId: 'rollover', isCurrent: () => true,
    load: async () => ({wins: 9, matches_played: 12, tokens_earned: 0, weekly, badges: []}) as unknown as RecordData,
  };
  const clock = jest.spyOn(Date, 'now').mockReturnValue(Date.parse('2027-01-10T23:59:59Z'));
  try {
    // After lifetime wins, the next storage read verifies the weekly submission.
    mockNative.submit.mockImplementationOnce(async () => {
      mockReadLink.mockImplementationOnce(async () => {
        clock.mockReturnValue(Date.parse('2027-01-11T00:00:00Z'));
        return mockLink;
      });
    });
    await service.sync(account);
    expect(mockNative.submit.mock.calls).toEqual([['player', 'buildplay.all_time_wins', 9, {}]]);
    weekly.start = '2027-01-11';
    weekly.wins = 1;
    await service.sync(account);
    expect(mockNative.submit).toHaveBeenLastCalledWith('player', 'buildplay.weekly_wins', 1, {});
  } finally {
    clock.mockRestore();
  }
});
