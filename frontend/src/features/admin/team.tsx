"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { Badge, Button, ErrorState, Section, Skeleton, TableBox, useToast } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { count, plain } from "@/lib/format";
import { useSession } from "@/lib/session";

/** What each role may do, as the API enforces it. */
const ROLES = [
  { role: "admin", name: "Admin", may: "Works with every client, decides on escalated items, connects Google and sees this page." },
  { role: "csm", name: "CSM", may: "Edits, approves, publishes and starts runs, for their own clients." },
  { role: "viewer", name: "Viewer", may: "Reads everything about their own clients, and changes nothing." },
];

export function TeamPage() {
  const { clientName, email } = useSession();
  const queries = useQueryClient();
  const toast = useToast();
  const end = useMutation({
    mutationFn: (id: string) => api.post<Schemas["SessionsEnded"]>(`/users/${id}/revoke-sessions`),
    onSuccess: () => {
      toast("Signed out of every browser, and the access tokens have ended.");
      return queries.invalidateQueries({ queryKey: ["settings"] });
    },
  });
  const { data, error, refetch } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Schemas["SettingsOut"]>("/settings"),
  });
  if (error)
    return (
      <>
        <PageHeader scope={false} title="Team & access" />
        <ErrorState error={error} retry={() => void refetch()} />
      </>
    );
  if (!data) return <Skeleton />;
  return (
    <>
      <PageHeader
        scope={false}
        title="Team & access"
        about="Who can sign in, and which clients they work with. People are added on the server, not here."
      />
      <Section title="People">
        {end.error && <ErrorState error={end.error} />}
        <TableBox>
          <table className="grid-table min-w-180">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Clients</th>
                <th className="num">Signed in</th>
                <th className="num">AI assistants</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {data.users.map((user) => (
                <tr key={user.email}>
                  <td className="font-semibold">{user.name}</td>
                  <td>{user.email}</td>
                  <td>
                    <Badge tone={user.role === "admin" ? "accent" : "neutral"}>{ROLES.find((one) => one.role === user.role)?.name ?? plain(user.role)}</Badge>
                  </td>
                  <td>{user.clients.length ? user.clients.map(clientName).join(", ") : <span className="text-muted">None</span>}</td>
                  <td className="num">{user.open_sessions ? count(user.open_sessions, "browser") : "No"}</td>
                  <td className="num">{user.open_tokens ? count(user.open_tokens, "access token") : "None"}</td>
                  <td>
                    {user.open_sessions + user.open_tokens > 0 && user.email !== email && (
                      <Button
                        look="link"
                        className="py-0!"
                        aria-label={`Sign out everywhere: ${user.name}`}
                        disabled={end.isPending}
                        onClick={() => end.mutate(user.id)}
                      >
                        Sign out everywhere
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Section>
      <Section title="What each role may do">
        <dl className="panel grid gap-x-6 gap-y-2.5 sm:grid-cols-[max-content_1fr]">
          {ROLES.map(({ role, name, may }) => (
            <div key={role} className="contents">
              <dt className="font-semibold">{name}</dt>
              <dd className="max-w-prose text-muted">{may}</dd>
            </div>
          ))}
        </dl>
      </Section>
    </>
  );
}
