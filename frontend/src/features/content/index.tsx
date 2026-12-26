"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Download } from "@/components/download";
import { PageHeader } from "@/components/page-header";
import { CheckWarning, StateBadge } from "@/components/status";
import { Badge, EmptyState, ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import { RunChecks } from "@/features/runs/start";
import { Questions } from "@/features/listings/questions";
import { api, query, type Schemas } from "@/lib/api";
import { addDays, area, count, plain, showDate, showWeekday } from "@/lib/format";
import { useFilters, useSession } from "@/lib/session";

type Post = Schemas["CalendarPost"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function ContentPage() {
  const { get, set } = useFilters();
  const { clientName } = useSession();
  const client = get("client");
  const { data, error, refetch } = useQuery({
    queryKey: ["content", client],
    queryFn: () => api.get<Schemas["ContentPage"]>(`/content${query({ client_id: client })}`),
  });
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;

  const byDay = new Map<string, Post[]>();
  for (const post of data.posts) byDay.set(post.post_date, [...(byDay.get(post.post_date) ?? []), post]);
  const dates = [...byDay.keys()].sort();
  const day = get("day") ?? dates[0] ?? null;

  return (
    <>
      <PageHeader title="Content calendar">
        <Download file="post_plan.csv" client={client}>
          Download the post plan
        </Download>
        <Download file="post_exclusions.csv" client={client}>
          Download what was left out
        </Download>
      </PageHeader>
      {dates.length === 0 ? (
        <EmptyState title="No posts planned yet" icon="calendar" action={<RunChecks />}>
          A run that includes content plans four weeks of posts from the client's offers.
        </EmptyState>
      ) : (
        <>
          <Calendar byDay={byDay} first={dates[0]!} last={dates.at(-1)!} chosen={day} onChoose={(key) => set({ day: key })} />
          {day && <DayList day={day} posts={byDay.get(day) ?? []} client={client} />}
        </>
      )}

      <Section title="Offers">
        <TableBox>
          <table className="grid-table min-w-180">
            <thead>
              <tr>
                <th>Offer</th>
                <th className="w-[40%]">Terms, exactly as the client wrote them</th>
                <th>Runs</th>
                <th>Days</th>
                <th className="num">Locations</th>
                <th className="num">Posts</th>
              </tr>
            </thead>
            <tbody>
              {data.offers.map((offer) => (
                <tr key={offer.offer_id}>
                  <td className="font-semibold">{offer.title}</td>
                  <td>{offer.details}</td>
                  <td>
                    {showDate(offer.start_date)}
                    {offer.end_date !== offer.start_date && ` to ${showDate(offer.end_date)}`}
                  </td>
                  <td>{offer.allowed_days.length === 7 ? "Every day" : offer.allowed_days.map(plain).join(", ")}</td>
                  <td className="num">{offer.location_ids.length}</td>
                  <td className="num">{data.posts.filter((post) => post.offer_id === offer.offer_id).length}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Section>

      {data.exclusions.length > 0 && (
        <Section title="Left out, and why">
          <TableBox>
            <table className="grid-table min-w-120">
              <thead>
                <tr>
                  <th>Offer</th>
                  <th>Location</th>
                  <th>Week</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {data.exclusions.map((row, index) => (
                  <tr key={index}>
                    <td>{row.offer_id ?? "Any"}</td>
                    <td>{row.location_id ?? `All of ${clientName(row.client_id)}`}</td>
                    <td>{row.week ?? "All"}</td>
                    <td>{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        </Section>
      )}
      {data.advisories.length > 0 && <Questions rows={data.advisories} />}
    </>
  );
}

function Calendar({
  byDay,
  first,
  last,
  chosen,
  onChoose,
}: {
  byDay: Map<string, Post[]>;
  first: string;
  last: string;
  chosen: string | null;
  onChoose: (day: string) => void;
}) {
  const offsetFromMonday = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7;
  const days: string[] = [];
  for (let day = addDays(first, -offsetFromMonday); day <= last || days.length % 7; day = addDays(day, 1)) days.push(day);
  return (
    <div className="overflow-x-auto">
      <div role="group" aria-label="Calendar" className="grid min-w-200 grid-cols-7 gap-px overflow-hidden rounded-md bg-line">
        {WEEKDAYS.map((name) => (
          <div key={name} aria-hidden className="bg-subtle px-3 py-1.5 text-muted">
            {name}
          </div>
        ))}
        {days.map((day) => {
          const posts = byDay.get(day) ?? [];
          const offers = new Map<string, number>();
          for (const post of posts) offers.set(post.offer_title, (offers.get(post.offer_title) ?? 0) + 1);
          if (!posts.length) {
            return (
              <div key={day} className="min-h-24 bg-subtle px-3 py-2 text-muted">
                {showWeekday(day).replace(/^\w+,? /, "")}
              </div>
            );
          }
          const open = day === chosen;
          return (
            <button
              key={day}
              type="button"
              aria-pressed={open}
              onClick={() => onChoose(day)}
              className={`min-h-24 px-3 py-2 text-left align-top ${open ? "bg-accent text-white" : "bg-white hover:bg-accent-soft"}`}
            >
              <span className="block font-semibold">{showWeekday(day).replace(/^\w+,? /, "")}</span>
              {[...offers].map(([title, number]) => (
                <span key={title} className={`mt-1 block text-meta leading-snug ${open ? "text-white/85" : "text-muted"}`}>
                  {title}, {count(number, "post")}
                </span>
              ))}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function DayList({ day, posts, client }: { day: string; posts: Post[]; client: string | null }) {
  return (
    <Section title={`${showWeekday(day)}: ${count(posts.length, "post")}`}>
      <ul className="grid gap-px overflow-hidden rounded-md bg-line lg:grid-cols-2">
        {posts.map((post) => (
          <li key={post.work_item_id} className="bg-white px-5 py-4">
            <p className="flex flex-wrap items-center gap-2">
              <Link
                href={`/approvals${query({ client, type: "posts", item: post.work_item_id })}`}
                className="font-semibold underline underline-offset-3"
              >
                {post.offer_title}, {area(post.location_name)}
              </Link>
              <StateBadge of={post} />
              {post.needs_confirmation && <Badge tone="warning">Confirm first</Badge>}
              {!post.status.startsWith("PUBLISH") && <CheckWarning of={post} />}
            </p>
            <p className="mt-1.5 max-w-prose">{post.text || <span className="text-muted">No draft yet</span>}</p>
            <p className="mt-1 text-muted">Button: {post.cta}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}
