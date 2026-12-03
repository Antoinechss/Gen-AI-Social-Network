import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { ApiError, describeError, OFFLINE_MESSAGE, SERVER_ERROR_MESSAGE } from '@/api/errors';

import { JOIN_MESSAGE, JoinShow } from '../JoinShow';
import { ErrorState } from '../ui';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), replace: jest.fn() } }));

beforeEach(() => jest.clearAllMocks());

describe('describeError', () => {
  it('blames the connection when there was no response', () => {
    expect(describeError(new TypeError('Network request failed'))).toEqual({
      icon: 'antenna',
      message: OFFLINE_MESSAGE,
    });
  });

  it('blames our server for a 5xx or an unreadable body, without its details', () => {
    const server = { icon: 'glitch', message: SERVER_ERROR_MESSAGE };
    expect(describeError(new ApiError(502, null))).toEqual(server);
    expect(describeError(new SyntaxError('Unexpected token <'))).toEqual(server);
  });

  it('keeps the reason the server gave for refusing a request', () => {
    const error = new ApiError(404, {
      type: 'about:blank',
      title: 'Not found',
      status: 404,
      code: 'not_found',
      detail: 'This post was removed.',
    });
    expect(describeError(error).message).toBe('This post was removed.');
  });
});

it('offers a retry on an error', async () => {
  const onRetry = jest.fn();
  await render(<ErrorState error={new TypeError('Network request failed')} onRetry={onRetry} />);
  expect(screen.getByText(OFFLINE_MESSAGE)).toBeTruthy();
  expect(screen.getByTestId('state-icon-antenna')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
  expect(onRetry).toHaveBeenCalled();
});

it.each([
  ['Create account', 'signup'],
  ['Log in', 'login'],
])('invites a visitor in: %s', async (button, mode) => {
  await render(<JoinShow />);
  expect(screen.getByText(JOIN_MESSAGE)).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: button }));
  expect(router.push).toHaveBeenCalledWith({ pathname: '/auth', params: { mode } });
});
