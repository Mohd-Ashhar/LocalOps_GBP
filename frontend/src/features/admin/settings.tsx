"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Badge, ErrorState, Section, SegmentedControl, Skeleton, TableBox } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { count, plain, showTime } from "@/lib/format";
import { useSession } from "@/lib/session";

import { ReviewPolicy, RuleTables } from "./rules";

type Task = { model: string; effort: string; max_tokens: number };
type Price = { input: number; output: number; cache_read: number; cache_write: number };
type Models = { tasks: Record<string, Task>; prices: Record<string, Price>; run_budget_usd: number; total_budget_usd: number };

const RULES = [
  { name: "scoring", label: "Completeness score and severity", about: "How many points each detail of a listing earns, and how serious each issue is." },
  { name: "matching", label: "Matching and comparison", about: "When a Google listing counts as one of the client's locations." },
  { name: "review_policy", label: "Review decisions", about: "Which reviews are escalated, flagged, given to a person or answered in the standard way." },
  { name: "brands", label: "Brand rules", about: "What code checks in every text, for each client." },
  { name: "content", label: "Post schedule", about: "How far ahead posts are planned, and what they say." },
  { name: "evaluation", label: "Evaluation limits", about: "What has to hold before the AI's work is trusted." },
];

export function SettingsPage() {
  const { data, error, refetch } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Schemas["SettingsOut"]>("/settings"),
  });
  if (error)
    return (
      <>
        <PageHeader scope={false} title="Settings" />
        <ErrorState error={error} retry={() => void refetch()} />
      </>
    );
  if (!data) return <Skeleton />;
  const models = data.config.models as Models;
  return (
    <>
      <PageHeader
        scope={false}
        title="Settings"
        about="The rules live in files in the repository, so every change is reviewed and recorded. Here you can only read them."
      />

      <Section
        title="AI models"
        about={`A run stops calling Claude at $${models.run_budget_usd.toFixed(2)}, and all use stops at $${models.total_budget_usd.toFixed(2)} in total.`}
        aside={
          <Badge tone={data.ai_configured ? "success" : "warning"} icon={data.ai_configured ? "check" : "alert"}>
            {data.ai_configured ? "A Claude API key is set" : "No Claude API key, so only the listing audit can run"}
          </Badge>
        }
      >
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

      <Alerts alerts={data.alerts} />

      <Section title="Rules" about="Changing one is a change to its file, and it applies from the next run.">
        <div className="grid gap-2">
          {RULES.map(({ name, label, about }) => (
            <Rule key={name} label={label} about={about} rules={data.config[name] as Record<string, never>} policy={name === "review_policy"} />
          ))}
        </div>
      </Section>
    </>
  );
}

function Alerts({ alerts }: { alerts: Schemas["AlertsOut"] }) {
  const on = alerts.to.length > 0;
  const facts = [
    alerts.last_sent_at ? `The last email went out on ${showTime(alerts.last_sent_at)}.` : "No email has been sent yet.",
    alerts.waiting ? `${count(alerts.waiting, "email")} waiting to be sent.` : "",
  ];
  return (
    <Section
      title="Email alerts"
      about="An email when a review or a text is escalated. It names the client, the location and the kind of problem, never the review."
      aside={
        <Badge tone={!on || alerts.problem ? "warning" : "success"} icon={!on || alerts.problem ? "alert" : "check"}>
          {!on ? "Off, because ALERT_TO is empty" : alerts.problem ? "The latest email was not sent" : "On"}
        </Badge>
      }
    >
      {on && (
        <p>
          Sent to {alerts.to.join(", ")}. {facts.filter(Boolean).join(" ")}
        </p>
      )}
      {on && alerts.problem && <p className="mt-1 text-danger">{alerts.problem}</p>}
    </Section>
  );
}

function Rule({ label, about, rules, policy }: { label: string; about: string; rules: Record<string, never>; policy: boolean }) {
  const { clientName } = useSession();
  const [raw, setRaw] = useState(false);
  return (
    <details className="fold panel p-0!">
      <summary className="px-4 py-3">
        <span>
          {label}
          <span className="block font-normal text-muted">{about}</span>
        </span>
      </summary>
      <div className="border-t border-line p-4">
        <div className="mb-3 flex justify-end">
          <SegmentedControl
            label={`Show ${label.toLowerCase()} as`}
            value={raw ? "raw" : ""}
            choices={[
              { key: "", label: "Table" },
              { key: "raw", label: "Raw values" },
            ]}
            onChange={(key) => setRaw(key === "raw")}
          />
        </div>
        {raw ? (
          <pre className="overflow-x-auto rounded-md bg-subtle p-4 text-meta">{JSON.stringify(rules, null, 2)}</pre>
        ) : policy ? (
          <ReviewPolicy rules={rules} />
        ) : (
          <RuleTables rules={rules} names={clientName} />
        )}
      </div>
    </details>
  );
}
