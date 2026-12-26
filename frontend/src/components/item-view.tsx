"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { DraftCheck, SavedCheck } from "@/components/check-state";
import { Evidence } from "@/components/evidence";
import { Button, Failed, LaneTag, Loading, ReasonDialog, StatusTag } from "@/components/ui";
import { api, type ItemDetail, type Schemas } from "@/lib/api";
import { compareWords } from "@/lib/diff";
import { CHECKS, DID, plain, showDate, showTime, TYPES } from "@/lib/format";

type Payload = Record<string, string>;
type Action = Schemas["ActionIn"]["action"];

const REASONS: Partial<Record<Action, { title: string; label: string; confirm: string }>> = {
  reject: { title: "Reject this proposal", label: "Why is it wrong or not needed?", confirm: "Reject" },
  ask: { title: "Ask a question", label: "What do you need to know first?", confirm: "Ask" },
  answer: { title: "Answer the question", label: "What did you find out?", confirm: "Save answer" },
  escalate: { title: "Escalate to an admin", label: "What should they look at?", confirm: "Escalate" },
  reopen: { title: "Reopen this item", label: "Why should it be looked at again?", confirm: "Reopen" },
  accept_unchecked: {
    title: "Accept without the AI check",
    label: "What did you check yourself, and why is it safe to use?",
    confirm: "Accept this text",
  },
  approve: {
    title: "Confirmed with the client?",
    label: "Who confirmed it, and when?",
    confirm: "Approve",
  },
};

export function ItemView({ id, onNext, onClose }: { id: string; onNext: () => void; onClose: () => void }) {
  const queries = useQueryClient();
  const key = ["work-item", id];
  const { data, error, refetch } = useQuery({
    queryKey: key,
    queryFn: () => api.get<ItemDetail>(`/work-items/${id}`),
    refetchInterval: ({ state }) => (state.data?.item.check === "pending" ? 5000 : false),
  });
  const [draft, setDraft] = useState<Payload | null>(null);
  const [asking, setAsking] = useState<Action | null>(null);

  const change = useMutation({
    mutationFn: (request: { path: string; body: unknown }) =>
      api.post<ItemDetail>(`/work-items/${id}${request.path}`, request.body),
    onSuccess: (updated) => {
      queries.setQueryData(key, updated);
      setDraft(null);
      setAsking(null);
      for (const name of ["work-items", "overview", "content", "reviews", "listings"]) {
        void queries.invalidateQueries({ queryKey: [name] });
      }
    },
    onError: () => {
      setAsking(null);
      void refetch(); // someone else may have changed it, or an edit was saved and only its check was cut off
    },
  });

  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading />;

  const { item } = data;
  const can = (action: string) => data.allowed_actions.includes(action);
  const rejection = data.events.find((event) => event.action === "reject");
  const saved = data.payload as Payload;
  const current = draft ?? saved;
  const edited = draft !== null && Object.keys(draft).some((name) => draft[name] !== saved[name]);
  const act = (action: Action, extra: { reason?: string; payload?: Payload } = {}) =>
    change.mutate({ path: "/actions", body: { action, version_no: item.current_version, ...extra } });
  const start = (action: Action) => {
    change.reset();
    if (action === "recheck" || (action === "approve" && !data.needs_confirmation)) act(action);
    else setAsking(action);
  };

  return (
    <article className="min-w-0 rounded-md bg-white" aria-labelledby="item-title">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h2 id="item-title" className="text-xl font-semibold">
            {item.title}
          </h2>
          <p className="mt-1.5 flex flex-wrap items-center gap-2 text-quiet">
            <LaneTag lane={item.lane} />
            <StatusTag status={item.status} />
            <span>
              {TYPES[item.type]} for {item.location_name}
            </span>
          </p>
        </div>
        <div className="flex gap-2">
          <Button onClick={onClose} className="xl:hidden">
            Back to queue
          </Button>
          <Button onClick={onNext}>Next item</Button>
        </div>
      </header>

      <div className="grid lg:grid-cols-2">
        <section className="border-line px-5 py-5 lg:border-r" aria-labelledby="found">
          <h3 id="found" className="mb-3 text-lg font-semibold">
            What we found
          </h3>
          <Evidence detail={data} />
        </section>

        <section className="px-5 py-5" aria-labelledby="proposed">
          <h3 id="proposed" className="mb-3 text-lg font-semibold">
            What we propose
          </h3>
          <Editor
            id={id}
            type={item.type}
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

          {data.needs_confirmation && item.status === "PENDING_REVIEW" && (
            <p className="mt-4 bg-pulp-soft px-3 py-2 text-pulp-ink">{data.needs_confirmation}</p>
          )}
          {item.status === "ESCALATED" && (
            <p className="mt-4 bg-alarm-soft px-3 py-2 text-alarm">
              Hold this until {data.escalation_owner ? <strong>{data.escalation_owner}</strong> : "the escalation owner"} has
              cleared it.
              {!can("approve") && " Only an admin can approve or reject it."}
            </p>
          )}
          {item.status === "REJECTED" && rejection && (
            <p className="mt-4 bg-paper px-3 py-2">
              {rejection.user} rejected this: &ldquo;{rejection.reason}&rdquo;
            </p>
          )}
          {change.error && <Failed error={change.error} />}

          <div className="mt-5 flex flex-wrap gap-x-3 gap-y-2">
            {edited ? (
              <>
                <Button look="main" disabled={change.isPending} onClick={() => act("edit", { payload: current })}>
                  {change.isPending ? "Saving and checking" : "Save edit"}
                </Button>
                <Button onClick={() => setDraft(null)}>Discard edit</Button>
              </>
            ) : (
              <>
                {can("approve") && (
                  <Button look="main" disabled={change.isPending || data.blocked} onClick={() => start("approve")}>
                    Approve
                  </Button>
                )}
                {can("publish") && (
                  <Button
                    look="main"
                    disabled={change.isPending}
                    onClick={() => change.mutate({ path: "/publish", body: { version_no: item.current_version } })}
                  >
                    Publish (simulated)
                  </Button>
                )}
                {can("answer") && (
                  <Button look="main" onClick={() => start("answer")}>
                    Answer
                  </Button>
                )}
                {can("reject") && (
                  <Button look="danger" onClick={() => start("reject")}>
                    Reject
                  </Button>
                )}
                {can("reopen") && <Button onClick={() => start("reopen")}>Reopen</Button>}
                {can("ask") && (
                  <Button look="link" onClick={() => start("ask")}>
                    Ask a question
                  </Button>
                )}
                {can("escalate") && (
                  <Button look="link" onClick={() => start("escalate")}>
                    Escalate
                  </Button>
                )}
              </>
            )}
          </div>
          {data.blocked && !edited && can("approve") && (
            <p className="mt-2 text-quiet">
              {item.check === "failed" && !item.outdated
                ? "Edit the text to fix the problems above. You can approve it after that."
                : `You can approve this once the text has been checked${item.check === "not_checked" ? " or accepted" : ""}.`}
            </p>
          )}
        </section>
      </div>

      <Changed detail={data} />
      <GoogleRequest detail={data} />
      <History detail={data} />

      <ReasonDialog
        open={asking !== null}
        {...(REASONS[asking ?? "reject"] ?? REASONS.reject!)}
        busy={change.isPending}
        onCancel={() => setAsking(null)}
        onConfirm={(reason) => asking && act(asking, { reason })}
      />
    </article>
  );
}

function Editor({
  id,
  type,
  payload,
  editable,
  edited,
  buttons,
  limit,
  onChange,
  children,
}: {
  id: string;
  type: string;
  payload: Payload;
  editable: boolean;
  edited: boolean;
  buttons: string[]; // the ones that suit the offer
  limit: number | null;
  onChange: (name: string, value: string) => void;
  children: ReactNode; // the state of the saved text, shown until something is edited
}) {
  const [settled, setSettled] = useState(payload);
  const text = JSON.stringify(payload);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(JSON.parse(text) as Payload), 400);
    return () => clearTimeout(timer);
  }, [text]);
  const check = useQuery({
    queryKey: ["check", id, settled],
    queryFn: () => api.post<Schemas["CheckOut"]>(`/work-items/${id}/check`, { payload: settled }),
    enabled: edited,
    placeholderData: (previous) => previous,
  });
  const isFix = type === "listing_fix";
  const isPost = type === "post" || type === "hours_post";
  const main = isFix ? "suggested_fix" : "text";
  const words = payload[main] ?? "";

  return (
    <div className="grid gap-3">
      {isFix && (
        <label>
          <span className="mb-1 block text-quiet">Correct value</span>
          <textarea
            rows={2}
            readOnly={!editable}
            value={payload.correct_value ?? ""}
            onChange={(event) => onChange("correct_value", event.target.value)}
            className="field w-full"
          />
        </label>
      )}
      <label>
        <span className="mb-1 flex justify-between text-quiet">
          {isFix ? "What to do" : isPost ? "Post text" : "Reply"}
          {!isFix && (
            <span className={limit && words.length > limit ? "text-alarm" : ""}>
              {words.length} characters
            </span>
          )}
        </span>
        <textarea
          rows={isFix ? 3 : 5}
          readOnly={!editable}
          value={words}
          onChange={(event) => onChange(main, event.target.value)}
          className="field field-sizing-content min-h-24 w-full leading-relaxed"
        />
      </label>
      {isPost && (
        <div className="flex flex-wrap gap-3">
          <label>
            <span className="mb-1 block text-quiet">Post date</span>
            <input
              type="date"
              readOnly={!editable}
              value={payload.post_date ?? ""}
              onChange={(event) => onChange("post_date", event.target.value)}
              className="field"
            />
          </label>
          <label>
            <span className="mb-1 block text-quiet">Button</span>
            <select
              disabled={!editable}
              value={payload.cta}
              onChange={(event) => onChange("cta", event.target.value)}
              className="field"
            >
              {[...new Set([...buttons, payload.cta])].map((button) => (
                <option key={button}>{button}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      <div aria-live="polite">
        {!edited && children}
        {edited && check.error && <p className="text-alarm">{check.error.message}</p>}
        {edited && !check.error && (
          <DraftCheck
            problems={check.data?.problems ?? []}
            note={check.data?.note ?? null}
            busy={!check.data || check.isFetching || JSON.stringify(settled) !== text}
          />
        )}
      </div>
    </div>
  );
}

const TEXT_OF = (payload: Record<string, unknown>) => String(payload.text ?? payload.suggested_fix ?? "");

/** What a person made of the AI's text. The first version is kept, whatever happens to the item. */
function Changed({ detail }: { detail: ItemDetail }) {
  const now = detail.versions[0];
  const before = detail.versions.find((version) => !version.by_person);
  if (!now?.by_person || !before || TEXT_OF(now.payload) === TEXT_OF(before.payload)) return null;
  return (
    <details className="border-t border-line px-5 py-4">
      <summary className="font-display text-lg font-semibold">What {now.created_by} changed</summary>
      <p className="mt-2 max-w-prose leading-relaxed">
        {compareWords(TEXT_OF(before.payload), TEXT_OF(now.payload)).map((piece, index) => (
          <span key={index}>
            {piece.change === "removed" && <del className="text-alarm">{piece.words}</del>}
            {piece.change === "added" && <ins className="bg-leaf-soft font-medium text-leaf">{piece.words}</ins>}
            {piece.change === "same" && piece.words}{" "}
          </span>
        ))}
      </p>
      <p className="mt-2 text-quiet">Crossed out: only in the first version. Underlined: written by a person.</p>
    </details>
  );
}

function GoogleRequest({ detail }: { detail: ItemDetail }) {
  const { request, published_at: published } = detail;
  const decided = ["APPROVED", "PUBLISHED_SIMULATED"].includes(detail.item.status);
  return (
    <details key={detail.item.status} open={decided} className="border-t border-line px-5 py-4">
      <summary className="font-display text-lg font-semibold">
        {published ? "Request recorded for Google" : "What would be sent to Google"}
      </summary>
      <p className="mt-2 max-w-prose text-quiet">
        {published
          ? `Recorded on ${showTime(published)}. This is a simulation, so nothing was sent.`
          : "Publishing is simulated. This system has no connection to Google."}
      </p>
      {request.kind === "api" ? (
        <div className="mt-3 overflow-x-auto rounded-md bg-ink p-4 font-mono text-[13px] leading-relaxed text-white">
          <p className="mb-2 break-all">
            <strong className="text-pulp">{request.method}</strong> {request.url}
          </p>
          <pre className="whitespace-pre-wrap">{JSON.stringify(request.body, null, 2)}</pre>
        </div>
      ) : (
        <ol className="mt-3 list-decimal space-y-1 pl-5">
          {request.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      <ul className="mt-3 max-w-prose list-disc space-y-1 pl-5 text-quiet">
        {request.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </details>
  );
}

function History({ detail }: { detail: ItemDetail }) {
  return (
    <details className="border-t border-line px-5 py-4">
      <summary className="font-display text-lg font-semibold">
        History ({detail.events.length} {detail.events.length === 1 ? "event" : "events"})
      </summary>
      <ol className="mt-3 grid gap-3">
        {detail.events.map((event) => {
          const version = detail.versions.find((entry) => entry.version_no === event.to_version);
          const wrote = ["created", "regenerated", "edit"].includes(event.action);
          const checked = wrote || event.action === "recheck";
          return (
            <li key={event.created_at + event.action} className="border-l-2 border-line pl-3">
              <p>
                <strong>{event.user}</strong> {DID[event.action] ?? plain(event.action)}{" "}
                <time className="text-quiet" dateTime={event.created_at} title={showDate(event.created_at)}>
                  {showTime(event.created_at)}
                </time>
              </p>
              {event.reason && <p className="text-quiet">&ldquo;{event.reason}&rdquo;</p>}
              {wrote && version && (
                <p className="mt-1 max-w-prose text-quiet">
                  Version {version.version_no}:{" "}
                  {String(version.payload.text ?? version.payload.correct_value ?? "") || "no text"}
                </p>
              )}
              {checked && version && (
                <p className="mt-1 max-w-prose text-quiet">
                  {CHECKS[version.check]}
                  {version.checked_with?.model && `, read by ${version.checked_with.model}`}
                  {version.checked_with && ` on ${showTime(version.checked_with.at)}`}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </details>
  );
}
