import type { Metadata } from "next";

import { RunsPage } from "@/features/runs";

export const metadata: Metadata = { title: "Workflow runs" };

export default function Page() {
  return <RunsPage />;
}
