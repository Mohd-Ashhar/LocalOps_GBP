import { useSyncExternalStore } from "react";

/** Whether the window matches, kept up to date while it changes size. */
export const useMedia = (media: string) =>
  useSyncExternalStore(
    (changed) => {
      const list = window.matchMedia(media);
      list.addEventListener("change", changed);
      return () => list.removeEventListener("change", changed);
    },
    () => window.matchMedia(media).matches,
    () => false,
  );
