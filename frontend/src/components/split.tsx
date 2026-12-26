"use client";

import { useCallback, useEffect, useRef, type ReactNode } from "react";

/** Moves through a list with J and K, and closes with Escape. The place of an item that left the list is remembered,
 *  so "next" carries on from there. */
export function useSteps(ids: string[], selected: string | null, select: (id: string | null) => void) {
  const place = useRef(0);
  const index = selected ? ids.indexOf(selected) : -1;
  useEffect(() => {
    if (index >= 0) place.current = index;
  }, [index]);
  const move = useCallback(
    (step: number) => {
      const wanted = index >= 0 ? index + step : place.current + Math.min(step, 0);
      const next = ids[Math.min(ids.length - 1, Math.max(0, wanted))];
      if (next) select(next);
    },
    [ids, index, select],
  );
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && event.target.closest("input, textarea, select, dialog");
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "j") move(1);
      if (event.key === "k") move(-1);
      if (event.key === "Escape" && selected) {
        select(null);
        // Back to where the reader was in the list. On a small screen it has to appear first.
        requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-row="${CSS.escape(selected)}"]`)?.focus());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [move, select, selected]);
  return move;
}

/** A list with the chosen item next to it. On a small screen only one of the two shows. */
export function Split({ selected, list, detail, empty }: { selected: string | null; list: ReactNode; detail: ReactNode; empty: ReactNode }) {
  const right = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The next item starts at its top, however far the one before was scrolled.
    const top = right.current?.getBoundingClientRect().top ?? 0;
    if (selected && (top < 0 || top > window.innerHeight / 2)) right.current?.scrollIntoView({ block: "start" });
  }, [selected]);
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[23rem_minmax(0,1fr)]">
      <div className={`xl:sticky xl:top-4 ${selected ? "hidden xl:block" : ""}`}>{list}</div>
      <div ref={right} className="min-w-0 scroll-mt-14 lg:scroll-mt-4">
        {selected ? detail : <div className="hidden xl:block">{empty}</div>}
      </div>
    </div>
  );
}

/** The frame of the list: something above it, rows that scroll, and how many there are. */
export function ListPanel({ label, top, bottom, children }: { label: string; top?: ReactNode; bottom?: ReactNode; children: ReactNode }) {
  return (
    <section
      aria-label={label}
      className="flex flex-col overflow-hidden rounded-lg border border-line bg-surface xl:max-h-[calc(100dvh-2rem)]"
    >
      {top}
      <ul aria-label={label} className="relative min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {children}
      </ul>
      {bottom && <div className="border-t border-line px-3 py-2">{bottom}</div>}
    </section>
  );
}

/** One row. The chosen one stays in view inside the list, and the page itself does not move. */
export function ListRow({ id, open, onOpen, before, children }: { id: string; open: boolean; onOpen: () => void; before?: ReactNode; children: ReactNode }) {
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    const list = row.current?.parentElement;
    if (!open || !row.current || !list) return;
    const { offsetTop, offsetHeight } = row.current;
    if (offsetTop < list.scrollTop) list.scrollTop = offsetTop;
    else if (offsetTop + offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = offsetTop + offsetHeight - list.clientHeight;
  }, [open]);
  return (
    <li
      ref={row}
      className={`flex gap-2.5 px-3 py-2.5 transition-colors ${open ? "bg-accent-soft shadow-[inset_2px_0_0_var(--color-accent)]" : "hover:bg-page"}`}
    >
      {before}
      <button type="button" data-row={id} onClick={onOpen} aria-current={open || undefined} className="min-w-0 flex-1 text-left">
        {children}
      </button>
    </li>
  );
}

export const Key = ({ children }: { children: string }) => (
  <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-sans text-meta font-medium text-ink">{children}</kbd>
);

export const KeyHint = () => (
  <p>
    Press <Key>J</Key> for the next one and <Key>K</Key> for the one before.
  </p>
);
