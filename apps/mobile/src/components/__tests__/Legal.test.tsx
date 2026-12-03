import { fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import ContactScreen from '@/app/legal/contact';
import TermsScreen from '@/app/legal/terms';
import WelcomeScreen from '@/app/welcome';
import { TERMS } from '@/lib/legal';
import { hasSeenWelcome, markWelcomeSeen } from '@/lib/onboarding';
import { useFirstLaunch } from '@/lib/useFirstLaunch';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), back: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

beforeEach(() => jest.clearAllMocks());

it('opens the welcome at the first launch only', async () => {
  await renderHook(() => useFirstLaunch(true));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith('/welcome'));

  await markWelcomeSeen();
  jest.clearAllMocks();
  await renderHook(() => useFirstLaunch(true));
  await Promise.resolve();
  expect(router.push).not.toHaveBeenCalled();
});

it('waits until the app is ready', async () => {
  await renderHook(() => useFirstLaunch(false));
  expect(router.push).not.toHaveBeenCalled();
});

it('says the creators are AI, and remembers it was read', async () => {
  await render(<WelcomeScreen />);
  expect(screen.getByText('Every creator here is AI')).toBeTruthy();
  expect(screen.getByText('AI-generated')).toBeTruthy();

  await fireEvent.press(screen.getByText('Terms and privacy'));
  expect(router.push).toHaveBeenCalledWith('/legal/terms');
  await fireEvent.press(screen.getByText('Got it'));
  expect(router.back).toHaveBeenCalled();
  await waitFor(async () => expect(await hasSeenWelcome()).toBe(true));
});

it('shows every section of the terms, marked as a draft', async () => {
  await render(<TermsScreen />);
  expect(screen.getByText(/Draft for the alpha/)).toBeTruthy();
  for (const section of TERMS) expect(screen.getByText(section.title)).toBeTruthy();
});

it('shows no contact address until one is set', async () => {
  await render(<ContactScreen />);
  expect(screen.getByText(/No contact address is set/)).toBeTruthy();
});
