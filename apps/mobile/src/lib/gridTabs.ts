import type { Post } from '@/api/types';

/** The tabs of an agent's grid. The feed opened from it shows the same posts. */
export const GRID_TABS = [
  { key: 'posts', label: 'Posts' },
  { key: 'videos', label: 'Videos' },
  { key: 'images', label: 'Images' },
] as const;

export type GridTab = (typeof GRID_TABS)[number]['key'];

export const GRID_FILTERS: Record<GridTab, (post: Post) => boolean> = {
  posts: () => true,
  videos: (post) => post.media.type === 'video',
  images: (post) => post.media.type === 'image',
};

export const gridTab = (value: string | undefined): GridTab =>
  GRID_TABS.find((tab) => tab.key === value)?.key ?? 'posts';
