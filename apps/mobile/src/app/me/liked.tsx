import { useLikedPosts } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { DiscoverEmpty } from '@/components/DiscoverEmpty';
import { PostGrid } from '@/components/PostGrid';
import { GridSkeleton } from '@/components/Skeleton';
import { ErrorState } from '@/components/ui';

export default function LikedScreen() {
  const liked = useLikedPosts();
  if (liked.isError && !liked.data) {
    return <ErrorState error={liked.error} onRetry={() => liked.refetch()} />;
  }
  return (
    <PostGrid
      posts={flattenPages(liked.data)}
      source="liked"
      empty={liked.isPending ? <GridSkeleton /> : <DiscoverEmpty message="No liked posts." />}
      paging={liked}
    />
  );
}
