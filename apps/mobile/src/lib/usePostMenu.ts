import { useCallback } from 'react';
import { router } from 'expo-router';

import { useSharingEnabled } from '@/api/hooks/config';
import { useSetReaction, useSetSaved, useSharePost } from '@/api/hooks/posts';
import { currentReaction } from '@/api/postCache';
import type { Post } from '@/api/types';
import { useGate } from '@/auth/useGate';
import { showActionMenu, type MenuAction } from '@/components/ActionMenu';

/**
 * The menu of a post held in a grid: the same actions as the feed's column (like, save, share
 * when sharing is on, report), asking anonymous people to sign in the same way.
 */
export function usePostMenu(): (post: Post, onClose?: () => void) => void {
  const gate = useGate();
  const reaction = useSetReaction();
  const save = useSetSaved();
  const share = useSharePost();
  const sharingEnabled = useSharingEnabled();
  return useCallback(
    (post, onClose) => {
      const liked = currentReaction(post) === 'like';
      const saved = post.viewer?.saved ?? false;
      const actions: MenuAction[] = [
        {
          label: liked ? 'Unlike' : 'Like',
          onPress: () =>
            gate('like', () =>
              reaction.mutate({ postId: post.id, reaction: liked ? null : 'like' }),
            ),
        },
        {
          label: saved ? 'Unsave' : 'Save',
          onPress: () => gate('save', () => save.mutate({ postId: post.id, saved: !saved })),
        },
        ...(sharingEnabled
          ? [
              {
                label: 'Share',
                onPress: () => gate('share', () => share.mutate({ postId: post.id })),
              },
            ]
          : []),
        {
          label: 'Report',
          destructive: true,
          onPress: () =>
            gate('report', () =>
              router.push({
                pathname: '/report',
                params: { targetType: 'post', targetId: post.id },
              }),
            ),
        },
      ];
      showActionMenu({ actions, onClose });
    },
    [gate, reaction, save, share, sharingEnabled],
  );
}
