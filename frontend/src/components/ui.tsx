"use client";

import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { CHECKS, LANES, plain, STATUSES } from "@/lib/format";

type Tone = "quiet" | "pulp" | "leaf" | "alarm" | "rind";

const TONES: Record<Tone, string> = {
  quiet: "bg-line/60 text-quiet",
  pulp: "bg-pulp-soft text-pulp-ink",
  leaf: "bg-leaf-soft text-leaf",
  alarm: "bg-alarm-soft text-alarm",
  rind: "bg-rind-soft text-rind",
};

export function Tag({ tone = "quiet", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-[13px] leading-tight font-medium whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}

const LANE_TONES: Record<string, Tone> = {
  escalate_now: "alarm",
  high: "alarm",
  flag_fake: "pulp",
  needs_human: "pulp",
  confirm: "pulp",
  medium: "pulp",
};

export const LaneTag = ({ lane }: { lane: string }) => (
  <Tag tone={LANE_TONES[lane] ?? "quiet"}>{LANES[lane] ?? plain(lane)}</Tag>
);

const STATUS_TONES: Record<string, Tone> = {
  ESCALATED: "alarm",
  APPROVED: "leaf",
  PUBLISHING: "pulp",
  PUBLISHED: "leaf",
  PUBLISH_FAILED: "alarm",
  PUBLISHED_SIMULATED: "leaf",
  CLARIFICATION: "pulp",
  succeeded: "leaf",
  partial: "pulp",
  failed: "alarm",
  running: "rind",
};

export const StatusTag = ({ status }: { status: string }) => (
  <Tag tone={STATUS_TONES[status] ?? "quiet"}>{STATUSES[status] ?? plain(status)}</Tag>
);

const CHECK_TONES: Record<string, Tone> = { passed: "leaf", failed: "alarm", pending: "pulp", not_checked: "pulp" };

export const CheckTag = ({ of: { check, outdated } }: { of: { check: string; outdated: boolean } }) =>
  outdated ? (
    <Tag tone="pulp">Check again</Tag>
  ) : (
    <Tag tone={CHECK_TONES[check] ?? "quiet"}>{CHECKS[check] ?? plain(check)}</Tag>
  );

/** For lists, where only the texts that need something are worth a tag. */
export const CheckWarning = ({ of }: { of: { check: string; outdated: boolean } }) =>
  of.check === "passed" && !of.outdated ? null : <CheckTag of={of} />;

const BUTTONS = {
  main: "bg-rind text-white hover:bg-rind-deep",
  plain: "border border-line bg-white text-ink hover:border-quiet",
  danger: "border border-line bg-white text-alarm hover:border-alarm",
  link: "text-rind underline underline-offset-3 hover:text-rind-deep px-0!",
};

export function Button({
  look = "plain",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof BUTTONS }) {
  return (
    <button
      type="button"
      {...props}
      className={`rounded-md px-3.5 py-2 font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${BUTTONS[look]} ${className}`}
    />
  );
}

export function PageHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 pb-5">
      <h1 className="text-[28px] leading-tight font-semibold tracking-tight">{title}</h1>
      {children && <div className="flex flex-wrap items-center gap-x-4 gap-y-2">{children}</div>}
    </header>
  );
}

export const Loading = () => (
  <p role="status" className="py-10 text-quiet">
    Loading
  </p>
);

export function Failed({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div role="alert" className="my-6 border-l-4 border-alarm bg-alarm-soft px-4 py-3">
      <p>{error.message}</p>
      {retry && !(error instanceof ApiError && error.status === 403) && (
        <Button look="link" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="max-w-prose py-10">
      <p className="font-display text-xl font-medium">{title}</p>
      {children && <div className="mt-1 text-quiet">{children}</div>}
    </div>
  );
}

/** Opens over the page, from the side. Escape, the button and a click outside all close it. */
export function SidePanel({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
      aria-labelledby="panel-title"
      className="m-0 ml-auto h-dvh max-h-none w-[min(42rem,100vw)] max-w-none bg-white p-0 text-ink"
    >
      {open && (
        <div className="min-h-dvh px-5 pt-5 pb-10 md:px-7">
          <header className="mb-4 flex items-start justify-between gap-4">
            <h2 id="panel-title" className="text-xl font-semibold">
              {title}
            </h2>
            <Button onClick={onClose}>Close</Button>
          </header>
          {children}
        </div>
      )}
    </dialog>
  );
}

/** Asks for a written reason before a decision that needs one. */
export function ReasonDialog({
  open,
  title,
  label,
  confirm,
  busy,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  title: string;
  label: string;
  confirm: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog
      ref={dialog}
      onClose={onCancel}
      aria-labelledby="reason-title"
      className="m-auto w-[min(30rem,92vw)] rounded-md bg-white p-6 text-ink"
    >
      {open && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            onConfirm(String(new FormData(event.currentTarget).get("reason")));
          }}
        >
          <h2 id="reason-title" className="text-xl font-semibold">
            {title}
          </h2>
          <label className="mt-4 block">
            <span className="mb-1 block text-quiet">{label}</span>
            <textarea name="reason" required autoFocus rows={3} maxLength={1000} className="field w-full" />
          </label>
          <div className="mt-5 flex justify-end gap-2">
            <Button onClick={onCancel}>Cancel</Button>
            <Button type="submit" look="main" disabled={busy}>
              {confirm}
            </Button>
          </div>
        </form>
      )}
    </dialog>
  );
}
