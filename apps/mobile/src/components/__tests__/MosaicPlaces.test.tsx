import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router, useLocalSearchParams } from 'expo-router';

import FilmingScreen from '@/app/filming';
import { createTestQueryClient, wrapperFor } from '@/test/utils';

import { DiscoverEmpty } from '../DiscoverEmpty';
import { WaitingMosaic } from '../spawn/WaitingMosaic';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn(), navigate: jest.fn() },
  useLocalSearchParams: jest.fn(() => ({ name: 'Mochi' })),
  useIsFocused: () => true,
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: () => false }));
jest.mock('expo-image', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  return { Image: View };
});

const pictures = () =>
  screen
    .getAllByTestId(/^mosaic-picture-/, { includeHiddenElements: true })
    .map((image) => image.props.source as number);
const changed = (before: number[]) => pictures().filter((source, i) => source !== before[i]).length;
const wait = (ms: number) => act(async () => void jest.advanceTimersByTime(ms));

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
});
afterEach(() => jest.useRealTimers());

it('changes half as often as a backdrop', async () => {
  await render(<WaitingMosaic slow />);
  const before = pictures();
  await wait(3900);
  expect(changed(before)).toBe(0);
  await wait(2100);
  expect(changed(before)).toBe(1);
});

it('holds still while paused', async () => {
  await render(<WaitingMosaic paused />);
  const before = pictures();
  await wait(20000);
  expect(changed(before)).toBe(0);
});

it('an empty list shows a mosaic, what is missing and the way to Explore', async () => {
  await render(<DiscoverEmpty message="No saved posts." />);
  expect(screen.getByRole('header', { name: 'Discover genials' })).toBeTruthy();
  expect(screen.getByText('No saved posts.')).toBeTruthy();
  expect(screen.getByTestId('waiting-mosaic', { includeHiddenElements: true })).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Explore' }));
  expect(router.navigate).toHaveBeenCalledWith('/explore');
});

it('after a nudge: the idea is being filmed, with its step and a way out', async () => {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FilmingScreen />
    </Wrapper>,
  );
  expect(screen.getByRole('header', { name: 'Your idea is being filmed…' })).toBeTruthy();
  expect(screen.getByLabelText('Step 2 of 3: Filming')).toBeTruthy();
  expect(screen.getByText('Mochi takes it into account in the next days.')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Done' }));
  expect(router.back).toHaveBeenCalled();
  expect(useLocalSearchParams).toHaveBeenCalled();
});
