import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { ClientPage } from "@/features/clients/page";
import { SECTIONS } from "@/features/clients/tabs";

type Props = { params: Promise<{ section: string }> };
const find = async ({ params }: Props) => {
  const { section } = await params;
  return SECTIONS.find((one) => one.key === section && one.key);
};

export async function generateMetadata(props: Props): Promise<Metadata> {
  return { title: `Client: ${(await find(props))?.label.toLowerCase() ?? "not found"}` };
}

export default async function Page(props: Props) {
  const section = await find(props);
  if (!section) notFound();
  return <ClientPage section={section.key} />;
}
