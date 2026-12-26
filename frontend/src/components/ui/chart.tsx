"use client";

import { useState } from "react";

export type Bar = { key: string; label: string; value: number; detail?: string };

/** One measure over time, one colour. Pointing at a day shows its value. The same numbers have to stand in a table too. */
export function BarChart({ bars, show, summary }: { bars: Bar[]; show: (value: number) => string; summary: string }) {
  const [at, setAt] = useState<number | null>(null);
  const top = Math.max(...bars.map((bar) => bar.value), 0);
  const pointed = at === null ? null : bars[at];
  const ends = [0, Math.floor((bars.length - 1) / 2), bars.length - 1];
  return (
    <figure role="img" aria-label={summary} className="flex gap-3">
      <div aria-hidden className="flex h-36 flex-col justify-between text-right text-meta text-muted tabular-nums">
        <span className="-translate-y-1/2">{show(top)}</span>
        <span>{show(top / 2)}</span>
        <span className="translate-y-1/2">{show(0)}</span>
      </div>
      <div aria-hidden className="min-w-0 flex-1">
        <div className="relative h-36" onPointerLeave={() => setAt(null)}>
          <span className="absolute inset-x-0 top-0 border-t border-line" />
          <span className="absolute inset-x-0 top-1/2 border-t border-line" />
          <span className="absolute inset-x-0 bottom-0 border-t border-control/60" />
          <div className="absolute inset-0 flex">
            {bars.map((bar, index) => (
              <span
                key={bar.key}
                onPointerEnter={() => setAt(index)}
                onPointerDown={() => setAt(index)}
                className={`flex h-full min-w-0 flex-1 items-end justify-center px-px ${index === at ? "bg-line/60" : ""}`}
              >
                <span
                  className={`w-full max-w-5 rounded-t ${index === at ? "bg-accent-deep" : "bg-accent"} ${bar.value ? "min-h-0.5" : ""}`}
                  style={{ height: `${top ? (100 * bar.value) / top : 0}%` }}
                />
              </span>
            ))}
          </div>
          {pointed && at !== null && (
            <div
              className="pointer-events-none absolute bottom-full z-10 mb-1 rounded-md bg-ink px-2.5 py-1.5 text-meta whitespace-nowrap text-white shadow-float"
              style={at < bars.length / 2 ? { left: `${(100 * at) / bars.length}%` } : { right: `${100 - (100 * (at + 1)) / bars.length}%` }}
            >
              <strong className="block text-base">{show(pointed.value)}</strong>
              {pointed.label}
              {pointed.detail && `, ${pointed.detail}`}
            </div>
          )}
        </div>
        <div className="mt-1.5 flex justify-between text-meta text-muted">
          {ends.map((index, place) => (
            <span key={place}>{bars[index]?.label}</span>
          ))}
        </div>
      </div>
    </figure>
  );
}
