"use client";

import Link from "next/link";

import { ModeBadge } from "@/components/status";
import { Badge, Banner, ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { count, showDate, showTime } from "@/lib/format";
import { useGoogleStates } from "@/lib/queries";
import { useSession } from "@/lib/session";

import { isConnected, profilesOf } from "./steps";

type Google = Schemas["GoogleOut"];

/** Every client's connection in one table. Changing one happens on that client's own view, so nobody changes the wrong one. */
export function EveryConnection() {
  const { clientName } = useSession();
  const states = useGoogleStates(null);
  const mode = states.find((one) => one.data)?.data?.mode;
  const failed = states.find((one) => one.error);
  if (states.every((one) => one.isPending)) return <Skeleton rows={5} />;
  return (
    <Section title="Connections" about="Choose a client to connect it, map its profiles or switch publishing on." aside={mode && <ModeBadge mode={mode} />}>
      {mode === "off" && <SwitchedOff />}
      {failed?.error && <ErrorState error={failed.error} retry={() => void failed.refetch()} />}
      <TableBox>
        <table className="grid-table min-w-220">
          <thead>
            <tr>
              <th>Client</th>
              <th>Connection</th>
              <th>Profiles</th>
              <th>Last read</th>
              <th>Problems</th>
              <th>Publishing</th>
              <th>Data comes from</th>
            </tr>
          </thead>
          <tbody>
            {states.map(({ client_id, data, error }) => (
              <tr key={client_id}>
                <td>
                  <Link href={`/google?client=${encodeURIComponent(client_id)}`} className="font-semibold underline-offset-3 hover:underline">
                    {clientName(client_id)}
                  </Link>
                </td>
                {data ? (
                  <Cells google={data} />
                ) : (
                  <td colSpan={6} className="text-muted">
                    {error ? "Could not be read" : "Loading"}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </Section>
  );
}

function Cells({ google }: { google: Google }) {
  const { confirmed, waiting, ignored, problems, last } = profilesOf(google);
  const none = <span className="text-muted">None</span>;
  return (
    <>
      <td>
        <ConnectionBadge google={google} />
        {google.connected_by && google.connected_at && (
          <span className="mt-1 block text-meta text-muted">
            By {google.connected_by}, {showDate(google.connected_at)}
          </span>
        )}
      </td>
      <td>
        {confirmed.length + waiting.length + ignored.length === 0 ? (
          none
        ) : (
          <>
            {confirmed.length} confirmed
            {waiting.length > 0 && <span className="block font-medium text-warning">{waiting.length} to decide</span>}
            {ignored.length > 0 && <span className="block text-meta text-muted">{ignored.length} not this client&apos;s</span>}
          </>
        )}
      </td>
      <td>{last ? showTime(last) : <span className="text-muted">Never</span>}</td>
      <td>
        {google.problem && <span className="block text-danger">{google.problem}</span>}
        {problems.length > 0 && <span className="block text-danger">{count(problems.length, "profile")} with a problem</span>}
        {!google.problem && problems.length === 0 && none}
      </td>
      <td>
        {google.publishing ? (
          <>
            <Badge tone="info">On</Badge>
            <span className="mt-1 block text-meta text-muted">Consent noted by {google.publishing_agreed_by}</span>
          </>
        ) : (
          <span className="text-muted">{google.data_source === "import" ? "Simulated" : "Off, no consent yet"}</span>
        )}
      </td>
      <td>{source(google)}</td>
    </>
  );
}

function source({ data_source, state, connected_to }: Google): string {
  if (data_source === "import") return "The import";
  if (!state) return "Nothing yet";
  return connected_to === "mock" ? "The mock" : "Google";
}

function ConnectionBadge({ google }: { google: Google }) {
  if (google.state === "needs_reconnect")
    return (
      <Badge tone="danger" icon="alert">
        Connect again
      </Badge>
    );
  if (!google.state) return <Badge look="outline">Not connected</Badge>;
  if (!isConnected(google))
    return (
      <Badge tone="warning" icon="alert">
        Connected to another server
      </Badge>
    );
  return (
    <Badge tone="success" icon="check">
      Connected
    </Badge>
  );
}

export const SwitchedOff = () => (
  <Banner icon="simulated" title="The connection to Google is switched off on this server" className="mb-4">
    LocalOps works with imported data, and publishing is only simulated. Nothing is sent to Google. To switch it on, set GOOGLE_MODE as the
    deployment guide says.
  </Banner>
);
