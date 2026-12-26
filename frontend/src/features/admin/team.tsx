"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { Button, ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { count, plain } from "@/lib/format";
import { useSession } from "@/lib/session";

export function TeamPage() {
  const { clientName, email } = useSession();
  const queries = useQueryClient();
  const end = useMutation({
    mutationFn: (id: string) => api.post<Schemas["SessionsEnded"]>(`/users/${id}/revoke-sessions`),
    onSuccess: () => queries.invalidateQueries({ queryKey: ["settings"] }),
  });
  const { data, error } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Schemas["SettingsOut"]>("/settings"),
  });
  if (error) return <ErrorState error={error} />;
  if (!data) return <Skeleton />;
  return (
    <>
      <PageHeader
        scope={false}
        title="Team and access"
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
                  <td>{user.role === "csm" ? "CSM" : plain(user.role)}</td>
                  <td>{user.clients.map(clientName).join(", ")}</td>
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
    </>
  );
}
