"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";

import { AccessTokens } from "@/components/access-tokens";
import { Section } from "@/components/parts";
import { Button, Failed, PageHead } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function AccountPage() {
  const me = useSession();
  return (
    <>
      <PageHead title="Your account" />
      <p className="-mt-2 text-quiet">
        {me.name}, {me.email}
      </p>
      <AccessTokens />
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
        <label>
          <span className="mb-1 block text-quiet">Current password</span>
          <input name="current" type="password" autoComplete="current-password" required maxLength={200} className="field w-full" />
        </label>
        <label>
          <span className="mb-1 block text-quiet">New password, at least 12 characters</span>
          <input name="new" type="password" autoComplete="new-password" required minLength={12} maxLength={200} className="field w-full" />
        </label>
        <label>
          <span className="mb-1 block text-quiet">New password again</span>
          <input name="again" type="password" autoComplete="new-password" required maxLength={200} className="field w-full" />
        </label>
        {differs && (
          <p role="alert" className="text-alarm">
            The two new passwords are not the same.
          </p>
        )}
        {change.error && <Failed error={change.error} />}
        {change.isSuccess && (
          <p role="status" className="text-leaf">
            Password changed. Your other browsers have been signed out, and your access tokens have ended.
          </p>
        )}
        <div>
          <Button type="submit" look="main" disabled={change.isPending}>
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
      <p className="mb-3 max-w-prose text-quiet">
        Use this if you left LocalOps open on another computer. It signs you out of every browser, this
        one included, and ends your access tokens.
      </p>
      {leave.error && <Failed error={leave.error} />}
      <Button disabled={leave.isPending} onClick={() => leave.mutate()}>
        Sign out everywhere
      </Button>
    </Section>
  );
}
