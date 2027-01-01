import React from 'react';
import {Text} from 'react-native';
import {expect, jest, test} from '@jest/globals';
import {act, cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react-native';
import {ApiError} from '../../src/core/api';
import type {PassTierState, RecordData} from '../../src/core/feature-bundle';
import {playerLink, tournamentPath} from '../../src/core/links';
import type {InAppNotification} from '../../src/core/types';
import {Button, Choices, Field} from '../../src/ui/components';
import {Badges} from '../../src/ui/Badges';
import {useDialogCount} from '../../src/ui/bugModal';
import {CosmeticName} from '../../src/ui/CosmeticName';
import {LoadingSpinner} from '../../src/ui/LoadingSpinner';
import {NotificationInbox} from '../../src/ui/Notifications';
import {TournamentPage} from '../../src/ui/Tournament';
import {ActiveTournaments, type PersonalTournaments} from '../../src/ui/PersonalTournaments';
import {Context, type AppContext} from '../../src/ui/context';
import {GameDetail} from '../../src/ui/screens';

jest.mock('../../../../static/shared/bug-report-outbox.js', () => ({
  createOutbox: () => ({decision: async () => null}),
}));
jest.mock('../../src/ui/activity-timestamp', () => ({formatActivityTimestamp: () => '12:00 PM'}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('../../src/platform/storage', () => ({}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({top: 0, left: 0, bottom: 0, right: 0}),
}));
jest.mock('../../src/ui/Daily', () => ({GameLeaderboard: () => null}));
jest.mock('../../src/ui/GameVote', () => ({GameRating: () => null}));

test('Button blocks duplicate presses while an action is pending', async () => {
  let complete!: () => void;
  const pending = new Promise<void>(resolve => { complete = resolve; });
  const onPress = jest.fn(() => pending);
  await render(<Button onPress={onPress}>Save match</Button>);
  const button = () => screen.getByRole('button', {name: 'Save match'});

  const firstPress = fireEvent.press(button());
  await waitFor(() => expect(button()).toBeDisabled());
  expect(button()).toBeBusy();
  expect(screen.getByTestId('loading-spinner', {includeHiddenElements: true})).toBeTruthy();
  expect(screen.queryByRole('progressbar')).toBeNull();
  await fireEvent.press(button());
  expect(onPress).toHaveBeenCalledTimes(1);

  await act(async () => {
    complete();
    await firstPress;
  });
  await waitFor(() => expect(button()).toBeEnabled());
  expect(button()).not.toBeBusy();
  await fireEvent.press(button());
  expect(onPress).toHaveBeenCalledTimes(2);
});

test('Choices exposes the current selection and reports the selected value', async () => {
  const choose = jest.fn();
  const options = [{value: 0, label: 'Off'}, {value: 1, label: 'On'}];
  await render(<Choices label="Sound" value={0} options={options} onChange={choose}/>);

  expect(screen.getByRole('button', {name: 'Sound: Off', selected: true})).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', {name: 'Sound: On', selected: false}));
  expect(choose).toHaveBeenCalledWith(1);
});

test('Almost there stops offering a match when the next badge requires creating a game', async () => {
  const context = {p: {network: true}} as unknown as AppContext;
  const panel = (finished: boolean) => {
    const badges: PassTierState[] = [
      {id:'first-match', category:'matches', name:'First match', target:1, progress:finished ? 1 : 0,
        done:finished, claimed:finished, reward_tokens:5, reward_item_id:'', reward_name:'+5 tokens'},
      {id:'design', category:'creating', name:'Designer', target:1, progress:0,
        done:false, claimed:false, reward_tokens:0, reward_item_id:'', reward_name:''},
    ];
    return <Context.Provider value={context}>
      <Badges data={{badges} as RecordData} update={jest.fn()}/>
    </Context.Provider>;
  };
  await render(panel(false));
  expect(screen.getByTestId('achievement-play')).toBeEnabled();
  await screen.rerender(panel(true));
  expect(screen.getByText(/Start a new game design in Build/)).toBeVisible();
  expect(screen.queryByTestId('achievement-play')).toBeNull();
});

test('Your tournaments starts with three cards by urgency then entrants and searches every entry', async () => {
  const context = {p: {locale: 'en', network: true}} as unknown as AppContext;
  const entry = (name: string, entrants: number, minutes?: number): PersonalTournaments['active'][number] => {
    const start = minutes == null ? null : new Date(Date.now() + minutes * 60_000).toISOString();
    return {id: name, code: name, name, tier: 'regular', status: start ? 'scheduled' : 'registration',
      entrant_count: entrants, minimum: start ? 2 : 8, entry_tokens: 0, start, next_start: start, current_match: null, matches: []};
  };
  const active: PersonalTournaments['active'] = [
    entry('Alpha', 1), entry('Later', 4, 10), entry('Soon', 2, 1), entry('Popular', 5),
    {...entry('Live', 2, -1), status: 'playing', current_match: {id: 'match', code: 'pair', round: 1,
      start: new Date().toISOString(), players: ['A', 'B'], status: 'ongoing', result: null}},
    entry('Tomorrow', 3, 1440),
  ];
  await render(<Context.Provider value={context}>
    <ActiveTournaments data={{active} as PersonalTournaments} onOpenMatch={jest.fn()}/>
  </Context.Provider>);
  const cards = () => screen.getAllByTestId(/^my-tournament-/).map(card => card.props.testID);
  expect(cards()).toEqual(['my-tournament-Live', 'my-tournament-Soon', 'my-tournament-Popular']);
  expect(screen.getByText('Your tournaments · 6')).toBeVisible();
  expect(screen.queryByRole('button', {name: /Show more|Show less/})).toBeNull();
  const search = screen.getByLabelText('Search games');
  await fireEvent.changeText(search, 'tomor');
  expect(cards()).toEqual(['my-tournament-Tomorrow']);
  await fireEvent.changeText(search, 'missing');
  expect(screen.getByText('No items found.')).toBeVisible();
  await fireEvent.changeText(search, '');
  expect(cards()).toHaveLength(3);
});

test.each([
  {surface:'details', refund:0}, {surface:'matches', refund:0},
  {surface:'details', refund:400}, {surface:'matches', refund:400},
])('withdrawing a free entry from $surface quotes $refund tokens including merged entries', async ({surface, refund}) => {
  const code = 'tic-tac-toe';
  const row = {id: 'a'.repeat(32), code, name: 'Tic-tac-toe', tier: 'gift_card', status: 'registration',
    minimum: 64, capacity: 64, entrant_count: refund ? 2 : 1, entered: true, entry_tokens: 0, standard_entry_tokens: 400,
    withdrawal_tokens: refund,
    facebook_waiver_used: true, withdrawal_entry_id: 'b'.repeat(32), matches: []};
  const request = jest.fn(async (method: string, _path: string, _body: unknown, _mode: string) => method === 'GET' ? row :
    {...row, entered: false, withdrawal_entry_id: null, entry_tokens: 400});
  const notifyStatus = jest.fn();
  const context = {notifyStatus, p: {baseUrl: 'https://portal.test', locale: 'en', network: true,
    actions: {request, refreshProfile: async () => {}}}} as unknown as AppContext;
  const data = {active: [row], refresh: jest.fn()} as unknown as PersonalTournaments;
  await render(<Context.Provider value={context}>
    {surface === 'details'
      ? <TournamentPage target={{kind:'tournament', id:code}} watch={jest.fn()} onChange={jest.fn()}/>
      : <ActiveTournaments data={data} onOpenMatch={jest.fn()}/>}
  </Context.Provider>);
  const leave = {name: 'Leave tournament'};
  const action = surface === 'matches' && refund ? {name:'Leave tournament and refund 400 tokens'} : leave;
  await fireEvent.press(await screen.findByRole('button', action));
  expect(screen.getByText('Leave this tournament?')).toBeVisible();
  if (refund) expect(screen.getByText('Leaving Tic-tac-toe will refund 400 tokens.')).toBeVisible();
  else expect(screen.queryByText(/will refund|refund 0 tokens/i)).toBeNull();
  await fireEvent.press(screen.getAllByRole('button', leave).at(-1)!);
  await waitFor(() => expect(notifyStatus).toHaveBeenCalledWith(refund
    ? 'You left the tournament. Your entry fee was refunded.' : 'You left the tournament.'));
  expect(request).toHaveBeenCalledWith('POST', '/tournaments/tic-tac-toe/leave',
    {tournament_id: row.id, entry_id: row.withdrawal_entry_id}, 'inline');
});

test('a tournament rules edit invalidates the open confirmation and entry quotes the new revision', async () => {
  const code = 'tic-tac-toe';
  const row = {id: 'a'.repeat(32), name: 'Tic-tac-toe', tier: 'gift_card', status: 'registration',
    minimum: 64, capacity: 64, entry_tokens: 300, registered_account: true};
  const enter = jest.fn();
  const page = (revision: number) => {
    const request = async (method: string, path: string, body: unknown) => {
      if (method === 'POST') return enter(path, body);
      return {...row, rules_revision: revision, rules: 'Tournament rules ' + revision};
    };
    const context = {p: {baseUrl: 'https://portal.test', locale: 'en', network: true,
      actions: {request, refreshProfile: async () => {}}}} as unknown as AppContext;
    return <Context.Provider value={context}>
      <TournamentPage target={{kind:'tournament', id:code}} watch={jest.fn()} onChange={jest.fn()}/>
    </Context.Provider>;
  };
  await render(page(0));
  const start = {name: 'Enter for 300 tokens'};
  await fireEvent.press(await screen.findByRole('button', start));
  expect(screen.getByRole('button', {name: 'Confirm entry'})).toBeVisible();
  await screen.rerender(page(1));
  expect(await screen.findByText('Tournament rules 1')).toBeVisible();
  expect(screen.queryByRole('button', {name: 'Confirm entry'})).toBeNull();
  expect(enter).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByRole('button', start));
  await fireEvent.press(screen.getByRole('button', {name: 'Confirm entry'}));
  expect(enter).toHaveBeenCalledWith('/tournaments/tic-tac-toe/enter', {
    tournament_id: row.id, tier: 'gift_card', entry_tokens: 300, accept_rules: true, rules_revision: 1,
  });
});

test.each(['regular', 'unavailable'] as const)('native check-in link waits for a %s edition before showing rules', async outcome => {
  const baseUrl = 'https://portal.test';
  const edition = 'a'.repeat(32);
  const target = playerLink(tournamentPath('tic-tac-toe', edition), baseUrl);
  if (target?.kind !== 'tournament') throw new Error('Expected a tournament check-in link');
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  const request = jest.fn(async () => {
    await pending;
    if (outcome === 'unavailable') throw new ApiError(404, 'Tournament not found');
    return {id: edition, name: 'Tic-tac-toe', tier: 'regular', tier_name: 'Regular bracket',
      status: 'registration', minimum: 4, capacity: 64, entry_tokens: 300};
  });
  const context = {p: {baseUrl, locale: 'en', network: true, actions: {request}}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <TournamentPage target={target} watch={jest.fn()} onChange={jest.fn()}/>
  </Context.Provider>);
  expect(screen.queryByText('Rewarded tournament')).toBeNull();
  expect(screen.queryByText('Rules')).toBeNull();
  expect(screen.getByTestId('loading-spinner')).toBeVisible();
  await act(async () => { release(); });
  expect(await screen.findByText(outcome === 'regular' ? 'Regular bracket' : 'Tournament not found')).toBeVisible();
  expect(screen.queryByText('Rewarded tournament')).toBeNull();
  expect(screen.queryByText(/sends the prize to the winner/)).toBeNull();
  if (outcome === 'regular') expect(screen.getByText('Rules')).toBeVisible();
  else expect(screen.queryByText('Rules')).toBeNull();
});

test('scheduled entrants know they will play Round 1 before computer pairings are drawn', async () => {
  const row = {id: 'a'.repeat(32), name: 'Tic-tac-toe', tier: 'regular', status: 'scheduled',
    entered: true, medium_bots: true, rounds: [], minimum: 4, entrant_count: 5, entry_tokens: 300};
  const context = {p: {baseUrl: 'https://portal.test', locale: 'en', network: true,
    actions: {request: async () => row}}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <TournamentPage target={{kind:'tournament', id:'tic-tac-toe', tier:'regular'}} watch={jest.fn()} onChange={jest.fn()}/>
  </Context.Provider>);
  expect(await screen.findByText('You’re playing in Round 1.')).toBeVisible();
  expect(screen.queryByText(/it could change whether you play/)).toBeNull();
});

test.each(['retry a failed first page', 'browse without a current edition'] as const)(
  'tournament history can %s', async scenario => {
    const retry = scenario === 'retry a failed first page';
    const code = 'tic-tac-toe';
    const edition = 'a'.repeat(32);
    const older = 'b'.repeat(32);
    const target = {kind: 'tournament', id: code, tier: 'regular',
      edition: retry ? undefined : edition} as const;
    const openTournament = jest.fn();
    let historyReads = 0;
    const request = jest.fn(async (_method: string, path: string) => {
      const url = new URL(path, 'https://portal.test');
      if (url.pathname === `/tournaments/${code}/history`) {
        historyReads++;
        if (retry && historyReads === 1) throw new ApiError(503, 'Temporarily unavailable');
        const previous = {id: older, status: 'awarded', start: '2026-12-23T17:00:00Z',
          champion: 'Previous bracket winner'};
        return {items: retry ? [previous] : [
          {id: edition, status: 'awarded', start: '2026-12-25T17:00:00Z', champion: 'Viewed bracket winner'},
          previous,
        ], next_cursor: null};
      }
      if (url.pathname !== `/tournaments/${code}`) throw new Error('Unexpected request: ' + path);
      if (!retry && !url.searchParams.has('edition')) throw new ApiError(404, 'No current tournament');
      return {id: edition, name: 'Tic-tac-toe', tier: 'regular',
        status: retry ? 'registration' : 'awarded', capacity: 64, minimum: 4, entry_tokens: 300};
    });
    const context = {openTournament,
      p: {baseUrl: 'https://portal.test', locale: 'en', network: true, actions: {request}},
    } as unknown as AppContext;
    await render(<Context.Provider value={context}>
      <TournamentPage target={target} watch={jest.fn()} onChange={jest.fn()}/>
    </Context.Provider>);
    if (retry) {
      expect(await screen.findByText('Could not load previous tournaments.')).toBeVisible();
      await fireEvent.press(screen.getByRole('button', {name: 'Try again'}));
    }
    await fireEvent.press(await screen.findByRole('button', {name: 'Show previous tournaments'}));
    expect(screen.getByText('Winner: Previous bracket winner')).toBeVisible();
    expect(screen.queryByText('Winner: Viewed bracket winner')).toBeNull();
    expect(screen.queryByRole('button', {name: 'Current tournament'})).toBeNull();
    expect(screen.queryByRole('button', {name: 'Try again'})).toBeNull();
    await fireEvent.press(screen.getByRole('button', {name: 'View bracket'}));
    expect(openTournament).toHaveBeenCalledWith(code, 'regular', older);
    expect(historyReads).toBe(retry ? 2 : 1);
  },
);

test.each(['awarded', 'cancelled'] as const)(
  'an older rewarded tournament lists the latest %s edition in its history', async status => {
    const code = 'tic-tac-toe';
    const viewed = 'a'.repeat(32);
    const latest = 'b'.repeat(32);
    const target = {kind: 'tournament', id: code, tier: 'gift_card', edition: viewed} as const;
    const openTournament = jest.fn();
    const previous = {id: viewed, status: 'awarded', start: '2026-12-23T17:00:00Z', champion: 'Previous winner'};
    const newest = {id: latest, status, start: status === 'awarded' ? '2026-12-25T17:00:00Z' : null,
      champion: status === 'awarded' ? 'Latest winner' : null};
    const request = jest.fn(async (_method: string, path: string) => {
      const url = new URL(path, 'https://portal.test');
      if (url.pathname === `/tournaments/${code}/history`) {
        return {items: [newest, previous], next_cursor: null};
      }
      if (url.pathname !== `/tournaments/${code}`) throw new Error('Unexpected request: ' + path);
      return {...(url.searchParams.has('edition') ? previous : newest), name: 'Tic-tac-toe',
        tier: 'gift_card', capacity: 64, minimum: 64, entry_tokens: 300};
    });
    const context = {openTournament,
      p: {baseUrl: 'https://portal.test', locale: 'en', network: true, actions: {request}},
    } as unknown as AppContext;
    await render(<Context.Provider value={context}>
      <TournamentPage target={target} watch={jest.fn()} onChange={jest.fn()}/>
    </Context.Provider>);

    await fireEvent.press(await screen.findByRole('button', {name: 'Show previous tournaments'}));
    expect(screen.queryByRole('button', {name: 'Current tournament'})).toBeNull();
    expect(screen.getByText(status === 'awarded' ? 'Winner: Latest winner' : 'Tournament cancelled')).toBeVisible();
    await fireEvent.press(screen.getByRole('button', {name: 'View bracket'}));
    expect(openTournament).toHaveBeenCalledWith(code, 'gift_card', latest);
  },
);

test.each(['playing', 'awarded'] as const)('the %s bracket keeps the player’s branch when a computer-only semifinal is omitted', async status => {
  const code = 'tic-tac-toe';
  const pair = (table_number: number, players: string[], winner: string|null) => ({
    table_number, players, winner, yours: players.includes('Alice'), done: true,
    computer_count: 2 - players.length, games: [{code: players[0], result: 'win', winner, computer_won: !winner}],
  });
  const playing = status === 'playing';
  const row = {id: 'a'.repeat(32), name: 'Tic-tac-toe', tier: 'regular', status,
    table_size: 2, medium_bots: true, entered: true, minimum: 4, entry_tokens: 300, champion: playing ? null : 'Alice',
    rounds: [
      {start: '2026-12-23T17:00:00Z', final:false, pairs: [
        pair(1, ['Bob'], null), pair(2, ['Dave'], null),
        pair(3, ['Frank', 'Grace'], 'Grace'), pair(4, ['Alice', 'Harry'], 'Alice'),
      ]},
      {start: '2026-12-24T17:00:00Z', final:false, pairs: [playing
        ? {...pair(2, ['Grace', 'Alice'], null), done:false, games:[]}
        : pair(2, ['Grace', 'Alice'], 'Alice')]},
      ...(playing ? [] : [{start: '2026-12-25T17:00:00Z', final:true, pairs: [pair(1, ['Alice'], 'Alice')]}]),
    ]};
  const context = {p: {baseUrl: 'https://portal.test', locale: 'en', network: true,
    actions: {request: async () => row}}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <TournamentPage target={{kind:'tournament', id:code, tier:'regular'}} watch={jest.fn()} onChange={jest.fn()}/>
  </Context.Provider>);

  await fireEvent.press(await screen.findByRole('button', {name: 'Show full bracket'}));
  const opening = within(screen.getByTestId('tournament-round-1'));
  expect(opening.getAllByText(/^Pairing /)[0]).toHaveTextContent('Pairing 4');
  const semifinal = within(screen.getByTestId('tournament-round-2'));
  expect(semifinal.getByText(/^Pairing /)).toHaveTextContent('Pairing 2');
  expect(semifinal.getByText(/Grace vs. Alice/)).toBeVisible();
  expect(semifinal.getByText('Round 2')).toBeVisible();
  const final = within(screen.getByTestId('tournament-round-3'));
  expect(final.getByText('Final')).toBeVisible();
  expect(final.getByText(playing ? /Computer \(Medium\) vs\. Winner of pairing 2/ : /Alice vs. Computer/)).toBeVisible();
});

test('finished tournament notifications include computer seats alongside human opponents', async () => {
  const notifications: InAppNotification[] = ['duel', 'mixed'].map(id => ({
    id, event: 'match_over', match_id: id, title: 'Game', body: 'You lost',
    url: '/match/' + id, created_at: '2026-12-26T12:00:00Z', read_at: null,
  }));
  const me = {id:'seat:0', user_id:'alice', kind:'human', player_index:0};
  const bot = {id:'seat:1', user_id:null, kind:'computer', player_index:1};
  const rival = {id:'seat:2', user_id:'bob', kind:'human', player_index:2};
  const context = {p: {
    baseUrl:'https://portal.test', account:{id:'alice'}, network:true, locale:'en', actions:{},
    profiles:{bob:{id:'bob', display_name:'Bob'}}, notifications,
    myMatches:[
      {id:'duel', status:'over', tournament_id:'cup', players:[me,bot]},
      {id:'mixed', status:'over', tournament_id:'cup', players:[me,bot,rival]},
    ],
  }} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <NotificationInbox visible onClose={jest.fn()} onDismiss={jest.fn()} onOpen={async () => {}} tournaments={[]}/>
  </Context.Provider>);
  for (const [id, names] of [['duel','Computer 2'], ['mixed','Computer 2, Bob']]) {
    const title = 'Game against ' + names;
    const card = screen.getByTestId('notification-' + id);
    expect(within(card).getByText(title)).toBeVisible();
    expect(screen.getByRole('button', {name: title + '. You lost 12:00 PM Open match'})).toBeVisible();
  }
});

test('clearing notifications uses the existing native dialog and keeps the confirmed snapshot', async () => {
  const clearNotifications = jest.fn(async (_throughId: string) => {});
  const onClose = jest.fn();
  const onDismiss = jest.fn();
  const newest: InAppNotification = {
    id: 'original', event: 'feedback', title: 'Original update', body: 'A reply arrived',
    url: '/portal', created_at: '2026-12-26T12:00:00Z', read_at: null,
  };
  function DialogCount() {
    return <Text testID="dialog-count">{useDialogCount()}</Text>;
  }
  const inbox = (notifications: InAppNotification[]) => {
    const context = {
      p: {baseUrl: 'https://portal.test', account: {id: 'guest'}, network: true, locale: 'en',
        notifications, actions: {clearNotifications}},
    } as unknown as AppContext;
    return <Context.Provider value={context}>
      <DialogCount/>
      <NotificationInbox visible onClose={onClose} onDismiss={onDismiss} onOpen={async () => {}} tournaments={[]}/>
    </Context.Provider>;
  };
  const clear = () => screen.getByRole('button', {name: 'Clear all notifications'});
  await render(inbox([newest]));
  const count = () => screen.getByTestId('dialog-count', {includeHiddenElements: true});
  expect(count()).toHaveTextContent('1');
  await fireEvent.press(clear());
  expect(count()).toHaveTextContent('1');
  await fireEvent.press(screen.getByRole('button', {name: 'Cancel'}));
  expect(screen.getByTestId('notification-original')).toBeVisible();
  expect(clearNotifications).not.toHaveBeenCalled();

  await fireEvent.press(clear());
  const arrival = {...newest, id: 'new', title: 'New update', created_at: '2026-12-26T12:01:00Z'};
  await screen.rerender(inbox([arrival, newest]));
  await fireEvent.press(clear());
  await waitFor(() => expect(screen.getByTestId('notification-new')).toBeVisible());
  expect(clearNotifications).toHaveBeenCalledTimes(1);
  expect(clearNotifications).toHaveBeenCalledWith(newest.id);
  expect(onClose).not.toHaveBeenCalled();
  expect(onDismiss).not.toHaveBeenCalled();
});

test.each(['game', 'account'] as const)('computer setup closes when the selected %s changes', async changed => {
  const {requestIdleCallback, cancelIdleCallback} = globalThis;
  Object.assign(globalThis, {requestIdleCallback: () => 1, cancelIdleCallback: () => {}});
  try {
    const startPractice = jest.fn<
      (...args: Parameters<AppContext['p']['actions']['startPractice']>) => Promise<{id: string}>
    >(async () => ({id: 'new-match'}));
    const detail = (gameId: string, accountId: string) => {
      const game = {id: gameId, name: 'Tic-tac-toe', description: '', version: 1,
        allowed_player_counts: [2], supported_match_kinds: ['computer'], renderer_type: 'declarative'};
      const context = {
        p: {baseUrl: 'https://portal.test', account: {id: accountId}, selectedGameId: gameId,
          selectedGame: game, savedGames: [], actions: {startPractice}},
        run: async (work: () => Promise<unknown>) => { await work(); },
        showSelectedMatch: jest.fn(),
      } as unknown as AppContext;
      return <Context.Provider value={context}><GameDetail viewportHeight={600}/></Context.Provider>;
    };
    await render(detail('tictactoe', 'first'));
    const open = () => fireEvent.press(screen.getByRole('button', {name: 'Play against the computer'}));
    await open();
    expect(screen.getByRole('button', {name: 'Hard'})).toBeVisible();

    const gameId = changed === 'game' ? 'other-tictactoe' : 'tictactoe';
    await screen.rerender(detail(gameId, changed === 'account' ? 'second' : 'first'));
    expect(screen.queryByRole('button', {name: 'Hard'})).toBeNull();
    expect(startPractice).not.toHaveBeenCalled();

    await open();
    await fireEvent.press(screen.getByRole('button', {name: 'Hard'}));
    expect(startPractice).toHaveBeenCalledTimes(1);
    expect(startPractice).toHaveBeenCalledWith(gameId, expect.objectContaining({computerDifficulty: 'hard'}));
  } finally {
    try {
      await cleanup();
    } finally {
      Object.assign(globalThis, {requestIdleCallback, cancelIdleCallback});
    }
  }
});

test('Field exposes its accessible label and hint and reports text changes', async () => {
  const change = jest.fn();
  await render(<Field label="Match code" hint="Ask the host for a code" onChangeText={change}/>);

  expect(screen.getByText('Ask the host for a code')).toBeVisible();
  await fireEvent.changeText(screen.getByLabelText('Match code'), 'abcd');
  expect(change).toHaveBeenCalledWith('abcd');
});

test('LoadingSpinner announces loading when it stands on its own', async () => {
  await render(<LoadingSpinner/>);
  expect(screen.getByRole('progressbar', {name: 'Loading…'})).toBeVisible();
});

test('native name effects keep combined characters together and apply the equipped tint', async () => {
  await render(<CosmeticName color="#4fd1c5" effect="effect-opal">Áda</CosmeticName>);
  expect(screen.getByText('Á')).toHaveStyle({color:'rgb(79,209,197)'});
  expect(screen.getByText('a')).toHaveStyle({color:'rgb(245,215,223)'});
});
