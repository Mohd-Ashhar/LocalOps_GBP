"use client";

import { Download } from "@/components/download";
import { LocationFilter, usePlaceName } from "@/components/location-filter";
import { PageHeader } from "@/components/page-header";
import { Button, Drawer, EmptyState, ErrorState, FilterBar, FilterSelect, IconButton, SegmentedControl, Skeleton, Tabs } from "@/components/ui";
import { Questions } from "@/features/listings/questions";
import { RunChecks } from "@/features/runs/start";
import { WorkItem } from "@/features/work-item";
import { query, type Schemas } from "@/lib/api";
import { addDays, count, showDate } from "@/lib/format";
import { useMedia } from "@/lib/media";
import { useContent } from "@/lib/queries";
import { useFilters, useScope } from "@/lib/session";
import { stateOf } from "@/lib/status";

import { LeftOut, Offers } from "./offers";
import { Agenda, DayPosts, Grid, Week } from "./calendar";
import { WhereItGoes } from "./mode";

export type Post = Schemas["CalendarPost"];
export const today = () => new Date().toLocaleDateString("en-CA");
/** The state by its label, because that is what the reader filters by. */
export const labelOf = (post: Post) => stateOf({ ...post, due: post.post_date }).label;
export const mondayOf = (day: string) => addDays(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7));

const SPANS: Record<string, number> = { "": 28, week: 7 };

export function ContentPage() {
  const { get, set } = useFilters();
  const { client, location } = useScope();
  const place = usePlaceName();
  const { data, error, refetch } = useContent(client);
  const tab = get("tab") ?? "";
  const phone = useMedia("(max-width: 639px)");
  const show = get("show") ?? (phone ? "list" : "weeks"); // seven columns do not fit on a phone
  const offer = get("offer");
  const state = get("state");
  const open = get("post");

  const header = (
    <PageHeader title="Content calendar" about="Posts planned from the client's own offers. Each one needs approval before it can go anywhere." place={place}>
      <Download file="post_plan.csv" client={client}>
        Download the post plan
      </Download>
      <Download file="post_exclusions.csv" client={client}>
        Download what was left out
      </Download>
    </PageHeader>
  );
  if (error || !data)
    return (
      <>
        {header}
        {error ? <ErrorState error={error} retry={() => void refetch()} /> : <Skeleton rows={8} />}
      </>
    );

  const here = data.posts.filter((post) => !location || post.location_id === location);
  const posts = here.filter((post) => (!offer || post.offer_id === offer) && (!state || labelOf(post) === state));
  const states = [...new Set(here.map(labelOf))].sort();
  const offers = new Map(here.map((post) => [post.offer_id, post.offer_title]));
  const exclusions = data.exclusions.filter((row) => !location || !row.location_id || row.location_id === location);
  const filtered = Boolean(offer || state || location);

  // It opens where the work is: this week, or the first week that has a post.
  const dates = here.map((post) => post.post_date).sort();
  const now = today();
  const near = dates.find((day) => day >= now) ?? dates.at(-1) ?? now;
  const first = get("on") ?? mondayOf(dates.some((day) => day <= now) && near >= now ? now : near);
  const span = SPANS[show] ?? 28;
  const last = addDays(first, span - 1);
  const visible = posts.filter((post) => post.post_date >= first && post.post_date <= last);
  const day = get("day") ?? visible[0]?.post_date ?? null;
  const go = (days: number) => set({ on: addDays(first, days), day: null });

  return (
    <>
      {header}
      <WhereItGoes client={client} />
      <Tabs
        label="Part of the plan"
        value={tab}
        choices={[
          { key: "", label: "Calendar", count: here.length },
          { key: "offers", label: "Offers", count: data.offers.length },
          { key: "left-out", label: "Left out, and why", count: exclusions.length },
          { key: "questions", label: "Questions for the client", count: data.advisories.length },
        ]}
        onChange={(key) => set({ tab: key || null })}
      />

      {tab === "offers" && <Offers offers={data.offers} posts={data.posts} />}
      {tab === "left-out" && <LeftOut rows={exclusions} offers={data.offers} />}
      {tab === "questions" &&
        (data.advisories.length ? (
          <Questions rows={data.advisories} />
        ) : (
          <EmptyState title="No questions for the client" icon="check">
            Offers with unclear terms or dates would be listed here.
          </EmptyState>
        ))}

      {tab === "" && here.length === 0 && (
        <EmptyState title={location ? "No posts planned for this location" : "No posts planned yet"} icon="calendar" action={location ? undefined : <RunChecks />}>
          A run that includes content plans four weeks of posts from the client&apos;s offers.
        </EmptyState>
      )}
      {tab === "" && here.length > 0 && (
        <>
          <FilterBar>
            <SegmentedControl
              label="Show"
              value={show}
              choices={[
                { key: "weeks", label: "Four weeks" },
                { key: "week", label: "Week" },
                { key: "list", label: "List" },
              ]}
              onChange={(key) => set({ show: key, day: null })}
            />
            {show !== "list" && (
              <span className="flex items-center gap-1">
                <IconButton icon="left" label="Earlier" onClick={() => go(-span)} />
                <span className="min-w-52 text-center font-medium tabular-nums">
                  {showDate(first)} to {showDate(last)}
                </span>
                <IconButton icon="right" label="Later" onClick={() => go(span)} />
                {(get("on") || get("day")) && (
                  <Button look="ghost" onClick={() => set({ on: null, day: null })}>
                    Back to the start
                  </Button>
                )}
              </span>
            )}
          </FilterBar>
          <FilterBar>
            <FilterSelect label="Offer" value={offer ?? ""} onChange={(event) => set({ offer: event.target.value || null, day: null })}>
              <option value="">Any offer</option>
              {[...offers].map(([id, title]) => (
                <option key={id} value={id}>
                  {title}
                </option>
              ))}
            </FilterSelect>
            <FilterSelect label="Status" value={state ?? ""} onChange={(event) => set({ state: event.target.value || null, day: null })}>
              <option value="">Any status</option>
              {states.map((label) => (
                <option key={label} value={label}>
                  {label} ({here.filter((post) => labelOf(post) === label).length})
                </option>
              ))}
            </FilterSelect>
            <LocationFilter onChange={(id) => set({ location: id, day: null })} />
            {filtered && (
              <Button look="ghost" onClick={() => set({ offer: null, state: null, location: null, day: null })}>
                Clear filters
              </Button>
            )}
            <span className="text-muted">
              {show === "list" || visible.length === posts.length
                ? count(posts.length, "post")
                : `${visible.length} of ${count(posts.length, "post")} in this period`}
            </span>
          </FilterBar>

          {posts.length === 0 && (
            <EmptyState title="Nothing matches these filters" icon="search">
              Clear a filter to see more.
            </EmptyState>
          )}
          {posts.length > 0 && show === "list" && <Agenda posts={posts} onOpen={(id) => set({ post: id })} />}
          {posts.length > 0 && show === "week" && <Week first={first} posts={visible} onOpen={(id) => set({ post: id })} />}
          {posts.length > 0 && show === "weeks" && (
            <>
              <Grid first={first} posts={visible} chosen={day} onDay={(key) => set({ day: key })} onOpen={(id) => set({ post: id })} />
              {day && <DayPosts day={day} posts={visible.filter((post) => post.post_date === day)} onOpen={(id) => set({ post: id })} />}
            </>
          )}
        </>
      )}

      <Drawer open={open !== null} title="Planned post" onClose={() => set({ post: null })}>
        {open && <WorkItem key={open} id={open} queueHref={`/approvals${query({ client, type: "posts", view: "all", item: open })}`} />}
      </Drawer>
    </>
  );
}
