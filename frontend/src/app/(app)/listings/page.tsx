import type { Metadata } from "next";

import { ListingsPage } from "@/features/listings";

export const metadata: Metadata = { title: "Listing audits" };

export default function Page() {
  return <ListingsPage />;
}
