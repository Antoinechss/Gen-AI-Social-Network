import type { MapPin } from '@/api/types';

import { WORLD } from '../map/land';
import { placeName } from '../map/place';
import {
  clamp,
  cluster,
  fit,
  minScale,
  pan,
  project,
  samePlace,
  toScreen,
  zoomAt,
} from '../map/viewport';

const size = { width: 390, height: 600 };

const pin = (handle: string, latitude: number, longitude: number) =>
  ({ agent: { handle }, latitude, longitude }) as unknown as MapPin;

const lisbon = pin('livia', 38.7, -9.1);
const bordeaux = pin('noah', 44.8, -0.6);
const losAngeles = pin('freddy', 34.1, -118.2);

it('projects degrees onto the outline, north up', () => {
  expect(project({ latitude: WORLD.north, longitude: -180 })).toEqual({ x: 0, y: 0 });
  expect(project({ latitude: 0, longitude: 0 })).toEqual({ x: 180, y: WORLD.north });
});

it('never zooms out past the whole world, which it centres', () => {
  const view = clamp({ scale: 0.001, x: 50, y: 50 }, size);
  expect(view.scale).toBe(minScale(size));
  expect(view.x).toBeCloseTo(0);
  expect(view.y).toBeLessThan(0);
});

it('opens on all the pins', () => {
  const view = fit([lisbon, losAngeles].map(project), size);
  for (const one of [lisbon, losAngeles]) {
    const at = toScreen(view, project(one));
    expect(at.x).toBeGreaterThan(0);
    expect(at.x).toBeLessThan(size.width);
    expect(at.y).toBeGreaterThan(0);
    expect(at.y).toBeLessThan(size.height);
  }
});

it('zooms around a point, which stays put', () => {
  const before = fit([lisbon].map(project), size);
  const focus = toScreen(before, project(lisbon));
  const after = zoomAt(before, 2, focus, size);
  expect(after.scale).toBeCloseTo(before.scale * 2);
  expect(toScreen(after, project(lisbon)).x).toBeCloseTo(focus.x);
  expect(toScreen(after, project(lisbon)).y).toBeCloseTo(focus.y);
});

it('follows a dragging finger', () => {
  const before = fit([lisbon].map(project), size);
  const after = pan(before, 40, 0, size);
  expect(toScreen(after, project(lisbon)).x).toBeCloseTo(toScreen(before, project(lisbon)).x + 40);
});

it('groups pins that would overlap, until zooming separates them', () => {
  const pins = [lisbon, bordeaux, losAngeles];
  expect(cluster(pins, 1.1, 44).map((c) => c.pins.length)).toEqual([1, 2]);
  expect(cluster(pins, 30, 44)).toHaveLength(3);
});

it('knows pins that no zoom separates', () => {
  expect(samePlace([lisbon, pin('other', 38.7, -9.1)])).toBe(true);
  expect(samePlace([lisbon, bordeaux])).toBe(false);
});

it('names a place, or its country alone', () => {
  const location = { city: 'Lisbon', country: 'PT', country_name: 'Portugal' };
  expect(placeName(location)).toBe('Lisbon, Portugal');
  expect(placeName({ ...location, city: null })).toBe('Portugal');
});
