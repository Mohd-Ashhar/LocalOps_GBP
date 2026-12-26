"use client";

import type { ReactNode } from "react";

import { Count, type Tone } from "./badge";
import { Button } from "./button";

type Option = { key: string; label: string; count?: number; tone?: Tone };
type Props = { label: string; value: string; choices: Option[]; onChange: (key: string) => void };

/** Views of the same list. They filter it, so they are buttons and not links. */
export function Tabs({ label, value, choices, onChange }: Props) {
  return (
    <div role="group" aria-label={label} className="mb-4 flex gap-x-5 overflow-x-auto border-b border-line">
      {choices.map((choice) => (
        <button
          key={choice.key}
          type="button"
          aria-pressed={value === choice.key}
          onClick={() => onChange(choice.key)}
          className={`tap flex shrink-0 items-center gap-1.5 border-b-2 pt-1 pb-2 transition-colors ${
            value === choice.key ? "border-accent font-semibold text-ink" : "border-transparent text-muted hover:text-ink"
          }`}
        >
          {choice.label}
          {choice.count !== undefined && <Count of={choice.count} tone={choice.count ? choice.tone : "neutral"} />}
        </button>
      ))}
    </div>
  );
}

/** A few short choices of which one is on. */
export function SegmentedControl({ label, value, choices, onChange }: Props) {
  return (
    <div role="group" aria-label={label} className="flex max-w-full gap-0.5 overflow-x-auto rounded-md bg-subtle p-0.5">
      {choices.map((choice) => (
        <button
          key={choice.key}
          type="button"
          aria-pressed={value === choice.key}
          onClick={() => onChange(choice.key)}
          className={`tap h-7 shrink-0 rounded px-2.5 font-medium transition-colors ${
            value === choice.key ? "bg-surface text-ink shadow-[0_1px_2px_rgb(28_26_33/14%)]" : "text-muted hover:text-ink"
          }`}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}

/** Always says how many there are, so a long list never looks complete when it is not. */
export function Pagination({
  offset,
  size,
  total,
  noun,
  onChange,
}: {
  offset: number;
  size: number;
  total: number;
  noun: string;
  onChange: (offset: number) => void;
}) {
  const last = Math.min(offset + size, total);
  return (
    <div className="flex items-center justify-between gap-3 text-muted">
      <span>{total > size ? `${offset + 1} to ${last} of ${total} ${noun}` : `${total} ${noun}`}</span>
      {total > size && (
        <span className="flex gap-1.5">
          <Button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - size))}>
            Previous
          </Button>
          <Button disabled={last >= total} onClick={() => onChange(offset + size)}>
            Next
          </Button>
        </span>
      )}
    </div>
  );
}

export const FilterBar = ({ children }: { children: ReactNode }) => (
  <div className="mb-4 flex flex-wrap items-center gap-2">{children}</div>
);
