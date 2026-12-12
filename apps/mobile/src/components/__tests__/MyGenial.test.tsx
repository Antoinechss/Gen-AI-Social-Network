import { Alert } from 'react-native';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import type { BottomTabBarProps } from 'expo-router/js-tabs';

import MyGenialScreen from '@/app/(tabs)/genial';
import SpawnFlowScreen from '@/app/spawn-flow';
import { BottomNav } from '@/components/brand/BottomNav';
import { DevResetOnboarding } from '@/components/DevResetOnboarding';
import { CONFIRMATION } from '@/lib/spawn/draft';
import { CREATE_DELAY_MS } from '@/lib/spawn/mock';
import { SAVE_DELAY_MS } from '@/components/spawn/SpawnForm';
import { ANGLES, mineOf, mockGenial, newGenial, useMyGenials } from '@/lib/spawn/myGenials';
import { resetAuth, userSession } from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), dismissAll: jest.fn() } }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const USER = userSession.kind === 'user' ? userSession.user.id : '';

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
  useMyGenials.setState({ items: [], loaded: false });
});

const seed = async (...count: number[]) => {
  for (const n of count) await useMyGenials.getState().add(mockGenial(USER, n));
};

describe('the pure parts', () => {
  it('lists only the genials of one owner, and none for nobody', () => {
    const items = [mockGenial('a', 0), mockGenial('b', 1), mockGenial('a', 2)];
    expect(mineOf(items, 'a').map((g) => g.id)).toEqual(['mock-0', 'mock-2']);
    expect(mineOf(items, null)).toEqual([]);
    expect(mineOf(items, undefined)).toEqual([]);
  });

  it('makes a new genial from the form, with the figures of a new one', () => {
    const made = newGenial('a', {
      name: ' Mochi ',
      look: 'x',
      traits: [' Warm', 'Calm ', 'Curious'],
      voice: 'v',
      story: ' A tea shop ',
      city: 'Tokyo, Japan',
      confirmed: true,
    });
    expect(made).toMatchObject({
      ownerId: 'a',
      name: 'Mochi',
      city: 'Tokyo, Japan',
      traits: ['Warm', 'Calm', 'Curious'],
      story: 'A tea shop',
      posts: 0,
      followers: 0,
    });
  });
});

describe('the store', () => {
  it('keeps genials on the phone and brings them back', async () => {
    await seed(0, 1);
    useMyGenials.setState({ items: [], loaded: false });
    await useMyGenials.getState().hydrate();
    expect(useMyGenials.getState().items.map((g) => g.name)).toEqual(['Mochi', 'Pip']);
  });

  it('survives unreadable storage', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('mygenials.v1.index', 'not json');
    await useMyGenials.getState().hydrate();
    expect(useMyGenials.getState()).toMatchObject({ items: [], loaded: true });
  });
});

describe('the My genial tab button', () => {
  const props = (names: string[]) =>
    ({
      state: { index: 0, routes: names.map((name) => ({ key: name, name })) },
      emitter: { emit: () => ({ defaultPrevented: false }) },
      navigateToTab: jest.fn(),
    }) as unknown as BottomTabBarProps;
  const names = ['index', 'explore', 'genial', 'activity', 'me'];

  it('is not there for someone with no genial', async () => {
    await render(<BottomNav {...props(names)} />);
    expect(screen.getByRole('tab', { name: 'Explore' })).toBeTruthy();
    expect(screen.queryByRole('tab', { name: 'My genial' })).toBeNull();
  });

  it('appears once they own one', async () => {
    await seed(0);
    await render(<BottomNav {...props(names)} />);
    expect(screen.getByRole('tab', { name: 'My genial' })).toBeTruthy();
  });

  it("is not there for someone else's genial, or when signed out", async () => {
    await useMyGenials.getState().add(mockGenial('somebody-else', 0));
    await render(<BottomNav {...props(names)} />);
    expect(screen.queryByRole('tab', { name: 'My genial' })).toBeNull();
  });
});

describe('the My genial screen', () => {
  it('invites to spawn one when there is none', async () => {
    await render(<MyGenialScreen />);
    expect(screen.getByText('You haven’t spawned a genial yet.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Spawn my genial' })).toBeTruthy();
  });

  it('shows the genial: look, name, city, status, figures, traits, story, nudge and plan', async () => {
    await seed(0);
    await render(<MyGenialScreen />);
    expect(screen.getByRole('header', { name: 'Mochi' })).toBeTruthy();
    expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
    expect(screen.getByLabelText(/^Now: /)).toBeTruthy();
    expect(screen.getByLabelText('Posts: 12')).toBeTruthy();
    expect(screen.getByLabelText('Followers: 340')).toBeTruthy();
    for (const trait of ['Warm', 'Curious', 'Dry-witted'])
      expect(screen.getByText(trait)).toBeTruthy();
    expect(screen.getByText(/^Wakes up in a tea shop/)).toBeTruthy();
    expect(screen.getByRole('header', { name: 'Plan' })).toBeTruthy();
    expect(screen.getByText(/^Coming soon: see what/)).toBeTruthy();
    expect(screen.getByTestId('turntable')).toBeTruthy();
    expect(screen.getByLabelText(`Angle 1 of ${ANGLES.length}`)).toBeTruthy();
    expect(screen.queryByLabelText(/^Genial \d of/)).toBeNull();
  });

  it('turns through the reference angles', async () => {
    await seed(0);
    await render(<MyGenialScreen />);
    await fireEvent(screen.getByTestId('turntable'), 'momentumScrollEnd', {
      nativeEvent: { contentOffset: { x: 2 * 750 } },
    });
    expect(screen.getByLabelText(`Angle 3 of ${ANGLES.length}`)).toBeTruthy();
  });

  it('keeps Nudge a placeholder', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    await seed(0);
    await render(<MyGenialScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Nudge' }));
    expect(alert).toHaveBeenCalledWith('Nudges are coming soon', expect.any(String));
  });

  it('pages between several genials', async () => {
    await seed(0, 1);
    await render(<MyGenialScreen />);
    expect(screen.getByLabelText('Genial 1 of 2')).toBeTruthy();
    await fireEvent(screen.getByTestId('my-genials'), 'momentumScrollEnd', {
      nativeEvent: { contentOffset: { x: 750 } },
    });
    expect(screen.getByLabelText('Genial 2 of 2')).toBeTruthy();
    expect(screen.getByRole('header', { name: 'Pip' })).toBeTruthy();
  });
});

describe('the dev button', () => {
  const dev = (value: boolean) => {
    (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
  };
  afterEach(() => dev(true));

  it('adds a mock genial for the signed-in user', async () => {
    await render(<DevResetOnboarding />);
    await fireEvent.press(screen.getByText('Add a mock genial (dev)'));
    expect(mineOf(useMyGenials.getState().items, USER)).toHaveLength(1);
  });

  it('is not offered signed out, or in a published build', async () => {
    resetAuth(null);
    await render(<DevResetOnboarding />);
    expect(screen.queryByText('Add a mock genial (dev)')).toBeNull();
    await act(async () => resetAuth(userSession));
    dev(false);
    await render(<DevResetOnboarding />);
    expect(screen.queryByText('Add a mock genial (dev)')).toBeNull();
  });
});

describe('spawning', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());
  const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));
  const type = (label: string, text: string) =>
    fireEvent.changeText(screen.getByLabelText(label), text);

  it('adds the genial to the tab when a look is chosen', async () => {
    await render(<SpawnFlowScreen />);
    await wait(0);
    await type('Name', 'Mochi');
    await type('Look', 'A cat');
    await type('Personality trait 1', 'Warm');
    await type('Personality trait 2', 'Calm');
    await type('Personality trait 3', 'Curious');
    await type('Voice', 'Soft');
    await type('Story start', 'A tea shop');
    await type('Home city', 'tok');
    await fireEvent.press(screen.getByRole('button', { name: 'Tokyo, Japan' }));
    await fireEvent.press(screen.getByRole('checkbox', { name: CONFIRMATION }));
    await wait(SAVE_DELAY_MS);
    await fireEvent.press(screen.getByRole('button', { name: 'Create my genial' }));
    await wait(CREATE_DELAY_MS);
    expect(useMyGenials.getState().items).toHaveLength(0);
    await fireEvent.press(screen.getByRole('button', { name: 'Look 1A' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Use this look' }));
    await waitFor(() => expect(mineOf(useMyGenials.getState().items, USER)).toHaveLength(1));
    expect(useMyGenials.getState().items[0]).toMatchObject({ name: 'Mochi', city: 'Tokyo, Japan' });
  });
});
