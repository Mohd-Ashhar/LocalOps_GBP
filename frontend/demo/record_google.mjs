// Records the Google and AI assistant demo. Start it with: sh scripts/demo_google.sh record
import { callTool } from "./mcp.mjs";
import { button, context, end, inQueue, link, page, pause, press, region, say, top } from "./stage.mjs";

const { BASE, ADMIN_PASSWORD, MCP_URL } = process.env;
const google = region("Google Business Profile");
const article = page.getByRole("article");
const run = { timeout: 180_000 };

async function openQueue(title, type = "replies") {
  await page.goto(`${BASE}/approvals?client=DEMO&type=${type}`);
  await press(inQueue(title));
}

async function readFromGoogle() {
  await press(google.getByRole("button", { name: "Read from Google" }));
  await google.getByRole("button", { name: "Reading from Google" }).waitFor();
  await google.getByRole("button", { name: "Read from Google" }).waitFor(run);
}

await page.goto(`${BASE}/login`);
await say("LocalOps with Google Business Profile. The shop is invented, and Google is a mock: nothing here reaches the real one.");
await page.getByLabel("Email").fill("admin@localops.example");
await page.getByLabel("Password").fill(ADMIN_PASSWORD);
await press(button("Sign in"));
await button("Sign out").waitFor();

// --- Connecting, and saying whose each profile is ---
await page.goto(`${BASE}/google?client=DEMO`);
await google.waitFor();
await say("An admin connects a client once, on Google's own sign-in page.");
await press(google.getByRole("button", { name: "Connect to Google" }));
await say("The owner of the profiles agrees here. LocalOps never sees their password.");
await press(link("Allow access"));
await google.getByText(/^Connected by/).waitFor();
await readFromGoogle();
await google.getByRole("table").scrollIntoViewIfNeeded();
await say("Code proposes which official location each profile belongs to, and shows how many details agree. An admin decides.");
for (const title of ["Copper Kettle – Aundh", "Best Tea Pune", "Copper Kettle – Camp", "Kettle Repair Works"]) {
  const row = google.getByRole("row", { name: new RegExp(title) });
  await press(row.getByRole("button", { name: "Confirm" }));
  await row.getByRole("button", { name: "Change" }).waitFor();
}
await say("The repair shop is not this client's, so nothing about it is read.");
await press(google.getByRole("button", { name: "Switch publishing on" }));
await page.getByRole("dialog").getByRole("textbox").fill("Agreed by the owner in the meeting today");
await say("Nothing can be published before someone notes that the client agreed.");
await press(page.getByRole("dialog").getByRole("button", { name: "Switch on" }));
await readFromGoogle();
await region("Performance on Google").evaluate((node) => node.scrollIntoView({ block: "start" }));
await say("Google's own figures, summed by code. 'Not available' is not the same as zero.");

// --- The runs, and the audit while they work ---
await press(link("Workflow runs"));
await press(button("Run checks"));
const form = page.getByRole("form", { name: "Start a run" });
await form.getByLabel("Client").selectOption({ label: "Copper Kettle" });
await form.getByLabel("Listings", { exact: true }).uncheck();
await say("Now Claude reads the new reviews, and drafts replies and posts.");
await press(button("Start run"));
await page.goto(`${BASE}/listings?client=DEMO`);
await press(page.getByRole("list", { name: "Listings" }).getByRole("button", { name: "Phone mismatch" }));
await article.getByText(/Google changed this itself/).first().scrollIntoViewIfNeeded();
await say("Meanwhile: the listing audit already ran on the live values. Code compares and scores, so this costs nothing.");
await say("Google changed this number itself. LocalOps reports it, and never overwrites the client's official details.");
await page.goto(`${BASE}/runs?client=DEMO`);
await region("Runs").getByRole("row", { name: /Reviews, Content.*(Finished|Succeeded|Done|Partial)/s }).waitFor(run);

// --- Replies ---
await openQueue(/1-star review: Aundh/);
await say("Glass in the tea. This review is escalated, and only an admin may decide about it.");
await openQueue(/3-star review: Aundh/);
await say("A mild complaint. Claude drafted this reply, and code and a second AI check have read it.");
await press(article.getByRole("button", { name: "Approve", exact: true }));
await say("Approved. Nothing has been sent yet. This is the exact request.");
await press(article.getByRole("button", { name: "Publish to the mock" }));
await say("Before it is sent, the worker checks the approval, the text and the review on Google once more.");
await article.getByText(/Customers see it on Google since/).waitFor({ timeout: 60_000 });
await say("It counts as published only when Google shows it.");

// --- A post ---
await openQueue(/Winter tea week: Aundh/, "posts");
await say("Code chose the date and filled in the offer. Claude wrote the words around it.");
await press(article.getByRole("button", { name: "Approve", exact: true }));
await press(article.getByRole("button", { name: "Publish to the mock" }));
await say("A post goes out on its own day, and is checked again on that day.");

// --- An AI assistant ---
await press(link("AI assistants"));
const assistants = region("AI assistants");
await assistants.scrollIntoViewIfNeeded();
await say("AI assistants such as Claude can work here too, with an access token of their own.");
await press(assistants.getByRole("button", { name: "Create an access token" }));
await assistants.getByLabel(/Name, so that/).fill("My assistant");
await assistants.getByLabel(/Start runs, and edit/).check();
await assistants.getByLabel(/Ask you to approve/).check();
await assistants.getByLabel("Your password").fill(ADMIN_PASSWORD);
await say("Chosen clients, chosen rights, and an end date.");
// The secret does not belong in a video, not even one that has just been deleted.
await page.addStyleTag({ content: "textarea[readonly] { filter: blur(7px) }" });
await press(assistants.getByRole("button", { name: "Create token" }));
const token = await assistants.getByLabel("Access token", { exact: true }).inputValue();
await pause(1);

/** A page for what the assistant asked, and what LocalOps answered. These are real calls to the MCP server. */
async function openAssistant() {
  await page.goto("about:blank");
  await page.setContent(
    `<body style="margin:0;background:#251a2c;color:#f4eef7;font:17px/1.55 ui-monospace,monospace;padding:36px 48px 120px">
     <h1 style="font:600 22px system-ui;margin:0 0 22px">An AI assistant, connected through the MCP server</h1><div id="lines"></div></body>`,
  );
}

async function show(who, words) {
  await page.evaluate(
    ([asks, text]) => {
      const line = document.createElement("p");
      line.style.cssText = `margin:0 0 12px;white-space:pre-wrap;overflow-wrap:anywhere;color:${asks ? "#ffc72e" : "#f4eef7"}`;
      line.textContent = `${asks ? ">" : " "} ${text}`;
      document.querySelector("#lines").append(line);
    },
    [who === "asks", words],
  );
  await pause(1.6);
}

async function ask(name, given) {
  const { result } = await callTool(context.request, MCP_URL, token, name, given);
  if (!result || result.isError) throw new Error(`${name}: ${result?.content[0].text}`);
  await show("asks", `${name}(${Object.entries(given).map(([key, value]) => `${key}: ${JSON.stringify(value)}`).join(", ")})`);
  return result.structuredContent;
}

await openAssistant();
const queue = await ask("get_pending_approvals", { client_id: "DEMO", type: "review_reply" });
await show("answers", queue.items.map((item) => `${item.title}, ${item.status.toLowerCase().replace("_", " ")}`).join("\n  "));
await say("The assistant sees the same queue, through the same rules, and only for the clients of its token.");
const { work_item_id, version_no } = queue.items.find((item) => /5-star review: Baner/.test(item.title));
const words = "Thank you. We are happy that you enjoyed the ginger tea. See you soon in Baner.";
const saved = await ask("edit_work_item", { work_item_id, version_no, text: words });
await show("answers", `Saved as version ${saved.version_no}. Check: ${saved.check}. Ready to approve: ${saved.ready_to_approve}`);
await say("Its edit is a new version, and goes through the same checks as an edit by a person.");
const version = { work_item_id, version_no: saved.version_no };
const asked = await ask("approve_work_item", version);
await show("answers", asked.next + ":\n  " + asked.link);
await say("It cannot approve anything. It can only ask, and it gets a link for its person.");
await page.goto(asked.link);
await page.getByRole("heading", { level: 1 }).waitFor();
await say("The person reads the exact text, and decides.");
await press(button("Approve"));
await page.getByRole("status").getByText(/You confirmed this/).waitFor();
await openAssistant();
const publish = await ask("publish_approved_content", version);
await show("answers", publish.next + ":\n  " + publish.link);
await say("Publishing is a question of its own.");
await page.goto(publish.link);
await press(button("Publish to the mock"));
await press(link("Open the item with its history"));
await article.getByText(/Customers see it on Google since/).waitFor({ timeout: 60_000 });
await press(page.getByText(/^History/));
await say("The history shows who decided, and which assistant helped.");

// --- What it all took ---
await page.goto(`${BASE}/google?client=DEMO`);
await region("Google, last 30 days").evaluate((node) => node.scrollIntoView({ block: "start" }));
await say("Requests to Google and their errors are counted apart from the AI's.");
await page.goto(`${BASE}/assistants`);
await region("AI assistants, last 30 days").evaluate((node) => node.scrollIntoView({ block: "start" }));
await say("Every call of an assistant is recorded too. A person made every decision.");
await end();
