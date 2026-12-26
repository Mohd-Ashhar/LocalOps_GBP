import { expect, test, type Page } from "@playwright/test";

import { run, signIn } from "./helpers";

// Google is a mock server here. Its page says so, and it knows only invented shops.
const section = (page: Page) => page.getByRole("region", { name: "Google Business Profile" });
const row = (page: Page, title: string) => section(page).getByRole("row", { name: new RegExp(title) });

async function openClient(page: Page) {
  await page.goto("/google?client=DEMO");
  await expect(section(page)).toBeVisible();
}

async function readFromGoogle(page: Page) {
  await section(page).getByRole("button", { name: "Read from Google" }).click();
  await expect(section(page).getByRole("button", { name: "Reading from Google" })).toBeVisible();
  await expect(section(page).getByRole("button", { name: "Read from Google" })).toBeEnabled({ timeout: 15_000 });
}

test("connect a client, say whose each profile is, and audit what customers see", async ({ page }) => {
  await signIn(page, "admin");
  await openClient(page);
  await expect(section(page).getByText("Mock: a test server, not Google")).toBeVisible();

  await section(page).getByRole("button", { name: "Connect to Google" }).click();
  await expect(page.getByRole("heading", { name: "This is a mock, not Google" })).toBeVisible();
  await page.getByRole("link", { name: "Do not allow" }).click();
  await expect(section(page).getByText("the permission was not given")).toBeVisible();

  await section(page).getByRole("button", { name: "Connect to Google" }).click();
  await page.getByRole("link", { name: "Allow access" }).click();
  await expect(section(page).getByText("Connected by Test admin")).toBeVisible();

  await readFromGoogle(page);
  await expect(section(page).getByText("4 profiles waiting for a decision.")).toBeVisible();
  await expect(row(page, "Copper Kettle – Aundh").getByLabel(/^Location for/)).toHaveValue("DEMO-1");
  for (const title of ["Copper Kettle – Aundh", "Best Tea Pune", "Copper Kettle – Camp", "Kettle Repair Works"]) {
    await row(page, title).getByRole("button", { name: "Confirm" }).click();
    await expect(row(page, title).getByRole("button", { name: "Change" })).toBeVisible();
  }
  await expect(row(page, "Kettle Repair Works")).toContainText("Not this client's location");
  await readFromGoogle(page);
  await expect(row(page, "Copper Kettle – Aundh")).not.toContainText("Only its name");

  // The mock says that there were no messages, and says nothing about bookings.
  const figures = page.getByRole("region", { name: "Performance on Google" });
  const aundh = figures.getByRole("row", { name: /^Aundh/ });
  await expect(aundh.getByRole("cell").nth(5)).toHaveText("0Before: 0");
  await expect(aundh.getByRole("cell").nth(6)).toHaveText("Not available");
  await expect(figures.getByRole("row", { name: /^Camp/ }).getByRole("cell", { name: "Not available" })).toHaveCount(6);

  await page.goto("/listings?client=DEMO");
  const list = page.getByRole("list", { name: "Listings" });
  await list.getByRole("button", { name: "Phone mismatch" }).click();
  await expect(page.getByRole("article", { name: /Aundh/ })).toContainText("Google changed this itself");
  await expect(list.getByRole("button", { name: "Closed still listed" })).toBeVisible();
});

test("only an admin sees the buttons that change the connection", async ({ page }) => {
  await signIn(page, "csm");
  await page.goto("/google?client=T1");
  await expect(section(page).getByText("An admin can connect it.")).toBeVisible();
  await expect(section(page).getByRole("button")).toHaveCount(0);
});

test("publish an approved reply, and call it published only when Google shows it", async ({ page }) => {
  await signIn(page, "admin");
  await run(page, ["Reviews"], { client: "Copper Kettle", by: "Test admin" });

  await page.goto("/approvals?client=DEMO&type=replies");
  await page.getByRole("region", { name: "Queue" }).getByRole("button", { name: "5-star review: Aundh" }).first().click();
  const item = page.getByRole("article");
  await item.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(item.getByText("An admin has to record first that the client agreed")).toBeVisible();
  await expect(item.getByRole("button", { name: "Publish to the mock" })).toBeDisabled();
  const address = page.url();

  await openClient(page);
  await section(page).getByRole("button", { name: "Switch publishing on" }).click();
  await page.getByRole("dialog").getByRole("textbox").fill("Agreed by the owner of this invented shop");
  await page.getByRole("dialog").getByRole("button", { name: "Switch on" }).click();
  await expect(section(page).getByText("On. Test admin noted")).toBeVisible();

  await page.goto(address);
  await item.getByRole("button", { name: "Publish to the mock" }).click();
  await expect(item.getByText("Mock: a test server, not Google")).toBeVisible();
  await expect(item.getByText("Customers see it on Google since")).toBeVisible({ timeout: 15_000 });
  await expect(item.getByText("Published", { exact: true })).toBeVisible();
  await item.getByText(/^History/).click();
  await expect(item.getByText("found it live on Google")).toBeVisible();
});

test("operations count what was asked of Google, apart from the AI", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/google?client=DEMO");
  const google = page.getByRole("region", { name: "Google, last 30 days" });
  await expect(google.getByText("Mock: a test server, not Google")).toBeVisible();
  await expect(google.getByRole("row", { name: /^Publish a reply/ }).getByRole("cell").nth(1)).toHaveText("1");
  await expect(google.getByText("1 (1 live)")).toBeVisible();
  await page.goto("/usage?client=DEMO");
  await expect(page.getByRole("region", { name: "AI cost, last 30 days" }).getByRole("cell", { name: "Publish a reply" })).toHaveCount(0);
});
