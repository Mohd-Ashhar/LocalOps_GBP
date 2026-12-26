"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { LaneBadge, StateBadge } from "@/components/status";
import { Banner, Button, ConfirmDialog, ErrorState, IconButton, ReasonDialog, Skeleton, useToast } from "@/components/ui";
import { api, type ItemDetail, type Schemas } from "@/lib/api";
import { TYPES } from "@/lib/format";
import { refreshWork, useClient } from "@/lib/queries";
import { useSession } from "@/lib/session";

import { SavedCheck } from "./check-state";
import { Editor, type Payload } from "./editor";
import { Evidence } from "./evidence";
import { Changed, History, Versions } from "./history";
import { GoogleRequest, PublishButtons, PublishingState } from "./publishing";

/** A post can wait for days, and then there is nothing to see until its hour comes. */
const isSoon = (moment: string | null) => !moment || new Date(moment).getTime() - Date.now() < 10 * 60_000;

type Action = Schemas["ActionIn"]["action"];

const REASONS: Partial<Record<Action, { title: string; about?: string; label: string; confirm: string }>> = {
  reject: {
    title: "Reject this proposal",
    about: "It leaves the queue and is never published. You can reopen it later.",
    label: "Why is it wrong or not needed?",
    confirm: "Reject",
  },
  ask: { title: "Ask a question", about: "It cannot be approved until somebody answers.", label: "What do you need to know first?", confirm: "Ask" },
  answer: { title: "Answer the question", about: "It goes back to the queue.", label: "What did you find out?", confirm: "Save answer" },
  escalate: { title: "Escalate to an admin", about: "After this, only an admin can approve or reject it.", label: "What should they look at?", confirm: "Escalate" },
  reopen: { title: "Reopen this item", about: "It goes back to where it was before the decision.", label: "Why should it be looked at again?", confirm: "Reopen" },
  accept_unchecked: {
    title: "Accept without the AI check",
    about: "Your name and reason are kept in the audit log.",
    label: "What did you check yourself, and why is it safe to use?",
    confirm: "Accept this text",
  },
  approve: { title: "Confirmed with the client?", label: "Who confirmed it, and when?", confirm: "Approve" },
};

/** What just happened, and what happens next. */
const DONE: Partial<Record<Action, string>> = {
  edit: "Saved as a new version and checked.",
  recheck: "Checked again.",
  accept_unchecked: "Accepted. It can be approved now.",
  approve: "Approved. Nothing has been sent yet.",
  reject: "Rejected. Your reason is in its history.",
  ask: "Question saved. It waits for an answer.",
  answer: "Answer saved. It is back in the queue.",
  escalate: "Escalated. An admin has to decide now.",
  reopen: "Reopened.",
  withdraw: "Stopped. It was not sent.",
};

/** One proposal with its evidence, its text and everything this person may do with it. The API decides what that is. */
export function WorkItem({
  id,
  onNext,
  onPrevious,
  onClose,
  back = "Back to the list",
  queueHref,
}: {
  id: string;
  onNext?: () => void;
  onPrevious?: () => void;
  onClose?: () => void;
  back?: string;
  queueHref?: string; // where the same item is in the approval queue, for the other places that show it
}) {
  const queries = useQueryClient();
  const toast = useToast();
  const { clientName } = useSession();
  const key = ["work-item", id];
  const { data, error, refetch } = useQuery({
    queryKey: key,
    queryFn: () => api.get<ItemDetail>(`/work-items/${id}`),
    refetchInterval: ({ state }) => {
      const now = state.data;
      const moving = now?.item.check === "pending" || (now?.item.status === "PUBLISHING" && isSoon(now.publishing.next_try_at));
      return moving ? 5000 : false;
    },
  });
  const [draft, setDraft] = useState<Payload | null>(null);
  const [asking, setAsking] = useState<Action | null>(null);
  const [sending, setSending] = useState<{ replace: boolean } | null>(null); // a live request that waits for a yes

  const change = useMutation({
    mutationFn: (request: { path: string; body: unknown; done?: string }) =>
      api.post<ItemDetail>(`/work-items/${id}${request.path}`, request.body),
    onSuccess: (updated, { done }) => {
      queries.setQueryData(key, updated);
      setDraft(null);
      refreshWork(queries);
      if (done) toast(done);
    },
    // Someone else may have changed it, or an edit was saved and only its check was cut off.
    onError: () => void refetch(),
    onSettled: () => {
      setAsking(null);
      setSending(null);
    },
  });

  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <div className="panel"><Skeleton kind="text" rows={9} /></div>;

  const { item, publishing } = data;
  const can = (action: string) => data.allowed_actions.includes(action);
  const saved = data.payload as Payload;
  const current = draft ?? saved;
  const edited = draft !== null && Object.keys(draft).some((name) => draft[name] !== saved[name]);
  const act = (action: Action, extra: { reason?: string; payload?: Payload } = {}) =>
    change.mutate({ path: "/actions", body: { action, version_no: item.current_version, ...extra }, done: DONE[action] });
  const start = (action: Action) => {
    change.reset();
    if (action === "recheck" || (action === "approve" && !data.needs_confirmation)) act(action);
    else setAsking(action);
  };
  const publish = (replace: boolean) =>
    change.mutate({
      path: "/publish",
      body: { version_no: item.current_version, replace },
      done: publishing.mode === "simulated" ? "Recorded as a simulation. Google was not contacted." : undefined,
    });
  const hint = data.blocked && !edited && can("approve");
  const hasActions = data.allowed_actions.length > 0;

  return (
    <article className="@container min-w-0 rounded-lg border border-line bg-surface" aria-labelledby="item-title">
      <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <LaneBadge lane={item.lane} />
            {!(item.status === "ESCALATED" && item.lane === "escalate_now") && <StateBadge of={item} />}
          </div>
          <h2 id="item-title" className="text-section">
            {item.title}
          </h2>
          <p className="text-muted">
            {TYPES[item.type]} for {item.location_name}
            {!item.location_name.startsWith(clientName(item.client_id)) && `, ${clientName(item.client_id)}`}. Version {item.current_version}.
          </p>
          {queueHref && (
            <Link href={queueHref} className="link">
              Open it in the approval queue
            </Link>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          {onPrevious && <IconButton icon="up" label="Previous item" onClick={onPrevious} />}
          {onNext && <IconButton icon="down" label="Next item" onClick={onNext} />}
          {onClose && <IconButton icon="close" label={back} onClick={onClose} />}
        </div>
      </header>

      <Notices detail={data} mayDecide={can("approve")} />

      <div className="grid @2xl:grid-cols-2">
        <section className="border-line px-5 py-5 @2xl:border-r" aria-labelledby="found">
          <h3 id="found" className="mb-3">
            What we found
          </h3>
          <Evidence detail={data} />
        </section>

        <section className="border-t border-line px-5 py-5 @2xl:border-t-0" aria-labelledby="proposed">
          <h3 id="proposed" className="mb-3">
            What we propose
          </h3>
          <Editor
            id={id}
            type={item.type}
            business={item.location_name}
            payload={current}
            editable={can("edit")}
            edited={edited}
            buttons={data.buttons}
            limit={(data.context.reply_limit as number | undefined) ?? null}
            onChange={(name, value) => setDraft({ ...current, [name]: value })}
          >
            <SavedCheck
              detail={data}
              busy={change.isPending}
              onRecheck={() => start("recheck")}
              onAccept={() => start("accept_unchecked")}
            />
          </Editor>
          <PublishingState detail={data} />
        </section>
      </div>

      <Changed detail={data} />
      <Versions detail={data} />
      <History detail={data} />
      <GoogleRequest detail={data} />

      {(hasActions || change.error) && (
        <footer className="sticky bottom-0 z-10 rounded-b-lg border-t border-line bg-surface px-5 py-3">
          {change.error && <ErrorState error={change.error} />}
          {hint && (
            <p className="mb-2 text-muted">
              {item.check === "failed" && !item.outdated
                ? "Edit the text to fix the problems above. You can approve it after that."
                : `You can approve this once the text has been checked${item.check === "not_checked" ? " or accepted" : ""}.`}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {edited ? (
              <>
                <Button look="primary" busy={change.isPending} onClick={() => act("edit", { payload: current })}>
                  {change.isPending ? "Saving and checking" : "Save edit"}
                </Button>
                <Button disabled={change.isPending} onClick={() => setDraft(null)}>
                  Discard edit
                </Button>
              </>
            ) : (
              <>
                {can("approve") && (
                  <Button look="primary" disabled={change.isPending || data.blocked} onClick={() => start("approve")}>
                    Approve
                  </Button>
                )}
                <PublishButtons
                  key={`${id}${publishing.current_reply}`}
                  detail={data}
                  busy={change.isPending}
                  onPublish={(replace) => (publishing.mode === "live" ? setSending({ replace }) : publish(replace))}
                  onWithdraw={() => act("withdraw")}
                />
                {can("answer") && (
                  <Button look="primary" onClick={() => start("answer")}>
                    Answer
                  </Button>
                )}
                {can("reject") && (
                  <Button look="danger" onClick={() => start("reject")}>
                    Reject
                  </Button>
                )}
                {can("reopen") && <Button onClick={() => start("reopen")}>Reopen</Button>}
                <span className="flex gap-1 sm:ml-auto">
                  {can("ask") && (
                    <Button look="ghost" icon="question" onClick={() => start("ask")}>
                      Ask a question
                    </Button>
                  )}
                  {can("escalate") && (
                    <Button look="ghost" icon="escalate" onClick={() => start("escalate")}>
                      Escalate
                    </Button>
                  )}
                </span>
              </>
            )}
          </div>
        </footer>
      )}

      <ReasonDialog
        open={asking !== null}
        {...(REASONS[asking ?? "reject"] ?? REASONS.reject!)}
        busy={change.isPending}
        onCancel={() => setAsking(null)}
        onConfirm={(reason) => asking && act(asking, { reason })}
      />
      <ConfirmDialog
        open={sending !== null}
        title={sending?.replace ? "Replace the reply on Google?" : "Publish this on Google?"}
        confirm={sending?.replace ? "Replace it" : "Publish it"}
        busy={change.isPending}
        onCancel={() => setSending(null)}
        onConfirm={() => sending && publish(sending.replace)}
      >
        <p>
          Customers will see it under {item.location_name}, {clientName(item.client_id)}.
        </p>
        <blockquote className="mt-3 rounded-md bg-subtle px-3 py-2 text-read whitespace-pre-wrap">{saved.text}</blockquote>
      </ConfirmDialog>
    </article>
  );
}

/** Why this needs attention, before anything else. At most what the reader has to know, never the state again. */
function Notices({ detail, mayDecide }: { detail: ItemDetail; mayDecide: boolean }) {
  const { item } = detail;
  const isReply = item.type === "review_reply";
  const client = useClient(isReply ? item.client_id : null);
  const healthcare = isReply && Boolean((client.data?.rules as { healthcare?: boolean } | undefined)?.healthcare);
  const rejection = detail.events.find((event) => event.action === "reject");
  const question = detail.events.find((event) => event.action === "ask");
  const open = ["PENDING_REVIEW", "CLARIFICATION", "ESCALATED"].includes(item.status);
  const shown = [
    item.status === "ESCALATED" && (
      <Banner key="escalated" tone="danger" icon="escalate" title="Escalated: do not reply yet">
        Hold this until {detail.escalation_owner ? <strong>{detail.escalation_owner}</strong> : "the escalation owner"} has cleared it.
        {!mayDecide && " Only an admin can approve or reject it."}
      </Banner>
    ),
    open && healthcare && (
      <Banner key="health" tone="warning" title="Healthcare client">
        The reply must never confirm that the reviewer is a patient, or mention treatment.
      </Banner>
    ),
    item.status === "PENDING_REVIEW" && detail.needs_confirmation && (
      <Banner key="confirm" tone="warning" icon="question" title="Ask the client first">
        {detail.needs_confirmation}
      </Banner>
    ),
    item.status === "CLARIFICATION" && question && (
      <Banner key="question" tone="warning" icon="question" title={`${question.user} asked a question`}>
        &ldquo;{question.reason}&rdquo;
      </Banner>
    ),
    item.status === "REJECTED" && rejection && (
      <Banner key="rejected">
        {rejection.user} rejected this: &ldquo;{rejection.reason}&rdquo;
      </Banner>
    ),
    item.status === "SUPERSEDED" && (
      <Banner key="closed">A later run no longer proposes this, so there is nothing to decide.</Banner>
    ),
  ].filter(Boolean);
  return shown.length ? <div className="grid gap-2 border-b border-line px-5 py-3">{shown}</div> : null;
}
