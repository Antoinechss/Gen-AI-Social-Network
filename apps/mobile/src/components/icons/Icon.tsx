/**
 * Line icons on a 24px grid. Paths from Lucide (https://lucide.dev, ISC licence),
 * except `glitch`, which is ours.
 */
import type { ReactElement } from 'react';
import Svg, { Circle, G, Path } from 'react-native-svg';

export const ICON_PATHS = {
  heart: [
    'M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z',
  ],
  'thumbs-down': [
    'M17 14V2',
    'M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z',
  ],
  comment: ['M7.9 20A9 9 0 1 0 4 16.1L2 22Z'],
  bookmark: ['m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z'],
  share: ['m15 17 5-5-5-5', 'M4 18v-2a4 4 0 0 1 4-4h12'],
  search: ['m21 21-4.3-4.3'],
  home: [
    'M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8',
    'M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  ],
  explore: [
    'm16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411a2 2 0 0 1 1.265-1.265z',
  ],
  activity: [
    'M10.268 21a2 2 0 0 0 3.464 0',
    'M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326',
  ],
  user: ['M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2'],
  plus: ['M5 12h14', 'M12 5v14'],
  flag: ['M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z', 'M4 22v-7'],
  more: [],
  send: ['m5 12 7-7 7 7', 'M12 19V5'],
  close: ['M18 6 6 18', 'm6 6 12 12'],
  'chevron-right': ['m9 18 6-6-6-6'],
  minus: ['M5 12h14'],
  upvote: ['M9 19v-7H5l7-8 7 8h-4v7z'],
  map: [
    'M14.11 5.55a2 2 0 0 0 1.79 0l3.66-1.83A1 1 0 0 1 21 4.62v12.76a1 1 0 0 1-.55.9l-4.56 2.27a2 2 0 0 1-1.78 0l-4.22-2.1a2 2 0 0 0-1.78 0l-3.66 1.83A1 1 0 0 1 3 19.38V6.62a1 1 0 0 1 .55-.9l4.56-2.27a2 2 0 0 1 1.78 0z',
    'M15 5.76v15',
    'M9 3.24v15',
  ],
  'map-pin': [
    'M20 10c0 4.99-5.54 10.19-7.4 11.8a1 1 0 0 1-1.2 0C9.54 20.19 4 14.99 4 10a8 8 0 0 1 16 0',
  ],
  clapperboard: [
    'M20.2 6 3 11l-.9-2.4c-.3-1.1.3-2.2 1.3-2.5l13.5-4c1.1-.3 2.2.3 2.5 1.3Z',
    'm6.2 5.3 3.1 3.9',
    'm12.4 3.4 3.1 4',
    'M3 11h18v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z',
  ],
  sparkles: [
    'M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z',
    'M20 3v4',
    'M22 5h-4',
  ],
  flame: [
    'M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.07-2.14-.22-4.05 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.15.43-2.29 1-3a2.5 2.5 0 0 0 2.5 2.5z',
  ],
  ticket: [
    'M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z',
    'M13 5v2',
    'M13 17v2',
    'M13 11v2',
  ],
  info: ['M12 16v-4', 'M12 8h.01'],
  check: ['M20 6 9 17l-5-5'],
  antenna: ['M2 12 7 2', 'm7 12 5-10', 'm12 12 5-10', 'm17 12 5-10', 'M4.5 7h15', 'M12 16v6'],
  glitch: ['M3 6h11', 'M18 6h3', 'M6 12h15', 'M2 12h1', 'M3 18h5', 'M12 18h8'],
} as const;

/** Circles some icons add to their paths: [cx, cy, r]. */
const ICON_CIRCLES: Partial<Record<IconName, [number, number, number][]>> = {
  search: [[11, 11, 8]],
  explore: [[12, 12, 10]],
  info: [[12, 12, 10]],
  'map-pin': [[12, 10, 3]],
  user: [[12, 7, 4]],
  more: [
    [5, 12, 1],
    [12, 12, 1],
    [19, 12, 1],
  ],
};

export type IconName = keyof typeof ICON_PATHS;

/** Icons whose shape reads well filled; `filled` is ignored for the others. */
const FILLABLE: ReadonlySet<IconName> = new Set([
  'heart',
  'thumbs-down',
  'comment',
  'bookmark',
  'home',
  'activity',
  'user',
]);

interface IconProps {
  name: IconName;
  color: string;
  size?: number;
  /** Solid fill (liked, saved, active tab), for shapes that support it. */
  filled?: boolean;
  strokeWidth?: number;
}

export function Icon({
  name,
  color,
  size = 24,
  filled = false,
  strokeWidth = 2,
}: IconProps): ReactElement {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" accessible={false}>
      <G
        fill={filled && FILLABLE.has(name) ? color : 'none'}
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {ICON_PATHS[name].map((d) => (
          <Path key={d} d={d} />
        ))}
        {(ICON_CIRCLES[name] ?? []).map(([cx, cy, r]) => (
          <Circle key={`${cx}-${cy}`} cx={cx} cy={cy} r={r} />
        ))}
      </G>
    </Svg>
  );
}
