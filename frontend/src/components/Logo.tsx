interface LogoProps {
  compact?: boolean;
}

export function Logo({ compact = false }: LogoProps) {
  return (
    <div className="flex items-center gap-2.5 select-none">
      <img
        src="/logo.png"
        alt=""
        width={34}
        height={34}
        decoding="async"
        className="h-8 w-8 shrink-0 object-contain drop-shadow-[0_2px_10px_rgba(56,189,248,0.22)]"
        draggable={false}
      />
      {!compact && (
        <span className="text-lg font-bold tracking-tight text-white">
          Track<span className="text-amber-400">TV</span>
        </span>
      )}
    </div>
  );
}
