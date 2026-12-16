import { useState } from "react";
import { Star, X } from "lucide-react";

interface StarRatingProps {
  value: number | null;
  onChange: (next: number | null) => void;
  size?: "sm" | "md";
}

export function StarRating({ value, onChange, size = "md" }: StarRatingProps) {
  const [hover, setHover] = useState<number | null>(null);
  const display = hover ?? value ?? 0;
  const starCls = size === "sm" ? "h-4 w-4" : "h-5 w-5";

  return (
    <div className="inline-flex items-center gap-1" onMouseLeave={() => setHover(null)}>
      {[1, 2, 3, 4, 5].map((starIndex) => {
        const leftVal = starIndex - 0.5;
        const rightVal = starIndex;
        const full = display >= rightVal;
        const half = !full && display >= leftVal;

        return (
          <div key={starIndex} className="relative cursor-pointer select-none">
            <Star
              className={`${starCls} ${
                full ? "fill-amber-400 text-amber-400" : "text-zinc-600"
              } transition-colors`}
            />
            {half && (
              <div className="pointer-events-none absolute inset-0 overflow-hidden" style={{ width: "50%" }}>
                <Star className={`${starCls} fill-amber-400 text-amber-400`} />
              </div>
            )}
            <button
              type="button"
              onMouseEnter={() => setHover(leftVal)}
              onClick={() => onChange(leftVal)}
              className="absolute inset-y-0 left-0 w-1/2"
              aria-label={`Rate ${leftVal} stars`}
            />
            <button
              type="button"
              onMouseEnter={() => setHover(rightVal)}
              onClick={() => onChange(rightVal)}
              className="absolute inset-y-0 right-0 w-1/2"
              aria-label={`Rate ${rightVal} stars`}
            />
          </div>
        );
      })}
      <span className="ml-1.5 font-mono-tech text-xs text-zinc-300">
        {value ? `${value.toFixed(1)}★` : "Unrated"}
      </span>
      {value !== null && (
        <button
          type="button"
          onClick={() => onChange(null)}
          className="ml-0.5 rounded p-0.5 text-zinc-500 hover:bg-white/10 hover:text-zinc-200"
          title="Clear rating"
        >
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}
