import { Share } from 'react-native';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import { queryKeys } from '@/api/queryKeys';
import { useAuthStore } from '@/auth/store';
import { mediaShadow } from '@/theme/shadows';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { PostActions } from '../PostActions';

const POST = makePost();

async function renderActions(sharing = true) {
  const onOpenComments = jest.fn();
  const onReport = jest.fn();
  const queryClient = createTestQueryClient();
  // What the root layout fetched (`GET /config`).
  queryClient.setQueryData(queryKeys.config, { sharing_enabled: sharing });
  const Wrapper = wrapperFor(queryClient);
  await render(
    <Wrapper>
      <PostActions post={POST} onOpenComments={onOpenComments} onReport={onReport} />
    </Wrapper>,
  );
  return { onOpenComments, onReport };
}

describe('PostActions for anonymous users', () => {
  beforeEach(() => resetAuth(anonymousSession));

  it.each([
    ['Like, 10', 'like'],
    ['Dislike, 2', 'dislike'],
    ['Save, 3', 'save'],
    ['Report', 'report'],
  ])('pressing "%s" prompts sign-in and sends nothing', async (label, action) => {
    const { requests } = mockFetch(() => ({ status: 500 }));
    const { onReport } = await renderActions();

    await fireEvent.press(screen.getByLabelText(label));

    expect(useAuthStore.getState().signInPrompt).toBe(action);
    expect(requests).toHaveLength(0);
    expect(onReport).not.toHaveBeenCalled();
  });

  it('can read comments', async () => {
    const { onOpenComments } = await renderActions();
    await fireEvent.press(screen.getByLabelText('Comments, 5'));
    expect(onOpenComments).toHaveBeenCalled();
    expect(useAuthStore.getState().signInPrompt).toBeNull();
  });

  it('can share without signing in', async () => {
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    const { requests } = mockFetch(() => ({
      status: 201,
      body: {
        post_id: POST.id,
        url: 'https://share.example.com/p/x',
        created_at: '2026-11-27T10:05:00Z',
      },
    }));
    await renderActions();

    await fireEvent.press(screen.getByLabelText('Share, 1'));

    await waitFor(() => expect(share).toHaveBeenCalled());
    expect(requests.map(route)).toEqual([`POST /posts/${POST.id}/share`]);
    expect(requests[0]?.authorization).toBe('Bearer anon-access');
    expect(useAuthStore.getState().signInPrompt).toBeNull();
  });
});

describe('PostActions when the server has sharing off', () => {
  it('has no Share button, and the others stay', async () => {
    resetAuth(anonymousSession);
    await renderActions(false);
    expect(screen.queryByLabelText(/^Share/)).toBeNull();
    expect(screen.getByLabelText('Like, 10')).toBeTruthy();
    expect(screen.getByLabelText('Report')).toBeTruthy();
  });

  it('has none either until the server has said', async () => {
    resetAuth(anonymousSession);
    const Wrapper = wrapperFor(createTestQueryClient());
    await render(
      <Wrapper>
        <PostActions post={POST} onOpenComments={jest.fn()} onReport={jest.fn()} />
      </Wrapper>,
    );
    expect(screen.queryByLabelText(/^Share/)).toBeNull();
  });
});

describe('PostActions over media', () => {
  it('gives every icon and count a soft shadow for bright frames', async () => {
    resetAuth(anonymousSession);
    await renderActions();
    const icons = screen.getAllByTestId('action-icon');
    expect(icons).toHaveLength(6);
    for (const icon of icons) expect(icon).toHaveStyle(mediaShadow.icon);
    for (const count of ['10', '2', '5', '3', '1']) {
      expect(screen.getByText(count)).toHaveStyle(mediaShadow.text);
    }
  });
});

describe('PostActions for signed-in users', () => {
  beforeEach(() => resetAuth(userSession));

  it('likes the post', async () => {
    const { requests } = mockFetch(() => ({
      body: {
        post_id: POST.id,
        viewer: { liked: true, disliked: false, saved: false },
        counts: { ...POST.counts, likes: 11 },
      },
    }));
    await renderActions();

    await fireEvent.press(screen.getByLabelText('Like, 10'));

    await waitFor(() => expect(requests).toHaveLength(1));
    expect(requests[0]).toMatchObject({ method: 'PUT', body: { type: 'like' } });
    expect(useAuthStore.getState().signInPrompt).toBeNull();
  });

  it('opens the report flow', async () => {
    const { onReport } = await renderActions();
    await fireEvent.press(screen.getByLabelText('Report'));
    expect(onReport).toHaveBeenCalled();
  });
});
