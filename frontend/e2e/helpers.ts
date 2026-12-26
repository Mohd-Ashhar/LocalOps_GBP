import { expect, type Page } from "@playwright/test";

export async function signIn(page: Page, role: "admin" | "csm" | "viewer" | "leaver" = "csm", password = "browser-test-only") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${role}@example.test`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible(); // on a phone, "Sign out" is in the menu
}

/** Opens one tab of the queue and the first item in it whose title contains the text. */
export async function openItem(page: Page, tab: string, title: string) {
  await page.getByRole("link", { name: "Approval queue", exact: true }).click();
  await page.getByRole("button", { name: tab, exact: true }).click();
  await page.getByRole("region", { name: "Queue" }).getByRole("button", { name: title }).first().click();
  await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();
}

export const go = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }).click();
export const card = (page: Page, name: string | RegExp) => page.getByRole("region", { name });

/** Starts a run with only the named parts, and waits for it to finish. */
export async function run(page: Page, parts: string[], { client = "Teal Bakery", by = "Test csm" } = {}) {
  await go(page, "Workflow runs");
  await expect(card(page, "Runs").getByRole("row").nth(1)).toBeVisible(); // the list has loaded
  const before = await card(page, "Runs").getByRole("row").count();
  await page.getByRole("button", { name: "Run checks" }).click();
  const form = page.getByRole("form", { name: "Start a run" });
  await form.getByLabel("Client").selectOption({ label: client });
  await form.getByLabel("As of").fill("2026-12-24");
  for (const part of ["Listings", "Reviews", "Content"]) {
    await form.getByLabel(part, { exact: true }).setChecked(parts.includes(part));
  }
  await form.getByRole("button", { name: "Start run" }).click();
  await expect(card(page, "Runs").getByRole("row")).toHaveCount(before + 1);
  const newest = card(page, "Runs").getByRole("row").nth(1);
  await expect(newest).toContainText(parts.join(", "));
  await expect(newest).toContainText("Succeeded", { timeout: 15_000 });
  await expect(newest).toContainText(by);
}
