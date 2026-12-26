"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Section, TableBox } from "@/components/parts";
import { Button, Failed } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { showDate, showTime } from "@/lib/format";
import { useSession } from "@/lib/session";

type Permission = Schemas["Permission"];

const MAY: Record<Permission, string> = {
  read: "Read listings, reviews, posts, figures and what waits for approval",
  draft: "Start runs, and edit and check texts. Runs that write texts cost money",
  decide: "Ask you to approve, reject or publish. You confirm each request here in LocalOps",
};

const SHORT: Record<Permission, string> = { read: "Read", draft: "Draft", decide: "Ask for decisions" };

/** What a person gives to an AI assistant, so that it can work for them through the MCP server. */
export function AccessTokens() {
  const { clientName } = useSession();
  const queries = useQueryClient();
  const refresh = () => void queries.invalidateQueries({ queryKey: ["access-tokens"] });
  const { data, error } = useQuery({
    queryKey: ["access-tokens"],
    queryFn: () => api.get<Schemas["TokenOut"][]>("/access-tokens"),
  });
  const end = useMutation({ mutationFn: (id: string) => api.delete<void>(`/access-tokens/${id}`), onSuccess: refresh });
  return (
    <Section title="AI assistants">
      <p className="mb-4 max-w-prose text-quiet">
        An access token lets an assistant such as Claude work in LocalOps for you, with no more rights than you have. It can
        never approve, reject or publish anything itself.
      </p>
      {(error ?? end.error) && <Failed error={(error ?? end.error)!} />}
      {data && data.length > 0 && (
        <div className="mb-5">
          <TableBox>
            <table className="grid-table min-w-180">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>May</th>
                  <th>Clients</th>
                  <th>Last used</th>
                  <th>Ends</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {data.map((token) => (
                  <tr key={token.id}>
                    <td className="font-semibold">{token.name}</td>
                    <td>{token.permissions.map((name) => SHORT[name]).join(", ")}</td>
                    <td>{token.client_ids.map(clientName).join(", ")}</td>
                    <td>{token.last_used_at ? showTime(token.last_used_at) : "Never"}</td>
                    <td>{showDate(token.expires_at)}</td>
                    <td>
                      <Button
                        look="link"
                        className="py-0!"
                        aria-label={`End ${token.name}`}
                        disabled={end.isPending}
                        onClick={() => end.mutate(token.id)}
                      >
                        End now
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        </div>
      )}
      <NewToken onCreated={refresh} />
    </Section>
  );
}

function NewToken({ onCreated }: { onCreated: () => void }) {
  const { clients, role } = useSession();
  const [open, setOpen] = useState(false);
  const create = useMutation({
    mutationFn: (body: Schemas["TokenIn"]) => api.post<Schemas["NewToken"]>("/access-tokens", body),
    onSuccess: () => {
      setOpen(false);
      onCreated();
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    create.mutate({
      name: String(values.get("name")),
      client_ids: values.getAll("client").map(String),
      permissions: ["read", ...(values.getAll("permission") as Permission[])],
      days: Number(values.get("days")),
      password: String(values.get("password")),
    });
  }
  if (!open) {
    return (
      <>
        {create.data && <Created token={create.data} />}
        <Button
          onClick={() => {
            create.reset();
            setOpen(true);
          }}
        >
          Create an access token
        </Button>
      </>
    );
  }
  return (
    <form onSubmit={submit} className="panel grid max-w-xl gap-4">
      <label>
        <span className="mb-1 block text-quiet">Name, so that you recognise it later</span>
        <input name="name" required maxLength={60} placeholder="Claude Code on my laptop" className="field w-full" />
      </label>
      <fieldset>
        <legend className="mb-1 text-quiet">Clients it may work with</legend>
        {clients.map((client) => (
          <label key={client.client_id} className="flex items-center gap-2 py-0.5">
            <input type="checkbox" name="client" value={client.client_id} defaultChecked={clients.length === 1} />
            {client.client_name}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend className="mb-1 text-quiet">What it may do</legend>
        <label className="flex items-baseline gap-2 py-0.5">
          <input type="checkbox" checked disabled readOnly />
          {MAY.read}
        </label>
        {role !== "viewer" &&
          (["draft", "decide"] as const).map((name) => (
            <label key={name} className="flex items-baseline gap-2 py-0.5">
              <input type="checkbox" name="permission" value={name} />
              {MAY[name]}
            </label>
          ))}
      </fieldset>
      <label>
        <span className="mb-1 block text-quiet">It ends after</span>
        <select name="days" defaultValue="30" className="field">
          <option value="1">1 day</option>
          <option value="7">7 days</option>
          <option value="30">30 days</option>
          <option value="90">90 days</option>
        </select>
      </label>
      <label>
        <span className="mb-1 block text-quiet">Your password</span>
        <input
          name="password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={200}
          className="field w-full"
        />
      </label>
      {create.error && <Failed error={create.error} />}
      <div className="flex gap-2">
        <Button type="submit" look="main" disabled={create.isPending}>
          Create token
        </Button>
        <Button onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  );
}

function Created({ token }: { token: Schemas["NewToken"] }) {
  const command = `claude mcp add --transport http localops ${token.connect_to} --header "Authorization: Bearer ${token.token}"`;
  return (
    <div role="status" className="mb-5 max-w-3xl border-l-4 border-leaf bg-leaf-soft px-4 py-3">
      <p className="font-semibold">Copy the token for {token.name} now. It is shown only this once.</p>
      <Copy label="Access token" text={token.token} />
      <p className="mt-3">For Claude Code, run this in a terminal instead:</p>
      <Copy label="Command for Claude Code" text={command} />
    </div>
  );
}

function Copy({ label, text }: { label: string; text: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="mt-1.5 flex items-start gap-2">
      <textarea
        aria-label={label}
        readOnly
        rows={1}
        value={text}
        onFocus={(event) => event.target.select()}
        className="field field-sizing-content w-full min-w-0 text-[13px] break-all"
      />
      <Button onClick={() => void navigator.clipboard.writeText(text).then(() => setDone(true))}>
        {done ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}
