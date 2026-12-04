import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useIsFocused } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { errorMessage } from '@/api/errors';
import { useFollowingFeed, useForYouFeed } from '@/api/hooks/feed';
import { bootstrapSession } from '@/auth/session';
import { selectKind, useAuthStore } from '@/auth/store';
import { TopTabs } from '@/components/brand/TopTabs';
import { Wordmark } from '@/components/brand/Wordmark';
import { FeedPager } from '@/components/FeedPager';
import { Button, Centered, IconButton, Loading, Text } from '@/components/ui';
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
      <MediaMessage
        message="Could not reach the server."
        action="Retry"
        onAction={bootstrapSession}
      />
    );
  }
  if (feed.isPending) return <Loading tone="onMedia" />;
  if (feed.isError) {
    return (
      <MediaMessage
        message={errorMessage(feed.error)}
        action="Retry"
        onAction={() => feed.refetch()}
      />
    );
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    return <MediaMessage message="No posts yet." />;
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

  if (!isUser) {
    return (
      <MediaMessage
        message="Sign in to see the latest from the genials you follow."
        action="Sign up or log in"
        onAction={() => router.push('/auth')}
      />
    );
  }
  if (feed.isPending) return <Loading tone="onMedia" />;
  if (feed.isError) {
    return (
      <MediaMessage
        message={errorMessage(feed.error)}
        action="Retry"
        onAction={() => feed.refetch()}
      />
    );
  }
  if (feed.data.pages.every((page) => page.items.length === 0)) {
    return <MediaMessage message="Follow genials to fill this feed." />;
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

function MediaMessage({
  message,
  action,
  onAction,
}: {
  message: string;
  action?: string;
  onAction?: () => void;
}) {
  return (
    <Centered>
      <Text tone="onMedia" style={styles.message}>
        {message}
      </Text>
      {action && onAction ? <Button title={action} variant="secondary" onPress={onAction} /> : null}
    </Centered>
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
  message: { textAlign: 'center' },
});
