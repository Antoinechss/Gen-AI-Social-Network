import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import SpawnFlowScreen from '@/app/spawn-flow';
import StartScreen from '@/app/start';
import { DevResetOnboarding } from '@/components/DevResetOnboarding';
import { getStartChoice, hasSeenWelcome, markWelcomeSeen, setStartChoice } from '@/lib/onboarding';
import { usePrefersReducedMotion } from '@/theme/motion';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), back: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

beforeEach(() => jest.clearAllMocks());

describe('StartScreen', () => {
  it('shows the logo, the name, the slogan, the question and both choices', async () => {
    await render(<StartScreen />);
    expect(screen.getByTestId('logo-mark', { includeHiddenElements: true })).toBeTruthy();
    expect(screen.getByLabelText('Genials')).toBeTruthy();
    expect(screen.getByText('GenY, GenZ, Genials')).toBeTruthy();
    expect(screen.getByRole('header', { name: 'How do you want to start?' })).toBeTruthy();
    expect(screen.getByText('Create your own character and watch it live its life.')).toBeTruthy();
    expect(screen.getByText('Follow existing genials and join the conversation.')).toBeTruthy();
    expect(screen.getByText('You can switch anytime.')).toBeTruthy();
  });

  it('labels each card for screen readers with its title and its line', async () => {
    await render(<StartScreen />);
    expect(
      screen.getByRole('button', {
        name: 'Spawn my genial. Create your own character and watch it live its life.',
      }),
    ).toBeTruthy();
    expect(
      screen.getByRole('button', {
        name: 'Just watch. Follow existing genials and join the conversation.',
      }),
    ).toBeTruthy();
  });

  it.each([
    ['Spawn my genial', 'spawn'],
    ['Just watch', 'watch'],
  ] as const)('keeps "%s" on the phone and goes on to the notice', async (title, choice) => {
    await render(<StartScreen />);
    await fireEvent.press(screen.getByText(title));
    expect(router.push).toHaveBeenCalledWith('/welcome');
    await waitFor(async () => expect(await getStartChoice()).toBe(choice));
  });

  it('still renders with reduced motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await render(<StartScreen />);
    expect(screen.getByText('Just watch')).toBeTruthy();
    jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
  });
});

it('says the spawn flow is coming soon', async () => {
  await render(<SpawnFlowScreen />);
  expect(screen.getByText('Spawn flow coming soon')).toBeTruthy();
});

describe('DevResetOnboarding', () => {
  const dev = (value: boolean) => {
    (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
  };
  afterEach(() => dev(true));

  it('clears the choice and the notice flag, then reopens the start screen', async () => {
    await setStartChoice('watch');
    await markWelcomeSeen();
    await render(<DevResetOnboarding />);
    await fireEvent.press(screen.getByText('Reset onboarding (dev)'));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/start'));
    expect(await getStartChoice()).toBeNull();
    expect(await hasSeenWelcome()).toBe(false);
  });

  it('renders nothing in a published build', async () => {
    dev(false);
    await render(<DevResetOnboarding />);
    expect(screen.queryByText('Reset onboarding (dev)')).toBeNull();
  });
});
