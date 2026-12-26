import { expect, test } from "@playwright/test";

import { card, go, signIn } from "./helpers";

// These run last and only look, so they see what the tests before them left behind.

test("urgent items of one client show, even when other clients fill the short list", async ({ page }) => {
  // The overview sends the 12 most urgent items of all clients. Here none of them belongs to this client.
  await page.route("**/api/v1/overview", async (route) => {
    const answer = await route.fetch();
    await route.fulfill({ response: answer, json: { ...(await answer.json()), attention: [] } });
  });
  await signIn(page, "admin");
  await page.goto("/?client=T1");
  const attention = card(page, "Needs attention");
  await expect(attention.getByRole("link", { name: "1-star review: Riverside" })).toBeVisible();
  await expect(attention.getByRole("link", { name: "Missing listing: Hilltop" })).toBeVisible();
  await attention.getByRole("link", { name: "Open the escalated items" }).click();
  await expect(page).toHaveURL(/client=T1/);
  await expect(card(page, "Queue").getByText("1-star review: Riverside")).toBeVisible();
});

test("changing the client keeps the view and lets go of the item", async ({ page }) => {
  await signIn(page);
  await page.goto("/approvals?client=T1&type=fixes");
  await card(page, "Queue").getByRole("button", { name: "Missing listing: Hilltop" }).click();
  await expect(page).toHaveURL(/item=/);
  await page.getByLabel("Client", { exact: false }).first().selectOption({ label: "Slate Books" });
  await expect(page).toHaveURL(/client=T2/);
  await expect(page).toHaveURL(/type=fixes/);
  await expect(page).not.toHaveURL(/item=/);
  await expect(page.getByText("Missing listing: Hilltop")).toHaveCount(0);
  await expect(page.getByRole("main").getByRole("link", { name: "Slate Books" })).toBeVisible(); // the scope line
});

test("no client is chosen silently where a page is about one", async ({ page }) => {
  await signIn(page, "admin");
  await go(page, "Google Business Profile");
  await expect(page.getByText("This page is about one client. Which one?")).toBeVisible();
  await expect(page.getByRole("button", { name: "Connect to Google" })).toHaveCount(0);
  await page.getByRole("button", { name: "Slate Books" }).click();
  await expect(page).toHaveURL(/client=T2/);
});

test("a location opens its own listing, not the worst one", async ({ page }) => {
  await signIn(page);
  await page.goto("/clients?client=T1");
  for (const place of ["Hilltop", "Riverside"]) {
    await page.goto("/clients?client=T1");
    await page.getByRole("main").getByRole("link", { name: place, exact: true }).click();
    await expect(page.getByRole("article", { name: new RegExp(place) })).toBeVisible();
  }
});

test("the queue says why some items cannot be approved together", async ({ page }) => {
  await signIn(page);
  await page.goto("/approvals?client=T1&type=fixes");
  await page.getByText("Why can none be approved together?").click();
  await expect(card(page, "Queue").getByText("listing fixes, which are approved one at a time")).toBeVisible();
  await expect(page.getByLabel(/^Select the/)).toHaveCount(0);
});

test("a simulated item never reads as published", async ({ page }) => {
  await signIn(page);
  await page.goto("/approvals?view=done&client=T1");
  const row = card(page, "Queue").getByRole("button", { name: "4-star review: Riverside" });
  await expect(row).toContainText("Simulated, not sent");
  await expect(row).not.toContainText("Published");
});

test("old addresses still lead to the right place", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/operations?client=T1");
  await expect(page).toHaveURL(/\/runs\?client=T1$/);
  await page.goto("/clients?client=T1&google=denied");
  await expect(page).toHaveURL(/\/google\?/);
  await expect(page.getByText("the permission was not given")).toBeVisible();
  await page.goto("/approvals?status=REJECTED&client=T1");
  await expect(page.getByRole("button", { name: /^Rejected/ })).toHaveAttribute("aria-pressed", "true");
  await expect(card(page, "Queue").getByText("Phone mismatch: Riverside")).toBeVisible();
});

test("a viewer sees no way to start or decide anything", async ({ page }) => {
  await signIn(page, "viewer");
  await expect(card(page, "Needs attention")).toBeVisible();
  await expect(page.getByRole("button", { name: "Run checks" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Team & access" })).toHaveCount(0);
  await expect(page.getByRole("main").getByText("Slate Books")).toHaveCount(0);
  await go(page, "Approval queue");
  await expect(card(page, "Queue").getByRole("button").first()).toBeVisible();
  await expect(card(page, "Queue").getByRole("checkbox")).toHaveCount(0);
});

test("the daily pages fit a tablet and a laptop", async ({ page }) => {
  await signIn(page, "admin");
  for (const width of [820, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of ["", "approvals", "approvals?view=all&client=T1", "reviews", "listings", "content", "google?client=DEMO"]) {
      await page.goto(`/${path}`);
      await expect(page.getByRole("main").getByRole("heading").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(extra, `/${path} at ${width}`).toBeLessThanOrEqual(0);
    }
  }
});
