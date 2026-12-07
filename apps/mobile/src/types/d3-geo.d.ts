/**
 * The parts of d3-geo the globe uses (its published types are a separate package,
 * which we don't add). Coordinates are [longitude, latitude], in degrees.
 */
declare module 'd3-geo' {
  export type Position = number[];

  export interface Polygon {
    type: 'Polygon';
    coordinates: Position[][];
  }
  export interface MultiPolygon {
    type: 'MultiPolygon';
    coordinates: Position[][][];
  }
  export interface MultiLineString {
    type: 'MultiLineString';
    coordinates: Position[][];
  }
  export interface LineString {
    type: 'LineString';
    coordinates: Position[];
  }
  export type Shape = Polygon | MultiPolygon | MultiLineString | LineString;

  export interface Projection {
    (point: [number, number]): [number, number] | null;
    rotate(angles: [number, number]): Projection;
    scale(scale: number): Projection;
    translate(point: [number, number]): Projection;
    clipAngle(angle: number): Projection;
    precision(precision: number): Projection;
  }
  export interface GeoPath {
    (shape: Shape): string | null;
    digits(digits: number): GeoPath;
  }
  export interface GeoCircle {
    (): Polygon;
    center(point: [number, number]): GeoCircle;
    radius(degrees: number): GeoCircle;
    precision(degrees: number): GeoCircle;
  }

  export interface GeoGraticule {
    (): MultiLineString;
    step(degrees: [number, number]): GeoGraticule;
  }
  export function geoGraticule(): GeoGraticule;
  export function geoOrthographic(): Projection;
  export function geoPath(projection: Projection): GeoPath;
  export function geoCircle(): GeoCircle;
  /** Great-circle distance, in radians. */
  export function geoDistance(a: [number, number], b: [number, number]): number;
  /** Area on the unit sphere, in steradians. */
  export function geoArea(shape: Shape): number;
}
