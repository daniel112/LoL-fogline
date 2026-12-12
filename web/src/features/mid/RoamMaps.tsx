import { useMemo, useState } from "react";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { NumberMarker, RiftMap } from "@/components/RiftMap";
import { SourceTag } from "@/components/SourceTag";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { source } from "@/data/source";
import type { MidRoamGame, MidRoamTrip, PathingGame } from "@/data/types";
import { useData } from "@/data/useData";
import { toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";

/** Outcome colours (fill classes for SVG, bg classes for legends). */
export const OUTCOME_STYLE: Record<string, { fill: string; bg: string; label: string }> = {
  takedown: { fill: "fill-signal", bg: "bg-signal", label: "Takedown" },
  trade: { fill: "fill-ward", bg: "bg-ward", label: "Trade (takedown, he died)" },
  "team kill": { fill: "fill-invade", bg: "bg-invade", label: "Team kill without him" },
  objective: { fill: "fill-good", bg: "bg-good", label: "Objective" },
  died: { fill: "fill-side-red", bg: "bg-side-red", label: "He died" },
  "no kill or objective": { fill: "fill-neutral", bg: "bg-neutral", label: "Nothing" },
};
const style = (o: string) => OUTCOME_STYLE[o] ?? OUTCOME_STYLE["no kill or objective"]!;

/** Splits a path into drawable runs: never join samples > 20 s or > 1,500 units/s apart (recalls, deaths, Teleports). */
function runs(path: [number, number, number][], from: number, to: number) {
  const out: string[][] = [];
  let cur: string[] = [];
  let prev: [number, number, number] | null = null;
  for (const p of path) {
    if (p[0] < from || p[0] > to) continue;
    if (prev) {
      const dt = p[0] - prev[0];
      const d = Math.hypot(p[1] - prev[1], p[2] - prev[2]);
      if (dt > 20 || (dt > 0 && d / dt > 1500)) {
        if (cur.length > 1) out.push(cur);
        cur = [];
      }
    }
    const v = toView({ x: p[1], y: p[2] });
    cur.push(`${v.x.toFixed(1)},${v.y.toFixed(1)}`);
    prev = p;
  }
  if (cur.length > 1) out.push(cur);
  return out;
}

const LANE_START = 90;
const LANE_END = 840;

/** One game: the mid's 1:30–14:00 path, each roam drawn over it and numbered, plus why this game had that many roams. */
export function RoamGameView({
  games,
  handle,
  gameId: controlledId,
  onGameChange,
}: {
  games: MidRoamGame[];
  handle: string;
  /** Selected game (controlled by the page so the roam map can open a game); defaults to the latest. */
  gameId?: string | null;
  onGameChange?: (id: string) => void;
}) {
  const withPath = games.filter((g) => g.pathingFile);
  const [ownId, setOwnId] = useState(withPath[0]?.id ?? "");
  const gameId = controlledId ?? ownId;
  const setGameId = (id: string) => (onGameChange ? onGameChange(id) : setOwnId(id));
  const game = withPath.find((g) => g.id === gameId) ?? withPath[0];
  const state = useData(() => (game?.pathingFile ? source.getPathingGame(game.pathingFile) : Promise.resolve(null)), [game?.pathingFile]);

  if (!withPath.length)
    return (
      <Panel>
        <SectionHeader title="Game by game" />
        <p className="m-0 text-subtle">
          Per-game maps aren't exported for this team yet. Run <code>fogline pathing-export --team "&lt;team&gt;"</code> and <code>fogline web-export</code>.
        </p>
      </Panel>
    );

  return (
    <section id="roam-game" aria-labelledby="roam-game-h" className="flex scroll-mt-6 flex-col gap-3.5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <SectionHeader id="roam-game-h" title="Game by game" />
          <span className="text-[13px] text-subtle">His path from 1:30 to 14:00, with each roam drawn on top.</span>
        </div>
        <div className="flex min-w-0 flex-[0_1_520px] flex-col gap-1.5">
          <Label htmlFor="roam-game" className="eyebrow text-xs">
            Game (latest first)
          </Label>
          <Select value={game!.id} onValueChange={setGameId}>
            <SelectTrigger id="roam-game" className="h-11 w-full rounded-[10px] border-line-strong bg-surface">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {withPath.map((g) => (
                <SelectItem key={g.id} value={g.id}>
                  <ChampionIcon name={g.champion} className="size-5" />
                  {formatDate(g.date)} · vs {g.opponent ?? "?"} · {g.result === "win" ? "Win" : "Loss"} · {g.roams} {g.roams === 1 ? "roam" : "roams"}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      {state.status === "ready" && state.data ? (
        <GameDetail meta={game!} game={state.data} handle={handle} />
      ) : (
        <Panel>
          <p className="m-0 text-subtle" role="status">
            {state.status === "error" ? state.error.message : "Loading game…"}
          </p>
        </Panel>
      )}
    </section>
  );
}

function GameDetail({ meta, game, handle }: { meta: MidRoamGame; game: PathingGame; handle: string }) {
  const trips = game.roams?.trips ?? [];
  const base = useMemo(() => runs(game.path, LANE_START, LANE_END), [game.path]);
  const tripRuns = useMemo(() => trips.map((t) => runs(game.path, t.t0, t.t1)), [game.path, trips]);
  const b = game.roamBreakdown;
  return (
    <div className="flex flex-wrap items-start gap-4">
      <Panel className="min-w-0 flex-[999_1_520px] gap-3 p-4 sm:p-4">
        <div className="mx-auto w-full max-w-[640px]">
          <RiftMap label={`${handle}'s path 1:30–14:00 with ${trips.length} trips`}>
            {base.map((pts, i) => (
              <polyline key={`b${i}`} points={pts.join(" ")} fill="none" stroke="var(--fl-text)" strokeOpacity={0.35} strokeWidth={2} strokeLinejoin="round" />
            ))}
            {tripRuns.map((rs, i) =>
              rs.map((pts, j) => (
                <polyline
                  key={`t${i}-${j}`}
                  points={pts.join(" ")}
                  fill="none"
                  className={trips[i]!.kind === "roam" ? "stroke-signal" : "stroke-side-blue-text"}
                  strokeWidth={4}
                  strokeDasharray={trips[i]!.kind === "roam" ? undefined : "6 5"}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )),
            )}
            {trips.map((t, i) => {
              const v = toView(t);
              return <NumberMarker key={`n${i}`} x={v.x} y={v.y} n={i + 1} r={12} className={trips[i]!.kind === "roam" ? "stroke-signal" : "stroke-side-blue-text"} />;
            })}
          </RiftMap>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-subtle">
          <span className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-5 bg-foreground/40" /> Path 1:30–14:00</span>
          <span className="flex items-center gap-1.5"><span aria-hidden className="h-1 w-5 rounded bg-signal" /> Roam</span>
          <span className="flex items-center gap-1.5"><span aria-hidden className="h-1 w-5 rounded border-t-2 border-dashed border-side-blue-text" /> Lane rotation</span>
        </div>
      </Panel>

      <aside className="flex min-w-0 flex-[1_1_360px] flex-col gap-3.5">
        <Panel className="gap-2 p-[18px] sm:p-[18px]">
          <span className="flex items-center gap-2 text-xs font-semibold text-subtle">
            <span aria-hidden className={cn("size-2 rounded-[2px]", meta.side === "blue" ? "bg-side-blue" : "bg-side-red")} />
            {formatDate(meta.date)} · {meta.side} side
          </span>
          <span className="font-heading text-xl font-bold">
            vs {meta.opponent ?? "?"} <span className={meta.result === "win" ? "text-side-blue-text" : "text-loss"}>· {meta.result === "win" ? "Win" : "Loss"}</span>
          </span>
          <span className="flex items-center gap-2 text-subtle">
            <ChampionIcon name={meta.champion} className="size-7" /> {meta.champion}
            {meta.opponentChampion ? (
              <>
                <span>vs</span> <ChampionIcon name={meta.opponentChampion} className="size-7" /> {meta.opponentChampion}
              </>
            ) : null}
          </span>
          <span className="flex flex-wrap items-center gap-2 text-[13px] text-subtle">
            {meta.pickedAfterOpponent === null ? null : meta.pickedAfterOpponent ? "Picked after lane opponent (likely counter)" : "Picked before lane opponent"}
            {meta.goldDiff10 !== null ? ` · gold at 10:00 ${meta.goldDiff10 >= 0 ? "+" : ""}${meta.goldDiff10}` : ""}
            <SourceTag provenance={{ source: "event", assumptions: ["A1"] }} />
          </span>
        </Panel>

        {b ? (
          <Panel className="gap-2 p-[18px] sm:p-[18px]">
            <span className="eyebrow flex items-center gap-2">
              Why this many roams <SourceTag provenance={{ source: "derived", assumptions: ["A11"] }} />
            </span>
            <span className="font-heading text-lg font-semibold">
              {b.observed} {b.observed === 1 ? "roam" : "roams"} · expected {b.expected.toFixed(1)}
            </span>
            <span className="text-[13px] text-soft">Verdict: {b.verdict}.</span>
            {b.game_specific ? <span className="text-[13px] text-subtle">{b.game_specific[0]!.toUpperCase() + b.game_specific.slice(1)}.</span> : null}
          </Panel>
        ) : null}

        <Panel className="gap-1.5 p-[18px] sm:p-[18px]">
          <span className="eyebrow">Trips (1:30–14:00)</span>
          {trips.length === 0 ? <span className="text-[13px] text-subtle">He stayed in lane this game.</span> : null}
          {trips.map((t, i) => (
            <div key={i} className="flex items-start gap-2.5 border-b border-line py-2 text-[13px]">
              <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-background", t.kind === "roam" ? "bg-signal" : "bg-side-blue-text")}>{i + 1}</span>
              <span className="flex min-w-0 flex-col gap-0.5">
                <span>
                  <span className="tabular font-semibold">{mmss(t.t0)}–{mmss(t.t1)}</span> · {t.kind === "roam" ? "Roam" : "Lane rotation"} to {t.destination.toLowerCase()}
                  {t.start !== "walked" ? " (fast move)" : ""}
                </span>
                <span className="flex flex-wrap items-center gap-x-2 text-subtle">
                  <span className="flex items-center gap-1">
                    <span aria-hidden className={cn("size-2 rounded-full", style(t.outcome).bg)} /> {style(t.outcome).label}
                  </span>
                  · lane opponent {t.laneOpponent}
                  {t.goldDelta !== null ? ` · gold lead ${t.goldDelta >= 0 ? "+" : ""}${t.goldDelta}` : ""}
                </span>
              </span>
            </div>
          ))}
        </Panel>
      </aside>
    </div>
  );
}
