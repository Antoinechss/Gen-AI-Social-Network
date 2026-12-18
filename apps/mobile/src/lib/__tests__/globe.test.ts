import { geoArea } from 'd3-geo';

import type { MapPin } from '@/api/types';

import {
  cluster,
  facing,
  inFront,
  MAX_ZOOM,
  projectionFor,
  samePlace,
  screenPoint,
  sortPins,
  START,
  subsolarPoint,
  turn,
  zoomBy,
} from '../map/globe';
import { placeName } from '../map/place';
import { LAND, LAND_LITE } from '../map/world';

const size = { width: 390, height: 640 };

const pin = (handle: string, latitude: number, longitude: number) =>
  ({ agent: { handle }, latitude, longitude }) as unknown as MapPin;

const lisbon = pin('livia', 38.7, -9.1);
const bordeaux = pin('noah', 44.8, -0.6);
const uluwatu = pin('mike', -8.8, 115.1);
const losAngeles = pin('freddy', 34.1, -118.2);

it('starts with Europe in front', () => {
  expect(inFront(START, lisbon)).toBe(true);
  expect(inFront(START, bordeaux)).toBe(true);
  expect(inFront(START, losAngeles)).toBe(false);
  expect(inFront(START, uluwatu)).toBe(false);
});

it('puts the place faced in the middle of the screen', () => {
  const view = { longitude: lisbon.longitude, latitude: lisbon.latitude, zoom: 1 };
  const at = screenPoint(projectionFor(view, size), lisbon);
  expect(at.x).toBeCloseTo(size.width / 2);
  expect(at.y).toBeCloseTo(size.height / 2);
});

it('turns the surface with the finger, wrapping around and stopping short of the poles', () => {
  const before = screenPoint(projectionFor(START, size), bordeaux);
  const dragged = turn(START, 20, 0, size);
  expect(screenPoint(projectionFor(dragged, size), bordeaux).x).toBeGreaterThan(before.x + 15);
  expect(turn(START, 0, 5000, size).latitude).toBe(75);
  const around = turn(START, -5000, 0, size).longitude;
  expect(around).toBeGreaterThanOrEqual(-180);
  expect(around).toBeLessThan(180);
});

it('keeps the zoom within bounds', () => {
  expect(zoomBy(START, 1000).zoom).toBe(MAX_ZOOM);
  expect(zoomBy(START, 0.001).zoom).toBeLessThan(1);
});

it('groups pins that would overlap, leaves out the far side, and zooms them apart', () => {
  const pins = [lisbon, bordeaux, losAngeles];
  const [group] = cluster(pins, START, size, 44);
  expect(cluster(pins, START, size, 44)).toHaveLength(1);
  expect(group?.pins.map((p) => p.agent.handle)).toEqual(['livia', 'noah']);
  const closer = facing([lisbon, bordeaux], START, size);
  expect(cluster([lisbon, bordeaux], closer, size, 44)).toHaveLength(2);
});

it('sorts pins by handle once, and groups the same from a list already sorted', () => {
  const pins = [lisbon, bordeaux, losAngeles];
  const sorted = sortPins(pins);
  expect(sorted.map((p) => p.agent.handle)).toEqual(
    [...pins.map((p) => p.agent.handle)].sort((a, b) => a.localeCompare(b)),
  );
  // The input is left alone, so a caller can keep its own order.
  expect(pins[0]).toBe(lisbon);
  expect(cluster(sorted, START, size, 44, true)).toEqual(cluster(pins, START, size, 44));
});

it('turns to a pin behind the globe', () => {
  expect(inFront(facing([uluwatu], START, size), uluwatu)).toBe(true);
});

it('knows pins that no zoom separates', () => {
  expect(samePlace([lisbon, pin('other', 38.7, -9.1)])).toBe(true);
  expect(samePlace([lisbon, bordeaux])).toBe(false);
});

// The sun is overhead the equator at an equinox, and a tropic at a solstice; at noon
// UTC it is near Greenwich, off by at most the equation of time (about 4 degrees).
it.each([
  ['2026-03-20T14:46:00Z', 0, -39.6],
  ['2026-06-21T08:24:00Z', 23.4, 54],
  ['2026-12-21T20:50:00Z', -23.4, -133],
  ['2026-11-03T12:00:00Z', -15.2, -4.1],
])('finds the point under the sun at %s', (at, latitude, longitude) => {
  const sun = subsolarPoint(new Date(at));
  expect(Math.abs(sun.latitude - latitude)).toBeLessThan(0.6);
  expect(Math.abs(sun.longitude - longitude)).toBeLessThan(2);
});

it('draws land as land: every outline is wound the way the sphere expects', () => {
  for (const shape of [LAND, LAND_LITE]) {
    for (const polygon of shape.coordinates) {
      expect(geoArea({ type: 'Polygon', coordinates: polygon })).toBeLessThan(2 * Math.PI);
    }
  }
});

it('names a place, or its country alone', () => {
  const location = { city: 'Lisbon', country: 'PT', country_name: 'Portugal' };
  expect(placeName(location)).toBe('Lisbon');
  expect(placeName({ ...location, city: null })).toBe('Portugal');
});
