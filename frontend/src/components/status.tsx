import { Badge } from "@/components/ui";
import { checkOf, laneOf, runState, stateOf, type State } from "@/lib/status";

const Shown = ({ state }: { state: State }) => (
  <Badge tone={state.tone} look={state.look} icon={state.icon} title={state.explain || undefined}>
    {state.label}
  </Badge>
);

/** Where a proposal stands. */
export const StateBadge = ({ of }: { of: Parameters<typeof stateOf>[0] }) => <Shown state={stateOf(of)} />;
/** Why it is in the queue: how urgent it is, or what kind of review it answers. */
export const LaneBadge = ({ lane }: { lane: string }) => (lane === "ready" ? null : <Shown state={laneOf(lane)} />); // nothing special to say
export const RunBadge = ({ status }: { status: string }) => <Shown state={runState(status)} />;
export const CheckBadge = ({ of }: { of: { check: string; outdated?: boolean } }) => <Shown state={checkOf(of)} />;

/** For lists, where only the texts that need something are worth a badge. */
export const CheckWarning = ({ of }: { of: { check: string; outdated: boolean } }) =>
  of.check === "passed" && !of.outdated ? null : <CheckBadge of={of} />;

/** Which Google this server talks to. It is said wherever something could be mistaken for the real one. */
export const ModeBadge = ({ mode }: { mode: "off" | "mock" | "live" }) =>
  mode === "mock" ? (
    <MockBadge />
  ) : (
    <Badge tone={mode === "live" ? "info" : "neutral"} look={mode === "live" ? "soft" : "outline"} icon={mode === "live" ? "google" : "simulated"}>
      {mode === "live" ? "Live: Google itself" : "Off: publishing is simulated"}
    </Badge>
  );

export const MockBadge = () => (
  <Badge tone="warning" look="dashed" icon="simulated">
    Mock: a test server, not Google
  </Badge>
);
