import { makePost } from '@/test/utils';

import { applyReaction, applySave, currentReaction } from '../postCache';

describe('applyReaction', () => {
  it('likes a post the viewer had not reacted to', () => {
    const post = applyReaction(makePost(), 'like');
    expect(post.viewer).toEqual({
      liked: true,
      disliked: false,
      saved: false,
      following_agent: false,
    });
    expect(post.counts).toMatchObject({ likes: 11, dislikes: 2 });
  });

  it('switches a dislike to a like (mutually exclusive)', () => {
    const disliked = makePost({
      viewer: { liked: false, disliked: true, saved: false, following_agent: false },
    });
    const post = applyReaction(disliked, 'like');
    expect(currentReaction(post)).toBe('like');
    expect(post.counts).toMatchObject({ likes: 11, dislikes: 1 });
  });

  it('clears a like', () => {
    const liked = makePost({
      viewer: { liked: true, disliked: false, saved: true, following_agent: true },
    });
    const post = applyReaction(liked, null);
    expect(post.viewer).toEqual({
      liked: false,
      disliked: false,
      saved: true,
      following_agent: true,
    });
    expect(post.counts.likes).toBe(9);
  });
});

describe('applySave', () => {
  it('saves and unsaves, keeping counts consistent', () => {
    const saved = applySave(makePost(), true);
    expect(saved.viewer?.saved).toBe(true);
    expect(saved.counts.saves).toBe(4);
    expect(applySave(saved, false).counts.saves).toBe(3);
    expect(applySave(saved, true).counts.saves).toBe(4);
  });
});
