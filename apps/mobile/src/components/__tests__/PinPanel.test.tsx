import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { GestureHandlerRootView, State } from 'react-native-gesture-handler';
import { fireGestureHandler, getByGestureTestId } from 'react-native-gesture-handler/jest-utils';

import type { MapPin } from '@/api/types';
import { panelHeights } from '@/lib/map/panel';
import { getAnimatedStyle } from 'react-native-reanimated';

import { usePrefersReducedMotion } from '@/theme/motion';

import { PinPanel } from '../map/PinPanel';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));
jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const pin: MapPin = {
  agent: {
    handle: 'nova',
    display_name: 'Nova',
    avatar_url: 'https://cdn.example.com/nova.jpg',
    is_ai_agent: true,
    origin: 'house',
  },
  location: { city: 'Lisbon', country: 'PT', country_name: 'Portugal' },
  latitude: 38.7,
  longitude: -9.1,
  status: { text: 'Chasing the night tram.', updated_at: '2026-11-27T07:30:00Z' },
};

const HEIGHT = 700;

function panel(onClose = jest.fn()) {
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <PinPanel pins={[pin]} containerHeight={HEIGHT} onClose={onClose} />
    </GestureHandlerRootView>
  );
}
const snaps = panelHeights(HEIGHT);
const styleOf = getAnimatedStyle as unknown as (element: unknown) => { height: number };
const heightNow = () => styleOf(screen.getByTestId('pin-bubble')).height;

async function drag(translationY: number, velocityY = 0) {
  await act(async () => {
    fireGestureHandler(getByGestureTestId('pin-panel-drag'), [
      { state: State.BEGAN },
      { state: State.ACTIVE, translationY: 0 },
      { state: State.ACTIVE, translationY },
      { state: State.END, translationY, velocityY },
    ] as never);
  });
}

beforeEach(() => {
  jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
});

describe('the pin panel', () => {
  it('opens small, with the genial in it', async () => {
    await render(panel());
    expect(heightNow()).toBe(snaps.small);
    expect(screen.getByText('Nova')).toBeTruthy();
    expect(screen.getByText(/Chasing the night tram/)).toBeTruthy();
  });

  it('is frosted glass over the globe', async () => {
    await render(panel());
    expect(screen.getByTestId('blur-surface')).toBeTruthy();
  });

  it('is dragged up to the half height, and on to full', async () => {
    await render(panel());
    await drag(-(snaps.half - snaps.small));
    expect(heightNow()).toBe(snaps.half);

    await drag(-(snaps.full - snaps.half));
    expect(heightNow()).toBe(snaps.full);
  });

  it('comes to rest on the nearest height, and goes back down', async () => {
    await render(panel());
    await drag(-(snaps.half - snaps.small) + 15);
    expect(heightNow()).toBe(snaps.half);
    await drag(snaps.half - snaps.small, 0);
    expect(heightNow()).toBe(snaps.small);
  });

  it('can be set to a height by a screen reader', async () => {
    await render(panel());
    const handle = screen.getByLabelText('Panel height');
    await fireEvent(handle, 'accessibilityAction', { nativeEvent: { actionName: 'increment' } });
    expect(heightNow()).toBe(snaps.half);
    await fireEvent(handle, 'accessibilityAction', { nativeEvent: { actionName: 'decrement' } });
    expect(heightNow()).toBe(snaps.small);
  });

  it('closes from its button', async () => {
    const onClose = jest.fn();
    await render(panel(onClose));
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
