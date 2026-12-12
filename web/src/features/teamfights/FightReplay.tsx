import { Flag, Hourglass, Maximize, Minus, Pause, Play, Plus, RotateCcw, Skull, Sparkles, Zap } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useChampionIcon } from "@/components/ChampionIcon";
import { Panel } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import { Slider } from "@/components/ui/slider";
import type { MapPoint, PathSample, Provenance, Teamfight, TeamfightPlayer, TeamfightReplay, TeamfightUlt } from "@/data/types";
import { isJump, positionAt, toView, VIEW } from "@/lib/rift";
import { initials, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";

type Speed = "1" | "2" | "4";
const TRAIL = 8; // seconds of trail behind each champion
const FLASH = 2; // seconds an ult cast stays highlighted
const TP_CHANNEL = 4; // a Teleport channels about 4 s before landing (the feed only shows the jump)
const TP_BURST = 1.5; // seconds the landing burst shows
const MIN_VIEW = 40; // most zoomed in: a square this many view units wide
const OBJ_SHOW = 4; // seconds an objective taken stays marked on the map

interface Track {
  p: TeamfightPlayer;
  path: (PathSample & { alive: boolean })[];
  deaths: number[];
  teleports: TeamfightReplay["players"][string]["teleports"];
  ult: TeamfightReplay["players"][string]["ult"];
}

type Structure = TeamfightReplay["structures"][number];
type Monster = TeamfightReplay["monsters"][number];
const isDown = (s: Structure, t: number) => s.down.some(([a, b]) => t >= a && (b === null || t < b));

/** Each pit at time t: the monster that's up, or the next one coming and how long until it spawns. */
function pitsAt(monsters: Monster[], t: number) {
  const out: { pit: Monster["pit"]; m: Monster; up: boolean; inS: number }[] = [];
  for (const pit of ["dragon", "baron", "atakhan"] as const) {
    const ms = monsters.filter((m) => m.pit === pit).sort((a, b) => a.spawn - b.spawn);
    const up = ms.find((m) => m.spawn <= t && (m.taken === null || t < m.taken));
    if (up) out.push({ pit, m: up, up: true, inS: 0 });
    else {
      const next = ms.find((m) => m.spawn > t);
      if (next) out.push({ pit, m: next, up: false, inS: next.spawn - t });
    }
  }
  return out;
}

/** Dead at t: died at or before t and not seen alive again since. */
function deathAt(tr: Track, t: number): number | null {
  const d = [...tr.deaths].reverse().find((x) => x <= t);
  if (d === undefined) return null;
  const back = tr.path.some((s) => s.alive && s.t > d + 2 && s.t <= t);
  return back ? null : d;
}

/** Ult likely up at t (A28): level 6 reached, no use within the estimated cooldown. null = not estimated. */
function ultReady(tr: Track, t: number): boolean | null {
  const u = tr.ult;
  if (!u) return null;
  if (u.level6 === null || u.level6 > t) return false;
  return !u.uses.some((x) => x <= t && t < x + u.cooldown);
}

export function FightReplay({
  fight,
  players,
  ults,
  replay,
  colour,
  teamName,
  opp,
  provenance,
}: {
  fight: Teamfight;
  players: TeamfightPlayer[];
  ults: TeamfightUlt[];
  replay: TeamfightReplay;
  colour: string;
  teamName: string;
  opp: string;
  provenance: { fight: Provenance; ults: Provenance; advantage: Provenance };
}) {
  const [t, setT] = useState(replay.from);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<Speed>("2");
  const tRef = useRef(t);
  tRef.current = t;

  // Reset when another fight is opened.
  useEffect(() => {
    setT(replay.from);
    setPlaying(false);
  }, [fight.id, replay.from]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const next = tRef.current + ((now - last) / 1000) * Number(speed);
      last = now;
      if (next >= replay.to) {
        setT(replay.to);
        setPlaying(false);
        return;
      }
      setT(next);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, replay.to]);

  const tracks: Track[] = useMemo(
    () =>
      players.map((p) => {
        const r = replay.players[p.id];
        return {
          p,
          path: (r?.samples ?? []).map(([st, x, y, alive]) => ({ t: st, x, y, alive: alive === 1 })),
          deaths: r?.deaths ?? [],
          teleports: r?.teleports ?? [],
          ult: r?.ult ?? null,
        };
      }),
    [players, replay],
  );

  // Zoom on the area the fight's players move through, as a square around it.
  const box = useMemo(() => {
    const pts: MapPoint[] = [fight.pos];
    for (const tr of tracks) {
      if (!tr.p.present) continue;
      for (const s of tr.path) if (s.t >= fight.t0 - 15 && s.t <= fight.t1 + 10) pts.push(s);
    }
    // Teleports into the fight: show where they start as well as where they land.
    for (const tr of tracks) {
      for (const tp of tr.teleports) if (tp.t1 >= replay.from && tp.t1 <= replay.to) pts.push(tp.from, tp.to);
    }
    const v = pts.map(toView);
    const xs = v.map((p) => p.x);
    const ys = v.map((p) => p.y);
    const pad = 30;
    let x0 = Math.min(...xs) - pad;
    let x1 = Math.max(...xs) + pad;
    let y0 = Math.min(...ys) - pad;
    let y1 = Math.max(...ys) + pad;
    const size = Math.min(VIEW, Math.max(240, x1 - x0, y1 - y0));
    const cx = (x0 + x1) / 2;
    const cy = (y0 + y1) / 2;
    x0 = Math.min(Math.max(cx - size / 2, 0), VIEW - size);
    y0 = Math.min(Math.max(cy - size / 2, 0), VIEW - size);
    return { x0, y0, size };
  }, [tracks, fight, replay]);
  // Zoom / pan on top of the automatic box: null = the box. Markers keep their on-screen size, so zooming in spreads
  // out a crowded fight.
  const [view, setView] = useState<{ x0: number; y0: number; size: number } | null>(null);
  useEffect(() => setView(null), [fight.id]);
  const v = view ?? box;
  const clampView = (x0: number, y0: number, size: number) => {
    const sz = Math.min(VIEW, Math.max(MIN_VIEW, size));
    return { x0: Math.min(Math.max(x0, 0), VIEW - sz), y0: Math.min(Math.max(y0, 0), VIEW - sz), size: sz };
  };
  const zoomAt = (factor: number, fx = 0.5, fy = 0.5) =>
    setView((cur) => {
      const c = cur ?? box;
      const size = Math.min(VIEW, Math.max(MIN_VIEW, c.size / factor));
      return clampView(c.x0 + fx * c.size - fx * size, c.y0 + fy * c.size - fy * size, size);
    });
  const mapRef = useRef<HTMLDivElement>(null);
  const zoomRef = useRef(zoomAt);
  zoomRef.current = zoomAt;
  useEffect(() => {
    const el = mapRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      // Pinch (sent as Ctrl + wheel) or Ctrl/⌘ + scroll zooms; a plain scroll keeps scrolling the page.
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      zoomRef.current(Math.exp(-e.deltaY * 0.002), (e.clientX - rect.left) / rect.width, (e.clientY - rect.top) / rect.height);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);
  const drag = useRef<{ x: number; y: number; v: { x0: number; y0: number; size: number } } | null>(null);
  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, y: e.clientY, v };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || !mapRef.current) return;
    const k = d.v.size / mapRef.current.getBoundingClientRect().width;
    setView(clampView(d.v.x0 - (e.clientX - d.x) * k, d.v.y0 - (e.clientY - d.y) * k, d.v.size));
  };
  const onPointerUp = () => {
    drag.current = null;
  };
  const zoomLevel = box.size / v.size;
  const r = v.size * 0.026; // marker radius in view units

  const phase = t < fight.t0 ? "Before the fight" : t <= fight.t1 ? "Fight" : "After the fight";
  const events = useMemo(
    () =>
      [
        // Every ult used in the replay window: the fight's own (with casts and reach) plus ults used just before or after it.
        ...ults.map((u) => ({ t: u.t, us: u.us, kind: "ult" as const, text: `${u.champion} ult${u.casts > 1 ? ` (${u.casts} casts)` : ""}${u.reach === "long_range" ? " from range" : u.reach === "travel" ? " (travel)" : ""}` })),
        ...tracks.flatMap((tr) =>
          (tr.ult?.uses ?? [])
            .filter((u) => u >= replay.from && u <= replay.to && !ults.some((f) => f.player === tr.p.id && Math.abs(f.t - u) <= 1))
            .map((u) => ({ t: u, us: tr.p.us, kind: "ult" as const, text: `${tr.p.champion} ult${u < fight.t0 - 10 ? " (before the fight)" : u > fight.t1 ? " (after the fight)" : ""}` })),
        ),
        ...tracks.flatMap((tr) =>
          tr.deaths.filter((d) => d >= replay.from && d <= replay.to).map((d) => ({ t: d, us: tr.p.us, kind: "death" as const, text: `${tr.p.champion} (${tr.p.name}) died` })),
        ),
        ...tracks.flatMap((tr) =>
          tr.teleports
            .filter((tp) => tp.t1 >= replay.from && tp.t1 <= replay.to)
            .map((tp) => ({ t: Math.max(tp.t0, tp.t1 - TP_CHANNEL), us: tr.p.us, kind: "tp" as const, text: `${tr.p.champion} Teleports in from ${tp.fromZone.toLowerCase()} (lands ${mmss(tp.t1)})` })),
        ),
        ...(replay.monsters ?? [])
          .filter((m) => m.spawn >= replay.from && m.spawn <= replay.to)
          .map((m) => ({ t: m.spawn, us: true, kind: "spawn" as const, text: `${m.name} spawned` })),
        ...(replay.objectives ?? []).map((o) => ({ t: o.t, us: o.by === "us", kind: "obj" as const, text: `${o.by === "us" ? teamName : opp} took ${o.name}` })),
      ].sort((a, b) => a.t - b.t || (a.kind === "ult" ? -1 : 1)),
    [ults, tracks, replay],
  );
  const span = replay.to - replay.from;
  const at = (x: number) => `${((x - replay.from) / span) * 100}%`;
  const seek = (x: number) => {
    setPlaying(false);
    setT(Math.max(replay.from, Math.min(replay.to, x)));
  };

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]">
      <Panel className="gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold">
            Replay <SourceTag provenance={provenance.fight} />
            <span className="flex items-center gap-1.5 text-xs font-normal text-soft">
              <span aria-hidden className="size-2.5 rounded-full" style={{ background: colour }} /> {teamName}
            </span>
            <span className="flex items-center gap-1.5 text-xs font-normal text-soft">
              <span aria-hidden className="size-2.5 rounded-full bg-side-red" /> {opp}
            </span>
          </span>
          <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", phase === "Fight" ? "bg-loss/20 text-loss" : "bg-raised text-subtle")}>
            {phase} · {mmss(t)}
          </span>
        </div>
        <div
          ref={mapRef}
          className="relative cursor-grab touch-none select-none active:cursor-grabbing"
          style={{ ["--fl-team" as string]: colour }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <div className="absolute top-2 right-2 z-10 flex items-center gap-1 rounded-full border border-line bg-surface/90 p-1 text-[13px]" onPointerDown={(e) => e.stopPropagation()}>
            <button type="button" aria-label="Zoom out" onClick={() => zoomAt(1 / 1.5)} disabled={v.size >= VIEW} className="flex size-7 items-center justify-center rounded-full hover:bg-surface-hover disabled:opacity-40">
              <Minus className="size-4" aria-hidden />
            </button>
            <span className="tabular w-10 text-center text-xs text-subtle">{zoomLevel.toFixed(1)}×</span>
            <button type="button" aria-label="Zoom in" onClick={() => zoomAt(1.5)} disabled={v.size <= MIN_VIEW} className="flex size-7 items-center justify-center rounded-full hover:bg-surface-hover disabled:opacity-40">
              <Plus className="size-4" aria-hidden />
            </button>
            <button type="button" aria-label="Reset zoom" onClick={() => setView(null)} disabled={!view} className="flex h-7 items-center gap-1 rounded-full px-2 text-xs hover:bg-surface-hover disabled:opacity-40">
              <Maximize className="size-3.5" aria-hidden /> Fit
            </button>
          </div>
          <span className="pointer-events-none absolute bottom-2 left-2 z-10 rounded-full bg-surface/85 px-2.5 py-1 text-[11px] text-subtle">
            Pinch or Ctrl/⌘ + scroll to zoom · drag to move
          </span>
          <RiftMap label={`Replay of the fight at ${mmss(fight.t0)}`} viewBox={`${v.x0} ${v.y0} ${v.size} ${v.size}`}>
            {t >= fight.t0 && t <= fight.t1 ? (
              <circle cx={toView(fight.pos).x} cy={toView(fight.pos).y} r={(2500 / 15000) * VIEW} fill="none" className="stroke-loss/70" strokeDasharray={`${v.size * 0.012} ${v.size * 0.012}`} strokeWidth={v.size * 0.004} />
            ) : null}
            {(replay.structures ?? []).map((s) => (
              <StructureMark key={s.id} s={s} down={isDown(s, t)} r={r} colour={colour} />
            ))}
            {pitsAt(replay.monsters ?? [], t).map((p) => (p.m.pos ? <PitMark key={p.pit} p={p} r={r} colour={colour} /> : null))}
            {tracks.map((tr) => (
              <Trail key={tr.p.id} tr={tr} t={t} width={v.size * 0.006} />
            ))}
            {tracks.flatMap((tr) => tr.teleports.map((tp, i) => <TeleportFx key={`${tr.p.id}-${i}`} tp={tp} t={t} r={r} />))}
            {(replay.objectives ?? []).map((o, i) =>
              o.pos && t >= o.t && t < o.t + OBJ_SHOW ? (
                <g key={i} transform={`translate(${toView(o.pos).x} ${toView(o.pos).y})`} aria-hidden>
                  <circle r={r * 2.2} fill="none" stroke={o.by === "us" ? colour : "var(--fl-side-red)"} strokeWidth={r * 0.25} opacity={1 - (t - o.t) / OBJ_SHOW} />
                  <rect x={-r * 3.2} y={-r * 3.6} width={r * 6.4} height={r * 1.3} rx={r * 0.4} fill={o.by === "us" ? colour : "var(--fl-side-red)"} />
                  <text y={-r * 2.65} textAnchor="middle" fontSize={r * 0.8} fontWeight={700} fill="#fff">
                    {o.name}
                  </text>
                </g>
              ) : null,
            )}
            {tracks.map((tr) => {
              const dead = deathAt(tr, t);
              const pos = dead !== null ? positionAt(tr.path, dead) : positionAt(tr.path, t);
              if (!pos) return null;
              const flash = (tr.ult?.uses ?? ults.filter((u) => u.player === tr.p.id).map((u) => u.t)).some((u) => t >= u && t < u + FLASH);
              return (
                <Marker key={tr.p.id} at={toView(pos)} r={r} player={tr.p} dead={dead !== null} ready={dead === null ? ultReady(tr, t) : null} flash={flash && dead === null} />
              );
            })}
          </RiftMap>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="relative h-4" aria-hidden>
            <div className="absolute top-1.5 h-1 rounded bg-loss/30" style={{ left: at(fight.t0), width: `${((fight.t1 - fight.t0) / span) * 100}%` }} />
            {events.map((e, i) => (
              <span key={i} className="absolute top-0 -translate-x-1/2" style={{ left: at(e.t) }}>
                {e.kind === "spawn" ? <Hourglass className="size-3 text-ward" /> : e.kind === "obj" ? <Flag className="size-3.5" style={{ color: e.us ? colour : "var(--fl-side-red)" }} /> : e.kind === "tp" ? <Sparkles className="size-3 text-invade" /> : e.kind === "ult" ? <Zap className="size-3 text-ward" /> : <Skull className={cn("size-3", e.us ? "text-[var(--fl-team)]" : "text-side-red-text")} style={e.us ? { color: colour } : undefined} />}
              </span>
            ))}
          </div>
          <Slider value={[t]} min={replay.from} max={replay.to} step={0.25} onValueChange={([v]) => seek(v!)} aria-label="Scrub through the fight" />
          <div className="flex justify-between text-xs text-faint">
            <span>{mmss(replay.from)}</span>
            <span>fight {mmss(fight.t0)}–{mmss(fight.t1)}</span>
            <span>{mmss(replay.to)}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => (t >= replay.to ? (setT(replay.from), setPlaying(true)) : setPlaying(!playing))}
              className="flex min-h-9 items-center gap-1.5 rounded-full bg-foreground px-4 text-[13px] font-semibold text-background"
            >
              {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />} {playing ? "Pause" : t >= replay.to ? "Replay" : "Play"}
            </button>
            <button type="button" onClick={() => seek(fight.t0 - 5)} className="flex min-h-9 items-center gap-1.5 rounded-full border border-line-strong px-3 text-[13px] text-soft hover:bg-surface-hover">
              <RotateCcw className="size-3.5" aria-hidden /> Jump to fight
            </button>
          </div>
          <Segmented label="Speed" size="sm" value={speed} onChange={setSpeed} options={[{ value: "1", label: "1×" }, { value: "2", label: "2×" }, { value: "4", label: "4×" }]} />
        </div>
        <ReplayLegend colour={colour} teamName={teamName} opp={opp} />
      </Panel>

      <Panel className="gap-2">
        <span className="flex items-center justify-between text-sm font-semibold">
          Play by play <SourceTag provenance={provenance.ults} />
        </span>
        <MapState replay={replay} t={t} colour={colour} teamName={teamName} opp={opp} />
        <ol className="m-0 flex list-none flex-col gap-0.5 p-0">
          {events.map((e, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => seek(e.kind === "tp" ? e.t + 1 : e.t - 2)}
                className={cn("flex w-full items-center gap-3 rounded-md px-2 py-1 text-left text-[13px] hover:bg-surface-hover", e.t > t && "opacity-45")}
              >
                <span className="tabular w-11 text-subtle">{mmss(e.t)}</span>
                {e.kind === "spawn" ? <Hourglass className="size-3.5 shrink-0 text-ward" aria-hidden /> : e.kind === "obj" ? <Flag className="size-3.5 shrink-0" style={{ color: e.us ? colour : "var(--fl-side-red)" }} aria-hidden /> : e.kind === "tp" ? <Sparkles className="size-3.5 shrink-0 text-invade" aria-hidden /> : e.kind === "ult" ? <Zap className="size-3.5 shrink-0 text-ward" aria-hidden /> : <Skull className="size-3.5 shrink-0 text-loss" aria-hidden />}
                {e.kind === "spawn" ? (
                  <span className="font-semibold text-ward">{e.text}</span>
                ) : e.kind === "obj" ? (
                  <span className="rounded px-1.5 py-0.5 font-semibold" style={{ background: `color-mix(in srgb, ${e.us ? colour : "var(--fl-side-red)"} 22%, transparent)` }}>
                    {e.text}
                  </span>
                ) : (
                  <span className={e.us ? "" : "text-side-red-text"}>{e.text}</span>
                )}
              </button>
            </li>
          ))}
        </ol>
        <span className="mt-auto text-xs text-subtle">
          Click a line to jump there. Positions are sampled every ~3 s and drawn in between; the feed has ultimates and deaths, Teleports are read from movement (no Q/W/E, Flash or damage). Fight style (A29) comes next.
        </span>
      </Panel>
    </div>
  );
}

/** Teleport: a swirl at the champion during the ~4 s channel, a pulsing ring where they'll land, a dashed line between,
 *  then a burst on landing. Timing of the channel is assumed; the feed only shows the jump (A20). */
function TeleportFx({ tp, t, r }: { tp: Track["teleports"][number]; t: number; r: number }) {
  const start = Math.max(tp.t0, tp.t1 - TP_CHANNEL);
  if (t < start || t > tp.t1 + TP_BURST) return null;
  const a = toView(tp.from);
  const b = toView(tp.to);
  if (t <= tp.t1) {
    const k = (t - start) / Math.max(tp.t1 - start, 0.1); // 0 → 1 over the channel
    return (
      <g aria-hidden>
        <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="stroke-invade" strokeOpacity={0.6} strokeWidth={r * 0.14} strokeDasharray={`${r * 0.5} ${r * 0.4}`} />
        <g transform={`translate(${a.x} ${a.y}) rotate(${t * 240})`}>
          <circle r={r * 1.75} fill="none" className="stroke-invade" strokeWidth={r * 0.22} strokeDasharray={`${r * 1.2} ${r * 0.7}`} />
        </g>
        <circle cx={b.x} cy={b.y} r={r * (0.6 + 1.2 * k)} className="fill-invade/20 stroke-invade" strokeWidth={r * 0.16} />
        <circle cx={b.x} cy={b.y} r={r * 0.35} className="fill-invade" opacity={0.5 + 0.5 * Math.sin(t * 12)} />
      </g>
    );
  }
  const k = (t - tp.t1) / TP_BURST; // 0 → 1 after landing
  return <circle cx={b.x} cy={b.y} r={r * (1.3 + 1.6 * k)} fill="none" className="stroke-invade" strokeOpacity={1 - k} strokeWidth={r * 0.3} aria-hidden />;
}

/** A tower (square) or inhibitor (diamond) in its owner's colour; down = an empty grey outline. */
function StructureMark({ s, down, r, colour }: { s: Structure; down: boolean; r: number; colour: string }) {
  const p = toView(s.pos);
  const k = r * (s.kind === "inhibitor" ? 0.55 : 0.5);
  const fill = s.owner === "us" ? colour : "var(--fl-side-red)";
  return (
    <g transform={`translate(${p.x} ${p.y})${s.kind === "inhibitor" ? " rotate(45)" : ""}`}>
      <title>{`${s.name} (${s.owner === "us" ? "scouted team" : "opponent"}) · ${down ? "down" : "standing"}`}</title>
      <rect x={-k} y={-k} width={k * 2} height={k * 2} rx={k * 0.2} fill={down ? "none" : fill} stroke={down ? "var(--fl-text-faint)" : "var(--background)"} strokeWidth={k * 0.3} strokeDasharray={down ? `${k * 0.4} ${k * 0.3}` : undefined} opacity={down ? 0.7 : 0.95} />
    </g>
  );
}

/** A pit: the monster that's up (gold), or the next one with a countdown (grey). */
function PitMark({ p, r, colour }: { p: ReturnType<typeof pitsAt>[number]; r: number; colour: string }) {
  void colour;
  const pos = toView(p.m.pos!);
  const label = p.up ? `${p.m.name} up` : `${p.m.name} ${mmss(p.inS)}`;
  const w = r * (label.length * 0.5 + 1.2);
  return (
    <g transform={`translate(${pos.x} ${pos.y})`} aria-hidden>
      <circle r={r * 1.1} className={p.up ? "fill-ward/30 stroke-ward" : "fill-background/60 stroke-faint"} strokeWidth={r * 0.18} strokeDasharray={p.up ? undefined : `${r * 0.3} ${r * 0.25}`} />
      <rect x={-w / 2} y={r * 1.35} width={w} height={r * 1.15} rx={r * 0.35} className={p.up ? "fill-ward" : "fill-raised"} opacity={0.95} />
      <text y={r * 2.2} textAnchor="middle" fontSize={r * 0.78} fontWeight={700} className={p.up ? "fill-background" : "fill-soft"}>
        {label}
      </text>
    </g>
  );
}

/** What's up at time t: each pit's monster or its spawn timer, and towers / inhibitors standing per team. */
function MapState({ replay, t, colour, teamName, opp }: { replay: TeamfightReplay; t: number; colour: string; teamName: string; opp: string }) {
  const pits = pitsAt(replay.monsters ?? [], t);
  const st = replay.structures ?? [];
  const count = (owner: "us" | "them", kind: Structure["kind"]) => {
    const all = st.filter((s) => s.owner === owner && s.kind === kind);
    return `${all.filter((s) => !isDown(s, t)).length}/${all.length}`;
  };
  if (!pits.length && !st.length) return null;
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-line bg-background px-3 py-2 text-[13px]">
      <span className="text-[11px] font-semibold tracking-wide text-subtle uppercase">At {mmss(t)}</span>
      {pits.map((p) => (
        <span key={p.pit} className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5">
            <Hourglass className={cn("size-3.5", p.up ? "text-ward" : "text-faint")} aria-hidden /> {p.m.name}
          </span>
          <span className={cn("tabular font-semibold", p.up ? "text-ward" : "text-subtle")}>{p.up ? `up since ${mmss(p.m.spawn)}` : `spawns in ${mmss(p.inS)}`}</span>
        </span>
      ))}
      {st.length ? (
        <span className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-1.5">
          <span className="text-subtle">Towers · inhibitors standing</span>
          <span className="flex gap-3">
            <span className="tabular font-semibold" style={{ color: colour }} title={teamName}>
              {count("us", "turret")} · {count("us", "inhibitor")}
            </span>
            <span className="tabular font-semibold text-side-red-text" title={opp}>
              {count("them", "turret")} · {count("them", "inhibitor")}
            </span>
          </span>
        </span>
      ) : null}
    </div>
  );
}

function Trail({ tr, t, width }: { tr: Track; t: number; width: number }) {
  if (deathAt(tr, t) !== null) return null;
  const pts: string[] = [];
  let prev: PathSample | null = null;
  for (let s = Math.max(t - TRAIL, tr.path[0]?.t ?? t); s <= t; s += 1) {
    const p = positionAt(tr.path, s);
    if (!p) continue;
    const cur = { ...p, t: s };
    if (prev && isJump(prev, cur)) pts.length = 0;
    const v = toView(p);
    pts.push(`${v.x},${v.y}`);
    prev = cur;
  }
  if (pts.length < 2) return null;
  return (
    <polyline
      points={pts.join(" ")}
      fill="none"
      className={tr.p.us ? "stroke-[var(--fl-team)]" : "stroke-side-red"}
      strokeOpacity={0.55}
      strokeWidth={width}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  );
}

/** A champion on the replay: team ring, gold ring + "R" badge when the ult is likely up, dimmed with a cross when dead. */
function Marker({ at, r, player, dead, ready, flash }: { at: { x: number; y: number }; r: number; player: TeamfightPlayer; dead: boolean; ready: boolean | null; flash: boolean }) {
  const url = useChampionIcon(player.champion);
  const clipId = `rp-${player.id}`;
  return (
    <g transform={`translate(${at.x} ${at.y})`}>
      <title>{`${player.champion} · ${player.name}${dead ? " · dead" : ready === true ? " · ult likely up" : ready === false ? " · ult likely down" : ""}`}</title>
      {flash ? <circle r={r * 2.1} className="fill-ward/25 stroke-ward" strokeWidth={r * 0.12} /> : null}
      {ready ? <circle r={r * 1.42} fill="none" className="stroke-ward" strokeWidth={r * 0.18} /> : null}
      <g opacity={dead ? 0.35 : 1}>
      <circle r={r * 1.15} className={player.us ? "fill-[var(--fl-team)]" : "fill-side-red"} />
      <defs>
        <clipPath id={clipId}>
          <circle r={r} />
        </clipPath>
      </defs>
      {url ? (
        <image href={url} x={-r} y={-r} width={r * 2} height={r * 2} clipPath={`url(#${clipId})`} preserveAspectRatio="xMidYMid slice" style={dead ? { filter: "grayscale(1)" } : undefined} />
      ) : (
        <>
          <circle r={r} className="fill-background" />
          <text y={r * 0.35} textAnchor="middle" fontSize={r * 0.9} fontWeight={700} className="fill-foreground">
            {initials(player.champion)}
          </text>
        </>
      )}
      </g>
      {ready ? (
        <g transform={`translate(${r * 0.95} ${-r * 0.95})`}>
          <circle r={r * 0.48} className="fill-ward stroke-background" strokeWidth={r * 0.08} />
          <text y={r * 0.17} textAnchor="middle" fontSize={r * 0.55} fontWeight={800} className="fill-background font-sans">
            R
          </text>
        </g>
      ) : null}
      {dead ? (
        <g strokeLinecap="round">
          <g className="stroke-background" strokeWidth={r * 0.5}>
            <line x1={-r * 0.85} y1={-r * 0.85} x2={r * 0.85} y2={r * 0.85} />
            <line x1={r * 0.85} y1={-r * 0.85} x2={-r * 0.85} y2={r * 0.85} />
          </g>
          <g className="stroke-side-red" strokeWidth={r * 0.28}>
            <line x1={-r * 0.85} y1={-r * 0.85} x2={r * 0.85} y2={r * 0.85} />
            <line x1={r * 0.85} y1={-r * 0.85} x2={-r * 0.85} y2={r * 0.85} />
          </g>
        </g>
      ) : null}
    </g>
  );
}

function ReplayLegend({ colour, teamName, opp }: { colour: string; teamName: string; opp: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-subtle">
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-full" style={{ background: colour }} /> {teamName}
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-full bg-side-red" /> {opp}
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="flex size-3.5 items-center justify-center rounded-full bg-ward text-[8px] font-extrabold text-background">R</span> gold ring = ult likely up (estimated)
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="font-bold text-loss">✕</span> dimmed with a cross = dead
      </span>
      <span className="flex items-center gap-1.5">
        <Zap className="size-3 text-ward" aria-hidden /> gold burst = ult cast
      </span>
      <span className="flex items-center gap-1.5">
        <Sparkles className="size-3 text-invade" aria-hidden /> purple swirl and landing ring = Teleport (from movement, A20)
      </span>
    </div>
  );
}
