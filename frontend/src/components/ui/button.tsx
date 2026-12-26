import Link from "next/link";
import type { ButtonHTMLAttributes, ComponentProps, ReactNode } from "react";

import { Icon, type IconName } from "./icon";

const LOOKS = {
  primary: "bg-accent text-white hover:bg-accent-deep active:bg-accent-deep",
  secondary: "border border-control/50 bg-surface text-ink hover:border-control hover:bg-subtle active:bg-line/70",
  ghost: "text-neutral hover:bg-subtle hover:text-ink active:bg-line/70",
  danger: "border border-control/50 bg-surface text-danger hover:border-danger hover:bg-danger-soft active:bg-danger-soft",
  link: "h-auto! min-h-0! px-0! text-accent underline decoration-accent/35 underline-offset-3 hover:text-accent-deep hover:decoration-accent-deep",
};
const SHAPE =
  "tap inline-flex h-8 items-center justify-center gap-1.5 rounded-md px-3 font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50";

type Look = keyof typeof LOOKS;
type Common = { look?: Look; icon?: IconName; className?: string; children?: ReactNode };

/** `busy` keeps the button in place while its work is under way, and stops a second press. */
export function Button({
  look = "secondary",
  icon,
  busy = false,
  className = "",
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & Common & { busy?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`${SHAPE} ${LOOKS[look]} ${className}`}
    >
      {busy ? <Icon name="spinner" className="size-4 animate-turn" /> : icon && <Icon name={icon} />}
      {children}
    </button>
  );
}

export function ButtonLink({ look = "secondary", icon, className = "", children, ...props }: ComponentProps<typeof Link> & Common) {
  return (
    <Link {...props} className={`${SHAPE} ${LOOKS[look]} ${className}`}>
      {icon && <Icon name={icon} />}
      {children}
    </Link>
  );
}

/** A button that is only an icon always has a name for screen readers, which is also its tooltip. */
export function IconButton({
  icon,
  label,
  className = "",
  ...props
}: Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & { icon: IconName; label: string }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      {...props}
      className={`inline-flex size-8 shrink-0 items-center justify-center rounded-md text-neutral transition-colors hover:bg-subtle hover:text-ink active:bg-line/70 disabled:cursor-not-allowed disabled:opacity-40 pointer-coarse:size-10 ${className}`}
    >
      <Icon name={icon} />
    </button>
  );
}
