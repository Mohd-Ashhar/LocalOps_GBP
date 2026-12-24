import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "LocalOps", template: "%s | LocalOps" },
  description: "Listing audits, review replies and post plans for Passionfruit's clients",
  robots: { index: false },
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Pages are rendered per request, because the security policy in proxy.ts allows scripts for one request only.
  await connection();
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
