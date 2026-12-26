import { Banner, Button, Icon } from "@/components/ui";
import type { ItemDetail, Problem } from "@/lib/api";
import {  } from "@/lib/format";
import { checkOf } from "@/lib/status";

const isFault = (problem: Problem) => problem.code !== "not_checked";

const Problems = ({ problems }: { problems: Problem[] }) => (
  <Banner tone="danger" title={problems.length === 1 ? "One problem to fix" : `${problems.length} problems to fix`}>
    <ul className="grid gap-1">
      {problems.map((problem) => (
        <li key={problem.code + problem.message}>{problem.message}</li>
      ))}
    </ul>
  </Banner>
);

/** What the quick checks say about a text that is not saved yet. */
export function DraftCheck({ problems, note, busy }: { problems: Problem[]; note: string | null; busy: boolean }) {
  if (busy) return <p className="text-muted">Checking</p>;
  if (problems.length) return <Problems problems={problems} />;
  return <p className="text-muted">Passes the quick checks. {note && `${note}.`}</p>;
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
      <p className="flex items-center gap-1.5 text-success">
        <Icon name="check" />
        Passes every check
      </p>
    ) : (
      <p className="text-warning">Not checked by AI. An admin read this text and accepted it as it is.</p>
    );
  }
  return (
    <Banner tone="warning" title={item.outdated ? "The rules changed" : checkOf(item).label}>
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
    </Banner>
  );
}
