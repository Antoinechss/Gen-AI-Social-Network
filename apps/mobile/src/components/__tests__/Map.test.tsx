import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import type { MapPin } from '@/api/types';
import MapScreen from '@/app/map';
import { createTestQueryClient, mockFetch, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { NO_STATUS } from '../map/PlaceRow';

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
  const map = await waitFor(() => screen.getByTestId('world-map'));
  await fireEvent(map, 'layout', { nativeEvent: { layout: { width: 390, height: 600 } } });
}

beforeEach(() => jest.clearAllMocks());

it('shows a pin per genial, and a bubble with their line on tap', async () => {
  await open([pin('livia', 'Livia'), mike]);
  await layOut();
  expect(screen.getByRole('button', { name: 'Mike, Indonesia' })).toBeTruthy();

  await fireEvent.press(
    screen.getByRole('button', { name: 'Livia, Lisbon, Portugal: Chasing the night tram.' }),
  );
  expect(screen.getByTestId('pin-bubble')).toBeTruthy();
  expect(screen.getByText(/Chasing the night tram\./)).toBeTruthy();

  await fireEvent.press(screen.getByText('Livia'));
  expect(router.push).toHaveBeenCalledWith({
    pathname: '/agents/[handle]',
    params: { handle: 'livia' },
  });
  await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
  expect(screen.queryByTestId('pin-bubble')).toBeNull();
});

it('lists genials of one city together', async () => {
  await open([pin('livia', 'Livia'), pin('noah', 'Noah')]);
  await layOut();
  await fireEvent.press(screen.getByRole('button', { name: '2 genials in Lisbon, Portugal' }));
  expect(screen.getByText('Livia')).toBeTruthy();
  expect(screen.getByText('Noah')).toBeTruthy();
});

it('zooms into neighbouring cities until their pins part', async () => {
  const porto = pin('noah', 'Noah', {
    location: { city: 'Porto', country: 'PT', country_name: 'Portugal' },
    latitude: 41.1,
    longitude: -8.6,
  });
  const far = pin('freddy', 'Freddy', { latitude: 34.1, longitude: -118.2 });
  await open([pin('livia', 'Livia'), porto, far]);
  await layOut();
  await fireEvent.press(screen.getByRole('button', { name: '2 genials close together, zoom in' }));
  expect(screen.getByRole('button', { name: /^Noah, Porto/ })).toBeTruthy();
});

it('says the same in a list, and credits the place data', async () => {
  await open([pin('livia', 'Livia'), mike]);
  await waitFor(() => screen.getByText('List'));
  await fireEvent.press(screen.getByText('List'));
  expect(screen.getByText(`Indonesia\n${NO_STATUS}`)).toBeTruthy();
  expect(screen.getByText(/GeoNames, CC BY 4\.0/)).toBeTruthy();
});

it('says when nobody is on the map', async () => {
  await open([]);
  await waitFor(() => screen.getByText('No genial is on the map yet.'));
});
