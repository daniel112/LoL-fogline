import { MousePointerClick } from "lucide-react";
import { useMemo, useState } from "react";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { RiftMap } from "@/components/RiftMap";
import { SourceTag } from "@/components/SourceTag";
import type { EarlyObjective, ObjectiveSetupGame, ObjectiveSpawn, Provenance, Side } from "@/data/types";
import { ATAKHAN_PITS, OBJECTIVES, toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";

const SCUTTLES = { top: { x: 4400, y: 9600 }, bot: { x: 10500, y: 5170 } } as const; // geo.py SCUTTLES
const POINTS: Record<EarlyObjective, { x: number; y: number }[]> = {
  scuttle: [SCUTTLES.top, SCUTTLES.bot],
  drake: [OBJECTIVES.dragon],
  grubs: [OBJECTIVES.grubs],
  herald: [OBJECTIVES.herald],
  drake_late: [OBJECTIVES.dragon],
  baron: [OBJECTIVES.baron],
  atakhan: [ATAKHAN_PITS.top, ATAKHAN_PITS.bot],
};
const ARRIVE = 1500; // jungle_objectives.ARRIVE
const NAME: Record<EarlyObjective, string> = {
  scuttle: "Scuttle crabs",
  drake: "Drakes",
  grubs: "Void grubs",
  herald: "Rift Herald",
  drake_late: "Drakes after 20:00",
  baron: "Baron",
  atakhan: "Atakhan (2025 only)",
};
const ONE: Record<EarlyObjective, string> = {
  scuttle: "scuttle",
  drake: "drake",
  grubs: "void grub",
  herald: "Rift Herald",
  drake_late: "late drake",
  baron: "Baron",
  atakhan: "Atakhan",
};
const ROLE_SHORT = { top: "T", jungle: "J", mid: "M", bot: "B", support: "S" } as const;
const OUTCOME = {
  us: { label: "His team took it", fill: "fill-win", bg: "bg-win" },
  them: { label: "Other team took it", fill: "fill-loss", bg: "bg-loss" },
  none: { label: "Not taken", fill: "fill-subtle", bg: "bg-subtle" },
} as const;

type Row = { game: ObjectiveSetupGame; spawn: ObjectiveSpawn; key: string };
const other = (s: Side): Side => (s === "blue" ? "red" : "blue");
const ordinal = (n: number) => `${n}${n === 1 ? "st" : n === 2 ? "nd" : n === 3 ? "rd" : "th"}`;
export const spawnName = (s: ObjectiveSpawn) =>
  s.objective === "scuttle"
    ? `Scuttle crab${s.half ? ` (${s.half})` : ""}`
    : s.objective === "drake"
      ? `${ordinal(s.nth)} drake`
      : s.objective === "drake_late"
        ? `${ordinal(s.nth)} drake after 20:00`
        : s.objective === "baron"
          ? `${ordinal(s.nth)} Baron`
          : s.objective === "atakhan"
            ? `Atakhan${s.half ? ` (${s.half} river)` : ""}`
            : s.objective === "grubs"
              ? "Void grubs"
              : "Rift Herald";

function rel(t: number | null, spawn: number) {
  if (t === null) return "didn't come";
  const d = t - spawn;
  return d < 0 ? `${-d} s before spawn` : d === 0 ? "at spawn" : `${d} s after spawn`;
}

export function firstLabel(f: ObjectiveSpawn["first"]) {
  return { us: "He was first", "only us": "Only he came", them: "Enemy jungler first", "only them": "Only the enemy jungler came", "same time": "Same time", neither: "Neither jungler came", split: "Each went to a different scuttle" }[f];
}

export function SpawnMap({ games, handle, provenance }: { games: ObjectiveSetupGame[]; handle: string; provenance: Provenance }) {
  const [kind, setKind] = useState<EarlyObjective>("scuttle");
  const [picked, setPicked] = useState<string | null>(null);
  const rows: Row[] = useMemo(
    () => games.flatMap((game) => game.objectives.filter((s) => s.objective === kind).map((spawn) => ({ game, spawn, key: `${game.id}:${spawn.objective}:${spawn.nth}` }))),
    [games, kind],
  );
  const sel = rows.find((r) => r.key === picked) ?? null;
  const pits = POINTS[kind].map((p) => toView(p));
  const radius = toView({ x: POINTS[kind][0]!.x + ARRIVE, y: 0 }).x - toView({ x: POINTS[kind][0]!.x, y: 0 }).x;
  const mineAt = (s: ObjectiveSpawn) => s.positions.find((p) => p.me);
  const seen = rows.filter((r) => mineAt(r.spawn)).length;

  return (
    <Panel className="gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Where everyone is when it spawns <SourceTag provenance={provenance} />
          </span>
        }
        aside={`${rows.length} spawns · positions held up to 20 s`}
      />
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Objective">
        {(Object.keys(NAME) as EarlyObjective[]).map((k) => (
          <button
            key={k}
            type="button"
            aria-pressed={kind === k}
            onClick={() => {
              setKind(k);
              setPicked(null);
            }}
            className={cn("min-h-9 rounded-lg border px-3 text-[13px] font-semibold", kind === k ? "border-foreground bg-foreground text-background" : "border-line-strong text-soft hover:border-line-hover")}
          >
            {NAME[k]}
          </button>
        ))}
        {sel ? (
          <button type="button" onClick={() => setPicked(null)} className="min-h-9 rounded-lg px-3 text-[13px] text-subtle underline-offset-2 hover:underline">
            Back to all games
          </button>
        ) : null}
      </div>

      <div className="flex flex-wrap items-start gap-4">
        <div className="min-w-0 flex-[1_1_420px]">
          <RiftMap label={sel ? `Everyone's position when the ${spawnName(sel.spawn).toLowerCase()} spawned, ${sel.game.date} vs ${sel.game.opponent}` : `${handle}'s position at each ${NAME[kind].toLowerCase()} spawn`}>
            {pits.map((pit, i) => (
              <circle key={i} cx={pit.x} cy={pit.y} r={radius} className="fill-white/10" stroke="white" strokeOpacity={0.9} strokeWidth={2} strokeDasharray="5 4" />
            ))}
            {sel
              ? sel.spawn.positions.map((p, i) => {
                  const v = toView(p);
                  const side = p.ally ? sel.game.side : other(sel.game.side);
                  return (
                    <g key={i}>
                      <circle cx={v.x} cy={v.y} r={p.me ? 12 : 9} className={side === "blue" ? "fill-side-blue" : "fill-side-red"} stroke={p.me ? "var(--fl-signal)" : "var(--background)"} strokeWidth={p.me ? 3 : 1.5} />
                      <text x={v.x} y={v.y + 3.5} textAnchor="middle" fontSize={10} fontWeight={700} className="pointer-events-none fill-white font-sans">
                        {ROLE_SHORT[p.role] ?? "?"}
                      </text>
                    </g>
                  );
                })
              : rows.map((r) => {
                  const p = mineAt(r.spawn);
                  if (!p) return null;
                  const v = toView(p);
                  return (
                    <circle
                      key={r.key}
                      cx={v.x}
                      cy={v.y}
                      r={6}
                      className={cn(OUTCOME[r.spawn.takenBy].fill, "cursor-pointer opacity-80 hover:opacity-100")}
                      stroke="var(--background)"
                      strokeWidth={1.5}
                      onClick={() => setPicked(r.key)}
                    >
                      <title>{`${r.game.date} vs ${r.game.opponent}: ${spawnName(r.spawn)} at ${mmss(r.spawn.spawnT)}, ${OUTCOME[r.spawn.takenBy].label.toLowerCase()}`}</title>
                    </circle>
                  );
                })}
          </RiftMap>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-faint">
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="inline-block size-3 rounded-full border-2 border-dashed border-white/90" /> 1,500 units: "at the pit"
            </span>
            {sel ? (
              <>
                <span>T/J/M/B/S = role · ringed = {handle}</span>
                <span>colour = map side</span>
              </>
            ) : (
              <>
                {Object.values(OUTCOME).map((o) => (
                  <span key={o.label} className="flex items-center gap-1.5">
                    <span aria-hidden className={cn("size-2.5 rounded-full", o.bg)} /> {o.label}
                  </span>
                ))}
                <span>
                  One dot = {handle} at one spawn ({seen} of {rows.length} seen alive). Click a dot or a row for everyone's positions.
                </span>
              </>
            )}
          </div>
        </div>

        <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-3">
          {!sel ? (
            <div className="flex flex-col gap-2 rounded-xl border border-dashed border-line-hover bg-background p-3.5 text-[13px]">
              <span className="flex items-center gap-2 font-semibold">
                <MousePointerClick className="size-4 text-subtle" aria-hidden /> Pick a spawn to see what happened
              </span>
              <span className="text-subtle">
                Click a dot on the map or a row below to see all ten players' positions at that moment, when each jungler got there, the Control Wards near it, and who
                took it.
              </span>
              {rows.length ? (
                <span className="tabular border-t border-line pt-2 text-soft">
                  Shown: {rows.length} {ONE[kind]} spawns · at the pit by spawn {rows.filter((r) => r.spawn.inPosition).length} · his team took{" "}
                  {rows.filter((r) => r.spawn.takenBy === "us").length}
                  {kind === "scuttle"
                    ? ` · went top ${rows.filter((r) => r.spawn.half === "top").length}, bot ${rows.filter((r) => r.spawn.half === "bot").length}`
                    : ""}
                </span>
              ) : null}
            </div>
          ) : (
            <div className="flex flex-col gap-2 rounded-xl border border-line bg-background p-3.5 text-[13px]">
              <span className="flex items-center gap-2 font-semibold">
                {sel.game.champion ? <ChampionIcon name={sel.game.champion} className="size-5" /> : null}
                {spawnName(sel.spawn)} · spawned {mmss(sel.spawn.spawnT)}
              </span>
              <span className="text-subtle">
                {formatDate(sel.game.date)} vs {sel.game.opponent} · {sel.game.side} side · {sel.game.result}
              </span>
              <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                <dt className="text-subtle">{handle}</dt>
                <dd className="m-0">{rel(sel.spawn.myArrival, sel.spawn.spawnT)}</dd>
                <dt className="text-subtle">Enemy jungler</dt>
                <dd className="m-0">{rel(sel.spawn.oppArrival, sel.spawn.spawnT)}</dd>
                <dt className="text-subtle">Near at spawn</dt>
                <dd className="m-0">
                  {sel.spawn.teamNear} of his team · {sel.spawn.oppNear} of theirs
                </dd>
                <dt className="text-subtle">Control Wards</dt>
                <dd className="m-0">
                  his {sel.spawn.wardsMine} · team {sel.spawn.wardsTeam} · theirs {sel.spawn.wardsOpp}
                </dd>
                <dt className="text-subtle">Result</dt>
                <dd className="m-0">
                  {OUTCOME[sel.spawn.takenBy].label}
                  {sel.spawn.killT !== null ? ` at ${mmss(sel.spawn.killT)}` : ""}
                  {sel.spawn.lastHit ? ` · ${handle} last-hit it` : ""}
                  {sel.spawn.takenBy === "us" && sel.spawn.oppJunglerAtKill ? " · enemy jungler was there" : ""}
                </dd>
              </dl>
            </div>
          )}
          <span className="text-xs text-subtle">
            {rows.length} {ONE[kind]} spawns · latest first · click one to see it on the map
          </span>
          <ScrollBox label={`${NAME[kind]} spawns`} maxHeight={420}>
          <ul className="m-0 flex list-none flex-col p-0">
            {rows.map((r) => (
              <li key={r.key}>
                <button
                  type="button"
                  onClick={() => setPicked(r.key)}
                  aria-pressed={picked === r.key}
                  className={cn("grid w-full grid-cols-[20px_minmax(0,1fr)_auto] items-center gap-2.5 border-b border-line px-2 py-2 text-left text-[13px] hover:bg-surface-hover", picked === r.key && "bg-surface-hover")}
                >
                  {r.game.champion ? <ChampionIcon name={r.game.champion} className="size-5" /> : <span />}
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate">
                      {formatDate(r.game.date)} vs {r.game.opponent}
                    </span>
                    <span className="truncate text-[11px] text-subtle">
                      {spawnName(r.spawn)} {mmss(r.spawn.spawnT)} · {r.spawn.inPosition ? "in position" : rel(r.spawn.myArrival, r.spawn.spawnT)} · {firstLabel(r.spawn.first).toLowerCase()}
                    </span>
                  </span>
                  <span aria-label={OUTCOME[r.spawn.takenBy].label} className={cn("size-2.5 rounded-full", OUTCOME[r.spawn.takenBy].bg)} />
                </button>
              </li>
            ))}
          </ul>
          </ScrollBox>
        </div>
      </div>
    </Panel>
  );
}
