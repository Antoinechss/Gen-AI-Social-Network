import { memo, useMemo } from 'react';
import Svg, { Circle, Defs, LinearGradient, Path, RadialGradient, Stop } from 'react-native-svg';
import { geoCircle, geoPath } from 'd3-geo';

import { projectionFor, radius, subsolarPoint, type Size, type View } from '@/lib/map/globe';
import { BORDERS, LAND, LAND_LITE } from '@/lib/map/world';
import { colors, gradient } from '@/theme';

/** The night, as caps around the point opposite the sun: each deeper one adds shade. */
const SHADES = [90, 84, 78];

/**
 * The globe itself. While it moves, only the coarse land and the night are drawn, to
 * keep up with a finger; borders, detail and glow come back when it rests.
 */
export const Earth = memo(function Earth({
  view,
  size,
  now,
  moving,
}: {
  view: View;
  size: Size;
  now: Date;
  moving: boolean;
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
  const land = path(moving ? LAND_LITE : LAND) ?? '';
  const r = radius(size, view.zoom);
  const cx = size.width / 2;
  const cy = size.height / 2;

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
          <Stop offset="0" stopColor={gradient.colors[0]} />
          <Stop offset="0.5" stopColor={gradient.colors[1]} />
          <Stop offset="1" stopColor={gradient.colors[2]} />
        </LinearGradient>
        <RadialGradient id="globe-air" cx="50%" cy="50%" r="50%">
          <Stop offset="0.8" stopColor={gradient.colors[1]} stopOpacity="0.55" />
          <Stop offset="1" stopColor={gradient.colors[0]} stopOpacity="0" />
        </RadialGradient>
      </Defs>
      <Circle cx={cx} cy={cy} r={r * 1.18} fill="url(#globe-air)" />
      <Circle cx={cx} cy={cy} r={r} fill={colors.globe.ocean} />
      {moving ? null : (
        // The glow: the same coastline, wide and faint, under the land.
        <Path d={land} fill="none" stroke="url(#globe-land)" strokeWidth={6} opacity={0.35} />
      )}
      <Path d={land} fill="url(#globe-land)" />
      {moving ? null : (
        <Path
          testID="globe-borders"
          d={path(BORDERS) ?? ''}
          fill="none"
          stroke={colors.globe.border}
          strokeWidth={0.7}
        />
      )}
      {night.map((cap, i) => (
        <Path key={SHADES[i]} testID="globe-night" d={path(cap) ?? ''} fill={colors.globe.night} />
      ))}
    </Svg>
  );
});
