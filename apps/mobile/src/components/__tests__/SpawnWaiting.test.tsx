import { act, render, screen } from '@testing-library/react-native';

import type { Spawn } from '@/api/types';
import { usePrefersReducedMotion } from '@/theme/motion';

import { SpawnWaiting } from '../spawn/SpawnWaiting';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('expo-image', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  return { Image: View };
});

const spawn = (over: Partial<Spawn> = {}) =>
  ({
    name: 'Mochi',
    status: 'creating',
    step: 'drawing_looks',
    chosen_look_id: null,
    ...over,
  }) as Spawn;

const pictures = () =>
  screen
    .getAllByTestId(/^mosaic-picture-/, { includeHiddenElements: true })
    .map((image) => image.props.source as number);
const transitions = () =>
  screen
    .getAllByTestId(/^mosaic-picture-/, { includeHiddenElements: true })
    .map((image) => image.props.transition as number);
const changed = (before: number[]) => pictures().filter((source, i) => source !== before[i]).length;
const wait = (ms: number) => act(async () => void jest.advanceTimersByTime(ms));

beforeEach(() => {
  jest.useFakeTimers();
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
});
afterEach(() => jest.useRealTimers());

it('changes one block at a time, with a cross-fade', async () => {
  await render(<SpawnWaiting spawn={spawn()} />);
  const before = pictures();
  await wait(1900);
  expect(changed(before)).toBe(0);
  await wait(1100);
  expect(changed(before)).toBe(1);
  expect(new Set(transitions())).toEqual(new Set([700]));
});

it('changes without a fade, and less often, under Reduce Motion', async () => {
  jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
  await render(<SpawnWaiting spawn={spawn()} />);
  const before = pictures();
  await wait(4900);
  expect(changed(before)).toBe(0);
  await wait(1100);
  expect(changed(before)).toBe(1);
  expect(new Set(transitions())).toEqual(new Set([0]));
});

it.each([
  [{ step: 'queued' }, 'Step 1 of 4: Looks'],
  [{ step: 'making_voices' }, 'Step 2 of 4: Voice'],
  [{ step: 'queued', chosen_look_id: 'x' }, 'Step 2 of 4: Voice'],
  [{ status: 'spawning', step: 'setting_up' }, 'Step 3 of 4: Intro'],
] as const)('shows where %p is', async (over, label) => {
  await render(<SpawnWaiting spawn={spawn(over)} />);
  expect(screen.getByLabelText(label)).toBeTruthy();
  for (const name of ['Looks', 'Voice', 'Intro', 'Ready'])
    expect(screen.getByText(name)).toBeTruthy();
});

it('has pictures in the folder, of a kind the app picks up', () => {
  // Jest runs from apps/mobile. No Node types in the app, hence the shape given here.
  const fs = jest.requireActual<{ readdirSync: (path: string) => string[] }>('fs');
  const files = fs.readdirSync('assets/waiting');
  expect(files.filter((name) => /\.(png|jpe?g|webp)$/i.test(name)).length).toBeGreaterThan(1);
});
