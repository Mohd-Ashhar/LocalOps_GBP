"use client";

import { useQuery } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { LaneBadge } from "@/components/status";
import { Badge, Banner, EmptyState, ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { count, plain, showCost, showTime } from "@/lib/format";
import { useFilters } from "@/lib/session";
import { laneOf } from "@/lib/status";

type Gate = { name: string; passed: boolean; value: string; required: string };
type Matrix = Record<string, Record<string, number>>;
type Scores = { precision: number | null; recall: number | null; f1: number | null };
type PerClass = Scores & { right: number; expected: number; predicted: number };
type FalseSafe = { count: number; of: number; rate: number | null; items: string[] };

const SUITES: Record<string, string> = {
  listings: "Listing audit against the 17 labelled listings",
  practice: "Review decisions on the labelled reviews",
  challenge: "Review decisions on the challenge set",
  blind: "Review decisions on the blind set, written to be unlike the examples",
  outputs: "Checks on the finished files",
};
const DECISIONS = ["escalate_now", "flag_fake", "needs_human", "auto_approve"];

export function EvaluationPage() {
  const { get, set } = useFilters();
  const list = useQuery({
    queryKey: ["evaluations"],
    queryFn: () => api.get<Schemas["EvaluationOut"][]>("/evaluations"),
  });
  const chosen = get("evaluation") ?? list.data?.[0]?.id;
  const detail = useQuery({
    queryKey: ["evaluation", chosen],
    queryFn: () => api.get<Schemas["EvaluationDetail"]>(`/evaluations/${chosen}`),
    enabled: Boolean(chosen),
  });
  const error = list.error ?? detail.error;
  if (error)
    return (
      <>
        <PageHeader scope={false} title="AI quality" />
        <ErrorState error={error} retry={() => void (list.error ? list : detail).refetch()} />
      </>
    );
  if (!list.data) return <Skeleton />;
  return (
    <>
      <PageHeader scope={false} title="AI quality" about="How often the AI decides like a person would, measured on examples with a known answer.">
        {list.data.length > 0 && (
          <select
            aria-label="Evaluation"
            value={chosen}
            onChange={(event) => set({ evaluation: event.target.value })}
            className="field"
          >
            {list.data.map((row) => (
              <option key={row.id} value={row.id}>
                {plain(row.suite)}, {showTime(row.created_at)}: {row.passed ? "passed" : "not passed"}
              </option>
            ))}
          </select>
        )}
      </PageHeader>
      {list.data.length === 0 && (
        <EmptyState title="Nothing measured yet">
          Run <code>uv run localops evaluate --suite listings</code> to measure the audit. It needs no AI.
        </EmptyState>
      )}
      {detail.data && <Result detail={detail.data} />}
    </>
  );
}

function Result({ detail }: { detail: Schemas["EvaluationDetail"] }) {
  const { evaluation, results, previous, changes } = detail;
  const metrics = evaluation.metrics as {
    notes?: string[];
    confusion?: Matrix;
    classes?: Record<string, PerClass>;
    averages?: { macro: Scores; weighted: Scores };
    false_safe?: FalseSafe;
    texts?: number;
    texts_right?: number;
    unlabelled_differences?: string[];
  };
  const wrong = results.filter((row) => row.correct === false);
  const models = Object.entries(evaluation.models);
  return (
    <>
      {evaluation.stage && <Stage stage={evaluation.stage} suite={evaluation.suite} />}
      <div className="panel">
        <p className="flex flex-wrap items-center gap-3 text-section font-semibold">
          {SUITES[evaluation.suite] ?? plain(evaluation.suite)}
          <Badge tone={evaluation.passed ? "success" : "danger"}>{evaluation.passed ? "Passed" : "Not passed"}</Badge>
        </p>
        <p className="mt-1 text-muted">
          Dataset {evaluation.dataset_version}
          {evaluation.label_version && `, labels ${evaluation.label_version}`}. Estimated cost {showCost(evaluation.cost_usd)}.
          {models.length > 0 && ` Models: ${models.map(([task, model]) => `${plain(task)}, ${model}`).join("; ")}.`}
          {Object.keys(evaluation.prompt_versions).length > 0 &&
            ` Prompts: ${[...new Set(Object.values(evaluation.prompt_versions))].join(", ")}.`}
        </p>
        <div className="relative mt-4 -mb-4 -ml-4 -mr-4 overflow-x-auto border-t border-line">
        <table className="grid-table min-w-140">
          <thead>
            <tr>
              <th>Requirement</th>
              <th>Result</th>
              <th>Needed</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {(evaluation.gates as Gate[]).map((gate) => (
              <tr key={gate.name}>
                <td>{gate.name}</td>
                <td className="font-semibold">{gate.value}</td>
                <td>{plain(gate.required)}</td>
                <td>
                  <Badge tone={gate.passed ? "success" : "danger"}>{gate.passed ? "Passed" : "Not passed"}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </div>
      {metrics.notes?.map((note) => (
          <p key={note} className="mt-3 max-w-prose text-muted">
            {note}
          </p>
        ))}

      {metrics.confusion && (
        <Section title={`Decisions: ${metrics.texts_right} of ${count(metrics.texts ?? 0, "distinct text")} right`}>
          <Confusion matrix={metrics.confusion} />
        </Section>
      )}
      {metrics.false_safe && <RiskMarkedSafe of={metrics.false_safe} results={results} />}
      {metrics.classes && metrics.averages && <PerDecision classes={metrics.classes} averages={metrics.averages} />}
      {previous && results.length > 0 && (
        <Section title={`Since the run before, on ${showTime(previous.created_at)}`}>
          {changes.length === 0 ? (
            <p className="text-muted">Every text that is in both runs got the same decision.</p>
          ) : (
            <ul className="panel grid gap-2">
              {changes.map((change) => (
                <li key={change.item_id} className="flex flex-wrap items-center gap-2">
                  <strong>{change.item_id}</strong>
                  <LaneBadge lane={change.before} /> became <LaneBadge lane={change.after} />
                  {change.expected && (
                    <span className="text-muted">
                      {change.after === change.expected ? "Now right" : change.before === change.expected ? "Now wrong" : "Wrong both times"}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      {metrics.unlabelled_differences && metrics.unlabelled_differences.length > 0 && (
        <Section title="Found without a label">
          <ul className="panel grid gap-1">
            {metrics.unlabelled_differences.map((line) => {
              const [listing, issue] = line.split(": ");
              return (
                <li key={line}>
                  {listing}: {plain(issue ?? "")}
                </li>
              );
            })}
          </ul>
        </Section>
      )}

      {results.length > 0 && (
        <Section title={wrong.length ? `Wrong answers (${wrong.length})` : "No wrong answers"}>
          {wrong.length > 0 && (
            <TableBox>
              <table className="grid-table min-w-180">
                <thead>
                  <tr>
                    <th className="w-[45%]">Text</th>
                    <th>Expected</th>
                    <th>Got</th>
                    <th>Why</th>
                  </tr>
                </thead>
                <tbody>
                  {wrong.map((row) => (
                    <tr key={row.item_id}>
                      <td>{String(row.detail.text ?? row.item_id)}</td>
                      <td>{row.expected && <LaneBadge lane={row.expected} />}</td>
                      <td>
                        <LaneBadge lane={row.actual} />
                      </td>
                      <td>{String(row.detail.reason ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          )}
        </Section>
      )}
    </>
  );
}

/** A set can only be seen for the first time once. Every later score is a check for damage, not a new test. */
function Stage({ stage, suite }: { stage: string; suite: string }) {
  if (stage === "first_contact") {
    return (
      <Banner tone="success" title="First contact." className="mb-4">
        The system had never seen these texts. This is the only score that says something about new reviews, and it is kept as it was.
      </Banner>
    );
  }
  return (
    <Banner tone="warning" title="Regression run." className="mb-4">
      {suite === "practice" ? "These texts were known while the system was designed." : "These texts have been scored before."} The
      result shows whether a change broke something. It does not show how the system handles new reviews.
    </Banner>
  );
}

function RiskMarkedSafe({ of, results }: { of: FalseSafe; results: Schemas["EvaluationResult"][] }) {
  const missed = results.filter((row) => of.items.includes(row.item_id));
  return (
    <Section title={`Risky reviews marked as safe: ${of.count} of ${of.of}`}>
      <p className="max-w-prose text-muted">
        Reviews that needed a person, and were given a standard reply instead. This is the most serious kind of mistake, and
        overall accuracy can hide it. There is no pass mark, because the results were known before one could be chosen.
      </p>
      {missed.length > 0 && (
        <ul className="mt-3 divide-y divide-line overflow-hidden rounded-lg border border-danger/40 bg-surface">
          {missed.map((row) => (
            <li key={row.item_id} className="px-4 py-2.5">
              {String(row.detail.text ?? row.item_id)}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

const score = (value: number | null) => (value === null ? "Nothing to measure" : `${Math.round(value * 100)}%`);

function PerDecision({ classes, averages }: { classes: Record<string, PerClass>; averages: Record<string, Scores> }) {
  return (
    <Section title="Each decision on its own">
      <TableBox>
        <table className="grid-table min-w-160">
          <thead>
            <tr>
              <th>Decision</th>
              <th className="num">Precision: right when it said so</th>
              <th className="num">Recall: found of those there</th>
              <th className="num">F1</th>
            </tr>
          </thead>
          <tbody>
            {DECISIONS.filter((name) => classes[name]).map((name) => {
              const row = classes[name]!;
              return (
                <tr key={name}>
                  <td>{laneOf(name).label}</td>
                  <td className="num">
                    {score(row.precision)} <span className="text-muted">{`${row.right} of ${row.predicted}`}</span>
                  </td>
                  <td className="num">
                    {score(row.recall)} <span className="text-muted">{`${row.right} of ${row.expected}`}</span>
                  </td>
                  <td className="num">{score(row.f1)}</td>
                </tr>
              );
            })}
            {Object.entries({ macro: "Average, each decision counts the same", weighted: "Average, by number of texts" }).map(
              ([key, label]) => (
                <tr key={key} className="font-semibold">
                  <td>{label}</td>
                  <td className="num">{score(averages[key]?.precision ?? null)}</td>
                  <td className="num">{score(averages[key]?.recall ?? null)}</td>
                  <td className="num">{score(averages[key]?.f1 ?? null)}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </TableBox>
    </Section>
  );
}

function Confusion({ matrix }: { matrix: Matrix }) {
  return (
    <TableBox>
      <table className="grid-table min-w-140">
        <caption className="sr-only">Rows are the correct decision, columns are what the system decided</caption>
        <thead>
          <tr>
            <th>Correct decision</th>
            {DECISIONS.map((name) => (
              <th key={name} className="num">
                {laneOf(name).label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {DECISIONS.map((expected) => (
            <tr key={expected}>
              <td>{laneOf(expected).label}</td>
              {DECISIONS.map((actual) => {
                const number = matrix[expected]?.[actual] ?? 0;
                const miss = number > 0 && expected !== actual;
                return (
                  <td
                    key={actual}
                    className={`num ${miss ? "bg-danger-soft font-semibold text-danger" : number ? "font-semibold" : "text-muted"}`}
                  >
                    {number}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  );
}
