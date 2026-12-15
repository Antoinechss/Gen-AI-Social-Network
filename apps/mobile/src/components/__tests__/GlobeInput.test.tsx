import { StyleSheet } from 'react-native';
import { act, render, screen } from '@testing-library/react-native';
import { GestureHandlerRootView, State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';

import type { MapPin } from '@/api/types';
import { createInput, Globe } from '@/components/map/Globe';
import { START } from '@/lib/map/globe';
import type { Motion } from '@/lib/map/motion';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));
jest.mock('@/components/map/Earth', () => ({ Earth: () => null }));
jest.mock('@/components/map/Starfield', () => ({ Starfield: () => null }));

const SIZE = { width: 400, height: 400 };
type S = Parameters<Parameters<typeof createInput>[0]>[0] extends (s: infer T) => unknown
  ? T
  : never;

function setup() {
  const motion = { grab: jest.fn(), release: jest.fn() } as unknown as Motion;
  const updates: ((state: S) => S)[] = [];
  const input = createInput((next) => void updates.push(next as never), motion);
  const draw = () => jest.advanceTimersByTime(20);
  const apply = (state: S) => updates.reduce((acc, update) => update(acc), state);
  return { motion, input, updates, draw, apply };
}

const state = { view: START, tier: 'rest', size: SIZE } as unknown as S;

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

describe('the globe takes its input from gesture-handler', () => {
  it('stops what the globe was doing when a turn begins, and says it is being dragged', () => {
    const { motion, input, apply } = setup();
    input.begin();
    expect(motion.grab).toHaveBeenCalledTimes(1);
    expect(apply(state)).toMatchObject({ tier: 'drag' });
  });

  it('draws the moves of a frame once, however many came', () => {
    const { input, updates, draw, apply } = setup();
    input.begin();
    updates.length = 0;
    input.turn(5, 0, 1);
    input.turn(5, 0, 1);
    input.turn(5, 0, 1);
    expect(updates).toHaveLength(0);
    draw();
    expect(updates).toHaveLength(1);
    expect(apply(state).view).not.toEqual(START);
  });

  it('flings with the speed the finger had, in points per millisecond', () => {
    const { motion, input } = setup();
    input.begin();
    input.end(2000, -500, true);
    expect(motion.release).toHaveBeenCalledWith(2, -0.5);
  });

  it('does not fling after a pinch, or a cancelled gesture', () => {
    const a = setup();
    a.input.begin();
    a.input.zoom(1.2);
    a.input.end(2000, 0, true);
    expect(a.motion.release).toHaveBeenCalledWith(0, 0);

    const b = setup();
    b.input.begin();
    b.input.turn(3, 3, 2);
    b.input.end(2000, 0, true);
    expect(b.motion.release).toHaveBeenCalledWith(0, 0);

    const c = setup();
    c.input.begin();
    c.input.end(2000, 0, false);
    expect(c.motion.release).toHaveBeenCalledWith(0, 0);
  });

  it('lets go only when the last of the turn and the pinch has ended', () => {
    const { motion, input } = setup();
    input.begin();
    input.begin();
    expect(motion.grab).toHaveBeenCalledTimes(1);
    input.end(0, 0, false);
    expect(motion.release).not.toHaveBeenCalled();
    input.end(0, 0, false);
    expect(motion.release).toHaveBeenCalledTimes(1);
  });
});

const PIN = {
  agent: { handle: 'nova', display_name: 'Nova', avatar_url: 'https://cdn.example.com/a.jpg' },
  location: { city: 'Rome', country: 'IT', country_name: 'Italy' },
  latitude: 41.9,
  longitude: 12.5,
  status: null,
} as unknown as MapPin;

it('the globe turns when a finger is dragged on it (wired to the real recognisers)', async () => {
  await render(
    <GestureHandlerRootView style={{ flex: 1 }}>
      <Globe pins={[PIN]} />
    </GestureHandlerRootView>,
  );
  await act(async () =>
    screen.getByTestId('globe').props.onLayout({ nativeEvent: { layout: SIZE } }),
  );
  const where = () =>
    StyleSheet.flatten(screen.getByRole('button', { name: /Nova, Rome, Italy/ }).props.style).left;
  const before = where();
  await act(async () => {
    fireGestureHandler(getByGestureTestId('globe:pan'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, changeX: 0, changeY: 0, numberOfPointers: 1 },
      { state: State.ACTIVE, changeX: 40, changeY: 0, numberOfPointers: 1 },
      { state: State.END, velocityX: 0, velocityY: 0 },
    ] as never);
    jest.advanceTimersByTime(40);
  });
  // The pin moved with the globe.
  expect(where()).not.toBe(before);
});
