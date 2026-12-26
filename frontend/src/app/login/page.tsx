"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Mark } from "@/components/mark";
import { Button } from "@/components/ui";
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
    <main className="grid min-h-dvh md:grid-cols-[5fr_7fr]">
      <div className="on-rind flex flex-col justify-between gap-10 bg-rind p-8 text-white md:p-12">
        <Mark />
        <p className="max-w-[18ch] font-display text-4xl leading-[1.1] font-medium md:text-5xl">
          Nothing goes live until you approve it.
        </p>
        <p className="max-w-prose text-white/75">
          Listing fixes, review replies and posts for Passionfruit&rsquo;s clients.
        </p>
      </div>
      <form onSubmit={signIn} className="flex w-full max-w-md flex-col justify-center gap-4 p-8 md:p-12">
        <h1 className="mb-2 text-[28px] font-semibold tracking-tight">Sign in</h1>
        <label>
          <span className="mb-1 block text-quiet">Email</span>
          <input name="email" type="email" autoComplete="username" required className="field w-full" />
        </label>
        <label>
          <span className="mb-1 block text-quiet">Password</span>
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
            className="field w-full"
          />
        </label>
        {error && (
          <p role="alert" className="text-alarm">
            {error}
          </p>
        )}
        <Button type="submit" look="main" disabled={busy} className="mt-2 self-start">
          Sign in
        </Button>
      </form>
    </main>
  );
}
