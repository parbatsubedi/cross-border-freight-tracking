import { corridorPoint, expect, loginUI, test, trackingCode, uid } from "./fixtures";

test.describe("dashboard", () => {
  test("shows KPIs, searches and filters shipments, and opens one", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    const owner = await admin.createUser("SME_OWNER", await admin.ownerCompanyId());
    await loginUI(page, owner.phone_number);

    for (const kpi of ["Active shipments", "Alerts (24 h)", "Devices reporting (1 h)", "Cold-chain shipments"]) {
      await expect(page.getByText(kpi, { exact: true })).toBeVisible();
    }
    const table = page.locator("table").first();
    await page.getByRole("searchbox", { name: "Search" }).fill(shipment.tracking_code);
    await expect(table.locator("tbody tr")).toHaveCount(1);
    await expect(table.getByRole("link", { name: shipment.tracking_code })).toBeVisible();

    // A freshly created shipment is CREATED: filtering by Delivered hides it.
    await page.getByRole("combobox", { name: "Status" }).selectOption("DELIVERED");
    await expect(page.getByText("Nothing here yet")).toBeVisible();
    await page.getByRole("combobox", { name: "Status" }).selectOption("CREATED");
    await table.getByRole("link", { name: shipment.tracking_code }).click();
    await expect(page).toHaveURL(new RegExp(`/shipments/${shipment.shipment_id}$`));
  });

  test("live alert feed receives new alerts without a reload", async ({ page, admin }) => {
    const { device } = await admin.createTrip();
    await loginUI(page, (await admin.createUser("SME_OWNER", await admin.ownerCompanyId())).phone_number);
    await expect(page.getByText("Live", { exact: true })).toBeVisible();
    await admin.sendFix(device.device_identifier, corridorPoint(), { door_open: true });
    await expect(page.locator("ol li").filter({ hasText: "Container door opened" }).first()).toBeVisible();
  });
});

test.describe("create shipment", () => {
  test("SME owner creates a shipment with legs and lands on its page", async ({ page, admin }) => {
    const owner = await admin.createUser("SME_OWNER", await admin.ownerCompanyId());
    await loginUI(page, owner.phone_number);
    await page.locator("aside").getByRole("link", { name: "New shipment" }).click();
    await expect(page.getByRole("heading", { name: "Create shipment" })).toBeVisible();

    const code = trackingCode();
    await page.getByLabel("Tracking code").fill(code.toLowerCase());
    await page.getByLabel("Cargo", { exact: true }).fill(`Solar inverters ${uid()}`);
    await expect(page.getByLabel("Importer")).toBeDisabled(); // pre-set to the owner's company
    await expect(page.getByLabel("Origin")).toHaveValue(/Kerung/);
    await page.getByLabel("Planned corridor").selectOption("tatopani");
    await expect(page.getByLabel("Origin")).toHaveValue(/Zhangmu/);

    await page.getByLabel("Vehicle").first().fill("BA 1 KHA 2026");
    await page.getByRole("button", { name: "+ Add leg" }).click();
    await expect(page.locator("fieldset")).toHaveCount(3);
    await page.locator("fieldset").nth(2).getByRole("button", { name: "Remove" }).click();
    await expect(page.locator("fieldset")).toHaveCount(2);

    await page.getByLabel("Enable cold-chain monitoring").check();
    await page.getByLabel("Min °C").fill("2");
    await page.getByLabel("Max °C").fill("8");
    await page.getByRole("button", { name: "Create", exact: true }).click();

    await expect(page).toHaveURL(/\/shipments\/[0-9a-f-]{36}$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(code); // stored upper-case
    await expect(page.getByText("❄ Cold chain 2–8 °C")).toBeVisible();
    await expect(page.getByText("Leg 1", { exact: true })).toBeVisible();
    await expect(page.getByText("Leg 2", { exact: true })).toBeVisible();
    await expect(page.getByText("BA 1 KHA 2026")).toBeVisible();
  });

  test("server validation errors are shown on the form", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    const owner = await admin.createUser("SME_OWNER", await admin.ownerCompanyId());
    await loginUI(page, owner.phone_number);
    await page.goto("/shipments/new");
    await page.getByLabel("Tracking code").fill(shipment.tracking_code); // already used
    await page.getByLabel("Cargo", { exact: true }).fill("Duplicate cargo");
    await page.getByRole("button", { name: "Create", exact: true }).click();
    await expect(page.getByText(/already exists/)).toBeVisible();
    await expect(page).toHaveURL(/\/shipments\/new$/);
  });
});

test.describe("shipment detail", () => {
  test("map, legs, details form and leg controls work", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    await loginUI(page, (await admin.createUser("SME_OWNER", await admin.ownerCompanyId())).phone_number);
    await page.goto(`/shipments/${shipment.shipment_id}`);

    await expect(page.locator(".leaflet-container")).toBeVisible();
    await expect(page.locator("path.leaflet-interactive").first()).toBeAttached(); // corridor + geofences
    await expect(page.getByText("No position received yet")).toBeVisible();
    await expect(page.getByText("In progress", { exact: true })).toBeVisible();

    await page.getByLabel("Pragyapan Patra no.").fill("PP-2083-RSG-E2E01");
    await page.getByRole("button", { name: "Save" }).click();
    await page.reload();
    await expect(page.getByLabel("Pragyapan Patra no.")).toHaveValue("PP-2083-RSG-E2E01");

    await page.getByRole("button", { name: "End leg" }).click();
    await expect(page.getByText("Completed", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "End leg" })).toHaveCount(0);

    await page.getByLabel("Override status").selectOption("AT_CUSTOMS");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { level: 1 }).getByText("At customs")).toBeVisible();
  });

  test("live position, track and ETA update over the WebSocket", async ({ page, admin }) => {
    const { shipment, device } = await admin.createTrip({ coldChain: true });
    await loginUI(page, (await admin.createUser("SME_OWNER", await admin.ownerCompanyId())).phone_number);
    await page.goto(`/shipments/${shipment.shipment_id}`);
    await expect(page.getByText("Live", { exact: true })).toBeVisible();
    await expect(page.getByText("No position received yet")).toBeVisible();

    const t0 = Date.now() - 10 * 60_000;
    for (let i = 0; i < 4; i++) {
      await admin.sendFix(device.device_identifier, corridorPoint(i), { temperature_c: i === 3 ? 11.5 : 5, humidity_pct: 50 },
        new Date(t0 + i * 60_000));
    }
    // No reload: everything below arrives via the live channel.
    await expect(page.getByText(/Last update:/)).toBeVisible();
    await expect(page.locator(".truck-marker")).toBeVisible();
    await expect(page.locator("dt", { hasText: /^Remaining$/ }).locator("xpath=following-sibling::dd")).toHaveText(/\d.* km/);
    await expect(page.locator("ol li").filter({ hasText: "Temperature out of range" }).first()).toBeVisible();

    // Temperature chart: one excursion marker, labelled in the table view.
    const chart = page.getByRole("img", { name: "Container temperature" });
    await expect(chart).toBeVisible();
    await expect(chart.locator('circle[fill="var(--status-critical)"]')).toHaveCount(1);
    await page.getByText("Table", { exact: true }).click();
    await expect(page.getByRole("cell", { name: "⚠ 11.5 °C" })).toBeVisible();

    await page.getByLabel("Show raw GPS").check();
    await expect(page.getByText("Raw GPS", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: /Recompute ETA/ }).click();
    const etaValue = page.locator("dt", { hasText: /^ETA$/ }).locator("xpath=following-sibling::dd").first();
    await expect(etaValue).toHaveText(/\d+ (h|min|d)/);
  });

  test("other companies cannot open the shipment", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    const otherCo = await admin.call<{ company_id: string }>("POST", "/companies", {
      name: `E2E Other ${uid()}`, pan_vat_no: String(Math.floor(1e8 + Math.random() * 9e8)), company_type: "IMPORTER",
    });
    await loginUI(page, (await admin.createUser("SME_OWNER", otherCo.company_id)).phone_number);
    await page.goto(`/shipments/${shipment.shipment_id}`);
    await expect(page.getByText("Shipment not found")).toBeVisible();
  });
});
