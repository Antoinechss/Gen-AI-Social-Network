import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import ConfirmPromptScreen from '@/app/confirm-prompt';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), replace: jest.fn() },
  useLocalSearchParams: () => mockParams,
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

beforeEach(() => jest.clearAllMocks());

it('says what needs the code, and leads to the code screen', async () => {
  mockParams = { action: 'comment' };
  await render(<ConfirmPromptScreen />);
  expect(screen.getByRole('header', { name: 'Confirm your email to comment' })).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Confirm email' }));
  expect(router.replace).toHaveBeenCalledWith('/confirm-email');
});

it('closes with Not now', async () => {
  mockParams = { action: 'spawn' };
  await render(<ConfirmPromptScreen />);
  expect(screen.getByText('Confirm your email to spawn a genial')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Not now' }));
  expect(router.back).toHaveBeenCalled();
});
