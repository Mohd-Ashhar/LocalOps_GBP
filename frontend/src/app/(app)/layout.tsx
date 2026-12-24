import { Suspense, type ReactNode } from "react";

import { Shell } from "@/components/shell";
import { SessionProvider } from "@/lib/session";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <Suspense>
        <Shell>{children}</Shell>
      </Suspense>
    </SessionProvider>
  );
}
