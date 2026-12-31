import React from 'react';
import {expect, jest, test} from '@jest/globals';
import {AccessibilityInfo, View} from 'react-native';
import {act, fireEvent, render, screen, waitFor} from '@testing-library/react-native';
import App, {usePublicHome} from '../../src/App';
import {usePortal} from '../../src/core';
import {BugButton} from '../../src/ui/BugButton';
import {warmSiteAfterLogin} from '../../src/ui/destinations';
import {Context, type AppContext} from '../../src/ui/context';

const mockCatalog=jest.fn(()=>null);
const mockLoadCatalog=jest.fn();

jest.mock('../../src/core', () => ({
  usePortal: jest.fn(),
  portal: {getSnapshot: () => ({selectedMatch: null})},
  MatchNoLongerExistsError: class extends Error {},
}));
jest.mock('../../../../static/shared/bug-report-outbox.js', () => ({
  createOutbox: () => ({decision: async () => null}),
}));
jest.mock('../../src/ui/activity-timestamp', () => ({}));
jest.mock('../../src/nativeLaunch', () => ({nativeLaunch: async () => ({url: null})}));
jest.mock('../../src/platform/storage', () => ({
  getItem: async () => null,
  setItem: async () => {},
  removeItem: async () => {},
}));
jest.mock('../../src/platform/alert-sound', () => ({prepareAlertSounds: () => {}}));
jest.mock('../../src/platform/chat-share', () => ({}));
jest.mock('../../src/ui/useNotificationDelivery', () => ({useNotificationDelivery: () => ({})}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: require('react').Fragment,
  SafeAreaView: require('react-native').View,
  useSafeAreaInsets: () => ({top: 0, left: 0, bottom: 0, right: 0}),
}));
jest.mock('../../src/ui/screens', () => {mockLoadCatalog();return {Catalog:mockCatalog};});
jest.mock('../../src/ui/BugButton', () => ({BugButton: jest.fn(() => null)}));
jest.mock('../../src/ui/BugReporter', () => ({BugReporter: () => null}));
jest.mock('../../src/ui/AIConsent', () => ({BuildSharingSettings: () => null}));
jest.mock('../../src/ui/DailySeed', () => ({}));
jest.mock('../../src/ui/DailyPanel', () => ({}));

// App loads this module when the login UI first becomes visible. Compile its
// dependencies during Jest setup so the test clock measures the interactions.
const {AccountDialog} = jest.requireActual<typeof import('../../src/ui/AccountDialog')>('../../src/ui/AccountDialog');
// The Jest native driver does not run opacity animations. Exercise the
// reduced-motion path here and the animated forms in device captures.
jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled').mockResolvedValue(true);

const state = {
  ready: false, account: null, accounts: [], notifications: [], localMatches: [],
  baseUrl: 'https://buildplay.fun', locale: 'en', selectedMatch: null, replayIndex: null,
  network: false, notificationPrompt: false, actions: {refreshNotifications: async () => {}},
  authConfig: {email_login_enabled: true, phone_login_enabled: true, oauth_providers: ['apple']},
};

test('the public homepage restores saved sessions and yields to legacy links', async () => {
  const home = {hidden: true, querySelector: () => null};
  const location = new URL('https://local.test/?campaign=welcome');
  const bootstrap = jest.fn<ReturnType<typeof usePortal>['actions']['bootstrap']>(async () => {});
  const actions = {...state.actions, bootstrap};
  const listeners = new Map<string, () => void>();
  const browser = {
    location, document: {getElementById: (id: string) => id === 'buildplay-home' ? home : null},
    addEventListener: (type: string, listener: () => void) => listeners.set(type, listener),
    removeEventListener: (type: string) => listeners.delete(type),
  } as unknown as Window;
  function Launch({ready = false, signedIn = false}) {
    const portal = {...state, ready, actions} as unknown as ReturnType<typeof usePortal>;
    const showHome = usePublicHome(browser, !signedIn, portal);
    return <View testID={showHome ? 'home' : 'player'}/>;
  }
  await render(<Launch/>);
  expect(bootstrap).toHaveBeenCalledWith(undefined, false, location.href);
  expect(home.hidden).toBe(false);
  expect(screen.queryByTestId('player')).toBeNull();
  await screen.rerender(<Launch ready signedIn/>);
  expect(home.hidden).toBe(true);
  expect(screen.getByTestId('player')).toBeVisible();
  await screen.rerender(<Launch ready/>);
  expect(home.hidden).toBe(false);
  location.hash = '#games';
  const navigate = listeners.get('hashchange');
  if (!navigate) throw new Error('Missing homepage link listener');
  await act(async () => {navigate();});
  expect(home.hidden).toBe(true);
  expect(listeners.size).toBe(0);
  expect(bootstrap).toHaveBeenCalledTimes(1);
});

test('Open BuildPlay reuses the homepage app and supports browser history', async () => {
  const location = new URL('https://local.test/?lang=en');
  const original = location.href;
  let click: ((event: MouseEvent) => void) | undefined;
  const play = {
    addEventListener: (_: string, handler: typeof click) => {click=handler;},
    removeEventListener: () => {click=undefined;},
  };
  const home = {hidden: false, querySelector: () => play};
  const listeners = new Map<string, () => void>();
  const browser = {
    location, document: {title: 'Public homepage', getElementById: () => home},
    history: {pushState: jest.fn((_: null, _title: string, path: string) => {location.href=new URL(path,location).href;})},
    addEventListener: (type: string, listener: () => void) => listeners.set(type, listener),
    removeEventListener: (type: string) => listeners.delete(type),
  };
  const portal = {...state, ready: true} as unknown as ReturnType<typeof usePortal>;
  function Launch() {
    usePublicHome(browser as unknown as Window, true, portal);
    return null;
  }
  await render(<Launch/>);
  const preventDefault=jest.fn();
  const event={button:0,preventDefault};
  click!({...event,ctrlKey:true} as unknown as MouseEvent);
  expect(preventDefault).not.toHaveBeenCalled();
  expect(browser.history.pushState).not.toHaveBeenCalled();
  await act(async () => {click!(event as unknown as MouseEvent);});
  expect(preventDefault).toHaveBeenCalledTimes(1);
  expect(location.href).toBe('https://local.test/portal');
  expect(home.hidden).toBe(true);
  expect(browser.document.title).toBe('BuildPlay');
  const traverse=async (href:string) => {
    location.href=href;
    await act(async () => {listeners.get('popstate')!();});
  };
  await traverse(original);
  expect(home.hidden).toBe(false);
  expect(browser.document.title).toBe('Public homepage');
  await traverse('https://local.test/portal');
  expect(home.hidden).toBe(true);
  expect(browser.history.pushState).toHaveBeenCalledTimes(1);
});

test('a signed-out game preview replaces its daily link at the puzzle reset', async () => {
  jest.useFakeTimers({now: Date.parse('2026-12-31T04:59:59Z')});
  try {
    const link = {hidden: true, href: '', dataset: {dailyPuzzle: 'fixture'}};
    const home = {hidden: true, dataset: {gamePath: '/game/example'}, querySelector: () => link};
    const browser = {
      location: new URL('https://buildplay.fun/game/example'),
      document: {getElementById: () => home}, addEventListener: jest.fn(), removeEventListener: jest.fn(),
    } as unknown as Window;
    const cards = [
      {path: '/puzzle/fixture/1/2026-12-30/0', limit: 2, reset_at: '2026-12-31T00:00:00-05:00'},
      {path: '/puzzle/fixture/1/2026-12-31/1', limit: 3, reset_at: '2027-01-01T00:00:00-05:00'},
    ];
    const request = jest.fn(async () => cards.shift());
    const portal = {...state, ready: true, network: true, actions: {request}} as unknown as ReturnType<typeof usePortal>;
    function Preview() {
      usePublicHome(browser, true, portal);
      return null;
    }
    const preview = await render(<Preview/>);
    expect(link.hidden).toBe(false);
    expect(link.href).toBe('/puzzle/fixture/1/2026-12-30/0');
    await act(async () => {await jest.advanceTimersByTimeAsync(2100);});
    expect(link.hidden).toBe(false);
    expect(link.href).toBe('/puzzle/fixture/1/2026-12-31/1');
    await preview.unmount();
    await jest.advanceTimersByTimeAsync(86_400_000);
    expect(request).toHaveBeenCalledTimes(2);
  } finally {jest.useRealTimers();}
});

test('native launch and logout show only required login until a player session exists', async () => {
  const session = (account: {id: string} | null) => {
    jest.mocked(usePortal).mockReturnValue({...state, ready: true, account} as unknown as ReturnType<typeof usePortal>);
    return screen.rerender(<App/>);
  };
  jest.mocked(usePortal).mockReturnValue(state as unknown as ReturnType<typeof usePortal>);
  await render(<App/>);
  expect(screen.queryByText('Log in')).toBeNull();
  await session(null);
  expect(mockLoadCatalog).not.toHaveBeenCalled();
  expect(mockCatalog).not.toHaveBeenCalled();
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
  expect(mockLoadCatalog).toHaveBeenCalledTimes(1);
  expect(mockCatalog).toHaveBeenCalled();
  expect(BugButton).toHaveBeenCalled();

  mockCatalog.mockClear();
  jest.mocked(BugButton).mockClear();
  await session(null);
  expect(screen.getByText('Log in')).toBeVisible();
  expect(mockCatalog).not.toHaveBeenCalled();
  expect(BugButton).not.toHaveBeenCalled();
}, 15000); // Includes cold app mount, provider selection, a guest session and logout.

test('promotion login waits for a verified account before quoting a tournament fee', async () => {
  const context = {p: {...state, ready: true}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <AccountDialog visible required verifiedOnly onClose={jest.fn()}/>
  </Context.Provider>);
  expect(screen.getByText(/Facebook/)).toBeVisible();
  expect(screen.queryByText(/\d+-token tournament entry fee/)).toBeNull();
  expect(screen.queryByRole('button', {name: 'Play as guest'})).toBeNull();
});

test('a pending name save leaves a newly opened portrait picker alone', async () => {
  let finish!: () => void;
  const pending = new Promise<void>(resolve => { finish = resolve; });
  const updateProfile = jest.fn((_patch: {display_name: string}) => pending);
  const actions = {
    ...state.actions, updateProfile, deviceStorageBytes: async () => 0,
    request: async (_method: string, path: string) => path === '/me/avatar'
      ? {catalog: [{picture_url: '/ant.png', name: 'Ant', owned: true}]} : {linked_accounts: []},
  };
  const account = {id: 'guest', display_name: 'Sam'};
  const context = {p: {...state, ready: true, network: true, baseUrl: 'https://local.test', account, actions},
    notificationDelivery: {}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <AccountDialog visible onClose={jest.fn()}/>
  </Context.Provider>);
  const edit = () => screen.getByRole('button', {name: 'Edit profile'});
  await fireEvent.press(edit());
  await fireEvent.changeText(screen.getByLabelText('Display name'), 'Samantha');
  const save = () => screen.getByRole('button', {name: 'Save'});
  const saving = fireEvent.press(save());
  await waitFor(() => expect(save()).toBeBusy());
  expect(updateProfile).toHaveBeenCalledWith({display_name: 'Samantha'});
  await fireEvent.press(edit());
  await fireEvent.press(screen.getByTestId('account-avatar-button'));
  expect(await screen.findByRole('button', {name: 'Ant'})).toBeVisible();
  await act(async () => {
    finish();
    await saving;
  });
  expect(screen.getByRole('button', {name: 'Ant'})).toBeVisible();
});

test('a login form replaces the providers and saved accounts until the player switches methods', async () => {
  const returning = {...state, ready: true, accounts: [{id: 'saved', display_name: 'Sam'}]};
  jest.mocked(usePortal).mockReturnValue(returning as unknown as ReturnType<typeof usePortal>);
  await render(<App/>);
  expect(screen.getByRole('button', {name: 'Sign in as Sam'})).toBeVisible();
  await fireEvent.press(screen.getByRole('button', {name: 'More options'}));
  await fireEvent.press(screen.getByRole('button', {name: 'Continue with: Email'}));
  expect(screen.getByLabelText('Email')).toBeVisible();
  for (const label of ['Sign in as Sam', 'Continue with Apple', 'Continue with: Email', 'Continue with: Phone number', 'Play as guest', 'More options']) {
    expect(screen.queryByRole('button', {name: label})).toBeNull();
  }
  await fireEvent.press(screen.getByRole('button', {name: 'Try a different login method'}));
  expect(screen.queryByLabelText('Email')).toBeNull();
  expect(screen.getByRole('button', {name: 'Continue with: Phone number'})).toBeVisible();
  expect(screen.getByRole('button', {name: 'Sign in as Sam'})).toBeVisible();
});

test('native warmup waits for paint and cancels pending idle work on a fast sign-in', () => {
  const {requestAnimationFrame,cancelAnimationFrame,requestIdleCallback,cancelIdleCallback}=globalThis;
  const frames:Array<()=>void>=[];
  const idle:Array<()=>void>=[];
  const cancel=jest.fn();
  Object.assign(globalThis,{
    requestAnimationFrame:(callback:()=>void)=>frames.push(callback),
    cancelAnimationFrame:jest.fn(),
    requestIdleCallback:(callback:()=>void)=>idle.push(callback),
    cancelIdleCallback:cancel,
  });
  try {
    const stop=warmSiteAfterLogin();
    expect(idle).toHaveLength(0);
    frames.shift()!();
    expect(idle).toHaveLength(0);
    frames.shift()!();
    expect(idle).toHaveLength(1);
    stop();
    expect(cancel).toHaveBeenCalledWith(1);
  } finally {
    Object.assign(globalThis,{requestAnimationFrame,cancelAnimationFrame,requestIdleCallback,cancelIdleCallback});
  }
});

test('a saved native session skips login and waits for local restore before mounting the toolbar', async () => {
  const state={
    account:{id:'returning'}, accounts:[], notifications:[], localMatches:[],
    baseUrl:'https://buildplay.fun', locale:'en', selectedMatch:null, replayIndex:null,
    network:false, notificationPrompt:false, actions:{refreshNotifications:async()=>{}},
  };
  const restore=(ready:boolean)=>jest.mocked(usePortal).mockReturnValue({...state,ready} as unknown as ReturnType<typeof usePortal>);
  jest.mocked(BugButton).mockClear();
  mockCatalog.mockClear();
  restore(false);
  await render(<App/>);
  expect(screen.queryByText('Log in')).toBeNull();
  expect(BugButton).not.toHaveBeenCalled();
  expect(mockCatalog).not.toHaveBeenCalled();
  restore(true);
  await screen.rerender(<App/>);
  expect(screen.queryByText('Log in')).toBeNull();
  expect(BugButton).toHaveBeenCalled();
  expect(mockCatalog).toHaveBeenCalled();
});
