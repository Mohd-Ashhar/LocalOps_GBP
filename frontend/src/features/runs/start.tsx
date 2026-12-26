"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button, Choice, Dialog, ErrorState, Field, useToast } from "@/components/ui";
import { api, query, type Run, type Schemas } from "@/lib/api";
import { useScope, useSession } from "@/lib/session";

const PARTS = [
  { key: "listings", label: "Listings", ai: false, help: "Compares every Google listing with the client's official details. No AI, no cost." },
  { key: "reviews", label: "Reviews", ai: true, help: "Reads reviews, decides how urgent each is, and drafts replies. Uses Claude." },
  { key: "content", label: "Content", ai: true, help: "Plans four weeks of posts from the client's offers. Uses Claude." },
];

/** Starts a run from anywhere. Viewers do not see it, and the API would refuse them too. */
export function RunChecks({ look = "secondary" }: { look?: "primary" | "secondary" }) {
  const me = useSession();
  const [open, setOpen] = useState(false);
  if (me.role === "viewer" || me.clients.length === 0) return null;
  return (
    <>
      <Button look={look} icon="play" onClick={() => setOpen(true)}>
        Run checks
      </Button>
      <Dialog open={open} title="Run checks for a client" onClose={() => setOpen(false)}>
        <StartRun onDone={() => setOpen(false)} />
      </Dialog>
    </>
  );
}

function StartRun({ onDone }: { onDone: () => void }) {
  const me = useSession();
  const router = useRouter();
  const toast = useToast();
  const queries = useQueryClient();
  const { client } = useScope();
  const system = useQuery({ queryKey: ["system"], queryFn: () => api.get<Schemas["SystemStatus"]>("/system") });
  const noAi = system.data?.ai_configured === false;
  const start = useMutation({
    mutationFn: (body: Schemas["RunIn"]) => api.post<Run>("/runs", body),
    onSuccess: (run) => {
      void queries.invalidateQueries({ queryKey: ["runs"] });
      onDone();
      toast("The run has started. New proposals will appear in the approval queue.");
      router.push(`/runs${query({ client, run: run.id })}`);
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    start.mutate({
      client_id: String(form.get("client")),
      as_of: String(form.get("as_of")),
      parts: form.getAll("parts") as Schemas["RunIn"]["parts"],
    });
  }
  return (
    <form onSubmit={submit} aria-label="Start a run" className="mt-3 grid gap-4">
      <p className="text-muted">A run proposes changes for approval. It never overwrites a decision that someone already made.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Client">
          <select name="client" defaultValue={client ?? me.clients[0]?.client_id} className="field w-full">
            {me.clients.map((c) => (
              <option key={c.client_id} value={c.client_id}>
                {c.client_name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="As of" help="The day to treat as today">
          <input type="date" name="as_of" required defaultValue={new Date().toLocaleDateString("en-CA")} className="field w-full" />
        </Field>
      </div>
      <fieldset className="grid gap-3">
        <legend className="mb-2 font-medium">What to check</legend>
        {PARTS.map((part) => (
          <Choice
            key={`${part.key}${noAi}`}
            name="parts"
            value={part.key}
            label={part.label}
            help={part.ai && noAi ? "Needs a Claude API key, which is not set on this server." : part.help}
            defaultChecked={!(part.ai && noAi)}
            disabled={part.ai && noAi}
          />
        ))}
      </fieldset>
      {start.error && <ErrorState error={start.error} />}
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>Cancel</Button>
        <Button type="submit" look="primary" busy={start.isPending}>
          Start run
        </Button>
      </div>
    </form>
  );
}
