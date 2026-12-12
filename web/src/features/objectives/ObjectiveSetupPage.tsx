import { Info } from "lucide-react";
import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, readFrom, shareCard } from "@/components/PlayerHero";
import { Panel, SectionHeader } from "@/components/Panel";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { source } from "@/data/source";
import type { ObjectiveSetupBlock, ObjectiveSetupScope, ObjectiveSetupSummary, ShareStat } from "@/data/types";
import { useData } from "@/data/useData";
import { MIN_N } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { MeanTile, NotableBadge, ShareBars } from "@/features/mid/Stats";
import { objectiveConclusions } from "./objectiveConclusions";
import { ContestReadPanel } from "./ContestRead";
import { SpawnMap } from "./SpawnMap";

export function ObjectiveSetupPage() {
  const { teamId = "", playerId = "" } = useParams();
  const state = useData(() => source.getObjectiveSetup(teamId, playerId), [teamId, playerId]);
  return <Loaded state={state}>{(data) => <ObjectiveSetup data={data} />}</Loaded>;
}

const STRENGTH = {
  clear: { label: "Clear", cls: "bg-good/15 text-good" },
  lead: { label: "Small sample", cls: "bg-ward/15 text-ward" },
  plain: null,
} as const;

const p = (r: ShareStat) => (r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—");
/** The card's answer in one sentence: how much getting there first is worth for his team, vs the league. */
function payoffSentence(first: ShareStat, second: ShareStat) {
  if (!first.n || !second.n) return "Of the objectives someone took, how many his team got, split by which jungler reached the pit first.";
  const a = Math.round((100 * first.k) / first.n), b = Math.round((100 * second.k) / second.n);
  const league = first.league !== null && second.league !== null ? ` (every jungler: ${Math.round(first.league * 100)}% vs ${Math.round(second.league * 100)}%)` : "";
  return `When he reaches the pit first, his team takes the objective ${a}% of the time; when the enemy jungler is there first, only ${b}%${league}.`;
}

const lg = (x: number | null) => (x === null ? "—" : `${Math.round(x * 100)}%`);
/** Arrival relative to the objective's spawn (not to the enemy jungler). */
const relSec = (s?: number | null) => (s === undefined || s === null ? "—" : s < 0 ? `${Math.round(-s)} s before spawn` : s === 0 ? "at spawn" : `${Math.round(s)} s after spawn`);

function RateTile({ label, r, extra, tag, baseline }: { label: string; r: ShareStat; extra?: string; tag: React.ReactNode; baseline?: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label}
        <span className="flex items-center gap-1.5">
          <NotableBadge direction={r.direction} />
          {tag}
        </span>
      </span>
      <span className={cn("tabular font-heading text-[28px] font-bold", r.n < MIN_N && "text-subtle")}>{p(r)}</span>
      <span className="tabular text-xs text-subtle">
        {extra ?? `${r.k} of ${r.n}`} · {baseline ?? `league ${lg(r.league)}`}
      </span>
    </div>
  );
}

/** A table cell with the player's share and the league's underneath. */
function ShareCell({ r }: { r: ShareStat }) {
  return (
    <TableCell className="tabular text-right">
      <span className={cn("inline-flex items-center gap-1 font-semibold", r.n < MIN_N && "text-subtle")}>
        {p(r)}
        {r.notable ? <span className={r.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{r.direction === "higher" ? "▲" : "▼"}</span> : null}
      </span>
      <span className="block text-[11px] text-subtle">
        {r.k}/{r.n} · lg {lg(r.league)}
      </span>
    </TableCell>
  );
}

/** Drakes from 20:00, Baron and Atakhan: the whole team groups for these, so they read as the team's setup. */
function LateGame({ b, pv }: { b: ObjectiveSetupBlock; pv: ObjectiveSetupScope["provenance"] }) {
  return (
    <Panel className="gap-4">
      <SectionHeader title="Late objectives: drakes after 20:00, Baron, Atakhan (2025 only)" aside={`${b.spawns} spawns · league = every jungler in the data`} />
      <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
        <RateTile label="At the pit by spawn" r={b.inPosition} tag={<SourceTag provenance={pv.arrival} />} />
        <RateTile label="Beats the enemy jungler there" r={b.racesWon} tag={<SourceTag provenance={pv.arrival} />} baseline="even = 50%" />
        <RateTile label="His team took it" r={b.taken} tag={<SourceTag provenance={pv.taken} />} />
        <MeanTile label="Team's Control Wards near the pit" stat={b.wardsTeam} format={(v) => v.toFixed(2)} />
      </div>
      <span className="text-[11px] text-faint">
        Baron often isn't taken right when it spawns, so "at the pit by spawn" is low for every jungler; compare with the league. Atakhan only counts in 2025
        games: it was removed in 2026. Its pit is placed from where junglers usually kill it on each river (derived); games where it wasn't killed are left
        out. The Elder Dragon isn't included.
      </span>
    </Panel>
  );
}

function ObjectiveSetup({ data }: { data: ObjectiveSetupSummary }) {
  const [params, setParams] = useSearchParams();
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const s = data.scopes[scope];
  const { player } = data;
  const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
  const { points, takeaway } = objectiveConclusions(player.handle, s);
  const pv = s.provenance;
  // The hero stays on all games whatever the side filter says.
  const A = data.scopes.all;
  const hc = objectiveConclusions(player.handle, A);

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <PlayerHero
          teamId={player.teamId}
          playerId={player.id}
          handle={player.handle}
          teamName={player.teamName}
          role="jungle"
          imageUrl={player.imageUrl}
          title="Objective setup"
          current="jungle-objectives"
          description={
            <>
              How he sets up for drakes, void grubs, the Rift Herald, and later Baron and (2025 only) Atakhan: is he at the pit when they spawn, does he get there before the enemy
              jungler, and which team takes them. {A.games} games, {A.spawns} objective spawns. {data.scopeNote}
            </>
          }
          stats={[
            shareCard("At the pit by spawn", A.inPosition, A.provenance.arrival, "team"),
            shareCard("Beats the enemy jungler there", A.racesWon, A.provenance.arrival, "signal", "an even split 50%"),
            shareCard("His team took it", A.taken, A.provenance.taken),
          ]}
          read={readFrom(hc.takeaway, hc.points, A.provenance.arrival)}
        />

        <div role="note" className="flex items-start gap-3 rounded-xl border border-dashed border-line-hover bg-surface px-4 py-3">
          <Info className="mt-0.5 size-5 shrink-0 text-subtle" aria-hidden />
          <span className="text-[13px] text-soft">
            Spawn times, takes and last hits are recorded by GRID. Arrivals, who was near the pit and Control Ward placements are worked out from positions (known
            about every 2 seconds), so arrival times are approximate. There's no Smite, wave or vision data, so this shows who was there, not why.
          </span>
        </div>

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={s.games}>
          <PinnedCrumb teamId={player.teamId} handle={player.handle} title="Objective setup" />
        </SideFilterBar>

        <div className="flex flex-col gap-3 rounded-2xl border border-line-strong bg-surface p-5">
          <span className="eyebrow">What this means</span>
          <p className="m-0 font-heading text-[17px] leading-snug font-semibold">{takeaway}</p>
          <ul className="m-0 flex list-none flex-col gap-2 p-0 text-[13px]">
            {points.map((c) => (
              <li key={c.text} className="flex items-start gap-2.5">
                <span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-full bg-c9" />
                <span>
                  {c.text}{" "}
                  {STRENGTH[c.strength] ? (
                    <span className={cn("ml-1 rounded-[5px] px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.06em] whitespace-nowrap uppercase", STRENGTH[c.strength]!.cls)}>
                      {STRENGTH[c.strength]!.label}
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
          <p className="m-0 text-[11px] text-faint">"Clear" = the gap from the league is too big to be luck: with this many objectives, his real rate is almost certainly above (or below) the league's. For
            beating the enemy jungler, the comparison is an even 50/50. "Small sample" = fewer than 8 cases, too few to tell.</p>
        </div>

        {s.contest ? <ContestReadPanel c={s.contest} team={player.teamName} /> : null}

        <Panel className="gap-4">
          <SectionHeader title="Getting there" aside="Every early objective · 95% interval · league = every jungler in the data" />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <RateTile label="At the pit by spawn" r={s.inPosition} tag={<SourceTag provenance={pv.arrival} />} />
            <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
              <span className="flex items-center justify-between gap-2 text-xs text-subtle">
                When he typically gets to the pit <SourceTag provenance={pv.arrival} />
              </span>
              <span className="flex flex-col">
                <span className="tabular font-heading text-[28px] leading-tight font-bold">
                  {s.arrival.median === undefined ? "—" : s.arrival.median === 0 ? "On time" : `${Math.round(Math.abs(s.arrival.median))} s`}
                </span>
                {s.arrival.median ? <span className="text-[13px] font-semibold text-soft">{s.arrival.median < 0 ? "before it spawns" : "after it spawns"}</span> : null}
              </span>
              <span className="tabular text-xs text-subtle">
                median of {s.arrival.n} objectives he went to · league {relSec(s.arrival.leagueMedian)}
              </span>
            </div>
            <RateTile label="Beats the enemy jungler there" r={s.racesWon} tag={<SourceTag provenance={pv.arrival} />} baseline="even = 50%" />
            <MeanTile label="Teammates near at spawn (incl. him)" stat={s.teamNear} format={(v) => v.toFixed(1)} />
          </div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <RateTile label="His team took it" r={s.taken} tag={<SourceTag provenance={pv.taken} />} />
            <RateTile label="He landed the last hit" r={s.lastHit} extra={`${s.lastHit.k} of his team's ${s.lastHit.n} takes`} tag={<SourceTag provenance={pv.taken} />} />
            <MeanTile label="His Control Wards near the pit" stat={s.wardsMine} format={(v) => v.toFixed(2)} />
            <MeanTile label="Team's Control Wards near the pit" stat={s.wardsTeam} format={(v) => v.toFixed(2)} />
          </div>
          <span className="flex items-center gap-1.5 text-[11px] text-faint">
            <SourceTag provenance={pv.wards} /> Control Wards: placed within 3,000 units of the pit from 2 minutes before the spawn until the take (placements are inferred, A6). "Took it" is
            a team result and partly reflects how often the team is ahead.
          </span>
        </Panel>

        {s.late?.spawns ? <LateGame b={s.late} pv={pv} /> : null}

        <div className="flex flex-wrap items-start gap-4">
          <Panel className="min-w-0 flex-[2_1_560px] gap-3">
            <SectionHeader title="By objective" aside="▲▼ clearly above / below the league" />
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Objective</TableHead>
                    <TableHead className="text-right">Spawns</TableHead>
                    <TableHead className="text-right">At pit by spawn</TableHead>
                    <TableHead className="text-right">Typical arrival (vs spawn)</TableHead>
                    <TableHead className="text-right">Beat enemy jg</TableHead>
                    <TableHead className="text-right">Team took it</TableHead>
                    <TableHead className="text-right">Teammates near</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {s.byObjective.map((b, i) => [
                    b.phase === "late" && s.byObjective[i - 1]?.phase !== "late" ? (
                      <TableRow key="late-head" className="hover:bg-transparent">
                        <TableCell colSpan={7} className="eyebrow pt-4 text-[11px]">
                          From 20:00
                        </TableCell>
                      </TableRow>
                    ) : null,
                    <TableRow key={b.objective}>
                      <TableCell className="font-semibold">{b.label}</TableCell>
                      <TableCell className="tabular text-right">{b.spawns}</TableCell>
                      <ShareCell r={b.inPosition} />
                      <TableCell className="tabular text-right">
                        {relSec(b.arrival.median)}
                        <span className="block text-[11px] text-subtle">lg {relSec(b.arrival.leagueMedian)}</span>
                      </TableCell>
                      <ShareCell r={b.racesWon} />
                      <ShareCell r={b.taken} />
                      <TableCell className="tabular text-right">
                        {b.teamNear.value === null ? "—" : b.teamNear.value.toFixed(1)}
                        <span className="block text-[11px] text-subtle">lg {b.teamNear.league === null ? "—" : b.teamNear.league.toFixed(1)}</span>
                      </TableCell>
                    </TableRow>,
                  ])}
                </TableBody>
              </Table>
            </div>
          </Panel>
          <Panel className="min-w-0 flex-[1_1_300px] gap-3">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Does getting there first pay off? <SourceTag provenance={pv.arrival} />
                </span>
              }
            />
            <p className="m-0 text-[13px] text-soft">{payoffSentence(s.takenWhenFirst, s.takenWhenSecond)}</p>
            {[
              { label: "He got to the pit first", r: s.takenWhenFirst },
              { label: "The enemy jungler got there first", r: s.takenWhenSecond },
            ].map(({ label, r }) => (
              <div key={label} className="flex flex-col gap-1">
                <span className="flex justify-between gap-3 text-[13px]">
                  <span>{label}</span>
                  <span className="tabular shrink-0">
                    his team took it <span className="font-semibold">{p(r)}</span> <span className="text-subtle">({r.k} of {r.n})</span>
                  </span>
                </span>
                <div className="relative h-2 rounded-full bg-raised" role="img" aria-label={`${label}: his team took it ${p(r)}; league ${lg(r.league)}`}>
                  <div className={cn("h-2 rounded-full bg-signal", r.n < MIN_N && "opacity-50")} style={{ width: r.n ? `${(100 * r.k) / r.n}%` : 0 }} />
                  {r.league !== null ? <span aria-hidden className="absolute -top-1 h-4 w-0.5 rounded bg-foreground/70" style={{ left: `calc(${r.league * 100}% - 1px)` }} /> : null}
                </div>
              </div>
            ))}
            <span className="flex items-center gap-2 text-[11px] text-faint">
              <span aria-hidden className="h-3 w-0.5 rounded bg-foreground/70" /> the same rate for every jungler in the league. Only objectives someone took; "first"
              includes times only one of the two junglers went.
            </span>
          </Panel>
        </div>

        {s.scuttleSide?.[0]?.n ? (
          <Panel className="gap-3">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Which first scuttle he goes to <SourceTag provenance={pv.arrival} />
                </span>
              }
              aside={`${s.scuttleSide[0].n} games where he reached one`}
            />
            <ShareBars rows={s.scuttleSide} color="bg-signal" />
            <p className="m-0 text-xs text-subtle">
              The first scuttle crabs spawn together (~3:30), so he can only take one. Blue- and red-side junglers usually go to different ones, so use the side
              filter above. For scuttle, "Beat enemy jg" in the table only counts games where both went to the same scuttle, or only one of
              them reached one.
            </p>
          </Panel>
        ) : null}

        <SpawnMap games={games} handle={player.handle} provenance={pv.arrival} />
      </Page>
    </AssumptionsProvider>
  );
}
