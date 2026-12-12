import { Info } from "lucide-react";
import type { ReactNode } from "react";
import { useParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, type HeroRead, type HeroStat } from "@/components/PlayerHero";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { source } from "@/data/source";
import type { MidRoamTrip, ShareStat, SideScope, SupportGame, SupportRoam, SupportRoamBlock, SupportSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { formatDate, wilson } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { MeanTile, ShareBars } from "@/features/mid/Stats";
import { RoamExplorer } from "@/features/mid/RoamExplorer";
import type { Dest, RoamScopeView } from "@/features/mid/roamConclusions";
import { WardMapTimeline } from "@/features/wards/WardMapTimeline";
import { HabitPanel } from "@/features/mid/HabitPanel";
import { Conclusions, heroRead, LaneMatchupSection, meanStat, rateStat, type MatchupMetric, OwnPick, RateTile, ResultMark, TimeTile, clock, meanPoint, ratePoint, signed, useScope, type Point } from "@/features/bot/BotShared";

/** Support Fog Reads: three pages over one export (teams/<id>/support/<player>.json, docs/support-analyzer.md). */

type SupRead = "roams" | "vision" | "fights";
/** "first drake", not "drake 1". */
const nthDrake = (n: number) => `${["first", "second", "third", "fourth"][n - 1] ?? `${n}th`} drake`;
const READ_TITLE: Record<SupRead, string> = { roams: "Roams", vision: "Vision control", fights: "Early fights" };
const READ_KIND = { roams: "support-roams", vision: "support-vision", fights: "support-fights" } as const;

function useSupport() {
  const { teamId = "", playerId = "" } = useParams();
  return useData(() => source.getSupport(teamId, playerId), [teamId, playerId]);
}

export function SupportRoamsPage() {
  const state = useSupport();
  return <Loaded state={state}>{(data) => <Roams data={data} />}</Loaded>;
}
export function SupportVisionPage() {
  const state = useSupport();
  return <Loaded state={state}>{(data) => <Vision data={data} />}</Loaded>;
}
export function SupportFightsPage() {
  const state = useSupport();
  return <Loaded state={state}>{(data) => <Fights data={data} />}</Loaded>;
}

const tone = (v: number | null | undefined) => (v === null || v === undefined || v === 0 ? "" : v > 0 ? "text-signal" : "text-side-blue-text");
const inScope = (scope: SideScope) => (g: SupportGame) => scope === "all" || g.side === scope;
const RIVER = "drake / bot river";
const n2 = (v: number) => v.toFixed(2);

/* ---------- page shell ---------- */

function SupShell({
  data,
  read,
  description,
  note,
  scope,
  onScope,
  games,
  children,
  stats,
  hero,
}: {
  data: SupportSummary;
  read: SupRead;
  description: ReactNode;
  note: ReactNode;
  scope: SideScope;
  onScope: (v: SideScope) => void;
  games: number;
  children: ReactNode;
  stats?: HeroStat[];
  hero?: HeroRead;
}) {
  const { player } = data;
  return (
    <>
      <PlayerHero
        teamId={player.teamId}
        playerId={player.id}
        handle={player.handle}
        teamName={player.teamName}
        role="support"
        imageUrl={player.imageUrl}
        title={READ_TITLE[read]}
        current={READ_KIND[read]}
        description={
          <>
            {description} {data.scopeNote}
          </>
        }
        stats={stats}
        read={hero}
      />

      <div role="note" className="flex items-start gap-3 rounded-xl border border-dashed border-line-hover bg-surface px-4 py-3">
        <Info className="mt-0.5 size-5 shrink-0 text-subtle" aria-hidden />
        <span className="text-[13px] text-soft">{note}</span>
      </div>

      <SideFilterBar value={scope} onChange={onScope} games={games}>
        <PinnedCrumb teamId={player.teamId} handle={player.handle} title={READ_TITLE[read]} />
      </SideFilterBar>

      {children}
    </>
  );
}

function GameCells({ g }: { g: SupportGame }) {
  return (
    <>
      <TableCell className="tabular whitespace-nowrap">
        {formatDate(g.date)}
        <ResultMark result={g.result} />
      </TableCell>
      <TableCell className="whitespace-nowrap">
        {g.opponent} <span className="text-[11px] text-subtle">{g.side}</span>
      </TableCell>
      <TableCell>
        <span className="flex items-center gap-1.5 whitespace-nowrap" title={`${g.champion}${g.adcChampion ? ` + ${g.adcChampion}` : ""} vs ${g.oppChampion ?? "?"}`}>
          <OwnPick>
            <ChampionIcon name={g.champion} className="size-6" />
            {g.adcChampion ? <ChampionIcon name={g.adcChampion} className="size-5 opacity-70" /> : null}
          </OwnPick>
          <span className="text-subtle">vs</span>
          {g.oppChampion ? <ChampionIcon name={g.oppChampion} className="size-6" /> : "?"}
        </span>
      </TableCell>
    </>
  );
}

function GameTableHead({ h, children }: { h: string; children: ReactNode }) {
  return (
    <TableHeader>
      <TableRow>
        <TableHead>Date</TableHead>
        <TableHead>Opponent</TableHead>
        <TableHead>
          <span className="text-signal">{h}</span> (+ bot laner) vs enemy support
        </TableHead>
        {children}
      </TableRow>
    </TableHeader>
  );
}

/* ===================== Roams ===================== */

const OUTCOME: Record<SupportRoam["outcome"], { label: string; fill: string; text: string }> = {
  takedown: { label: "Takedown", fill: "fill-good", text: "text-good" },
  trade: { label: "Trade (takedown, he died)", fill: "fill-signal", text: "text-signal" },
  objective: { label: "Objective", fill: "fill-ward", text: "text-ward" },
  died: { label: "He died", fill: "fill-loss", text: "text-loss" },
  nothing: { label: "Nothing within 15 s", fill: "fill-subtle", text: "text-subtle" },
};

/* The roam map and destination cards are the mid page's (RoamExplorer), fed support roams mapped onto its shapes. */

/** Support destinations (web_support.py) -> the shared map's groups; drake / bot river trips are side trips, not roams. */
const DEST_VIEW: Record<string, Dest> = {
  "mid lane": "Mid lane",
  "top lane": "Top lane",
  "baron / top river": "Baron / top river",
  "own jungle": "Jungle",
  "enemy jungle": "Jungle",
};
/** Support outcome ids -> the shared outcome colours (the mid's "no kill or objective" = the support's "nothing"). */
const OUTCOME_VIEW: Record<SupportRoam["outcome"], string> = { takedown: "takedown", trade: "trade", objective: "objective", died: "died", nothing: "no kill or objective" };

function roamTrips(games: SupportGame[]): MidRoamTrip[] {
  return games.flatMap((g) =>
    g.roams.map((r) => ({
      gameId: g.id,
      t0: r.t0,
      t1: r.t1,
      kind: r.dest === RIVER ? ("rotation" as const) : ("roam" as const),
      destination: r.dest === RIVER ? "drake / bot river" : (DEST_VIEW[r.dest] ?? r.dest),
      x: r.x,
      y: r.y,
      outcome: OUTCOME_VIEW[r.outcome],
      goldDelta: null,
      laneOpponent: "",
      start: "",
    })),
  );
}

/** League shares per destination group; own + enemy jungle are summed (no "clearly" mark on a merged row). */
function roamScope(R: SupportRoamBlock): RoamScopeView {
  const dests = new Map<string, ShareStat>();
  for (const d of R.destinations) {
    const label = DEST_VIEW[d.label];
    if (!label) continue;
    const prev = dests.get(label);
    if (!prev) {
      dests.set(label, { ...d, label });
      continue;
    }
    const k = prev.k + d.k;
    dests.set(label, {
      ...prev,
      k,
      ci: wilson(k, prev.n),
      league: prev.league === null || d.league === null ? null : prev.league + d.league,
      notable: false,
      direction: null,
    });
  }
  return {
    roamsBefore8PerGame: R.before8PerGame,
    firstRoam: R.first,
    destinations: [...dests.values()],
    outcomes: R.outcomes.map((o) => ({ ...o, label: OUTCOME_VIEW[o.label as SupportRoam["outcome"]] ?? o.label })),
  };
}

function Roams({ data }: { data: SupportSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const R = data.scopes[scope].roams;
    const games = data.games.filter(inScope(scope));
    const h = data.player.handle;

    const points: (Point | null)[] = [
      meanPoint(R.perGame, (v, l) => `Roams before 14:00: ${v} a game (league ${l})`, n2, (hi) => (hi ? `${h} roams more than most supports` : `${h} roams less than most supports`), 3),
      meanPoint(R.before8PerGame, (v, l) => `Roams before 8:00: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he leaves lane early" : "he stays in lane early"), 2),
      meanPoint(R.riverTripsPerGame, (v, l) => `Trips to drake / bot river: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he often walks to the drake side" : "he rarely walks to the drake side"), 1),
      ratePoint(R.paidOff, (p, b) => `${p} of his roams end in a takedown or objective, vs ${b}`, (hi) => (hi ? "his roams are worth it more often than most" : "his roams are worth it less often than most"), 3),
      ratePoint(R.died, (p, b) => `He dies on ${p} of his roams, vs ${b}`, (hi) => (hi ? "he often dies roaming" : "he rarely dies roaming"), 2),
      ratePoint(R.withJungler, (p, b) => `${p} of his roams are with his jungler, vs ${b}`, (hi) => (hi ? "he roams with his jungler" : "he roams without his jungler"), 2),
      ratePoint(R.adcAlone, (p, b) => `His bot laner stays alone in lane on ${p} of his roams, vs ${b}`, (hi) => (hi ? "his bot laner is often left alone" : "his bot laner rarely stays alone when he roams"), 2),
      ...R.windows.map((w) =>
        meanPoint(w.perGame, (v, l) => `Roams starting ${w.label}: ${v} a game (league ${l})`, n2, (hi) => (hi ? `he roams more than most at ${w.label}` : `he roams less than most at ${w.label}`), 1),
      ),
      ...R.windows.map((w) =>
        ratePoint(w.paidOff, (p, b) => `${p} of his roams starting ${w.label} are worth it, vs ${b}`, (hi) => (hi ? `his ${w.label} roams are worth it more often than most` : `his ${w.label} roams are worth it less often than most`), 1),
      ),
      ratePoint(R.enemyHalf, (p, b) => `${p} of his roams reach the enemy half, vs ${b}`, (hi) => (hi ? "he roams deep" : "he roams on his own side"), 1),
      ...R.destinations.map((d) => ratePoint(d, (p, b) => `${p} of his roams go to ${d.label}, vs ${b}`, (hi) => (hi ? `he roams to ${d.label} more than most` : `he rarely roams to ${d.label}`), 1)),
    ];
    return { R, games, h, points };
  };
  const { R, games, h, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <SupShell
          stats={[
            meanStat("Roams a game", H.R.perGame, (v) => v.toFixed(2), H.R.provenance, "team"),
            rateStat("Roams worth it", H.R.paidOff, H.R.outcomeProvenance, "signal"),
            meanStat("Roams before 8:00", H.R.before8PerGame, (v) => v.toFixed(2), H.R.provenance),
          ]}
          hero={heroRead(H.points, `${h} roams like a typical support: how often, where to and how it ends are all close to the league.`, H.R.games, H.R.provenance)}
          data={data}
          read="roams"
          scope={scope}
          onScope={setScope}
          games={R.games}
          description={`When he leaves bot lane between 1:30 and 14:00, where he goes, with the jungler or alone, and what happens. ${H.R.games} laned games.`}
          note={
            <>
              A trip is derived from positions (A22): 3,000+ units from bot lane for 8 s or more, away from both fountains. Trips to drake / bot river are counted apart, not as roams.
              Checked against his takedowns far from bot lane: 98% of them, league-wide, fall in a detected trip. What followed (kills, his death, objectives) is GRID events. Lane swaps are left
              out (A15).
            </>
          }
        >
          <Conclusions games={R.games} points={points} typical={`${h} roams like a typical support: how often, where to and how it ends are all close to the league.`} />

          <Panel className="gap-4">
            <SectionHeader title={<span className="flex items-center gap-2">How often <SourceTag provenance={R.provenance} /></span>} aside="1:30–14:00 · per game" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
              <MeanTile label="Roams per game" stat={R.perGame} />
              <MeanTile label="…before 8:00" stat={R.before8PerGame} />
              <MeanTile label="Trips to drake / bot river" stat={R.riverTripsPerGame} />
              <TimeTile label="First roam (median)" t={R.first} timer />
              <RateTile label="With his jungler" r={R.withJungler} />
              <RateTile label="Bot laner left alone in lane" r={R.adcAlone} />
              <RateTile label="Reaching the enemy half" r={R.enemyHalf} />
              <RateTile label="He died (trades included)" r={R.died} provenance={R.outcomeProvenance} />
            </div>
          </Panel>

          <RoamExplorer
            handle={h}
            trips={roamTrips(games)}
            games={games}
            scope={roamScope(R)}
            peer="support"
            sideTrip={{ label: "Drake / bot river trips", one: "trip" }}
            provenance={R.provenance}
          />

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Roams</TableHead>
                  <TableHead>When, where, what followed</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => {
                    const roams = g.roams.filter((r) => r.dest !== RIVER);
                    return (
                      <TableRow key={g.id}>
                        <GameCells g={g} />
                        <TableCell className="tabular text-right">{roams.length}</TableCell>
                        <TableCell className="text-[12px]">
                          {roams.length ? (
                            <span className="flex flex-wrap gap-x-3 gap-y-1">
                              {roams.map((r, i) => (
                                <span key={i} className="whitespace-nowrap">
                                  <span className="tabular text-subtle">{clock(r.t0)}</span> {r.dest}
                                  {r.withJungler ? " (with jungler)" : ""} <span className={OUTCOME[r.outcome].text}>· {r.outcome}</span>
                                </span>
                              ))}
                            </span>
                          ) : (
                            <span className="text-subtle">none detected</span>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </SupShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== Vision control ===================== */

function Vision({ data }: { data: SupportSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const V = data.scopes[scope].vision;
    const games = data.games.filter(inScope(scope));
    const ids = new Set(games.map((g) => g.id));
    const placements = data.placements.filter((p) => ids.has(p.gameId));
    const h = data.player.handle;
    const n1 = (v: number) => v.toFixed(1);

    const points: (Point | null)[] = [
      meanPoint(V.placed, (v, l) => `Control Wards placed before 14:00: ${v} a game (league ${l})`, n1, (hi) => (hi ? `${h} places more Control Wards than most supports` : `${h} places fewer Control Wards than most supports`), 3),
      meanPoint(V.bought, (v, l) => `Control Wards bought before 14:00: ${v} a game (league ${l})`, n1, (hi) => (hi ? "he buys a lot of Control Wards" : "he buys few Control Wards"), 2),
      meanPoint(V.enemyHalf, (v, l) => `Control Wards placed in the enemy half: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he wards deep" : "he wards his own side"), 2),
      meanPoint(V.river, (v, l) => `Control Wards placed in the river: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he holds river vision" : "he places few river Control Wards"), 1),
      ...V.drake.map((d) => ratePoint(d.any, (p, b) => `He has a Control Ward near the pit in the 2 minutes before the ${nthDrake(d.drake)} in ${p} of games, vs ${b}`, (hi) => (hi ? `he sets up vision for the ${nthDrake(d.drake)}` : `he rarely wards the ${nthDrake(d.drake)} before it spawns`), 2)),
      ratePoint(V.oracleStart, (p, b) => `He starts with Oracle Lens (sweeper) in ${p} of games, vs ${b}`, (hi) => (hi ? "he starts with the sweeper" : "he starts with a ward trinket"), 1),
      ...V.visionDiff.map((c) => meanPoint(c.diff, (v) => `Vision score vs the enemy support at ${c.checkpoint}: ${v}`, (v) => signed(v, 1), (hi) => (hi ? `he out-visions the enemy support by ${c.checkpoint}` : `the enemy support out-visions him by ${c.checkpoint}`), 2)),
    ];
    return { V, games, ids, placements, h, n1, points };
  };
  const { V, games, ids, placements, h, n1, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <SupShell
          stats={[
            meanStat("Control Wards placed a game", H.V.placed, (v) => v.toFixed(1), H.V.placedProvenance, "team"),
            ...(H.V.drake[0] ? [rateStat(`Warded before ${nthDrake(H.V.drake[0].drake)}`, H.V.drake[0].any, H.V.provenance, "signal")] : []),
            meanStat("In the enemy half a game", H.V.enemyHalf, (v) => v.toFixed(2), H.V.placedProvenance),
          ]}
          hero={heroRead(H.points, `${h}'s vision looks like a typical support's: Control Wards, drake setup and vision score are all close to the league.`, H.V.games, H.V.provenance)}
          data={data}
          read="vision"
          scope={scope}
          onScope={setScope}
          games={V.games}
          description={`How much he invests in vision before 14:00, where his Control Wards go, whether he wards the drake before it spawns, and his vision score against the enemy support. ${H.V.games} laned games.`}
          note={
            <>
              Purchases and vision score are GRID events (vision score only at GRID's checkpoints around 6:30 and 13:00). Control Ward placements are derived: a Control Ward leaving his
              inventory outside base (A6). {data.notMeasured.join(" ")}
            </>
          }
        >
          <Conclusions games={V.games} points={points} typical={`${h}'s vision looks like a typical support's: Control Wards, drake setup and vision score are all close to the league.`} />

          <Panel className="gap-4">
            <SectionHeader title={<span className="flex items-center gap-2">Control Wards before 14:00 <SourceTag provenance={V.placedProvenance} /></span>} aside="Per game · league = every laned support" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
              <MeanTile label="Bought" stat={V.bought} format={n1} />
              <TimeTile label="First bought (median)" t={V.firstBuy} provenance={V.provenance} timer />
              <MeanTile label="Placed" stat={V.placed} format={n1} />
              <MeanTile label="…in the enemy half" stat={V.enemyHalf} />
              <MeanTile label="…in the river" stat={V.river} />
              <RateTile label="Started with Oracle Lens" r={V.oracleStart} provenance={V.provenance} />
            </div>
          </Panel>

          <div className="flex flex-wrap items-start gap-4">
            <Panel className="min-w-0 flex-[1_1_380px] gap-3">
              <SectionHeader title={<span className="flex items-center gap-2">Warding the drake before it spawns <SourceTag provenance={V.placedProvenance} /></span>} aside="Control Wards within 3,000 units of the pit, 2 min before" />
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Drake</TableHead>
                    <TableHead className="text-right">His</TableHead>
                    <TableHead className="text-right">Enemy support's</TableHead>
                    <TableHead className="text-right">Games he has one</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {V.drake.map((d) => (
                    <TableRow key={d.drake}>
                      <TableCell className="font-medium first-letter:uppercase">{nthDrake(d.drake)}</TableCell>
                      <TableCell className="tabular text-right">{d.his.value === null ? "—" : n2(d.his.value)}</TableCell>
                      <TableCell className="tabular text-right">{d.opp.value === null ? "—" : n2(d.opp.value)}</TableCell>
                      <TableCell className="tabular text-right">
                        {d.any.n ? `${Math.round((d.any.k / d.any.n) * 100)}%` : "—"}{" "}
                        <span className="text-[11px] text-subtle">(league {d.any.league === null ? "—" : `${Math.round(d.any.league * 100)}%`})</span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <p className="m-0 text-xs text-subtle">Per game, games where that drake spawned before 14:00.</p>
            </Panel>
            <Panel className="min-w-0 flex-[1_1_320px] gap-3">
              <SectionHeader title={<span className="flex items-center gap-2">Vision score vs the enemy support <SourceTag provenance={V.provenance} /></span>} aside="GRID checkpoints" />
              <div className="grid grid-cols-1 gap-3">
                {V.visionDiff.map((c) => (
                  <MeanTile key={c.checkpoint} label={`At ${c.checkpoint}`} stat={c.diff} format={(v) => signed(v, 1)} />
                ))}
              </div>
            </Panel>
          </div>

          <WardMapTimeline placements={placements} games={games} zones={V.zones} />
          <p className="-mt-4 m-0 text-xs text-subtle">
            The map covers the whole game, not just the first 14 minutes. A placement is where he stood when the Control Ward left his inventory outside base (A6); wards land within
            ~600 units of that.
          </p>

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Bought</TableHead>
                  <TableHead className="text-right">Placed</TableHead>
                  <TableHead className="text-right">First buy</TableHead>
                  <TableHead className="text-right">First / second drake</TableHead>
                  <TableHead className="text-right">Oracle start</TableHead>
                  <TableHead className="text-right">Vision ~6:30</TableHead>
                  <TableHead className="text-right">Vision ~13:00</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => (
                    <TableRow key={g.id}>
                      <GameCells g={g} />
                      <TableCell className="tabular text-right">{g.controlWards.bought}</TableCell>
                      <TableCell className="tabular text-right">{g.controlWards.placed}</TableCell>
                      <TableCell className="tabular text-right">{g.controlWards.firstBuy === null ? "—" : clock(g.controlWards.firstBuy)}</TableCell>
                      <TableCell className="tabular text-right">
                        {g.controlWards.drake1 ?? "—"} / {g.controlWards.drake2 ?? "—"}
                      </TableCell>
                      <TableCell className="text-right">{g.oracleStart ? "yes" : <span className="text-subtle">no</span>}</TableCell>
                      {g.visionDiff.map((v, i) => (
                        <TableCell key={i} className={cn("tabular text-right", tone(v))}>
                          {v === null ? "—" : signed(v)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </SupShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== Matchups (on the Early fights page) ===================== */

/** How he does against each enemy support (shared section, BotShared.tsx). Roams a game is a style, not good or bad. */
const SUPPORT_METRICS: MatchupMetric[] = [
  { key: "roamsPerGame", label: "Roams / game", phrase: "roams a game", kind: "mean", digits: 1, better: "none" },
  { key: "roamsPaid", label: "Roams worth it", phrase: "roams worth it", kind: "ratio" },
  { key: "wardsPlacedPerGame", label: "Wards placed", phrase: "Control Wards placed a game", kind: "mean", digits: 1 },
  { key: "killParticipation", label: "Kill part.", phrase: "kill participation", kind: "ratio" },
  { key: "deathsPerGame", label: "Deaths", phrase: "deaths a game", kind: "mean", digits: 2, better: "lower" },
];

function Matchups({ data }: { data: SupportSummary }) {
  return (
    <LaneMatchupSection
      h={data.player.handle}
      role="support"
      m={data.matchups}
      metrics={SUPPORT_METRICS}
      title="Which enemy supports change his game?"
      aside="His laned games before 14:00 vs every other support against the same champion"
    />
  );
}

/* ===================== Early fights ===================== */

const FIRST_BLOOD: Record<NonNullable<SupportGame["firstBlood"]>, { label: string; text: string }> = {
  takedown: { label: "He took part", text: "text-good" },
  team: { label: "His team, without him", text: "text-soft" },
  victim: { label: "He was the victim", text: "text-loss" },
  enemy: { label: "Enemy, on a teammate", text: "text-subtle" },
};

function Fights({ data }: { data: SupportSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const F = data.scopes[scope].fights;
    const games = data.games.filter(inScope(scope));
    const h = data.player.handle;

    const points: (Point | null)[] = [
      ratePoint(F.killParticipation, (p, b) => `He's in ${p} of his team's kills before 14:00, vs ${b}`, (hi) => (hi ? `${h} is in more of his team's early kills than most supports` : `${h} is in fewer of his team's early kills than most supports`), 3),
      meanPoint(F.deaths, (v, l) => `Deaths before 14:00: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he dies a lot early" : "he rarely dies early"), 3),
      meanPoint(F.caughtAlone, (v, l) => `Deaths caught alone before 14:00: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he gets caught alone" : "he rarely gets caught alone"), 2),
      meanPoint(F.takedowns, (v, l) => `Takedowns before 14:00: ${v} a game (league ${l})`, n2, (hi) => (hi ? "he's in a lot of early kills" : "he's in few early kills"), 1),
      ...F.firstBlood.map((r) => ratePoint(r, (p, b) => `First blood — ${FIRST_BLOOD[r.label as keyof typeof FIRST_BLOOD]?.label.toLowerCase() ?? r.label}: ${p} of games, vs ${b}`, undefined, 1)),
    ];
    return { F, games, h, points };
  };
  const { F, games, h, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <SupShell
          stats={[
            rateStat("Kill participation", H.F.killParticipation, H.F.provenance, "team"),
            meanStat("Deaths before 14:00", H.F.deaths, (v) => v.toFixed(2), H.F.provenance, "signal"),
            meanStat("Caught alone a game", H.F.caughtAlone, (v) => v.toFixed(2), H.F.caughtProvenance),
          ]}
          hero={heroRead(H.points, `${h}'s early fights look like a typical support's: kill participation, deaths and first blood are all close to the league.`, H.F.games, H.F.provenance)}
          data={data}
          read="fights"
          scope={scope}
          onScope={setScope}
          games={F.games}
          description={`Whether he's in his team's kills before 14:00, how often he dies and gets caught alone, who draws first blood, and how it all changes by champion and matchup. ${H.F.games} laned games.`}
          note={<>Kills, assists and deaths are GRID events. "Caught alone" is derived (A23): no living teammate within 2,500 units when he died.</>}
        >
          <Conclusions games={F.games} points={points} typical={`${h}'s early fights look like a typical support's: kill participation, deaths and first blood are all close to the league.`} />

          <Panel className="gap-4">
            <SectionHeader title={<span className="flex items-center gap-2">Before 14:00 <SourceTag provenance={F.provenance} /></span>} aside="Per game · league = every laned support" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
              <RateTile label="Kill participation" r={F.killParticipation} extra={`${F.killParticipation.k} of ${F.killParticipation.n} team kills`} />
              <MeanTile label="Takedowns" stat={F.takedowns} />
              <MeanTile label="Deaths" stat={F.deaths} />
              <div className="flex flex-col gap-1">
                <MeanTile label="Caught alone" stat={F.caughtAlone} />
                <span className="flex items-center gap-1.5 text-[11px] text-subtle">
                  <SourceTag provenance={F.caughtProvenance} /> no teammate within 2,500 units
                </span>
              </div>
            </div>
          </Panel>

          <Panel className="gap-3">
            <SectionHeader title={<span className="flex items-center gap-2">First blood <SourceTag provenance={F.provenance} /></span>} aside="Share of games · | = league" />
            <ShareBars rows={F.firstBlood.map((r) => ({ ...r, label: FIRST_BLOOD[r.label as keyof typeof FIRST_BLOOD]?.label ?? r.label }))} />
          </Panel>

          <Matchups data={data} />
          {data.habits?.length ? <HabitPanel handle={h} role="support" habits={data.habits} /> : null}

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Kill part.</TableHead>
                  <TableHead className="text-right">Deaths</TableHead>
                  <TableHead className="text-right">Caught alone</TableHead>
                  <TableHead>First blood</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => (
                    <TableRow key={g.id}>
                      <GameCells g={g} />
                      <TableCell className="tabular text-right">
                        {g.takedowns}/{g.teamKills}
                      </TableCell>
                      <TableCell className="tabular text-right">{g.deaths}</TableCell>
                      <TableCell className={cn("tabular text-right", g.caughtAlone > 0 && "text-loss")}>{g.caughtAlone}</TableCell>
                      <TableCell className={cn("text-[12px]", g.firstBlood ? FIRST_BLOOD[g.firstBlood].text : "text-subtle")}>{g.firstBlood ? FIRST_BLOOD[g.firstBlood].label : "none before 14:00"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </SupShell>
      </Page>
    </AssumptionsProvider>
  );
}
