import { describe, expect, it } from "vitest";
import { circleRing, toLatLng } from "./geo";

/** Great-circle distance in metres. */
function haversine([lon1, lat1]: number[], [lon2, lat2]: number[]): number {
  const r = (d: number) => (d * Math.PI) / 180;
  const a = Math.sin(r(lat2 - lat1) / 2) ** 2 + Math.cos(r(lat1)) * Math.cos(r(lat2)) * Math.sin(r(lon2 - lon1) / 2) ** 2;
  return 2 * 6371008.8 * Math.asin(Math.sqrt(a));
}

describe("circleRing", () => {
  const centre: [number, number] = [85.2910, 27.6615]; // Chobhar dry port [lon, lat]
  const ring = circleRing(centre[1], centre[0], 400);

  it("is a closed GeoJSON ring of [lon, lat] pairs", () => {
    expect(ring).toHaveLength(33);
    expect(ring[0]).toEqual(ring.at(-1));
    // First vertex is due east: same latitude, larger longitude.
    expect(ring[0][1]).toBeCloseTo(centre[1], 6);
    expect(ring[0][0]).toBeGreaterThan(centre[0]);
  });

  it("puts every vertex at the requested radius (within 0.5 %)", () => {
    for (const p of ring) expect(Math.abs(haversine(centre, p) - 400)).toBeLessThan(2);
  });

  it("supports a custom vertex count", () => {
    expect(circleRing(28.27, 85.37, 1000, 8)).toHaveLength(9);
  });
});

describe("toLatLng", () => {
  it("swaps GeoJSON [lon, lat] into Leaflet [lat, lon]", () => {
    expect(toLatLng([85.3, 27.7])).toEqual([27.7, 85.3]);
  });
});
