"use client";

import { useState } from "react";

import { MockBadge } from "@/components/status";
import { Banner, Button } from "@/components/ui";
import type { ItemDetail } from "@/lib/api";
import { showTime } from "@/lib/format";

import { Fold } from "./history";

const SENT_OFF = ["PUBLISHING", "PUBLISHED", "PUBLISH_FAILED"];

/** The person decides here: publish it, stop it, or replace a reply that is already on Google. */
export function PublishButtons({
  detail,
  busy,
  onPublish,
  onWithdraw,
}: {
  detail: ItemDetail;
  busy: boolean;
  onPublish: (replace: boolean) => void;
  onWithdraw: () => void;
}) {
  const { publishing, allowed_actions: allowed } = detail;
  const [replace, setReplace] = useState(false);
  const real = publishing.mode !== "simulated";
  const taken = real && publishing.current_reply;
  if (allowed.includes("withdraw")) {
    return (
      <Button disabled={busy} onClick={onWithdraw}>
        Do not send it
      </Button>
    );
  }
  if (!allowed.includes("publish")) return null;
  return (
    <>
      {taken && (
        <Banner tone="warning" title="This review already has a reply on Google" className="w-full">
          <p>&ldquo;{publishing.current_reply}&rdquo;</p>
          <label className="mt-1.5 flex items-center gap-2 font-medium">
            <input type="checkbox" checked={replace} onChange={(event) => setReplace(event.target.checked)} />
            Replace it with this one
          </label>
        </Banner>
      )}
      {publishing.blocked && (
        <Banner tone="warning" className="w-full">
          {publishing.blocked}.
        </Banner>
      )}
      <Button
        look="primary"
        disabled={busy || Boolean(publishing.blocked) || Boolean(taken && !replace)}
        onClick={() => onPublish(replace)}
      >
        {!real
          ? "Publish (simulated)"
          : detail.item.status === "PUBLISH_FAILED"
            ? "Try to publish it again"
            : publishing.mode === "mock"
              ? "Publish to the mock"
              : "Publish to Google"}
      </Button>
    </>
  );
}

/** How far it has come. Only Google's own answer makes it "published". */
export function PublishingState({ detail }: { detail: ItemDetail }) {
  const { publishing, published_at: published, item } = detail;
  if (publishing.mode === "simulated" || !SENT_OFF.includes(item.status)) return null;
  const next = publishing.next_try_at && showTime(publishing.next_try_at);
  const says: Record<string, string> = {
    waiting: publishing.problem ? `${publishing.problem}. The next try is on ${next}.` : `It will be sent on ${next}.`,
    sending: publishing.problem ? `${publishing.problem}. We look again on ${next}.` : "It is being sent now.",
    sent: "Google has it, and checks it before customers see it.",
    live: `Customers see it on Google since ${published && showTime(published)}.`,
  };
  const failed = item.status === "PUBLISH_FAILED";
  return (
    <Banner role="status" tone={failed ? "danger" : published ? "success" : "info"} icon={failed ? "alert" : published ? "check" : "send"} className="mt-4">
      {publishing.mode === "mock" && (
        <p className="mb-1.5">
          <MockBadge />
        </p>
      )}
      <p>{failed ? `${publishing.problem ?? "It was not published"}.` : says[publishing.state ?? "waiting"]}</p>
    </Banner>
  );
}

/** The exact request, before and after it is sent. */
export function GoogleRequest({ detail }: { detail: ItemDetail }) {
  const { request, publishing, published_at: published, item } = detail;
  const simulated = publishing.mode === "simulated";
  const recorded = SENT_OFF.includes(item.status) || (simulated && Boolean(published));
  const says = simulated
    ? published
      ? `Recorded on ${showTime(published)}. This is a simulation, so nothing was sent.`
      : "Publishing is simulated for this item, so this will not be sent to Google."
    : published
      ? "This is the exact request that was sent."
      : recorded
        ? "This is the exact request. If the approved text or the client's records change, it is not sent."
        : "Nothing is sent before somebody publishes it.";
  return (
    <Fold
      key={item.status} // opens by itself once it is approved
      start={item.status === "APPROVED" || recorded}
      title={recorded ? "Request for Google" : "What would be sent to Google"}
    >
      <p className="max-w-prose text-muted">{says}</p>
      {request.kind === "api" ? (
        <div className="mt-3 overflow-x-auto rounded-md border border-line bg-subtle p-3 font-mono text-meta">
          <p className="mb-2 break-all">
            <strong>{request.method}</strong> {request.url}
          </p>
          <pre className="whitespace-pre-wrap">{JSON.stringify(request.body, null, 2)}</pre>
        </div>
      ) : (
        <ol className="mt-3 list-decimal space-y-1 pl-5">
          {request.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      <ul className="mt-3 max-w-prose list-disc space-y-1 pl-5 text-muted">
        {request.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </Fold>
  );
}
