import { Pause, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Panel, SectionHeader } from "@/components/Panel";
import { ChampionIcon, ChampionMarker } from "@/components/ChampionIcon";
import { NumberMarker, RiftMap } from "@/components/RiftMap";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { source } from "@/data/source";
import type { JungleGame, PathingGame, PathSample, Provenance } from "@/data/types";
import { useData } from "@/data/useData";
import { OPENING } from "@/lib/labels";
import { CAMP_NAMES, isJump, positionAt, toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { usePlayback } from "./usePlayback";

/** The heatmap covers the early game. */
export const HEATMAP_MAX_T = 900;
const HEAT_STEP = 5;
const TRAIL_SECONDS = 40;

type LayerId = "heat" | "trail" | "camps" | "ganks" | "wards" | "objectives" | "enemy";
const LAYERS: { id: LayerId; label: string; swatch: string; provenance: Provenance }[] = [
  { id: "heat", label: "Pathing heatmap", swatch: "bg-signal", provenance: { source: "event", assumptions: [] } },
  { id: "trail", label: `Live trail (last ${TRAIL_SECONDS} s)`, swatch: "bg-signal", provenance: { source: "event", assumptions: [] } },
  { id: "camps", label: "First-clear camps", swatch: "bg-background border border-signal", provenance: { source: "derived", assumptions: ["A2", "A3"] } },
  { id: "ganks", label: "Ganks", swatch: "bg-signal", provenance: { source: "derived", assumptions: ["A4"] } },
  { id: "wards", label: "Control wards", swatch: "bg-ward", provenance: { source: "derived", assumptions: ["A6"] } },
  { id: "objectives", label: "Dragons and grubs", swatch: "bg-good", provenance: { source: "event", assumptions: [] } },
  { id: "enemy", label: "Enemy jungler", swatch: "bg-side-blue", provenance: { source: "event", assumptions: [] } },
];
const DEFAULT_LAYERS: Record<LayerId, boolean> = { heat: true, trail: true, camps: true, ganks: true, wards: false, objectives: false, enemy: false };

type Window = "all" | "120" | "60";

function heatPoints(path: PathSample[], from: number, to: number) {
  const out: { x: number; y: number }[] = [];
  for (let s = from; s <= to; s += HEAT_STEP) {
    const p = positionAt(path, s);
    if (p) out.push(toView(p));
  }
  return out;
}

/** The last TRAIL_SECONDS of movement as polyline runs, broken at recalls, Teleports and gaps. */
function trailPoints(path: PathSample[], t: number): string[] {
  const runs: string[] = [];
  let cur: string[] = [];
  let prev: PathSample | null = null;
  for (let s = Math.max(0, t - TRAIL_SECONDS); s <= t; s += 2) {
    const p = positionAt(path, s);
    if (!p) continue;
    const here = { t: s, x: p.x, y: p.y };
    if (prev && isJump(prev, { ...here, t: prev.t + 2 })) {
      if (cur.length > 1) runs.push(cur.join(" "));
      cur = [];
    }
    const v = toView(p);
    cur.push(`${v.x.toFixed(1)},${v.y.toFixed(1)}`);
    prev = here;
  }
  if (cur.length > 1) runs.push(cur.join(" "));
  return runs;
}

/** Turns a pathing-export file into the fields this view draws. */
function withPathing(meta: JungleGame, p: PathingGame | null): JungleGame {
  if (!p) return meta;
  return {
    ...meta,
    path: p.path.map(([t, x, y]) => ({ t, x, y })),
    enemyJungler: p.laneOpponent ? { champion: p.laneOpponent.champion, path: p.laneOpponent.path.map(([t, x, y]) => ({ t, x, y })) } : undefined,
    wards: (p.controlWards ?? []).map((w) => ({ t: w.t, x: w.x, y: w.y })),
    objectives: (p.objectives ?? [])
      .filter((o) => o.t <= HEATMAP_MAX_T)
      .map((o) => ({ t: o.t, x: o.x, y: o.y, kind: o.kind, taken: o.takenByTeam, detail: o.takenByTeam ? "Taken" : "Lost" })),
  };
}

type Range = "clear" | "laning";

export function GameHeatmap({ games, playerHandle }: { games: JungleGame[]; playerHandle: string }) {
  const [gameId, setGameId] = useState(games[0]?.id ?? "");
  const meta = games.find((g) => g.id === gameId) ?? games[0];
  const loaded = useData(() => (meta?.pathingFile ? source.getPathingGame(meta.pathingFile) : Promise.resolve(null)), [meta?.pathingFile]);
  const game = meta ? withPathing(meta, loaded.status === "ready" ? loaded.data : null) : undefined;
  const loading = !!meta?.pathingFile && loaded.status === "loading";

  // The page is about the first clear, so the view starts there: 0:00 to the end of his first clear (first gank,
  // second rotation or 5:30; backs don't end it). "Laning phase" extends it to 15:00.
  const [range, setRange] = useState<Range>("clear");
  const clearEnd = Math.min(HEATMAP_MAX_T, (meta?.clearEnd ?? meta?.firstBack ?? 290) + 15);
  const maxT = range === "clear" ? clearEnd : HEATMAP_MAX_T;
  const pb = usePlayback(maxT, clearEnd);
  useEffect(() => {
    pb.stop();
    pb.seek(maxT);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meta?.id, range, maxT]);
  const [win, setWin] = useState<Window>("all");
  const [layers, setLayers] = useState(DEFAULT_LAYERS);

  const t = pb.t;
  const from = win === "all" ? 0 : Math.max(0, t - Number(win));
  const heat = useMemo(() => (game && layers.heat ? heatPoints(game.path, from, t) : []), [game, layers.heat, from, t]);
  const enemyHeat = useMemo(
    () => (game?.enemyJungler && layers.heat && layers.enemy ? heatPoints(game.enemyJungler.path, from, t) : []),
    [game, layers.heat, layers.enemy, from, t],
  );

  if (!game) return null;
  const head = positionAt(game.path, t);
  const enemyHead = game.enemyJungler ? positionAt(game.enemyJungler.path, t) : null;
  const opening = OPENING[game.opening];
  const events = [
    ...game.ganks.map((g) => ({ t: g.t, color: g.withKill ? "bg-signal" : "bg-neutral", text: `Gank ${g.lane}: ${g.outcome}` })),
    ...game.wards.map((w) => ({ t: w.t, color: "bg-ward", text: "Control ward placed" })),
    ...game.objectives.map((o) => ({ t: o.t, color: o.taken ? "bg-good" : "bg-neutral", text: `${o.kind === "dragon" ? "Dragon" : o.kind === "grubs" ? "Void Grubs" : o.kind}: ${o.detail}` })),
  ].sort((a, b) => a.t - b.t);
  const route = game.route ?? game.firstClear.map((c) => (c.enemy ? `Enemy ${CAMP_NAMES[c.camp].toLowerCase()}` : CAMP_NAMES[c.camp])).join(" → ");

  return (
    <section aria-labelledby="heat-h" className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <SectionHeader id="heat-h" title="Game by game" />
          <span className="max-w-[560px] text-[13px] text-subtle">
            {range === "clear"
              ? `His first clear in one game: 0:00 to ${game?.clearEnd ? mmss(game.clearEnd) : "his first back"}, when it ended (his first gank, his second rotation or 5:30; a back doesn't end it). Switch to "Laning phase" to follow him to 15:00 (ganks, wards and objectives after the clear).`
              : "The laning phase, 0:00–15:00: his first clear plus the ganks, control wards and objectives that follow."}{" "}
            Scrub or play to watch the route.
          </span>
        </div>
        <div className="flex min-w-0 flex-[0_1_460px] flex-col gap-1.5">
          <Label htmlFor="game-select" className="eyebrow text-xs">
            Game (latest first)
          </Label>
          <Select
            value={game.id}
            onValueChange={(v) => setGameId(v)}
          >
            <SelectTrigger id="game-select" className="h-11 w-full rounded-[10px] border-line-strong bg-surface">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {games.map((g) => (
                <SelectItem key={g.id} value={g.id}>
                  <ChampionIcon name={g.champion} className="size-5" />
                  {formatDate(g.date)} · vs {g.opponent} · {g.side === "blue" ? "Blue" : "Red"} · {g.result === "win" ? "Win" : "Loss"} · {g.champion}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex flex-wrap items-start gap-4">
        <Panel className="min-w-0 flex-[999_1_560px] gap-3 p-4 sm:p-4">
          {loading ? <p className="m-0 text-xs text-subtle" role="status">Loading this game's path…</p> : null}
          {!loading && game.path.length === 0 ? (
            <p className="m-0 text-xs text-subtle">No position data exported for this game (run pathing-export for this team); camps and ganks are still shown.</p>
          ) : null}
          <div className="mx-auto w-full max-w-[680px]">
            <RiftMap label={`${playerHandle}'s pathing heatmap up to ${mmss(t)} vs ${game.opponent}`} showCamps>
              <defs>
                <filter id="fl-heat" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="9" />
                </filter>
              </defs>
              <g filter="url(#fl-heat)">
                {heat.map((p, i) => (
                  <circle key={`h${i}`} cx={p.x} cy={p.y} r={15} className="fill-signal" fillOpacity={0.16} />
                ))}
                {enemyHeat.map((p, i) => (
                  <circle key={`e${i}`} cx={p.x} cy={p.y} r={15} className="fill-side-blue" fillOpacity={0.16} />
                ))}
              </g>
              {layers.trail
                ? trailPoints(game.path, t).map((pts, i) => (
                    <polyline key={`tr${i}`} points={pts} fill="none" className="stroke-signal" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />
                  ))
                : null}
              {layers.trail && layers.enemy && game.enemyJungler
                ? trailPoints(game.enemyJungler.path, t).map((pts, i) => (
                    <polyline key={`te${i}`} points={pts} fill="none" className="stroke-side-blue" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />
                  ))
                : null}
              {layers.camps
                ? game.firstClear
                    .filter((c) => c.t <= t)
                    .map((c, i) => {
                      const v = toView(c);
                      return <NumberMarker key={`c${i}`} x={v.x} y={v.y} n={i + 1} r={12} />;
                    })
                : null}
              {layers.ganks
                ? game.ganks
                    .filter((g) => g.t <= t)
                    .map((g, i) => {
                      const v = toView(g);
                      return (
                        <rect
                          key={`g${i}`}
                          x={v.x - 9}
                          y={v.y - 9}
                          width={18}
                          height={18}
                          transform={`rotate(45 ${v.x} ${v.y})`}
                          className={g.withKill ? "fill-signal" : "fill-neutral"}
                          stroke="var(--fl-text)"
                          strokeWidth={2}
                        />
                      );
                    })
                : null}
              {layers.wards
                ? game.wards
                    .filter((w) => w.t <= t)
                    .map((w, i) => {
                      const v = toView(w);
                      return <circle key={`w${i}`} cx={v.x} cy={v.y} r={7} className="fill-ward stroke-background" strokeWidth={2} />;
                    })
                : null}
              {layers.objectives
                ? game.objectives
                    .filter((o) => o.t <= t)
                    .map((o, i) => {
                      const v = toView(o);
                      return (
                        <g key={`o${i}`}>
                          <circle cx={v.x} cy={v.y} r={14} className={o.taken ? "fill-good" : "fill-neutral"} />
                          <text x={v.x} y={v.y + 4} textAnchor="middle" fontSize={12} fontWeight={700} className="fill-background">
                            {o.kind === "dragon" ? "D" : "G"}
                          </text>
                        </g>
                      );
                    })
                : null}
              {layers.enemy && enemyHead && game.enemyJungler ? (
                <ChampionMarker {...toView(enemyHead)} name={game.enemyJungler.champion} ringClass="fill-side-blue" />
              ) : null}
              {head ? <ChampionMarker {...toView(head)} name={game.champion} ringClass="fill-signal" /> : null}
            </RiftMap>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={pb.toggle} className="h-11 rounded-[10px] border-line-strong bg-background px-4 font-semibold">
              {pb.playing ? <Pause aria-hidden /> : <Play aria-hidden />} {pb.playing ? "Pause" : "Play"}
            </Button>
            <div className="flex min-w-0 flex-[1_1_240px] flex-col gap-1.5">
              <Slider aria-label="Game time" min={0} max={maxT} step={1} value={[t]} onValueChange={([v]) => pb.seek(v ?? 0)} className="[&_[data-slot=slider-range]]:bg-signal" />
              <div className="tabular flex justify-between text-[11px] text-faint">
                {[0, 1, 2, 3].map((i) => (
                  <span key={i}>{mmss((maxT * i) / 3)}</span>
                ))}
              </div>
            </div>
            <span className="tabular min-w-16 text-right font-heading text-[22px] font-bold" aria-live="off">
              {mmss(t)}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
            <div className="flex flex-col gap-1.5">
              <span className="eyebrow">Show</span>
              <Segmented<Range>
                size="sm"
                label="Time range"
                value={range}
                onChange={setRange}
                className="bg-background"
                options={[
                  { value: "clear", label: `First clear (to ${mmss(clearEnd)})` },
                  { value: "laning", label: "Laning phase (to 15:00)" },
                ]}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <span className="eyebrow">Heatmap window</span>
              <Segmented size="sm" label="Heatmap window" value={win} onChange={setWin} className="bg-background" options={[
                { value: "all", label: "0:00 → now" },
                { value: "120", label: "Last 2 min" },
                { value: "60", label: "Last 60 s" },
              ]} />
            </div>
            <div className="flex flex-col gap-1.5">
              <span className="eyebrow">Speed</span>
              <Segmented size="sm" label="Playback speed" value={String(pb.speed)} onChange={(v) => pb.setSpeed(Number(v))} className="bg-background" options={[
                { value: "10", label: "10×" },
                { value: "30", label: "30×" },
                { value: "90", label: "90×" },
              ]} />
            </div>
          </div>
        </Panel>

        <aside className="flex min-w-0 flex-[1_1_340px] flex-col gap-3.5">
          <Panel className="gap-2.5 p-[18px] sm:p-[18px]">
            <span className="flex items-center gap-2 text-xs font-semibold text-subtle">
              <span aria-hidden className={cn("size-2 rounded-[2px]", game.side === "blue" ? "bg-side-blue" : "bg-side-red")} />
              {formatDate(game.date)} · on {game.side} side
            </span>
            <span className="font-heading text-xl font-bold">
              vs {game.opponent} <span className={game.result === "win" ? "text-side-blue-text" : "text-loss"}>· {game.result === "win" ? "Win" : "Loss"}</span>
            </span>
            <span className="flex items-center gap-2 text-subtle">
              <ChampionIcon name={game.champion} className="size-7" />
              {playerHandle} on {game.champion} · {mmss(game.durationSec)}
            </span>
            {game.enemyJungler ? (
              <span className="flex items-center gap-2 text-[13px] text-subtle">
                <ChampionIcon name={game.enemyJungler.champion} className="size-5" />
                vs {game.enemyJungler.champion} in the enemy jungle
              </span>
            ) : null}
            <span className={cn("self-start rounded-md px-2 py-0.5 text-xs font-semibold text-background", opening.bg)}>{opening.label}</span>
            <span className="text-[13px] text-soft">{route}</span>
          </Panel>

          <Panel className="gap-1 p-[18px] sm:p-[18px]">
            <span className="eyebrow mb-1">Show</span>
            {LAYERS.map((l) => (
              <div key={l.id} className="flex min-h-8 items-center gap-2.5">
                <Checkbox
                  id={`layer-${l.id}`}
                  checked={layers[l.id]}
                  onCheckedChange={(c) => setLayers((prev) => ({ ...prev, [l.id]: c === true }))}
                />
                <span aria-hidden className={cn("size-3 rounded-[3px]", l.swatch)} />
                <Label htmlFor={`layer-${l.id}`} className="flex-1 cursor-pointer font-normal">
                  {l.label}
                </Label>
                <SourceTag provenance={l.provenance} />
              </div>
            ))}
          </Panel>

          <Panel className="gap-2 p-[18px] sm:p-[18px]">
            <span className="eyebrow">Key moments</span>
            {events.map((e, i) => (
              <div key={i} className="flex items-center gap-2.5 border-b border-line py-1.5">
                <span className="tabular w-11 font-semibold">{mmss(e.t)}</span>
                <span aria-hidden className={cn("size-2.5 shrink-0 rounded-[3px]", e.color)} />
                <span className="min-w-0 flex-1 text-[13px]">{e.text}</span>
                <Button variant="outline" size="sm" onClick={() => pb.seek(e.t)} aria-label={`Jump to ${mmss(e.t)}`} className="h-8 rounded-[7px] text-xs font-semibold text-side-blue-text">
                  Jump
                </Button>
              </div>
            ))}
          </Panel>
        </aside>
      </div>
    </section>
  );
}
