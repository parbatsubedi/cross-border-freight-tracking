"use client";

import { Circle, useMapEvents } from "react-leaflet";
import type { GeofenceLike, S, ZoneType } from "@/lib/api/client";
import { BaseMap, GeofenceLayer } from "./common";

function ClickToPick({ onPick }: { onPick: (lat: number, lon: number) => void }) {
  useMapEvents({ click: (e) => onPick(e.latlng.lat, e.latlng.lng) });
  return null;
}

export interface GeofenceEditorMapProps {
  geofences: GeofenceLike[];
  draft: { lat: number; lon: number; radius: number } | null;
  onPick: (lat: number, lon: number) => void;
  zoneLabel?: (z: ZoneType) => string;
}

export default function GeofenceEditorMap({ geofences, draft, onPick, zoneLabel }: GeofenceEditorMapProps) {
  return (
    <BaseMap height={560}>
      <GeofenceLayer geofences={geofences} label={zoneLabel} />
      {draft && <Circle center={[draft.lat, draft.lon]} radius={draft.radius} pathOptions={{ color: "#1f5bbf", dashArray: "5 5" }} />}
      <ClickToPick onPick={onPick} />
    </BaseMap>
  );
}
