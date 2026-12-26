import type { ReactNode } from "react";

import { LaneBadge } from "@/components/status";
import { TableBox } from "@/components/ui";
import { plain } from "@/lib/format";
import { laneOf } from "@/lib/status";

type Value = string | number | boolean | null | Value[] | { [key: string]: Value };
type Rules = { [key: string]: Value };

/** What the shorter names in the files mean. A name that is missing here is shown as it is written there. */
const NAMES: Record<string, string> = {
  graded: "Points for each detail",
  pass_fail: "Points for being there at all",
  min_photos: "Photos needed",
  max_photo_age_days: "Newest photo no older than, in days",
  severity: "How serious each issue is",
  matched_min_signals: "Details that must agree for a match",
  rival_max_signals: "Details that may agree with another location",
  ambiguous_min_signals: "Fewer agreeing details than this means no match",
  spelling_variants: "Spellings that mean the same",
  abbreviations: "Abbreviations that mean the same",
  max_emojis: "Emojis allowed",
  use_first_name: "Greets people by first name",
  allowed_numbers: "Figures a text may name",
  topics_only_when_relevant: "Topics only for reviews about them",
  reply_max_characters: "Longest reply, in characters",
  weeks: "Weeks planned ahead",
  include_locations_without_listing: "Plans posts for locations without a listing",
  ending_soon_days: "Days before the end that count as ending soon",
  post_max_characters: "Longest post, in characters",
  post_target_characters: "Length aimed at, in characters",
  angles: "What each post concentrates on",
  openings: "Ways to start a post",
  cta_by_kind: "Button for each kind of post",
  cta_always: "Buttons a person may always choose",
  as_of: "Measured on this date",
  default: "Everyone else",
};
const nameOf = (key: string, names?: (key: string) => string) => NAMES[key] ?? names?.(key) ?? plain(key);
const isGroup = (value: Value): value is Rules => typeof value === "object" && value !== null && !Array.isArray(value);

function said(value: Value): ReactNode {
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (value === null || (Array.isArray(value) && value.length === 0) || (isGroup(value) && Object.keys(value).length === 0)) return <span className="text-muted">None</span>;
  if (Array.isArray(value)) return value.every((one) => String(one).length < 24) ? value.join(", ") : <List of={value} />;
  if (isGroup(value)) return <List of={Object.entries(value).map(([key, one]) => `${nameOf(key)}: ${Array.isArray(one) ? one.join(", ") : String(one)}`)} />;
  return String(value);
}
const List = ({ of }: { of: Value[] }) => (
  <ul className="grid gap-0.5">
    {of.map((one) => (
      <li key={String(one)}>{String(one)}</li>
    ))}
  </ul>
);

/** Any rule file as tables: its single values first, then one table for each group. */
export function RuleTables({ rules, names }: { rules: Rules; names?: (key: string) => string }) {
  const single = Object.entries(rules).filter(([, value]) => !isGroup(value));
  const groups = Object.entries(rules).filter((one): one is [string, Rules] => isGroup(one[1]));
  return (
    <div className="grid gap-5">
      {single.length > 0 && <Table rows={single} />}
      {groups.map(([key, group]) => (
        <div key={key}>
          <h4 className="mb-2">{nameOf(key, names)}</h4>
          <Table rows={Object.entries(group)} severity={key === "severity"} />
        </div>
      ))}
    </div>
  );
}

const Table = ({ rows, severity }: { rows: [string, Value][]; severity?: boolean }) => (
  <TableBox>
    <table className="grid-table">
      <tbody>
        {rows.map(([key, value]) => (
          <tr key={key}>
            <td className="w-1/2 font-medium">{nameOf(key)}</td>
            <td>{severity ? <LaneBadge lane={String(value)} /> : said(value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </TableBox>
);

/** What each kind of content in a review leads to. The three lists of the file become one table. */
export function ReviewPolicy({ rules }: { rules: Rules }) {
  const decisions = (rules.decisions ?? {}) as Record<string, string>;
  const risk = (rules.risk ?? {}) as Record<string, string>;
  const themes = (rules.themes ?? {}) as Record<string, string>;
  return (
    <>
      <p className="mb-3 text-muted">When a review holds more than one of these, the most urgent decision and the most serious risk count.</p>
      <TableBox>
        <table className="grid-table min-w-140">
          <thead>
            <tr>
              <th>What is in the review</th>
              <th>Decision</th>
              <th>Risk</th>
              <th>Theme</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(decisions).map(([key, decision]) => (
              <tr key={key}>
                <td className="font-medium">{plain(key)}</td>
                <td>
                  <LaneBadge lane={decision} />
                </td>
                <td>{risk[key] ? laneOf(risk[key]).label : ""}</td>
                <td>{themes[key] ? plain(themes[key]) : <span className="text-muted">Chosen by the AI</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </>
  );
}
