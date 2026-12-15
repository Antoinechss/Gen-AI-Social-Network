import type { ComponentProps } from 'react';
import { fireEvent, render, screen } from '@testing-library/react-native';
import * as Haptics from 'expo-haptics';

import { BottomNav } from '../brand/BottomNav';

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/lib/spawn/myGenials', () => ({ useOwnedGenials: () => [] }));

const routes = ['index', 'explore', 'activity', 'me'].map((name) => ({
  key: `${name}-key`,
  name,
}));

async function show(index: number) {
  const emit = jest.fn(() => ({ defaultPrevented: false }));
  const navigateToTab = jest.fn();
  const props = {
    state: { index, routes },
    emitter: { emit },
    navigateToTab,
  } as unknown as ComponentProps<typeof BottomNav>;
  await render(<BottomNav {...props} />);
  return { emit, navigateToTab };
}

beforeEach(() => jest.clearAllMocks());

it('announces a tap on the tab you are on, so its list can scroll to the top', async () => {
  const { emit, navigateToTab } = await show(1);
  await fireEvent.press(screen.getByRole('tab', { name: 'Explore' }));
  expect(emit).toHaveBeenCalledWith({
    type: 'tabPress',
    target: 'explore-key',
    canPreventDefault: true,
  });
  expect(navigateToTab).not.toHaveBeenCalled();
  expect(Haptics.selectionAsync).not.toHaveBeenCalled();
});

it('goes to another tab with a tick', async () => {
  const { navigateToTab } = await show(1);
  await fireEvent.press(screen.getByRole('tab', { name: 'Activity' }));
  expect(navigateToTab).toHaveBeenCalledWith('activity-key');
  expect(Haptics.selectionAsync).toHaveBeenCalledTimes(1);
});
