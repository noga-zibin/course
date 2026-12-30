import React from 'react';
import {expect, jest, test} from '@jest/globals';
import {fireEvent, render, screen, within} from '@testing-library/react-native';
import type {GameRendererProps} from '../../src/game/GameRenderer';
import {Context, type AppContext} from '../../src/ui/context';
import {Walkthrough} from '../../src/ui/Walkthrough';

jest.mock('../../src/platform/storage', () => ({}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({top: 0, left: 0, bottom: 0, right: 0}),
}));
jest.mock('../../src/game/runtime', () => ({
  executeGame: async () => ({state: {}, turn: ['walkthrough-player-1']}),
}));
jest.mock('../../src/game/GameRenderer', () => ({
  GameRenderer: ({message, onScene, frameHeight}: GameRendererProps) => {
    const React = require('react');
    React.useEffect(() => { onScene?.({}, message); }, [message.move_count]);
    return React.createElement(require('react-native').View, {testID: 'board', style: {height: frameHeight}});
  },
}));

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
