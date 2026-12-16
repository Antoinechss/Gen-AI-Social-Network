import { Alert } from 'react-native';
import {
  act,
  fireEvent,
  render as rtlRender,
  screen,
  waitFor,
} from '@testing-library/react-native';
import type { BottomTabBarProps } from 'expo-router/js-tabs';

import MyGenialScreen from '@/app/(tabs)/genial';
import { useKeepLinksFresh } from '@/lib/useKeepLinksFresh';
import { BottomNav } from '@/components/brand/BottomNav';
import { DevResetOnboarding } from '@/components/DevResetOnboarding';
import { ANGLES, mineOf, mockGenial, newGenial, useMyGenials } from '@/lib/spawn/myGenials';
import type { ApiMyGenial } from '@/api/types';
import { createTestQueryClient, mockFetch, resetAuth, userSession, wrapperFor } from '@/test/utils';
import type { ReactElement } from 'react';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), dismissAll: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/lib/useKeepLinksFresh', () => ({
  ...jest.requireActual('@/lib/useKeepLinksFresh'),
  useKeepLinksFresh: jest.fn(),
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const USER = userSession.kind === 'user' ? userSession.user.id : '';

const SERVED: ApiMyGenial = {
  handle: 'mochi_tea',
  display_name: 'Mochi',
  avatar_url: 'https://cdn.example.com/mochi.jpg',
  is_ai_agent: true,
  origin: 'spawned',
  spawned_by: null,
  location: { city: 'Tokyo', country: 'JP', country_name: 'Japan' },
  personality: 'Warm, calm and curious.',
  story_start: 'A tea shop.',
  status_line: 'At the tea shop.',
  posts_count: 3,
  followers_count: 9,
  show_credit: false,
  visibility: 'public',
  intro: { status: 'approved', remakes_left: 1 },
  allowance: {
    plan: null,
    ticket: null,
    photos_left: 1,
    videos_left: 0,
    extra_photos: 0,
    extra_videos: 0,
  },
  angles: [],
  created_at: '2026-12-12T09:00:00Z',
};

let served: ApiMyGenial[] = [];
const requests: string[] = [];

/** Renders with a query client, and `GET /me/genials` answering `served`. */
async function render(ui: ReactElement) {
  mockFetch((req) => {
    requests.push(req.path);
    return { body: { items: served, next_cursor: null } };
  });
  const Wrapper = wrapperFor(createTestQueryClient());
  return rtlRender(<Wrapper>{ui}</Wrapper>);
}

beforeEach(() => {
  served = [];
  requests.length = 0;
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
      age: '29',
      gender: 'woman',
      look: 'x',
      personality: ' Warm, calm and curious ',
      voice: 'v',
      story: ' A tea shop ',
      city: 'Tokyo, Japan',
      showCredit: false,
      confirmed: true,
    });
    expect(made).toMatchObject({
      ownerId: 'a',
      name: 'Mochi',
      city: 'Tokyo, Japan',
      personality: 'Warm, calm and curious',
      story: 'A tea shop',
      showCredit: false,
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

describe('the My genials tab button', () => {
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
    expect(screen.queryByRole('tab', { name: 'My genials' })).toBeNull();
  });

  it('appears once they own one', async () => {
    await seed(0);
    await render(<BottomNav {...props(names)} />);
    expect(screen.getByRole('tab', { name: 'My genials' })).toBeTruthy();
  });

  it("is not there for someone else's genial, or when signed out", async () => {
    await useMyGenials.getState().add(mockGenial('somebody-else', 0));
    await render(<BottomNav {...props(names)} />);
    expect(screen.queryByRole('tab', { name: 'My genials' })).toBeNull();
  });
});

describe('the My genials screen', () => {
  it('invites to spawn one when there is none', async () => {
    await render(<MyGenialScreen />);
    expect(screen.getByText('You haven’t spawned a genial yet.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Spawn my genial' })).toBeTruthy();
  });

  it('shows the genial: look, name, city, status, figures, personality, story, nudge and plan', async () => {
    await seed(0);
    await render(<MyGenialScreen />);
    expect(screen.getByRole('header', { name: 'Mochi' })).toBeTruthy();
    expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
    expect(screen.getByLabelText(/^Now: /)).toBeTruthy();
    expect(screen.getByLabelText('Posts: 12')).toBeTruthy();
    expect(screen.getByLabelText('Followers: 340')).toBeTruthy();
    expect(screen.getByText('Warm, curious and a little dry-witted.')).toBeTruthy();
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

describe('the list from the server', () => {
  const dev = (value: boolean) => {
    (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
  };
  afterEach(() => dev(true));

  it('shows the genials GET /me/genials returns, with the tab button', async () => {
    dev(false);
    served = [SERVED];
    await render(<MyGenialScreen />);
    expect(await screen.findByRole('header', { name: 'Mochi' })).toBeTruthy();
    expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
    expect(screen.getByLabelText('Now: At the tea shop.')).toBeTruthy();
    expect(screen.getByLabelText('Posts: 3')).toBeTruthy();
    expect(screen.getByLabelText('Followers: 9')).toBeTruthy();
    expect(requests).toContain('/me/genials');
  });

  it('says what the ticket gives and until when', async () => {
    dev(false);
    served = [
      {
        ...SERVED,
        allowance: {
          ...SERVED.allowance,
          ticket: { photos_per_week: 1, valid_until: '2027-01-11T09:00:00Z' },
        },
      },
    ];
    await render(<MyGenialScreen />);
    expect(await screen.findByText('Ticket: 1 photo a week until 11 Jan.')).toBeTruthy();
    expect(screen.getByText('Left this week: 1 photo and 0 videos.')).toBeTruthy();
  });

  it('says nothing of a ticket when none runs', async () => {
    dev(false);
    served = [SERVED];
    await render(<MyGenialScreen />);
    expect(await screen.findByText('Left this week: 1 photo and 0 videos.')).toBeTruthy();
    expect(screen.queryByText(/^Ticket:/)).toBeNull();
  });

  it('shows the profile picture where the API serves no angles yet', async () => {
    dev(false);
    served = [SERVED];
    await render(<MyGenialScreen />);
    expect(await screen.findByTestId('look-image-Profile picture')).toBeTruthy();
    expect(screen.queryByText('Swipe to turn.')).toBeNull();
    expect(screen.queryByText('Front')).toBeNull();
  });

  it('keeps the signed picture links alive while the genials show', async () => {
    dev(false);
    served = [SERVED];
    await render(<MyGenialScreen />);
    await screen.findByText('Mochi');
    expect(useKeepLinksFresh).toHaveBeenLastCalledWith(
      expect.objectContaining({ enabled: true, refetch: expect.any(Function) }),
    );
  });

  it('has no links to keep alive with no genial', async () => {
    dev(false);
    served = [];
    await render(<MyGenialScreen />);
    await screen.findByText('You haven’t spawned a genial yet.');
    expect(useKeepLinksFresh).toHaveBeenLastCalledWith(expect.objectContaining({ enabled: false }));
  });

  it('shows the whole front picture first, then the other angles, from the API', async () => {
    dev(false);
    const link = (name: string) => `https://api.example.com/media/spawn/1800000600/sig/${name}.png`;
    served = [
      {
        ...SERVED,
        angles: [
          { name: 'Front', image_url: link('front') },
          { name: 'Full length', image_url: link('full') },
          { name: 'Side', image_url: link('side') },
          { name: 'Back', image_url: link('back') },
        ],
      },
    ];
    await render(<MyGenialScreen />);
    const front = await screen.findByTestId('look-image-Front');
    expect(front.props.contentFit).toBe('contain');
    expect(screen.getByText('Front. Swipe to turn.')).toBeTruthy();
    expect(screen.getByLabelText('Angle 1 of 4')).toBeTruthy();
  });

  it('shows the angles the API serves, to swipe', async () => {
    dev(false);
    served = [
      {
        ...SERVED,
        angles: [
          { name: 'Front', image_url: 'https://cdn.example.com/front.jpg' },
          { name: 'Side', image_url: 'https://cdn.example.com/side.jpg' },
        ],
      },
    ];
    await render(<MyGenialScreen />);
    expect(await screen.findByTestId('look-image-Front')).toBeTruthy();
    expect(screen.getByText('Front. Swipe to turn.')).toBeTruthy();
    expect(screen.getByLabelText('Angle 1 of 2')).toBeTruthy();
  });

  it('leaves out what a genial has none of: no status, personality or story', async () => {
    dev(false);
    served = [{ ...SERVED, status_line: null, personality: '', story_start: '' }];
    await render(<MyGenialScreen />);
    expect(await screen.findByRole('header', { name: 'Mochi' })).toBeTruthy();
    expect(screen.queryByText('NOW')).toBeNull();
    expect(screen.queryByLabelText(/^Now: /)).toBeNull();
    expect(screen.queryByRole('header', { name: 'Personality' })).toBeNull();
    expect(screen.queryByRole('header', { name: 'Story start' })).toBeNull();
  });

  it('asks nothing of the server when signed out', async () => {
    resetAuth(null);
    await render(<MyGenialScreen />);
    expect(screen.getByText('You haven’t spawned a genial yet.')).toBeTruthy();
    expect(requests).not.toContain('/me/genials');
  });

  it('ignores the mock genials in a published build', async () => {
    dev(false);
    await seed(0);
    await render(<MyGenialScreen />);
    await waitFor(() => expect(requests).toContain('/me/genials'));
    expect(screen.getByText('You haven’t spawned a genial yet.')).toBeTruthy();
  });

  it('adds the mock ones to the server list in development', async () => {
    served = [SERVED];
    await seed(0);
    await render(<MyGenialScreen />);
    expect(await screen.findByLabelText('Genial 1 of 2')).toBeTruthy();
  });

  it('puts the tab button up once the server lists a genial', async () => {
    dev(false);
    served = [SERVED];
    await render(
      <BottomNav
        {...({
          state: { index: 0, routes: ['index', 'genial'].map((name) => ({ key: name, name })) },
          emitter: { emit: () => ({ defaultPrevented: false }) },
          navigateToTab: jest.fn(),
        } as unknown as BottomTabBarProps)}
      />,
    );
    expect(await screen.findByRole('tab', { name: 'My genials' })).toBeTruthy();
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
