import { Button } from "@/components/ui";
import type { ItemDetail, Problem } from "@/lib/api";
import { CHECKS } from "@/lib/format";

const isFault = (problem: Problem) => problem.code !== "not_checked";

const Problems = ({ problems }: { problems: Problem[] }) => (
  <div className="border-l-4 border-alarm bg-alarm-soft px-3 py-2">
    <p className="font-semibold">{problems.length === 1 ? "One problem to fix" : `${problems.length} problems to fix`}</p>
    <ul className="grid gap-1">
      {problems.map((problem) => (
        <li key={problem.code + problem.message}>{problem.message}</li>
      ))}
    </ul>
  </div>
);

/** What the quick checks say about a text that is not saved yet. */
export function DraftCheck({ problems, note, busy }: { problems: Problem[]; note: string | null; busy: boolean }) {
  if (busy) return <p className="text-quiet">Checking</p>;
  if (problems.length) return <Problems problems={problems} />;
  return <p className="text-quiet">Passes the quick checks. {note && `${note}.`}</p>;
}

/** The result that decides whether the saved text can be approved. */
export function SavedCheck({
  detail,
  busy,
  onRecheck,
  onAccept,
}: {
  detail: ItemDetail;
  busy: boolean;
  onRecheck: () => void;
  onAccept: () => void;
}) {
  const { item, problems, allowed_actions: allowed } = detail;
  if (item.check === "failed" && !item.outdated) return <Problems problems={problems.filter(isFault)} />;
  if (!detail.blocked) {
    return item.check === "passed" ? (
      <p className="text-leaf">Passes every check</p>
    ) : (
      <p className="text-pulp-ink">Not checked by AI. An admin read this text and accepted it as it is.</p>
    );
  }
  return (
    <div className="border-l-4 border-pulp bg-pulp-soft px-3 py-2 text-pulp-ink">
      <p className="font-semibold">{item.outdated ? "The rules changed" : CHECKS[item.check]}</p>
      {item.outdated && <p>The rules or facts for this text have changed since it was checked.</p>}
      {item.check === "pending" && <p>The text is saved. Its check has not finished yet.</p>}
      {item.check === "not_checked" && problems.map((problem) => <p key={problem.message}>{problem.message}.</p>)}
      {allowed.includes("recheck") && (
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button disabled={busy} onClick={onRecheck}>
            {busy ? "Checking" : "Check again"}
          </Button>
          {allowed.includes("accept_unchecked") && (
            <Button look="link" disabled={busy} onClick={onAccept}>
              Accept without the check
            </Button>
          )}
          {item.check === "not_checked" && !allowed.includes("accept_unchecked") && (
            <span>Only an admin can accept it without the check.</span>
          )}
        </div>
      )}
    </div>
  );
}
