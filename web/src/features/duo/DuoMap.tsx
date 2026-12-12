import { useMemo, useState } from "react";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import type { DuoGame, DuoSkirmish, DuoTrip, ShareStat } from "@/data/types";
import { toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { ShareBars } from "@/features/mid/Stats";

const OUTCOME: Record<DuoTrip["outcome"], { label: string; fill: string; bg: string }> = {
  takedown: { label: "Takedown", fill: "fill-signal", bg: "bg-signal" },
  trade: { label: "Trade", fill: "fill-ward", bg: "bg-ward" },
  objective: { label: "Objective", fill: "fill-good", bg: "bg-good" },
  died: { label: "One of them died", fill: "fill-side-red", bg: "bg-side-red" },
  nothing: { label: "Nothing", fill: "fill-neutral", bg: "bg-neutral" },
};
const WINDOWS = [
  { id: "all", label: "All", from: 0, to: 9999 },
  { id: "early", label: "1:30–6:00", from: 90, to: 360 },
  { id: "mid", label: "6:00–10:00", from: 360, to: 600 },
  { id: "late", label: "10:00–14:00", from: 600, to: 841 },
] as const;
type WinId = (typeof WINDOWS)[number]["id"];

/** Where the duo goes together and where their 2v2 fights happen, with outcome toggles and a time filter. */
export function DuoMap({
  trips,
  skirmishes,
  games,
  areas,
  onPickGame,
}: {
  trips: DuoTrip[];
  skirmishes: DuoSkirmish[];
  games: DuoGame[];
  areas: ShareStat[];
  onPickGame: (id: string) => void;
}) {
  const [win, setWin] = useState<WinId>("all");
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [showTrips, setShowTrips] = useState(true);
  const [showFights, setShowFights] = useState(true);
  const gameById = useMemo(() => new Map(games.map((g) => [g.id, g])), [games]);
  const w = WINDOWS.find((x) => x.id === win)!;
  const tripsShown = trips.filter((t) => t.t0 >= w.from && t.t0 < w.to && !hidden.has(t.outcome));
  const fights = skirmishes.filter((s) => s.twoVsTwo && s.t >= w.from && s.t < w.to);
  const counts = (Object.keys(OUTCOME) as DuoTrip["outcome"][]).map((o) => [o, trips.filter((t) => t.outcome === o && t.t0 >= w.from && t.t0 < w.to).length] as const);
  const fightCount = { won: fights.filter((f) => f.result === "won").length, lost: fights.filter((f) => f.result === "lost").length, even: fights.filter((f) => f.result === "even").length };
  const tip = (gameId: string) => {
    const g = gameById.get(gameId);
    return g ? ` · ${formatDate(g.date)} vs ${g.opponent} (${g.champion} + ${g.junglerChampion})` : "";
  };
  const toggle = (o: string) =>
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(o)) next.delete(o);
      else next.add(o);
      return next;
    });

  return (
    <Panel className="gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Where they go together <SourceTag provenance={{ source: "derived", assumptions: ["A13", "A9"] }} />
          </span>
        }
        aside={`${trips.length} duo trips · ${skirmishes.filter((s) => s.twoVsTwo).length} early 2v2s · 1:30–14:00`}
      />
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[1_1_460px] flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div role="group" aria-label="Layers" className="flex gap-1.5">
              {[
                ["Duo trips", showTrips, setShowTrips],
                ["2v2 fights", showFights, setShowFights],
              ].map(([label, on, set]) => (
                <button
                  key={label as string}
                  type="button"
                  aria-pressed={on as boolean}
                  onClick={() => (set as (v: boolean) => void)(!(on as boolean))}
                  className={cn("h-8 rounded-full border px-3 text-xs font-semibold", on ? "border-line-strong bg-raised text-foreground" : "border-dashed border-line-strong text-faint")}
                >
                  {label as string}
                </button>
              ))}
            </div>
            <Segmented size="sm" label="Time window" value={win} onChange={setWin} options={WINDOWS.map((x) => ({ value: x.id, label: x.label }))} />
          </div>
          <div className="mx-auto w-full max-w-[540px]">
            <RiftMap label={`${tripsShown.length} duo trips and ${fights.length} 2v2 fights`}>
              {showTrips
                ? tripsShown.map((t, i) => {
                    const v = toView(t);
                    return (
                      <g key={`t${i}`} onClick={() => onPickGame(t.gameId)} className="cursor-pointer">
                        <title>{`${mmss(t.t0)}–${mmss(t.t1)} · ${t.area} · ${OUTCOME[t.outcome].label}${tip(t.gameId)} · click to open this game`}</title>
                        <circle cx={v.x} cy={v.y} r={6} className={OUTCOME[t.outcome].fill} fillOpacity={0.9} stroke="var(--fl-bg)" strokeWidth={1.2} />
                      </g>
                    );
                  })
                : null}
              {showFights
                ? fights.map((f, i) => {
                    const v = toView(f);
                    const cls = f.result === "won" ? "fill-side-blue-text" : f.result === "lost" ? "fill-side-red" : "fill-neutral";
                    return (
                      <g key={`f${i}`} onClick={() => onPickGame(f.gameId)} className="cursor-pointer">
                        <title>{`${mmss(f.t)} · 2v2 in the ${f.area.toLowerCase()} · ${f.result} (${f.ourKills}–${f.theirKills})${tip(f.gameId)} · click to open this game`}</title>
                        <rect x={v.x - 6} y={v.y - 6} width={12} height={12} transform={`rotate(45 ${v.x} ${v.y})`} className={cls} stroke="var(--fl-text)" strokeWidth={1.5} />
                      </g>
                    );
                  })
                : null}
            </RiftMap>
          </div>
          <div role="group" aria-label="Show or hide trip outcomes" className="flex flex-wrap gap-1.5">
            {counts.map(([o, n]) => {
              const on = !hidden.has(o);
              return (
                <button
                  key={o}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(o)}
                  className={cn("flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium", on ? "border-line-strong bg-raised text-foreground" : "border-dashed border-line-strong text-faint line-through")}
                >
                  <span aria-hidden className={cn("size-2.5 rounded-full", OUTCOME[o].bg, !on && "opacity-30")} />
                  {OUTCOME[o].label}
                  <span className="tabular text-subtle">{n}</span>
                </button>
              );
            })}
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-subtle">
            <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rotate-45 bg-side-blue-text" /> 2v2 won {fightCount.won}</span>
            <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rotate-45 bg-side-red" /> lost {fightCount.lost}</span>
            <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rotate-45 bg-neutral" /> even {fightCount.even}</span>
          </div>
          <p className="m-0 text-[11px] text-faint">
            Circles: where a duo trip went (its farthest point), coloured by how it ended. Diamonds: early fights with both teams' mid and jungler. Hover
            for the time and game; click to open that game below.
          </p>
        </div>
        <div className="flex min-w-0 flex-[1_1_300px] flex-col gap-3">
          <span className="eyebrow">Where their trips go (all games)</span>
          <ShareBars rows={areas} color="bg-c9" />
        </div>
      </div>
    </Panel>
  );
}
