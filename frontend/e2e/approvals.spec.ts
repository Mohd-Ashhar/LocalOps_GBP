import { expect, test } from "@playwright/test";

import { openItem, signIn } from "./helpers";

test("a wrong password is refused, and signed-out pages lead to sign in", async ({ page }) => {
  await page.goto("/approvals");
  await expect(page).toHaveURL(/\/login\?next=%2Fapprovals$/); // and back to it after signing in
  await page.getByLabel("Email").fill("csm@example.test");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("email or password", { exact: false })).toBeVisible();
});

test("approve a reply, then publish it as a separate, simulated step", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Replies", "4-star review: Riverside");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("article").getByText("Approved", { exact: true })).toBeVisible();

  // Approval alone sends nothing. The exact request is shown before anyone publishes.
  await expect(page.getByText("PUT", { exact: true })).toBeVisible();
  await expect(page.getByText("will not be sent to Google")).toBeVisible();
  await page.getByRole("button", { name: "Publish (simulated)" }).click();
  await expect(page.getByText("nothing was sent")).toBeVisible();
  await expect(page.getByRole("button", { name: "Publish (simulated)" })).toBeHidden();
});

test("an edited post is checked again before it can be saved and approved", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Posts", "Rye week: Riverside, 28 December");
  const text = page.getByLabel("Post text");

  await text.fill("Riverside, look here. 50% off every loaf. Valid 28 December to 10 January.");
  await expect(page.getByRole("article").getByRole("listitem").filter({ hasText: "50" }).first()).toBeVisible();

  await text.fill("Riverside, look here. Up to 30% off selected rye loaves. Valid 28 December to 10 January.");
  await expect(page.getByText("The AI check for meaning runs when you save")).toBeVisible();
  await page.getByRole("button", { name: "Save edit" }).click();
  await expect(page.getByText("Passes every check")).toBeVisible();
  await page.getByText("History (2 events)").click();
  await expect(page.getByText("Version 2:")).toBeVisible();
  await expect(page.getByText("Version 1:")).toBeVisible();

  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("article").getByText("Approved", { exact: true })).toBeVisible();
});

test("a breaking edit can be saved but not approved", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Posts", "Rye week: Riverside, 31 December");
  await page.getByLabel("Post date").fill("2027-01-20");
  await page.getByRole("button", { name: "Save edit" }).click();
  await expect(page.getByText("You can approve it after that")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeDisabled();
});

test("an edit is read by the AI check, and text it could not read is never shown as passed", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Replies", "5-star review: Lakeside");
  const reply = page.getByRole("textbox", { name: /^Reply/ });
  const approve = page.getByRole("button", { name: "Approve", exact: true });

  // No word rule sees this promise. The AI check does.
  await reply.fill("Thank you. You will never feel a thing here.");
  await page.getByRole("button", { name: "Save edit" }).click();
  await expect(page.getByText("One problem to fix")).toBeVisible();
  await expect(approve).toBeDisabled();

  // Here the check gets no answer.
  await reply.fill("Thank you, written in a storm.");
  await page.getByRole("button", { name: "Save edit" }).click();
  await expect(page.getByRole("article").getByText("Not checked by AI", { exact: true })).toBeVisible();
  await expect(page.getByText("Claude did not answer in time")).toBeVisible();
  await expect(page.getByText("Passes every check")).toBeHidden();
  await expect(approve).toBeDisabled();
  await page.getByRole("button", { name: "Check again" }).click();
  await page.getByText("History (4 events)").click();
  await expect(page.getByText("asked for the AI check again")).toBeVisible();
  await expect(approve).toBeDisabled();

  // Only an admin can take that responsibility.
  await expect(page.getByText("Only an admin can accept it without the check.")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "admin");
  await openItem(page, "Replies", "5-star review: Lakeside");
  await page.getByRole("button", { name: "Accept without the check" }).click();
  await page.getByRole("dialog").getByRole("textbox").fill("Read it twice, it only says thank you");
  await page.getByRole("button", { name: "Accept this text" }).click();
  await expect(page.getByText("An admin read this text and accepted it as it is.")).toBeVisible();
  await approve.click();
  await expect(page.getByRole("article").getByText("Approved", { exact: true })).toBeVisible();
});

test("an edit whose check was interrupted is kept, and has to be checked before approval", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Posts", "Map week");
  // The queue shows several posts of this offer. The interrupted one says so.
  await page.getByRole("region", { name: "Queue" }).getByRole("button").filter({ hasText: "Being checked" }).click();
  await expect(page.getByText("The text is saved. Its check has not finished yet.")).toBeVisible();
  const approve = page.getByRole("button", { name: "Approve", exact: true });
  await expect(approve).toBeDisabled();

  await page.getByRole("button", { name: "Check again" }).click();
  await expect(page.getByText("Passes every check")).toBeVisible();
  await approve.click();
  await expect(page.getByRole("article").getByText("Approved", { exact: true })).toBeVisible();
});

test("rejecting a listing fix needs a reason, which is kept", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Listing fixes", "Phone mismatch: Riverside");
  await expect(page.locator("mark")).toHaveText("+91 80 5550 7777");
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Reject" }).click();
  await expect(dialog).toBeVisible(); // The browser asks for the missing reason.
  await dialog.getByRole("textbox").fill("The client is changing this number next week");
  await dialog.getByRole("button", { name: "Reject" }).click();
  await expect(page.getByRole("article").getByText("Rejected", { exact: true })).toBeVisible();
  await expect(page.getByText("Test csm rejected this: “The client is changing this number next week”")).toBeVisible();
  await page.getByText("History (2 events)").click();
  await expect(page.getByRole("article").getByRole("listitem").filter({ hasText: "next week" })).toBeVisible();
});

test("only an admin can clear an escalated review", async ({ page }) => {
  await signIn(page);
  await openItem(page, "Replies", "1-star review: Riverside");
  await expect(page.locator("mark")).toHaveText("There was a nail in my roll.");
  await expect(page.getByText("Only an admin can approve or reject it.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeHidden();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await signIn(page, "admin");
  await openItem(page, "Replies", "1-star review: Riverside");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
});

test("replies that passed every check can be approved together", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Approval queue", exact: true }).click();
  await page.getByRole("button", { name: "Replies", exact: true }).click();
  await page.getByLabel(/^Select the \d+ that passed every check$/).check();
  await page.getByRole("button", { name: /^Approve \d+$/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^Approve \d+$/ }).click();
  await expect(page.getByRole("status").filter({ hasText: "Approved" })).toBeVisible();
  // The escalated one is still waiting for an admin.
  await expect(page.getByRole("region", { name: "Queue" }).getByText("1-star review: Riverside")).toBeVisible();
});

test("a viewer can read the evidence but has nothing to press", async ({ page }) => {
  await signIn(page, "viewer");
  await openItem(page, "Listing fixes", "Missing listing: Hilltop");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeHidden();
  await expect(page.getByLabel("What to do")).not.toBeEditable();
  await expect(page.getByText("Slate Books")).toBeHidden();
});
