"use client";

import L from "leaflet";
import { useEffect, useRef } from "react";
import { MapContainer, Polygon, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { GeofenceLike, ZoneType } from "@/lib/api/client";
import { NEPAL_CENTER, toLatLng } from "@/lib/geo";

export const ZONE_COLORS: Record<ZoneType, string> = {
  ORIGIN: "#64748b",
  BORDER_PORT: "#d97706",
  CUSTOMS_YARD: "#d97706",
  DESTINATION: "#15803d",
  REST_AREA: "#7c3aed",
};

export function BaseMap({ children, height = 480 }: { children: React.ReactNode; height?: number | string }) {
  return (
    <MapContainer center={NEPAL_CENTER} zoom={9} scrollWheelZoom style={{ height, width: "100%" }}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {children}
    </MapContainer>
  );
}

export function GeofenceLayer({ geofences, label }: { geofences: GeofenceLike[]; label?: (z: ZoneType) => string }) {
  return (
    <>
      {geofences.map((g) => (
        <Polygon
          key={g.geofence_id}
          positions={g.boundary.coordinates.map((ring) => ring.map(toLatLng))}
          pathOptions={{ color: ZONE_COLORS[g.zone_type], weight: 2, fillOpacity: g.is_active ? 0.15 : 0.04, dashArray: g.is_active ? undefined : "4 4" }}
        >
          <Tooltip sticky>
            <strong>{g.name}</strong>
            {label && <><br />{label(g.zone_type)}</>}
          </Tooltip>
        </Polygon>
      ))}
    </>
  );
}

/** Fit the map once to the given points (subsequent updates do not steal the user's view). */
export function FitOnce({ points, deps }: { points: [number, number][]; deps: string }) {
  const map = useMap();
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (points.length === 0 || done.current === deps) return;
    done.current = deps;
    map.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 15 });
  }, [map, points, deps]);
  return null;
}

export function truckIcon(live: boolean) {
  return L.divIcon({ className: "", html: `<div class="truck-marker ${live ? "live" : ""}"></div>`, iconSize: [18, 18], iconAnchor: [9, 9] });
}
