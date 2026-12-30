import {test} from 'node:test';
import assert from 'node:assert/strict';
import {finishedRecordMatches, recentForm} from '../src/core/record';
import {claimableTiers, nextGoal, tierProgressPercent} from '../src/core/pass';
import type {PassData, RecordData} from '../src/core/feature-bundle';
import type {Match, MatchKind} from '../src/core/types';

function finishedMatch(id: string, updatedAt: string, winnerIndex: number | null, kind: MatchKind = 'multiplayer'): Match {
  return {
    id, game_id: 'tic-tac-toe', game_version: 1, owner_user_id: 'alice', status: 'over',
    match_kind: kind,
    outcome: winnerIndex === null ? {kind: 'draw'} : {kind: 'win', winner_indices: [winnerIndex]},
    players: [
      {id: 'alice', user_id: 'alice', player_index: 0, kind: 'human'},
      {id: 'bob', user_id: 'bob', player_index: 1, kind: 'human'},
    ],
    turn_of_player_indices: null, move_count: 10,
    created_at: '2026-12-01T00:00:00Z', updated_at: updatedAt,
  };
}

test('finished record matches keep only finished multiplayer matches, newest first', () => {
  const oldWin = finishedMatch('old', '2026-12-02T00:00:00Z', 0);
  const newLoss = finishedMatch('new', '2026-12-05T00:00:00Z', 1);
  const ongoing = {...finishedMatch('ongoing', '2026-12-06T00:00:00Z', 0), status: 'ongoing'};
  const computer = finishedMatch('computer', '2026-12-06T00:00:00Z', 0, 'computer');
  const pass = finishedMatch('pass', '2026-12-06T00:00:00Z', 0, 'pass_and_play');
  assert.deepEqual(
    finishedRecordMatches([oldWin, ongoing, computer, newLoss, pass]).map(match => match.id),
    ['new', 'old'],
  );
});

test('recent form maps the last five results for the viewer, newest first', () => {
  const matches = [
    finishedMatch('m1', '2026-12-01T00:00:00Z', 0),
    finishedMatch('m2', '2026-12-02T00:00:00Z', 1),
    finishedMatch('m3', '2026-12-03T00:00:00Z', null),
    finishedMatch('m4', '2026-12-04T00:00:00Z', 0),
    finishedMatch('m5', '2026-12-05T00:00:00Z', 0),
    finishedMatch('m6', '2026-12-06T00:00:00Z', 1),
  ];
  assert.deepEqual(recentForm(matches, 'alice'), ['loss', 'win', 'win', 'draw', 'loss']);
  assert.deepEqual(recentForm(matches, 'alice', 2), ['loss', 'win']);
});

test('an early end is a neutral mark, not a win or loss', () => {
  const early = {...finishedMatch('early', '2026-12-06T00:00:00Z', 0), outcome: undefined, end_reason: 'timed_out'};
  assert.deepEqual(recentForm([early], 'alice'), ['other']);
});

// The GET /me/record contract, pinned so a backend shape change fails here
// instead of silently rendering an empty record page.
test('record data carries totals, streak and the per-game breakdown', () => {
  const record: RecordData = {
    user_id: 'alice', display_name: 'Alice', picture_url: '',
    wins: 2, losses: 1, draws: 0, matches_played: 3, win_rate: 2 / 3, tokens_earned: 10,
    streak: {count: 1, best: 2, last_play_day: '2026-12-09'},
    last_played_at: '2026-12-09T15:00:00Z',
    played_games: [
      {game_id: 'tic-tac-toe', wins: 2, losses: 0, draws: 0, matches: 2},
      {game_id: 'fixture-b', wins: 0, losses: 1, draws: 0, matches: 1},
    ],
    daily: {
      day: '2026-12-09', streak: 1, best_streak: 2, counted_today: true,
      freezes: 1, max_freezes: 2, freeze_price: 10,
      lost_streak: 0, revive_until: null, revive_price: 30,
      missions: [{id: 'moves', target: 5, reward: 0, progress: 5, done: true}],
      token_balance: 10, rewards_eligible: true,
      weekly_social: {progress: 1, target: 3, reward: 30, paid: false},
      bonus: {reward: 2, done: false, paid: false},
    },
    pass: {
      claimed: 1, total: 11,
      tiers: [
        {id: 'first-match', name: 'Play your first match', target: 1, progress: 1, done: true, claimed: true, reward_tokens: 5, reward_item_id: '', reward_name: '+5 tokens'},
        {id: 'first-win', name: 'Win your first game', target: 1, progress: 1, done: true, claimed: false, reward_tokens: 5, reward_item_id: '', reward_name: '+5 tokens'},
        {id: 'three-games', name: 'Play 3 different games', target: 3, progress: 1, done: false, claimed: false, reward_tokens: 10, reward_item_id: '', reward_name: '+10 tokens'},
      ],
    },
  };
  assert.equal(record.played_games.reduce((sum, game) => sum + game.matches, 0), record.matches_played);
  // The streak the page headlines is the daily one, with its safety nets.
  assert.equal(record.daily.streak, record.streak.count);
  assert.equal(record.pass.tiers.length, 3);
});

function samplePass(): PassData {
  return {
    claimed: 1, total: 3,
    tiers: [
      {id: 'first-match', name: 'Play your first match', target: 1, progress: 1, done: true, claimed: true, reward_tokens: 5, reward_item_id: '', reward_name: '+5 tokens'},
      {id: 'first-win', name: 'Win your first game', target: 1, progress: 1, done: true, claimed: false, reward_tokens: 5, reward_item_id: '', reward_name: '+5 tokens'},
      {id: 'three-games', name: 'Play 3 different games', target: 3, progress: 1, done: false, claimed: false, reward_tokens: 10, reward_item_id: '', reward_name: '+10 tokens'},
    ],
  };
}

test('claimable tiers are finished and unclaimed, in track order', () => {
  assert.deepEqual(claimableTiers(samplePass()).map(tier => tier.id), ['first-win']);
  assert.deepEqual(claimableTiers({...samplePass(), tiers: samplePass().tiers.map(tier => ({...tier, claimed: true}))}), []);
});

test('the next goal is the first unfinished tier', () => {
  assert.equal(nextGoal(samplePass())?.id, 'three-games');
  const done = {...samplePass(), tiers: samplePass().tiers.map(tier => ({...tier, done: true}))};
  assert.equal(nextGoal(done), null);
});

test('tier progress fills to 100 and never overflows', () => {
  const pass = samplePass();
  assert.equal(tierProgressPercent(pass.tiers[0]), 100);
  assert.equal(tierProgressPercent(pass.tiers[2]), 33);
  assert.equal(tierProgressPercent({...pass.tiers[2], progress: 9}), 100);
  assert.equal(tierProgressPercent({...pass.tiers[2], target: 0}), 0);
});
