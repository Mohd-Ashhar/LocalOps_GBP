// Records the approval demo. Start it with: sh scripts/record_demo.sh
import { button, end, inQueue, link, page, press, say, show, top } from "./stage.mjs";

const { BASE, CSM_PASSWORD } = process.env;
const tab = (name) => page.getByRole("group", { name: "Type" }).getByRole("button", { name });

await page.goto(`${BASE}/login`);
await say("LocalOps proposes listing fixes, review replies and posts. A person decides.");
await page.getByLabel("Email").fill("csm@localops.example");
await page.getByLabel("Password").fill(CSM_PASSWORD);
await press(button("Sign in"));
await page.getByRole("heading", { level: 1 }).waitFor();
await say("A CSM signs in and sees what needs attention, the most serious first.");

await press(link("Approval queue"));
await press(tab("Replies"));
await page.getByLabel("Priority").selectOption({ label: "Escalate now" });
await press(inQueue(/review.*Escalate now/s));
await say("Serious reviews are escalated. The highlighted words show why.");
await say("The draft is a holding reply. A CSM cannot approve it. Only an admin can.");

await page.getByLabel("Priority").selectOption({ label: "Standard reply" });
await press(inQueue(/review.*Standard reply/s));
await show(page.getByRole("article").getByRole("textbox").first());
await say("Most reviews are simple: the evidence first, then the proposed reply.");
await press(button("Approve"));
await show(page.getByText(/^Publishing is simulated for this item/));
await say("Approved. Nothing has been sent. This is the exact request Google would receive.");
await press(button("Publish (simulated)"));
await say("Publishing is a separate step, and here it is simulated.");

await top();
await press(tab("Posts"));
await press(inQueue(/Buy 1 Get 1/));
await say("Code picks the dates and fills in the offer terms. The AI only writes around them.");
const text = page.getByLabel("Post text");
const original = await text.inputValue();
await text.fill(`${original} Get 90% off everything!`);
await show(page.getByRole("article").getByRole("listitem").filter({ hasText: "90" }).first());
await say("An invented discount is caught as you type.");
await text.fill(`${original} See you there.`);
await press(button("Save edit"));
await page.getByText("Passes every check").waitFor({ timeout: 30_000 }); // Claude reads the edited text
await show(page.getByText("Passes every check"));
await say("Saving asks the AI to read the new words too. Only a text that passed can be approved.");
await press(button("Approve"));
await press(page.getByText(/^History/));
await page.getByText(/passed every check, read by/).last().scrollIntoViewIfNeeded();
await say("The history keeps the AI's first version, and says which model checked the new one.");

await top();
await press(tab("Listing fixes"));
await press(inQueue(/Hours mismatch/));
await say("Listing fixes come from code. No AI is involved in finding them.");
await press(button("Reject"));
await page.getByRole("dialog").getByRole("textbox").fill("The client is changing these hours next month");
await press(page.getByRole("dialog").getByRole("button", { name: "Reject" }));
await press(page.getByText(/^History/));
await say("A rejection needs a reason, and every decision stays in the history.");

await top();
await press(link("Content calendar"));
await say("Four weeks of posts. Days without an offer stay empty.");
await press(link("Team activity"));
await page.getByRole("region", { name: /^What people did/ }).evaluate((node) => node.scrollIntoView({ block: "start" }));
await say("The team sees how many drafts were approved, edited or rejected.");
await press(link("AI usage"));
await page.getByRole("region", { name: /^AI cost/ }).waitFor();
await say("The estimated AI cost of every run so far, by workflow, task, model, client and day.");
await end();
