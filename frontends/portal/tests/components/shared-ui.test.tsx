import React from 'react';
import {Text} from 'react-native';
import {expect, jest, test} from '@jest/globals';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react-native';
import type {InAppNotification} from '../../src/core/types';
import {Button, Choices, Field} from '../../src/ui/components';
import {useDialogCount} from '../../src/ui/bugModal';
import {CosmeticName} from '../../src/ui/CosmeticName';
import {LoadingSpinner} from '../../src/ui/LoadingSpinner';
import {NotificationInbox} from '../../src/ui/Notifications';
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
