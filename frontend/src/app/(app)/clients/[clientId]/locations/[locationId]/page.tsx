import type { Metadata } from "next";

import { LocationPage } from "@/features/locations/page";

export const metadata: Metadata = { title: "Location" };

export default function Page() {
  return <LocationPage />;
}
