import { Fragment, type ReactNode } from "react";

/** Finds each phrase in the text, ignoring case and spacing, and joins overlapping ranges. */
export function findRanges(text: string, phrases: string[]): [number, number][] {
  const found: [number, number][] = [];
  for (const phrase of phrases) {
    const words = phrase.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const pattern = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
    const match = new RegExp(pattern, "i").exec(text);
    if (match) found.push([match.index, match.index + match[0].length]);
  }
  found.sort((a, b) => a[0] - b[0]);
  const joined: [number, number][] = [];
  for (const [start, end] of found) {
    const last = joined.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else joined.push([start, end]);
  }
  return joined;
}

export function Highlighted({ text, phrases }: { text: string; phrases: string[] }) {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const [start, end] of findRanges(text, phrases)) {
    parts.push(<Fragment key={at}>{text.slice(at, start)}</Fragment>);
    parts.push(
      <mark key={`m${start}`} className="marked">
        {text.slice(start, end)}
      </mark>,
    );
    at = end;
  }
  return (
    <>
      {parts}
      {text.slice(at)}
    </>
  );
}

export const Stars = ({ rating }: { rating: number }) => (
  <span role="img" aria-label={`${rating} out of 5 stars`} className="tracking-wider whitespace-nowrap">
    <span className="text-ink">{"★".repeat(rating)}</span>
    <span className="text-line">{"★".repeat(5 - rating)}</span>
  </span>
);

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="mt-4 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1.5">
      {rows.map(([name, value]) => (
        <Fragment key={name}>
          <dt className="text-muted">{name}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
