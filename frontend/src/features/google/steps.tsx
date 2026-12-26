import { Icon } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { count } from "@/lib/format";

type Google = Schemas["GoogleOut"];

export const isConnected = (google: Google) => google.state === "connected" && google.connected_to === google.mode;

/** What the profiles of one client still need. A profile that left the account needs nothing. */
export function profilesOf(google: Google) {
  const here = google.locations.filter((one) => !one.gone_at);
  const confirmed = here.filter((one) => one.mapping === "confirmed");
  return {
    all: here,
    confirmed,
    waiting: here.filter((one) => one.mapping === "proposed"),
    ignored: here.filter((one) => one.mapping === "ignored"),
    unread: confirmed.filter((one) => !one.synced_at),
    problems: google.locations.filter((one) => one.problem || one.gone_at),
    last: google.locations.reduce<string | null>((last, one) => (one.synced_at && (!last || one.synced_at > last) ? one.synced_at : last), null),
  };
}

/** From nothing to a published reply. The first step that is not done is the one to do now. */
export function Steps({ google }: { google: Google }) {
  const { all, confirmed, waiting, unread } = profilesOf(google);
  const connected = isConnected(google);
  const steps: [name: string, done: boolean, says: string][] = [
    ["Connect the account", connected, connected ? "Connected" : "An admin signs in at Google"],
    ["Find the profiles", all.length > 0, all.length ? count(all.length, "profile") + " found" : "Press Read from Google"],
    [
      "Say whose each one is",
      confirmed.length > 0 && waiting.length === 0,
      waiting.length ? `${waiting.length} to decide` : confirmed.length ? `${confirmed.length} confirmed` : "An admin confirms each profile",
    ],
    [
      "Read listings and reviews",
      confirmed.length > 0 && unread.length === 0,
      confirmed.length && !unread.length ? "Read" : unread.length ? `${unread.length} not read yet` : "Press Read from Google again",
    ],
    ["Record the client's consent", google.publishing, google.publishing ? "Recorded" : "Publishing stays off until then"],
    ["Publish approved work", false, "One item at a time, from the approval queue"],
  ];
  const now = connected ? steps.findIndex(([, done]) => !done) : 0;
  return (
    <ol aria-label="Steps" className="mb-4 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
      {steps.map(([name, ready, says], index) => {
        const done = ready && connected;
        const current = index === now;
        return (
          <li key={name} aria-current={current ? "step" : undefined} className={`flex gap-2.5 p-3 ${current ? "bg-accent-soft" : "bg-surface"}`}>
            <span
              className={`flex size-5 shrink-0 items-center justify-center rounded-full text-meta font-semibold ${
                done ? "bg-success-soft text-success" : current ? "bg-accent text-white" : "bg-neutral-soft text-neutral"
              }`}
            >
              {done ? <Icon name="check" className="size-3" /> : index + 1}
            </span>
            <span className="min-w-0">
              <span className={`block font-medium ${current ? "text-accent" : ""}`}>
                {name}
                <span className="sr-only">{done ? ", done" : current ? ", to do now" : ", later"}</span>
              </span>
              <span className="block text-meta text-muted">{says}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
