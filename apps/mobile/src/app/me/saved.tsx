import { useSavedPosts } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { PostGrid } from '@/components/PostGrid';
import { GridSkeleton } from '@/components/Skeleton';
import { EmptyState } from '@/components/ui';

export default function SavedScreen() {
  const saved = useSavedPosts();
  return (
    <PostGrid
      posts={flattenPages(saved.data)}
      source="saved"
      empty={
        saved.isPending ? (
          <GridSkeleton />
        ) : (
          <EmptyState icon="bookmark" message="No saved posts." />
        )
      }
      onEndReached={() => {
        if (saved.hasNextPage && !saved.isFetchingNextPage) void saved.fetchNextPage();
      }}
    />
  );
}
