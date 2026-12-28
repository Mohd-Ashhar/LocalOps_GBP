// A browser that records itself, with captions. Used by the scripts that record the demos.
import { chromium } from "@playwright/test";

const { OUT, FAST } = process.env; // FAST=1 skips the reading time, to try a script
const size = { width: 1280, height: 800 };
const browser = await chromium.launch();
export const context = await browser.newContext({ viewport: size, recordVideo: { dir: OUT, size } });
export const page = await context.newPage();
page.setDefaultTimeout(10_000);

export const pause = (seconds) => page.waitForTimeout(seconds * (FAST ? 60 : 1000));

/** Shows a caption at the top, long enough to read. The buttons and the text are further down. */
export async function say(text) {
  await page.evaluate((words) => {
    let box = document.querySelector("#demo-caption");
    if (!box) {
      box = document.createElement("div");
      box.id = "demo-caption";
      box.style.cssText =
        "position:fixed;inset:14px 0 auto 0;margin:auto;width:fit-content;max-width:860px;padding:12px 22px;" +
        "background:#251a2c;color:#fff;font:500 19px/1.4 system-ui;border-radius:8px;z-index:99;text-align:center;pointer-events:none";
      document.body.append(box);
    }
    box.textContent = words;
  }, text);
  await pause(1.2 + text.length / 22);
}

/** Clears the caption, then outlines what is about to be used, because a recording has no visible mouse. */
export async function press(target) {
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

/** Brings something to the middle of the screen, away from the bar with the buttons. */
export const show = (target) => target.evaluate((node) => node.scrollIntoView({ block: "center" }));

export const button = (name) => page.getByRole("button", { name, exact: true });
export const link = (name) => page.getByRole("link", { name, exact: true });
export const region = (name) => page.getByRole("region", { name });
export const inQueue = (text) => region("Queue").getByRole("button", { name: text }).first();
export const top = () => page.evaluate(() => scrollTo(0, 0));

/** Prints where the video is, for the script that started this. */
export async function end() {
  await pause(1);
  await context.close();
  console.log(await page.video().path());
  await browser.close();
}
