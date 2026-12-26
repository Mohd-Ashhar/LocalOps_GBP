import type { ReactNode } from "react";

export function Section({
  title,
  about,
  aside,
  children,
}: {
  title: string;
  about?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="mt-8 first:mt-0" aria-label={title}>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-1">
        <div>
          <h2 className="text-section">{title}</h2>
          {about && <p className="max-w-[75ch] text-muted">{about}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** Wide tables scroll inside their own box, so the page never scrolls sideways. */
export const TableBox = ({ children }: { children: ReactNode }) => (
  <div className="relative overflow-x-auto rounded-lg border border-line bg-surface">{children}</div>
);

export function Meter({ value, label }: { value: number; label: string }) {
  return (
    <span role="img" aria-label={label} className="block h-1.5 w-full rounded-full bg-line">
      <span className="block h-full rounded-full bg-accent" style={{ width: `${value}%` }} />
    </span>
  );
}

/** A few figures with their names, for the top of a section. */
export const Figures = ({ of }: { of: [string, string][] }) => (
  <dl className="panel mb-6 grid gap-x-10 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
    {of.map(([name, value]) => (
      <div key={name}>
        <dt className="text-meta text-muted">{name}</dt>
        <dd className="font-semibold">{value}</dd>
      </div>
    ))}
  </dl>
);
