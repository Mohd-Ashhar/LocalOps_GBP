"use client";

import { useQuery } from "@tanstack/react-query";

import { Section, TableBox } from "@/components/parts";
import { Empty, Failed, LaneTag, Loading, PageHead, Tag } from "@/components/ui";
import { api, type Schemas } from "@/lib/api";
import { count, LANES, plain, showCost, showTime } from "@/lib/format";
import { useFilters } from "@/lib/session";

type Gate = { name: string; passed: boolean; value: string; required: string };
type Matrix = Record<string, Record<string, number>>;

const SUITES: Record<string, string> = {
  listings: "Listing audit against the 17 labelled listings",
  practice: "Review decisions on the labelled reviews",
  challenge: "Review decisions on the challenge set",
  outputs: "Checks on the finished files",
};
const DECISIONS = ["escalate_now", "flag_fake", "needs_human", "auto_approve"];

export default function EvaluationPage() {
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
  if (error) return <Failed error={error} />;
  if (!list.data) return <Loading />;
  return (
    <>
      <PageHead title="Evaluation">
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
      </PageHead>
      {list.data.length === 0 && (
        <Empty title="Nothing measured yet">
          Run <code>uv run localops evaluate --suite listings</code> to measure the audit. It needs no AI.
        </Empty>
      )}
      {detail.data && <Result detail={detail.data} />}
    </>
  );
}

function Result({ detail }: { detail: Schemas["EvaluationDetail"] }) {
  const { evaluation, results } = detail;
  const metrics = evaluation.metrics as {
    notes?: string[];
    confusion?: Matrix;
    texts?: number;
    texts_right?: number;
    unlabelled_differences?: string[];
  };
  const wrong = results.filter((row) => row.correct === false);
  const models = Object.entries(evaluation.models);
  return (
    <>
      <div className="panel">
        <p className="flex flex-wrap items-center gap-3 text-lg font-semibold">
          {SUITES[evaluation.suite] ?? plain(evaluation.suite)}
          <Tag tone={evaluation.passed ? "leaf" : "alarm"}>{evaluation.passed ? "Passed" : "Not passed"}</Tag>
        </p>
        <p className="mt-1 text-quiet">
          Dataset {evaluation.dataset_version}. Estimated cost {showCost(evaluation.cost_usd)}.
          {models.length > 0 && ` Models: ${models.map(([task, model]) => `${plain(task)}, ${model}`).join("; ")}.`}
        </p>
        <table className="grid-table mt-5">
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
                  <Tag tone={gate.passed ? "leaf" : "alarm"}>{gate.passed ? "Passed" : "Not passed"}</Tag>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {metrics.notes?.map((note) => (
          <p key={note} className="mt-3 max-w-prose text-quiet">
            {note}
          </p>
        ))}
      </div>

      {metrics.confusion && (
        <Section title={`Decisions: ${metrics.texts_right} of ${count(metrics.texts ?? 0, "distinct text")} right`}>
          <Confusion matrix={metrics.confusion} />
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
                      <td>{row.expected && <LaneTag lane={row.expected} />}</td>
                      <td>
                        <LaneTag lane={row.actual} />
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
                {LANES[name]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {DECISIONS.map((expected) => (
            <tr key={expected}>
              <td>{LANES[expected]}</td>
              {DECISIONS.map((actual) => {
                const number = matrix[expected]?.[actual] ?? 0;
                const miss = number > 0 && expected !== actual;
                return (
                  <td
                    key={actual}
                    className={`num ${miss ? "bg-alarm-soft font-semibold text-alarm" : number ? "font-semibold" : "text-quiet"}`}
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
