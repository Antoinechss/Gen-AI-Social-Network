import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';
import { State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';

import type { MapPin } from '@/api/types';
import MapScreen from '@/app/map';
import { createTestQueryClient, mockFetch, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { SUN_EVERY_MS } from '../map/Globe';
import { NO_STATUS } from '../map/PlaceRow';

let mockReduceMotion = true;
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: () => mockReduceMotion }));
jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const pin = (handle: string, name: string, over: Partial<MapPin> = {}): MapPin => ({
  agent: {
    handle,
    display_name: name,
    avatar_url: `https://cdn.example.com/${handle}.jpg`,
    is_ai_agent: true,
    origin: 'house',
  },
  location: { city: 'Lisbon', country: 'PT', country_name: 'Portugal' },
  latitude: 38.7,
  longitude: -9.1,
  status: { text: 'Chasing the night tram.', updated_at: '2026-11-27T07:30:00Z' },
  ...over,
});

const mike = pin('mike', 'Mike', {
  location: { city: null, country: 'ID', country_name: 'Indonesia' },
  latitude: -2.5,
  longitude: 118,
  status: null,
});

async function open(items: MapPin[]) {
  resetAuth(userSession);
  mockFetch(() => ({ status: 200, body: { items } }));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <MapScreen />
    </Wrapper>,
  );
}

async function layOut() {
  const globe = await waitFor(() => screen.getByTestId('globe'));
  await fireEvent(globe, 'layout', { nativeEvent: { layout: { width: 390, height: 640 } } });
}

// These tests draw a whole globe, many times over where it moves: a loaded CI runner is
// several times slower than a laptop.
jest.setTimeout(60_000);

beforeEach(() => {
  jest.clearAllMocks();
  mockReduceMotion = true;
});

const LIVIA = 'Livia, Lisbon: Chasing the night tram.';

it('shows a pin in front of the globe, and a bubble with their line on tap', async () => {
  await open([pin('livia', 'Livia')]);
  await layOut();

  await fireEvent.press(screen.getByRole('button', { name: LIVIA }));
  expect(screen.getByTestId('pin-bubble')).toBeTruthy();
  await fireEvent.press(screen.getByText('Livia'));
  expect(router.push).toHaveBeenCalledWith({
    pathname: '/agents/[handle]',
    params: { handle: 'livia' },
  });
  await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
  expect(screen.queryByTestId('pin-bubble')).toBeNull();
});

it('reaches a genial on the far side by name, and turns the globe to them', async () => {
  await open([pin('livia', 'Livia'), mike]);
  await layOut();

  await fireEvent.press(screen.getByRole('button', { name: 'Mike, Indonesia, on the far side' }));

  expect(screen.getByTestId('pin-bubble')).toBeTruthy();
  expect(screen.getByText(new RegExp(NO_STATUS.replace('.', '\\.')))).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Mike, Indonesia' })).toBeTruthy();
  expect(screen.getByRole('button', { name: `${LIVIA}, on the far side` })).toBeTruthy();
});

it('lists genials of one city together', async () => {
  await open([pin('livia', 'Livia'), pin('noah', 'Noah')]);
  await layOut();
  await fireEvent.press(screen.getByRole('button', { name: '2 genials in Lisbon' }));
  expect(screen.getByText('Livia')).toBeTruthy();
  expect(screen.getByText('Noah')).toBeTruthy();
});

it('zooms into neighbouring cities until their pins part', async () => {
  const porto = pin('noah', 'Noah', {
    location: { city: 'Porto', country: 'PT', country_name: 'Portugal' },
    latitude: 41.1,
    longitude: -8.6,
  });
  await open([pin('livia', 'Livia'), porto]);
  await layOut();
  await fireEvent.press(screen.getByRole('button', { name: '2 genials close together, zoom in' }));
  expect(screen.getByRole('button', { name: /^Noah, Porto/ })).toBeTruthy();
});

it('draws the panel flat while the globe is moved under it, and as glass when it stops', async () => {
  jest.useFakeTimers({ now: new Date('2026-12-04T06:00:00Z') });
  await open([pin('livia', 'Livia')]);
  await layOut();
  await fireEvent.press(screen.getByRole('button', { name: LIVIA }));
  expect(screen.queryByTestId('panel-flat')).toBeNull();

  // Glass is drawn again for every frame of what is behind it: not while the globe moves.
  await act(async () => {
    fireGestureHandler(getByGestureTestId('globe:pan'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, changeX: 0, changeY: 0, numberOfPointers: 1 },
      { state: State.ACTIVE, changeX: 40, changeY: 0, numberOfPointers: 1 },
    ] as never);
    jest.advanceTimersByTime(40);
  });
  expect(screen.getByTestId('panel-flat')).toBeTruthy();

  await act(async () => {
    fireGestureHandler(getByGestureTestId('globe:pan'), [
      { state: State.END, velocityX: 0, velocityY: 0 },
    ] as never);
  });
  await act(async () => {
    jest.advanceTimersByTime(2000);
  });
  expect(screen.queryByTestId('panel-flat')).toBeNull();
  jest.useRealTimers();
});

it('draws borders and the night, has no list, and credits the data', async () => {
  await open([pin('livia', 'Livia')]);
  await layOut();
  expect(screen.getByTestId('globe-borders')).toBeTruthy();
  expect(screen.getAllByTestId('globe-night')).toHaveLength(3);
  expect(screen.queryByText('List')).toBeNull();
  expect(screen.getByText(/GeoNames, CC BY 4\.0/)).toBeTruthy();
});

it('moves the shadow as time passes', async () => {
  jest.useFakeTimers({ now: new Date('2026-12-04T06:00:00Z') });
  await open([pin('livia', 'Livia')]);
  await layOut();
  const shadow = () => screen.getAllByTestId('globe-night')[0]?.props.d as string;
  const before = shadow();

  // The clock jumps an hour and the sun is read once. Stepping through that hour would
  // also run every animation frame in it, some 225 000, too slow for a CI runner.
  jest.setSystemTime(new Date('2026-12-04T07:00:00Z'));
  await act(async () => {
    jest.advanceTimersByTime(SUN_EVERY_MS);
  });

  expect(shadow()).not.toBe(before);
  jest.useRealTimers();
});

it('says when nobody is on the map', async () => {
  await open([]);
  await waitFor(() => screen.getByText('No genial is on the map yet.'));
});

describe('with motion', () => {
  beforeEach(() => {
    mockReduceMotion = false;
    jest.useFakeTimers({ now: new Date('2026-12-04T06:00:00Z') });
  });
  afterEach(() => jest.useRealTimers());

  const advance = (ms: number) =>
    act(async () => {
      jest.advanceTimersByTime(ms);
    });
  const grid = () => screen.getByTestId('globe-graticule').props.d as string;

  it('turns to a tapped pin, then opens its bubble', async () => {
    await open([pin('livia', 'Livia'), mike]);
    await layOut();
    const before = grid();

    await fireEvent.press(screen.getByRole('button', { name: 'Mike, Indonesia, on the far side' }));
    expect(screen.queryByTestId('pin-bubble')).toBeNull(); // still turning

    await advance(2000);
    expect(grid()).not.toBe(before);
    expect(screen.getByTestId('pin-bubble')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Mike, Indonesia' })).toBeTruthy();
  });

  it('turns by itself after a while, and stops while a bubble is open', async () => {
    await open([pin('livia', 'Livia')]);
    await layOut();
    const start = grid();

    await advance(1500);
    expect(grid()).toBe(start); // nobody touched it, but not yet
    await advance(5000);
    const turning = grid();
    expect(turning).not.toBe(start);
    expect(screen.getByTestId('globe-borders')).toBeTruthy(); // the glide still has borders

    await fireEvent.press(screen.getByRole('button', { name: /^Livia, Lisbon/ }));
    await advance(1000);
    const shown = grid();
    await advance(10_000);
    expect(grid()).toBe(shown); // it stays put while you read

    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    await advance(2000);
    expect(grid()).toBe(shown); // and waits a few seconds after you close it
    await advance(6000);
    expect(grid()).not.toBe(shown);
  });

  it('pulses each pin, and shows a dot until zoomed in, then the face', async () => {
    await open([pin('livia', 'Livia')]);
    await layOut();
    expect(screen.getByTestId('pin-pulse')).toBeTruthy();
    // Zoomed out the pin is a dot; zoomed in, the face is drawn.
    expect(screen.queryByTestId('pin-face')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Zoom in' }));
    expect(screen.queryByTestId('pin-face')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Zoom in' }));
    expect(screen.getByTestId('pin-face')).toBeTruthy();
  });

  it('draws the sky, the halo, the grid and the line between day and night', async () => {
    await open([pin('livia', 'Livia')]);
    await layOut();
    expect(screen.getByTestId('globe-halo')).toBeTruthy();
    expect(screen.getByTestId('globe-terminator')).toBeTruthy();
    expect(grid().length).toBeGreaterThan(100);
  });
});

describe('with reduced motion', () => {
  it('keeps still: no pulse, and it never turns by itself', async () => {
    jest.useFakeTimers({ now: new Date('2026-12-04T06:00:00Z') });
    await open([pin('livia', 'Livia')]);
    await layOut();
    const start = screen.getByTestId('globe-graticule').props.d;
    expect(screen.queryByTestId('pin-pulse')).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(30_000);
    });
    expect(screen.getByTestId('globe-graticule').props.d).toBe(start);
    jest.useRealTimers();
  });
});

it('has a sky of 150 to 250 stars, a few of which twinkle', () => {
  const { STARS, TWINKLE_EVERY } = jest.requireActual('../map/Starfield');
  expect(STARS).toBeGreaterThanOrEqual(150);
  expect(STARS).toBeLessThanOrEqual(250);
  expect(Math.floor(STARS / TWINKLE_EVERY)).toBeGreaterThan(5);
  expect(Math.floor(STARS / TWINKLE_EVERY)).toBeLessThan(25);
});
