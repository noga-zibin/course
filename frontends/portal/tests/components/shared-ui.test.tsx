import React from 'react';
import {expect, jest, test} from '@jest/globals';
import {act, fireEvent, render, screen, waitFor} from '@testing-library/react-native';
import {Button, Choices, Field} from '../../src/ui/components';
import {LoadingSpinner} from '../../src/ui/LoadingSpinner';

// The floating report button and gesture root belong to the modal shell.
jest.mock('../../src/ui/BugButton', () => ({BugButton: () => null}));
jest.mock('../../src/ui/NativeGestureRoot', () => ({NativeGestureRoot: require('react').Fragment}));
jest.mock('../../src/platform/storage', () => ({}));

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

test('Field exposes its accessible label and hint and reports text changes', async () => {
  const change = jest.fn();
  await render(<Field label="Join code" hint="Ask the host for a code" onChangeText={change}/>);

  expect(screen.getByText('Ask the host for a code')).toBeVisible();
  await fireEvent.changeText(screen.getByLabelText('Join code'), 'AB12');
  expect(change).toHaveBeenCalledWith('AB12');
});

test('LoadingSpinner announces loading when it stands on its own', async () => {
  await render(<LoadingSpinner/>);
  expect(screen.getByRole('progressbar', {name: 'Loading…'})).toBeVisible();
});
