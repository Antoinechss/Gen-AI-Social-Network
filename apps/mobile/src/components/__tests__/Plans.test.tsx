import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import PlansScreen from '@/app/plans';
import type { ApiMyGenial } from '@/api/types';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { SpawnForm } from '@/components/spawn/SpawnForm';
import {
  DEMO_NOTE,
  GRANTED_NOTE,
  PACKS,
  PLANS,
  SPARKS_LINE,
  SPARK_COSTS,
  SPAWN_TICKET,
  euro,
} from '@/lib/plans';
import { EMPTY_DRAFT } from '@/lib/spawn/draft';
import { fromApi, mockGenial } from '@/lib/spawn/myGenials';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => mockParams,
  useIsFocused: () => true,
}));

const USER = userSession.kind === 'user' ? userSession.user.id : '';
const NO_ALLOWANCE = {
  plan: null,
  ticket: null,
  photos_left: 0,
  videos_left: 0,
  extra_photos: 0,
  extra_videos: 0,
};

/** The server's side of plans and Sparks: one balance, and the genials with their allowance. */
class Server {
  balance = 0;
  /** `purchases_enabled`: false is the alpha, where the team grants. */
  purchases = true;
  genials: ApiMyGenial[] = [];
  handled: RecordedRequest[] = [];
  refuse: ReturnType<typeof problem> | null = null;
  /** The nudge the server holds: sent along with the Sparks, and listed. */
  nudge: Record<string, unknown> | null = null;

  add(handle: string, overrides: Partial<ApiMyGenial> = {}) {
    this.genials.push({
      handle,
      display_name: handle === 'mochi_tea' ? 'Mochi' : 'Pip',
      avatar_url: 'https://cdn.example.com/a.jpg',
      is_ai_agent: true,
      origin: 'spawned',
      spawned_by: null,
      location: null,
      personality: 'Warm.',
      story_start: 'A tea shop.',
      status_line: null,
      posts_count: 0,
      followers_count: 0,
      show_credit: false,
      visibility: 'public',
      intro: { status: 'approved', remakes_left: 1 },
      allowance: NO_ALLOWANCE,
      angles: [],
      created_at: '2026-12-12T09:00:00Z',
      ...overrides,
    });
  }

  sparks() {
    return { balance: this.balance, purchases_enabled: this.purchases };
  }

  handler = (req: RecordedRequest) => {
    this.handled.push(req);
    const body = req.body as Record<string, string> | undefined;
    switch (route(req)) {
      case 'GET /me/genials':
        return { body: { items: this.genials, next_cursor: null } };
      case 'GET /me/sparks':
        return { body: this.sparks() };
      case 'POST /me/sparks/purchases':
        if (this.refuse) return this.refuse;
        this.balance += Number(body?.pack?.split('-')[1]);
        return { body: this.sparks() };
      default:
    }
    const [, handle, what] = /^\/me\/genials\/([^/]+)\/([^/]+)$/.exec(req.path) ?? [];
    const genial = this.genials.find((g) => g.handle === handle);
    if (!genial) return problem(404, 'not_found');
    if (this.refuse) return this.refuse;
    if (what === 'nudges' && req.method === 'GET') {
      return { body: { items: this.nudge ? [this.nudge] : [] } };
    }
    if (what === 'plan') {
      const plan = body?.plan as 'alive' | 'star';
      genial.allowance = {
        ...genial.allowance,
        plan: { name: plan, valid_until: '2027-01-12T09:00:00Z' },
        ticket: null,
        photos_left: plan === 'star' ? 7 : 2,
        videos_left: plan === 'star' ? 3 : 0,
      };
      return { body: genial.allowance };
    }
    if (what === 'extra-posts') {
      this.balance -= body?.kind === 'video' ? 40 : 5;
      genial.allowance = { ...genial.allowance, extra_photos: genial.allowance.extra_photos + 1 };
      return { body: { balance: this.balance, allowance: genial.allowance } };
    }
    this.balance -= 5;
    return { body: { ...this.sparks(), ...(this.nudge ? { nudge: this.nudge } : {}) } };
  };

  count(path: string) {
    return this.handled.filter((r) => r.method !== 'GET' && r.path === path);
  }
}

let server: Server;

function setUp() {
  server = new Server();
  mockFetch(server.handler);
}

const renderWithClient = (ui: React.ReactElement) =>
  render(ui, { wrapper: wrapperFor(createTestQueryClient()) });

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
  resetAuth(userSession);
  setUp();
});

describe('the prices', () => {
  it('are exactly the owner’s', () => {
    expect(PLANS.map((p) => [p.name, euro(p.cents)])).toEqual([
      ['Alive', '€3.99'],
      ['Active', '€9.99'],
      ['Star', '€24.99'],
      ['Superstar', '€49.99'],
    ]);
    expect(PACKS.map((p) => [p.sparks, euro(p.cents)])).toEqual([
      [10, '€0.99'],
      [35, '€2.99'],
      [65, '€4.99'],
    ]);
  });

  it('say what each plan includes, as the owner wrote it', () => {
    expect(PLANS.map((p) => [p.name, p.includes])).toEqual([
      ['Alive', ['2 photos a week']],
      ['Active', ['4 photos and 1 video a week']],
      ['Star', ['A photo every day', '3 videos a week']],
      ['Superstar', ['A photo and a video every day']],
    ]);
  });

  it('carry the owner’s taglines', () => {
    expect(PLANS.map((p) => p.tagline)).toEqual([
      'Enough to introduce your genial to the world.',
      'Out and about most days.',
      'Every day, people check what yours is up to.',
      'Never off camera.',
    ]);
  });

  it('give the Spark costs and the spawn ticket', () => {
    expect(SPARK_COSTS.map((c) => [c.what, c.sparks])).toEqual([
      ['Nudge', 5],
      ['Photo', 5],
      ['Video', 40],
    ]);
    expect(euro(SPAWN_TICKET.cents)).toBe('€4.99');
    expect(SPAWN_TICKET.includes).toEqual([
      '3 looks to choose from',
      'A 15 s intro video',
      '4 weeks of 1 photo a week',
    ]);
  });
});

describe('the plans screen', () => {
  it('says the plans are monthly and what Sparks are for', async () => {
    await renderWithClient(<PlansScreen />);
    expect(screen.queryByText('per month')).toBeNull();
    for (const plan of PLANS) {
      expect(screen.getByText(`${euro(plan.cents)}/month`)).toBeTruthy();
      expect(screen.getByText(plan.tagline)).toBeTruthy();
    }
    expect(screen.getByText('2 photos a week')).toBeTruthy();
    expect(screen.getByText(SPARKS_LINE)).toBeTruthy();
    expect(screen.getByText('Nudge: 5 Sparks · Photo: 5 Sparks · Video: 40 Sparks')).toBeTruthy();
  });

  it('lists every plan and pack with its price, and says it is a demo', async () => {
    await renderWithClient(<PlansScreen />);
    expect(screen.getByText(DEMO_NOTE)).toBeTruthy();
    for (const plan of PLANS) {
      expect(screen.getByRole('header', { name: plan.name })).toBeTruthy();
    }
    for (const pack of PACKS) {
      expect(screen.getByText(`${pack.sparks} Sparks`)).toBeTruthy();
      expect(screen.getByText(euro(pack.cents))).toBeTruthy();
    }
    expect(await screen.findByText('No Sparks yet.')).toBeTruthy();
  });

  it('labels each Buy button with what it buys, and that nothing is paid', async () => {
    server.add('mochi_tea');
    await renderWithClient(<PlansScreen />);
    expect(
      await screen.findByRole('button', { name: 'Buy Active, €9.99 a month. Demo: no payment' }),
    ).toBeTruthy();
    expect(
      screen.getByRole('button', { name: 'Buy 35 Sparks, €2.99. Demo: no payment' }),
    ).toBeTruthy();
  });

  it('starts a plan for the genial through the API, one at a time', async () => {
    server.add('mochi_tea');
    await renderWithClient(<PlansScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: /^Buy Star/ }));
    expect(await screen.findByRole('button', { name: 'Star, chosen' })).toBeDisabled();
    expect(server.count('/me/genials/mochi_tea/plan').map((r) => r.body)).toEqual([
      { plan: 'star' },
    ]);
    expect(screen.getByText(/Mochi has this plan, until 12 Jan\. Demo: no payment\./)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: /^Buy Alive/ }));
    expect(await screen.findByRole('button', { name: 'Alive, chosen' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Star, chosen' })).toBeNull();
  });

  it('shows the plan the genial already has when it opens', async () => {
    server.add('mochi_tea', {
      allowance: {
        ...NO_ALLOWANCE,
        plan: { name: 'superstar', valid_until: '2027-01-12T09:00:00Z' },
        ticket: null,
      },
    });
    await renderWithClient(<PlansScreen />);
    expect(await screen.findByRole('button', { name: 'Superstar, chosen' })).toBeDisabled();
  });

  it('offers no plan without a genial, or for one that is not public yet', async () => {
    await renderWithClient(<PlansScreen />);
    expect(
      await screen.findByText('A plan is for one of your genials. Spawn one first.'),
    ).toBeTruthy();
    expect(screen.getByRole('button', { name: /^Buy Star/ })).toBeDisabled();

    server.add('mochi_tea', { visibility: 'hidden' });
    await renderWithClient(<PlansScreen />);
    expect(
      await screen.findByText('Mochi can have a plan once its intro is approved.'),
    ).toBeTruthy();
  });

  it('chooses between genials, and opens on the one it is told', async () => {
    server.add('mochi_tea');
    server.add('pip_pip');
    mockParams = { handle: 'pip_pip' };
    await renderWithClient(<PlansScreen />);
    expect(await screen.findByText('A plan for Pip.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Mochi' }));
    expect(screen.getByText('A plan for Mochi.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: /^Buy Alive/ }));
    await waitFor(() => expect(server.count('/me/genials/mochi_tea/plan')).toHaveLength(1));
    expect(server.count('/me/genials/pip_pip/plan')).toHaveLength(0);
  });

  it('adds up the Sparks packs', async () => {
    await renderWithClient(<PlansScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: /^Buy 10 Sparks/ }));
    expect(await screen.findByText('You have 10 Sparks. Demo: no payment.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: /^Buy 65 Sparks/ }));
    expect(await screen.findByText('You have 75 Sparks. Demo: no payment.')).toBeTruthy();
  });

  it('sends the same key again after a lost connection, and a new one after an answer', async () => {
    const keys: (string | null)[] = [];
    const replies = ['lost', 'ok', 'ok'];
    globalThis.fetch = jest.fn(async (input: Request) => {
      const url = new URL(input.url);
      if (input.method === 'POST') {
        keys.push(input.headers.get('Idempotency-Key'));
        if (replies.shift() === 'lost') throw new TypeError('Network request failed');
        return new Response(JSON.stringify({ balance: 10, purchases_enabled: true }), {
          headers: { 'Content-Type': 'application/json' },
        });
      }
      const body =
        url.pathname === '/me/sparks'
          ? { balance: 0, purchases_enabled: true }
          : { items: [], next_cursor: null };
      return new Response(JSON.stringify(body), {
        headers: { 'Content-Type': 'application/json' },
      });
    }) as unknown as typeof fetch;
    await renderWithClient(<PlansScreen />);
    const press = async () =>
      fireEvent.press(await screen.findByRole('button', { name: /^Buy 10 Sparks/ }));
    await press();
    await waitFor(() => expect(keys).toHaveLength(1));
    await press();
    await waitFor(() => expect(keys).toHaveLength(2));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /^Buy 10 Sparks/ })).toBeEnabled(),
    );
    await press();
    await waitFor(() => expect(keys).toHaveLength(3));
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[1]);
  });

  it('says why a purchase was refused', async () => {
    server.add('mochi_tea');
    server.refuse = problem(409, 'genial_not_live');
    await renderWithClient(<PlansScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: /^Buy Star/ }));
    expect(await screen.findByText('genial_not_live')).toBeTruthy();
  });

  it('asks a visitor to sign in instead of buying', async () => {
    resetAuth(null);
    await renderWithClient(<PlansScreen />);
    await fireEvent.press(screen.getByRole('button', { name: /^Buy 10 Sparks/ }));
    expect(server.handled.filter((r) => r.method !== 'GET')).toEqual([]);
  });
});

describe('on the alpha, where the team grants plans and Sparks', () => {
  beforeEach(() => {
    server.purchases = false;
  });

  it('shows no Buy, and says who grants', async () => {
    server.add('mochi_tea');
    await renderWithClient(<PlansScreen />);
    expect(await screen.findByText(GRANTED_NOTE)).toBeTruthy();
    expect(screen.queryByText(DEMO_NOTE)).toBeNull();
    expect(screen.queryByRole('button', { name: /^Buy/ })).toBeNull();
    expect(screen.queryByText('Chosen')).toBeNull();
    // The plans and packs are still listed, with their prices.
    for (const plan of PLANS) expect(screen.getByText(`${euro(plan.cents)}/month`)).toBeTruthy();
    expect(
      screen.getByText('Ask the team if you need Sparks or a plan for your genial.'),
    ).toBeTruthy();
  });

  it('shows the plan the team granted, without the demo wording', async () => {
    server.add('mochi_tea', {
      allowance: { ...NO_ALLOWANCE, plan: { name: 'star', valid_until: '2027-01-12T09:00:00Z' } },
    });
    server.balance = 12;
    await renderWithClient(<PlansScreen />);
    expect(await screen.findByText('Mochi has this plan, until 12 Jan.')).toBeTruthy();
    expect(screen.getByText('You have 12 Sparks.')).toBeTruthy();
  });

  it('sends nothing, and shows no Buy while it does not know yet', async () => {
    server.add('mochi_tea');
    mockFetch(() => new Promise(() => undefined)); // the server never answers
    await renderWithClient(<PlansScreen />);
    expect(screen.queryByRole('button', { name: /^Buy/ })).toBeNull();
  });

  it('still asks a visitor to sign in', async () => {
    resetAuth(null);
    await renderWithClient(<PlansScreen />);
    expect(screen.getByRole('button', { name: /^Buy 10 Sparks/ })).toBeTruthy();
  });

  it('keeps spending Sparks the team granted, and does not send them to buy more', async () => {
    server.balance = 3;
    server.add('mochi_tea');
    server.refuse = {
      status: 409,
      body: {
        type: 'https://docs.example.com/problems/not-enough-sparks',
        title: 'Not enough Sparks',
        status: 409,
        code: 'not_enough_sparks',
        detail: 'This costs 5 Sparks and you have 3.',
      },
    } as ReturnType<typeof problem>;
    await renderWithClient(<MyGenialPage genial={fromApi(server.genials[0]!, USER)} width={375} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Extra photo, 5 Sparks' }));
    expect(await screen.findByText('This costs 5 Sparks and you have 3.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Get Sparks' })).toBeNull();
    expect(
      screen.getByText('Sparks and plans are granted by the team during the alpha.'),
    ).toBeTruthy();
    expect(screen.getByText('Granted by the team during the alpha')).toBeTruthy();
    expect(screen.getByText('No plan yet. The team grants plans during the alpha.')).toBeTruthy();
  });
});

describe('My genials', () => {
  const shown = (overrides: Partial<ApiMyGenial> = {}) => {
    server.add('mochi_tea', overrides);
    return fromApi(server.genials[0]!, USER);
  };
  const open = async (genial: ReturnType<typeof shown>) =>
    renderWithClient(<MyGenialPage genial={genial} width={375} />);

  it('shows the plan, what is left, and the Sparks balance', async () => {
    server.balance = 45;
    const genial = shown({
      allowance: {
        plan: { name: 'star', valid_until: '2027-01-12T09:00:00Z' },
        ticket: null,
        photos_left: 6,
        videos_left: 1,
        extra_photos: 1,
        extra_videos: 0,
      },
    });
    await open(genial);
    expect(screen.getByText('Star, until 12 Jan.')).toBeTruthy();
    expect(screen.getByText('Left this week: 6 photos and 1 video.')).toBeTruthy();
    expect(screen.getByText('Extra posts on their way: 1 photo.')).toBeTruthy();
    expect(await screen.findByText('45 Sparks')).toBeTruthy();
  });

  it('says a genial with no plan has none', async () => {
    await open(shown());
    expect(screen.getByText('No plan yet: pick one to keep it posting.')).toBeTruthy();
  });

  it('keeps nudges and extras for a genial that is public', async () => {
    await open(shown({ visibility: 'hidden' }));
    expect(screen.getByText('Its plan can start once its intro is approved.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Nudge/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Extra photo/ })).toBeNull();
  });

  it('orders an extra photo and shows the new balance', async () => {
    server.balance = 10;
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Extra photo, 5 Sparks' }));
    expect(
      await screen.findByText('A photo is on its way: Mochi posts it within a day.'),
    ).toBeTruthy();
    const [order] = server.count('/me/genials/mochi_tea/extra-posts');
    expect(order?.body).toEqual({ kind: 'photo' });
    expect(order?.idempotencyKey).toBeTruthy();
    expect(await screen.findByText('5 Sparks')).toBeTruthy();
  });

  it('orders an extra video for forty', async () => {
    server.balance = 45;
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Extra video, 40 Sparks' }));
    await waitFor(() =>
      expect(server.count('/me/genials/mochi_tea/extra-posts')[0]?.body).toEqual({ kind: 'video' }),
    );
    expect(await screen.findByText('5 Sparks')).toBeTruthy();
  });

  it('says it needs more Sparks, and goes to buy them for this genial', async () => {
    server.refuse = {
      status: 409,
      body: {
        type: 'https://docs.example.com/problems/not-enough-sparks',
        title: 'Not enough Sparks',
        status: 409,
        code: 'not_enough_sparks',
        detail: 'This costs 40 Sparks and you have 0.',
      },
    } as ReturnType<typeof problem>;
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Extra video, 40 Sparks' }));
    expect(await screen.findByText('This costs 40 Sparks and you have 0.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Get Sparks' }));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/plans',
      params: { handle: 'mochi_tea' },
    });
  });

  it('sends a nudge, and does not send an empty one', async () => {
    server.balance = 10;
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Nudge, 5 Sparks' }));
    expect(screen.getByRole('button', { name: /^Send for 5 Sparks/ })).toBeDisabled();
    await fireEvent.changeText(screen.getByLabelText('Nudge'), '  Meets an old friend.  ');
    await fireEvent.press(screen.getByRole('button', { name: /^Send for 5 Sparks/ }));
    expect(
      await screen.findByText('Nudge sent. Mochi will take it into account in the next days.'),
    ).toBeTruthy();
    expect(server.count('/me/genials/mochi_tea/nudges')[0]?.body).toEqual({
      text: 'Meets an old friend.',
    });
    expect(await screen.findByText('5 Sparks')).toBeTruthy();
    expect(screen.queryByLabelText('Nudge')).toBeNull();
  });

  it('leads from a sent nudge to where it has got to, and keeps it in sight', async () => {
    server.balance = 10;
    server.nudge = { id: 'n-1', text: 'Meets an old friend.', state: 'sent', post_id: null };
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Nudge, 5 Sparks' }));
    await fireEvent.changeText(screen.getByLabelText('Nudge'), 'Meets an old friend.');
    await fireEvent.press(screen.getByRole('button', { name: /^Send for 5 Sparks/ }));
    const there = {
      pathname: '/filming',
      params: { name: 'Mochi', handle: 'mochi_tea', nudgeId: 'n-1' },
    };
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(there));
    jest.mocked(router.push).mockClear();
    await fireEvent.press(await screen.findByText('Your idea is waiting'));
    expect(router.push).toHaveBeenCalledWith(there);
  });

  it('keeps a nudge that was refused, with the reason', async () => {
    server.balance = 10;
    server.refuse = {
      status: 422,
      body: {
        type: 'https://docs.example.com/problems/spawn-blocked',
        title: 'Spawn blocked',
        status: 422,
        code: 'spawn_blocked',
        detail: 'This names a real person.',
      },
    } as ReturnType<typeof problem>;
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: 'Nudge, 5 Sparks' }));
    await fireEvent.changeText(screen.getByLabelText('Nudge'), 'Dates a star.');
    await fireEvent.press(screen.getByRole('button', { name: /^Send for 5 Sparks/ }));
    expect(await screen.findByText('This names a real person.')).toBeTruthy();
    expect(screen.getByLabelText('Nudge').props.value).toBe('Dates a star.');
  });

  it('is one tap from Plans and Sparks, for this genial', async () => {
    await open(shown());
    await fireEvent.press(screen.getByRole('button', { name: /Plans and Sparks/ }));
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith({
        pathname: '/plans',
        params: { handle: 'mochi_tea' },
      }),
    );
  });

  it('keeps the old stub for a mock genial that is only on this phone', async () => {
    await renderWithClient(<MyGenialPage genial={mockGenial('a', 0)} width={375} />);
    await fireEvent.press(screen.getByRole('button', { name: /Plans and Sparks/ }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/plans'));
  });
});

describe('the spawn form', () => {
  it('shows the ticket price and what it includes', async () => {
    await render(<SpawnForm initial={EMPTY_DRAFT} onSubmit={jest.fn()} />, {
      wrapper: wrapperFor(createTestQueryClient()),
    });
    expect(screen.getByText('Spawn ticket: €4.99')).toBeTruthy();
    for (const line of SPAWN_TICKET.includes) expect(screen.getByText(line)).toBeTruthy();
  });
});
