import { Pause, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import type { ControlWardGame, ShareStat, WardPlacement } from "@/data/types";
import { toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { ShareBars } from "@/features/mid/Stats";
import { usePlayback } from "@/features/jungle/usePlayback";

type Mode = "window" | "cumulative";
const WINDOW = 300; // "last 5 minutes"

/**
 * Every placement across his games on one map, scrubbed by game time: see where his Control Wards go as the game
 * goes on (e.g. top river around grubs, bot river before drakes).
 */
export function WardMapTimeline({
  placements,
  games,
  zones,
}: {
  placements: (WardPlacement & { gameId: string })[];
  /** Only what the hover text needs, so other pages (support vision) can pass their own game rows. */
  games: Pick<ControlWardGame, "id" | "date" | "opponent" | "champion">[];
  zones: ShareStat[];
}) {
  // Rounded up to whole 5 minutes so the density bars line up with the slider.
  const maxT = useMemo(() => Math.ceil(Math.min(2400, Math.max(900, ...placements.map((p) => p.t))) / 300) * 300, [placements]);
  const pb = usePlayback(maxT, maxT);
  // A whole game in ~20 s of playback.
  useEffect(() => pb.setSpeed(120), []); // eslint-disable-line react-hooks/exhaustive-deps
  const [mode, setMode] = useState<Mode>("cumulative");
  const [view, setView] = useState<"points" | "heat">("points");
  const gameById = useMemo(() => new Map(games.map((g) => [g.id, g])), [games]);
  const t = pb.t;
  const from = mode === "window" ? Math.max(0, t - WINDOW) : 0;
  const shown = placements.filter((p) => p.t <= t && p.t >= from);
  // Placements per 5 minutes of game time, drawn above the slider so scrubbing shows when wards go down.
  const STEP = 300;
  const bins = useMemo(() => {
    const n = Math.ceil(maxT / STEP);
    const counts = Array.from({ length: n }, () => 0);
    for (const p of placements) counts[Math.min(n - 1, Math.floor(p.t / STEP))]! += 1;
    return counts;
  }, [placements, maxT]);
  const peak = Math.max(1, ...bins);

  return (
    <Panel className="gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Where and when he places them <SourceTag provenance={{ source: "derived", assumptions: ["A6", "A7"] }} />
          </span>
        }
        aside={`${placements.length} placements in ${games.length} games · scrub through game time`}
      />
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[1_1_460px] flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Segmented size="sm" label="Map view" value={view} onChange={setView} options={[{ value: "points", label: "Points" }, { value: "heat", label: "Heatmap" }]} />
            <Segmented
              size="sm"
              label="Which placements"
              value={mode}
              onChange={setMode}
              options={[
                { value: "cumulative", label: "0:00 → now" },
                { value: "window", label: "Last 5 min" },
              ]}
            />
          </div>
          <div className="mx-auto w-full max-w-[540px]">
            <RiftMap label={`${shown.length} Control Ward placements ${mode === "window" ? `between ${mmss(from)} and ${mmss(t)}` : `up to ${mmss(t)}`}`}>
              {view === "heat" ? (
                <>
                  <defs>
                    <filter id="ward-heat" x="-30%" y="-30%" width="160%" height="160%">
                      <feGaussianBlur stdDeviation="8" />
                    </filter>
                  </defs>
                  <g filter="url(#ward-heat)">
                    {shown.map((p, i) => {
                      const v = toView(p);
                      return <circle key={i} cx={v.x} cy={v.y} r={14} className="fill-ward" fillOpacity={0.45} />;
                    })}
                  </g>
                </>
              ) : (
                shown.map((p, i) => {
                  const v = toView(p);
                  const g = gameById.get(p.gameId);
                  const fresh = t - p.t <= 60;
                  return (
                    <g key={i}>
                      <title>{`${mmss(p.t)} · ${p.zone}${g ? ` · ${formatDate(g.date)} vs ${g.opponent} (${g.champion})` : ""}`}</title>
                      <circle cx={v.x} cy={v.y} r={fresh ? 7 : 5} className="fill-ward" fillOpacity={fresh ? 1 : 0.6} stroke="var(--fl-bg)" strokeWidth={1.2} />
                    </g>
                  );
                })
              )}
            </RiftMap>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={pb.toggle} className="h-10 rounded-[10px] border-line-strong bg-background px-3.5 font-semibold">
              {pb.playing ? <Pause aria-hidden /> : <Play aria-hidden />} {pb.playing ? "Pause" : "Play"}
            </Button>
            <div className="flex min-w-0 flex-[1_1_220px] flex-col gap-1.5">
              <div
                role="img"
                aria-label={`Placements per 5 minutes: ${bins.map((c, i) => `${mmss(i * STEP)} ${c}`).join(", ")}`}
                className="flex h-9 items-end gap-0.5"
              >
                {bins.map((c, i) => {
                  const active = t >= i * STEP && (mode === "cumulative" || (i + 1) * STEP > from);
                  return (
                    <div
                      key={i}
                      title={`${mmss(i * STEP)}–${mmss((i + 1) * STEP)}: ${c} placements`}
                      className={active ? "flex-1 rounded-t-sm bg-ward" : "flex-1 rounded-t-sm bg-ward/25"}
                      style={{ height: `${Math.max(4, (100 * c) / peak)}%` }}
                    />
                  );
                })}
              </div>
              <Slider aria-label="Game time" min={0} max={maxT} step={5} value={[t]} onValueChange={([v]) => pb.seek(v ?? 0)} className="[&_[data-slot=slider-range]]:bg-ward" />
              <div className="tabular flex justify-between text-[11px] text-faint">
                {[0, 1, 2, 3, 4].map((i) => (
                  <span key={i}>{mmss((maxT * i) / 4)}</span>
                ))}
              </div>
            </div>
            <span className="tabular min-w-16 text-right font-heading text-[22px] font-bold">{mmss(t)}</span>
          </div>
          <p className="m-0 text-[11px] text-faint">
            The bars above the slider show how many wards he places in each 5 minutes of game time.{" "}
            {mode === "window" ? "The map shows placements from the last 5 minutes; " : "The map shows every placement up to this game time; "}
            the brighter ones were placed in the last minute. Hover a point for the game. Press Play to watch them appear over a game.
          </p>
        </div>
        <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-3">
          <span className="eyebrow">Where they go (all games)</span>
          <ShareBars rows={zones} color="bg-ward" />
        </div>
      </div>
    </Panel>
  );
}
