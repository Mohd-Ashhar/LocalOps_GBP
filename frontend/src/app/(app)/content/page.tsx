import type { Metadata } from "next";

import { ContentPage } from "@/features/content";

export const metadata: Metadata = { title: "Content calendar" };

export default function Page() {
  return <ContentPage />;
}
