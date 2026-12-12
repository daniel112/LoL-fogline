import { useState, type ReactNode } from "react";
import { allCampsView, MAP_IMAGE_URL, OBJECTIVES, toView, VIEW } from "@/lib/rift";
import { cn } from "@/lib/utils";

/**
 * Summoner's Rift (SVG, 500×500 view units, blue base bottom-left) drawn on Riot's real minimap.
 * Children draw on top in view coordinates; place game positions with toView() from lib/rift.
 * Falls back to a simple drawing when the minimap image isn't there (run `fogline web-export`).
 */
export function RiftMap({ label, children, showCamps = false, className, viewBox }: { label: string; children?: ReactNode; showCamps?: boolean; className?: string; /** Zoom: an SVG viewBox in view units (default the whole map). */ viewBox?: string }) {
  const [imageOk, setImageOk] = useState(true);
  const dragon = toView(OBJECTIVES.dragon);
  const baron = toView(OBJECTIVES.baron);
  return (
    <svg viewBox={viewBox ?? `0 0 ${VIEW} ${VIEW}`} role="img" aria-label={label} className={cn("block h-auto w-full rounded-xl bg-background", className)}>
      {imageOk ? (
        <>
          <image href={MAP_IMAGE_URL} x={0} y={0} width={VIEW} height={VIEW} preserveAspectRatio="none" onError={() => setImageOk(false)} />
          {/* Dims the map a little so paths and markers stand out; tune with --fl-map-dim. */}
          <rect width={VIEW} height={VIEW} fill="var(--fl-map-dim)" />
        </>
      ) : (
        <FallbackMap />
      )}
      {showCamps ? (
        <g aria-hidden>
          {allCampsView().map((c, i) => (
            <circle key={i} cx={c.x} cy={c.y} r={4} className="fill-background/70" />
          ))}
          <circle cx={dragon.x} cy={dragon.y} r={11} fill="none" className="stroke-background/70" strokeWidth={2} />
          <circle cx={baron.x} cy={baron.y} r={11} fill="none" className="stroke-background/70" strokeWidth={2} />
        </g>
      ) : null}
      {children}
    </svg>
  );
}

function FallbackMap() {
  return (
    <g aria-hidden>
      <rect width={VIEW} height={VIEW} className="fill-map-ground" />
      <path d="M70 70 L430 430" className="stroke-map-river" strokeWidth={46} strokeLinecap="round" />
      <path d="M50 440 L50 50 L440 50" fill="none" className="stroke-line-strong" strokeWidth={16} strokeLinejoin="round" />
      <path d="M60 450 L450 450 L450 60" fill="none" className="stroke-line-strong" strokeWidth={16} strokeLinejoin="round" />
      <path d="M75 425 L425 75" className="stroke-line-strong" strokeWidth={16} />
      <circle cx={30} cy={470} r={36} fill="#13294A" />
      <circle cx={470} cy={30} r={36} fill="#4A1714" />
    </g>
  );
}

/** Numbered circle marker, used for camp order. */
export function NumberMarker({ x, y, n, r = 13, className }: { x: number; y: number; n: number; r?: number; className?: string }) {
  return (
    <g>
      <circle cx={x} cy={y} r={r} className={cn("fill-background stroke-signal", className)} strokeWidth={2.5} />
      <text x={x} y={y + r * 0.35} textAnchor="middle" fontSize={r} fontWeight={700} className="fill-foreground font-sans">
        {n}
      </text>
    </g>
  );
}
