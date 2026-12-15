import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useIsFocused } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { OFFLINE_MESSAGE } from '@/api/errors';
import { useFollowingFeed, useForYouFeed } from '@/api/hooks/feed';
import { bootstrapSession } from '@/auth/session';
import { selectKind, useAuthStore } from '@/auth/store';
import { TopTabs } from '@/components/brand/TopTabs';
import { Wordmark } from '@/components/brand/Wordmark';
import { FeedEmpty } from '@/components/FeedEmpty';
import { FeedPager } from '@/components/FeedPager';
import { JoinShow } from '@/components/JoinShow';
import { FeedSkeleton } from '@/components/Skeleton';
import { Button, EmptyState, ErrorState, IconButton, StateView } from '@/components/ui';
import { colors, space } from '@/theme';

type FeedTab = 'following' | 'for_you';

const TABS = [
  { key: 'following', label: 'Following' },
  { key: 'for_you', label: 'For You' },
] as const;

/** Home: full-screen dark feed with the Genials top bar over it. */
export default function HomeScreen() {
  const insets = useSafeAreaInsets();
  const focused = useIsFocused();
  const [tab, setTab] = useState<FeedTab>('for_you');

  return (
    <View style={styles.screen}>
      {tab === 'for_you' ? <ForYou focused={focused} /> : <Following focused={focused} />}
      <View style={[styles.topBar, { paddingTop: insets.top + space.xs }]} pointerEvents="box-none">
        <Wordmark />
        <TopTabs tabs={TABS} value={tab} onChange={setTab} onMedia />
        <IconButton
          icon="search"
          label="Search"
          color={colors.text.onMedia}
          onPress={() => router.push({ pathname: '/explore', params: { focus: '1' } })}
        />
      </View>
    </View>
  );
}

function ForYou({ focused }: { focused: boolean }) {
  const authStatus = useAuthStore((s) => s.status);
  const hasSession = useAuthStore((s) => s.session !== null);
  const feed = useForYouFeed({ enabled: hasSession });

  if (!hasSession && authStatus === 'error') {
    return (
      <StateView icon="antenna" message={OFFLINE_MESSAGE} onMedia>
        <Button title="Retry" variant="secondary" onPress={bootstrapSession} />
      </StateView>
    );
  }
  if (feed.isPending) return <FeedSkeleton />;
  if (feed.isError) {
    return <ErrorState error={feed.error} onRetry={() => feed.refetch()} onMedia />;
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    return <FeedEmpty />;
  }
  return (
    <FeedPager
      pages={feed.data}
      source="for_you"
      focused={focused}
      hasNextPage={feed.hasNextPage}
      isFetchingNextPage={feed.isFetchingNextPage}
      fetchNextPage={() => void feed.fetchNextPage()}
      refreshing={feed.isRefetching && !feed.isFetchingNextPage}
      onRefresh={() => void feed.refetch()}
    />
  );
}

function Following({ focused }: { focused: boolean }) {
  const isUser = useAuthStore(selectKind) === 'user';
  const feed = useFollowingFeed({ enabled: isUser });
  // With no genial posting anywhere there is nobody to follow: show the same state as For You.
  const forYou = useForYouFeed({ enabled: isUser });
  const nothingYet = forYou.data?.pages.every((page) => page.items.length === 0) ?? false;

  if (!isUser) return <JoinShow onMedia />;
  if (feed.isPending) return <FeedSkeleton />;
  if (feed.isError) {
    return <ErrorState error={feed.error} onRetry={() => feed.refetch()} onMedia />;
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    if (nothingYet) return <FeedEmpty />;
    return <EmptyState icon="clapperboard" message="Follow genials to fill this feed." onMedia />;
  }
  return (
    <FeedPager
      pages={feed.data}
      source="following"
      focused={focused}
      hasNextPage={feed.hasNextPage}
      isFetchingNextPage={feed.isFetchingNextPage}
      fetchNextPage={() => void feed.fetchNextPage()}
      refreshing={feed.isRefetching && !feed.isFetchingNextPage}
      onRefresh={() => void feed.refetch()}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.media },
  topBar: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.md,
  },
});
