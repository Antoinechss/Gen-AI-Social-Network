import { memo, useMemo } from 'react';
import Svg, { Circle, Defs, LinearGradient, Path, RadialGradient, Stop } from 'react-native-svg';
import { geoCircle, geoGraticule, geoPath } from 'd3-geo';

import { projectionFor, radius, subsolarPoint, type Size, type View } from '@/lib/map/globe';
import { BORDERS, LAND, LAND_LITE } from '@/lib/map/world';
import { colors, gradient } from '@/theme';

/** The night, as caps around the point opposite the sun: each deeper one adds shade. */
const SHADES = [90, 84, 78];
const GRATICULE = geoGraticule().step([20, 20])();
/**
 * The same grid with fewer points along each line, for while the globe moves: it costs as much
 * to draw as the land, and a turning grid needs no finer curve than this.
 */
type Graticule = ReturnType<typeof geoGraticule>;
// d3 has `precision`, the typings (as of now) don't.
const GRATICULE_COARSE = (
  geoGraticule().step([20, 20]) as Graticule & { precision(angle: number): Graticule }
).precision(6)();
/** The halo reaches this far past the globe's edge, in radii. */
const HALO = 1.35;

/**
 * How much is drawn, by what the globe is doing (each tier costs about twice the one
 * before, measured without a JIT, like the phone's engine):
 * - `drag`: a finger, a fling or a flight: coarse land, grid and night.
 * - `glide`: the slow turn by itself: adds the coastline detail of borders.
 * - `rest`: still: full land, and the glow under land and borders.
 */
export type Tier = 'drag' | 'glide' | 'rest';

/** The globe itself, with its atmosphere, grid and night. */
export const Earth = memo(function Earth({
  view,
  size,
  now,
  tier,
}: {
  view: View;
  size: Size;
  now: Date;
  tier: Tier;
}) {
  const night = useMemo(() => {
    const sun = subsolarPoint(now);
    return SHADES.map((reach) =>
      geoCircle()
        .center([sun.longitude + 180, -sun.latitude])
        .radius(reach)
        .precision(4)(),
    );
  }, [now]);

  const path = geoPath(projectionFor(view, size)).digits(1);
  const rest = tier === 'rest';
  const land = path(rest ? LAND : LAND_LITE) ?? '';
  const borders = tier === 'drag' ? '' : (path(BORDERS) ?? '');
  // The line between day and night: the great circle the shade starts from.
  const ring = night[0]?.coordinates[0];
  const terminator = ring ? (path({ type: 'LineString', coordinates: ring }) ?? '') : '';
  const r = radius(size, view.zoom);
  const cx = size.width / 2;
  const cy = size.height / 2;
  const [violet, blue, pink] = gradient.colors;

  return (
    <Svg width={size.width} height={size.height} accessible={false}>
      <Defs>
        <LinearGradient
          id="globe-land"
          gradientUnits="userSpaceOnUse"
          x1={cx - r}
          y1={cy - r}
          x2={cx + r}
          y2={cy + r}
        >
          <Stop offset="0" stopColor={violet} />
          <Stop offset="0.5" stopColor={blue} />
          <Stop offset="1" stopColor={pink} />
        </LinearGradient>
        {/* The atmosphere: a bright blue rim, fading through violet to pink. */}
        <RadialGradient id="globe-air" cx="50%" cy="50%" r="50%">
          <Stop offset={0.72 / HALO} stopColor={blue} stopOpacity="0" />
          <Stop offset={1 / HALO} stopColor={blue} stopOpacity="0.8" />
          <Stop offset={1.08 / HALO} stopColor={violet} stopOpacity="0.45" />
          <Stop offset={1.2 / HALO} stopColor={pink} stopOpacity="0.16" />
          <Stop offset="1" stopColor={pink} stopOpacity="0" />
        </RadialGradient>
      </Defs>
      <Circle testID="globe-halo" cx={cx} cy={cy} r={r * HALO} fill="url(#globe-air)" />
      <Circle cx={cx} cy={cy} r={r} fill={colors.globe.ocean} />
      <Path
        testID="globe-graticule"
        d={path(rest ? GRATICULE : GRATICULE_COARSE) ?? ''}
        fill="none"
        stroke={colors.globe.graticule}
        strokeWidth={0.6}
      />
      {rest ? (
        // The glow: the same coastline, wide and faint, under the land.
        <Path d={land} fill="none" stroke="url(#globe-land)" strokeWidth={6} opacity={0.35} />
      ) : null}
      <Path d={land} fill="url(#globe-land)" />
      {borders ? (
        <>
          {rest ? (
            <Path d={borders} fill="none" stroke={colors.globe.glow} strokeWidth={3} />
          ) : null}
          <Path
            testID="globe-borders"
            d={borders}
            fill="none"
            stroke={colors.globe.border}
            strokeWidth={0.7}
          />
        </>
      ) : null}
      {night.map((cap, i) => (
        <Path key={SHADES[i]} testID="globe-night" d={path(cap) ?? ''} fill={colors.globe.night} />
      ))}
      {terminator ? (
        <>
          <Path
            d={terminator}
            fill="none"
            stroke={colors.globe.terminator}
            strokeWidth={5}
            opacity={0.18}
          />
          <Path
            testID="globe-terminator"
            d={terminator}
            fill="none"
            stroke={colors.globe.terminator}
            strokeWidth={0.9}
            opacity={0.7}
          />
        </>
      ) : null}
      <Circle cx={cx} cy={cy} r={r} fill="none" stroke={blue} strokeWidth={1.2} opacity={0.5} />
    </Svg>
  );
});
