import { memo } from 'react';
import Svg, { Circle } from 'react-native-svg';

import { colors } from '@/theme';

const STARS = 140;

/** The same sky every time: numbers from a fixed seed. */
function stars() {
  let seed = 7;
  const next = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  return Array.from({ length: STARS }, () => ({
    x: next(),
    y: next(),
    r: 0.4 + next() * next() * 1.2,
    opacity: 0.25 + next() * 0.6,
  }));
}

const SKY = stars();

export const Starfield = memo(function Starfield({
  width,
  height,
}: {
  width: number;
  height: number;
}) {
  return (
    <Svg width={width} height={height} accessible={false}>
      {SKY.map((star, i) => (
        <Circle
          key={i}
          cx={star.x * width}
          cy={star.y * height}
          r={star.r}
          fill={colors.globe.star}
          opacity={star.opacity}
        />
      ))}
    </Svg>
  );
});
