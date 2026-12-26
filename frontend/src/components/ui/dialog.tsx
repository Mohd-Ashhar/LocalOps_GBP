"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

import { Button, IconButton } from "./button";

function useModal(open: boolean) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return dialog;
}

/** In the middle of the page, for a question or a short form. The browser keeps the focus inside and gives it back. */
export function Dialog({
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
  const dialog = useModal(open);
  const id = useId();
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby={id}
      className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-lg bg-surface p-5 text-ink shadow-float"
    >
      {open && (
        <>
          <h2 id={id} className="text-section">
            {title}
          </h2>
          {children}
        </>
      )}
    </dialog>
  );
}

const Actions = ({ children }: { children: ReactNode }) => <div className="mt-5 flex justify-end gap-2">{children}</div>;

/** Before something that reaches customers, or changes many items at once. */
export function ConfirmDialog({
  open,
  title,
  confirm,
  busy,
  onCancel,
  onConfirm,
  children,
}: {
  open: boolean;
  title: string;
  confirm: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog open={open} title={title} onClose={onCancel}>
      <div className="mt-2">{children}</div>
      <Actions>
        <Button onClick={onCancel}>Cancel</Button>
        <Button look="primary" busy={busy} onClick={onConfirm}>
          {confirm}
        </Button>
      </Actions>
    </Dialog>
  );
}

/** Asks for a written reason before a decision that needs one. */
export function ReasonDialog({
  open,
  title,
  about,
  label,
  confirm,
  busy,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  title: string;
  about?: string;
  label: string;
  confirm: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}) {
  return (
    <Dialog open={open} title={title} onClose={onCancel}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onConfirm(String(new FormData(event.currentTarget).get("reason")));
        }}
      >
        {about && <p className="mt-1 text-muted">{about}</p>}
        <label className="mt-4 block">
          <span className="mb-1 block font-medium">{label}</span>
          <textarea name="reason" required autoFocus rows={3} maxLength={1000} className="field w-full" />
        </label>
        <Actions>
          <Button onClick={onCancel}>Cancel</Button>
          <Button type="submit" look="primary" busy={busy}>
            {confirm}
          </Button>
        </Actions>
      </form>
    </Dialog>
  );
}

/** Opens over the page, from the side. Escape, the button and a click outside all close it. */
export function Drawer({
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
  const dialog = useModal(open);
  const id = useId();
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && onClose()}
      aria-labelledby={id}
      className="m-0 ml-auto h-dvh max-h-none w-[min(44rem,100vw)] max-w-none bg-surface p-0 text-ink shadow-float"
    >
      {open && (
        <div className="min-h-dvh">
          <header className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-line bg-surface px-5 py-3">
            <h2 id={id} className="text-section">
              {title}
            </h2>
            <IconButton icon="close" label="Close" onClick={onClose} />
          </header>
          <div className="px-5 pt-4 pb-10">{children}</div>
        </div>
      )}
    </dialog>
  );
}
