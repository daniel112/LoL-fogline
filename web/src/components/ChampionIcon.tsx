import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { initials } from "@/lib/stats";
import { cn } from "@/lib/utils";

/**
 * Champion square icons (Riot's Data Dragon art), looked up by champion name.
 * `fogline web-export` writes data/champions.json and copies the icons to /champions/ (git-ignored).
 * Without them, icons fall back to initials.
 */
type IconMap = Map<string, string>;
const IconsContext = createContext<IconMap>(new Map());

const key = (name: string) => name.toLowerCase().replace(/[^a-z0-9]/g, "");

export function ChampionIconsProvider({ children }: { children: ReactNode }) {
  const [icons, setIcons] = useState<IconMap>(new Map());
  useEffect(() => {
    fetch(`${import.meta.env.BASE_URL}data/champions.json`)
      .then((r) => (r.ok && (r.headers.get("content-type") ?? "").includes("json") ? r.json() : []))
      .then((list: { name: string; iconUrl?: string }[]) => setIcons(new Map(list.filter((c) => c.iconUrl).map((c) => [key(c.name), c.iconUrl!]))))
      .catch(() => undefined);
  }, []);
  return <IconsContext.Provider value={icons}>{children}</IconsContext.Provider>;
}

export function useChampionIcon(name: string | undefined): string | undefined {
  const icons = useContext(IconsContext);
  return name ? icons.get(key(name)) : undefined;
}

/** Square champion icon with an initials fallback. */
export function ChampionIcon({ name, className }: { name: string; className?: string }) {
  const url = useChampionIcon(name);
  const [broken, setBroken] = useState(false);
  const base = cn("size-6 shrink-0 rounded-md", className);
  if (url && !broken) return <img src={url} alt="" title={name} className={cn(base, "object-cover")} onError={() => setBroken(true)} />;
  return (
    <span aria-hidden title={name} className={cn(base, "flex items-center justify-center bg-raised text-[10px] font-bold text-soft")}>
      {initials(name)}
    </span>
  );
}

/**
 * A champion's icon as a round map marker (SVG), ringed in the team's colour.
 * Used wherever a specific game is shown, so the marker matches what was played.
 */
export function ChampionMarker({ x, y, name, ringClass, r = 16 }: { x: number; y: number; name: string; ringClass: string; r?: number }) {
  const url = useChampionIcon(name);
  const clipId = `clip-${key(name)}-${Math.round(x)}-${Math.round(y)}`;
  return (
    <g>
      <title>{name}</title>
      <circle cx={x} cy={y} r={r + 2.5} className={ringClass} />
      {url ? (
        <>
          <defs>
            <clipPath id={clipId}>
              <circle cx={x} cy={y} r={r} />
            </clipPath>
          </defs>
          <image href={url} x={x - r} y={y - r} width={r * 2} height={r * 2} clipPath={`url(#${clipId})`} preserveAspectRatio="xMidYMid slice" />
        </>
      ) : (
        <>
          <circle cx={x} cy={y} r={r} className="fill-background" />
          <text x={x} y={y + 4} textAnchor="middle" fontSize={11} fontWeight={700} className="fill-foreground">
            {initials(name)}
          </text>
        </>
      )}
    </g>
  );
}
