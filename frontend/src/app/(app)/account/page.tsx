import type { Metadata } from "next";

import { AccountPage } from "@/features/admin/account";

export const metadata: Metadata = { title: "Your account" };

export default function Page() {
  return <AccountPage />;
}
