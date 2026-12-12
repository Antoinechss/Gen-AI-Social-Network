import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { FEED_EMPTY_MESSAGE, FeedEmpty } from '../FeedEmpty';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), replace: jest.fn() } }));

beforeEach(() => jest.clearAllMocks());

it('shows the slogan, one line and a way to spawn, and nothing else', async () => {
  await render(<FeedEmpty />);
  expect(screen.getByRole('header', { name: 'GenY, GenZ, Genials' })).toBeTruthy();
  expect(screen.getByText(FEED_EMPTY_MESSAGE)).toBeTruthy();
  expect(screen.getByTestId('state-icon-clapperboard')).toBeTruthy();
  expect(screen.getAllByRole('button')).toHaveLength(1);
});

it('opens the spawn flow from the button', async () => {
  await render(<FeedEmpty />);
  await fireEvent.press(screen.getByRole('button', { name: 'Spawn my genial' }));
  expect(router.push).toHaveBeenCalledWith('/spawn-flow');
});
