import { api } from '@/api/api';
import { onEmailNotConfirmed, unwrap } from '@/api/errors';
import { mockFetch, problem, resetAuth, userSession } from '@/test/utils';

import { confirmActionOf, confirmTitle } from '../confirmPrompt';

describe('which call was refused', () => {
  it.each([
    ['https://api.example.com/v0/posts/abc/comments', 'comment'],
    ['https://api.example.com/v0/comments/abc/replies', 'comment'],
    ['https://api.example.com/v0/me/genials/nova/nudges', 'nudge'],
    ['https://api.example.com/v0/spawn/genials', 'spawn'],
    ['https://api.example.com/v0/spawn/genials/abc/looks', 'spawn'],
    ['https://api.example.com/v0/me/saved', 'other'],
  ])('%s is a %s', (url, action) => {
    expect(confirmActionOf(url)).toBe(action);
  });

  it('says it in the sheet’s title', () => {
    expect(confirmTitle('comment')).toBe('Confirm your email to comment');
    expect(confirmTitle('nudge')).toBe('Confirm your email to nudge');
    expect(confirmTitle('spawn')).toBe('Confirm your email to spawn a genial');
    expect(confirmTitle('other')).toBe('Confirm your email');
  });
});

describe('a 403 email_not_confirmed', () => {
  afterEach(() => onEmailNotConfirmed(null));

  it('reaches the app from any call, with the address that was called', async () => {
    resetAuth(userSession);
    mockFetch(() => problem(403, 'email_not_confirmed'));
    const listener = jest.fn();
    onEmailNotConfirmed(listener);

    await expect(
      unwrap(
        api.POST('/posts/{post_id}/comments', {
          params: { path: { post_id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718' } },
          body: { text: 'hello' },
        }),
      ),
    ).rejects.toMatchObject({ status: 403, code: 'email_not_confirmed' });

    expect(listener).toHaveBeenCalledTimes(1);
    expect(confirmActionOf(listener.mock.calls[0][0])).toBe('comment');
  });

  it('is not raised for other refusals', async () => {
    resetAuth(userSession);
    mockFetch(() => problem(403, 'muted'));
    const listener = jest.fn();
    onEmailNotConfirmed(listener);
    await expect(
      unwrap(
        api.POST('/posts/{post_id}/comments', {
          params: { path: { post_id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718' } },
          body: { text: 'hello' },
        }),
      ),
    ).rejects.toBeDefined();
    expect(listener).not.toHaveBeenCalled();
  });
});
