"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { CheckWarning, RunBadge } from "@/components/status";
import { Badge, Banner, ButtonLink, EmptyState, ErrorState, Icon, Section, Skeleton, type IconName } from "@/components/ui";
import { query, type ItemSummary, type Schemas } from "@/lib/api";
import { count, TYPES } from "@/lib/format";
import { useConfirmations, useGoogleStates, useWorkItems } from "@/lib/queries";
import { useSession } from "@/lib/session";

type Task = {
  key: string;
  tone: "danger" | "warning" | "neutral";
  icon: IconName;
  title: string;
  why: ReactNode;
  action: string;
  href: string;
  details?: ReactNode;
};

const SHOWN = 3;
const UNFINISHED = ["failed", "partial"];

/** Everything that waits for a person, the most serious first. Each group is asked for on its own, so a long one never
 *  hides another. */
export function Attention({ client, rows }: { client: string | null; rows?: Schemas["ClientOverview"][] }) {
  const { role, clientName } = useSession();
  const about = { client_id: client };
  const escalated = useWorkItems({ ...about, status: ["ESCALATED"], limit: SHOWN });
  const unsent = useWorkItems({ ...about, status: ["PUBLISH_FAILED"], limit: SHOWN });
  const serious = useWorkItems({ ...about, type: ["listing_fix"], lane: "high", limit: SHOWN });
  const asked = useWorkItems({ ...about, status: ["CLARIFICATION"], limit: 1 });
  const fixing = useWorkItems({ ...about, status: ["PENDING_REVIEW"], has_problems: true, limit: 1 });
  const posts = useWorkItems({ ...about, type: ["post", "hours_post"], status: ["PENDING_REVIEW"], has_problems: false, limit: 1 });
  const replies = useWorkItems({ ...about, type: ["review_reply"], status: ["PENDING_REVIEW"], has_problems: false, limit: 1 });
  const approved = useWorkItems({ ...about, status: ["APPROVED"], limit: 1 });
  const requests = useConfirmations();
  const google = useGoogleStates(client);

  const lists = [escalated, unsent, serious, asked, fixing, posts, replies, approved];
  const failed = lists.find((list) => list.error);
  const loading = !rows || lists.some((list) => list.isPending && !list.error);
  const queue = (more: Record<string, string>) => `/approvals${query({ client, ...more })}`;
  const total = (list: typeof escalated) => list.data?.total ?? 0;
  const top = (list: typeof escalated, view: Record<string, string>) => (
    <Items items={list.data?.items ?? []} total={total(list)} href={(id) => queue({ ...view, item: id })} named={!client} />
  );
  const mine = requests.data?.length ?? 0;
  const unfinished = rows?.filter((row) => row.last_run && UNFINISHED.includes(row.last_run.status)) ?? [];
  const broken = google.filter((one) => one.data?.state === "needs_reconnect");
  const unmapped = google
    .map((one) => ({ id: one.client_id, number: one.data?.locations.filter((place) => place.mapping === "proposed" && !place.gone_at).length ?? 0 }))
    .filter((one) => one.number);

  const tasks: (Task | false)[] = [
    total(escalated) > 0 && {
      key: "escalated",
      tone: "danger",
      icon: "escalate",
      title: count(total(escalated), "escalated item"),
      why: role === "admin" ? "Only an admin can clear these. Do not reply before that." : "An admin has to clear these. Do not reply before that.",
      action: "Open the escalated items",
      href: queue({ view: "escalated" }),
      details: top(escalated, { view: "escalated" }),
    },
    total(unsent) > 0 && {
      key: "unsent",
      tone: "danger",
      icon: "alert",
      title: `${count(total(unsent), "item")} not published`,
      why: "Google did not take them, or it is unclear whether it did.",
      action: "See what went wrong",
      href: queue({ view: "publishing" }),
      details: top(unsent, { view: "publishing" }),
    },
    ...broken.map(
      ({ client_id, data }): Task => ({
        key: `broken-${client_id}`,
        tone: "danger",
        icon: "google",
        title: `${clientName(client_id)} is disconnected from Google`,
        why: data?.problem ?? "The permission ended. Nothing can be read or published until an admin connects it again.",
        action: "Open the connection",
        href: `/google${query({ client: client_id })}`,
      }),
    ),
    total(serious) > 0 && {
      key: "serious",
      tone: "danger",
      icon: "listing",
      title: count(total(serious), "serious listing fault"),
      why: "Customers are misled, or cannot find the business.",
      action: "Open the serious faults",
      href: queue({ type: "fixes", lane: "high" }),
      details: top(serious, { type: "fixes", lane: "high" }),
    },
    unfinished.length > 0 && {
      key: "runs",
      tone: "warning",
      icon: "run",
      title: `${count(unfinished.length, "run")} did not finish`,
      why: "Some checks are missing. Resuming does only the failed steps again.",
      action: "Open the runs",
      href: `/runs${query({ client })}`,
      details: (
        <ul className="mt-2 grid gap-1.5">
          {unfinished.map(({ client_id, client_name, last_run }) => (
            <li key={client_id} className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Link href={`/runs${query({ client: client_id, run: last_run!.id })}`} className="link">
                {client_name}
              </Link>
              <RunBadge status={last_run!.status} />
              {last_run!.error && <span className="text-muted">{last_run!.error}</span>}
            </li>
          ))}
        </ul>
      ),
    },
    mine > 0 && {
      key: "assistant",
      tone: "warning",
      icon: "assistant",
      title: `Your AI assistant asks you to confirm ${count(mine, "decision")}`,
      why: "It can only ask. Nothing happens before you confirm.",
      action: `Look at ${mine === 1 ? "it" : "them"}`,
      href: "/confirm",
    },
    ...unmapped.map(
      ({ id, number }): Task => ({
        key: `unmapped-${id}`,
        tone: "warning",
        icon: "location",
        title: `${count(number, "Google profile")} of ${clientName(id)} not matched`,
        why: "An admin has to say which location each one belongs to.",
        action: "Match the profiles",
        href: `/google${query({ client: id })}`,
      }),
    ),
    total(asked) > 0 && {
      key: "asked",
      tone: "warning",
      icon: "question",
      title: count(total(asked), "open question"),
      why: "These cannot be approved until somebody answers.",
      action: "Answer them",
      href: queue({ view: "questions" }),
    },
    total(fixing) > 0 && {
      key: "fixing",
      tone: "warning",
      icon: "edit",
      title: `${count(total(fixing), "text")} to fix or check`,
      why: "A check found a problem, or could not run. They cannot be approved like this.",
      action: "Fix the texts",
      href: queue({ view: "fixing" }),
    },
    total(replies) > 0 && {
      key: "replies",
      tone: "neutral",
      icon: "review",
      title: `${total(replies) === 1 ? "1 reply" : `${total(replies)} replies`} ready to approve`,
      why: "They passed every check. Standard ones can be approved together.",
      action: "Review the replies",
      href: queue({ type: "replies" }),
    },
    total(posts) > 0 && {
      key: "posts",
      tone: "neutral",
      icon: "calendar",
      title: `${count(total(posts), "post")} ready to approve`,
      why: "They passed every check and wait for a person.",
      action: "Review the posts",
      href: queue({ type: "posts" }),
    },
    total(approved) > 0 && {
      key: "approved",
      tone: "neutral",
      icon: "send",
      title: `${count(total(approved), "approved item")} not published yet`,
      why: "Approval alone sends nothing. Publishing is a step of its own.",
      action: "Open the approved items",
      href: queue({ view: "approved" }),
    },
  ];
  const shown = tasks.filter((task): task is Task => Boolean(task));
  const unread = google.filter((one) => one.error);

  return (
    <Section title="Needs attention">
      {failed?.error && <ErrorState error={failed.error} retry={() => lists.forEach((list) => void list.refetch())} />}
      {unread.length > 0 && (
        <Banner tone="warning" className="mb-3">
          The Google connection of {unread.map((one) => clientName(one.client_id)).join(", ")} could not be read, so problems with it may be
          missing here.
        </Banner>
      )}
      {loading && shown.length === 0 && !failed && <Skeleton rows={4} />}
      {!loading && !failed && shown.length === 0 && (
        <EmptyState title="Nothing needs you right now" icon="check">
          Escalated reviews, serious listing faults, failed runs and texts to approve appear here.
        </EmptyState>
      )}
      {shown.length > 0 && (
        <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface">
          {shown.map((task) => (
            <Row key={task.key} task={task} />
          ))}
        </ul>
      )}
    </Section>
  );
}

const TONES = { danger: "bg-danger-soft text-danger", warning: "bg-warning-soft text-warning", neutral: "bg-neutral-soft text-neutral" };

function Row({ task }: { task: Task }) {
  return (
    <li className="flex gap-3 px-4 py-3">
      <span className={`mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md ${TONES[task.tone]}`}>
        <Icon name={task.icon} />
      </span>
      <div className="min-w-0 flex-1 sm:flex sm:flex-wrap sm:items-start sm:justify-between sm:gap-x-6">
        <div className="min-w-0 sm:flex-1">
          <h3>{task.title}</h3>
          <p className="text-muted">{task.why}</p>
        </div>
        <ButtonLink href={task.href} className="mt-2 sm:mt-0.5">
          {task.action}
        </ButtonLink>
        {task.details && <div className="w-full">{task.details}</div>}
      </div>
    </li>
  );
}

/** The first few of a serious group, by name, because each of them is worth opening. */
function Items({ items, total, href, named }: { items: ItemSummary[]; total: number; href: (id: string) => string; named: boolean }) {
  const { clientName } = useSession();
  return (
    <ul className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-1">
      {items.map((item) => (
        <li key={item.id}>
          <Link href={href(item.id)} className="group -mx-2 flex flex-wrap items-center gap-x-2.5 rounded-md px-2 py-1 hover:bg-subtle">
            <span className="font-medium text-accent underline decoration-accent/35 underline-offset-3 group-hover:decoration-accent">
              {item.title}
            </span>
            {named && <Badge>{clientName(item.client_id)}</Badge>}
            <CheckWarning of={item} />
            <span className="w-full truncate text-muted">
              {TYPES[item.type]}: {item.preview || "no draft yet"}
            </span>
          </Link>
        </li>
      ))}
      {total > items.length && <li className="text-muted">And {total - items.length} more.</li>}
    </ul>
  );
}
