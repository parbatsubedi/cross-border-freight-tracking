import { test as base, expect, type APIRequestContext, type Page } from "@playwright/test";
import { CORRIDORS } from "../src/lib/corridors";

export const DEMO_PASSWORD = "Freight@2026";
export const PASSWORD = "E2e@Test2026";
const ADMIN_PHONE = process.env.E2E_ADMIN_PHONE ?? "+9779800000000";
const OWNER_PHONE = process.env.E2E_OWNER_PHONE ?? "+9779800000001";
export const DEVICE_KEY = process.env.E2E_DEVICE_KEY ?? "dev-device-ingest-key";

export const uid = () => Math.random().toString(36).slice(2, 8).toUpperCase();
export const phone = () => `+97798${String(Math.floor(Math.random() * 1e8)).padStart(8, "0")}`;
export const trackingCode = () => `TST-EE-${uid()}`;

/** A point on the Rasuwagadhi corridor, `i` steps of ~20 m apart (outside every seeded geofence). */
export function corridorPoint(i = 0): { latitude: number; longitude: number } {
  return { latitude: 28.05 - i * 0.0002, longitude: 85.238 };
}

type Json = Record<string, unknown>;

/** Thin admin API client for test setup (goes through the Next.js proxy like the browser does). */
export class AdminApi {
  constructor(private request: APIRequestContext, private token: string) {}

  static async login(request: APIRequestContext, phoneNumber = ADMIN_PHONE, password = DEMO_PASSWORD): Promise<AdminApi> {
    const r = await request.post("/api/v1/auth/login", { data: { phone_number: phoneNumber, password } });
    expect(r.ok(), await r.text()).toBeTruthy();
    return new AdminApi(request, (await r.json()).access_token);
  }

  async call<T = Json>(method: "GET" | "POST" | "PATCH" | "DELETE", path: string, data?: unknown): Promise<T> {
    const r = await this.request.fetch(`/api/v1${path}`, { method, data, headers: { Authorization: `Bearer ${this.token}` } });
    expect(r.ok(), `${method} ${path}: ${r.status()} ${await r.text()}`).toBeTruthy();
    return r.status() === 204 ? (undefined as T) : r.json();
  }

  async ownerCompanyId(): Promise<string> {
    const r = await this.request.post("/api/v1/auth/login", { data: { phone_number: OWNER_PHONE, password: DEMO_PASSWORD } });
    return (await r.json()).user.company_id;
  }

  async createUser(role: "SME_OWNER" | "AGENT" | "DRIVER" | "ADMIN", companyId: string | null = null) {
    const p = phone();
    const user = await this.call<Json>("POST", "/users", {
      full_name: `E2E ${role} ${uid()}`, phone_number: p, password: PASSWORD, role, company_id: companyId, preferred_lang: "en",
    });
    return { ...user, phone_number: p } as Json & { phone_number: string; user_id: string };
  }

  /** A shipment on the Rasuwagadhi corridor with one started leg carrying a fresh device and driver. */
  async createTrip(opts: { driverPhone?: string; coldChain?: boolean } = {}) {
    const companyId = await this.ownerCompanyId();
    const device = await this.call<{ device_id: string; device_identifier: string }>("POST", "/devices", {
      device_identifier: `E2E-${uid()}`, device_type: "MOBILE_APP", is_active: true, company_id: companyId,
    });
    const c = CORRIDORS[0];
    const shipment = await this.call<{ shipment_id: string; tracking_code: string; legs: { leg_id: string }[] }>("POST", "/shipments", {
      importer_id: companyId, tracking_code: trackingCode(), cargo_description: `E2E cargo ${uid()}`,
      origin_name: c.origin, destination_name: c.destination, destination_location: c.destinationPoint,
      planned_route: { type: "LineString", coordinates: c.coordinates },
      cold_chain_enabled: !!opts.coldChain, temp_min_c: opts.coldChain ? 2 : null, temp_max_c: opts.coldChain ? 8 : null,
      legs: [{
        leg_sequence: 1, vehicle_plate_no: "BA 9 KHA 1234", driver_name: "E2E Driver",
        driver_phone: opts.driverPhone ?? null, device_id: device.device_id,
        started_at: new Date(Date.now() - 30 * 60_000).toISOString(),
      }],
    });
    return { companyId, device, shipment };
  }

  /** Submit a fix as an IoT tracker would (X-Device-Key). */
  async sendFix(deviceIdentifier: string, point: { latitude: number; longitude: number }, extra: Json = {}, at = new Date()) {
    const r = await this.request.post("/api/v1/telemetry", {
      headers: { "X-Device-Key": DEVICE_KEY },
      data: { device_identifier: deviceIdentifier, ...point, recorded_at: at.toISOString(), speed_kmh: 20, accuracy_m: 8, ...extra },
    });
    expect(r.status(), await r.text()).toBe(201);
    return r.json();
  }
}

export async function loginUI(page: Page, phoneNumber: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Phone number").fill(phoneNumber);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

/**
 * Shared fixtures:
 * - `admin`: API client logged in as the demo admin, for setting up data.
 * - every page fails the test on uncaught errors or console errors (network noise excluded),
 *   and OpenStreetMap tiles are stubbed so tests never depend on the internet.
 */
export const test = base.extend<{ admin: AdminApi; consoleGuard: void }>({
  admin: async ({ request }, use) => {
    await use(await AdminApi.login(request));
  },
  consoleGuard: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
      page.on("console", (m) => {
        if (m.type() !== "error") return;
        const text = m.text();
        if (/Failed to load resource|WebSocket connection|ERR_INTERNET_DISCONNECTED|net::ERR/.test(text)) return;
        problems.push(`console.error: ${text}`);
      });
      await page.route(/tile\.openstreetmap\.org/, (route) =>
        route.fulfill({
          contentType: "image/png",
          body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=", "base64"),
        }),
      );
      await use();
      expect(problems, problems.join("\n")).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
