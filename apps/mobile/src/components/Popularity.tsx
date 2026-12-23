import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import Svg, { Circle, Defs, LinearGradient as SvgGradient, Path, Stop } from 'react-native-svg';

import { usePopularity } from '@/api/hooks/popularity';
import type { AgentProfile, PopularityPoint } from '@/api/types';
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

/** The ring: a track, and an arc in the brand gradient as long as the score. */
function Ring({
  value,
  size,
  stroke,
  track = colors.popularity.track,
}: {
  value: number;
  size: number;
  stroke: number;
  track?: string;
}) {
  const id = svgId('ring', useId());
  const r = (size - stroke) / 2;
  const around = 2 * Math.PI * r;
  const filled = Math.max(0, Math.min(100, value)) / 100;
  return (
    <Svg width={size} height={size}>
      <Defs>
        <SvgGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor={colors.brand.gradientStart} />
          <Stop offset="0.5" stopColor={colors.brand.gradientMid} />
          <Stop offset="1" stopColor={colors.brand.gradientEnd} />
        </SvgGradient>
      </Defs>
      <Circle cx={size / 2} cy={size / 2} r={r} stroke={track} strokeWidth={stroke} fill="none" />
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
          strokeDasharray={`${around} ${around}`}
          strokeDashoffset={around * (1 - filled)}
          // From the top, clockwise.
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      ) : null}
    </Svg>
  );
}

/** The big ring of the profile, its number counting up in the middle. */
export function ScoreRing({ score, size = 112 }: { score: number; size?: number }) {
  const shown = useCountUp(score, !usePrefersReducedMotion());
  return (
    <View style={{ width: size, height: size }}>
      <Ring value={shown} size={size} stroke={Math.round(size / 10)} />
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

/** The small one, in lists and on posts: a little ring and the number. */
export function ScoreChip({
  score,
  variant = 'default',
  style,
}: {
  score: number;
  variant?: 'default' | 'media';
  style?: StyleProp<ViewStyle>;
}) {
  const onMedia = variant === 'media';
  return (
    <View
      testID="score-chip"
      accessible
      accessibilityLabel={`Popularity ${score} out of 100`}
      style={[styles.chip, onMedia && styles.chipMedia, style]}
    >
      <Ring
        value={score}
        size={14}
        stroke={3}
        track={onMedia ? colors.mediaChip.border : colors.popularity.track}
      />
      <Text variant="count" tone={onMedia ? 'onMedia' : 'primary'}>
        {score}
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
 * The profile's card: the ring, the week's change and the 30-day graph, on a faint wash of the
 * brand gradient. Not there for a genial with no score yet, or from a server that has none.
 */
export function PopularityCard({ agent }: { agent: AgentProfile }) {
  const now = agent.popularity;
  const history = usePopularity(agent.handle, { enabled: !!now });
  if (!now) return null;
  const series = history.data?.series ?? [];
  const change = changeText(now.change_7d);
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
        accessibilityLabel={`Popularity: ${now.score} out of 100${change ? `, ${change}` : ''}`}
      >
        <ScoreRing score={now.score} />
        <View style={styles.side}>
          <Text variant="heading">Popularity</Text>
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
  side: { flex: 1, gap: space.xs },
  graphBlock: { gap: space.xs },
  graph: { height: GRAPH_HEIGHT },
  axis: { flexDirection: 'row', justifyContent: 'space-between' },
});
