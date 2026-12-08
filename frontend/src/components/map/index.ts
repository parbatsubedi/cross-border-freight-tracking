import dynamic from "next/dynamic";

// Leaflet touches `window`, so maps only render on the client.
export const ShipmentMap = dynamic(() => import("./ShipmentMap"), { ssr: false });
export const GeofenceEditorMap = dynamic(() => import("./GeofenceEditorMap"), { ssr: false });
export const HotspotMap = dynamic(() => import("./HotspotMap"), { ssr: false });
