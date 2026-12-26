"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Mark } from "@/components/mark";
import { Banner, Button, Field } from "@/components/ui";
import { api } from "@/lib/api";

/** The page they wanted before signing in. An address on another website is ignored. The whole address goes to the
 * router, because a path that starts with two slashes would be read as another website after all. */
function whereTo(): string {
  const { origin, search } = window.location;
  const next = URL.parse(new URLSearchParams(search).get("next") ?? "/", origin);
  return next?.origin === origin ? next.href : "/";
}

export default function LoginPage() {
  const router = useRouter();
  const queries = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/login", { email: form.get("email"), password: form.get("password") });
      queries.clear();
      router.replace(whereTo());
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh content-center justify-items-center gap-6 bg-subtle px-4 py-10">
      <Mark />
      <form onSubmit={signIn} className="panel grid w-full max-w-sm gap-4 p-6!">
        <div>
          <h1 className="text-title tracking-tight">Sign in</h1>
          <p className="mt-0.5 text-muted">Nothing goes live until you approve it.</p>
        </div>
        <Field label="Email">
          <input name="email" type="email" autoComplete="username" required autoFocus className="field w-full" />
        </Field>
        <Field label="Password">
          <input name="password" type="password" autoComplete="current-password" required className="field w-full" />
        </Field>
        {error && (
          <Banner tone="danger" role="alert">
            {error}
          </Banner>
        )}
        <Button type="submit" look="primary" busy={busy}>
          Sign in
        </Button>
      </form>
      <p className="max-w-sm text-center text-meta text-muted">Listing fixes, review replies and posts for Passionfruit&rsquo;s clients.</p>
    </main>
  );
}
