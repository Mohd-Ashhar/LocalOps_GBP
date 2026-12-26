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
  await expect(page.getByRole("region", { name: "Connections" }).getByRole("row")).toHaveCount(4); // the heading and every client
  await expect(page.getByRole("button", { name: "Connect to Google" })).toHaveCount(0);
  await page.getByRole("link", { name: "Slate Books" }).click();
  await expect(page).toHaveURL(/client=T2/);
});

test("a location opens its own listing, not the worst one", async ({ page }) => {
  await signIn(page);
  for (const place of ["Hilltop", "Riverside"]) {
    await page.goto("/clients/T1/locations");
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

test("a client's own pages always show that client", async ({ page }) => {
  await signIn(page);
  await page.goto("/clients/T1/reviews?client=T2"); // the address says two things, and the page's own part wins
  await expect(page.getByRole("heading", { level: 1, name: "Teal Bakery" })).toBeVisible();
  await expect(page.locator("aside select")).toHaveValue("T1");
  await page.locator("aside select").selectOption({ label: "Slate Books" });
  await expect(page).toHaveURL(/\/clients\/T2\/reviews$/); // the same part of the other client
  await expect(page.getByRole("heading", { level: 1, name: "Slate Books" })).toBeVisible();
  await go(page, "Reviews");
  await expect(page).toHaveURL(/client=T2/);
});

test("nobody can open a client that is not theirs", async ({ page }) => {
  await signIn(page, "viewer");
  await page.goto("/clients/T2");
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
  await expect(page.getByRole("main").getByText("Slate Books")).toHaveCount(0);
  await page.goto("/clients/T2/locations");
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
});

test("locations can be searched, and those without a Google listing found", async ({ page }) => {
  await signIn(page);
  await go(page, "Locations");
  const rows = page.getByRole("main").getByRole("row");
  await expect(rows.filter({ hasText: "Lakeside" })).toHaveCount(1);
  await page.getByRole("button", { name: /^No Google listing/ }).click();
  await expect(rows).toHaveCount(2); // the heading and one location
  await expect(rows.nth(1)).toContainText("Hilltop");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.getByLabel("Search locations").fill("lakeside");
  await page.keyboard.press("Enter");
  await expect(rows).toHaveCount(2);
  await rows.nth(1).getByRole("link", { name: "Lakeside" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Lakeside" })).toBeVisible();
  await expect(card(page, "Latest reviews")).toContainText("Great shelf of maps.");
});

test("a client that was never audited says so, and does not read as missing on Google", async ({ page }) => {
  await signIn(page, "admin");
  // The answer for a client that has no audit yet, next to one that has.
  await page.route("**/api/v1/listings", async (route) => {
    const answer = await route.fetch();
    const body = await answer.json();
    const row = body.listings[0];
    const nothing = { listing_id: null, listing_name: null, match: "NO_LISTING", score: null, components: {}, comparison: [], findings: [] };
    body.listings.push({ ...row, ...nothing, client_id: "NEW", location_id: "NEW-1", location_name: "New Shop", match_reason: "No listing matched this location" });
    await route.fulfill({ response: answer, json: body });
  });
  await page.goto("/listings");
  const row = page.getByRole("list", { name: "Listings" }).getByRole("button", { name: "New Shop" });
  await expect(row).toContainText("Not audited yet");
  await row.click();
  await expect(page.getByRole("article", { name: "New Shop" })).toContainText("Not audited yet");
  await expect(page.getByText("No listing matched this location")).toHaveCount(0);
});

test("a post opens beside the calendar with the same editor as the queue", async ({ page }) => {
  await signIn(page);
  await page.goto("/content?client=T1");
  await expect(page.getByText("Publishing is simulated.")).toBeVisible();
  await page.getByRole("group", { name: "Calendar" }).getByRole("button", { name: /Rye week/ }).first().click();
  const drawer = page.getByRole("dialog", { name: "Planned post" });
  await expect(drawer.getByLabel("Post text")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await page.getByRole("button", { name: "List", exact: true }).click();
  await expect(card(page, /7 Jan/)).toContainText("Up to 30% off selected rye loaves");
  await page.getByRole("button", { name: "Week", exact: true }).click();
  await expect(page.getByRole("list", { name: "Week" }).getByRole("listitem")).toHaveCount(7);
});

test("the period and the client of the AI usage page stay in the address", async ({ page }) => {
  await signIn(page, "admin");
  await go(page, "AI usage");
  await expect(card(page, "AI cost, last 30 days").getByRole("img", { name: /^Estimated cost per day/ })).toBeVisible();
  await page.getByRole("button", { name: "7 days" }).click();
  await expect(card(page, "AI cost, last 7 days")).toContainText("Estimated, not your bill");
  await page.locator("aside select").selectOption({ label: "Teal Bakery" });
  await expect(page).toHaveURL(/\/usage\?client=T1&days=7$/);
  await expect(card(page, "AI cost, last 7 days")).toBeVisible();
});

test("the rules are shown as tables, with the raw values one step away", async ({ page }) => {
  await signIn(page, "admin");
  await go(page, "Settings");
  await page.locator("summary", { hasText: "Review decisions" }).click();
  await expect(page.getByRole("row", { name: /^Refund demand Escalate now Medium/ })).toBeVisible();
  await page.getByRole("group", { name: "Show review decisions as" }).getByRole("button", { name: "Raw values" }).click();
  await expect(page.getByText('"refund_demand": "escalate_now"')).toBeVisible();
});

test("a search is kept when a tab is pressed right after it", async ({ page }) => {
  await signIn(page);
  await go(page, "Locations");
  await page.getByLabel("Search locations").fill("bengaluru");
  await page.getByRole("button", { name: /^No Google listing/ }).click(); // leaving the field searches, and the click filters
  await expect(page).toHaveURL(/search=bengaluru&view=/);
});

test("no page is wider than a tablet or a laptop", async ({ page }) => {
  test.setTimeout(60_000); // it opens every page
  await signIn(page, "admin");
  const client = ["", "/locations", "/listings", "/reviews", "/content", "/performance", "/integrations", "/activity"].map((part) => `clients/T1${part}`);
  const work = ["", "approvals", "approvals?view=all&client=T1", "reviews", "reviews?review=r-nail", "listings", "content", "content?show=week", "clients", "locations", "clients/T1/locations/T1-01", "runs"];
  const rest = ["performance", "reports", "usage", "team-activity", "google", "google?client=DEMO", "assistants", "team", "evaluation", "settings", "account"];
  for (const screen of [...work, ...client, ...rest]) {
    await page.goto(`/${screen}`);
    await expect(page.getByRole("main").getByRole("heading").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    for (const width of [820, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(extra, `/${screen} is wider than ${width} pixels`).toBeLessThanOrEqual(0);
    }
  }
});
