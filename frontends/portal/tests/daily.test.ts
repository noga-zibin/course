import {test} from 'node:test';
import assert from 'node:assert/strict';
import {bonusLabel, canBuyFreeze, canRevive, reviveLabel, shouldShowWelcomeBack, standing, type DailyStatus} from '../src/core/daily';

const format = (source: string, params: Record<string, any> = {}) => source.replace(/\{(\w+)\}/g, (all, name) => String(params[name] ?? all));

test('streak purchases, the bonus line and leaderboard standing follow the server answer', () => {
  const daily = {freezes: 0, max_freezes: 2, freeze_price: 10, lost_streak: 0, revive_price: 30, token_balance: 10,
    rewards_eligible: true, bonus: {reward: 2, done: false, paid: false}} as DailyStatus;
  assert.equal(canBuyFreeze(daily), true);
  assert.equal(canBuyFreeze({...daily, freezes: 2}), false);
  assert.equal(canRevive({...daily, lost_streak: 4}), false);
  assert.equal(bonusLabel(daily, format), 'Finish every mission for a +2 token bonus.');
  assert.equal(standing({game_id: 'g', placement_matches: 5, entries: [], you: {rank: null, rating: 1516, matches: 3}}, format),
    'Play 2 more rated matches to be ranked.');
});

test('reviving adds the previous streak to any days already earned', () => {
  assert.equal(reviveLabel({streak: 2, lost_streak: 2}, format), 'Add your previous 2-day streak to reach 4 days.');
  assert.equal(reviveLabel({streak: 1, lost_streak: 5}, format), 'Add your previous 5-day streak to reach 6 days.');
  assert.equal(reviveLabel({streak: 0, lost_streak: 2}, format), 'You lost your 2-day streak.');
});

// The welcome-back popup: once per server day, only for signed-in players
// with a streak to come back to — never for guests, never twice in a day.
test('the welcome-back popup shows once a day, only with a streak to show', () => {
  const daily = {day: '2026-12-11', streak: 5, lost_streak: 0, rewards_eligible: true} as DailyStatus;
  assert.equal(shouldShowWelcomeBack(daily, null), true);
  assert.equal(shouldShowWelcomeBack(daily, '2026-12-10'), true);
  assert.equal(shouldShowWelcomeBack(daily, '2026-12-11'), false);
  // Guests have no linked accounts and no streak to welcome back.
  assert.equal(shouldShowWelcomeBack({...daily, rewards_eligible: false}, null), false);
  // A signed-in player with no streak and nothing lost gets no popup.
  assert.equal(shouldShowWelcomeBack({...daily, streak: 0}, null), false);
});

test('a lost streak still earns one welcome-back, pointing at the revive', () => {
  const daily = {day: '2026-12-11', streak: 0, lost_streak: 4, rewards_eligible: true} as DailyStatus;
  assert.equal(shouldShowWelcomeBack(daily, null), true);
  assert.equal(shouldShowWelcomeBack(daily, '2026-12-11'), false);
  assert.equal(shouldShowWelcomeBack({...daily, rewards_eligible: false}, null), false);
});
