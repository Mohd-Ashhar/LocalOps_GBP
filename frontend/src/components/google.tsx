"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Section, TableBox } from "@/components/parts";
import { Performance } from "@/components/performance";
import { Button, Failed, ReasonDialog, Tag } from "@/components/ui";
import { api, query, type Run, type Schemas } from "@/lib/api";
import { area, count, plain, showDate, showTime } from "@/lib/format";
import { useFilters, useSession } from "@/lib/session";

type Google = Schemas["GoogleOut"];
type Profile = Schemas["GoogleLocationOut"];
type Client = Schemas["ClientDetail"];

/** What the person sees when they come back from Google. The codes are in api/routes/google.py. */
const OUTCOMES: Record<string, string> = {
  connected: "Connected. Read the locations next.",
  denied: "Nothing was connected, because the permission was not given.",
  expired: "That took too long. Start again.",
  unknown: "This sign-in does not belong to this browser, or it was already used. Start again.",
  not_allowed: "Nothing was connected. The permission to manage Business Profiles has to stay ticked.",
  no_refresh_token: "Google gave access for one hour only. Start again, and agree on Google's page.",
  other_mode: "Disconnect the old connection first.",
  failed: "Google did not answer as expected. Try again in a few minutes.",
};
const ACTIVE = ["queued", "running"];
const today = () => new Date().toLocaleDateString("en-CA");

export function GoogleSection({ client }: { client: Client }) {
  const me = useSession();
  const { get } = useFilters();
  const queries = useQueryClient();
  const url = `/clients/${client.client_id}/google`;
  const { data: google, error } = useQuery({ queryKey: ["google", client.client_id], queryFn: () => api.get<Google>(url) });
  const runs = useQuery({
    queryKey: ["google-runs", client.client_id],
    queryFn: () => api.get<Run[]>(`/runs${query({ client_id: client.client_id, limit: 5 })}`),
    enabled: Boolean(google?.connected_to),
    refetchInterval: (state) => (state.state.data?.some((run) => ACTIVE.includes(run.status)) ? 1500 : false),
  });
  // The audit follows the reading, so the page is complete when both have ended.
  const reading = runs.data?.some((run) => ACTIVE.includes(run.status)) ?? false;
  useEffect(() => {
    if (reading) return;
    void queries.invalidateQueries({ queryKey: ["google", client.client_id] });
    void queries.invalidateQueries({ queryKey: ["performance", client.client_id] });
  }, [reading, queries, client.client_id]);
  const save = (changed: Google) => queries.setQueryData(["google", client.client_id], changed);
  const connect = useMutation({
    mutationFn: () => api.post<Schemas["GoogleAddress"]>(url),
    onSuccess: ({ address }) => window.location.assign(address),
  });
  const read = useMutation({
    mutationFn: () => api.post<Run>("/runs", { client_id: client.client_id, as_of: today(), parts: ["google"] }),
    onSuccess: () => void runs.refetch(),
  });

  if (error) return <Failed error={error} />;
  if (!google || google.mode === "off") return null; // nothing about Google where it is switched off
  const isAdmin = me.role === "admin";
  const outcome = get("google");
  const latest = runs.data?.find((run) => run.parts.includes("google"));
  const connected = google.state === "connected" && google.connected_to === google.mode;

  return (
    <>
      <Section
        title="Google Business Profile"
        aside={google.mode === "mock" ? <Tag tone="pulp">Mock: a test server, not Google</Tag> : undefined}
      >
        {outcome && OUTCOMES[outcome] && (
          <p role="status" className={`mb-3 ${outcome === "connected" ? "text-leaf" : "text-alarm"}`}>
            {OUTCOMES[outcome]}
          </p>
        )}
        <div className="panel">
          {!google.ready && <p>Google is not set up on this server yet. The deployment guide says how.</p>}
          {google.ready && !google.state && (
            <p className="max-w-prose">
              Not connected. {isAdmin ? "You will sign in at Google with an account that manages this client's profiles." : "An admin can connect it."}
            </p>
          )}
          {google.state === "needs_reconnect" && <p className="max-w-prose text-alarm">{google.problem}.</p>}
          {google.state === "connected" && (
            <p>
              Connected by {google.connected_by} on {showDate(google.connected_at!)}
              {!connected && ", to another server than the one in use now. Disconnect it first"}.
            </p>
          )}
          {latest?.status === "failed" && !reading && <p className="mt-2 max-w-prose text-alarm">{latest.error}.</p>}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {connected && me.role !== "viewer" && (
              <Button look="main" disabled={reading || read.isPending} onClick={() => read.mutate()}>
                {reading ? "Reading from Google" : "Read from Google"}
              </Button>
            )}
            {isAdmin && google.ready && !connected && (
              <Button look="main" disabled={connect.isPending} onClick={() => connect.mutate()}>
                {google.state ? "Connect again" : "Connect to Google"}
              </Button>
            )}
            {isAdmin && google.state && <Disconnect url={url} client={client} />}
          </div>
          {(connect.error ?? read.error) && <Failed error={(connect.error ?? read.error)!} />}
        </div>
        {connected && <Publishing google={google} url={url} isAdmin={isAdmin} save={save} />}
        {google.locations.length > 0 && (
          <Profiles google={google} client={client} url={url} isAdmin={isAdmin} save={save} />
        )}
      </Section>
      {connected && <Performance client={client.client_id} />}
    </>
  );
}

function Disconnect({ url, client }: { url: string; client: Client }) {
  const queries = useQueryClient();
  const [sure, setSure] = useState(false);
  const end = useMutation({
    mutationFn: () => api.delete<Schemas["GoogleEnded"]>(url),
    onSuccess: () => {
      setSure(false);
      void queries.invalidateQueries();
    },
  });
  if (end.data && !end.data.confirmed_by_google)
    return (
      <p role="status" className="max-w-prose text-alarm">
        The access is deleted here, but Google did not confirm it. Remove LocalOps in the Google account too, under
        third-party connections.
      </p>
    );
  if (!sure) return <Button onClick={() => setSure(true)}>Disconnect</Button>;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="max-w-prose">
        End the access for {client.client_name}? What was read from Google is deleted. Your decisions stay.
      </span>
      <Button look="danger" disabled={end.isPending} onClick={() => end.mutate()}>
        Disconnect
      </Button>
      <Button onClick={() => setSure(false)}>Keep it</Button>
      {end.error && <Failed error={end.error} />}
    </div>
  );
}

function Publishing({
  google,
  url,
  isAdmin,
  save,
}: {
  google: Google;
  url: string;
  isAdmin: boolean;
  save: (changed: Google) => void;
}) {
  const [asking, setAsking] = useState(false);
  const change = useMutation({
    mutationFn: (body: Schemas["PublishingIn"]) => api.put<Google>(`${url}/publishing`, body),
    onSuccess: (changed) => {
      setAsking(false);
      save(changed);
    },
  });
  return (
    <div className="panel mt-3">
      <h3 className="font-semibold">Publishing to Google</h3>
      {google.publishing ? (
        <p className="mt-1 max-w-prose">
          On. {google.publishing_agreed_by} noted on {showDate(google.publishing_agreed_at!)}: {google.publishing_note}
        </p>
      ) : (
        <p className="mt-1 max-w-prose">
          Off. Nothing can be published until somebody notes that the client agreed to let us publish in its name.
        </p>
      )}
      {isAdmin && (
        <div className="mt-3">
          {google.publishing ? (
            <Button disabled={change.isPending} onClick={() => change.mutate({ agreed: false, note: "" })}>
              Switch publishing off
            </Button>
          ) : (
            <Button onClick={() => setAsking(true)}>Switch publishing on</Button>
          )}
        </div>
      )}
      {change.error && <Failed error={change.error} />}
      <ReasonDialog
        open={asking}
        title="Switch publishing on"
        label="Who agreed for the client, and when?"
        confirm="Switch on"
        busy={change.isPending}
        onCancel={() => setAsking(false)}
        onConfirm={(note) => change.mutate({ agreed: true, note })}
      />
    </div>
  );
}

function Profiles({
  google,
  client,
  url,
  isAdmin,
  save,
}: {
  google: Google;
  client: Client;
  url: string;
  isAdmin: boolean;
  save: (changed: Google) => void;
}) {
  const waiting = google.locations.filter((one) => one.mapping === "proposed" && !one.gone_at).length;
  const unread = google.locations.filter((one) => one.mapping === "confirmed" && !one.synced_at && !one.gone_at).length;
  return (
    <div className="mt-6">
      <h3 className="mb-1 text-lg font-semibold">Profiles in the connected account</h3>
      <p className="mb-3 max-w-prose text-quiet">
        {waiting > 0 && `${count(waiting, "profile")} waiting for a decision. `}
        {unread > 0 && "Read from Google again to fetch what you confirmed. "}
        {google.data_source === "import" && waiting > 0 && "Once you confirm one, this client's listings and reviews come from Google and no longer from the import."}
      </p>
      <TableBox>
        <table className="grid-table min-w-220">
          <thead>
            <tr>
              <th>On Google</th>
              <th className="w-[36%]">Belongs to</th>
              <th className="w-[24%]">Why</th>
              <th>Last read</th>
            </tr>
          </thead>
          <tbody>
            {google.locations.map((profile) => (
              <tr key={profile.id}>
                <td>
                  <span className="font-semibold">{profile.title || "Name not read lately"}</span>
                  <span className="block text-quiet">{profile.name.replace("locations/", "")}</span>
                  {profile.gone_at && <Tag tone="alarm">No longer in the account</Tag>}
                </td>
                <td>
                  <Belongs
                    key={`${profile.mapping}${profile.location_id}`}
                    {...{ profile, client, url, isAdmin, save }}
                  />
                </td>
                <td>
                  <Fit match={profile.match as Match} />
                </td>
                <td>
                  {profile.synced_at ? showTime(profile.synced_at) : <span className="text-quiet">Only its name</span>}
                  {profile.problem && <span className="block text-alarm">{profile.problem}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </div>
  );
}

type Match = { agreeing?: string[]; disagreeing?: string[]; duplicate_on_google?: boolean };

function Fit({ match }: { match: Match }) {
  const agreeing = match.agreeing ?? [];
  const other = match.disagreeing ?? [];
  return (
    <>
      {agreeing.length} of {agreeing.length + other.length} details agree
      {other.length > 0 && <span className="block text-quiet">Different: {other.join(", ")}</span>}
      {match.duplicate_on_google && <span className="block text-quiet">Google calls it a duplicate</span>}
    </>
  );
}

function Belongs({
  profile,
  client,
  url,
  isAdmin,
  save,
}: {
  profile: Profile;
  client: Client;
  url: string;
  isAdmin: boolean;
  save: (changed: Google) => void;
}) {
  const [chosen, setChosen] = useState(profile.location_id ?? "");
  const [changing, setChanging] = useState(profile.mapping === "proposed");
  const decide = useMutation({
    mutationFn: (body: Schemas["MappingIn"]) => api.put<Google>(`${url}/locations/${profile.id}`, body),
    onSuccess: save,
  });
  const place = client.locations.find((one) => one.location_id === profile.location_id);
  if (!isAdmin || !changing)
    return (
      <>
        {profile.mapping === "confirmed" && place && (
          <Link href={`/listings${query({ client: client.client_id })}`} className="font-semibold underline-offset-3 hover:underline">
            {area(place.name)}
          </Link>
        )}
        {profile.mapping === "ignored" && <span className="text-quiet">Not this client&apos;s location</span>}
        {profile.mapping === "proposed" && <Tag tone="pulp">Waiting for an admin</Tag>}
        {isAdmin && (
          <Button look="link" className="ml-3 py-0!" onClick={() => setChanging(true)}>
            Change
          </Button>
        )}
      </>
    );
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        decide.mutate({ mapping: chosen ? "confirmed" : "ignored", location_id: chosen || null });
      }}
    >
      <select
        aria-label={`Location for ${profile.title}`}
        value={chosen}
        onChange={(event) => setChosen(event.target.value)}
        className="field"
      >
        <option value="">Not this client&apos;s location</option>
        {client.locations.map((one) => (
          <option key={one.location_id} value={one.location_id}>
            {area(one.name)}
            {one.status !== "open" && ` (${plain(one.status).toLowerCase()})`}
          </option>
        ))}
      </select>
      <Button type="submit" disabled={decide.isPending}>
        Confirm
      </Button>
      {decide.error && <Failed error={decide.error} />}
    </form>
  );
}
