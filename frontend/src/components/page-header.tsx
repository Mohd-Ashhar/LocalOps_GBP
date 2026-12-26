"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Icon } from "@/components/ui";
import { clientHref } from "@/lib/navigation";
import { useScope, useSession } from "@/lib/session";

/** Title, what the page is for, and whose data it shows. The scope is always there, so nobody has to guess it. */
export function PageHeader({
  title,
  about,
  scope = true,
  place,
  trail,
  children,
}: {
  title: string;
  about?: ReactNode;
  scope?: boolean;
  place?: string | null; // the name of the location, where the page is narrowed to one
  trail?: [label: string, href: string][]; // for pages that lie inside others, instead of the scope
  children?: ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        {trail ? <Trail of={trail} /> : scope && <ScopeLine place={place} />}
        <h1 className="text-title tracking-tight">{title}</h1>
        {about && <p className="mt-0.5 max-w-[75ch] text-muted">{about}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

const Trail = ({ of }: { of: [string, string][] }) => (
  <nav aria-label="Where this page is" className="mb-1 flex flex-wrap items-center gap-1 text-muted">
    {of.map(([label, href], index) => (
      <span key={href} className="flex items-center gap-1">
        {index > 0 && <Icon name="right" className="size-3" />}
        <Link href={href} className="underline-offset-3 hover:text-ink hover:underline">
          {label}
        </Link>
      </span>
    ))}
  </nav>
);

function ScopeLine({ place }: { place?: string | null }) {
  const { clientName, clients } = useSession();
  const { client } = useScope();
  return (
    <p className="mb-1 flex flex-wrap items-center gap-1 text-muted">
      <span className="sr-only">This page covers</span>
      {client ? (
        <Link href={clientHref(client)} className="font-medium text-ink underline-offset-3 hover:underline">
          {clientName(client)}
        </Link>
      ) : (
        <span>{clients.length === 1 ? clients[0]!.client_name : `All ${clients.length} clients`}</span>
      )}
      {place && (
        <>
          <Icon name="right" className="size-3" />
          <span className="font-medium text-ink">{place}</span>
        </>
      )}
    </p>
  );
}
