"use client";

import { CircleMarker, Marker, Polyline, Tooltip } from "react-leaflet";
import type { GeofenceLike, S, ZoneType } from "@/lib/api/client";
import { toLatLng } from "@/lib/geo";
import { BaseMap, FitOnce, GeofenceLayer, truckIcon } from "./common";

export interface ShipmentMapProps {
  route: number[][] | null;
  geofences: GeofenceLike[];
  track: S["TrackPoint"][];
  showRaw: boolean;
  current: { latitude: number; longitude: number } | null;
  live: boolean;
  zoneLabel?: (z: ZoneType) => string;
  height?: number;
}

export default function ShipmentMap({ route, geofences, track, showRaw, current, live, zoneLabel, height }: ShipmentMapProps) {
  const routeLatLng = (route ?? []).map(toLatLng);
  const filtered = track.map((p) => [p.latitude, p.longitude] as [number, number]);
  const fitPoints = [...routeLatLng, ...filtered.slice(-200), ...(current ? [[current.latitude, current.longitude] as [number, number]] : [])];

  return (
    <BaseMap height={height ?? 520}>
      <GeofenceLayer geofences={geofences} label={zoneLabel} />
      {routeLatLng.length > 1 && (
        <Polyline positions={routeLatLng} pathOptions={{ color: "#64748b", weight: 3, dashArray: "6 8", opacity: 0.8 }} />
      )}
      {showRaw &&
        track.map((p, i) => (
          <CircleMarker key={`r${i}`} center={[p.raw_latitude, p.raw_longitude]} radius={3}
                        pathOptions={{ color: "#f18a59", weight: 1, fillOpacity: 0.6 }} />
        ))}
      {filtered.length > 1 && <Polyline positions={filtered} pathOptions={{ color: "#257de0", weight: 4, opacity: 0.9 }} />}
      {current && (
        <Marker position={[current.latitude, current.longitude]} icon={truckIcon(live)}>
          <Tooltip direction="top" offset={[0, -10]}>
            {current.latitude.toFixed(5)}, {current.longitude.toFixed(5)}
          </Tooltip>
        </Marker>
      )}
      <FitOnce points={fitPoints} deps={`${routeLatLng.length}-${filtered.length > 0}`} />
    </BaseMap>
  );
}
