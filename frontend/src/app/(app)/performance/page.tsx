import type { Metadata } from "next";

import { PerformancePage } from "@/features/insights/performance";

export const metadata: Metadata = { title: "Performance" };

export default function Page() {
  return <PerformancePage />;
}
