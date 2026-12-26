import type { IconName } from "@/components/ui";

import { query } from "./api";

export type Page = { href: string; label: string; icon: IconName; count?: "approvals" | "assistants" };
type Group = { label: string; admin?: boolean; pages: Page[] };

export const NAVIGATION: Group[] = [
  {
    label: "Workspace",
    pages: [
      { href: "/", label: "Overview", icon: "overview" },
      { href: "/clients", label: "Clients", icon: "clients" },
      { href: "/locations", label: "Locations", icon: "location" },
    ],
  },
  {
    label: "Manage",
    pages: [
      { href: "/approvals", label: "Approval queue", icon: "approvals", count: "approvals" },
      { href: "/reviews", label: "Reviews", icon: "review" },
      { href: "/listings", label: "Listing audits", icon: "listing" },
      { href: "/content", label: "Content calendar", icon: "calendar" },
      { href: "/runs", label: "Workflow runs", icon: "run" },
    ],
  },
  {
    label: "Insights",
    pages: [
      { href: "/performance", label: "Performance", icon: "performance" },
      { href: "/reports", label: "Reports", icon: "report" },
      { href: "/usage", label: "AI usage", icon: "usage" },
      { href: "/team-activity", label: "Team activity", icon: "people" },
    ],
  },
  {
    label: "Integrations",
    pages: [
      { href: "/google", label: "Google Business Profile", icon: "google" },
      { href: "/assistants", label: "AI assistants", icon: "assistant", count: "assistants" },
    ],
  },
  {
    label: "Administration",
    admin: true,
    pages: [
      { href: "/team", label: "Team & access", icon: "access" },
      { href: "/evaluation", label: "AI quality", icon: "quality" },
      { href: "/settings", label: "Settings", icon: "settings" },
    ],
  },
];

export const clientHref = (id: string, section = "") => `/clients/${encodeURIComponent(id)}${section ? `/${section}` : ""}`;
export const locationHref = (client: string, location: string) => clientHref(client, `locations/${encodeURIComponent(location)}`);

/** Where a menu item leads while one client is chosen. */
export const hrefFor = (page: Page, client: string | null) =>
  page.href === "/clients" && client ? clientHref(client) : `${page.href}${query({ client })}`;

export const isHere = (path: string, href: string) => (href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`));
