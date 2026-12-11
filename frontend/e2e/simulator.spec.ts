import { expect, loginUI, test } from "./fixtures";

test.describe("demo simulator", () => {
  test("admin drives a virtual truck and the shipment page updates live", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    await loginUI(page, (await admin.createUser("ADMIN")).phone_number);

    await page.locator("aside").getByRole("link", { name: "Demo simulator" }).click();
    await expect(page.getByRole("heading", { name: "Demo simulator" })).toBeVisible();
    await expect(page.getByText("Generate past trips")).toBeVisible();

    await page.goto(`/shipments/${shipment.shipment_id}`);
    await expect(page.getByText("No position received yet")).toBeVisible();
    const card = page.locator("section").filter({ hasText: "Demo simulator" });
    await card.getByLabel("Trip plays in").selectOption("2");
    await card.getByLabel("Landslide stop (3 h) → long-stop alert").uncheck();
    page.once("dialog", (d) => d.accept());
    await card.getByRole("button", { name: /Start simulated trip/ }).click();

    // The truck sits in the customs yard first (seeded Rasuwagadhi geofence), then drives on.
    await expect(card.getByText(/Truck driving/)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("At customs");
    await expect(page.locator("ol").getByText("Entered dry port / customs").first()).toBeVisible();
    await expect(page.getByText(/Last update:/)).toBeVisible();
    await expect(card.getByText(/[1-9]\d*\/\d+ fixes sent/)).toBeVisible({ timeout: 30_000 });

    await card.getByRole("button", { name: /Stop/ }).click();
    await expect(card.getByText("Stopped", { exact: false })).toBeVisible();
    await expect(card.getByRole("button", { name: /Start simulated trip/ })).toBeVisible();
  });

  test("non-admins see neither the simulator page link nor the card", async ({ page, admin }) => {
    const { shipment } = await admin.createTrip();
    await loginUI(page, (await admin.createUser("SME_OWNER", await admin.ownerCompanyId())).phone_number);
    await expect(page.locator("aside").getByRole("link", { name: "Demo simulator" })).toHaveCount(0);
    await page.goto(`/shipments/${shipment.shipment_id}`);
    await expect(page.getByText("Live position")).toBeVisible();
    await expect(page.getByText("Start simulated trip")).toHaveCount(0);
  });
});
