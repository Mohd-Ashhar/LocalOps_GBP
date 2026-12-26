"use client";

import { SegmentedControl } from "@/components/ui";
import { useFilters } from "@/lib/session";

const PERIODS = [7, 30, 90];

/** How many days back a page counts. It lives in the address, and stays when the client changes. */
export function usePeriod(): number {
  const days = Number(useFilters().get("days"));
  return PERIODS.includes(days) ? days : 30;
}

export function PeriodPicker() {
  const { set } = useFilters();
  return (
    <SegmentedControl
      label="Period"
      value={String(usePeriod())}
      choices={PERIODS.map((days) => ({ key: String(days), label: `${days} days` }))}
      onChange={(days) => set({ days: days === "30" ? null : days })}
    />
  );
}
