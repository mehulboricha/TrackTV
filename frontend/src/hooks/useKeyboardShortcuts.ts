import { useEffect } from "react";

interface ShortcutHandlers {
  onFocusSearch?: () => void;
  onEscape?: () => void;
  onMarkWatched?: () => void;
  onToggleHelp?: () => void;
}

export function useKeyboardShortcuts(handlers: ShortcutHandlers) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isTyping =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if (e.key === "Escape") {
        handlers.onEscape?.();
        return;
      }

      if (isTyping) return;

      if (e.key === "/") {
        e.preventDefault();
        handlers.onFocusSearch?.();
      } else if (e.key.toLowerCase() === "m") {
        handlers.onMarkWatched?.();
      } else if (e.key === "?") {
        e.preventDefault();
        handlers.onToggleHelp?.();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handlers]);
}
