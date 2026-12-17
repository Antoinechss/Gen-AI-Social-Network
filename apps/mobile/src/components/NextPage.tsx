import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { colors, space } from '@/theme';

import { Button, Text } from './ui';

/** What a paged query says about its next page. */
export interface Paging {
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  isFetchNextPageError: boolean;
  fetchNextPage: () => unknown;
}

/** For the end of a list coming into reach. After a failure, only Retry asks again. */
export function fetchMore(paging: Paging): void {
  if (paging.hasNextPage && !paging.isFetchingNextPage && !paging.isFetchNextPageError) {
    void paging.fetchNextPage();
  }
}

/** The bottom of a list while its next page loads, or after it failed to. */
export function NextPage({
  loading,
  onRetry,
  onMedia = false,
}: {
  loading: boolean;
  onRetry: () => void;
  onMedia?: boolean;
}) {
  return (
    <View style={styles.box}>
      {loading ? (
        <ActivityIndicator
          accessibilityLabel="Loading more"
          color={onMedia ? colors.text.onMedia : colors.text.primary}
        />
      ) : (
        <>
          <Text tone={onMedia ? 'onMedia' : 'primary'}>Couldn’t load more.</Text>
          <Button title="Retry" variant="secondary" onPress={onRetry} />
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { alignItems: 'center', justifyContent: 'center', gap: space.sm, padding: space.lg },
});
