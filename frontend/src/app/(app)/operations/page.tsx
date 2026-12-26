import { redirect } from "next/navigation";

/** The old address of the runs. Links to it may still be in someone's notes. */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string>> }) {
  const search = new URLSearchParams(await searchParams);
  redirect(`/runs${search.size ? `?${search}` : ""}`);
}
