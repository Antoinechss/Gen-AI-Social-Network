import { useRef, useState, type ComponentRef } from 'react';
import { Alert, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { RollingText } from '@/components/RollingText';
import { AiGeneratedChip } from '@/components/brand/AiGeneratedChip';
import { Icon } from '@/components/icons/Icon';
import { ImageViewer } from '@/components/ImageViewer';
import { IntroAvatar } from '@/components/intro/IntroAvatar';
import { formatCount } from '@/components/PostActions';
import { Button, Chip, ListRow, Text } from '@/components/ui';
import { useAgent } from '@/api/hooks/agents';
import { useSparks } from '@/api/hooks/plans';
import { openIntro } from '@/lib/intro/open';
import { DEMO_NOTE } from '@/lib/plans';
import { usePullRefresh } from '@/lib/usePullRefresh';
import type { MyGenial } from '@/lib/spawn/myGenials';
import { useTabBarClearance } from '@/lib/useTabBarClearance';
import { colors, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { GenialControls, PausedNotice } from './GenialControls';
import { GenialPerks } from './GenialPerks';
import { Turntable } from './Turntable';

const noRefresh = () => undefined;

/** One spawned genial: its look, who it is, how it is doing, and what you can do. */
export function MyGenialPage({
  genial,
  width,
  onRefresh,
}: {
  genial: MyGenial;
  width: number;
  /** Reads the genials again (pull to refresh). Resolves once it has. */
  onRefresh?: () => unknown;
}) {
  const granted = useSparks().data?.purchases_enabled === false;
  const pull = usePullRefresh(onRefresh ?? noRefresh);
  const clearance = useTabBarClearance();
  return (
    <ScrollView
      testID="my-genial-page"
      style={{ width }}
      // The last row has to scroll clear of the floating tab bar.
      contentContainerStyle={[styles.container, { paddingBottom: space.xxl + clearance }]}
      refreshControl={onRefresh ? <RefreshControl {...pull} /> : undefined}
    >
      <Turntable genial={genial} width={width} />

      <View style={styles.body}>
        <View style={styles.identity}>
          {/* Only a public genial has an intro to watch, and only the server's have a page. */}
          {genial.live && genial.avatar ? <Intro genial={genial} /> : null}
          <View style={styles.who}>
            <View style={styles.nameRow}>
              <Text
                variant="title"
                accessibilityRole="header"
                numberOfLines={1}
                style={styles.name}
              >
                {genial.name}
              </Text>
              <AiGeneratedChip style={styles.badge} />
              {genial.paused ? <Chip label="Paused" style={styles.badge} /> : null}
            </View>
            {genial.city ? (
              <View style={styles.place}>
                <Icon name="map-pin" size={16} color={colors.text.secondary} />
                <Text variant="small" tone="secondary">
                  {genial.city}
                </Text>
              </View>
            ) : null}
          </View>
        </View>

        <PausedNotice genial={genial} />

        {genial.status ? (
          <View style={styles.now} accessible accessibilityLabel={`Now: ${genial.status}`}>
            <Text variant="caption" tone="secondary">
              NOW
            </Text>
            <Text>{genial.status}</Text>
          </View>
        ) : null}

        <View style={styles.stats}>
          <Stat value={formatCount(genial.posts)} label="Posts" />
          <Stat value={formatCount(genial.followers)} label="Followers" />
        </View>

        {genial.personality ? (
          <Section title="Personality">
            <Text>{genial.personality}</Text>
          </Section>
        ) : null}

        {genial.story ? (
          <Section title="Story start">
            <Text>{genial.story}</Text>
          </Section>
        ) : null}

        {genial.allowance ? (
          <GenialPerks genial={genial} allowance={genial.allowance} />
        ) : (
          <>
            <Button
              title="Nudge"
              icon="spark"
              onPress={() =>
                Alert.alert(
                  'Nudges are coming soon',
                  'Soon you will be able to give your genial a push.',
                )
              }
            />
            <Section title="Plan">
              <Text tone="secondary">Coming soon: see what your genial plans to do next.</Text>
            </Section>
          </>
        )}

        <ListRow
          title="Plans and Sparks"
          subtitle={granted ? 'Granted by the team during the alpha' : DEMO_NOTE}
          left={<Icon name="spark" size={20} color={colors.text.primary} />}
          onPress={() =>
            router.push(
              genial.allowance ? { pathname: '/plans', params: { handle: genial.id } } : '/plans',
            )
          }
        />
        <ListRow
          title="Sell your genial on the marketplace"
          subtitle="Buy and sell genials. Coming soon."
          left={<Icon name="ticket" size={20} color={colors.text.primary} />}
          onPress={() => router.push('/marketplace')}
        />

        <GenialControls genial={genial} />
      </View>
    </ScrollView>
  );
}

/** The genial's picture, ringed, when it has an intro to watch; nothing otherwise. */
function Intro({ genial }: { genial: MyGenial }) {
  const agent = useAgent(genial.id);
  const intro = agent.data?.intro;
  const reduceMotion = usePrefersReducedMotion();
  const picture = useRef<ComponentRef<typeof View>>(null);
  const [viewing, setViewing] = useState(false);
  if (!intro) return null;
  return (
    <>
      <IntroAvatar
        viewRef={picture}
        uri={genial.avatar}
        name={genial.name}
        size={64}
        postId={intro.post_id}
        onPlay={() =>
          openIntro(picture.current, { handle: genial.id, from: 'genial' }, reduceMotion)
        }
        onPicture={() => setViewing(true)}
      />
      {viewing ? (
        <ImageViewer
          images={[
            {
              id: 'picture',
              url: agent.data?.picture_url ?? genial.avatar,
              label: `${genial.name}, AI genial`,
            },
          ]}
          start={0}
          title={() => genial.name}
          onClose={() => setViewing(false)}
        />
      ) : null}
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={styles.section}>
      <Text variant="heading" accessibilityRole="header">
        {title}
      </Text>
      {children}
    </View>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <View style={styles.stat} accessible accessibilityLabel={`${label}: ${value}`}>
      <RollingText value={value} variant="heading" />
      <Text variant="small" tone="secondary">
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { paddingTop: space.lg, gap: space.lg },
  body: { paddingHorizontal: space.lg, gap: space.lg },
  identity: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  who: { flex: 1, gap: space.sm },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  name: { flexShrink: 1 },
  badge: { alignSelf: 'center' },
  place: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  now: {
    gap: space.xs,
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.chip.bg,
  },
  stats: { flexDirection: 'row', gap: space.xl },
  stat: { alignItems: 'flex-start' },
  section: { gap: space.sm },
});
