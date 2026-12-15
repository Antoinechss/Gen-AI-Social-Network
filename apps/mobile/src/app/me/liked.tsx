import { useLikedPosts } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { PostGrid } from '@/components/PostGrid';
import { GridSkeleton } from '@/components/Skeleton';
import { EmptyState } from '@/components/ui';

export default function LikedScreen() {
  const liked = useLikedPosts();
  return (
    <PostGrid
      posts={flattenPages(liked.data)}
      source="liked"
      empty={
        liked.isPending ? <GridSkeleton /> : <EmptyState icon="heart" message="No liked posts." />
      }
      onEndReached={() => {
        if (liked.hasNextPage && !liked.isFetchingNextPage) void liked.fetchNextPage();
      }}
    />
  );
}
