import type { Metadata } from "next";

import { GooglePage } from "@/features/google";

export const metadata: Metadata = { title: "Google Business Profile" };

export default function Page() {
  return <GooglePage />;
}
