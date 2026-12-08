/** Circular polygon ring ([lon, lat] pairs, closed) around a centre — used to draw new geofences. */
export function circleRing(lat: number, lon: number, radiusM: number, vertices = 32): [number, number][] {
  const phi = (lat * Math.PI) / 180;
  const mLat = 111132.92 - 559.82 * Math.cos(2 * phi) + 1.175 * Math.cos(4 * phi);
  const mLon = 111412.84 * Math.cos(phi) - 93.5 * Math.cos(3 * phi);
  const ring: [number, number][] = [];
  for (let i = 0; i < vertices; i++) {
    const a = (2 * Math.PI * i) / vertices;
    ring.push([lon + (radiusM * Math.cos(a)) / mLon, lat + (radiusM * Math.sin(a)) / mLat]);
  }
  ring.push(ring[0]);
  return ring;
}

/** GeoJSON [lon, lat] -> Leaflet [lat, lon]. */
export const toLatLng = (c: number[]): [number, number] => [c[1], c[0]];

export const NEPAL_CENTER: [number, number] = [27.95, 85.35];
