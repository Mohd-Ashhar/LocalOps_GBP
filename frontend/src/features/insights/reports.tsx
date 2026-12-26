"use client";

import { Download } from "@/components/download";
import { PageHeader } from "@/components/page-header";
import { TableBox } from "@/components/ui";
import { useScope } from "@/lib/session";

const FILES: [string, string, string][] = [
  ["listing_audit.csv", "Listing issues", "One row per issue, with the value on Google, the correct value and what to do"],
  ["listing_scores.csv", "Completeness scores", "The score of every listing, and the points for each detail"],
  ["review_replies.csv", "Decisions and replies", "Decision, draft reply and reason for every review without a reply"],
  ["weekly_summary.csv", "Weekly summary", "Rating trend and the top three themes of each location"],
  ["post_plan.csv", "Four-week post plan", "Location, date, text and button of every planned post"],
  ["review_decisions_all.csv", "Decisions for every review", "Also for reviews that the client had already answered"],
  ["accepted_differences.csv", "Differences we accepted", "Where the listing is written differently but means the same, and why"],
  ["audit_advisories.csv", "Questions for the client", "What we noticed but cannot settle from the data"],
  ["post_exclusions.csv", "Posts left out", "Offers and locations without a post, and why"],
];

export function ReportsPage() {
  const { client } = useScope();
  return (
    <>
      <PageHeader title="Reports" about="Files for the client or for your own analysis. Each one holds the results of the latest run, and opens in Excel." />
      <TableBox>
        <table className="grid-table min-w-160">
          <thead>
            <tr>
              <th>Report</th>
              <th>What is in it</th>
              <th className="num">Download</th>
            </tr>
          </thead>
          <tbody>
            {FILES.map(([file, name, about]) => (
              <tr key={file}>
                <td className="font-semibold">{name}</td>
                <td className="text-muted">{about}</td>
                <td className="num">
                  <Download file={file} client={client}>
                    CSV
                    <span className="sr-only"> of {name}</span>
                  </Download>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </>
  );
}
