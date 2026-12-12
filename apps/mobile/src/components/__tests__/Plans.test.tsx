import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import PlansScreen from '@/app/plans';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { SpawnForm } from '@/components/spawn/SpawnForm';
import {
  DEMO_NOTE,
  PACKS,
  PLANS,
  SPARKS_LINE,
  SPARK_COSTS,
  SPAWN_TICKET,
  euro,
  usePlans,
} from '@/lib/plans';
import { EMPTY_DRAFT } from '@/lib/spawn/draft';
import { mockGenial } from '@/lib/spawn/myGenials';
import { createTestQueryClient, wrapperFor } from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

beforeEach(() => {
  jest.clearAllMocks();
  usePlans.setState({ plan: null, sparks: 0, loaded: false });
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

describe('the screen', () => {
  it('says the plans are monthly and what Sparks are for', async () => {
    await render(<PlansScreen />);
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
    await render(<PlansScreen />);
    expect(screen.getByText(DEMO_NOTE)).toBeTruthy();
    for (const plan of PLANS) {
      expect(screen.getByRole('header', { name: plan.name })).toBeTruthy();
      expect(screen.getByText(`${euro(plan.cents)}/month`)).toBeTruthy();
    }
    for (const pack of PACKS) {
      expect(screen.getByText(`${pack.sparks} Sparks`)).toBeTruthy();
      expect(screen.getByText(euro(pack.cents))).toBeTruthy();
    }
    expect(screen.getByText('No Sparks yet.')).toBeTruthy();
  });

  it('labels each Buy button with what it buys, and that nothing is paid', async () => {
    await render(<PlansScreen />);
    expect(
      screen.getByRole('button', { name: 'Buy Active, €9.99 a month. Demo: no payment' }),
    ).toBeTruthy();
    expect(
      screen.getByRole('button', { name: 'Buy 35 Sparks, €2.99. Demo: no payment' }),
    ).toBeTruthy();
  });

  it('records a plan on the phone, one at a time, and charges nothing', async () => {
    await render(<PlansScreen />);
    await fireEvent.press(screen.getByRole('button', { name: /^Buy Star/ }));
    expect(usePlans.getState().plan).toBe('star');
    expect(screen.getByRole('button', { name: 'Star, chosen' })).toBeDisabled();
    expect(screen.getAllByText(/Your choice on this phone\. Demo: no payment\./)).toHaveLength(1);
    await fireEvent.press(screen.getByRole('button', { name: /^Buy Alive/ }));
    expect(usePlans.getState().plan).toBe('alive');
    expect(screen.queryByRole('button', { name: 'Star, chosen' })).toBeNull();
  });

  it('adds up the Sparks packs', async () => {
    await render(<PlansScreen />);
    await fireEvent.press(screen.getByRole('button', { name: /^Buy 10 Sparks/ }));
    await fireEvent.press(screen.getByRole('button', { name: /^Buy 65 Sparks/ }));
    expect(usePlans.getState().sparks).toBe(75);
    expect(screen.getByText('You have 75 Sparks on this phone. Demo: no payment.')).toBeTruthy();
  });

  it('keeps the choice, and brings it back', async () => {
    await render(<PlansScreen />);
    await fireEvent.press(screen.getByRole('button', { name: /^Buy Active/ }));
    await fireEvent.press(screen.getByRole('button', { name: /^Buy 35 Sparks/ }));
    usePlans.setState({ plan: null, sparks: 0, loaded: false });
    await usePlans.getState().hydrate();
    expect(usePlans.getState()).toMatchObject({ plan: 'active', sparks: 35, loaded: true });
  });

  it('shows the saved choice when it opens', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('plans.demo.v1', JSON.stringify({ plan: 'superstar', sparks: 10 }));
    await render(<PlansScreen />);
    expect(await screen.findByRole('button', { name: 'Superstar, chosen' })).toBeDisabled();
    expect(screen.getByText('You have 10 Sparks on this phone. Demo: no payment.')).toBeTruthy();
  });

  it('ignores a saved choice it cannot read', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('plans.demo.v1', JSON.stringify({ plan: 'platinum', sparks: -4 }));
    await usePlans.getState().hydrate();
    expect(usePlans.getState()).toMatchObject({ plan: null, sparks: 0 });
    store.__store.set('plans.demo.v1', 'not json');
    usePlans.setState({ loaded: false });
    await usePlans.getState().hydrate();
    expect(usePlans.getState().loaded).toBe(true);
  });
});

it('is one tap from My genials', async () => {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <MyGenialPage genial={mockGenial('a', 0)} width={375} />
    </Wrapper>,
  );
  await fireEvent.press(screen.getByRole('button', { name: /Plans and Sparks/ }));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith('/plans'));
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
