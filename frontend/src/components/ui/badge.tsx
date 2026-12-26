import type { ReactNode } from "react";

import { Icon, type IconName } from "./icon";

export type Tone = "neutral" | "accent" | "success" | "warning" | "danger" | "info";
/** `solid` is kept for the one state that customers can see. `dashed` means that nothing left LocalOps. */
export type Look = "soft" | "outline" | "dashed" | "solid";

const SOFT: Record<Tone, string> = {
  neutral: "bg-neutral-soft text-neutral",
  accent: "bg-accent-soft text-accent",
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info",
};
const LINE: Record<Tone, string> = {
  neutral: "border-control/60 text-neutral",
  accent: "border-accent/50 text-accent",
  success: "border-success/50 text-success",
  warning: "border-warning/50 text-warning",
  danger: "border-danger/50 text-danger",
  info: "border-info/50 text-info",
};

export function Badge({
  tone = "neutral",
  look = "soft",
  icon,
  title,
  children,
}: {
  tone?: Tone;
  look?: Look;
  icon?: IconName;
  title?: string;
  children: ReactNode;
}) {
  const colours =
    look === "soft"
      ? `border-transparent ${SOFT[tone]}`
      : look === "solid"
        ? "border-transparent bg-success text-white"
        : `bg-surface ${LINE[tone]} ${look === "dashed" ? "border-dashed" : ""}`;
  return (
    <span
      title={title}
      className={`inline-flex h-5 items-center gap-1 rounded border px-1.5 text-meta font-medium whitespace-nowrap ${colours}`}
    >
      {icon && <Icon name={icon} className="size-3" />}
      {children}
    </span>
  );
}

/** How many, next to a tab or a menu item. */
export const Count = ({ of, tone = "neutral" }: { of: number; tone?: Tone }) => (
  <span className={`inline-flex h-4.5 min-w-4.5 items-center justify-center rounded-full px-1.5 text-meta tabular-nums ${SOFT[tone]}`}>
    {of}
  </span>
);
