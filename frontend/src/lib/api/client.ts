import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type S = components["schemas"];
export type ShipmentStatus = S["ShipmentRead"]["status"];
export type AlertType = S["AlertEventRead"]["event_type"];
export type ZoneType = S["GeofenceRead"]["zone_type"];
export type Role = S["UserRead"]["role"];
export type Lang = S["UserRead"]["preferred_lang"];

/** Structural geofence type accepted by map components (response data uses plain arrays, not tuples). */
export interface GeofenceLike {
  geofence_id: string;
  name: string;
  zone_type: ZoneType;
  is_active: boolean;
  boundary: { coordinates: number[][][] };
}

export const TOKEN_KEY = "freight.token";
export const USER_KEY = "freight.user";

export function getToken(): string | null {
  return typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Turns FastAPI error bodies ({detail: string} or validation lists) into one readable message. */
export function describeError(body: unknown, fallback = "Request failed"): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: (string | number)[]; msg?: string }) => {
          const field = d.loc?.filter((p) => p !== "body").join(".");
          return field ? `${field}: ${d.msg}` : d.msg;
        })
        .join("; ");
    }
  }
  return fallback;
}

const auth: Middleware = {
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ request, response }) {
    if (response.status === 401 && !request.url.includes("/auth/") && typeof window !== "undefined") {
      window.localStorage.removeItem(TOKEN_KEY);
      window.localStorage.removeItem(USER_KEY);
      window.location.href = "/login";
    }
    return response;
  },
};

export const api = createClient<paths>({ baseUrl: "/api/v1" });
api.use(auth);

/** Await an openapi-fetch call and return its data, throwing ApiError on failure. */
export async function call<T>(p: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await p;
  if (error !== undefined || !response.ok) {
    throw new ApiError(response.status, describeError(error, `${response.status} ${response.statusText}`));
  }
  return data as T;
}
