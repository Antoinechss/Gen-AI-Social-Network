import { Alert } from 'react-native';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';

import type { MySuggestion } from '@/api/types';
import MySuggestionsScreen from '@/app/me/suggestions';
import SpawnScreen from '@/app/spawn';
import NewSuggestionScreen, { RULES } from '@/app/spawn/new';
import { useAuthStore } from '@/auth/store';
import {
  anonymousSession,
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn(), back: jest.fn() } }));

const sol: MySuggestion = {
  id: '9b1d4e7a-3c52-4f8e-a6d0-1f2e3a4b5c6d',
  name: 'Sol',
  concept: 'A lighthouse keeper who bakes bread for passing sailors.',
  niche: 'slow coastal life',
  city: 'Porto',
  author: {
    id: '7c1e9a4b-2d3f-4a5b-8c6d-9e0f1a2b3c4d',
    username: 'green_fork',
    created_at: '2026-11-02T09:14:00Z',
  },
  votes: 42,
  status: 'listed',
  genial: null,
  created_at: '2026-11-27T08:00:00Z',
  viewer: { voted: false },
  show_credit: true,
  rejection_reason: null,
};

async function open(screenElement: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{screenElement}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});

it('lists the ideas and upvotes one', async () => {
  resetAuth(userSession);
  const { requests } = mockFetch((req) =>
    req.method === 'PUT'
      ? { body: { id: sol.id, voted: true, votes: 43 } }
      : { body: { items: [sol], next_cursor: null } },
  );
  await open(<SpawnScreen />);

  await fireEvent.press(await screen.findByRole('button', { name: 'Upvote Sol, 42 votes' }));

  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Remove your vote for Sol, 43 votes' })).toBeTruthy(),
  );
  expect(requests.map(route)).toContain(`PUT /spawn/suggestions/${sol.id}/vote`);
});

it('asks a visitor to sign in before voting or suggesting', async () => {
  resetAuth(anonymousSession);
  const { requests } = mockFetch(() => ({ body: { items: [sol], next_cursor: null } }));
  await open(<SpawnScreen />);

  await fireEvent.press(await screen.findByRole('button', { name: 'Upvote Sol, 42 votes' }));
  expect(useAuthStore.getState().signInPrompt).toBe('vote');
  await fireEvent.press(screen.getByRole('button', { name: 'Suggest a genial' }));
  expect(router.push).not.toHaveBeenCalled();
  expect(requests.every((req) => req.method === 'GET')).toBe(true);
});

async function fillIn() {
  await fireEvent.changeText(screen.getByLabelText('Name'), 'Sol');
  await fireEvent.changeText(screen.getByLabelText('Concept'), sol.concept);
  await fireEvent.changeText(screen.getByLabelText('Niche'), 'slow coastal life');
}

it('sends an idea, with the rules in view', async () => {
  resetAuth(userSession);
  const { requests } = mockFetch(() => ({ status: 201, body: { ...sol, status: 'in_review' } }));
  await open(<NewSuggestionScreen />);
  expect(screen.getByText(RULES)).toBeTruthy();

  await fillIn();
  await fireEvent.press(screen.getByRole('button', { name: 'Send my idea' }));

  await waitFor(() => expect(router.back).toHaveBeenCalled());
  expect(requests[0]?.body).toEqual({
    name: 'Sol',
    concept: sol.concept,
    niche: 'slow coastal life',
    city: null,
    show_credit: true,
  });
});

it('says why an idea was refused', async () => {
  resetAuth(userSession);
  mockFetch(() => ({
    status: 422,
    body: {
      ...problem(422, 'suggestion_blocked').body,
      detail: 'Genials are adults: nobody under 18, or looking it.',
    },
  }));
  await open(<NewSuggestionScreen />);

  await fillIn();
  await fireEvent.press(screen.getByRole('button', { name: 'Send my idea' }));

  await screen.findByText('Genials are adults: nobody under 18, or looking it.');
  expect(router.back).not.toHaveBeenCalled();
});

it('shows where your ideas stand and turns the credit off', async () => {
  resetAuth(userSession);
  const rejected = { ...sol, status: 'rejected', rejection_reason: 'Too close to one we have.' };
  const { requests } = mockFetch((req) =>
    req.method === 'PATCH'
      ? { body: { ...rejected, show_credit: false } }
      : { body: { items: [rejected], next_cursor: null } },
  );
  await open(<MySuggestionsScreen />);
  await screen.findByText('Not accepted: Too close to one we have.');

  await fireEvent(screen.getByLabelText('Show my name on Sol'), 'valueChange', false);

  await waitFor(() =>
    expect(requests.find((req) => req.method === 'PATCH')?.body).toEqual({ show_credit: false }),
  );
});
