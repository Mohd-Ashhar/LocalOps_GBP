"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { CheckWarning, LaneBadge, StateBadge } from "@/components/status";
import { Badge, Banner, Button, ConfirmDialog, ErrorState } from "@/components/ui";
import { api, type ItemSummary, type Schemas } from "@/lib/api";
import { count, showWeekday, TYPES } from "@/lib/format";
import { refreshWork } from "@/lib/queries";
import { useSession } from "@/lib/session";

import { reasonsAlone } from "./views";

/** The list on the left, and approving many simple items at once. */
export function Queue({
  items,
  total,
  selected,
  showClient,
  waiting,
  onOpen,
  children,
}: {
  items: ItemSummary[];
  total: number;
  selected: string | null;
  showClient: boolean;
  waiting: boolean; // the list of open items, where it is worth saying why some cannot be approved together
  onOpen: (id: string) => void;
  children: ReactNode; // how many there are, and the way to the next page
}) {
  const me = useSession();
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const canApprove = me.role !== "viewer";
  const simple = items.filter((item) => item.bulk_ok);
  const chosen = simple.filter((item) => ticked.has(item.id));
  const tick = (id: string, on: boolean) =>
    setTicked((old) => {
      const next = new Set(old);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  return (
    <section
      aria-label="Queue"
      className="flex flex-col overflow-hidden rounded-lg border border-line bg-surface xl:max-h-[calc(100dvh-2rem)]"
    >
      {canApprove && (simple.length > 0 || waiting) && (
        <Together
          simple={simple}
          chosen={chosen}
          rest={waiting ? items.filter((item) => !item.bulk_ok) : []}
          partial={total > items.length}
          onAll={(on) => setTicked(new Set(on ? simple.map((item) => item.id) : []))}
          onDone={() => setTicked(new Set())}
        />
      )}
      <ul className="relative min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {items.map((item) => (
          <Row
            key={item.id}
            item={item}
            open={item.id === selected}
            ticked={ticked.has(item.id)}
            canTick={canApprove}
            client={showClient ? me.clientName(item.client_id) : null}
            onOpen={() => onOpen(item.id)}
            onTick={(on) => tick(item.id, on)}
          />
        ))}
      </ul>
      <div className="border-t border-line px-3 py-2">{children}</div>
    </section>
  );
}

function Together({
  simple,
  chosen,
  rest,
  partial,
  onAll,
  onDone,
}: {
  simple: ItemSummary[];
  chosen: ItemSummary[];
  rest: ItemSummary[];
  partial: boolean;
  onAll: (on: boolean) => void;
  onDone: () => void;
}) {
  const queries = useQueryClient();
  const { clientName } = useSession();
  const [asking, setAsking] = useState(false);
  const bulk = useMutation({
    mutationFn: (list: ItemSummary[]) =>
      api.post<Schemas["BulkResult"][]>("/work-items/bulk-approve", {
        items: list.map((item) => ({ id: item.id, version_no: item.current_version })),
      }),
    onSuccess: () => {
      onDone();
      refreshWork(queries);
      void queries.invalidateQueries({ queryKey: ["work-item"] });
    },
    onSettled: () => setAsking(false),
  });
  const refused = bulk.data?.filter((result) => !result.approved) ?? [];
  const done = (bulk.data?.length ?? 0) - refused.length;
  const clients = [...new Set(chosen.map((item) => item.client_id))];
  const kinds = Object.entries(TYPES)
    .map(([type, name]) => [name, chosen.filter((item) => item.type === type).length] as const)
    .filter(([, number]) => number);

  return (
    <div className="grid gap-2 border-b border-line bg-page px-3 py-2">
      {simple.length > 0 && (
        <div className="flex min-h-8 items-center justify-between gap-2">
          <label className="flex items-center gap-2.5">
            <input
              type="checkbox"
              checked={chosen.length === simple.length}
              ref={(box) => {
                if (box) box.indeterminate = chosen.length > 0 && chosen.length < simple.length;
              }}
              onChange={(event) => onAll(event.target.checked)}
            />
            Select the {simple.length} that passed every check
          </label>
          {chosen.length > 0 && (
            <Button look="primary" busy={bulk.isPending} onClick={() => setAsking(true)}>
              Approve {chosen.length}
            </Button>
          )}
        </div>
      )}
      {rest.length > 0 && (
        <details className="fold text-muted">
          <summary className="font-normal!">
            {simple.length ? `Why not the other ${rest.length === 1 ? "one" : rest.length}?` : "Why can none be approved together?"}
            {partial && " (on this page)"}
          </summary>
          <ul className="mt-1.5 grid gap-1 pl-3.5">
            {reasonsAlone(rest).map(([reason, number]) => (
              <li key={reason}>
                {number}: {reason}
              </li>
            ))}
          </ul>
        </details>
      )}
      {bulk.error && <ErrorState error={bulk.error} />}
      {bulk.data && (
        <Banner role="status" tone={refused.length ? "warning" : "success"} title={`Approved ${done}. Nothing has been sent yet.`}>
          {refused.length > 0 && (
            <>
              {count(refused.length, "item")} could not be approved: {[...new Set(refused.map((one) => one.message))].join(". ")}.
            </>
          )}
        </Banner>
      )}
      <ConfirmDialog
        open={asking}
        title={`Approve ${count(chosen.length, "item")} together?`}
        confirm={`Approve ${chosen.length}`}
        busy={bulk.isPending}
        onCancel={() => setAsking(false)}
        onConfirm={() => bulk.mutate(chosen)}
      >
        <p>
          {kinds.map(([name, number]) => `${name}: ${number}`).join(", ")}. For {clients.map(clientName).join(", ")}.
        </p>
        <p className="mt-2 text-muted">
          You have not opened each one. All of them passed every check, and nothing is sent to Google until somebody publishes it.
        </p>
      </ConfirmDialog>
    </div>
  );
}

function Row({
  item,
  open,
  ticked,
  canTick,
  client,
  onOpen,
  onTick,
}: {
  item: ItemSummary;
  open: boolean;
  ticked: boolean;
  canTick: boolean;
  client: string | null;
  onOpen: () => void;
  onTick: (on: boolean) => void;
}) {
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    // Only inside the list: the page itself stays where it is.
    const list = row.current?.parentElement;
    if (!open || !row.current || !list) return;
    const { offsetTop, offsetHeight } = row.current;
    if (offsetTop < list.scrollTop) list.scrollTop = offsetTop;
    else if (offsetTop + offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = offsetTop + offsetHeight - list.clientHeight;
  }, [open]);
  const said = item.status === "ESCALATED" && item.lane === "escalate_now"; // the lane says it already
  return (
    <li
      ref={row}
      className={`flex gap-2.5 px-3 py-2.5 transition-colors ${open ? "bg-accent-soft shadow-[inset_2px_0_0_var(--color-accent)]" : "hover:bg-page"}`}
    >
      {canTick && (
        <span className="w-4 shrink-0 pt-0.5">
          {item.bulk_ok && (
            <input
              type="checkbox"
              aria-label={`Select ${item.title}`}
              checked={ticked}
              onChange={(event) => onTick(event.target.checked)}
            />
          )}
        </span>
      )}
      <button type="button" onClick={onOpen} aria-current={open || undefined} className="min-w-0 flex-1 text-left">
        <span className="block font-semibold">{item.title}</span>
        <span className="block truncate text-meta text-muted">
          {TYPES[item.type]}
          {client && `, ${client}`}
        </span>
        <span className="mt-1 line-clamp-2">{item.preview || "No draft yet"}</span>
        <span className="mt-1.5 flex flex-wrap gap-1.5">
          <LaneBadge lane={item.lane} />
          {item.status !== "PENDING_REVIEW" && !said && <StateBadge of={item} />}
          <CheckWarning of={item} />
          {item.due && <Badge icon="calendar">{showWeekday(item.due)}</Badge>}
        </span>
      </button>
    </li>
  );
}
