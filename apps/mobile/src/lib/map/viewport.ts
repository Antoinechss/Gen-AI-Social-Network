/**
 * The map's geometry: which part of the world shows, and where pins land on screen.
 * World units are degrees (see land.ts); a view is a scale and the world point at the
 * viewport's top-left corner.
 */
import type { MapPin } from '@/api/types';

import { WORLD } from './land';

export interface Size {
  width: number;
  height: number;
}

export interface Point {
  x: number;
  y: number;
}

export interface View {
  /** Points per degree. */
  scale: number;
  x: number;
  y: number;
}

export const MAX_SCALE = 60;
/** The closest the first view gets, so that a lone city still shows its surroundings. */
export const FIT_MAX_SCALE = 8;
const FIT_PADDING = 48;

export function project({ latitude, longitude }: { latitude: number; longitude: number }): Point {
  return { x: longitude + 180, y: WORLD.north - latitude };
}

/** The whole world, as large as it fits. */
export function minScale(size: Size): number {
  return Math.min(size.width / WORLD.width, size.height / WORLD.height);
}

/** Keeps the world on screen: centred where it is smaller than the viewport, else filling it. */
export function clamp(view: View, size: Size): View {
  const scale = Math.min(Math.max(view.scale, minScale(size)), MAX_SCALE);
  const axis = (offset: number, world: number, points: number) => {
    const shown = points / scale;
    return shown >= world ? (world - shown) / 2 : Math.min(Math.max(offset, 0), world - shown);
  };
  return {
    scale,
    x: axis(view.x, WORLD.width, size.width),
    y: axis(view.y, WORLD.height, size.height),
  };
}

/** The view showing all these points, with room around them. */
export function fit(points: Point[], size: Size, maxScale = FIT_MAX_SCALE): View {
  if (points.length === 0) return clamp({ scale: 0, x: 0, y: 0 }, size);
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const [left, right] = [Math.min(...xs), Math.max(...xs)];
  const [top, bottom] = [Math.min(...ys), Math.max(...ys)];
  const scale = Math.max(
    minScale(size),
    Math.min(
      maxScale,
      (size.width - 2 * FIT_PADDING) / Math.max(right - left, 1),
      (size.height - 2 * FIT_PADDING) / Math.max(bottom - top, 1),
    ),
  );
  return clamp(
    {
      scale,
      x: (left + right) / 2 - size.width / scale / 2,
      y: (top + bottom) / 2 - size.height / scale / 2,
    },
    size,
  );
}

/** Zooms by `factor`, keeping the world point under `focus` (in points) where it is. */
export function zoomAt(view: View, factor: number, focus: Point, size: Size): View {
  const scale = Math.min(Math.max(view.scale * factor, minScale(size)), MAX_SCALE);
  return clamp(
    {
      scale,
      x: view.x + focus.x / view.scale - focus.x / scale,
      y: view.y + focus.y / view.scale - focus.y / scale,
    },
    size,
  );
}

/** Moves the map with a finger that travelled (dx, dy) points. */
export function pan(view: View, dx: number, dy: number, size: Size): View {
  return clamp({ ...view, x: view.x - dx / view.scale, y: view.y - dy / view.scale }, size);
}

export function toScreen(view: View, point: Point): Point {
  return { x: (point.x - view.x) * view.scale, y: (point.y - view.y) * view.scale };
}

export interface Cluster {
  pins: MapPin[];
  /** Where it is drawn: on its first pin. */
  point: Point;
}

/** Groups pins that would overlap at this scale (closer than `reach` points). */
export function cluster(pins: MapPin[], scale: number, reach: number): Cluster[] {
  const clusters: Cluster[] = [];
  const ordered = [...pins].sort((a, b) => a.agent.handle.localeCompare(b.agent.handle));
  for (const pin of ordered) {
    const point = project(pin);
    const near = clusters.find(
      (c) => Math.hypot(c.point.x - point.x, c.point.y - point.y) * scale < reach,
    );
    if (near) near.pins.push(pin);
    else clusters.push({ pins: [pin], point });
  }
  return clusters;
}

/** Whether zooming in can never separate these pins. */
export function samePlace(pins: MapPin[]): boolean {
  return pins.every((p) => p.latitude === pins[0]?.latitude && p.longitude === pins[0]?.longitude);
}
