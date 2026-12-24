"use client";

import { useQuery } from "@tanstack/react-query";

import { Section, TableBox } from "@/components/parts";
import { Failed, Loading, PageHead } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { plain } from "@/lib/format";
import { useSession } from "@/lib/session";

type Task = { model: string; effort: string; max_tokens: number };
type Price = { input: number; output: number; cache_read: number; cache_write: number };
type Models = { tasks: Record<string, Task>; prices: Record<string, Price>; run_budget_usd: number; total_budget_usd: number };

const RULES: Record<string, string> = {
  scoring: "Completeness score and severity",
  matching: "Matching and comparison",
  review_policy: "Review decisions",
  brands: "Brand rules",
  content: "Post schedule",
  evaluation: "Evaluation limits",
};

export default function SettingsPage() {
  const { clientName } = useSession();
  const { data, error } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Schemas["SettingsOut"]>("/settings"),
  });
  if (error) return <Failed error={error} />;
  if (!data) return <Loading />;
  const models = data.config.models as Models;
  return (
    <>
      <PageHead title="Settings" />
      <p className="-mt-2 max-w-prose text-quiet">
        Read only. The rules live in files in the repository, so every change is reviewed and recorded.
      </p>

      <Section title="People">
        <TableBox>
          <table className="grid-table min-w-140">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Clients</th>
              </tr>
            </thead>
            <tbody>
              {data.users.map((user) => (
                <tr key={user.email}>
                  <td className="font-semibold">{user.name}</td>
                  <td>{user.email}</td>
                  <td>{user.role === "csm" ? "CSM" : plain(user.role)}</td>
                  <td>{user.clients.map(clientName).join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Section>

      <Section title="AI models">
        <p className="mb-3 text-quiet">
          {data.ai_configured ? "A Claude API key is set." : "No Claude API key is set, so only the listing audit can run."}{" "}
          A run stops calling Claude at ${models.run_budget_usd.toFixed(2)}, and all use stops at $
          {models.total_budget_usd.toFixed(2)} in total.
        </p>
        <TableBox>
          <table className="grid-table min-w-160">
            <thead>
              <tr>
                <th>Task</th>
                <th>Model</th>
                <th>Effort</th>
                <th className="num">Input, per million tokens</th>
                <th className="num">Output, per million tokens</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(models.tasks).map(([name, task]) => (
                <tr key={name}>
                  <td>{plain(name)}</td>
                  <td>{task.model}</td>
                  <td>{plain(task.effort)}</td>
                  <td className="num">${models.prices[task.model]?.input.toFixed(2)}</td>
                  <td className="num">${models.prices[task.model]?.output.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Section>

      <Section title="Rules">
        <div className="panel grid gap-3">
          {Object.entries(RULES).map(([name, label]) => (
            <details key={name}>
              <summary className="font-semibold">{label}</summary>
              <pre className="mt-2 overflow-x-auto rounded-md bg-paper p-4 text-[13px] leading-relaxed">
                {JSON.stringify(data.config[name], null, 2)}
              </pre>
            </details>
          ))}
        </div>
      </Section>
    </>
  );
}
