"use client";

import { useQuery } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { plain } from "@/lib/format";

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

export function SettingsPage() {
  const { data, error } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Schemas["SettingsOut"]>("/settings"),
  });
  if (error) return <ErrorState error={error} />;
  if (!data) return <Skeleton />;
  const models = data.config.models as Models;
  return (
    <>
      <PageHeader
        scope={false}
        title="Settings"
        about="The rules live in files in the repository, so every change is reviewed and recorded. Here you can only read them."
      />

      <Section title="AI models">
        <p className="mb-3 text-muted">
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
              <pre className="mt-2 overflow-x-auto rounded-md bg-subtle p-4 text-meta ">
                {JSON.stringify(data.config[name], null, 2)}
              </pre>
            </details>
          ))}
        </div>
      </Section>
    </>
  );
}
