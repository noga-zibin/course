import {test} from 'node:test';
import assert from 'node:assert/strict';
import type {Game} from '../src/core/types';
import {handoffRoster,matchGameName,matchHandoffNotice,recordGameNames} from '../src/ui/match-game';

const game = (id: string, name: string, version = 1): Game => ({id, name, version, description: '', allowed_player_counts: [2]});
const match = {game_id: 'fixture-match-game', game_version: 1};
const empty = () => ({matchGames: {}, selectedGame: null, games: [], savedGames: [], recentGames: [], popularGames: []});

test('downloaded match name survives a catalog search or a missing catalog page', () => {
  const sources = {...empty(), matchGames: {[`${match.game_id}@1`]: game(match.game_id, 'Example')}, games: [game('different', 'Other')]};
  assert.equal(matchGameName(match, sources), 'Example');
  sources.games = [];
  assert.equal(matchGameName(match, sources), 'Example');
});

test('record totals use the latest named version even outside the current search page', () => {
  const sources = {...empty(), games:[game('other','Other')], savedGames:[game(match.game_id, 'Saved', 2)],
    matchGames:{'example@1':game('example','Downloaded'), 'example@3':game('example',' ',3),
      [`${match.game_id}@1`]:game(match.game_id,'Pinned')}};
  const names = recordGameNames(sources);
  assert.equal(names.get(match.game_id), 'Saved');
  assert.equal(names.get('example'), 'Downloaded');
  assert.equal(names.get('missing'), undefined);
  assert.equal(matchGameName(match, sources), 'Pinned');
});

test('pinned package name wins over a selected or catalog version', () => {
  const sources = {...empty(), matchGames: {[`${match.game_id}@1`]: game(match.game_id, 'Pinned Example')},
    selectedGame: game(match.game_id, 'New Example', 2), savedGames: [game(match.game_id, 'Saved Example', 3)]};
  assert.equal(matchGameName(match, sources), 'Pinned Example');
  assert.equal(matchGameName(match, {...sources, matchGames: {}, savedGames: [game(match.game_id, 'Pinned Saved Example')]}), 'Pinned Saved Example');
});

test('selected, saved, recent and popular game metadata can provide missing names', () => {
  const record = game(match.game_id, 'Example', 2);
  assert.equal(matchGameName(match, {...empty(), selectedGame: record}), 'Example');
  for (const source of ['games', 'savedGames', 'recentGames', 'popularGames']) {
    assert.equal(matchGameName(match, {...empty(), [source]: [record]}), 'Example');
  }
});

test('missing or invalid metadata never turns an internal ID into a game name', () => {
  assert.equal(matchGameName(match, empty()), undefined);
  assert.equal(matchGameName(match, {...empty(), matchGames: {[`${match.game_id}@1`]: game('unrelated', 'Wrong game')}}), undefined);
  assert.equal(matchGameName(match, {...empty(), games: [game(match.game_id, '  ')]}), undefined);
});

test('bundled local matches have a readable translated title before any download', () => {
  assert.equal(matchGameName({game_id: 'bundled-tictactoe', game_version: 1}, empty()), 'Tic-tac-toe');
  assert.equal(matchGameName({game_id: 'bundled-tictactoe', game_version: 1}, empty(), 'Morpion'), 'Morpion');
});

test('handoff notice uses only the game-authored public outcome', () => {
  const players = [{player_index: 1, name: 'Robin'}, {player_index: 0, name: 'Lee'}];
  const strings = {draw: '{from} asked {to} for {rank} and drew a card.'};
  const result = {key: 'draw', values: {from: 0, to: 1, rank: '4', hand: ['7♣']}};
  assert.equal(matchHandoffNotice(result, strings, players), 'Lee asked Robin for 4 and drew a card.');
  assert.equal(matchHandoffNotice({key: 'draw', values: {from: 0, to: 1}}, strings, players), undefined);
  assert.equal(matchHandoffNotice({...result, key: 'toString'}, strings, players), undefined);
});

test('handoff titles and public transfers distinguish matching names by seat, even in a rotated roster', () => {
  const players = [{player_index: 1, name: 'Sam'}, {player_index: 0, name: 'SAM'},
    {player_index: 2, name: 'Player 2 (Sam)'}, {player_index: 3, name: 'Player 4'}];
  const label = (index: number) => `Player ${index + 1}`;
  const roster = handoffRoster(players, label);
  assert.deepEqual(roster.map(p => p.name), ['Player 2 (Sam)', 'Player 1 (SAM)', 'Player 3 (Player 2 (Sam))', 'Player 4']);
  assert.equal(players[0].name, 'Sam');
  const strings = {transfer: '{from} → {to}'};
  assert.equal(matchHandoffNotice({key:'transfer',values:{from:0,to:1}}, strings, roster), 'Player 1 (SAM) → Player 2 (Sam)');
  assert.equal(matchHandoffNotice({key:'transfer',values:{from:0,to:4}}, strings, roster), undefined);
  assert.deepEqual(handoffRoster(players.slice(1), label), players.slice(1));
});
