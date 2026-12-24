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

/** "needs_human" becomes "Needs human". */
export function plain(value: string): string {
  const words = value.replaceAll("_", " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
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
