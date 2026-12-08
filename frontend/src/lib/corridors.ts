/** Planned-route templates for the two Nepal–China corridors ([lon, lat], approximate waypoints). */
export interface Corridor {
  key: string;
  label: string;
  origin: string;
  destination: string;
  destinationPoint: { latitude: number; longitude: number };
  coordinates: [number, number][];
}

const latLon = (pts: [number, number][]) => pts.map(([lat, lon]) => [lon, lat] as [number, number]);

export const CORRIDORS: Corridor[] = [
  {
    key: "rasuwagadhi",
    label: "Kerung → Rasuwagadhi → Pasang Lhamu Hwy → Kathmandu",
    origin: "Gyirong (Kerung) Port, Tibet, China",
    destination: "Chobhar Dry Port, Kathmandu",
    destinationPoint: { latitude: 27.6615, longitude: 85.291 },
    coordinates: latLon([
      [28.2775, 85.378], [28.256, 85.373], [28.205, 85.36], [28.16, 85.345], [28.111, 85.297], [28.056, 85.242],
      [28.02, 85.215], [27.969, 85.185], [27.895, 85.16], [27.85, 85.205], [27.818, 85.246], [27.81, 85.25],
      [27.77, 85.29], [27.734, 85.302], [27.693, 85.281], [27.6615, 85.291],
    ]),
  },
  {
    key: "tatopani",
    label: "Zhangmu → Tatopani → Araniko Hwy → Kathmandu",
    origin: "Zhangmu, Tibet, China",
    destination: "Chobhar Dry Port, Kathmandu",
    destinationPoint: { latitude: 27.6615, longitude: 85.291 },
    coordinates: latLon([
      [27.944, 85.939], [27.86, 85.91], [27.786, 85.897], [27.7, 85.836], [27.638, 85.706], [27.62, 85.555],
      [27.632, 85.521], [27.665, 85.46], [27.671, 85.4298], [27.678, 85.349], [27.658, 85.324], [27.6615, 85.291],
    ]),
  },
];
