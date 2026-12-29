import { Keyboard, X } from "lucide-react";
import { useScrollLock } from "../hooks/useScrollLock";

interface ShortcutModalProps {
  open: boolean;
  onClose: () => void;
}

const SHORTCUTS = [
  { key: "/", desc: "Focus global instant search (FTS5 + TMDB)" },
  { key: "↑ / ↓ / ↵", desc: "Navigate and open search results" },
  { key: "m", desc: "Quick toggle Watched / Watching on detail view" },
  { key: "Esc", desc: "Close search dropdown or modal overlay" },
  { key: "?", desc: "Toggle this keyboard shortcuts reference" },
];

export function ShortcutModal({ open, onClose }: ShortcutModalProps) {
  useScrollLock(open);
  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-white/10 bg-[#11141D] p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div className="flex items-center gap-2 text-amber-400">
            <Keyboard className="h-5 w-5" />
            <h2 className="text-base font-semibold text-white">Keyboard Shortcuts</h2>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
            aria-label="Close shortcuts"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="mt-4 space-y-3">
          {SHORTCUTS.map((s) => (
            <div key={s.key} className="flex items-center justify-between gap-4 text-sm">
              <span className="text-zinc-300">{s.desc}</span>
              <kbd className="shrink-0 rounded-md border border-white/15 bg-white/5 px-2.5 py-1 font-mono-tech text-xs font-semibold text-amber-300">
                {s.key}
              </kbd>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
