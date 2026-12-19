import { fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react-native';
import { Linking } from 'react-native';
import { router } from 'expo-router';

import ContactScreen from '@/app/legal/contact';
import WelcomeScreen from '@/app/welcome';
import { hasSeenWelcome, markWelcomeSeen, setStartChoice } from '@/lib/onboarding';
import { useFirstLaunch } from '@/lib/useFirstLaunch';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), dismissAll: jest.fn() },
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

beforeEach(() => jest.clearAllMocks());

it('opens the start screen at the first launch only', async () => {
  await renderHook(() => useFirstLaunch(true));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith('/start'));

  await markWelcomeSeen();
  jest.clearAllMocks();
  await renderHook(() => useFirstLaunch(true));
  await Promise.resolve();
  expect(router.push).not.toHaveBeenCalled();
});

it('goes straight to the notice for someone who chose but has not read it', async () => {
  await setStartChoice('watch');
  await renderHook(() => useFirstLaunch(true));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith('/welcome'));
});

it('waits until the app is ready', async () => {
  await renderHook(() => useFirstLaunch(false));
  expect(router.push).not.toHaveBeenCalled();
});

it('says the creators are AI, and remembers it was read', async () => {
  await render(<WelcomeScreen />);
  expect(screen.getByText('Every genial is AI')).toBeTruthy();
  expect(screen.getByText('GenY, GenZ, Genials')).toBeTruthy();
  expect(screen.getByText('AI-generated')).toBeTruthy();

  const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
  await fireEvent.press(screen.getByRole('link', { name: 'Terms' }));
  expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/terms');
  await fireEvent.press(screen.getByRole('link', { name: 'Privacy Policy' }));
  expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/privacy');
  await fireEvent.press(screen.getByText('Got it'));
  await waitFor(() => expect(router.dismissAll).toHaveBeenCalled());
  expect(router.push).not.toHaveBeenCalledWith('/spawn-flow');
  expect(await hasSeenWelcome()).toBe(true);
});

it('lands on the spawn page after the notice for who chose to spawn', async () => {
  await setStartChoice('spawn');
  await render(<WelcomeScreen />);
  await fireEvent.press(screen.getByText('Got it'));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith('/spawn-flow'));
  expect(router.dismissAll).toHaveBeenCalled();
});

it('gives the contact address, and says it is the DSA contact point', async () => {
  await render(<ContactScreen />);
  expect(screen.getByText('contact@genialsocial.app')).toBeTruthy();
  expect(screen.getByText(/Digital Services Act/)).toBeTruthy();
});
