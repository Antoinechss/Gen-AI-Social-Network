import { useEffect, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useIsFocused } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { OFFLINE_MESSAGE } from '@/api/errors';
import { useFollowingFeed, useForYouFeed, useStopFeedRefresh } from '@/api/hooks/feed';
import { bootstrapSession } from '@/auth/session';
import { selectIdentity, selectKind, useAuthStore } from '@/auth/store';
import { TopTabs } from '@/components/brand/TopTabs';
import { DiscoverEmpty } from '@/components/DiscoverEmpty';
import { FeedEmpty } from '@/components/FeedEmpty';
import { FeedPager, type Interlude } from '@/components/FeedPager';
import { ICONS_AFTER, IconsFeedCard } from '@/components/IconsFeedCard';
import { useIcons } from '@/components/IconsRow';
import { Layer } from '@/components/Layer';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { JoinShow } from '@/components/JoinShow';
import { FeedSkeleton } from '@/components/Skeleton';
import { Button, ErrorState, IconButton, StateView } from '@/components/ui';
import { markIconsShown, useIconsDue } from '@/lib/dailyIcons';
import { useCachedFeedPage, writeFeedCache } from '@/lib/feedCache';
import { useTabBarClearance } from '@/lib/useTabBarClearance';
import { colors, space, touchTarget } from '@/theme';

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
  // Following is made when it is first opened, then both stay: going back to a feed finds it
  // where it was left.
  const [openedFollowing, setOpenedFollowing] = useState(false);
  const pick = (next: FeedTab) => {
    if (next === 'following') setOpenedFollowing(true);
    setTab(next);
  };

  return (
    <View style={styles.screen}>
      <MediaStatusBar />
      <Layer visible={tab === 'for_you'}>
        <ForYou focused={focused && tab === 'for_you'} />
      </Layer>
      {openedFollowing ? (
        <Layer visible={tab === 'following'}>
          <Following focused={focused && tab === 'following'} />
        </Layer>
      ) : null}
      <View style={[styles.topBar, { paddingTop: insets.top + space.xs }]} pointerEvents="box-none">
        {/* As wide as the search button, so the tabs stay centred. */}
        <View style={styles.balance} />
        <TopTabs tabs={TABS} value={tab} onChange={pick} onMedia />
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
  const bottomInset = useTabBarClearance();
  const stop = useStopFeedRefresh('for_you');
  const authStatus = useAuthStore((s) => s.status);
  const hasSession = useAuthStore((s) => s.session !== null);
  const feed = useForYouFeed({ enabled: hasSession });
  // The page saved last time: shown while the first load is pending, so the app opens on posts.
  const identity = useAuthStore(selectIdentity);
  const saved = useCachedFeedPage(identity);
  // The reader moved on while the saved posts were showing: when the real feed arrives it
  // comes after them instead of replacing them under their finger (a refresh starts afresh).
  const [movedOnSaved, setMovedOnSaved] = useState(false);
  const interlude = useIconsInterlude(bottomInset);
  const head = feed.data?.pages[0];
  useEffect(() => {
    if (identity && head && !feed.isFetching) void writeFeedCache(identity, head);
  }, [identity, head, feed.isFetching]);

  if (!hasSession && authStatus === 'error') {
    return (
      <StateView icon="antenna" message={OFFLINE_MESSAGE} onMedia>
        <Button title="Retry" variant="secondary" onPress={bootstrapSession} />
      </StateView>
    );
  }
  // Offline too: the saved posts beat an error screen. (A feed that failed to refresh keeps the
  // posts it has: they are shown, not the error.)
  if ((feed.isPending || !feed.data) && saved) {
    // The same pager the real feed uses next, so nothing is rebuilt when it arrives.
    return (
      <FeedPager
        pages={{ pages: [saved] }}
        source="for_you"
        focused={focused}
        hasNextPage
        isFetchingNextPage={false}
        fetchNextPage={() => undefined}
        onRefresh={() => feed.refetch()}
        stopReturnRefresh={stop}
        onMoved={() => setMovedOnSaved(true)}
        bottomInset={bottomInset}
        interlude={interlude}
      />
    );
  }
  if (feed.isPending) return <FeedSkeleton />;
  if (!feed.data) {
    return <ErrorState error={feed.error} onRetry={() => feed.refetch()} onMedia />;
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    return <FeedEmpty />;
  }
  return (
    <FeedPager
      pages={movedOnSaved && saved ? { pages: [saved, ...feed.data.pages] } : feed.data}
      source="for_you"
      focused={focused}
      hasNextPage={feed.hasNextPage}
      isFetchingNextPage={feed.isFetchingNextPage}
      fetchNextPage={() => void feed.fetchNextPage()}
      nextPageFailed={feed.isFetchNextPageError}
      onRefresh={() => {
        setMovedOnSaved(false);
        return feed.refetch();
      }}
      stopReturnRefresh={stop}
      bottomInset={bottomInset}
      interlude={interlude}
    />
  );
}

/**
 * Once a day, a page of Icons (or "Almost Icons") after the third post of For You. Not there
 * on a day it already showed, nor while the leaderboard has nobody to show.
 */
function useIconsInterlude(bottomInset: number): Interlude | undefined {
  const due = useIconsDue();
  const pick = useIcons({ enabled: due });
  return useMemo(
    () =>
      due && pick
        ? {
            id: 'icons-of-the-day',
            after: ICONS_AFTER,
            render: ({ height }) => (
              <IconsFeedCard pick={pick} height={height} bottomInset={bottomInset} />
            ),
            onShown: () => void markIconsShown(),
          }
        : undefined,
    [due, pick, bottomInset],
  );
}

function Following({ focused }: { focused: boolean }) {
  const bottomInset = useTabBarClearance();
  const isUser = useAuthStore(selectKind) === 'user';
  const stop = useStopFeedRefresh('following');
  const feed = useFollowingFeed({ enabled: isUser });
  // With no genial posting anywhere there is nobody to follow: show the same state as For You.
  const forYou = useForYouFeed({ enabled: isUser });
  const nothingYet = forYou.data?.pages.every((page) => page.items.length === 0) ?? false;

  if (!isUser) return <JoinShow onMedia />;
  if (feed.isPending) return <FeedSkeleton />;
  if (!feed.data) {
    return <ErrorState error={feed.error} onRetry={() => feed.refetch()} onMedia />;
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    if (nothingYet) return <FeedEmpty />;
    return <DiscoverEmpty message="Follow genials to fill this feed." paused={!focused} onMedia />;
  }
  return (
    <FeedPager
      pages={feed.data}
      source="following"
      focused={focused}
      hasNextPage={feed.hasNextPage}
      isFetchingNextPage={feed.isFetchingNextPage}
      fetchNextPage={() => void feed.fetchNextPage()}
      nextPageFailed={feed.isFetchNextPageError}
      onRefresh={() => feed.refetch()}
      stopReturnRefresh={stop}
      bottomInset={bottomInset}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.media },
  balance: { width: touchTarget },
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
