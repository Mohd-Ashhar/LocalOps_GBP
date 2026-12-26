import type { IconName, Tone } from "@/components/ui";

import { plain } from "./format";

/** How every state in LocalOps is named, coloured and explained. Screens never decide this for themselves. */
export type State = {
  label: string;
  tone: Tone;
  look?: "soft" | "outline" | "dashed" | "solid";
  icon?: IconName;
  explain: string;
};

type Item = { status: string; check?: string; outdated?: boolean; due?: string | null };

const today = () => new Date().toLocaleDateString("en-CA");

const STATES: Record<string, State> = {
  draft: { label: "Draft", tone: "neutral", look: "outline", icon: "edit", explain: "It cannot be approved yet. Its text needs work, or a check" },
  pending: { label: "Pending approval", tone: "warning", icon: "clock", explain: "It passed every check and waits for a person" },
  CLARIFICATION: { label: "Question asked", tone: "warning", icon: "question", explain: "Somebody asked a question that has to be answered first" },
  ESCALATED: { label: "Escalated", tone: "danger", icon: "escalate", explain: "Only an admin can approve or reject it" },
  APPROVED: { label: "Approved", tone: "info", icon: "check", explain: "Approved, and not published yet" },
  REJECTED: { label: "Rejected", tone: "neutral", icon: "close", explain: "Somebody decided against it" },
  scheduled: { label: "Scheduled", tone: "info", icon: "calendar", explain: "It will be sent on its date, after one more check" },
  PUBLISHING: { label: "Being published", tone: "info", icon: "send", explain: "On its way to Google. Customers may not see it yet" },
  PUBLISHED: { label: "Published", tone: "success", look: "solid", icon: "check", explain: "Google shows it to customers" },
  PUBLISH_FAILED: { label: "Not published", tone: "danger", icon: "alert", explain: "Google did not take it, or it is unclear whether it did" },
  PUBLISHED_SIMULATED: {
    label: "Simulated, not sent",
    tone: "neutral",
    look: "dashed",
    icon: "simulated",
    explain: "The request was only recorded. Nothing went to Google",
  },
  SUPERSEDED: { label: "No longer needed", tone: "neutral", look: "outline", explain: "A later run no longer proposes it" },
};

/** The state of a proposal as a person understands it: whether it is ready matters more than where it is stored. */
export function stateOf({ status, check, outdated, due }: Item): State {
  if (status === "PENDING_REVIEW") {
    const ready = check === undefined || (check === "passed" && !outdated);
    return STATES[ready ? "pending" : "draft"]!;
  }
  if (status === "PUBLISHING" && due && due > today()) return STATES.scheduled!;
  return STATES[status] ?? { label: plain(status), tone: "neutral", explain: "" };
}

export const LANES: Record<string, State> = {
  escalate_now: { label: "Escalate now", tone: "danger", icon: "escalate", explain: "Serious: an admin has to decide" },
  flag_fake: { label: "Looks fake", tone: "warning", icon: "flag", explain: "Probably spam, or not from a customer" },
  needs_human: { label: "Needs a person", tone: "warning", explain: "A person has to judge this one" },
  auto_approve: { label: "Standard reply", tone: "neutral", explain: "Simple. It can be approved together with others" },
  high: { label: "High", tone: "danger", explain: "Customers are misled, or cannot find the business" },
  medium: { label: "Medium", tone: "warning", explain: "Wrong or missing details" },
  low: { label: "Low", tone: "neutral", explain: "Worth improving" },
  confirm: { label: "Confirm first", tone: "warning", icon: "question", explain: "The client has to confirm something before this is approved" },
  ready: { label: "Ready to review", tone: "neutral", explain: "Nothing special about this one" },
};

export const laneOf = (lane: string): State => LANES[lane] ?? { label: plain(lane), tone: "neutral", explain: "" };

const CHECKS: Record<string, State> = {
  passed: { label: "Passed every check", tone: "success", icon: "check", explain: "Rules in code and the AI check found nothing" },
  failed: { label: "Needs editing", tone: "danger", icon: "alert", explain: "A check found a problem in the text" },
  pending: { label: "Being checked", tone: "warning", icon: "clock", explain: "The text is saved, and its check has not finished" },
  not_checked: { label: "Not checked by AI", tone: "warning", icon: "alert", explain: "The AI check could not run" },
  outdated: { label: "Check again", tone: "warning", icon: "run", explain: "The rules changed after this text was checked" },
};

export const checkOf = ({ check, outdated = false }: { check: string; outdated?: boolean }): State =>
  CHECKS[outdated ? "outdated" : check] ?? { label: plain(check), tone: "neutral", explain: "" };

const RUNS: Record<string, State> = {
  queued: { label: "Waiting to start", tone: "neutral", icon: "clock", explain: "It starts when the run before it has ended" },
  running: { label: "Running", tone: "info", icon: "run", explain: "It is working now" },
  succeeded: { label: "Succeeded", tone: "success", icon: "check", explain: "Every step finished" },
  partial: { label: "Partial", tone: "warning", icon: "alert", explain: "Some steps failed. Resume does only those again" },
  failed: { label: "Failed", tone: "danger", icon: "alert", explain: "It stopped. The reason is next to it" },
  cancelled: { label: "Cancelled", tone: "neutral", icon: "close", explain: "Somebody stopped it" },
};

export const runState = (status: string): State => RUNS[status] ?? { label: plain(status), tone: "neutral", explain: "" };

export const OPEN = ["PENDING_REVIEW", "CLARIFICATION", "ESCALATED"];
export const EVERY = [...OPEN, "APPROVED", "REJECTED", "PUBLISHING", "PUBLISHED", "PUBLISH_FAILED", "PUBLISHED_SIMULATED", "SUPERSEDED"];
export const ACTIVE_RUNS = ["queued", "running"];

export const sumOf = (counts: Record<string, number> | undefined, names: string[]) =>
  names.reduce((sum, name) => sum + (counts?.[name] ?? 0), 0);
