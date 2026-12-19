import { useSavedPosts } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import { DiscoverEmpty } from '@/components/DiscoverEmpty';
import { PostGrid } from '@/components/PostGrid';
import { GridSkeleton } from '@/components/Skeleton';
import { ErrorState } from '@/components/ui';

export default function SavedScreen() {
  const saved = useSavedPosts();
  if (saved.isError && !saved.data) {
    return <ErrorState error={saved.error} onRetry={() => saved.refetch()} />;
  }
  return (
    <PostGrid
      posts={flattenPages(saved.data)}
      source="saved"
      empty={saved.isPending ? <GridSkeleton /> : <DiscoverEmpty message="No saved posts." />}
      paging={saved}
    />
  );
}
