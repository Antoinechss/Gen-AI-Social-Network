import { render } from '@testing-library/react-native';

import TabsLayout from '@/app/(tabs)/_layout';
import { usePrefersReducedMotion } from '@/theme/motion';

let screenOptions: { animation?: string } | undefined;
jest.mock('expo-router/js-tabs', () => ({
  Tabs: Object.assign(
    (props: { screenOptions: { animation?: string } }) => {
      screenOptions = props.screenOptions;
      return null;
    },
    { Screen: () => null },
  ),
}));
jest.mock('@/lib/spawn/myGenials', () => ({ useMyGenials: () => jest.fn() }));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

it('cross-fades between tabs', async () => {
  await render(<TabsLayout />);
  expect(screenOptions?.animation).toBe('fade');
});

it('cuts between tabs when the OS asks to reduce motion', async () => {
  jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
  await render(<TabsLayout />);
  expect(screenOptions?.animation).toBe('none');
});
