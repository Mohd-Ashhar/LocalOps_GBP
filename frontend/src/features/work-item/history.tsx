"use client";

import { useState, type ReactNode } from "react";

import { CheckBadge } from "@/components/status";
import type { ItemDetail } from "@/lib/api";
import { compareWords } from "@/lib/diff";
import { didWhat, showDate, showTime } from "@/lib/format";
import { checkOf } from "@/lib/status";

/** What is inside is only built once it is opened, so a long history costs nothing until somebody wants it. */
export function Fold({ title, start = false, children }: { title: ReactNode; start?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(start);
  return (
    <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)} className="fold border-t border-line px-5 py-3">
      <summary>{title}</summary>
      {open && <div className="mt-3 pb-1">{children}</div>}
    </details>
  );
}

const textOf = (payload: Record<string, unknown>) => String(payload.text ?? payload.suggested_fix ?? "");

/** What a person made of the AI's text. The first version is kept, whatever happens to the item. */
export function Changed({ detail }: { detail: ItemDetail }) {
  const now = detail.versions[0];
  const before = detail.versions.find((version) => !version.by_person);
  if (!now?.by_person || !before || textOf(now.payload) === textOf(before.payload)) return null;
  return (
    <Fold title={`What ${now.created_by} changed`}>
      <p className="max-w-prose text-read">
        {compareWords(textOf(before.payload), textOf(now.payload)).map((piece, index) => (
          <span key={index}>
            {piece.change === "removed" && <del className="text-danger">{piece.words}</del>}
            {piece.change === "added" && <ins className="bg-success-soft font-medium text-success">{piece.words}</ins>}
            {piece.change === "same" && piece.words}{" "}
          </span>
        ))}
      </p>
      <p className="mt-2 text-muted">Crossed out: only in the first version. Underlined: written by a person.</p>
    </Fold>
  );
}

/** Every text this item ever had. The newest first. */
export function Versions({ detail }: { detail: ItemDetail }) {
  if (detail.versions.length < 2) return null;
  return (
    <Fold title={`All ${detail.versions.length} versions`}>
      <ol className="grid gap-4">
        {detail.versions.map((version) => (
          <li key={version.version_no}>
            <p className="flex flex-wrap items-center gap-2">
              <strong>
                No. {version.version_no}, by {version.by_person ? version.created_by : "LocalOps"}
              </strong>
              <CheckBadge of={version} />
              <time dateTime={version.created_at} className="text-muted">
                {showTime(version.created_at)}
              </time>
            </p>
            <p className="mt-1 max-w-prose whitespace-pre-wrap">{textOf(version.payload) || "No text"}</p>
            {version.problems.map((problem) => (
              <p key={problem.code + problem.message} className="text-muted">
                {problem.message}
              </p>
            ))}
          </li>
        ))}
      </ol>
    </Fold>
  );
}

/** Who did what, and when. The database refuses to change it. */
export function History({ detail }: { detail: ItemDetail }) {
  return (
    <Fold title={`History (${detail.events.length} ${detail.events.length === 1 ? "event" : "events"})`}>
      <ol className="grid gap-3">
        {detail.events.map((event) => {
          const version = detail.versions.find((entry) => entry.version_no === event.to_version);
          const wrote = ["created", "regenerated", "edit"].includes(event.action);
          const checked = wrote || event.action === "recheck";
          return (
            <li key={event.created_at + event.action} className="border-l-2 border-line pl-3">
              <p>
                <strong>{event.user}</strong> {didWhat(event)}
                {event.through && `, through the assistant "${event.through}"`}{" "}
                <time className="text-muted" dateTime={event.created_at} title={showDate(event.created_at)}>
                  {showTime(event.created_at)}
                </time>
              </p>
              {event.reason && <p className="text-muted">&ldquo;{event.reason}&rdquo;</p>}
              {checked && version && (
                <p className="mt-0.5 max-w-prose text-muted">
                  Version {version.version_no}: {checkOf(version).label.toLowerCase().replace("ai", "AI")}
                  {version.checked_with?.model && `, read by ${version.checked_with.model}`}
                  {version.checked_with && ` on ${showTime(version.checked_with.at)}`}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </Fold>
  );
}
