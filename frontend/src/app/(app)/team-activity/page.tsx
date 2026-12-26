import type { Metadata } from "next";

import { TeamActivityPage } from "@/features/insights/team-activity";

export const metadata: Metadata = { title: "Team activity" };

export default function Page() {
  return <TeamActivityPage />;
}
