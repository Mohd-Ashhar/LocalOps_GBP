"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { api, type Schemas } from "@/lib/api";
import { area, showDate } from "@/lib/format";

import { DraftCheck } from "./check-state";

export type Payload = Record<string, string>;

/** The proposed text. While somebody types, quick checks run in code. The check that counts runs on saving. */
export function Editor({
  id,
  type,
  business,
  payload,
  editable,
  edited,
  buttons,
  limit,
  onChange,
  children,
}: {
  id: string;
  type: string;
  business: string;
  payload: Payload;
  editable: boolean;
  edited: boolean;
  buttons: string[]; // the ones that suit the offer
  limit: number | null;
  onChange: (name: string, value: string) => void;
  children: ReactNode; // the state of the saved text, shown until something is edited
}) {
  const [settled, setSettled] = useState(payload);
  const text = JSON.stringify(payload);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(JSON.parse(text) as Payload), 400);
    return () => clearTimeout(timer);
  }, [text]);
  const check = useQuery({
    queryKey: ["check", id, settled],
    queryFn: () => api.post<Schemas["CheckOut"]>(`/work-items/${id}/check`, { payload: settled }),
    enabled: edited,
    placeholderData: (previous) => previous,
  });
  const isFix = type === "listing_fix";
  const isPost = type === "post" || type === "hours_post";
  const main = isFix ? "suggested_fix" : "text";
  const words = payload[main] ?? "";
  const tooLong = Boolean(limit && words.length > limit);

  return (
    <div className="grid gap-4">
      {isFix && (
        <label>
          <span className="mb-1 block font-medium">Correct value</span>
          <textarea
            rows={2}
            readOnly={!editable}
            value={payload.correct_value ?? ""}
            onChange={(event) => onChange("correct_value", event.target.value)}
            className="field field-sizing-content w-full"
          />
        </label>
      )}
      <label>
        <span className="mb-1 flex justify-between gap-3">
          <span className="font-medium">{isFix ? "What to do" : isPost ? "Post text" : "Reply"}</span>
          {!isFix && (
            <span className={`text-meta tabular-nums ${tooLong ? "font-semibold text-danger" : "text-muted"}`}>
              {words.length}
              {limit ? ` of ${limit}` : ""} characters
            </span>
          )}
        </span>
        <textarea
          rows={isFix ? 3 : 5}
          readOnly={!editable}
          aria-invalid={tooLong || undefined}
          value={words}
          onChange={(event) => onChange(main, event.target.value)}
          className="field field-sizing-content min-h-24 w-full py-2 text-read"
        />
      </label>
      {isPost && (
        <div className="flex flex-wrap gap-3">
          <label>
            <span className="mb-1 block font-medium">Post date</span>
            <input
              type="date"
              readOnly={!editable}
              value={payload.post_date ?? ""}
              onChange={(event) => onChange("post_date", event.target.value)}
              className="field"
            />
          </label>
          <label>
            <span className="mb-1 block font-medium">Button</span>
            <select disabled={!editable} value={payload.cta} onChange={(event) => onChange("cta", event.target.value)} className="field">
              {[...new Set([...buttons, payload.cta])].map((button) => (
                <option key={button}>{button}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      <div aria-live="polite">
        {!edited && children}
        {edited && check.error && <p className="text-danger">{check.error.message}</p>}
        {edited && !check.error && (
          <DraftCheck
            problems={check.data?.problems ?? []}
            note={check.data?.note ?? null}
            busy={!check.data || check.isFetching || JSON.stringify(settled) !== text}
          />
        )}
      </div>
      {isPost && <Preview business={business} payload={payload} />}
      {isFix && (
        <p className="text-muted">LocalOps does not change listings. After approval, a person makes this change in Business Profile Manager.</p>
      )}
    </div>
  );
}

/** Roughly what customers get to see. Google decides on the exact look. */
function Preview({ business, payload }: { business: string; payload: Payload }) {
  return (
    <figure>
      <figcaption className="mb-1 text-meta text-muted">Preview. The look on Google can differ, and posts have no photo.</figcaption>
      <div className="rounded-lg border border-line bg-subtle p-3" aria-hidden>
        <p className="flex items-center gap-2">
          <span className="flex size-7 items-center justify-center rounded-full bg-neutral text-meta font-semibold text-white">
            {business.slice(0, 1)}
          </span>
          <span>
            <span className="block font-semibold">{area(business)}</span>
            {payload.post_date && <span className="block text-meta text-muted">{showDate(payload.post_date)}</span>}
          </span>
        </p>
        <p className="mt-2 line-clamp-6 whitespace-pre-wrap">{payload.text || "No text yet"}</p>
        <span className="mt-2 inline-block font-semibold text-info">{payload.cta}</span>
      </div>
    </figure>
  );
}
