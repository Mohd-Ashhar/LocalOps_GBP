/** A cut passionfruit: rind, pulp and seeds. The one place, besides evidence, that is yellow. */
export function Mark() {
  return (
    <span className="flex items-center gap-2 text-section font-semibold tracking-tight">
      <svg viewBox="0 0 32 32" className="size-6" aria-hidden="true">
        <circle cx="16" cy="16" r="15" fill="var(--color-accent-deep)" />
        <circle cx="16" cy="16" r="11" fill="#ffc72e" />
        <g fill="var(--color-ink)">
          <ellipse cx="16" cy="10.2" rx="1.6" ry="2.4" />
          <ellipse cx="16" cy="21.8" rx="1.6" ry="2.4" />
          <ellipse cx="10.2" cy="16" rx="2.4" ry="1.6" />
          <ellipse cx="21.8" cy="16" rx="2.4" ry="1.6" />
        </g>
      </svg>
      LocalOps
    </span>
  );
}
