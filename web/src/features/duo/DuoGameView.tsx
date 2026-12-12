import { Pause, Play } from "lucide-react";
import { useEffect, useMemo } from "react";
import { ChampionIcon, ChampionMarker } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { NumberMarker, RiftMap } from "@/components/RiftMap";
import { SourceTag } from "@/components/SourceTag";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { source } from "@/data/source";
import type { DuoGame, DuoSkirmish, DuoTrip, PathSample } from "@/data/types";
import { useData } from "@/data/useData";
import { isJump, positionAt, toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { usePlayback } from "@/features/jungle/usePlayback";

const START = 90;
const END = 840;
const TRAIL = 30;

const toSamples = (p: [number, number, number][]): PathSample[] => p.map(([t, x, y]) => ({ t, x, y }));

/** Recent movement as polyline runs, broken at recalls, Teleports and gaps. */
function trail(path: PathSample[], t: number): string[] {
  const out: string[] = [];
  let cur: string[] = [];
  let prev: PathSample | null = null;
  for (let s = Math.max(START, t - TRAIL); s <= t; s += 2) {
    const p = positionAt(path, s);
    if (!p) continue;
    const here = { t: s, x: p.x, y: p.y };
    if (prev && isJump(prev, here)) {
      if (cur.length > 1) out.push(cur.join(" "));
      cur = [];
    }
    const v = toView(p);
    cur.push(`${v.x.toFixed(1)},${v.y.toFixed(1)}`);
    prev = here;
  }
  if (cur.length > 1) out.push(cur.join(" "));
  return out;
}

/** One game: the mid and his jungler moving together 1:30–14:00, with their duo trips and 2v2 fights. */
export function DuoGameView({
  games,
  trips,
  skirmishes,
  mid,
  gameId,
  onGameChange,
}: {
  games: DuoGame[];
  trips: DuoTrip[];
  skirmishes: DuoSkirmish[];
  mid: string;
  gameId: string | null;
  onGameChange: (id: string) => void;
}) {
  const withPaths = games.filter((g) => g.pathingFile && g.junglerPathingFile);
  const game = withPaths.find((g) => g.id === gameId) ?? withPaths[0];
  const midPath = useData(() => (game?.pathingFile ? source.getPathingGame(game.pathingFile) : Promise.resolve(null)), [game?.pathingFile]);
  const jgPath = useData(() => (game?.junglerPathingFile ? source.getPathingGame(game.junglerPathingFile) : Promise.resolve(null)), [game?.junglerPathingFile]);
  const mp = useMemo(() => (midPath.status === "ready" && midPath.data ? toSamples(midPath.data.path) : []), [midPath]);
  const everyone = useData(() => (game?.positionsFile ? source.getGamePositions(game.positionsFile) : Promise.resolve(null)), [game?.positionsFile]);
  // The eight players outside the duo, drawn faded behind it the whole time.
  const rest = useMemo(
    () =>
      everyone.status === "ready" && everyone.data && game
        ? everyone.data.players.filter((p) => p.champion !== game.champion && p.champion !== game.junglerChampion).map((p) => ({ champion: p.champion, ally: p.side === game.side, path: toSamples(p.path) }))
        : [],
    [everyone, game],
  );
  const jp = useMemo(() => (jgPath.status === "ready" && jgPath.data ? toSamples(jgPath.data.path) : []), [jgPath]);
  const pb = usePlayback(END, END, START);
  useEffect(() => pb.setSpeed(20), []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    pb.stop();
    pb.seek(END);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [game?.id]);

  if (!withPaths.length)
    return (
      <Panel>
        <SectionHeader title="Game by game" />
        <p className="m-0 text-subtle">Per-game paths for both players aren't exported for this team yet (run pathing-export), so the game view isn't available.</p>
      </Panel>
    );
  if (!game) return null;

  const t = Math.max(START, pb.t);
  const gTrips = trips.filter((x) => x.gameId === game.id);
  const gFights = skirmishes.filter((x) => x.gameId === game.id);
  // A little stronger around takedowns the duo was in (a trip ending in one, or a fight with kills).
  const nearTakedown =
    trips.some((x) => x.gameId === game.id && x.outcome === "takedown" && t >= x.t0 - 10 && t <= x.t1 + 5) ||
    skirmishes.some((f) => f.gameId === game.id && f.ourKills + f.theirKills > 0 && t >= f.t - 15 && t <= f.t + 10);
  // Deaths, as faded crosses where the champion died, until he respawned.
  const deaths = everyone.status === "ready" && everyone.data
    ? (everyone.data.deaths ?? []).filter((d) => t >= d.t && t <= d.t + Math.max(10, d.respawn ?? 10))
    : [];
  const dead = new Set(deaths.map((d) => d.champion));
  const others = rest.filter((p) => !dead.has(p.champion)).map((p) => ({ ...p, here: positionAt(p.path, t) })).filter((p) => p.here);
  const mHere = positionAt(mp, t);
  const jHere = positionAt(jp, t);
  const events = [
    ...gTrips.map((x, i) => ({ t: x.t0, dot: "bg-c9", text: `Duo trip ${i + 1} → ${x.area.toLowerCase()}: ${x.outcome}` })),
    ...gFights.map((f) => ({
      t: f.t,
      dot: f.result === "won" ? "bg-side-blue-text" : f.result === "lost" ? "bg-side-red" : "bg-neutral",
      text: `${f.twoVsTwo ? "2v2" : "Fight with his duo"} in the ${f.area.toLowerCase()}: ${f.result} ${f.ourKills}–${f.theirKills}`,
    })),
  ].sort((a, b) => a.t - b.t);

  return (
    <section id="duo-game" aria-labelledby="duo-game-h" className="flex scroll-mt-16 flex-col gap-3.5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <SectionHeader id="duo-game-h" title="Game by game" />
          <span className="max-w-[560px] text-[13px] text-subtle">
            Both of them from 1:30 to 14:00, with the last {TRAIL} seconds of movement trailing behind. Duo trips and fights appear as the clock passes them; the other eight players are drawn faded behind them, a little stronger around takedowns, so you can see who else was near; a faded cross marks where anyone died until he respawns.
          </span>
        </div>
        <div className="flex min-w-0 flex-[0_1_520px] flex-col gap-1.5">
          <Label htmlFor="duo-game-select" className="eyebrow text-xs">
            Game (latest first)
          </Label>
          <Select value={game.id} onValueChange={onGameChange}>
            <SelectTrigger id="duo-game-select" className="h-11 w-full rounded-[10px] border-line-strong bg-surface">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {withPaths.map((g) => (
                <SelectItem key={g.id} value={g.id}>
                  <ChampionIcon name={g.champion} className="size-5" />
                  <ChampionIcon name={g.junglerChampion} className="size-5" />
                  {formatDate(g.date)} · vs {g.opponent} · {g.result === "win" ? "Win" : "Loss"} · {g.trips} trips
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      <div className="flex flex-wrap items-start gap-4">
        <Panel className="min-w-0 flex-[999_1_520px] gap-3 p-4 sm:p-4">
          <div className="mx-auto w-full max-w-[620px]">
            <RiftMap label={`${mid} and ${game.jungler} at ${mmss(t)} vs ${game.opponent}`}>
              {trail(jp, t).map((pts, i) => (
                <polyline key={`j${i}`} points={pts} fill="none" className="stroke-invade" strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
              ))}
              {trail(mp, t).map((pts, i) => (
                <polyline key={`m${i}`} points={pts} fill="none" className="stroke-signal" strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
              ))}
              {gTrips
                .filter((x) => x.t0 <= t)
                .map((x, i) => {
                  const v = toView(x);
                  return <NumberMarker key={`n${i}`} x={v.x} y={v.y} n={i + 1} r={11} className="stroke-c9" />;
                })}
              {gFights
                .filter((f) => f.t <= t)
                .map((f, i) => {
                  const v = toView(f);
                  const cls = f.result === "won" ? "fill-side-blue-text" : f.result === "lost" ? "fill-side-red" : "fill-neutral";
                  return <rect key={`f${i}`} x={v.x - 7} y={v.y - 7} width={14} height={14} transform={`rotate(45 ${v.x} ${v.y})`} className={cls} stroke="var(--fl-text)" strokeWidth={1.5} />;
                })}
              {others.map((p) => (
                <g key={`o${p.champion}`} opacity={nearTakedown ? 0.55 : 0.35} className="pointer-events-none transition-opacity duration-500">
                  <ChampionMarker {...toView(p.here!)} name={p.champion} r={10} ringClass={p.ally ? "fill-side-blue-text" : "fill-side-red"} />
                </g>
              ))}
              {deaths.map((d) => {
                const v = toView(d);
                const cls = d.side === game.side ? "stroke-side-blue-text" : "stroke-side-red";
                return (
                  <g key={`d${d.t}${d.id}`} opacity={0.6} className="pointer-events-none">
                    <title>{`${d.champion} died at ${mmss(d.t)}`}</title>
                    <line x1={v.x - 9} y1={v.y - 9} x2={v.x + 9} y2={v.y + 9} className={cls} strokeWidth={3.5} strokeLinecap="round" />
                    <line x1={v.x - 9} y1={v.y + 9} x2={v.x + 9} y2={v.y - 9} className={cls} strokeWidth={3.5} strokeLinecap="round" />
                  </g>
                );
              })}
              {jHere ? <ChampionMarker {...toView(jHere)} name={game.junglerChampion} ringClass="fill-invade" /> : null}
              {mHere ? <ChampionMarker {...toView(mHere)} name={game.champion} ringClass="fill-signal" /> : null}
            </RiftMap>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-subtle">
            <span className="flex items-center gap-1.5"><span aria-hidden className="h-1 w-5 rounded bg-signal" /> {mid} ({game.champion})</span>
            <span className="flex items-center gap-1.5"><span aria-hidden className="h-1 w-5 rounded bg-invade" /> {game.jungler} ({game.junglerChampion})</span>
            <span className="flex items-center gap-1.5"><span aria-hidden className="size-3 rounded-full border-2 border-c9" /> duo trip</span>
            <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rotate-45 bg-side-blue-text" /> fight won · <span className="size-2.5 rotate-45 bg-side-red" /> lost</span>
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="size-3 rounded-full border-2 border-side-blue-text opacity-50" /> his teammates ·{" "}
              <span aria-hidden className="size-3 rounded-full border-2 border-side-red opacity-50" /> enemies, faded (a little stronger around takedowns)
            </span>
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="font-bold text-side-blue-text opacity-70">✕</span>
              <span aria-hidden className="font-bold text-side-red opacity-70">✕</span> where a teammate or enemy died, until he respawns
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={pb.toggle} className="h-10 rounded-[10px] border-line-strong bg-background px-3.5 font-semibold">
              {pb.playing ? <Pause aria-hidden /> : <Play aria-hidden />} {pb.playing ? "Pause" : "Play"}
            </Button>
            <div className="flex min-w-0 flex-[1_1_220px] flex-col gap-1.5">
              <Slider aria-label="Game time" min={START} max={END} step={1} value={[t]} onValueChange={([v]) => pb.seek(v ?? START)} className="[&_[data-slot=slider-range]]:bg-signal" />
              <div className="tabular flex justify-between text-[11px] text-faint">
                {[START, 300, 510, 720, END].map((x) => (
                  <span key={x}>{mmss(x)}</span>
                ))}
              </div>
            </div>
            <span className="tabular min-w-16 text-right font-heading text-[22px] font-bold">{mmss(t)}</span>
          </div>
          {midPath.status === "loading" || jgPath.status === "loading" ? <p className="m-0 text-xs text-subtle" role="status">Loading paths…</p> : null}
        </Panel>
        <aside className="flex min-w-0 flex-[1_1_320px] flex-col gap-3.5">
          <Panel className="gap-2 p-[18px] sm:p-[18px]">
            <span className="flex items-center gap-2 text-xs font-semibold text-subtle">
              <span aria-hidden className={cn("size-2 rounded-[2px]", game.side === "blue" ? "bg-side-blue" : "bg-side-red")} />
              {formatDate(game.date)} · {game.side} side
            </span>
            <span className="font-heading text-xl font-bold">
              vs {game.opponent} <span className={game.result === "win" ? "text-side-blue-text" : "text-loss"}>· {game.result === "win" ? "Win" : "Loss"}</span>
            </span>
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-subtle">
              <span>{game.trips} duo trips</span>
              <span>
                2v2s {game.twoVsTwo.won}–{game.twoVsTwo.lost}
              </span>
              <span>
                joined {game.gankJoin.k} of {game.gankJoin.n} side ganks
              </span>
              {game.duoGold10 !== null ? (
                <span className="flex items-center gap-1">
                  duo gold at 10:00 {game.duoGold10 >= 0 ? "+" : ""}
                  {game.duoGold10} <SourceTag provenance={{ source: "event", assumptions: ["A1"] }} />
                </span>
              ) : null}
            </span>
          </Panel>
          <Panel className="gap-1.5 p-[18px] sm:p-[18px]">
            <span className="eyebrow">Key moments</span>
            {events.length === 0 ? <span className="text-[13px] text-subtle">No duo trips or fights with both of them this game.</span> : null}
            {events.map((e, i) => (
              <div key={i} className="flex items-center gap-2.5 border-b border-line py-1.5">
                <span className="tabular w-11 font-semibold">{mmss(e.t)}</span>
                <span aria-hidden className={cn("size-2.5 shrink-0 rounded-[3px]", e.dot)} />
                <span className="min-w-0 flex-1 text-[13px]">{e.text}</span>
                <Button variant="outline" size="sm" onClick={() => pb.seek(Math.min(END, e.t + 10))} aria-label={`Jump to ${mmss(e.t)}`} className="h-8 rounded-[7px] text-xs font-semibold text-side-blue-text">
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
