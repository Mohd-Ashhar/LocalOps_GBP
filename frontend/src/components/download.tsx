import type { ReactNode } from "react";

import { Icon } from "@/components/ui";
import { query } from "@/lib/api";

export function Download({ file, client, children }: { file: string; client?: string | null; children: ReactNode }) {
  return (
    <a
      href={`/api/v1/exports/${file}${query({ client_id: client })}`}
      download={file}
      className="tap inline-flex h-8 items-center gap-1.5 rounded-md border border-control/50 bg-surface px-3 font-medium whitespace-nowrap transition-colors hover:border-control hover:bg-subtle"
    >
      <Icon name="download" />
      {children}
    </a>
  );
}
