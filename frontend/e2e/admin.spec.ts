import { expect, loginUI, test, uid } from "./fixtures";

test.describe("administration", () => {
  test.beforeEach(async ({ page, admin }) => {
    await loginUI(page, (await admin.createUser("ADMIN")).phone_number);
  });

  test("registers a company and rejects a malformed PAN", async ({ page }) => {
    await page.goto("/admin/companies");
    const name = `E2E Traders ${uid()}`;
    const form = page.locator("form");
    await form.getByLabel("Name").fill(name);
    await form.getByLabel("PAN / VAT no.").fill("12AB");
    await form.getByRole("button", { name: "Create" }).click();
    await expect(page.locator("tbody").getByText(name)).toHaveCount(0); // browser validation blocks it

    await form.getByLabel("PAN / VAT no.").fill(String(Math.floor(1e8 + Math.random() * 9e8)));
    await form.getByLabel("Type").selectOption("EXPORTER");
    await form.getByRole("button", { name: "Create" }).click();
    const row = page.locator("tbody tr").filter({ hasText: name });
    await expect(row).toBeVisible();
    await expect(row).toContainText("Exporter");
  });

  test("registers, deactivates and reactivates a device", async ({ page }) => {
    await page.goto("/admin/devices");
    const ident = `E2E-DEV-${uid()}`;
    await page.getByLabel("IMEI / app ID").fill(ident);
    await page.getByLabel("Device type").selectOption("IOT_TRACKER");
    await page.getByRole("button", { name: "Create" }).click();
    const row = page.locator("tbody tr").filter({ hasText: ident });
    await expect(row).toContainText("IoT tracker");
    await expect(row).toContainText("never");
    await row.getByRole("button", { name: /Active/ }).click();
    await expect(row.getByRole("button", { name: /Inactive/ })).toBeVisible();
    await row.getByRole("button", { name: /Inactive/ }).click();
    await expect(row.getByRole("button", { name: /Active/ })).toBeVisible();
  });

  test("shows the server error for a duplicate device", async ({ page, admin }) => {
    const ident = `E2E-DUP-${uid()}`;
    await admin.call("POST", "/devices", { device_identifier: ident, device_type: "IOT_TRACKER", is_active: true });
    await page.goto("/admin/devices");
    await page.getByLabel("IMEI / app ID").fill(ident);
    await page.getByRole("button", { name: "Create" }).click();
    await expect(page.getByText("A device with this identifier already exists")).toBeVisible();
  });

  test("draws a geofence on the map, deactivates and deletes it", async ({ page }) => {
    await page.goto("/admin/geofences");
    const name = `E2E Zone ${uid()}`;
    await expect(page.getByText("Click the map to place the centre.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Create" })).toBeDisabled();
    await page.locator(".leaflet-container").click({ position: { x: 300, y: 250 } });
    await expect(page.getByText(/^\d+\.\d{5}, \d+\.\d{5}$/)).toBeVisible();

    await page.getByLabel("Name").fill(name);
    await page.getByLabel("Zone type").selectOption("REST_AREA");
    await page.getByLabel("Radius (m)").fill("600");
    await page.getByRole("button", { name: "Create" }).click();
    const row = page.locator("tbody tr").filter({ hasText: name });
    await expect(row).toContainText("Rest area");

    await row.getByRole("button", { name: "Inactive" }).click();
    await expect(row).toContainText("(Inactive)");

    page.once("dialog", (d) => d.accept());
    await row.getByRole("button", { name: "Delete" }).click();
    await expect(page.locator("tbody tr").filter({ hasText: name })).toHaveCount(0);
  });

  test("adds a user who can then sign in", async ({ page }) => {
    await page.goto("/admin/users");
    const phoneNumber = `+97798${String(Math.floor(Math.random() * 1e8)).padStart(8, "0")}`;
    const name = `E2E Driver ${uid()}`;
    await page.getByLabel("Full name").fill(name);
    await page.getByLabel("Phone number").fill(phoneNumber);
    await page.getByLabel("Password").fill("Driver@2026x");
    await page.getByLabel("Role").selectOption("DRIVER");
    await page.getByRole("button", { name: "Create" }).click();
    await expect(page.locator("tbody tr").filter({ hasText: name })).toContainText("Driver");

    await page.getByRole("button", { name: "Log out" }).click();
    await loginUI(page, phoneNumber, "Driver@2026x");
    await expect(page).toHaveURL(/\/driver$/);
  });
});

test("SME owners manage only their own company's users", async ({ page, admin }) => {
  const companyId = await admin.ownerCompanyId();
  await loginUI(page, (await admin.createUser("SME_OWNER", companyId)).phone_number);
  await page.goto("/admin/users");
  await expect(page.getByLabel("Role").locator("option")).toHaveText(["SME owner", "Clearing agent", "Driver"]);
  await expect(page.getByLabel("Company")).toHaveCount(0);
  const rows = page.locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  for (const text of await rows.allInnerTexts()) expect(text).not.toContain("Platform Admin");
});

test("analytics renders hotspots and customs dwell, and re-queries on parameter change", async ({ page, admin }) => {
  await loginUI(page, (await admin.createUser("SME_OWNER", await admin.ownerCompanyId())).phone_number);
  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "Stop hotspots (DBSCAN)" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Customs clearance dwell time" })).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.getByText(/\d+ Stopped fixes/)).toBeVisible();

  const req = page.waitForRequest((r) => r.url().includes("/analytics/stop-hotspots") && r.url().includes("eps_m=300"));
  await page.getByLabel("Radius (m)").fill("300");
  await req;
  await expect(page.getByText(/\d+ Stopped fixes/)).toBeVisible();
});
