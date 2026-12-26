"use client";

import { MockBadge } from "@/components/status";
import { Banner } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { useGoogleStates } from "@/lib/queries";
import { useSession } from "@/lib/session";

/** Posts of a client whose data was imported are never sent. This is the API's own rule, said before anyone publishes. */
const goesTo = (google: Schemas["GoogleOut"]) => (google.data_source !== "google" ? "nowhere" : (google.connected_to ?? "live"));

export function WhereItGoes({ client }: { client: string | null }) {
  const { clientName } = useSession();
  const known = useGoogleStates(client).flatMap(({ data, client_id }) => (data ? [{ name: clientName(client_id), to: goesTo(data) }] : []));
  const simulated = known.filter((one) => one.to === "nowhere");
  const mock = known.filter((one) => one.to === "mock");
  if (!simulated.length && !mock.length) return null;
  const names = (of: typeof known) => (of.length === known.length ? "" : ` for ${of.map((one) => one.name).join(", ")}`);
  return (
    <Banner icon="simulated" className="mb-4">
      {simulated.length > 0 && <p>Publishing is simulated{names(simulated)}. Posts are recorded here, and nothing is sent to Google.</p>}
      {mock.length > 0 && (
        <p className={`flex flex-wrap items-center gap-2 ${simulated.length ? "mt-1.5" : ""}`}>
          <MockBadge /> Posts{names(mock)} go to a test server. No customer sees them.
        </p>
      )}
    </Banner>
  );
}
