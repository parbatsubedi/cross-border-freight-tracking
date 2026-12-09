import { DEMO_PASSWORD, expect, loginUI, test } from "./fixtures";

test.describe("authentication & routing", () => {
  test("rejects a wrong password with a readable error", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Phone number").fill("+9779800000001");
    await page.getByLabel("Password").fill("definitely-wrong");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByText("Incorrect phone number or password")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("demo account buttons fill the form and sign in", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: /SME owner/ }).click();
    await expect(page.getByLabel("Phone number")).toHaveValue("+9779800000001");
    await expect(page.getByLabel("Password")).toHaveValue(DEMO_PASSWORD);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    // Shown in the demo owner's saved language, whichever it is.
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator("aside").getByText("Sita Shrestha")).toBeVisible();
  });

  test("protected pages redirect to login and come back afterwards", async ({ page, admin }) => {
    const user = await admin.createUser("SME_OWNER", await admin.ownerCompanyId());
    await page.goto("/analytics");
    await expect(page).toHaveURL(/\/login\?next=%2Fanalytics/);
    await page.getByLabel("Phone number").fill(user.phone_number);
    await page.getByLabel("Password").fill("E2e@Test2026");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/analytics$/);
    await expect(page.getByRole("heading", { name: "Corridor analytics" })).toBeVisible();
  });

  test("logout clears the session", async ({ page, admin }) => {
    const user = await admin.createUser("AGENT");
    await loginUI(page, user.phone_number);
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);
    expect(await page.evaluate(() => localStorage.getItem("freight.token"))).toBeNull();
  });

  test("an expired or invalid token sends the user back to login", async ({ page, admin }) => {
    const user = await admin.createUser("AGENT");
    await loginUI(page, user.phone_number);
    await page.evaluate(() => localStorage.setItem("freight.token", "garbage.token.value"));
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);
  });

  test("navigation matches the role", async ({ page, admin }) => {
    const companyId = await admin.ownerCompanyId();
    const owner = await admin.createUser("SME_OWNER", companyId);
    await loginUI(page, owner.phone_number);
    const nav = page.locator("aside nav");
    for (const item of ["Dashboard", "New shipment", "Analytics", "Geofences", "Devices", "Companies", "Users"]) {
      await expect(nav.getByRole("link", { name: item })).toBeVisible();
    }
    await page.getByRole("button", { name: "Log out" }).click();

    const agent = await admin.createUser("AGENT");
    await loginUI(page, agent.phone_number);
    await expect(nav.getByRole("link", { name: "New shipment" })).toBeVisible();
    await expect(nav.getByRole("link", { name: "Users" })).toHaveCount(0);
  });

  test("drivers are kept in the driver app", async ({ page, admin }) => {
    const driver = await admin.createUser("DRIVER");
    await loginUI(page, driver.phone_number);
    await expect(page).toHaveURL(/\/driver$/);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/driver$/);
  });

  test("non-drivers opening the driver app go to the dashboard", async ({ page, admin }) => {
    const agent = await admin.createUser("AGENT");
    await loginUI(page, agent.phone_number);
    await page.goto("/driver");
    await expect(page).toHaveURL(/\/dashboard$/);
  });
});

test("language choice is saved to the profile and survives a reload", async ({ page, admin }) => {
  const user = await admin.createUser("AGENT");
  await loginUI(page, user.phone_number);
  const switcher = page.locator("aside").getByRole("group", { name: "Language" });
  await switcher.getByRole("button", { name: "NE" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("ढुवानी सारांश");
  await expect(page.locator("html")).toHaveAttribute("lang", "ne");
  await page.reload();
  await expect(page.locator("aside").getByRole("link", { name: "ड्यासबोर्ड" })).toBeVisible();
  await page.locator("aside").getByRole("group", { name: "भाषा" }).getByRole("button", { name: "ZH" }).click();
  await expect(page.locator("aside").getByRole("link", { name: "仪表板" })).toBeVisible();
});
