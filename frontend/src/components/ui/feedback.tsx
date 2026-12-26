"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { ApiError } from "@/lib/api";

import type { Tone } from "./badge";
import { Button, IconButton } from "./button";
import { Icon, type IconName } from "./icon";

const BANNERS: Record<Exclude<Tone, "accent">, [string, IconName]> = {
  neutral: ["border-line bg-subtle text-ink", "info"],
  success: ["border-success/25 bg-success-soft text-success", "check"],
  warning: ["border-warning/25 bg-warning-soft text-warning", "alert"],
  danger: ["border-danger/25 bg-danger-soft text-danger", "alert"],
  info: ["border-info/25 bg-info-soft text-info", "info"],
};

/** Something the reader has to know about this page or item. The title says it, the text explains it. */
export function Banner({
  tone = "neutral",
  icon,
  title,
  action,
  role,
  className = "",
  children,
}: {
  tone?: keyof typeof BANNERS;
  icon?: IconName;
  title?: ReactNode;
  action?: ReactNode;
  role?: "status" | "alert";
  className?: string;
  children?: ReactNode;
}) {
  const [colours, usual] = BANNERS[tone];
  return (
    <div role={role} className={`flex gap-2.5 rounded-lg border px-3 py-2.5 ${colours} ${className}`}>
      <Icon name={icon ?? usual} className="mt-0.5 size-4" />
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? "mt-0.5 text-ink" : ""}>{children}</div>}
      </div>
      {action && <div className="shrink-0 self-center">{action}</div>}
    </div>
  );
}

/** What went wrong in words, and the details an administrator needs to look it up in the logs. */
export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  const known = error instanceof ApiError ? error : null;
  return (
    <Banner tone="danger" role="alert" className="my-4">
      <p>{error.message}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
        {retry && known?.status !== 403 && (
          <Button look="link" onClick={retry}>
            Try again
          </Button>
        )}
        {known?.requestId && (
          <details className="text-meta text-neutral">
            <summary>Details for an administrator</summary>
            <span className="break-all">
              {known.code}, status {known.status}, request {known.requestId}
            </span>
          </details>
        )}
      </div>
    </Banner>
  );
}

/** Says why there is nothing, and what to do next. */
export function EmptyState({
  title,
  icon = "info",
  action,
  children,
}: {
  title: string;
  icon?: IconName;
  action?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center rounded-lg border border-dashed border-control/40 px-6 py-10 text-center">
      <span className="mb-3 flex size-9 items-center justify-center rounded-lg bg-subtle text-muted">
        <Icon name={icon} className="size-5" />
      </span>
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-[52ch] text-pretty text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

const Bone = ({ className }: { className: string }) => (
  <span className={`block animate-pulse-soft rounded bg-line ${className}`} />
);

/** The shape of what is coming, so the page does not jump when it arrives. */
export function Skeleton({ rows = 5, kind = "table" }: { rows?: number; kind?: "table" | "text" }) {
  return (
    <div role="status" className={kind === "table" ? "panel p-0!" : "grid gap-2.5"}>
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, row) =>
        kind === "table" ? (
          <span key={row} className="flex items-center gap-6 border-b border-line px-4 py-3.5 last:border-b-0">
            <Bone className={row % 2 ? "h-3 w-1/4" : "h-3 w-1/3"} />
            <Bone className="h-3 w-1/6" />
            <Bone className="ml-auto h-3 w-12" />
          </span>
        ) : (
          <Bone key={row} className={`h-3 ${row % 3 === 2 ? "w-1/2" : "w-full"}`} />
        ),
      )}
    </div>
  );
}

type Message = { id: number; tone: "success" | "danger" | "neutral"; text: string };
const ToastContext = createContext<(text: string, tone?: Message["tone"]) => void>(() => {});

/** Tells what just happened, and what comes next. */
export const useToast = () => useContext(ToastContext);

let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const drop = useCallback((id: number) => setMessages((all) => all.filter((one) => one.id !== id)), []);
  const show = useCallback(
    (text: string, tone: Message["tone"] = "success") => {
      const id = nextId++;
      setMessages([{ id, tone, text }]); // the newest replaces the one before it
      setTimeout(() => drop(id), 6000);
    },
    [drop],
  );
  // A modal drawer lies above everything on the page, so the message has to join it in the browser's top layer.
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (box.current?.matches(":popover-open")) box.current.hidePopover();
    if (messages.length) box.current?.showPopover();
  }, [messages]);
  return (
    <ToastContext value={show}>
      {children}
      <div
        ref={box}
        popover="manual"
        className="pointer-events-none fixed inset-x-4 top-auto bottom-20 m-0 w-auto justify-center overflow-visible border-0 bg-transparent p-0 open:flex"
      >
        {messages.map(({ id, tone, text }) => (
          <div
            key={id}
            role="status"
            className="pointer-events-auto flex max-w-[34rem] items-center gap-2.5 rounded-lg bg-ink py-1.5 pr-1.5 pl-3.5 text-white shadow-float"
          >
            <Icon name={tone === "danger" ? "alert" : "check"} />
            <span>{text}</span>
            <IconButton
              icon="close"
              label="Close this message"
              onClick={() => drop(id)}
              className="text-white/75! hover:bg-white/15! hover:text-white!"
            />
          </div>
        ))}
      </div>
    </ToastContext>
  );
}
