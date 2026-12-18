import { FlatList } from 'react-native';

import { useMyReports } from '@/api/hooks/reports';
import { flattenPages } from '@/api/pagination';
import { fetchMore, NextPage } from '@/components/NextPage';
import type { ReportReceipt } from '@/api/types';
import { RowsSkeleton } from '@/components/Skeleton';
import { EmptyState, ErrorState, ListRow } from '@/components/ui';

const WHAT: Record<ReportReceipt['target_type'], string> = {
  post: 'a post',
  comment: 'a comment',
  username: 'a username',
  suggestion: 'a suggested genial',
};

const OUTCOME: Record<ReportReceipt['status'], string> = {
  received: 'Received, waiting for a moderator',
  action_taken: 'We took action. Thank you.',
  no_action: 'Reviewed: no action needed',
};

/** The user's own reports, and what came of each. */
export default function MyReportsScreen() {
  const reports = useMyReports();
  if (reports.isPending) return <RowsSkeleton />;
  if (reports.isError && !reports.data) {
    return <ErrorState error={reports.error} onRetry={() => reports.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(reports.data)}
      keyExtractor={(report) => report.id}
      ListEmptyComponent={<EmptyState icon="flag" message="You haven’t reported anything." />}
      onEndReached={() => fetchMore(reports)}
      ListFooterComponent={
        reports.isFetchingNextPage || reports.isFetchNextPageError ? (
          <NextPage
            loading={reports.isFetchingNextPage}
            onRetry={() => void reports.fetchNextPage()}
          />
        ) : undefined
      }
      renderItem={({ item }) => (
        <ListRow title={`You reported ${WHAT[item.target_type]}`} subtitle={OUTCOME[item.status]} />
      )}
    />
  );
}
