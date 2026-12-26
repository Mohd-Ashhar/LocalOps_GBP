import type { Metadata } from "next";

import { EvaluationPage } from "@/features/admin/evaluation";

export const metadata: Metadata = { title: "AI quality" };

export default function Page() {
  return <EvaluationPage />;
}
