interface LogoProps {
  compact?: boolean;
}

export function Logo({ compact = false }: LogoProps) {
  return (
    <div className="flex items-center gap-2.5 select-none">
      <svg
        width="32"
        height="32"
        viewBox="0 0 36 36"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="shrink-0 drop-shadow-[0_0_12px_rgba(245,158,11,0.35)]"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="tracktv-amber" x1="4" y1="4" x2="32" y2="32" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FBBF24" />
            <stop offset="100%" stopColor="#D97706" />
          </linearGradient>
        </defs>
        <rect
          x="2"
          y="4"
          width="32"
          height="28"
          rx="8"
          fill="#11141D"
          stroke="url(#tracktv-amber)"
          strokeWidth="2"
        />
        {/* Cinema frame sprockets */}
        <circle cx="7.5" cy="9.5" r="1.3" fill="#F59E0B" fillOpacity="0.6" />
        <circle cx="28.5" cy="9.5" r="1.3" fill="#F59E0B" fillOpacity="0.6" />
        <circle cx="7.5" cy="26.5" r="1.3" fill="#F59E0B" fillOpacity="0.6" />
        <circle cx="28.5" cy="26.5" r="1.3" fill="#F59E0B" fillOpacity="0.6" />
        {/* Tracking pulse / play aperture */}
        <path
          d="M10.5 18H14L16.5 12.5L19.5 23.5L22 18H25.5"
          stroke="url(#tracktv-amber)"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      {!compact && (
        <div className="flex items-baseline gap-1.5">
          <span className="text-lg font-bold tracking-tight text-white">
            Track<span className="text-amber-400">TV</span>
          </span>
          <span className="hidden sm:inline-block rounded border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 font-mono-tech text-[10px] font-medium uppercase tracking-wider text-amber-300">
            Local
          </span>
        </div>
      )}
    </div>
  );
}
