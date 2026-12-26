"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";

import { PageHeader } from "@/components/page-header";
import { Button, ErrorState, Field, Section } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";

export function AccountPage() {
  const me = useSession();
  return (
    <>
      <PageHeader scope={false} title="Your account" about={`${me.name}, ${me.email}`} />
      <NewPassword />
      <SignOutEverywhere />
    </>
  );
}

function NewPassword() {
  const form = useRef<HTMLFormElement>(null);
  const [differs, setDiffers] = useState(false);
  const change = useMutation({
    mutationFn: (body: Schemas["NewPassword"]) => api.post<void>("/auth/password", body),
    onSuccess: () => form.current?.reset(),
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const [current, next, again] = ["current", "new", "again"].map((name) => String(values.get(name)));
    change.reset();
    setDiffers(next !== again);
    if (next === again) change.mutate({ current: current!, new: next! });
  }
  return (
    <Section title="Change your password">
      <form ref={form} onSubmit={submit} className="panel grid max-w-md gap-4">
        <Field label="Current password">
          <input name="current" type="password" autoComplete="current-password" required maxLength={200} className="field w-full" />
        </Field>
        <Field label="New password, at least 12 characters">
          <input name="new" type="password" autoComplete="new-password" required minLength={12} maxLength={200} className="field w-full" />
        </Field>
        <Field label="New password again">
          <input name="again" type="password" autoComplete="new-password" required maxLength={200} className="field w-full" />
        </Field>
        {differs && (
          <p role="alert" className="text-danger">
            The two new passwords are not the same.
          </p>
        )}
        {change.error && <ErrorState error={change.error} />}
        {change.isSuccess && (
          <p role="status" className="text-success">
            Password changed. Your other browsers have been signed out, and your access tokens have ended.
          </p>
        )}
        <div>
          <Button type="submit" look="primary" busy={change.isPending}>
            Change password
          </Button>
        </div>
      </form>
    </Section>
  );
}

function SignOutEverywhere() {
  const queries = useQueryClient();
  const router = useRouter();
  const leave = useMutation({
    mutationFn: () => api.post<Schemas["SessionsEnded"]>("/auth/logout-all"),
    onSuccess: () => {
      queries.clear();
      router.replace("/login");
    },
  });
  return (
    <Section title="Sign out everywhere">
      <p className="mb-3 max-w-prose text-muted">
        Use this if you left LocalOps open on another computer. It signs you out of every browser, this
        one included, and ends your access tokens.
      </p>
      {leave.error && <ErrorState error={leave.error} />}
      <Button busy={leave.isPending} onClick={() => leave.mutate()}>
        Sign out everywhere
      </Button>
    </Section>
  );
}
