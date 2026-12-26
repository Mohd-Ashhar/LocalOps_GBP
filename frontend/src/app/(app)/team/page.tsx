import type { Metadata } from "next";

import { TeamPage } from "@/features/admin/team";

export const metadata: Metadata = { title: "Team and access" };

export default function Page() {
  return <TeamPage />;
}
