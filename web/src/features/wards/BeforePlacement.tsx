import { Pause, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ChampionIcon, ChampionMarker } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { SourceTag } from "@/components/SourceTag";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { source } from "@/data/source";
import type { ControlWardGame, PathSample } from "@/data/types";
import { useData } from "@/data/useData";
import { isJump, positionAt, toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { usePlayback } from "@/features/jungle/usePlayback";

/** How much of his movement to show before and after the placement (seconds). */
const BEFORE = 60;
const AFTER = 10;

/** Path between two times as polyline runs, broken at recalls, Teleports and gaps. */
function runs(path: PathSample[], from: number, to: number): string[] {
  const out: string[] = [];
  let cur: string[] = [];
  let prev: PathSample | null = null;
  for (const p of path) {
    if (p.t < from || p.t > to) continue;
    if (prev && isJump(prev, p)) {
      if (cur.length > 1) out.push(cur.join(" "));
      cur = [];
    }
    const v = toView(p);
    cur.push(`${v.x.toFixed(1)},${v.y.toFixed(1)}`);
    prev = p;
  }
  if (cur.length > 1) out.push(cur.join(" "));
  return out;
}

/**
 * One game at a time: pick a placement and scrub through the minute before it, to see what he was doing
 * (walking up from lane, coming out of base, following his jungler...).
 */
export function BeforePlacement({ games, handle }: { games: ControlWardGame[]; handle: string }) {
  const withPath = games.filter((g) => g.pathingFile && g.placed.length);
  const [gameId, setGameId] = useState(withPath[0]?.id ?? "");
  const game = withPath.find((g) => g.id === gameId) ?? withPath[0];
  const [idx, setIdx] = useState(0);
  const ward = game?.placed[Math.min(idx, (game?.placed.length ?? 1) - 1)];
  const loaded = useData(() => (game?.pathingFile ? source.getPathingGame(game.pathingFile) : Promise.resolve(null)), [game?.pathingFile]);
  const path = useMemo<PathSample[]>(() => (loaded.status === "ready" && loaded.data ? loaded.data.path.map(([t, x, y]) => ({ t, x, y })) : []), [loaded]);

  const start = ward ? Math.max(0, ward.t - BEFORE) : 0;
  const end = ward ? ward.t + AFTER : 0;
  const pb = usePlayback(end, end);
  // The minute before a placement in ~10 s.
  useEffect(() => pb.setSpeed(6), []); // eslint-disable-line react-hooks/exhaustive-deps
  /** Play replays the minute leading up to the ward, from the start of the window. */
  const play = () => {
    if (!pb.playing && ward && pb.t >= ward.t) pb.seek(start);
    pb.toggle();
  };
  useEffect(() => {
    pb.stop();
    pb.seek(ward ? ward.t : 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [game?.id, idx]);
  useEffect(() => setIdx(0), [gameId]);
  const t = Math.max(start, pb.t);

  if (!withPath.length)
    return (
      <Panel>
        <SectionHeader title="Before he placed it" />
        <p className="m-0 text-subtle">Per-game paths aren't exported for this team yet (run pathing-export), so the minute before each placement can't be shown.</p>
      </Panel>
    );
  if (!game || !ward) return null;

  const here = positionAt(path, t);
  const trail = runs(path, start, t);
  const wv = toView(ward);
  const placedYet = t >= ward.t;

  return (
    <section aria-labelledby="before-h" className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <SectionHeader
            id="before-h"
            title={
              <span className="flex items-center gap-2">
                Before he placed it <SourceTag provenance={{ source: "derived", assumptions: ["A6"] }} />
              </span>
            }
          />
          <span className="max-w-[620px] text-[13px] text-subtle">
            Pick a game and one of its Control Wards, then scrub through the {BEFORE} seconds before it to see where he came from. His path is an event;
            the placement point is inferred (where he stood when the ward left his inventory).
          </span>
        </div>
        <div className="flex min-w-0 flex-[0_1_480px] flex-col gap-1.5">
          <Label htmlFor="ward-game" className="eyebrow text-xs">
            Game (latest first)
          </Label>
          <Select value={game.id} onValueChange={setGameId}>
            <SelectTrigger id="ward-game" className="h-11 w-full rounded-[10px] border-line-strong bg-surface">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {withPath.map((g) => (
                <SelectItem key={g.id} value={g.id}>
                  <ChampionIcon name={g.champion} className="size-5" />
                  {formatDate(g.date)} · vs {g.opponent} · {g.result === "win" ? "Win" : "Loss"} · {g.placed.length} placed
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex flex-wrap items-start gap-4">
        <Panel className="min-w-0 flex-[999_1_520px] gap-3 p-4 sm:p-4">
          <div className="mx-auto w-full max-w-[620px]">
            <RiftMap label={`${handle}'s movement from ${mmss(start)} to ${mmss(t)}, Control Ward at ${mmss(ward.t)} in the ${ward.zone.toLowerCase()}`}>
              {trail.map((pts, i) => (
                <polyline key={i} points={pts} fill="none" className="stroke-signal" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />
              ))}
              <g>
                <circle cx={wv.x} cy={wv.y} r={placedYet ? 11 : 9} className={placedYet ? "fill-ward" : "fill-none stroke-ward"} strokeWidth={2.5} strokeDasharray={placedYet ? undefined : "4 3"} />
                <circle cx={wv.x} cy={wv.y} r={26} fill="none" className="stroke-ward" strokeOpacity={0.35} strokeWidth={1.5} />
              </g>
              {here ? <ChampionMarker {...toView(here)} name={game.champion} ringClass="fill-signal" /> : null}
            </RiftMap>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={play} className="h-10 rounded-[10px] border-line-strong bg-background px-3.5 font-semibold">
              {pb.playing ? <Pause aria-hidden /> : <Play aria-hidden />} {pb.playing ? "Pause" : "Play"}
            </Button>
            <div className="flex min-w-0 flex-[1_1_220px] flex-col gap-1.5">
              <Slider aria-label="Time around the placement" min={start} max={end} step={1} value={[t]} onValueChange={([v]) => pb.seek(v ?? start)} className="[&_[data-slot=slider-range]]:bg-signal" />
              <div className="tabular flex justify-between text-[11px] text-faint">
                <span>{mmss(start)}</span>
                <span className="text-ward">placed {mmss(ward.t)}</span>
                <span>{mmss(end)}</span>
              </div>
            </div>
            <span className="tabular min-w-16 text-right font-heading text-[22px] font-bold">{mmss(t)}</span>
          </div>
          {loaded.status === "loading" ? <p className="m-0 text-xs text-subtle" role="status">Loading this game's path…</p> : null}
        </Panel>

        <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-2 rounded-2xl border border-line bg-surface p-[18px]">
          <span className="eyebrow">Control Wards this game</span>
          <span className="text-xs text-subtle">
            Bought {game.bought.length} ({game.bought.map(mmss).join(", ") || "none"}) · placed {game.placed.length}
          </span>
          <div role="listbox" aria-label="Placements this game" className="flex flex-col gap-1">
            {game.placed.map((w, i) => (
              <button
                key={i}
                type="button"
                role="option"
                aria-selected={i === idx}
                onClick={() => setIdx(i)}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg border px-2.5 py-2 text-left text-[13px] transition-colors",
                  i === idx ? "border-ward/60 bg-ward/10" : "border-transparent hover:bg-raised",
                )}
              >
                <span aria-hidden className="size-2.5 shrink-0 rounded-full bg-ward" />
                <span className="tabular w-11 font-semibold">{mmss(w.t)}</span>
                <span className="text-soft">{w.zone}</span>
              </button>
            ))}
          </div>
        </aside>
      </div>
    </section>
  );
}
