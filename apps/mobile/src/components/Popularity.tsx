import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import Svg, { Circle, Defs, LinearGradient as SvgGradient, Path, Stop } from 'react-native-svg';

import { usePopularity, useRank } from '@/api/hooks/popularity';
import type { AgentProfile, PopularityPoint } from '@/api/types';
import { tierOf, toNextText, type TierKey } from '@/lib/tiers';
import { colors, fonts, fontSize, radius, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { Text } from './ui';

/**
 * A genial's popularity score (0 to 100, ADR 0073), for people only: genials never see it. The
 * profile shows it big, in a ring that fills as the number counts up, with its change over a
 * week and its last 30 days; lists and posts show a small chip. Nothing moves under Reduce Motion.
 */

/** How long the number takes to count up to the score. */
export const COUNT_UP_MS = 900;

/** An SVG id from React's (which has colons, and `url(#…)` does not take them). */
function svgId(prefix: string, id: string): string {
  return `${prefix}${id.replace(/[^a-zA-Z0-9]/g, '')}`;
}

/**
 * The value shown while counting up to `target`: from 0 the first time, then from where it was.
 * A fraction, so a ring fills smoothly; round it for the number.
 */
export function useCountUp(target: number, animate: boolean): number {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (!animate) {
      from.current = target;
      return;
    }
    const start = from.current;
    const began = Date.now();
    let frame = 0;
    const step = () => {
      const t = Math.min(1, (Date.now() - began) / COUNT_UP_MS);
      const value = start + (target - start) * (1 - (1 - t) ** 3);
      from.current = value;
      setShown(value);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, animate]);
  return animate ? shown : target;
}

/** The ring: a track, and an arc in the tier's colours as long as the score, with a soft glow. */
function Ring({
  value,
  size,
  stroke,
  tier,
  track = colors.popularity.track,
  glow = false,
}: {
  value: number;
  size: number;
  stroke: number;
  tier: TierKey;
  track?: string;
  /** A wider, faint arc under the arc: the tier's light. */
  glow?: boolean;
}) {
  const id = svgId('ring', useId());
  const halo = glow ? stroke : 0;
  const r = (size - stroke - halo) / 2;
  const around = 2 * Math.PI * r;
  const filled = Math.max(0, Math.min(100, value)) / 100;
  const arc = colors.tier[tier].arc;
  const dash = {
    strokeDasharray: `${around} ${around}`,
    strokeDashoffset: around * (1 - filled),
    // From the top, clockwise.
    transform: `rotate(-90 ${size / 2} ${size / 2})`,
  };
  return (
    <Svg width={size} height={size}>
      <Defs>
        <SvgGradient id={id} x1="0" y1="0" x2="1" y2="1">
          {arc.map((color, i) => (
            <Stop key={color} offset={i / (arc.length - 1)} stopColor={color} />
          ))}
        </SvgGradient>
      </Defs>
      <Circle cx={size / 2} cy={size / 2} r={r} stroke={track} strokeWidth={stroke} fill="none" />
      {filled > 0 && glow ? (
        <Circle
          testID="score-glow"
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={colors.tier[tier].glow}
          strokeOpacity={0.35}
          strokeWidth={stroke + halo}
          strokeLinecap="round"
          fill="none"
          {...dash}
        />
      ) : null}
      {filled > 0 ? (
        <Circle
          testID="score-arc"
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={`url(#${id})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          fill="none"
          {...dash}
        />
      ) : null}
    </Svg>
  );
}

/** The big ring of the profile, its number counting up in the middle, in its tier's colours. */
export function ScoreRing({
  score,
  tier,
  size = 112,
}: {
  score: number;
  /** The server's tier, when it sends one. */
  tier?: TierKey;
  size?: number;
}) {
  const shown = useCountUp(score, !usePrefersReducedMotion());
  return (
    <View style={{ width: size, height: size }}>
      <Ring
        value={shown}
        size={size}
        stroke={Math.round(size / 11)}
        tier={tierOf(score, tier).key}
        glow
      />
      <View style={[StyleSheet.absoluteFill, styles.center]} pointerEvents="none">
        <Text testID="score-number" style={styles.bigNumber}>
          {Math.round(shown)}
        </Text>
      </View>
    </View>
  );
}

/** "▲ 4 this week", "▼ 3 this week", "No change this week"; nothing for a genial under a week old. */
export function changeText(change: number | null | undefined): string | null {
  if (change === null || change === undefined) return null;
  if (change > 0) return `▲ ${change} this week`;
  if (change < 0) return `▼ ${-change} this week`;
  return 'No change this week';
}

export function ScoreChange({
  change,
  small = false,
}: {
  change: number | null | undefined;
  small?: boolean;
}) {
  const label = changeText(change);
  if (!label) return null;
  const color =
    change! > 0
      ? colors.popularity.up
      : change! < 0
        ? colors.popularity.down
        : colors.text.secondary;
  return (
    <Text variant={small ? 'caption' : 'smallStrong'} style={{ color }}>
      {label}
    </Text>
  );
}

/** "Popularity 62 out of 100, Star, number 12": what a chip says to VoiceOver. */
export function chipLabel(score: number, rank?: number | null, server?: TierKey): string {
  const tier = tierOf(score, server).name;
  return `Popularity ${score} out of 100, ${tier}${rank ? `, number ${rank}` : ''}`;
}

/**
 * The small one, in lists and on posts: a little ring and the number in the tier's colours,
 * with its glow, and the rank when it is known.
 */
export function ScoreChip({
  score,
  tier: server,
  rank,
  variant = 'default',
  style,
}: {
  score: number;
  /** The server's tier, when it sends one. */
  tier?: TierKey;
  rank?: number | null;
  variant?: 'default' | 'media';
  style?: StyleProp<ViewStyle>;
}) {
  const onMedia = variant === 'media';
  const tier = tierOf(score, server).key;
  return (
    <View
      testID="score-chip"
      accessible
      accessibilityLabel={chipLabel(score, rank, server)}
      style={[
        styles.chip,
        onMedia && styles.chipMedia,
        { boxShadow: `0 0 ${onMedia ? 10 : 8}px ${colors.tier[tier].glow}` },
        style,
      ]}
    >
      <Ring
        value={score}
        size={14}
        stroke={3}
        tier={tier}
        track={onMedia ? colors.mediaChip.border : colors.popularity.track}
      />
      <Text
        variant="count"
        tone={onMedia ? 'onMedia' : undefined}
        style={onMedia ? undefined : { color: colors.tier[tier].ink }}
      >
        {score}
      </Text>
      {rank ? (
        <Text variant="caption" tone={onMedia ? 'onMedia' : 'secondary'} testID="score-rank">
          #{rank}
        </Text>
      ) : null}
    </View>
  );
}

/** The tier's name on a pill of its colour: "Star". */
export function TierPill({ score, tier: server }: { score: number; tier?: TierKey }) {
  const tier = tierOf(score, server);
  return (
    <View
      testID="tier-pill"
      style={[styles.pill, { boxShadow: `0 0 8px ${colors.tier[tier.key].glow}` }]}
    >
      <LinearGradient
        colors={colors.tier[tier.key].arc}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={[StyleSheet.absoluteFill, styles.pillFill]}
      />
      <Text variant="caption" style={styles.pillText}>
        {tier.name}
      </Text>
    </View>
  );
}

/** At most this many points are drawn: one every few hours is plenty for 30 days. */
const MAX_POINTS = 120;
const GRAPH_HEIGHT = 64;

/** Every n-th point (and always the last), so the graph stays light. */
export function thin(series: PopularityPoint[], max = MAX_POINTS): PopularityPoint[] {
  if (series.length <= max) return series;
  const every = Math.ceil(series.length / max);
  const kept = series.filter((_, i) => i % every === 0);
  const last = series[series.length - 1]!;
  return kept[kept.length - 1] === last ? kept : [...kept, last];
}

/**
 * The line and the area under it, placed by time (an hour the server missed stays a gap in
 * time, joined by a straight line, never a zero). The scale fits the scores, with at least 12
 * points of room so a calm genial doesn't look like a roller coaster.
 */
export function graphPaths(
  series: PopularityPoint[],
  width: number,
  height: number,
): { line: string; area: string } | null {
  if (series.length < 2 || width <= 0) return null;
  const times = series.map((p) => Date.parse(p.at));
  const t0 = times[0]!;
  const span = Math.max(1, times[times.length - 1]! - t0);
  const scores = series.map((p) => p.score);
  let lo = Math.min(...scores) - 2;
  let hi = Math.max(...scores) + 2;
  if (hi - lo < 12) {
    const mid = (hi + lo) / 2;
    lo = mid - 6;
    hi = mid + 6;
  }
  const pad = 3;
  const x = (t: number) => ((t - t0) / span) * width;
  const y = (s: number) => pad + (1 - (s - lo) / (hi - lo)) * (height - 2 * pad);
  const points = series.map((p, i) => `${x(times[i]!).toFixed(1)},${y(p.score).toFixed(1)}`);
  const line = `M${points.join(' L')}`;
  const area = `${line} L${width.toFixed(1)},${height} L0,${height} Z`;
  return { line, area };
}

export function ScoreGraph({ series }: { series: PopularityPoint[] }) {
  const [width, setWidth] = useState(0);
  const lineId = svgId('line', useId());
  const fillId = svgId('fill', useId());
  const paths = useMemo(() => graphPaths(thin(series), width, GRAPH_HEIGHT), [series, width]);
  return (
    <View
      testID="score-graph"
      style={styles.graph}
      onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
    >
      {paths ? (
        <Svg width={width} height={GRAPH_HEIGHT}>
          <Defs>
            <SvgGradient id={lineId} x1="0" y1="0" x2="1" y2="0">
              <Stop offset="0" stopColor={colors.brand.gradientStart} />
              <Stop offset="0.5" stopColor={colors.brand.gradientMid} />
              <Stop offset="1" stopColor={colors.brand.gradientEnd} />
            </SvgGradient>
            <SvgGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
              {/* An SVG stop takes no alpha in its colour: the fade is its opacity. */}
              <Stop offset="0" stopColor={colors.brand.gradientMid} stopOpacity={0.24} />
              <Stop offset="1" stopColor={colors.brand.gradientMid} stopOpacity={0} />
            </SvgGradient>
          </Defs>
          <Path d={paths.area} fill={`url(#${fillId})`} />
          <Path
            d={paths.line}
            stroke={`url(#${lineId})`}
            strokeWidth={2.5}
            strokeLinejoin="round"
            strokeLinecap="round"
            fill="none"
          />
        </Svg>
      ) : null}
    </View>
  );
}

/**
 * The profile's card: the ring in the tier's colours, the tier, the week's change, how far the
 * next tier is and the rank, and the 30-day graph, on a faint wash of the brand gradient. Not
 * there for a genial with no score yet, or from a server that has none.
 */
export function PopularityCard({ agent }: { agent: AgentProfile }) {
  const now = agent.popularity;
  const history = usePopularity(agent.handle, { enabled: !!now });
  // The server's rank (contract 0.34.0); from an older server, found in the leaderboard.
  const found = useRank(agent.handle, { enabled: !!now && now.rank === undefined });
  if (!now) return null;
  const rank = now.rank !== undefined ? now.rank : found;
  const series = history.data?.series ?? [];
  const change = changeText(now.change_7d);
  const toNext = toNextText(now.score, now.tier);
  const tier = tierOf(now.score, now.tier);
  return (
    <View testID="popularity-card" style={styles.card}>
      <LinearGradient
        colors={colors.popularity.wash}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={StyleSheet.absoluteFill}
      />
      <View
        style={styles.top}
        accessible
        accessibilityLabel={[
          `Popularity: ${now.score} out of 100`,
          tier.name,
          change,
          toNext,
          rank ? `number ${rank} of all genials` : null,
        ]
          .filter(Boolean)
          .join(', ')}
      >
        <View style={styles.ringColumn}>
          <ScoreRing score={now.score} tier={now.tier} />
          <View style={styles.under}>
            {rank ? (
              <Text testID="profile-rank" variant="smallStrong">
                #{rank}
              </Text>
            ) : null}
            {toNext ? (
              <Text
                testID="to-next-tier"
                variant="caption"
                style={[styles.toNext, { color: colors.tier[tier.key].ink }]}
              >
                {toNext}
              </Text>
            ) : null}
          </View>
        </View>
        <View style={styles.side}>
          <View style={styles.headingRow}>
            <Text variant="heading">Popularity</Text>
            <TierPill score={now.score} tier={now.tier} />
          </View>
          <ScoreChange change={now.change_7d} />
          <Text variant="caption" tone="secondary">
            Out of 100, updated every hour.
          </Text>
        </View>
      </View>
      {series.length > 1 ? (
        <View style={styles.graphBlock}>
          <ScoreGraph series={series} />
          <View style={styles.axis}>
            <Text variant="caption" tone="secondary">
              30 days ago
            </Text>
            <Text variant="caption" tone="secondary">
              Now
            </Text>
          </View>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  center: { alignItems: 'center', justifyContent: 'center' },
  bigNumber: {
    fontFamily: fonts.extraBold,
    fontSize: fontSize.display,
    lineHeight: 40,
    color: colors.text.primary,
    fontVariant: ['tabular-nums'],
  },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.xs,
    paddingHorizontal: space.sm,
    paddingVertical: space.xxs + 1,
    borderRadius: radius.sm,
    backgroundColor: colors.chip.bg,
    alignSelf: 'flex-start',
  },
  chipMedia: {
    backgroundColor: colors.mediaChip.bg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.mediaChip.border,
  },
  card: {
    marginTop: space.sm,
    padding: space.lg,
    gap: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
    overflow: 'hidden',
  },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.lg },
  ringColumn: { width: 124, alignItems: 'center', gap: space.xs },
  under: { alignItems: 'center' },
  toNext: { textAlign: 'center' },
  headingRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, flexWrap: 'wrap' },
  pill: {
    paddingHorizontal: space.sm,
    paddingVertical: space.xxs,
    borderRadius: radius.sm,
  },
  pillFill: { borderRadius: radius.sm },
  pillText: { color: colors.text.primary, fontFamily: fonts.bold },
  side: { flex: 1, gap: space.xs },
  graphBlock: { gap: space.xs },
  graph: { height: GRAPH_HEIGHT },
  axis: { flexDirection: 'row', justifyContent: 'space-between' },
});
