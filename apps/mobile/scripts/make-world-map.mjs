// Writes src/lib/map/land.ts, the app's world outline, from Natural Earth's 1:50m land
// (public domain, https://www.naturalearthdata.com/about/terms-of-use/). No network:
// download geojson/ne_50m_land.geojson from github.com/nvkelso/natural-earth-vector
// (v5.1.2) and pass it:
//
//   node scripts/make-world-map.mjs path/to/ne_50m_land.geojson
import { readFileSync, writeFileSync } from 'node:fs';

// Equirectangular, one unit per degree: x = longitude + 180, y = NORTH - latitude.
const NORTH = 84;
const SOUTH = -58; // Antarctica is left out: no genial lives there.
// Detail kept: points that move the line by less than this (degrees) are dropped, and so
// are islands smaller than this (square degrees). Bali, about 0.45, stays.
const TOLERANCE = 0.12;
const MIN_AREA = 0.15;

const [source] = process.argv.slice(2);
if (!source) throw new Error('usage: node scripts/make-world-map.mjs <ne_50m_land.geojson>');

const round = (n) => Math.round(n * 10) / 10;
const rings = JSON.parse(readFileSync(source, 'utf8')).features.flatMap(({ geometry }) =>
  geometry.type === 'Polygon' ? geometry.coordinates : geometry.coordinates.flat(),
);

/** Ramer-Douglas-Peucker. */
function simplify(points) {
  if (points.length < 3) return points;
  const [ax, ay] = points[0];
  const [bx, by] = points[points.length - 1];
  const length = Math.hypot(bx - ax, by - ay);
  let far = 0;
  let index = 0;
  for (let i = 1; i < points.length - 1; i++) {
    const [x, y] = points[i];
    const away = length
      ? Math.abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length
      : Math.hypot(x - ax, y - ay);
    if (away > far) [far, index] = [away, i];
  }
  if (far <= TOLERANCE) return [points[0], points[points.length - 1]];
  return [...simplify(points.slice(0, index + 1)).slice(0, -1), ...simplify(points.slice(index))];
}

const area = (ring) =>
  Math.abs(
    ring.reduce((sum, [x, y], i) => {
      const [nx, ny] = ring[(i + 1) % ring.length];
      return sum + x * ny - nx * y;
    }, 0) / 2,
  );

const kept = rings
  .filter((ring) => ring.some(([, lat]) => lat > SOUTH) && area(ring) >= MIN_AREA)
  .map(simplify)
  .filter((ring) => ring.length > 3);

const path = kept
  .map((ring) => {
    const points = ring.map(([lon, lat]) => `${round(lon + 180)} ${round(NORTH - lat)}`);
    return `M${points.filter((p, i) => p !== points[i - 1]).join('L')}Z`;
  })
  .join('');

writeFileSync(
  new URL('../src/lib/map/land.ts', import.meta.url),
  `// Made by scripts/make-world-map.mjs from Natural Earth 1:50m land (public domain).
// Don't edit by hand.
export const WORLD = { width: 360, height: ${NORTH - SOUTH}, north: ${NORTH} } as const;

export const LAND_PATH =
  '${path}';
`,
);
console.log(`${kept.length} rings, ${path.length} characters`);
