import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { card, go, run, signIn } from "./helpers";


test("choosing a client narrows every screen", async ({ page }) => {
  await signIn(page);
  await expect(card(page, "Clients").getByText("Slate Books")).toBeVisible();
  await page.getByRole("complementary").getByLabel("Client").selectOption({ label: "Teal Bakery" });
  await expect(card(page, "Clients").getByText("Slate Books")).toBeHidden();
  await go(page, "Reviews");
  await expect(page.getByText("There was a nail in my roll.")).toBeVisible();
  await expect(page.getByText("Great shelf of maps.")).toBeHidden();
  await go(page, "Clients");
  await expect(page.getByText("Warm and simple.")).toBeVisible();
});

test("run the listing audit and read its evidence", async ({ page }) => {
  await signIn(page);
  await run(page, ["Listings"]);
  await go(page, "Listing audits");
  await page.getByRole("list", { name: "Listings" }).getByRole("button", { name: "Phone mismatch" }).click();
  const detail = page.getByRole("article", { name: "Teal Bakery – Riverside" });
  await expect(detail.locator("mark")).toHaveText("+91 80 5550 7777");
  await expect(detail.getByText(/Completeness score: \d+ out of 100/)).toBeVisible();
  await expect(detail.getByText(/^Held at 50 because of a serious fault: phone mismatch/)).toBeVisible();
  // Another test may have decided it already, and then the link says so.
  await expect(detail.getByRole("link", { name: /^(Decide on this fix|See the decision)$/ })).toBeVisible();
});

test("analyse reviews", async ({ page }) => {
  await signIn(page);
  await run(page, ["Reviews"]);
  await go(page, "Reviews");
  await page.getByRole("button", { name: /^Escalate now 1$/ }).click();
  await expect(card(page, "Inbox").getByRole("listitem")).toHaveCount(1);
  await card(page, "Inbox").getByRole("button", { name: /nail/ }).click();
  await expect(page.getByRole("heading", { name: "What we found" })).toBeVisible();
});

test("generate posts and see them on the calendar", async ({ page }) => {
  await signIn(page);
  await run(page, ["Content"]);
  await go(page, "Content calendar");
  await page.getByRole("group", { name: "Calendar" }).getByRole("button", { name: /7 Jan/ }).click();
  await expect(page.getByRole("region", { name: /7 Jan: 2 posts/ })).toContainText("Up to 30% off selected rye loaves");
  await page.getByRole("button", { name: /^Left out, and why/ }).click();
  await expect(card(page, "Left out, and why")).toContainText("No content was invented");
});

test("see what the AI cost, by workflow, by task and by model", async ({ page }) => {
  await signIn(page);
  await go(page, "AI usage");
  const cost = card(page, "AI cost, last 30 days");
  await expect(cost.getByText("100 replies cost")).toBeVisible();
  await expect(cost.getByRole("row", { name: /^Replies/ })).toContainText("$0.");
  await cost.getByRole("button", { name: "By task" }).click();
  await expect(cost.getByRole("row", { name: /Draft reply/ })).toContainText("$0.");
  await expect(cost.getByRole("row", { name: /^Total/ })).toContainText("$0.");
  await expect(cost).toContainText("Estimated from token counts");
  await cost.getByRole("button", { name: "By model" }).click();
  await expect(cost.getByRole("row", { name: /claude-haiku-5-5/ })).toBeVisible();
});

test("download the listing audit as a CSV", async ({ page }) => {
  await signIn(page);
  await go(page, "Listing audits");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByText("Download the audit").click()]);
  expect(file.suggestedFilename()).toBe("listing_audit.csv");
  const text = await readFile(await file.path(), "utf8");
  expect(text.replace("\ufeff", "")).toMatch(/^listing_id,issue_type,current_value,correct_value,severity,suggested_fix\n/);
});

test("admin screens stay hidden from a CSM", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("link", { name: "Settings" })).toBeHidden();
  await page.goto("/settings");
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "admin");
  await go(page, "Team & access");
  await expect(page.getByText("Test viewer")).toBeVisible();
  await go(page, "AI quality");
  await expect(page.getByLabel("Evaluation")).toBeVisible();
  await go(page, "Settings");
  await expect(page.getByText("Sent to team@example.test")).toBeVisible();
});
