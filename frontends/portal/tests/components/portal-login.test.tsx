import React from 'react';
import {expect, jest, test} from '@jest/globals';
import {fireEvent, render, screen} from '@testing-library/react-native';
import App from '../../src/App';
import {usePortal} from '../../src/core';
import {Catalog} from '../../src/ui/screens';
import {BugButton} from '../../src/ui/BugButton';

jest.mock('../../src/core', () => ({usePortal: jest.fn()}));
jest.mock('../../../../static/shared/bug-report-outbox.js', () => ({
  createOutbox: () => ({decision: async () => null}),
}));
jest.mock('../../src/ui/activity-timestamp', () => ({}));
jest.mock('../../src/nativeLaunch', () => ({nativeLaunch: async () => ({url: null})}));
jest.mock('../../src/platform/storage', () => ({}));
jest.mock('../../src/platform/alert-sound', () => ({prepareAlertSounds: () => {}}));
jest.mock('../../src/platform/chat-share', () => ({}));
jest.mock('../../src/ui/useNotificationDelivery', () => ({useNotificationDelivery: () => ({})}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: require('react').Fragment,
  SafeAreaView: require('react-native').View,
  useSafeAreaInsets: () => ({top: 0, left: 0, bottom: 0, right: 0}),
}));
jest.mock('../../src/ui/screens', () => ({Catalog: jest.fn(() => null)}));
jest.mock('../../src/ui/BugButton', () => ({BugButton: jest.fn(() => null)}));
jest.mock('../../src/ui/BugReporter', () => ({BugReporter: () => null}));
jest.mock('../../src/ui/DailySeed', () => ({}));
jest.mock('../../src/ui/DailyPanel', () => ({}));

test('native launch and logout show only required login until a player session exists', async () => {
  const state = {
    ready: false, account: null, accounts: [], notifications: [], localMatches: [],
    baseUrl: 'https://buildplay.fun', locale: 'en', selectedMatch: null, replayIndex: null,
    network: false, notificationPrompt: false, actions: {refreshNotifications: async () => {}},
    authConfig: {email_login_enabled: true, phone_login_enabled: true, oauth_providers: ['apple']},
  };
  const session = (account: {id: string} | null) => {
    jest.mocked(usePortal).mockReturnValue({...state, ready: true, account} as unknown as ReturnType<typeof usePortal>);
    return screen.rerender(<App/>);
  };
  jest.mocked(usePortal).mockReturnValue(state as unknown as ReturnType<typeof usePortal>);
  await render(<App/>);
  expect(screen.queryByText('Log in')).toBeNull();
  await session(null);
  expect(Catalog).not.toHaveBeenCalled();
  expect(BugButton).not.toHaveBeenCalled();
  expect(screen.getByText('Log in')).toBeVisible();
  expect(screen.queryByLabelText('Close dialog')).toBeNull();
  expect(screen.getByTestId('bug-report-button')).toBeVisible();
  expect(screen.getByRole('button', {name: 'Continue with: Email'})).toBeVisible();
  await fireEvent.press(screen.getByRole('button', {name: 'More options'}));
  for (const label of ['Language: English', 'Continue with Apple', 'Continue with: Email', 'Continue with: Phone number']) {
    expect(screen.getByRole('button', {name: label})).toBeVisible();
  }
  await fireEvent.press(screen.getByRole('button', {name: 'Play as guest'}));
  expect(screen.getByTestId('confirm-guest-login')).toBeVisible();

  await session({id: 'guest'});
  expect(screen.queryByText('Log in')).toBeNull();
  expect(Catalog).toHaveBeenCalled();
  expect(BugButton).toHaveBeenCalled();

  jest.mocked(Catalog).mockClear();
  jest.mocked(BugButton).mockClear();
  await session(null);
  expect(screen.getByText('Log in')).toBeVisible();
  expect(Catalog).not.toHaveBeenCalled();
  expect(BugButton).not.toHaveBeenCalled();
});
