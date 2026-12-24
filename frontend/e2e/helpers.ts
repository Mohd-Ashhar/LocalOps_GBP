import { expect, type Page } from "@playwright/test";

export async function signIn(page: Page, role: "admin" | "csm" | "viewer" | "leaver" = "csm", password = "browser-test-only") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${role}@example.test`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

/** Opens one tab of the queue and the first item in it whose title contains the text. */
export async function openItem(page: Page, tab: string, title: string) {
  await page.getByRole("link", { name: "Approvals" }).click();
  await page.getByRole("button", { name: tab, exact: true }).click();
  await page.getByRole("region", { name: "Queue" }).getByRole("button", { name: title }).first().click();
  await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();
}
