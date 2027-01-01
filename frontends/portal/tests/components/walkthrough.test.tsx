import React from 'react';
import {AccessibilityInfo} from 'react-native';
import {expect, jest, test} from '@jest/globals';
import {act, fireEvent, render, screen, within} from '@testing-library/react-native';
import type {GameRendererProps} from '../../src/game/GameRenderer';
import {scriptRevision} from '../../src/game/learningProgress';
import {executeGame} from '../../src/game/runtime';
import {getItem} from '../../src/platform/storage';
import {Context, type AppContext} from '../../src/ui/context';
import {Tutorial} from '../../src/ui/Tutorial';
import {Walkthrough} from '../../src/ui/Walkthrough';

jest.mock('../../src/platform/storage', () => ({getItem: jest.fn(), setItem: jest.fn()}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({top: 0, left: 0, bottom: 0, right: 0}),
}));
jest.mock('../../src/game/runtime', () => ({
  executeGame: jest.fn(async () => ({state: {}, turn: ['walkthrough-player-1']})),
}));
jest.mock('../../src/game/GameRenderer', () => ({
  GameRenderer: ({message, onScene, frameHeight}: GameRendererProps) => {
    const React = require('react');
    React.useEffect(() => { onScene?.({}, message); }, [message.move_count]);
    return React.createElement(require('react-native').View, {testID: 'board', style: {height: frameHeight}});
  },
}));

jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled').mockResolvedValue(true);

test.each(['caption', 'playback', 'exit', 'retry', 'rewind'])('uncached walkthrough skip during %s', async scenario => {
  const data = {steps: [{text: 'Opening'}, {text: 'Watch this sequence'},
    {move: {cell: 4}}, {move: {cell: 0}}, {move: {cell: 2}}, {text: 'Next explanation'}]};
  const game = {id: 'tictactoe', version: 1, name: 'Tic-tac-toe', description: '', allowed_player_counts: [2],
    all_state_public: true, public_rules_state: true, walkthrough: data};
  const playback = scenario === 'playback' || scenario === 'rewind';
  jest.mocked(getItem).mockResolvedValueOnce(JSON.stringify({
    revision: scriptRevision(game.version, data), index: playback ? 2 : 1, solved: false,
  }));
  const context = {p: {locale: 'en'}} as unknown as AppContext;
  const onExit = jest.fn();
  const page = await render(<Context.Provider value={context}>
    <Walkthrough game={game} data={data} viewportHeight={700} onExit={onExit}/>
  </Context.Provider>);
  const skip = playback ? 'walkthrough-skip-explanation' : 'walkthrough-skip-ahead';
  expect(await screen.findByTestId(skip)).toBeEnabled();

  let release!: () => void;
  const blocked = new Promise<void>(resolve => { release = resolve; });
  const rules = jest.mocked(executeGame).mockClear();
  rules.mockImplementationOnce(async () => {
    await blocked;
    if (scenario === 'retry') throw new Error('Move failed');
    return {state: {}, turn: ['walkthrough-player-1']};
  });
  await fireEvent.press(screen.getByTestId(skip));
  const progress = screen.getByTestId('walkthrough-skip-progress');
  expect(progress).toHaveProp('accessibilityLiveRegion', 'polite');
  expect(progress).toHaveTextContent('Loading…');
  expect(screen.getByTestId(skip)).toBeDisabled();
  expect(screen.queryByText('Next explanation')).toBeNull();
  expect(screen.getByTestId('walkthrough-exit')).toBeEnabled();
  expect(rules).toHaveBeenCalledTimes(1);
  if (scenario === 'exit') {
    await fireEvent.press(screen.getByTestId('walkthrough-exit'));
    expect(onExit).toHaveBeenCalledTimes(1);
    await page.unmount();
    await act(async () => { release(); });
    expect(rules).toHaveBeenCalledTimes(1);
    return;
  }
  if (scenario === 'rewind') await fireEvent.press(screen.getByTestId('history-start'));
  await act(async () => { release(); });
  if (scenario === 'rewind') {
    expect(await screen.findByText('Watch this sequence')).toBeVisible();
    expect(screen.queryByText('Cancelled')).toBeNull();
    expect(rules).toHaveBeenCalledTimes(1);
    // The interrupted skip cached the move already in flight.
    await fireEvent.press(screen.getByTestId('walkthrough-skip-ahead'));
  }
  if (scenario === 'retry') {
    expect(await screen.findByText('Move failed')).toBeVisible();
    expect(screen.queryByTestId('walkthrough-skip-progress')).toBeNull();
    expect(screen.getByTestId(skip)).toBeEnabled();
    await fireEvent.press(screen.getByTestId(skip));
  }
  expect(await screen.findByText('Next explanation')).toBeVisible();
  expect(screen.queryByTestId('walkthrough-skip-progress')).toBeNull();
  expect(rules).toHaveBeenCalledTimes(playback ? 2 : scenario === 'retry' ? 4 : 3);
});

test.each([true, false])('tutorial restores solved progress only when the page order still matches (opening goal %s)', async opening => {
  const moves = [{text: 'Take the center.', move: {cell: 4}}, {text: 'Now defend.'},
    {text: 'Take a corner.', move: {cell: 0}}];
  const data = {steps: opening ? [{text: 'Make a line.'}, ...moves] : moves};
  const lesson = {examples: [1, 2]};
  const game = {id: 'tictactoe', version: 1, name: 'Tic-tac-toe', description: '', allowed_player_counts: [2],
    all_state_public: true, public_rules_state: true, walkthrough: data, interactive_tutorial: lesson,
    declarative_ui: {strings: {}}};
  // Page 2 (zero-based) was the solved center exercise in both old layouts.
  jest.mocked(getItem).mockResolvedValueOnce(JSON.stringify({
    revision: scriptRevision(game.version, [lesson, data]), index: 2, solved: true,
  }));
  const context = {p: {locale: 'en'}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <Tutorial game={game} data={data} viewportHeight={600} onExit={jest.fn()} onBeginPlay={jest.fn()}/>
  </Context.Provider>);
  expect(await screen.findByTestId('tutorial-text')).toHaveTextContent('Take the center.');
  if (opening) expect(screen.getByTestId('tutorial-success')).toBeVisible();
  else expect(screen.queryByTestId('tutorial-success')).toBeNull();
});

test('opening guidance names Show move when the first caption describes a move', async () => {
  const data = {steps: [{text: 'Take the center.', move: {cell: 4}}]};
  const game = {id: 'tictactoe', version: 1, name: 'Tic-tac-toe', description: '', allowed_player_counts: [2],
    all_state_public: true, public_rules_state: true, walkthrough: data};
  const context = {p: {locale: 'en'}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <Walkthrough game={game} data={data} viewportHeight={0} onExit={jest.fn()}/>
  </Context.Provider>);
  expect(await screen.findByTestId('walkthrough-guidance')).toHaveTextContent('This demo plays the moves for you. Select “Show move” to continue.');
  expect(screen.getByTestId('walkthrough-next')).toHaveTextContent('Show move');
});

test('a tall opening rule scrolls above the board while navigation stays docked', async () => {
  const opening = 'Make a line of three. '.repeat(75).trim();
  const data = {steps: [{text: opening}, {text: 'Take the center.', move: {cell: 4}}]};
  const game = {id: 'tictactoe', version: 1, name: 'Tic-tac-toe', description: '', allowed_player_counts: [2],
    all_state_public: true, public_rules_state: true, walkthrough: data};
  const context = {p: {locale: 'en'}} as unknown as AppContext;
  await render(<Context.Provider value={context}>
    <Walkthrough game={game} data={data} viewportHeight={600} onExit={jest.fn()}/>
  </Context.Provider>);

  const caption = await screen.findByTestId('walkthrough-text');
  expect(caption).toHaveTextContent(opening);
  const body = screen.getByTestId('walkthrough-body-scroll');
  const order = () => within(body).getAllByTestId(/^walkthrough-(text|stage)$/).map(node => node.props.testID);
  expect(order()).toEqual(['walkthrough-text', 'walkthrough-stage']);
  expect(within(body).queryByTestId('walkthrough-next')).toBeNull();
  const layout = (id: string, height: number) => fireEvent(screen.getByTestId(id), 'layout', {
    persist() {}, nativeEvent: {layout: {x: 0, y: 0, width: 340, height}},
  });
  await layout('walkthrough-body-scroll', 440);
  await layout('walkthrough-caption-panel', 950);
  expect(screen.getByTestId('board')).toHaveStyle({height: 96});

  await fireEvent.press(screen.getByTestId('walkthrough-next'));
  await screen.findByText('Take the center.');
  expect(order()).toEqual(['walkthrough-stage', 'walkthrough-text']);
  await layout('walkthrough-caption-panel', 40);
  expect(screen.getByTestId('board')).toHaveStyle({height: 400});
});
