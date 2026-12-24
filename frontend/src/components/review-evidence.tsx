import type { ReactNode } from "react";

import { Facts, Highlighted, Stars } from "@/components/facts";
import { LaneTag, Tag } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { plain, showDate } from "@/lib/format";

type Review = Schemas["ReviewDetail"];
/** Everything about one decision. Work items saved by an earlier version lack the risk and the trace. */
export type Decided = Pick<Review, "rating" | "text" | "author" | "posted_at" | "reason" | "theme" | "decided_by"> &
  Pick<Review, "evidence" | "signals"> &
  Partial<Pick<Review, "intents" | "risk_level" | "trace" | "model" | "prompt_version" | "language">>;

const DECIDED_BY: Record<string, string> = {
  rules: "Code rules, without AI",
  first_reading: "One AI reading",
  second_opinion: "A second, more careful AI reading",
  failure: "The AI could not read it, so a person decides",
};
const TASKS: Record<string, string> = { classify_review: "First reading", second_opinion: "Second reading" };

export const RiskTag = ({ level }: { level: string }) => (
  <Tag tone={level === "high" ? "alarm" : level === "medium" ? "pulp" : "quiet"}>{plain(level)} risk</Tag>
);

export function ReviewEvidence({ of }: { of: Decided }) {
  const phrases = [...of.evidence.map((item) => item.quote), ...of.signals.map((item) => item.matched)];
  return (
    <>
      <p className="flex flex-wrap items-baseline gap-x-3 text-quiet">
        <Stars rating={of.rating} />
        {of.author}, {showDate(of.posted_at)}
      </p>
      <blockquote className="mt-2 text-lg leading-relaxed">
        {of.text ? (
          <Highlighted text={of.text} phrases={phrases} />
        ) : (
          <span className="text-quiet">Rating only, no text</span>
        )}
      </blockquote>
      <Facts
        rows={[
          ["Why", of.reason],
          ["About", of.intents?.length ? of.intents.map(plain).join(", ") : "Nothing clear"],
          ["Theme", plain(of.theme)],
          ...(of.risk_level ? [["Risk", <RiskTag key="risk" level={of.risk_level} />] as [string, ReactNode]] : []),
          ["Decided by", DECIDED_BY[of.decided_by] ?? of.decided_by],
        ]}
      />
    </>
  );
}

/** The way to the decision: what the rules found, what each reading said, and where they disagreed. */
export function HowDecided({ of }: { of: Decided }) {
  const { readings = [], doubts = [], conflict = null } = of.trace ?? {};
  return (
    <div className="grid gap-4">
      {conflict && <p className="bg-pulp-soft px-3 py-2 text-pulp-ink">{conflict}.</p>}
      <div>
        <h4 className="font-semibold">Words the rules know</h4>
        {of.signals.length === 0 && <p className="text-quiet">None in this review.</p>}
        <ul>
          {of.signals.map((signal) => (
            <li key={signal.intent}>
              &ldquo;{signal.matched}&rdquo; can mean {plain(signal.intent).toLowerCase()}.{" "}
              <span className="text-quiet">
                {signal.strength === "strong" ? "A strong sign: the AI cannot lower it." : "A weak sign: a reason to read again."}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h4 className="font-semibold">AI readings</h4>
        {readings.length === 0 && (
          <p className="text-quiet">
            {of.decided_by === "rules" ? "None. There was no text to read." : "The separate readings were not kept for this run."}
            {of.model && ` Model ${of.model}, prompt ${of.prompt_version}.`}
          </p>
        )}
        <ol className="grid gap-3">
          {readings.map((reading) => (
            <li key={reading.task} className="border-l-2 border-line pl-3">
              <p className="flex flex-wrap items-center gap-2">
                <strong>{TASKS[reading.task] ?? plain(reading.task)}</strong>
                {reading.decision ? <LaneTag lane={reading.decision} /> : <Tag tone="pulp">No clear intent</Tag>}
              </p>
              <p>{reading.summary}</p>
              <p className="text-quiet">
                {reading.intents.map(plain).join(", ") || "Nothing clear"}.{" "}
                {reading.certainty === "unclear" ? `Unsure${reading.uncertainty_reason ? `: ${reading.uncertainty_reason.replace(/\.$/, "")}` : ""}.` : "Sure."}
              </p>
              <p className="text-[13px] text-quiet">
                {reading.model}, prompt {reading.prompt_version}
              </p>
            </li>
          ))}
        </ol>
      </div>
      {doubts.length > 0 && <p className="text-quiet">Read a second time because {doubts.join("; ")}.</p>}
    </div>
  );
}
