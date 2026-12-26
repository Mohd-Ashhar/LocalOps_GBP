import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { ClientsPage } from "@/features/clients";

export const metadata: Metadata = { title: "Clients" };

/** The API sends people here when they come back from signing in at Google, with the outcome in the address. */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string>> }) {
  const search = await searchParams;
  if (search.google) redirect(`/google?${new URLSearchParams(search)}`);
  return <ClientsPage />;
}
