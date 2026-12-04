// Writes src/lib/map/world.ts, the globe's geometry, from Natural Earth (public domain,
// https://www.naturalearthdata.com/about/terms-of-use/). No network: download these
// from github.com/nvkelso/natural-earth-vector (v5.1.2, geojson/) into one folder:
// ne_110m_land.geojson, ne_110m_admin_0_boundary_lines_land.geojson, ne_50m_land.geojson
//
//   node scripts/make-globe.mjs path/to/folder
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { geoArea } from 'd3-geo';

const [folder] = process.argv.slice(2);
if (!folder) throw new Error('usage: node scripts/make-globe.mjs <folder with the geojson>');

const read = (name) => JSON.parse(readFileSync(join(folder, name), 'utf8')).features;
const polygons = (features) =>
  features.flatMap(({ geometry }) =>
    geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates,
  );
const lines = (features) =>
  features.flatMap(({ geometry }) =>
    geometry.type === 'LineString' ? [geometry.coordinates] : geometry.coordinates,
  );

// Islands where a genial lives that the 1:110m land leaves out (longitude, latitude).
const ISLANDS = [[115.2, -8.4]]; // Bali

function inside(ring, [x, y]) {
  let within = false;
  ring.forEach(([x1, y1], i) => {
    const [x2, y2] = ring[(i + 1) % ring.length];
    if (y1 > y !== y2 > y && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) within = !within;
  });
  return within;
}

/** Ramer-Douglas-Peucker, in degrees. */
function simplify(points, tolerance) {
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
  if (far <= tolerance) return [points[0], points[points.length - 1]];
  return [
    ...simplify(points.slice(0, index + 1), tolerance).slice(0, -1),
    ...simplify(points.slice(index), tolerance),
  ];
}

const round = (ring) => ring.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10]);

/** d3 reads rings on the sphere: wound the wrong way, a country would be all the rest. */
function wind(polygon) {
  const [outer, ...holes] = polygon;
  if (geoArea({ type: 'Polygon', coordinates: [outer] }) <= 2 * Math.PI) return polygon;
  return [[...outer].reverse(), ...holes.map((hole) => [...hole].reverse())];
}

const land = polygons(read('ne_110m_land.geojson'));
const islands = polygons(read('ne_50m_land.geojson')).filter(([outer]) =>
  ISLANDS.some((point) => inside(outer, point)),
);
const full = [...land, ...islands].map((p) => wind(p.map(round)));
// What is drawn while a finger moves the globe: coarser, without the smallest islands.
const lite = [...land, ...islands]
  .map(([outer]) => round(simplify(outer, 1)))
  .filter((ring) => ring.length > 4)
  .map((ring) => wind([ring]));
const borders = lines(read('ne_110m_admin_0_boundary_lines_land.geojson')).map(round);

const points = (shapes) => JSON.stringify(shapes).split('],[').length;
// As JSON text, parsed when first loaded: far smaller in the app's bytecode than
// thousands of array literals.
const shape = (name, type, coordinates) =>
  `export const ${name}: ${type} = JSON.parse(\n  '${JSON.stringify({ type, coordinates })}',\n);\n`;

writeFileSync(
  new URL('../src/lib/map/world.ts', import.meta.url),
  `// Made by scripts/make-globe.mjs from Natural Earth 1:110m land and borders, plus Bali
// from 1:50m (public domain). Don't edit by hand.
import type { MultiLineString, MultiPolygon } from 'd3-geo';

${shape('LAND', 'MultiPolygon', full)}
${shape('LAND_LITE', 'MultiPolygon', lite)}
${shape('BORDERS', 'MultiLineString', borders)}`,
);
console.log(`land ~${points(full)} points, moving ~${points(lite)}, borders ~${points(borders)}`);
