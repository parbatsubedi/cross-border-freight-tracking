"use client";

import { Circle, Tooltip } from "react-leaflet";
import type { GeofenceLike, S, ZoneType } from "@/lib/api/client";
import { BaseMap, FitOnce, GeofenceLayer } from "./common";

export interface HotspotMapProps {
  hotspots: S["StopHotspot"][];
  geofences: GeofenceLike[];
  describe: (h: S["StopHotspot"]) => React.ReactNode;
}

export default function HotspotMap({ hotspots, geofences, describe }: HotspotMapProps) {
  const pts = hotspots.map((h) => [h.latitude, h.longitude] as [number, number]);
  return (
    <BaseMap height={480}>
      <GeofenceLayer geofences={geofences} />
      {hotspots.map((h, i) => (
        <Circle
          key={i}
          center={[h.latitude, h.longitude]}
          radius={Math.max(h.radius_m, 150)}
          pathOptions={{ color: h.sanctioned ? "#257de0" : "#dc3c3d", weight: 2, fillOpacity: 0.25 }}
        >
          <Tooltip>{describe(h)}</Tooltip>
        </Circle>
      ))}
      <FitOnce points={pts} deps={String(pts.length)} />
    </BaseMap>
  );
}
