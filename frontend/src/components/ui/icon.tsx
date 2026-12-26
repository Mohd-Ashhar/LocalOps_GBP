/** Drawn on a 24 by 24 grid with one stroke width, so they sit together. Decorative: the words next to them speak. */
const PATHS = {
  overview: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z",
  clients: "M4 20V8l8-4 8 4v12M4 20h16M9 20v-5h6v5M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01",
  location: "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  approvals: "M4 13l2.5-8h11L20 13M4 13v6h16v-6M4 13h4.5a3.5 3.5 0 0 0 7 0H20",
  review: "M4 5h16v11H11l-4.5 4v-4H4zM8 9h8M8 12.5h5",
  listing: "M5 4h14v16H5zM8.5 9l1.2 1.2L12 8M8.5 15l1.2 1.2L12 14M14.5 9.5h1.5M14.5 15.5h1.5",
  calendar: "M4 6h16v14H4zM4 10.5h16M8.5 3.5V7M15.5 3.5V7",
  run: "M20 12a8 8 0 1 1-2.5-5.8M20 4v4.5h-4.5",
  performance: "M4 19h16M6 15l4-4.5 3.5 3L19 7M15 7h4v4",
  report: "M6 3.5h8l4 4v13H6zM14 3.5v4h4M9 12h6M9 15.5h6",
  usage: "M5 20V11M10 20V5M15 20v-6M20 20V8",
  people: "M9 11a3.3 3.3 0 1 0 0-6.6A3.3 3.3 0 0 0 9 11zM3 19.5c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5M15.5 4.8a3.3 3.3 0 0 1 0 5.9M17.5 14.3c2.2.7 3.5 2.6 3.5 5.2",
  google: "M4 9l1.5-5h13L20 9M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0A2.7 2.7 0 0 0 20 9M5.5 11.5V20h13v-8.5M10 20v-5h4v5",
  assistant: "M12 4v3M6 7h12v11H6zM3.5 11v3.5M20.5 11v3.5M9.5 11.5v1.5M14.5 11.5v1.5M10 15.5h4",
  access: "M12 3.5l7 2.8v5.2c0 4.3-2.9 7.6-7 9-4.1-1.4-7-4.7-7-9V6.3zM9 12l2.2 2.2L15 10.3",
  quality: "M12 4a8 8 0 1 0 8 8M12 8a4 4 0 1 0 4 4M12 12l7-7M16.5 4.5V7.5h3",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 9.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4zM9 19.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4z",
  signOut: "M14 4H5v16h9M10 12h10M16.5 8.5L20 12l-3.5 3.5",
  collapse: "M4 5h16v14H4zM9.5 5v14M16 9.5L13.5 12l2.5 2.5",
  expand: "M4 5h16v14H4zM9.5 5v14M13.5 9.5L16 12l-2.5 2.5",
  menu: "M4 7h16M4 12h16M4 17h16",
  close: "M6 6l12 12M18 6L6 18",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.5 4.5",
  up: "M6 14.5l6-6 6 6",
  down: "M6 9.5l6 6 6-6",
  left: "M14.5 6l-6 6 6 6",
  right: "M9.5 6l6 6-6 6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  alert: "M12 4l9 16H3zM12 10v4.5M12 17.2v.01",
  escalate: "M12 20V5M6 10.5l6-6 6 6",
  info: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17zM12 11v5M12 8v.01",
  question: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17zM9.7 9.8a2.4 2.4 0 1 1 3.3 2.3c-.7.3-1 .8-1 1.6M12 16.4v.01",
  clock: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17zM12 7.5V12l3 2",
  edit: "M4 20l1-4.2L15.8 5a2 2 0 0 1 2.8 0l.4.4a2 2 0 0 1 0 2.8L8.2 19z",
  send: "M4 11.5L20 4l-5 16-3.5-6.5z",
  simulated: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17zM6 18L18 6",
  flag: "M6 21V4M6 5h11l-2.5 4L17 13H6",
  plus: "M12 5v14M5 12h14",
  download: "M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 20h14",
  play: "M8 5.5v13l10.5-6.5z",
  spinner: "M12 3.5a8.5 8.5 0 0 1 8.5 8.5",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, className = "size-4" }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
