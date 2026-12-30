import {test} from 'node:test';
import assert from 'node:assert/strict';
import {bonusLabel, canBuyFreeze, canRevive, reviveLabel, standing, type DailyStatus} from '../src/core/daily';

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
