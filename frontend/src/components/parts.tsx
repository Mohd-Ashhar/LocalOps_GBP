import type { ReactNode } from "react";

import { query } from "@/lib/api";

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-8" aria-label={title}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="text-xl font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** Wide tables scroll inside their own box, so the page never scrolls sideways. */
export const TableBox = ({ children }: { children: ReactNode }) => (
  <div className="panel overflow-x-auto">{children}</div>
);

export function Meter({ value, label }: { value: number; label: string }) {
  return (
    <span role="img" aria-label={label} className="block h-1.5 w-full rounded-full bg-line">
      <span className="block h-full rounded-full bg-rind" style={{ width: `${value}%` }} />
    </span>
  );
}

export function Download({ file, client, children }: { file: string; client?: string | null; children: ReactNode }) {
  return (
    <a
      href={`/api/v1/exports/${file}${query({ client_id: client })}`}
      download={file}
      className="text-rind underline underline-offset-3 hover:text-rind-deep"
    >
      {children}
    </a>
  );
}

/** Tabs that filter the list below them. */
export function Tabs({
  label,
  value,
  choices,
  onChange,
}: {
  label: string;
  value: string;
  choices: { key: string; label: string }[];
  onChange: (key: string) => void;
}) {
  return (
    <div role="group" aria-label={label} className="mb-4 flex flex-wrap gap-x-5 gap-y-1 border-b border-line">
      {choices.map((choice) => (
        <button
          key={choice.key}
          type="button"
          aria-pressed={value === choice.key}
          onClick={() => onChange(choice.key)}
          className={`-mb-px border-b-3 pb-2 ${
            value === choice.key ? "border-rind font-semibold" : "border-transparent text-quiet hover:text-ink"
          }`}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}

/** A few figures with their names, for the top of a section. */
export const Figures = ({ of }: { of: [string, string][] }) => (
  <dl className="panel mb-6 grid gap-x-10 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
    {of.map(([name, value]) => (
      <div key={name}>
        <dt className="text-quiet">{name}</dt>
        <dd className="font-semibold">{value}</dd>
      </div>
    ))}
  </dl>
);
