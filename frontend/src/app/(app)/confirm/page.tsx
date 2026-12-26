import type { Metadata } from "next";

import { ConfirmPage } from "@/features/assistants/confirm";

export const metadata: Metadata = { title: "Confirm a request" };

export default function Page() {
  return <ConfirmPage />;
}
