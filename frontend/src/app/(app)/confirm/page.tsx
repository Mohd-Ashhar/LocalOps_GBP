"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";

import { Evidence } from "@/components/evidence";
import { Facts } from "@/components/facts";
import { Button, Empty, Failed, LaneTag, Loading, PageHead, Tag } from "@/components/ui";
import { api, type ItemDetail, type Schemas } from "@/lib/api";
import { showDate, showTime, STATUSES, TYPES } from "@/lib/format";
import { useFilters } from "@/lib/session";

type Request = Schemas["ConfirmationOut"];
type Payload = Record<string, string>;

const VERBS = { approve: "Approve", reject: "Reject", publish: "Publish" };
const CLOSED: Record<string, string> = {
  confirmed: "You confirmed this.",
  declined: "You declined this, so nothing was changed.",
  expired: "This request is older than 30 minutes, so it no longer counts. Ask the assistant again, or open the item.",
  outdated: "The text has changed since the assistant asked. Open the item to see the latest version.",
};

/** An AI assistant can only ask. The person it works for sees the exact text here and decides. */
export default function ConfirmPage() {
  const id = useFilters().get("request");
  return id ? <OneRequest key={id} id={id} /> : <Waiting />;
}

function Waiting() {
  const { data, error, refetch } = useQuery({
    queryKey: ["confirmations"],
    queryFn: () => api.get<Request[]>("/confirmations"),
    refetchInterval: 15_000,
  });
  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading />;
  return (
    <>
      <PageHead title="Requests from your AI assistants" />
      {data.length === 0 ? (
        <Empty title="Nothing to confirm">When an assistant asks you to approve, reject or publish something, it appears here.</Empty>
      ) : (
        <ul className="grid gap-px overflow-hidden rounded-md bg-line">
          {data.map((request) => (
            <li key={request.id} className="bg-white">
              <Link href={`/confirm?request=${request.id}`} className="block px-5 py-4 hover:bg-rind-soft">
                <span className="font-semibold">
                  {VERBS[request.action]}: {request.title}
                </span>
                <span className="block text-quiet">
                  {request.asked_by} asked on {showTime(request.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function OneRequest({ id }: { id: string }) {
  const queries = useQueryClient();
  const request = useQuery({ queryKey: ["confirmation", id], queryFn: () => api.get<Request>(`/confirmations/${id}`) });
  const about = request.data?.work_item_id;
  const item = useQuery({
    queryKey: ["work-item", about],
    queryFn: () => api.get<ItemDetail>(`/work-items/${about}`),
    enabled: Boolean(about),
  });
  const decide = useMutation({
    mutationFn: ({ answer, note }: { answer: "confirm" | "decline"; note?: string }) =>
      api.post<Request>(`/confirmations/${id}/${answer}`, answer === "confirm" ? { note: note || null } : {}),
    onSettled: () => queries.invalidateQueries(), // the item, the queue and the counts may all have changed
  });
  const error = request.error ?? item.error;
  if (error) return <Failed error={error} />;
  if (!request.data || !item.data) return <Loading />;

  const { action, state, version_no, asked_by, created_at, reason, item_status } = request.data;
  const detail = item.data;
  const version = detail.versions.find((one) => one.version_no === version_no);
  const what = TYPES[detail.item.type]!.toLowerCase();
  const publishing = action === "publish" ? detail.publishing : null;
  const label = !publishing
    ? VERBS[action]
    : { simulated: "Publish (simulated)", mock: "Publish to the mock", live: "Publish to Google" }[publishing.mode];
  const needsNote = action === "reject" || (action === "approve" && Boolean(detail.needs_confirmation));
  return (
    <>
      <PageHead title={state === "waiting" ? `${VERBS[action]} this ${what}?` : `Request to ${action} a ${what}`} />
      <p className="-mt-2 max-w-prose text-quiet">
        {asked_by} asked for this on {showTime(created_at)}.
        {state === "waiting" && " It cannot decide anything itself. Nothing happens until you press a button below."}
      </p>

      <article className="mt-5 rounded-md bg-white" aria-label={detail.item.title}>
        <header className="border-b border-line px-5 py-4">
          <h2 className="text-xl font-semibold">{detail.item.title}</h2>
          <p className="mt-1.5 flex flex-wrap items-center gap-2 text-quiet">
            <LaneTag lane={detail.item.lane} />
            <Tag>{STATUSES[item_status]}</Tag>
            <span>
              {TYPES[detail.item.type]} for {detail.item.location_name}, version {version_no}
            </span>
          </p>
        </header>
        <div className="grid lg:grid-cols-2">
          <Half title="What it is about">
            <Evidence detail={detail} />
          </Half>
          <Half title={`What you would ${action}`}>
            {version && <Words type={detail.item.type} payload={version.payload as Payload} />}
            {state === "waiting" ? (
              <form
                className="mt-5 grid gap-4 border-t border-line pt-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  decide.mutate({ answer: "confirm", note: String(new FormData(event.currentTarget).get("note") ?? "") });
                }}
              >
                {publishing?.mode === "live" && (
                  <p className="bg-pulp-soft px-3 py-2 text-pulp-ink">Customers will see this on Google.</p>
                )}
                {needsNote && (
                  <label>
                    {action === "approve" && <span className="mb-1 block">{detail.needs_confirmation}</span>}
                    <span className="mb-1 block text-quiet">
                      {action === "reject"
                        ? `Why is it wrong or not needed? ${reason ? "The assistant suggests:" : ""}`
                        : "Who confirmed it, and when?"}
                    </span>
                    <textarea
                      name="note"
                      required
                      rows={3}
                      maxLength={1000}
                      defaultValue={action === "reject" ? (reason ?? "") : ""}
                      className="field w-full"
                    />
                  </label>
                )}
                {decide.error && <Failed error={decide.error} />}
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" look="main" disabled={decide.isPending}>
                    {label}
                  </Button>
                  <Button disabled={decide.isPending} onClick={() => decide.mutate({ answer: "decline" })}>
                    Decline the request
                  </Button>
                </div>
              </form>
            ) : (
              <p role="status" className={`mt-5 px-3 py-2 ${state === "confirmed" ? "bg-leaf-soft text-leaf" : "bg-paper"}`}>
                {CLOSED[state]}
              </p>
            )}
            <p className="mt-4">
              <Link href={`/approvals?item=${detail.item.id}`} className="text-rind underline underline-offset-3">
                Open the item with its history
              </Link>
            </p>
          </Half>
        </div>
      </article>
    </>
  );
}

const Half = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="border-line px-5 py-5 lg:first:border-r" aria-label={title}>
    <h3 className="mb-3 text-lg font-semibold">{title}</h3>
    {children}
  </section>
);

function Words({ type, payload }: { type: string; payload: Payload }) {
  if (type === "listing_fix") {
    return (
      <Facts
        rows={[
          ["Correct value", payload.correct_value],
          ["What to do", payload.suggested_fix],
        ]}
      />
    );
  }
  return (
    <>
      <p className="text-lg leading-relaxed whitespace-pre-wrap">{payload.text}</p>
      {payload.post_date && (
        <Facts
          rows={[
            ["Post date", showDate(payload.post_date)],
            ["Button", payload.cta],
          ]}
        />
      )}
    </>
  );
}
