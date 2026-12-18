/**
 * The globe's geometry: where it is turned, where pins land on screen, and where the
 * sun stands. Angles are degrees.
 */
import { geoDistance, geoOrthographic, type Projection } from 'd3-geo';

import type { MapPin } from '@/api/types';

export interface Size {
  width: number;
  height: number;
}

export interface Point {
  x: number;
  y: number;
}

/** The place facing the viewer, and how close. */
export interface View {
  longitude: number;
  latitude: number;
  zoom: number;
}

/** Europe in front. */
export const START: View = { longitude: 10, latitude: 45, zoom: 1 };
export const MIN_ZOOM = 0.8;
export const MAX_ZOOM = 8;
/** Further and the globe would flip over its poles. */
const MAX_LATITUDE = 75;

const between = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);
const wrap = (longitude: number) => ((((longitude + 180) % 360) + 360) % 360) - 180;
const radians = (degrees: number) => (degrees * Math.PI) / 180;
const degrees = (angle: number) => (angle * 180) / Math.PI;

export function radius(size: Size, zoom: number): number {
  return (Math.min(size.width, size.height) / 2) * 0.9 * zoom;
}

export function projectionFor(view: View, size: Size): Projection {
  return geoOrthographic()
    .rotate([-view.longitude, -view.latitude])
    .scale(radius(size, view.zoom))
    .translate([size.width / 2, size.height / 2])
    .clipAngle(90)
    .precision(1);
}

/** Turns the globe with a finger that travelled (dx, dy): the surface follows it. */
export function turn(view: View, dx: number, dy: number, size: Size): View {
  const perPoint = degrees(1 / radius(size, view.zoom));
  // Parallels are shorter away from the equator: a degree of longitude covers less.
  const across = perPoint / Math.max(Math.cos(radians(view.latitude)), 0.35);
  return {
    ...view,
    longitude: wrap(view.longitude - dx * across),
    latitude: between(view.latitude + dy * perPoint, -MAX_LATITUDE, MAX_LATITUDE),
  };
}

/** What a motion step asks of the view (see motion.ts). */
export interface Move {
  dx: number;
  dy: number;
  longitude: number;
  latitude: number;
  zoom: number;
}

/** The view after a step: a finger's travel, degrees to add and a zoom factor. */
export function move(view: View, by: Move & { at?: View | null }, size: Size): View {
  if (by.at) return by.at;
  const turned = turn(view, by.dx, by.dy, size);
  return zoomBy(
    {
      ...turned,
      longitude: wrap(turned.longitude + by.longitude),
      latitude: between(turned.latitude + by.latitude, -MAX_LATITUDE, MAX_LATITUDE),
    },
    by.zoom,
  );
}

export function zoomBy(view: View, factor: number): View {
  return { ...view, zoom: between(view.zoom * factor, MIN_ZOOM, MAX_ZOOM) };
}

/** Whether a place is on the half of the globe the viewer sees. */
export function inFront(view: View, pin: MapPin): boolean {
  const away = geoDistance([pin.longitude, pin.latitude], [view.longitude, view.latitude]);
  return away < Math.PI / 2 - 0.05;
}

export function screenPoint(projection: Projection, pin: MapPin): Point {
  const [x, y] = projection([pin.longitude, pin.latitude]) ?? [0, 0];
  return { x, y };
}

export interface Cluster {
  pins: MapPin[];
  /** Where it is drawn: on its first pin. */
  point: Point;
}

/** Groups the pins in front that would overlap on screen (closer than `reach`). */
export function sortPins(pins: MapPin[]): MapPin[] {
  return [...pins].sort((a, b) => a.agent.handle.localeCompare(b.agent.handle));
}

/**
 * The pins that share a spot on screen, as one group each. They come in handle order, so that
 * who joins whom doesn't depend on the order the server sent: a caller that does this on every
 * frame sorts once (`sortPins`) and passes `sorted`.
 */
export function cluster(
  pins: MapPin[],
  view: View,
  size: Size,
  reach: number,
  sorted = false,
): Cluster[] {
  const projection = projectionFor(view, size);
  const clusters: Cluster[] = [];
  const ordered = sorted ? pins : sortPins(pins);
  for (const pin of ordered) {
    if (!inFront(view, pin)) continue;
    const point = screenPoint(projection, pin);
    const near = clusters.find((c) => Math.hypot(c.point.x - point.x, c.point.y - point.y) < reach);
    if (near) near.pins.push(pin);
    else clusters.push({ pins: [pin], point });
  }
  return clusters;
}

/** Whether zooming in can never separate these pins. */
export function samePlace(pins: MapPin[]): boolean {
  return pins.every((p) => p.latitude === pins[0]?.latitude && p.longitude === pins[0]?.longitude);
}

/** The view with these pins in front, close enough to pull them apart. */
export function facing(pins: MapPin[], view: View, size: Size): View {
  const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
  const centre = {
    longitude: mean(pins.map((p) => p.longitude)),
    latitude: between(mean(pins.map((p) => p.latitude)), -MAX_LATITUDE, MAX_LATITUDE),
  };
  const spread = Math.max(
    ...pins.map((p) => geoDistance([p.longitude, p.latitude], [centre.longitude, centre.latitude])),
    0.01,
  );
  // The furthest pin lands about two thirds of the way to the screen's edge.
  const close = 0.65 / Math.sin(Math.min(spread, Math.PI / 2));
  const zoom = samePlace(pins) ? view.zoom : Math.max(view.zoom * 1.5, close);
  return { ...centre, zoom: between(zoom, MIN_ZOOM, MAX_ZOOM) };
}

/**
 * The point on Earth with the sun straight overhead (low-precision formulas of the
 * Astronomical Almanac, good to a fraction of a degree: plenty for a shadow).
 */
export function subsolarPoint(at: Date): { longitude: number; latitude: number } {
  const days = (at.getTime() - Date.UTC(2000, 0, 1, 12)) / 86_400_000;
  const anomaly = radians(357.529 + 0.98560028 * days);
  const mean = 280.459 + 0.98564736 * days;
  const ecliptic = radians(mean + 1.915 * Math.sin(anomaly) + 0.02 * Math.sin(2 * anomaly));
  const tilt = radians(23.439 - 0.00000036 * days);
  const ascension = Math.atan2(Math.cos(tilt) * Math.sin(ecliptic), Math.cos(ecliptic));
  const siderealTime = 280.46061837 + 360.98564736629 * days;
  return {
    longitude: wrap(degrees(ascension) - siderealTime),
    latitude: degrees(Math.asin(Math.sin(tilt) * Math.sin(ecliptic))),
  };
}
