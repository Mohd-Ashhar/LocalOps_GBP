const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dayTime = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
});
const weekday = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });

/** Dates without a time are calendar days, so they are read as local and never shift. */
const calendar = (value: string) => new Date(`${value}T00:00:00`);

export const showDate = (value: string) => day.format(value.length === 10 ? calendar(value) : new Date(value));
export const showWeekday = (value: string) => weekday.format(calendar(value));
export const showTime = (value: string) => dayTime.format(new Date(value));

export function showCost(dollars: number): string {
  if (dollars === 0) return "$0";
  return `$${dollars.toFixed(dollars < 0.01 ? 4 : 2)}`;
}

export function showSeconds(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
}

export const capital = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);

/** "needs_human" becomes "Needs human". */
export const plain = (value: string) => capital(value.replaceAll("_", " ").toLowerCase());

/** A rate never travels without its counts: "12% (3 of 25)". */
export function showShare({ count, of, rate }: { count: number; of: number; rate: number | null }): string {
  if (rate === null) return "Nothing to measure yet";
  const percent = 100 * rate;
  return `${percent > 0 && percent < 1 ? percent.toFixed(1) : Math.round(percent)}% (${count} of ${of})`;
}

export const LANES: Record<string, string> = {
  escalate_now: "Escalate now",
  flag_fake: "Looks fake",
  needs_human: "Needs a person",
  auto_approve: "Standard reply",
  high: "High",
  medium: "Medium",
  low: "Low",
  confirm: "Confirm first",
  ready: "Ready to review",
};

export const CHECKS: Record<string, string> = {
  passed: "Passed every check",
  failed: "Needs editing",
  pending: "Being checked",
  not_checked: "Not checked by AI",
};

/** The kinds of problem a check can find, where the code itself does not say enough. */
export const PROBLEMS: Record<string, string> = {
  area: "Does not name its area",
  banned_meaning: "Means something the client never says",
  button: "Wrong button for the offer",
  claimed_action: "Claims an action nobody confirmed",
  compensation: "Offers compensation nobody approved",
  dates: "Wrong or missing dates",
  fault: "Admits or denies fault",
  instructions: "Speaks to an AI",
  last_day: "Wrong last day",
  liability: "Admits or denies fault",
  loose_date: "Vague date",
  meaning: "Another objection by the AI check",
  medical: "Medical promise",
  mismatch: "Does not fit the review or the offer",
  never_say: "Words the client never says",
  not_checked: "The AI check did not run",
  number: "A figure nobody checked",
  offer_terms: "Offer terms changed or missing",
  one_day: "Wrong day",
  promise: "Promises an outcome",
};

/** What a person or the system did to an item, as the end of a sentence that starts with a name. */
export const DID: Record<string, string> = {
  created: "proposed this",
  regenerated: "proposed a new version",
  superseded: "closed this",
  cleared: "closed this",
  shown_again: "opened this again",
  edit: "edited it",
  recheck: "asked for the AI check again",
  accept_unchecked: "accepted the text without the AI check",
  approve: "approved it",
  reject: "rejected it",
  ask: "asked a question",
  answer: "answered",
  escalate: "escalated it",
  reopen: "reopened it",
  publish: "published it (simulated)",
  withdraw: "stopped it before it was sent",
  sent: "sent it to Google",
  published: "found it live on Google",
  publish_failed: "could not publish it",
};

export const didWhat = ({ action, to_status }: { action: string; to_status: string | null }) =>
  action === "publish" && to_status === "PUBLISHING" ? "asked to publish it on Google" : (DID[action] ?? plain(action));

export const TYPES: Record<string, string> = {
  listing_fix: "Listing fix",
  review_reply: "Review reply",
  post: "Post",
  hours_post: "Hours notice",
};

export const STATUSES: Record<string, string> = {
  PENDING_REVIEW: "Waiting for review",
  CLARIFICATION: "Question asked",
  ESCALATED: "Escalated",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  PUBLISHING: "Being published",
  PUBLISHED: "Published",
  PUBLISH_FAILED: "Not published",
  PUBLISHED_SIMULATED: "Published (simulated)",
  SUPERSEDED: "No longer needed",
};

export const area = (locationName: string) => locationName.split("–").at(-1)?.trim() ?? locationName;

export const count = (number: number, noun: string) => `${number} ${noun}${number === 1 ? "" : "s"}`;

/** Works on calendar days in UTC, so daylight saving can never skip or repeat a day. */
export function addDays(day: string, number: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + number);
  return date.toISOString().slice(0, 10);
}
