import type { BrowserContext, Page } from "@playwright/test";
import { corridorPoint, expect, loginUI, test } from "./fixtures";

/**
 * Headless Chrome does not notify existing watchPosition() watchers when the emulated location
 * changes, so movement is driven through a small stub: `moveTo(page, point)` delivers one GPS fix
 * to every watcher, exactly like a phone's location update.
 */
async function stubGeolocation(context: BrowserContext) {
  await context.addInitScript(() => {
    const watchers = new Map<number, PositionCallback>();
    let next = 1;
    const geo = {
      watchPosition(ok: PositionCallback) {
        const id = next++;
        watchers.set(id, ok);
        return id;
      },
      clearWatch(id: number) {
        watchers.delete(id);
      },
      getCurrentPosition() {},
    };
    Object.defineProperty(navigator, "geolocation", { value: geo, configurable: true });
    (window as unknown as { __moveTo: (lat: number, lon: number, acc: number) => number }).__moveTo = (lat, lon, acc) => {
      const pos = {
        timestamp: Date.now(),
        coords: { latitude: lat, longitude: lon, accuracy: acc, altitude: null, altitudeAccuracy: null, heading: null, speed: 5 },
      } as unknown as GeolocationPosition;
      watchers.forEach((cb) => cb(pos));
      return watchers.size;
    };
  });
}

async function moveTo(page: Page, p: { latitude: number; longitude: number }, accuracy = 12) {
  const watching = await page.evaluate(([lat, lon, acc]) =>
    (window as unknown as { __moveTo: (a: number, b: number, c: number) => number }).__moveTo(lat, lon, acc),
    [p.latitude, p.longitude, accuracy] as const);
  expect(watching, "no active watchPosition() watcher").toBeGreaterThan(0);
}

test.describe("driver app (phone)", () => {
  test("shows a clear message when no trip is assigned", async ({ page, admin }) => {
    await loginUI(page, (await admin.createUser("DRIVER")).phone_number);
    await expect(page.getByText("No active trips are assigned to your phone number.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Start tracking" })).toHaveCount(0);
  });

  test("streams GPS, buffers fixes offline and syncs them when back online", async ({ page, context, admin }) => {
    const driver = await admin.createUser("DRIVER");
    const { shipment } = await admin.createTrip({ driverPhone: driver.phone_number });

    await stubGeolocation(context);
    await loginUI(page, driver.phone_number);

    await expect(page.getByRole("button", { name: new RegExp(shipment.tracking_code) })).toBeVisible();
    const stat = (label: string) => page.getByText(label, { exact: true }).locator("xpath=following-sibling::dd");

    await page.getByRole("button", { name: "Start tracking" }).click();
    await expect(page.getByText("Tracking active")).toBeVisible();
    await moveTo(page, corridorPoint(0));
    await expect(stat("Fixes sent")).toHaveText("1");
    await page.waitForTimeout(1100); // distinct timestamps
    await moveTo(page, corridorPoint(1));
    await expect(stat("Fixes sent")).toHaveText("2");
    await expect(stat("GPS accuracy")).toHaveText("±12 m");
    await expect(stat("Current zone")).toHaveText("Outside all zones");
    await expect(page.getByRole("button", { name: new RegExp(shipment.tracking_code) })).toBeDisabled();

    // Lose signal in the gorge: fixes are queued locally.
    await context.setOffline(true);
    for (let i = 2; i <= 4; i++) {
      await page.waitForTimeout(1100);
      await moveTo(page, corridorPoint(i));
    }
    await expect(stat("Waiting to upload")).toHaveText("3");
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem("freight.driver.queue") ?? "[]").length)).toBe(3);

    // Signal returns: the queue is flushed as an offline batch.
    await context.setOffline(false);
    await expect(stat("Waiting to upload")).toHaveText("0");
    await expect(stat("Fixes sent")).toHaveText("5");
    expect(await page.evaluate(() => localStorage.getItem("freight.driver.queue"))).toBe("[]");

    await page.getByRole("button", { name: "Stop tracking" }).click();
    await expect(page.getByText("Tracking stopped")).toBeVisible();

    // The server stored the fixes, including the offline-synced ones.
    const track = await admin.call<{ is_offline_sync: boolean }[]>("GET", `/shipments/${shipment.shipment_id}/track`);
    expect(track).toHaveLength(5);
    expect(track.filter((p) => p.is_offline_sync)).toHaveLength(3);
  });

  test("fixes rejected by the server are not queued forever", async ({ page, context, admin }) => {
    const driver = await admin.createUser("DRIVER");
    const { shipment } = await admin.createTrip({ driverPhone: driver.phone_number });
    await stubGeolocation(context);
    await loginUI(page, driver.phone_number);
    await expect(page.getByRole("button", { name: new RegExp(shipment.tracking_code) })).toBeVisible();

    // The trip ends while the app is open (e.g. hand-over at customs).
    await admin.call("PATCH", `/shipments/${shipment.shipment_id}/legs/${shipment.legs[0].leg_id}`, {
      ended_at: new Date(Date.now() - 60_000).toISOString(),
    });
    await page.getByRole("button", { name: "Start tracking" }).click();
    await moveTo(page, corridorPoint(0));
    await expect(page.getByText(/not assigned to you/)).toBeVisible();
    const stat = (label: string) => page.getByText(label, { exact: true }).locator("xpath=following-sibling::dd");
    await expect(stat("Waiting to upload")).toHaveText("0");
  });

  test("denied location permission is explained", async ({ page, admin }) => {
    const driver = await admin.createUser("DRIVER");
    await admin.createTrip({ driverPhone: driver.phone_number });
    await loginUI(page, driver.phone_number); // no geolocation permission granted
    await page.getByRole("button", { name: "Start tracking" }).click();
    await expect(page.getByText(/Location permission denied/)).toBeVisible();
    await expect(page.getByText("Tracking stopped")).toBeVisible();
  });
});
