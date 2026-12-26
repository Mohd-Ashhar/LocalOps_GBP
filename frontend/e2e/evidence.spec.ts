import { expect, test, type Page } from "@playwright/test";

import { openItem, signIn } from "./helpers";

const go = (page: Page, name: string) => page.getByRole("link", { name, exact: true }).click();
const card = (page: Page, name: string | RegExp) => page.getByRole("region", { name });

test("a review shows what decided it, and the panel works by keyboard", async ({ page }) => {
  await signIn(page);
  await go(page, "Reviews");
  const open = card(page, "Inbox").getByRole("button", { name: /nail/ });
  await open.focus();
  await page.keyboard.press("Enter");
  const panel = page.getByRole("article");
  await panel.getByText("How this was decided").click();
  await expect(panel.locator("mark").first()).toContainText("nail");
  await expect(panel.getByText("High risk")).toBeVisible();
  await expect(panel.getByText("A strong sign: it counts, unless two readings both find it harmless.")).toBeVisible();
  await expect(panel.getByRole("listitem").filter({ hasText: "First reading" })).toContainText("claude-haiku-5-5, prompt");
  await expect(panel.getByRole("link", { name: "Open it in the approval queue" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(open).toBeFocused();
});

test("a review that already has a reply can be explained too", async ({ page }) => {
  await signIn(page);
  await page.goto("/reviews?replied=true&review=r-done");
  const panel = page.getByRole("article");
  await expect(panel.getByText("The client had already replied.")).toBeVisible();
  await expect(panel.getByText("Low risk")).toBeVisible();
});

test("the AI's words stay beside what a person wrote, and count in the figures", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Posts", "Map week: Lakeside");
  const reply = page.getByLabel("Post text");
  const written = await reply.inputValue();
  await reply.fill(`${written} See you soon.`);
  await page.getByRole("button", { name: "Save edit" }).click();
  await expect(page.getByText("Passes every check")).toBeVisible();
  await page.getByText("What Test csm changed").click();
  await expect(page.locator("ins")).toContainText("See you soon.");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("article").getByText("Approved", { exact: true })).toBeVisible();

  await go(page, "Team activity");
  const people = card(page, "What people did with the drafts, last 30 days");
  const draft = people.getByRole("listitem").filter({ hasText: `Written by AI${written}` });
  await expect(draft).toContainText(`Written by AI${written}`);
  await expect(draft).toContainText(`Approved text${written} See you soon.`);
  await expect(people.getByText("Drafts written by AI")).toBeVisible();
  // This test and the one before it changed their texts, so not every approval was of an unchanged draft.
  await expect(people.getByText("Approved without a change").locator("..")).not.toContainText("100%");

  await go(page, "Overview");
  await expect(card(page, "Latest decisions").getByRole("listitem").first()).toContainText(/Lakeside.*: Test csm approved it/);
});

test("only the first contact counts as a test of new reviews", async ({ page }) => {
  await signIn(page, "admin");
  await go(page, "AI quality");
  await expect(page.getByText("Regression run.")).toBeVisible();
  await expect(page.getByText("Risky reviews marked as safe: 0 of 3")).toBeVisible();
  await expect(card(page, /^Since the run before/)).toContainText(/X-2\s*Standard reply became Looks fake\s*Now right/);

  const choice = page.getByLabel("Evaluation");
  await choice.selectOption({ index: 1 });
  await expect(page.getByText("First contact.")).toBeVisible();
  await expect(card(page, "Risky reviews marked as safe: 1 of 3")).toContainText("Best prices at my own shop");
  await expect(card(page, "Each decision on its own").getByRole("row", { name: /^Looks fake/ })).toContainText("0 of 1");
});

test("a new password signs out the other browsers", async ({ page, browser }) => {
  await signIn(page, "leaver");
  const elsewhere = await (await browser.newContext()).newPage();
  await signIn(elsewhere, "leaver");

  await page.getByRole("link", { name: /^Your account/ }).click();
  const form = card(page, "Change your password");
  await form.getByLabel("Current password").fill("browser-test-only");
  await form.getByLabel("New password, at least 12 characters").fill("a-much-better-one");
  await form.getByLabel("New password again").fill("a-different-one");
  await form.getByRole("button", { name: "Change password" }).click();
  await expect(form.getByText("The two new passwords are not the same.")).toBeVisible();
  await form.getByLabel("New password again").fill("a-much-better-one");
  await form.getByRole("button", { name: "Change password" }).click();
  await expect(form.getByRole("status")).toContainText("Password changed");

  await elsewhere.reload();
  await expect(elsewhere).toHaveURL(/\/login$/);
  await signIn(elsewhere, "leaver", "a-much-better-one");

  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await elsewhere.reload();
  await expect(elsewhere).toHaveURL(/\/login$/);
});

test("an admin can end someone's sessions", async ({ page, browser }) => {
  const elsewhere = await (await browser.newContext()).newPage();
  await signIn(elsewhere, "viewer");
  await signIn(page, "admin");
  await go(page, "Team & access");
  const button = page.getByRole("button", { name: "Sign out everywhere: Test viewer" });
  await button.click();
  await expect(button).toBeHidden();
  await elsewhere.reload();
  await expect(elsewhere).toHaveURL(/\/login$/);
});

test("every screen fits on a phone, and none of them breaks", async ({ page }) => {
  test.setTimeout(90_000); // it opens every page
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(`${page.url()}: ${error.message}`));
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "admin");
  const screens = ["", "approvals", "listings", "reviews?review=", "reviews?review=r-nail", "content", "clients", "clients?client=T1", "locations", "clients/T1/locations", "clients/T1/listings", "clients/T1/reviews", "clients/T1/content", "clients/T1/locations/T1-01", "content?show=weeks", "runs"];
  const more = ["performance", "performance?client=T1", "reports", "usage", "team-activity", "google", "google?client=DEMO", "assistants", "team", "evaluation", "settings"];
  for (const screen of [...screens, ...more, "account"]) {
    await page.goto(`/${screen}`);
    await expect(page.getByRole("main").getByRole("heading").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(extra, `/${screen} is wider than the phone`).toBeLessThanOrEqual(0);
  }
  for (const name of ["Settings", "Overview"]) {
    await page.getByRole("button", { name: "Open the menu" }).click();
    await go(page, name);
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.getByRole("dialog", { name: "Menu" })).toBeHidden(); // choosing a page closes it
    await page.getByRole("button", { name: "Open the menu" }).click();
    await expect(page.getByRole("link", { name, exact: true })).toBeInViewport();
    await page.keyboard.press("Escape");
  }
  expect(errors).toEqual([]);
});
