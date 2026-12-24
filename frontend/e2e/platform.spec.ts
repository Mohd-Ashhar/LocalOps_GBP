import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import { signIn } from "./helpers";

const go = (page: Page, name: string) => page.getByRole("link", { name, exact: true }).click();
const card = (page: Page, name: string) => page.getByRole("region", { name });

/** Starts a run for Teal Bakery with only the named parts, and waits for it to finish. */
async function run(page: Page, parts: string[]) {
  await go(page, "Operations");
  const form = page.getByRole("form", { name: "Start a run" });
  await form.getByLabel("Client").selectOption({ label: "Teal Bakery" });
  await form.getByLabel("As of").fill("2026-12-24");
  for (const part of ["Listings", "Reviews", "Content"]) {
    await form.getByLabel(part, { exact: true }).setChecked(parts.includes(part));
  }
  await expect(card(page, "Runs").getByRole("row").nth(1)).toBeVisible(); // the list has loaded
  const before = await card(page, "Runs").getByRole("row").count();
  await form.getByRole("button", { name: "Start run" }).click();
  await expect(card(page, "Runs").getByRole("row")).toHaveCount(before + 1);
  const newest = card(page, "Runs").getByRole("row").nth(1);
  await expect(newest).toContainText(parts.join(", "));
  await expect(newest).toContainText("Succeeded", { timeout: 15_000 });
  await expect(newest).toContainText("Test csm");
}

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
  await go(page, "Listings");
  await page.getByRole("list", { name: "Listings" }).getByRole("button", { name: "Phone mismatch" }).click();
  const detail = page.getByRole("article", { name: "Teal Bakery – Riverside" });
  await expect(detail.locator("mark")).toHaveText("+91 80 5550 7777");
  await expect(detail.getByText(/Completeness score: \d+ out of 100/)).toBeVisible();
  await expect(detail.getByRole("link", { name: "Decide on this fix" })).toBeVisible();
});

test("analyse reviews", async ({ page }) => {
  await signIn(page);
  await run(page, ["Reviews"]);
  await go(page, "Reviews");
  await page.getByRole("button", { name: /^Escalate now 1$/ }).click();
  await expect(page.getByRole("row")).toHaveCount(2); // the heading and one review
  await page.getByRole("row", { name: /nail/ }).getByRole("link", { name: "Escalated" }).click();
  await expect(page.getByRole("heading", { name: "What we found" })).toBeVisible();
});

test("generate posts and see them on the calendar", async ({ page }) => {
  await signIn(page);
  await run(page, ["Content"]);
  await go(page, "Content");
  await page.getByRole("group", { name: "Calendar" }).getByRole("button", { name: /7 Jan/ }).click();
  await expect(page.getByRole("region", { name: /7 Jan: 2 posts/ })).toContainText("Up to 30% off selected rye loaves");
  await expect(card(page, "Left out, and why")).toContainText("No content was invented");
});

test("see what the AI cost, by workflow, by task and by model", async ({ page }) => {
  await signIn(page);
  await go(page, "Operations");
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
  await go(page, "Listings");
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
  await go(page, "Settings");
  await expect(page.getByText("Test viewer")).toBeVisible();
  await go(page, "Evaluation");
  await expect(page.getByLabel("Evaluation")).toBeVisible();
});
