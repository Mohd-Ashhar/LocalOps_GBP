// Records the approval demo. Start it with: sh scripts/record_demo.sh
import { chromium } from "@playwright/test";

const { BASE, OUT, CSM_PASSWORD, FAST } = process.env; // FAST=1 skips the reading time, to try the script
const size = { width: 1280, height: 800 };
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: size, recordVideo: { dir: OUT, size } });
const page = await context.newPage();
page.setDefaultTimeout(10_000);

const pause = (seconds) => page.waitForTimeout(seconds * (FAST ? 60 : 1000));

/** Shows a caption at the bottom, long enough to read. */
async function say(text) {
  await page.evaluate((words) => {
    let box = document.querySelector("#demo-caption");
    if (!box) {
      box = document.createElement("div");
      box.id = "demo-caption";
      box.style.cssText =
        "position:fixed;inset:auto 0 24px 0;margin:auto;width:fit-content;max-width:860px;padding:12px 22px;" +
        "background:#251a2c;color:#fff;font:500 19px/1.4 system-ui;border-radius:8px;z-index:99;text-align:center;pointer-events:none";
      document.body.append(box);
    }
    box.textContent = words;
  }, text);
  await pause(1.2 + text.length / 22);
}

/** Clears the caption, then outlines what is about to be used, because a recording has no visible mouse. */
async function press(target) {
  await page.evaluate(() => document.querySelector("#demo-caption")?.remove());
  await target.scrollIntoViewIfNeeded();
  await target.evaluate((node) => {
    node.style.outline = "4px solid #ffc72e";
    node.style.outlineOffset = "2px";
  });
  await pause(0.7);
  await target.evaluate((node) => (node.style.outline = ""));
  await target.click();
  await pause(0.9);
}

const button = (name) => page.getByRole("button", { name, exact: true });
const tab = (name) => page.getByRole("group", { name: "Type" }).getByRole("button", { name });
const inQueue = (text) => page.getByRole("region", { name: "Queue" }).getByRole("button", { name: text }).first();
const link = (name) => page.getByRole("link", { name, exact: true });

await page.goto(`${BASE}/login`);
await say("LocalOps proposes listing fixes, review replies and posts. A person decides.");
await page.getByLabel("Email").fill("csm@localops.example");
await page.getByLabel("Password").fill(CSM_PASSWORD);
await press(button("Sign in"));
await page.getByRole("heading", { level: 1 }).waitFor();
await say("A CSM signs in and sees what needs attention, the most serious first.");

await press(link("Approvals"));
await press(tab("Replies"));
await page.getByLabel("Priority").selectOption({ label: "Escalate now" });
await press(inQueue(/review.*Escalate now/s));
await say("Serious reviews are escalated. The highlighted words show why.");
await say("The draft is a holding reply. A CSM cannot approve it. Only an admin can.");

await page.getByLabel("Priority").selectOption({ label: "Standard reply" });
await press(inQueue(/review.*Standard reply/s));
await say("Most reviews are simple: evidence on the left, the proposed reply on the right.");
await press(button("Approve"));
await say("Approved. Nothing has been sent. This is the exact request Google would receive.");
await press(button("Publish (simulated)"));
await say("Publishing is a separate step, and here it is simulated.");

await page.evaluate(() => scrollTo(0, 0));
await press(tab("Posts"));
await press(inQueue(/Buy 1 Get 1/));
await say("Code picks the dates and fills in the offer terms. The AI only writes around them.");
const text = page.getByLabel("Post text");
const original = await text.inputValue();
await text.fill(`${original} Get 90% off everything!`);
await page.getByRole("article").getByRole("listitem").filter({ hasText: "90" }).first().waitFor();
await say("An invented discount is caught as you type.");
await text.fill(`${original} See you there.`);
await press(button("Save edit"));
await page.getByText("Passes every check").waitFor({ timeout: 30_000 }); // Claude reads the edited text
await say("Saving asks the AI to read the new words too. Only a text that passed can be approved.");
await press(button("Approve"));
await press(page.getByText(/^History/));
await page.getByText(/^Passed every check, read by/).last().scrollIntoViewIfNeeded();
await say("The history keeps the AI's first version, and says which model checked the new one.");

await page.evaluate(() => scrollTo(0, 0));
await press(tab("Listing fixes"));
await press(inQueue(/Hours mismatch/));
await say("Listing fixes come from code. No AI is involved in finding them.");
await press(button("Reject"));
await page.getByRole("dialog").getByRole("textbox").fill("The client is changing these hours next month");
await press(page.getByRole("dialog").getByRole("button", { name: "Reject" }));
await press(page.getByText(/^History/));
await say("A rejection needs a reason, and every decision stays in the history.");

await page.evaluate(() => scrollTo(0, 0));
await press(link("Content"));
await say("Four weeks of posts. Days without an offer stay empty.");
await press(link("Operations"));
await page.getByRole("region", { name: /^What people did/ }).evaluate((node) => node.scrollIntoView({ block: "start" }));
await say("The team sees how many drafts were approved, edited or rejected.");
await page.getByRole("region", { name: /^AI cost/ }).scrollIntoViewIfNeeded();
await say("The estimated AI cost of every run so far, by workflow, task, model, client and day.");
await pause(1);

await context.close();
console.log(await page.video().path());
await browser.close();
