import { expect, test } from "@playwright/test";

test("pages only run their own scripts", async ({ page }) => {
  const refused: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) refused.push(message.text());
  });
  const answer = await page.goto("/login");
  const policy = answer?.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("frame-ancestors 'none'");
  expect(policy).not.toContain("unsafe-eval");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  expect(refused).toEqual([]);

  // The way an attack through a review would arrive: text that is shown as HTML by mistake.
  await page.evaluate(() => {
    document.body.insertAdjacentHTML("beforeend", `<img src="/missing.png" onerror="window.name = 'attacked'">`);
  });
  await expect.poll(() => refused.length).toBe(1);
  expect(await page.evaluate(() => window.name)).toBe("");

  const again = await page.goto("/login");
  expect(again?.headers()["content-security-policy"]).not.toBe(policy);
});
