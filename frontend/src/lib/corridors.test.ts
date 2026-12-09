import { describe, expect, it } from "vitest";
import { CORRIDORS } from "./corridors";

function km([lon1, lat1]: number[], [lon2, lat2]: number[]): number {
  const r = (d: number) => (d * Math.PI) / 180;
  const a = Math.sin(r(lat2 - lat1) / 2) ** 2 + Math.cos(r(lat1)) * Math.cos(r(lat2)) * Math.sin(r(lon2 - lon1) / 2) ** 2;
  return 2 * 6371.0088 * Math.asin(Math.sqrt(a));
}

describe.each(CORRIDORS)("corridor $key", (c) => {
  it("stores [lon, lat] inside the Nepal–Tibet border region", () => {
    for (const [lon, lat] of c.coordinates) {
      expect(lon).toBeGreaterThan(84);
      expect(lon).toBeLessThan(87);
      expect(lat).toBeGreaterThan(27);
      expect(lat).toBeLessThan(28.5);
    }
  });

  it("runs from the border down to the destination", () => {
    const [start, end] = [c.coordinates[0], c.coordinates.at(-1)!];
    expect(start[1]).toBeGreaterThan(27.9); // starts at the Chinese border
    expect(end).toEqual([c.destinationPoint.longitude, c.destinationPoint.latitude]);
  });

  it("has no implausible jumps between waypoints", () => {
    for (let i = 1; i < c.coordinates.length; i++) {
      expect(km(c.coordinates[i - 1], c.coordinates[i])).toBeLessThan(30);
    }
  });

  it("is a plausible corridor length", () => {
    let total = 0;
    for (let i = 1; i < c.coordinates.length; i++) total += km(c.coordinates[i - 1], c.coordinates[i]);
    expect(total).toBeGreaterThan(60);
    expect(total).toBeLessThan(250);
  });
});

it("corridor keys are unique", () => {
  expect(new Set(CORRIDORS.map((c) => c.key)).size).toBe(CORRIDORS.length);
});
