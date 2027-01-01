import {test} from 'node:test';
import assert from 'node:assert/strict';
import type {Match} from '../src/core/types';
import {displayedTurnSeats, hasPlatformResignation, isSinglePlayerMatch, isUnmatchedRandomOpening, matchKind, matchSection, multiplayerMatches, singlePlayerMatches, supportsRematch, waitingForRandomOpponents} from '../src/ui/match-kind';

const match = (id: string, fields: Partial<Match> = {}): Match => ({id, game_id:'g', game_version:1, owner_user_id:'alice', status:'ongoing', players:[], turn_of_player_indices:[0], move_count:0, created_at:'2026-11-20T00:00:00Z', ...fields});

test('a private handoff keeps the recipient in the header while the new board loads', () => {
  const table = match('table', {localMode:'pass', move_count:7, turn_of_player_indices:[1]});
  const previous = {move:6, seats:[0]};
  const game = {id:'g', name:'Fixture', version:1, description:'', allowed_player_counts:[2]};
  assert.deepEqual(displayedTurnSeats({...table, awaitingHandoff:true}, game, previous), [1]);
  assert.deepEqual(displayedTurnSeats(table, game, previous), [1]);
  assert.deepEqual(displayedTurnSeats(table, null, previous), [1]);
  assert.deepEqual(displayedTurnSeats(table, game, {move:7, seats:[0, 1]}), [0, 1]);
  assert.deepEqual(displayedTurnSeats(table, {...game, all_state_public:true}, previous), [0]);
  assert.deepEqual(displayedTurnSeats(table, {...game, pass_and_play_handoff:false}, previous), [0]);
  assert.deepEqual(displayedTurnSeats({...table, localMode:'computer'}, game, previous), [0]);
  assert.deepEqual(displayedTurnSeats({...table, localMode:undefined, match_kind:'multiplayer'}, game, previous), [0]);
});

test('explicit match kind controls private controls even without a local runtime snapshot', () => {
  for (const match_kind of ['computer', 'pass_and_play'] as const) assert.equal(isSinglePlayerMatch(match('m', {match_kind})), true);
  assert.equal(isSinglePlayerMatch(match('m', {match_kind:'multiplayer'})), false);
  assert.equal(matchKind(match('m', {localMode:'pass'})), 'pass_and_play');
});

test('single-player list combines devices and cloud without duplicate or stale boards', () => {
  const cloud = match('same', {match_kind:'computer', move_count:1});
  const device = match('same', {match_kind:'computer', move_count:4, cloud_pending:true});
  const pass = match('pass', {match_kind:'pass_and_play'});
  const result = singlePlayerMatches([cloud, pass, match('public', {match_kind:'multiplayer'})], [device]);
  assert.equal(result.length, 2);
  assert.equal(result.find(value => value.id === 'same'), device);
  assert.equal(result.some(value => value.id === 'public'), false);
});

test('one multiplayer card per ID keeps the latest state even across overlapping pages', () => {
  const players: Match['players'] = [
    {id:'a', user_id:'alice', kind:'human', player_index:0},
    {id:'b', user_id:'bob', kind:'human', player_index:1},
  ];
  const mine = match('mine', {players, move_count:1});
  const stale = {...mine, move_count:0, turn_of_player_indices:[1]};
  const theirs = {...mine, id:'theirs', turn_of_player_indices:[1]};
  const finished = {...mine, id:'done', status:'over'};
  const lobby = {...mine, id:'lobby', status:'waiting_for_players'};
  const cards = multiplayerMatches([mine, theirs, finished, lobby, stale, {...finished, status:'ongoing'},
    {...theirs, status:'waiting_for_players'}, match('solo', {match_kind:'computer'})]);
  assert.deepEqual(cards.map(card => [card.id, matchSection(card, 'alice')]), [
    ['mine', 'your-turn'], ['theirs', 'opponent-turn'], ['done', 'finished'], ['lobby', 'waiting'],
  ]);
  assert.deepEqual(multiplayerMatches([stale, mine, mine]), [mine]);
});

test('only an active player gets Your turn, including when both players can move', () => {
  const seat = {id:'a', user_id:'alice', kind:'human' as const, player_index:0};
  const simultaneous = match('both', {players:[seat], turn_of_player_indices:[0,1]});
  assert.equal(matchSection(simultaneous, 'alice'), 'your-turn');
  assert.equal(matchSection({...simultaneous, players:[{...seat, active:false}]}, 'alice'), 'opponent-turn');
});

const opener = {id:'a', user_id:'alice', kind:'human' as const, player_index:0};
const vacancy = {id:'b', user_id:null, kind:'human' as const, player_index:1, vacant:true};

test('club duels allow resignation and club tables never offer a rematch', () => {
  const players = [opener, {...opener, id:'b', user_id:'bob', player_index:1}];
  const duel = match('duel', {players, club_match:true});
  assert.equal(hasPlatformResignation(duel), true);
  assert.equal(supportsRematch({...duel, status:'over'}), false);
  const three = {...duel, players:[...players, {...opener, id:'c', user_id:'chris', player_index:2}]};
  assert.equal(hasPlatformResignation(three), false);
  assert.equal(supportsRematch({...three, status:'over'}), false);
  assert.equal(hasPlatformResignation(match('ordinary', {players})), false);
  assert.equal(supportsRematch(match('ordinary', {players, status:'over'})), true);
});

test('a random opening can still be left while only the opener is seated', () => {
  const opening = match('random', {random_opponent:true, players:[opener, vacancy]});
  assert.equal(isUnmatchedRandomOpening(opening), true);
  const opponent = {...vacancy, user_id:'bob', vacant:false};
  assert.equal(isUnmatchedRandomOpening({...opening, players:[opener, opponent]}), false);
  assert.equal(isUnmatchedRandomOpening({...opening, players:[opener, opponent, {...vacancy, id:'c', player_index:2}]}), false);
  assert.equal(isUnmatchedRandomOpening({...opening, status:'over'}), false);
});

test('random matchmaking shows a wait during a vacant turn or a paused opening', () => {
  const opening = match('random', {random_opponent:true, players:[opener, vacancy], turn_of_player_indices:[1]});
  assert.equal(waitingForRandomOpponents(opening), true);
  assert.equal(waitingForRandomOpponents(opening, [0]), false);
  assert.equal(waitingForRandomOpponents({...opening, matchmaking_paused:true}, [0, 1]), true);
  assert.equal(waitingForRandomOpponents({...opening, players:[opener, {...vacancy, user_id:'bob', vacant:false}]}), false);
});
