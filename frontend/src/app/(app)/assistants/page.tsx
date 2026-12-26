import type { Metadata } from "next";

import { AssistantsPage } from "@/features/assistants";

export const metadata: Metadata = { title: "AI assistants" };

export default function Page() {
  return <AssistantsPage />;
}
