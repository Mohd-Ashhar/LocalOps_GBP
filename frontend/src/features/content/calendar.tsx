"use client";

import { CheckWarning, StateBadge } from "@/components/status";
import { Badge, Icon, Section, type Tone } from "@/components/ui";
import { addDays, area, count, showWeekday } from "@/lib/format";
import { useScope, useSession } from "@/lib/session";
import { stateOf } from "@/lib/status";

import { today, type Post } from ".";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const SHOWN = 3;
const dayName = (day: string) => showWeekday(day).replace(/^\w+,? /, ""); // "Thu, 7 Jan" becomes "7 Jan"
const COLOURS: Record<Tone, string> = {
  neutral: "text-neutral",
  accent: "text-accent",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
};

function groupByDay(posts: Post[]): Map<string, Post[]> {
  const days = new Map<string, Post[]>();
  for (const post of posts) days.set(post.post_date, [...(days.get(post.post_date) ?? []), post]);
  return days;
}
const daysFrom = (first: string, number: number) => Array.from({ length: number }, (_, index) => addDays(first, index));

/** Offer, place and state in one line. The icon tells the state apart without its colour. */
function Chip({ post, onOpen }: { post: Post; onOpen: (id: string) => void }) {
  const state = stateOf({ ...post, due: post.post_date });
  const off = post.status === "REJECTED";
  return (
    <button
      type="button"
      onClick={() => onOpen(post.work_item_id)}
      title={`${post.offer_title}, ${post.location_name}. ${state.label}`}
      className="flex w-full items-center gap-1 rounded border border-line bg-surface px-1.5 py-0.5 text-left text-meta hover:border-control"
    >
      <span className={COLOURS[state.tone]}>
        <Icon name={state.icon ?? "info"} className="size-3" />
      </span>
      <span className={`min-w-0 flex-1 truncate ${off ? "text-muted line-through" : ""}`}>
        <span className="font-medium">{area(post.location_name)}</span> {post.offer_title}
      </span>
      <span className="sr-only">, {state.label}</span>
    </button>
  );
}

export function Grid({
  first,
  posts,
  chosen,
  onDay,
  onOpen,
}: {
  first: string;
  posts: Post[];
  chosen: string | null;
  onDay: (day: string) => void;
  onOpen: (id: string) => void;
}) {
  const byDay = groupByDay(posts);
  const now = today();
  const states = new Map(posts.map((post) => stateOf({ ...post, due: post.post_date })).map((state) => [state.label, state]));
  return (
    <>
      <div className="relative overflow-x-auto rounded-lg border border-line">
        <div role="group" aria-label="Calendar" className="grid min-w-220 grid-cols-7 gap-px bg-line">
          {WEEKDAYS.map((name) => (
            <div key={name} aria-hidden className="bg-page px-2 py-1.5 text-meta font-medium text-muted">
              {name}
            </div>
          ))}
          {daysFrom(first, 28).map((day) => {
            const these = byDay.get(day) ?? [];
            const open = day === chosen && these.length > 0;
            return (
              <div key={day} className={`min-h-28 min-w-0 p-1.5 ${these.length ? "bg-surface" : "bg-page"} ${open ? "shadow-[inset_0_0_0_2px_var(--color-accent)]" : ""}`}>
                <DayHead day={day} number={these.length} open={open} now={now} onDay={onDay} />
                <div className="mt-1 grid grid-cols-1 gap-1">
                  {these.slice(0, SHOWN).map((post) => (
                    <Chip key={post.work_item_id} post={post} onOpen={onOpen} />
                  ))}
                  {these.length > SHOWN && (
                    <button
                      type="button"
                      onClick={() => onDay(day)}
                      className="px-1.5 text-left text-meta font-medium text-accent hover:underline"
                    >
                      +{these.length - SHOWN} more
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
      <ul aria-label="What the signs mean" className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-meta text-muted">
        {[...states.values()].map((state) => (
          <li key={state.label} className="flex items-center gap-1">
            <span className={COLOURS[state.tone]}>
              <Icon name={state.icon ?? "info"} className="size-3" />
            </span>
            {state.label}
          </li>
        ))}
      </ul>
    </>
  );
}

function DayHead({ day, number, open, now, onDay }: { day: string; number: number; open: boolean; now: string; onDay: (day: string) => void }) {
  const isToday = day === now;
  const label = (
    <span className={isToday ? "rounded bg-accent px-1.5 py-0.5 font-semibold text-white" : ""}>
      {dayName(day)}
      {isToday && <span className="sr-only">, today</span>}
    </span>
  );
  if (!number) return <p className="px-0.5 text-meta text-muted">{label}</p>;
  return (
    <button
      type="button"
      aria-pressed={open}
      onClick={() => onDay(day)}
      className="flex w-full items-center justify-between rounded px-0.5 text-meta font-semibold hover:bg-subtle"
    >
      {label}
      <span className="font-normal text-muted">
        {number}
        <span className="sr-only"> {number === 1 ? "post" : "posts"}</span>
      </span>
    </button>
  );
}

/** Seven days next to each other, or below each other where there is no room. */
export function Week({ first, posts, onOpen }: { first: string; posts: Post[]; onOpen: (id: string) => void }) {
  const byDay = groupByDay(posts);
  const now = today();
  return (
    <ol className="grid gap-3 lg:grid-cols-7 lg:gap-px lg:overflow-hidden lg:rounded-lg lg:border lg:border-line lg:bg-line" aria-label="Week">
      {daysFrom(first, 7).map((day) => {
        const these = byDay.get(day) ?? [];
        return (
          <li key={day} className={`min-w-0 rounded-lg border border-line p-2 lg:min-h-80 lg:rounded-none lg:border-0 ${these.length ? "bg-surface" : "bg-page"}`}>
            <p className="mb-2 text-meta font-semibold">
              {showWeekday(day)}
              {day === now && <span className="ml-1.5 text-accent">Today</span>}
            </p>
            <div className="grid gap-1.5">
              {these.length === 0 && <p className="text-meta text-muted">No posts</p>}
              {these.map((post) => (
                <button
                  key={post.work_item_id}
                  type="button"
                  onClick={() => onOpen(post.work_item_id)}
                  className="min-w-0 rounded-md border border-line p-2 text-left hover:border-control hover:bg-page"
                >
                  <span className="block truncate font-medium">{area(post.location_name)}</span>
                  <span className="mb-1 block truncate text-meta text-muted">{post.offer_title}</span>
                  <StateBadge of={{ ...post, due: post.post_date }} />
                  <span className="mt-1 line-clamp-3 text-meta">{post.text || "No draft yet"}</span>
                </button>
              ))}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function PostRow({ post, onOpen }: { post: Post; onOpen: (id: string) => void }) {
  const { client } = useScope();
  const { clientName, clients } = useSession();
  return (
    <li className="px-4 py-3">
      <p className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => onOpen(post.work_item_id)}
          className="font-semibold underline decoration-line underline-offset-3 hover:decoration-ink"
        >
          {post.offer_title}, {area(post.location_name)}
        </button>
        <StateBadge of={{ ...post, due: post.post_date }} />
        {post.needs_confirmation && post.status === "PENDING_REVIEW" && (
          <Badge tone="warning" icon="question">
            Confirm first
          </Badge>
        )}
        {post.status === "PENDING_REVIEW" && <CheckWarning of={post} />}
        {!client && clients.length > 1 && <span className="text-meta text-muted">{clientName(post.client_id)}</span>}
      </p>
      <p className="mt-1 max-w-prose">{post.text || <span className="text-muted">No draft yet</span>}</p>
      <p className="mt-0.5 text-meta text-muted">Button: {post.cta}</p>
    </li>
  );
}

export function DayPosts({ day, posts, onOpen }: { day: string; posts: Post[]; onOpen: (id: string) => void }) {
  return (
    <Section title={`${showWeekday(day)}: ${count(posts.length, "post")}`}>
      <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
        {posts.map((post) => (
          <PostRow key={post.work_item_id} post={post} onOpen={onOpen} />
        ))}
      </ul>
    </Section>
  );
}

/** Every post, day after day. */
export const Agenda = ({ posts, onOpen }: { posts: Post[]; onOpen: (id: string) => void }) => (
  <>
    {[...groupByDay(posts)].map(([day, these]) => (
      <DayPosts key={day} day={day} posts={these} onOpen={onOpen} />
    ))}
  </>
);
