import { expect, test, type APIRequestContext } from "@playwright/test";

import { card, go, signIn } from "./helpers";

type Answer = { isError?: boolean; structuredContent?: Record<string, unknown>; content: { text: string }[] };

/** Uses a tool of the MCP server, as an assistant would. */
async function use(request: APIRequestContext, token: string, name: string, given: Record<string, unknown> = {}) {
  const version = "2026-07-28";
  const answer = await request.post("http://127.0.0.1:8112/mcp", {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": version,
      "Mcp-Method": "tools/call",
      "Mcp-Name": name,
    },
    data: {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name,
        arguments: given,
        _meta: {
          "io.modelcontextprotocol/protocolVersion": version,
          "io.modelcontextprotocol/clientInfo": { name: "browser-test", version: "1" },
          "io.modelcontextprotocol/clientCapabilities": {},
        },
      },
    },
  });
  return { status: answer.status(), result: answer.ok() ? ((await answer.json()).result as Answer) : null };
}

test("an assistant drafts and asks, and the person decides", async ({ page, request, context }) => {
  await signIn(page, "admin");
  await page.getByRole("link", { name: /Your account/ }).click();
  const assistants = card(page, "AI assistants");
  await assistants.getByRole("button", { name: "Create an access token" }).click();
  await assistants.getByLabel(/Name, so that/).fill("Claude in a test");
  await assistants.getByLabel("Slate Books").check();
  await assistants.getByLabel(/Start runs, and edit/).check();
  await assistants.getByLabel(/Ask you to approve/).check();
  await assistants.getByLabel("Your password").fill("wrong");
  await assistants.getByRole("button", { name: "Create token" }).click();
  await expect(assistants.getByRole("alert")).toContainText("The password is not right");
  await assistants.getByLabel("Your password").fill("browser-test-only");
  await assistants.getByRole("button", { name: "Create token" }).click();
  const token = await assistants.getByLabel("Access token", { exact: true }).inputValue();
  expect(token).toMatch(/^localops_/);
  await expect(assistants.getByLabel("Command for Claude Code")).toHaveValue(/claude mcp add .*8112\/mcp/);
  await expect(assistants.getByRole("row", { name: /Claude in a test/ })).toContainText("Read, Draft, Ask for decisions");
  await page.reload();
  await expect(assistants.getByRole("row", { name: /Claude in a test/ })).toBeVisible();
  await expect(page.getByText(token)).toHaveCount(0); // shown only once

  // The assistant finds a post, changes it, and asks for approval. No other test touches the last post of Slate Books.
  const queue = await use(request, token, "get_pending_approvals", { client_id: "T2", type: "post" });
  const items = queue.result!.structuredContent!.items as { work_item_id: string; version_no: number; title: string }[];
  const { work_item_id, version_no, title } = items.at(-1)!;
  const words = "Lakeside, look here. Up to 30% off selected rye loaves. Valid 28 December to 10 January.";
  const edit = { work_item_id, version_no, text: words };
  const saved = await use(request, token, "edit_work_item", edit);
  expect(saved.result!.structuredContent).toMatchObject({ version_no: version_no + 1, check: "passed", ready_to_approve: true });
  const asked = await use(request, token, "approve_work_item", { work_item_id, version_no: version_no + 1 });
  const { link, state } = asked.result!.structuredContent as { link: string; state: string };
  expect(state).toBe("waiting");

  // The link also works for somebody who has to sign in first.
  await context.clearCookies();
  await page.goto(link);
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel("Email").fill("admin@example.test");
  await page.getByLabel("Password").fill("browser-test-only");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Approve this post?" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: title })).toBeVisible();
  await expect(page.getByText(words)).toBeVisible();
  await go(page, "Today");
  await expect(page.getByText("asks you to confirm 1 decision")).toBeVisible();
  await page.getByRole("link", { name: "Look at it" }).click();
  await page.getByRole("link", { name: /^Approve: / }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("status")).toContainText("You confirmed this");
  await page.getByRole("link", { name: "Open the item with its history" }).click();
  await page.getByText(/^History/).click();
  await expect(page.getByText('edited it, through the assistant "Claude in a test"')).toBeVisible();

  // Publishing is a request of its own, and this one is declined.
  const publish = await use(request, token, "publish_approved_content", { work_item_id, version_no: version_no + 1 });
  await page.goto((publish.result!.structuredContent as { link: string }).link);
  await expect(page.getByRole("button", { name: "Publish (simulated)" })).toBeVisible();
  await page.getByRole("button", { name: "Decline the request" }).click();
  await expect(page.getByRole("status")).toContainText("You declined this");

  await page.getByRole("link", { name: /Your account/ }).click();
  await assistants.getByRole("button", { name: "End Claude in a test" }).click();
  await expect(assistants.getByRole("row", { name: /Claude in a test/ })).toHaveCount(0);
  expect((await use(request, token, "list_clients")).status).toBe(401);
});

test("a viewer can only let an assistant read", async ({ page }) => {
  await signIn(page, "viewer");
  await page.getByRole("link", { name: /Your account/ }).click();
  await page.getByRole("button", { name: "Create an access token" }).click();
  await expect(page.getByText("Read listings, reviews, posts")).toBeVisible();
  await expect(page.getByLabel(/Start runs/)).toHaveCount(0);
});

test("the way back after signing in never leads to another website", async ({ page }) => {
  for (const next of ["https://evil.example/", "//evil.example/", "/x/..//evil.example/", "/\\evil.example/"]) {
    await page.context().clearCookies();
    await page.goto(`/login?next=${encodeURIComponent(next)}`);
    await page.getByLabel("Email").fill("csm@example.test");
    await page.getByLabel("Password").fill("browser-test-only");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL((url) => url.pathname !== "/login");
    expect(new URL(page.url()).host).toBe("localhost:3100");
  }
});
