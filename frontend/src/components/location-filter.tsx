"use client";

import { area } from "@/lib/format";
import { useClient } from "@/lib/queries";
import { useScope, useSession } from "@/lib/session";

import { FilterSelect } from "./ui";

/** The locations of the chosen client. With all clients there would be too many to choose from, so it is not shown. */
export function usePlaces() {
  const { client } = useScope();
  const { clients } = useSession();
  return useClient(client ?? (clients.length === 1 ? clients[0]!.client_id : null)).data?.locations;
}

/** The name for the line above the title, once a page is narrowed to one location. */
export function usePlaceName(): string | null {
  const { location } = useScope();
  const place = usePlaces()?.find((one) => one.location_id === location);
  return location && (place ? area(place.name) : location);
}

export function LocationFilter({ onChange }: { onChange: (location: string | null) => void }) {
  const places = usePlaces();
  const { location } = useScope();
  if (!places || places.length < 2) return null;
  return (
    <FilterSelect label="Location" value={location ?? ""} onChange={(event) => onChange(event.target.value || null)}>
      <option value="">Any location</option>
      {places.map((one) => (
        <option key={one.location_id} value={one.location_id}>
          {area(one.name)}
        </option>
      ))}
    </FilterSelect>
  );
}
