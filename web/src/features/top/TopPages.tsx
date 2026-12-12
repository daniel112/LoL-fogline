import { Info } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import {
  PinnedCrumb,
  PlayerHero,
  type HeroRead,
  type HeroStat,
} from "@/components/PlayerHero";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { ScrollBox } from "@/components/ScrollBox";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { source } from "@/data/source";
import type {
  MeanStat,
  SideScope,
  TopGame,
  TopLaneSummary,
  TopTeleport,
} from "@/data/types";
import { useData } from "@/data/useData";
import { toView } from "@/lib/rift";
import { formatDate } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { HabitPanel } from "@/features/mid/HabitPanel";
import { MeanTile, NotableBadge } from "@/features/mid/Stats";
import {
  Conclusions,
  MeanCell,
  LaneMatchupSection,
  type MatchupMetric,
  OwnPick,
  RateTile,
  ResultMark,
  TimeTile,
  clock,
  meanPoint,
  lg,
  pctOf,
  ratePoint,
  signed,
  useScope,
  type Point,
  heroRead,
  meanStat,
  rateStat,
} from "@/features/bot/BotShared";

/** Top lane Fog Reads: three pages over one export (teams/<id>/top-lane/<player>.json, docs/top-analyzer.md). */

type TopRead = "lane" | "teleports" | "side-lane";
const READ_TITLE: Record<TopRead, string> = {
  lane: "Lane matchup",
  teleports: "Teleport use",
  "side-lane": "Side-lane time",
};
const READ_KIND = {
  lane: "top-lane-matchup",
  teleports: "top-teleport",
  "side-lane": "top-side-lane",
} as const;

function useTopLane() {
  const { teamId = "", playerId = "" } = useParams();
  return useData(() => source.getTopLane(teamId, playerId), [teamId, playerId]);
}

export function TopLanePage() {
  const state = useTopLane();
  return <Loaded state={state}>{(data) => <LaneMatchup data={data} />}</Loaded>;
}
const perGameSub = (league: number | null) =>
  league === null ? "a game" : `a game · league ${league.toFixed(2)}`;

export function TopTeleportPage() {
  const state = useTopLane();
  return <Loaded state={state}>{(data) => <Teleports data={data} />}</Loaded>;
}
export function TopSideLanePage() {
  const state = useTopLane();
  return <Loaded state={state}>{(data) => <SideLane data={data} />}</Loaded>;
}

const pct = (v: number) => `${Math.round(v * 100)}%`;
const tone = (v: number | null | undefined) =>
  v === null || v === undefined || v === 0
    ? ""
    : v > 0
      ? "text-signal"
      : "text-side-blue-text";
const inScope = (scope: SideScope) => (g: TopGame) =>
  scope === "all" || g.side === scope;

/* ---------- page shell ---------- */

function TopShell({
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
  data: TopLaneSummary;
  read: TopRead;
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
        role="top"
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

      <div
        role="note"
        className="flex items-start gap-3 rounded-xl border border-dashed border-line-hover bg-surface px-4 py-3"
      >
        <Info className="mt-0.5 size-5 shrink-0 text-subtle" aria-hidden />
        <span className="text-[13px] text-soft">{note}</span>
      </div>

      <SideFilterBar value={scope} onChange={onScope} games={games}>
        <PinnedCrumb
          teamId={player.teamId}
          handle={player.handle}
          title={READ_TITLE[read]}
        />
      </SideFilterBar>

      {children}
    </>
  );
}

function GameCells({ g }: { g: TopGame }) {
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
        <span
          className="flex items-center gap-1.5 whitespace-nowrap"
          title={`${g.champion} vs ${g.oppChampion ?? "?"}`}
        >
          <OwnPick>
            <ChampionIcon name={g.champion} className="size-6" />
          </OwnPick>
          <span className="text-subtle">vs</span>
          {g.oppChampion ? (
            <ChampionIcon name={g.oppChampion} className="size-6" />
          ) : (
            "?"
          )}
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
          <span className="text-signal">{h}</span> vs enemy top
        </TableHead>
        {children}
      </TableRow>
    </TableHeader>
  );
}

/* ===================== Lane matchup ===================== */

/** Which enemy top laners give him a hard lane? (shared section, BotShared.tsx). */
const TOP_METRICS: MatchupMetric[] = [
  {
    key: "goldDiff10",
    label: "Gold @10",
    phrase: "gold at 10:00",
    kind: "mean",
    signed: true,
    digits: 0,
  },
  {
    key: "csDiffCheckpoint",
    label: "CS ~6:30",
    phrase: "CS at ~6:30",
    kind: "mean",
    signed: true,
    digits: 1,
  },
  {
    key: "soloBalance",
    label: "Solo K − D",
    phrase: "solo kills minus solo deaths a game",
    kind: "mean",
    signed: true,
    digits: 2,
  },
];

function LaneMatchup({ data }: { data: TopLaneSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const L = data.scopes[scope].lane;
    const at = (m: number) => L.at.find((a) => a.minute === m)!;
    const games = data.games.filter(inScope(scope)).filter((g) => g.laned);
    const h = data.player.handle;
    const n2 = (v: number) => v.toFixed(2);

    const points: (Point | null)[] = [
      meanPoint(
        at(10).goldDiff,
        (v) => `Gold vs his lane opponent at 10:00: ${v} on average`,
        (v) => signed(v),
        (hi) =>
          hi
            ? `${h} is usually ahead in gold by 10:00`
            : `${h} usually falls behind in gold by 10:00`,
        3,
      ),
      meanPoint(
        at(6).goldDiff,
        (v) => `Gold vs his lane opponent at 6:00: ${v} on average`,
        (v) => signed(v),
        (hi) => (hi ? "he's ahead by 6:00" : "he's behind by 6:00"),
        2,
      ),
      meanPoint(
        L.checkpoint.csDiff,
        (v) => `Exact CS vs his lane opponent at the ~6:30 checkpoint: ${v}`,
        (v) => signed(v, 1),
        (hi) => (hi ? "he out-farms his opponent" : "he's out-farmed"),
        2,
      ),
      meanPoint(
        L.fights.soloKills,
        (v, l) =>
          `Solo kills on the enemy top laner before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) => (hi ? "he gets solo kills" : "he rarely gets solo kills"),
        2,
      ),
      meanPoint(
        L.fights.soloDeaths,
        (v, l) =>
          `Solo deaths to the enemy top laner before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) => (hi ? "he gets solo killed" : "he rarely gets solo killed"),
        2,
      ),
      meanPoint(
        L.fights.deaths,
        (v, l) => `All his deaths before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) =>
          hi ? "he dies a lot before 14:00" : "he rarely dies before 14:00",
        2,
      ),
      meanPoint(
        L.fights.deathsJungler,
        (v, l) =>
          `Deaths with the enemy jungler involved before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) => (hi ? "junglers often kill him" : "junglers rarely catch him"),
        2,
      ),
      meanPoint(
        L.ganks.enemy,
        (v, l) =>
          `Enemy jungler ganks on top before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) =>
          hi ? "enemy junglers come top often" : "enemy junglers rarely come top",
        1,
      ),
      meanPoint(
        L.ganks.own,
        (v, l) =>
          `His own jungler's ganks top before 14:00: ${v} a game (league ${l})`,
        n2,
        (hi) =>
          hi ? "his jungler plays for top" : "his jungler rarely plays for top",
        1,
      ),
      ratePoint(
        L.fights.diesFirst,
        (p) =>
          `He's the first of the two top laners to die (before 14:00) in ${p} of games where one did`,
        (hi) =>
          hi
            ? "he usually dies first in lane"
            : "his lane opponent usually dies first",
        1,
      ),
      ratePoint(
        L.structures.towerLostFirst,
        (p) => `His top outer tower falls first in ${p} of games`,
        (hi) =>
          hi
            ? "he usually loses the first top tower"
            : "he usually takes the first top tower",
        1,
      ),
      meanPoint(
        L.structures.plates,
        (v, l) => `Top plates his team takes by 14:00: ${v} a game (league ${l})`,
        (v) => v.toFixed(1),
        (hi) => (hi ? "he takes top plates" : "he takes few plates"),
        1,
      ),
      meanPoint(
        L.structures.oppPlates,
        (v, l) => `Top plates his team loses by 14:00: ${v} a game (league ${l})`,
        (v) => v.toFixed(1),
        (hi) => (hi ? "he gives up top plates" : "he rarely gives up top plates"),
        1,
      ),
    ];
    return { L, at, games, h, n2, points };
  };
  const { L, at, games, h, n2, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <TopShell
          stats={[
            meanStat(
              "Gold vs his opponent at 10:00",
              H.at(10).goldDiff,
              (v) => signed(v),
              H.at(10).provenance,
              "team",
              "vs the enemy top laner",
            ),
            meanStat(
              "CS vs his opponent at ~6:30",
              H.L.checkpoint.csDiff,
              (v) => signed(v, 1),
              H.L.checkpoint.provenance,
              "signal",
              "vs the enemy top laner",
            ),
            meanStat(
              "Solo kills before 14:00",
              H.L.fights.soloKills,
              (v) => v.toFixed(2),
              H.L.fights.provenance,
            ),
          ]}
          hero={heroRead(
            H.points,
            `${h}'s lane looks like a typical top lane: nothing about gold, CS, solo kills or jungle pressure stands out from an even lane.`,
            H.L.games,
            H.at(10).provenance,
          )}
          data={data}
          read="lane"
          scope={scope}
          onScope={setScope}
          games={L.games}
          description={`How his top lane goes until 14:00: gold, levels and CS against his lane opponent, solo kills and deaths, how often junglers come top, plates and the first tower. ${H.L.games} laned games.`}
          note={
            <>
              Gold, levels, kills, plates and towers are GRID events, compared
              with the enemy top laner in the same game; exact CS comes from
              GRID's checkpoint around 6:30. Ganks are derived (A4). Lane swaps
              are left out (A19). {data.notMeasured.join(" ")}
            </>
          }
        >
          <Conclusions
            games={L.games}
            points={points}
            typical={`${h}'s lane looks like a typical top lane: nothing about gold, CS, solo kills or jungle pressure stands out from an even lane.`}
          />

          <div className="flex flex-wrap items-start gap-4">
            <Panel className="min-w-0 flex-[2_1_520px] gap-3">
              <SectionHeader
                title={
                  <span className="flex items-center gap-2">
                    Gold and levels vs his lane opponent{" "}
                    <SourceTag provenance={at(10).provenance} />
                  </span>
                }
                aside="Average per game · 95% range · ▲▼ clearly ahead / behind"
              />
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Difference</TableHead>
                    <TableHead className="text-right">at 3:00</TableHead>
                    <TableHead className="text-right">at 6:00</TableHead>
                    <TableHead className="text-right">at 10:00</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow>
                    <TableCell className="font-medium">Gold</TableCell>
                    {[3, 6, 10].map((m) => (
                      <MeanCell
                        key={m}
                        m={at(m).goldDiff}
                        fmt={(v) => signed(v)}
                      />
                    ))}
                  </TableRow>
                  <TableRow>
                    <TableCell className="font-medium">Level</TableCell>
                    {[3, 6, 10].map((m) => (
                      <MeanCell
                        key={m}
                        m={at(m).levelDiff}
                        fmt={(v) => signed(v, 2)}
                      />
                    ))}
                  </TableRow>
                </TableBody>
              </Table>
            </Panel>
            <Panel className="min-w-0 flex-[1_1_320px] gap-3">
              <SectionHeader
                title={
                  <span className="flex items-center gap-2">
                    At GRID's ~6:30 checkpoint{" "}
                    <SourceTag provenance={L.checkpoint.provenance} />
                  </span>
                }
                aside={`in ${pctOf(L.checkpoint.coverage)} of his games`}
              />
              <div className="grid grid-cols-1 gap-3">
                <MeanTile
                  label="CS vs lane opponent"
                  stat={L.checkpoint.csDiff}
                  format={(v) => signed(v, 1)}
                />
                <MeanTile
                  label="XP vs lane opponent"
                  stat={L.checkpoint.xpDiff}
                  format={(v) => signed(v)}
                />
                <MeanTile
                  label="Damage to champions vs opponent"
                  stat={L.checkpoint.damageDiff}
                  format={(v) => signed(v)}
                />
              </div>
            </Panel>
          </div>

          <Panel className="gap-4">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Kills and deaths before 14:00{" "}
                  <SourceTag provenance={L.fights.provenance} />
                </span>
              }
              aside="Per game · league = every laned top laner"
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
              <MeanTile
                label="Solo kills on his lane opponent"
                stat={L.fights.soloKills}
              />
              <MeanTile
                label="Solo deaths to his lane opponent"
                stat={L.fights.soloDeaths}
              />
              <MeanTile label="All his kills" stat={L.fights.kills} />
              <MeanTile label="All his deaths" stat={L.fights.deaths} />
              <MeanTile
                label="Deaths with the enemy jungler in on it"
                stat={L.fights.deathsJungler}
              />
              <RateTile
                label="He dies first of the two top laners"
                r={L.fights.diesFirst}
                extra={`${L.fights.diesFirst.k} of ${L.fights.diesFirst.n} games`}
              />
            </div>
          </Panel>

          <div className="flex flex-wrap items-start gap-4">
            <Panel className="min-w-0 flex-[1_1_380px] gap-4">
              <SectionHeader
                title={
                  <span className="flex items-center gap-2">
                    Jungle pressure on top{" "}
                    <SourceTag provenance={L.ganks.provenance} />
                  </span>
                }
                aside="Ganks before 14:00, per game"
              />
              <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
                <MeanTile label="Enemy jungler ganks" stat={L.ganks.enemy} />
                <MeanTile
                  label="…ending in a kill or trade"
                  stat={L.ganks.enemyWithKill}
                />
                <MeanTile label="His jungler's ganks top" stat={L.ganks.own} />
              </div>
            </Panel>
            <Panel className="min-w-0 flex-[1_1_380px] gap-4">
              <SectionHeader
                title={
                  <span className="flex items-center gap-2">
                    Plates and the first tower{" "}
                    <SourceTag provenance={L.structures.provenance} />
                  </span>
                }
                aside="Top lane"
              />
              <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
                <MeanTile
                  label="Plates taken by 14:00"
                  stat={L.structures.plates}
                  format={(v) => v.toFixed(1)}
                />
                <MeanTile
                  label="Plates lost by 14:00"
                  stat={L.structures.oppPlates}
                  format={(v) => v.toFixed(1)}
                />
                <RateTile
                  label="His outer tower falls first"
                  r={L.structures.towerLostFirst}
                />
              </div>
            </Panel>
          </div>

          <Panel className="gap-3">
            <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
              <MeanTile
                label="His time in the forward half of the lane"
                stat={L.forward.share}
                format={pct}
              />
              <MeanTile
                label="Lane opponent's time forward"
                stat={L.forward.oppShare}
                format={pct}
              />
            </div>
            <p className="m-0 flex items-center gap-1.5 text-xs text-subtle">
              <SourceTag provenance={L.forward.provenance} /> Forward = share of
              his 1:30–6:00 positions in top lane past its midpoint, toward the
              enemy tower (A19). It's where he stands, not where the wave is.
            </p>
          </Panel>

          <LaneMatchupSection
            h={h}
            role="top laner"
            m={data.matchups}
            metrics={TOP_METRICS}
          />

          {data.habits?.length ? (
            <HabitPanel handle={h} role="top laner" habits={data.habits} />
          ) : null}

          <Panel className="gap-3">
            <SectionHeader
              title="Game by game"
              aside={`${games.length} laned games · latest first`}
            />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Gold @6</TableHead>
                  <TableHead className="text-right">Gold @10</TableHead>
                  <TableHead className="text-right">CS ~6:30</TableHead>
                  <TableHead className="text-right">Solo K/D</TableHead>
                  <TableHead className="text-right">Deaths (jungler)</TableHead>
                  <TableHead className="text-right">Ganks on him</TableHead>
                  <TableHead className="text-right">Plates</TableHead>
                  <TableHead className="text-right">First tower</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => (
                    <TableRow key={g.id}>
                      <GameCells g={g} />
                      <TableCell
                        className={cn("tabular text-right", tone(g.goldDiff6))}
                      >
                        {signed(g.goldDiff6)}
                      </TableCell>
                      <TableCell
                        className={cn("tabular text-right", tone(g.goldDiff10))}
                      >
                        {signed(g.goldDiff10)}
                      </TableCell>
                      <TableCell
                        className={cn(
                          "tabular text-right",
                          g.checkpoint &&
                            tone(g.checkpoint.cs - g.checkpoint.oppCs),
                        )}
                      >
                        {g.checkpoint
                          ? signed(g.checkpoint.cs - g.checkpoint.oppCs)
                          : "—"}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {g.soloKills === null
                          ? "—"
                          : `${g.soloKills}/${g.soloDeaths}`}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {g.deaths === null
                          ? "—"
                          : `${g.deaths} (${g.deathsJungler})`}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {g.enemyJgGanks ?? "—"}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {g.plates === null ? "—" : `${g.plates}–${g.oppPlates}`}
                      </TableCell>
                      <TableCell
                        className={cn(
                          "text-right",
                          g.firstTower === "us"
                            ? "text-signal"
                            : g.firstTower === "them"
                              ? "text-side-blue-text"
                              : "text-subtle",
                        )}
                      >
                        {g.firstTower === "us"
                          ? "took it"
                          : g.firstTower === "them"
                            ? "lost it"
                            : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </TopShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== Teleport use ===================== */

const OUTCOME: Record<
  TopTeleport["outcome"],
  { label: string; fill: string; text: string }
> = {
  takedown: { label: "Takedown", fill: "fill-good", text: "text-good" },
  trade: {
    label: "Trade (takedown, he died)",
    fill: "fill-signal",
    text: "text-signal",
  },
  objective: { label: "Objective", fill: "fill-ward", text: "text-ward" },
  died: { label: "He died", fill: "fill-loss", text: "text-loss" },
  nothing: {
    label: "Nothing within 30 s",
    fill: "fill-subtle",
    text: "text-subtle",
  },
};

type GameTp = TopTeleport & { game: TopGame };

/** Teleport landings coloured by what followed. In one-game mode (`numbered`) every Teleport shows its path from where
 * it started (dashed) and its order; `active` highlights one and dims the rest; clicking one calls `onPick`. */
function TeleportMap({
  tps,
  label,
  numbered = false,
  active = null,
  onPick,
}: {
  tps: GameTp[];
  label: string;
  numbered?: boolean;
  active?: number | null;
  onPick?: (i: number) => void;
}) {
  const [hover, setHover] = useState<GameTp | null>(null);
  const tip = hover ?? (active !== null ? tps[active] : null) ?? null;
  return (
    <div className="flex flex-col gap-2">
      <div className="relative">
        <RiftMap label={label}>
          {tps.map((t, i) => {
            const p = toView(t);
            const o = toView({ x: t.fromX, y: t.fromY });
            const on = hover === t || active === i;
            const dim =
              numbered && active !== null && active !== i && hover !== t;
            return (
              <g
                key={i}
                onMouseEnter={() => setHover(t)}
                onMouseLeave={() => setHover(null)}
                onClick={onPick ? () => onPick(i) : undefined}
                className={onPick ? "cursor-pointer" : undefined}
                opacity={dim ? 0.3 : 1}
              >
                {numbered || on ? (
                  <line
                    x1={o.x}
                    y1={o.y}
                    x2={p.x}
                    y2={p.y}
                    className={
                      on ? "stroke-foreground/80" : "stroke-foreground/40"
                    }
                    strokeWidth={on ? 3 : 2}
                    strokeDasharray="8 6"
                  />
                ) : null}
                {numbered ? (
                  <circle
                    cx={o.x}
                    cy={o.y}
                    r={5}
                    className="fill-foreground/70"
                  />
                ) : null}
                <circle
                  cx={p.x}
                  cy={p.y}
                  r={numbered ? (on ? 19 : 16) : on ? 7 : 4.5}
                  className={cn(OUTCOME[t.outcome].fill, "stroke-background")}
                  strokeWidth={numbered ? 2 : 1.2}
                  opacity={0.95}
                />
                {numbered ? (
                  <text
                    x={p.x}
                    y={p.y + 6}
                    textAnchor="middle"
                    fontSize={17}
                    fontWeight={700}
                    className="pointer-events-none fill-background"
                  >
                    {i + 1}
                  </text>
                ) : null}
              </g>
            );
          })}
        </RiftMap>
        {tip ? (
          <div className="pointer-events-none absolute right-2 bottom-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow">
            <div className="font-semibold">
              {clock(tip.t)} · {tip.fromBase ? "base → " : ""}
              {tip.dest}
            </div>
            <div className={OUTCOME[tip.outcome].text}>
              {OUTCOME[tip.outcome].label}
            </div>
            {numbered ? null : (
              <div className="text-subtle">
                {formatDate(tip.game.date)} vs {tip.game.opponent} ·{" "}
                {tip.game.champion}
              </div>
            )}
          </div>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-3 text-[11px] text-subtle">
        {Object.entries(OUTCOME).map(([k, v]) => (
          <span key={k} className="flex items-center gap-1.5">
            <svg className="size-2.5" viewBox="0 0 10 10" aria-hidden>
              <circle cx={5} cy={5} r={5} className={v.fill} />
            </svg>
            {v.label}
          </span>
        ))}
      </div>
    </div>
  );
}

const OBJECTIVE_AREAS = new Set(["drake", "baron / grubs"]);
const LANE_AREAS = new Set(["bot lane", "mid lane"]);
const rateOf = (rows: { k: number; n: number }[]) => {
  const k = rows.reduce((a, r) => a + r.k, 0),
    n = rows.reduce((a, r) => a + r.n, 0);
  return n ? Math.round((100 * k) / n) : null;
};

/** Where his map Teleports land and how often each place is worth it, both vs every top laner. Replaces the landing
 * map: answers "where should we expect his Teleport, and where does it hurt?" */
function WhereItWorks({
  T,
  h,
}: {
  T: TopLaneSummary["scopes"][SideScope]["teleport"];
  h: string;
}) {
  const by = new Map((T.paidOffBy ?? []).map((r) => [r.label, r]));
  const rows = T.destinations.filter((d) => d.k > 0).sort((a, b) => b.k - a.k);
  const objW = (T.paidOffBy ?? []).filter((r) => OBJECTIVE_AREAS.has(r.label));
  const laneW = (T.paidOffBy ?? []).filter((r) => LANE_AREAS.has(r.label));
  const leagueOf = (rs: typeof objW) => {
    // Pool the league rates, weighted by his own Teleports there (close enough for a one-line summary).
    const n = rs.reduce((a, r) => a + r.n, 0);
    return n
      ? Math.round(
          (100 * rs.reduce((a, r) => a + (r.league ?? 0) * r.n, 0)) / n,
        )
      : null;
  };
  const standouts = (T.paidOffBy ?? []).filter((r) => r.direction && r.n >= 8);
  return (
    <Panel className="gap-3">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Where his Teleports land, and where they work{" "}
            <SourceTag provenance={T.outcomeProvenance} />
          </span>
        }
        aside={`${T.destinations[0]?.n ?? 0} Teleports away from top lane, before 25:00`}
      />
      {objW.length && laneW.length ? (
        <p className="m-0 rounded-lg bg-background px-3 py-2 text-[14px] leading-snug">
          Into objective fights (Drake, Baron) his Teleports are worth it{" "}
          <b>{rateOf(objW)}%</b> of the time (league {leagueOf(objW)}%); into
          lanes (bot, mid) only <b>{rateOf(laneW)}%</b> (league{" "}
          {leagueOf(laneW)}%).
          {standouts.length
            ? ` Stands out: ${standouts.map((r) => `${r.label} ${pctOf(r)} vs ${lg(r.league)}`).join(", ")}.`
            : " At each place he's close to the league: expect him to Teleport into objective fights, like most top laners."}
        </p>
      ) : null}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Lands at</TableHead>
            <TableHead className="text-right">Share of his Teleports</TableHead>
            <TableHead className="text-right">League</TableHead>
            <TableHead className="text-right">Worth it there</TableHead>
            <TableHead className="text-right">League</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((d) => {
            const w = by.get(d.label);
            return (
              <TableRow key={d.label}>
                <TableCell className="font-semibold capitalize">
                  {d.label}
                </TableCell>
                <TableCell className="tabular text-right">
                  <span className="inline-flex items-center justify-end gap-1.5">
                    <NotableBadge direction={d.direction} /> {pctOf(d)}{" "}
                    <span className="text-xs text-subtle">({d.k})</span>
                  </span>
                </TableCell>
                <TableCell className="tabular text-right text-subtle">
                  {lg(d.league)}
                </TableCell>
                <TableCell
                  className={cn(
                    "tabular text-right font-semibold",
                    w && w.n < 8 && "text-subtle",
                  )}
                >
                  {w ? (
                    <span className="inline-flex items-center justify-end gap-1.5">
                      <NotableBadge direction={w.direction} /> {pctOf(w)}
                    </span>
                  ) : (
                    "—"
                  )}
                </TableCell>
                <TableCell className="tabular text-right text-subtle">
                  {w ? lg(w.league) : "—"}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <div className="grid grid-cols-2 gap-3">
        <RateTile
          label="Worth it overall (takedown, trade or objective)"
          r={T.paidOff}
          provenance={T.outcomeProvenance}
        />
        <RateTile
          label="He died within 30 s"
          r={T.died}
          provenance={T.outcomeProvenance}
        />
      </div>
      <p className="m-0 text-xs text-subtle">
        Worth it = a takedown, a trade or an objective within 30 s of landing
        (GRID events). Where he lands is read from movement (A20). League =
        every top laner&apos;s Teleports to the same place. Grey = fewer than 8
        Teleports there.
      </p>
    </Panel>
  );
}

function Teleports({ data }: { data: TopLaneSummary }) {
  const [scope, setScope] = useScope();
  const [onlyAway, setOnlyAway] = useState(true);
  const [mapMode, setMapMode] = useState<"game" | "all">("game");
  const [showGames, setShowGames] = useState(false);
  const [pick, setPick] = useState<{ game: string; tp: number | null } | null>(
    null,
  );
  const heroOf = (scope: SideScope) => {
    const T = data.scopes[scope].teleport;
    const games = data.games.filter(inScope(scope));
    const h = data.player.handle;
    const all = games.flatMap((g) => g.teleports.map((t) => ({ ...t, game: g })));
    const shown = onlyAway ? all.filter((t) => t.dest !== "top lane") : all;
    // The picked game: the one clicked, else the latest game with a Teleport.
    const selGame =
      games.find((g) => g.id === pick?.game) ??
      games.find((g) => g.teleports.length) ??
      null;
    const selTps: GameTp[] = selGame
      ? selGame.teleports.map((t) => ({ ...t, game: selGame }))
      : [];
    const selTp = pick && selGame && pick.game === selGame.id ? pick.tp : null;

    const points: (Point | null)[] = [
      meanPoint(
        T.perGame,
        (v, l) => `Teleports before 25:00: ${v} a game (league ${l})`,
        (v) => v.toFixed(2),
        (hi) =>
          hi
            ? `${h} Teleports more than most top laners`
            : `${h} Teleports less than most top laners`,
        3,
      ),
      meanPoint(
        T.awayPerGame,
        (v, l) =>
          `Teleports onto the map (away from top lane): ${v} a game (league ${l})`,
        (v) => v.toFixed(2),
        (hi) =>
          hi
            ? "he often Teleports into other lanes and fights"
            : "he rarely Teleports onto the map",
        3,
      ),
      meanPoint(
        T.before14PerGame,
        (v, l) => `Teleports before 14:00: ${v} a game (league ${l})`,
        (v) => v.toFixed(2),
        (hi) => (hi ? "he uses Teleport early" : "he saves Teleport early on"),
        2,
      ),
      ratePoint(
        T.fromBase,
        (p, b) =>
          `${p} of his Teleports start in base (back to lane after a recall), vs ${b}`,
        (hi) =>
          hi
            ? "he often spends Teleport to get back to lane"
            : "he rarely spends Teleport just to get back to lane",
        1,
      ),
      ratePoint(
        T.paidOff,
        (p, b) =>
          `${p} of his map Teleports end in a takedown or an objective within 30 s, vs ${b}`,
        (hi) =>
          hi
            ? "his map Teleports are worth it more often than most"
            : "his map Teleports are worth it less often than most",
        2,
      ),
      ratePoint(
        T.died,
        (p, b) => `He dies within 30 s of ${p} of his map Teleports, vs ${b}`,
        (hi) =>
          hi
            ? "he often dies after Teleporting in"
            : "he rarely dies after Teleporting in",
        1,
      ),
      T.drakes
        ? ratePoint(
            T.drakes.withTp,
            (p, b) =>
              `He Teleports in for ${p} of drakes taken before 25:00, vs ${b}`,
            (hi) =>
              hi
                ? "he often Teleports in for drakes"
                : "he rarely Teleports in for drakes",
            2,
          )
        : null,
      ...T.destinations.map((d) =>
        ratePoint(
          d,
          (p, b) => `${p} of his map Teleports land at ${d.label}, vs ${b}`,
          (hi) =>
            hi
              ? `he Teleports to ${d.label} more than most`
              : `he rarely Teleports to ${d.label}`,
          1,
        ),
      ),
    ];
    return { T, games, h, all, shown, selGame, selTps, selTp, points };
  };
  const { T, games, h, all, shown, selGame, selTps, selTp, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <TopShell
          stats={[
            // Counts only cover Teleports before 25:00: say so in the label, not just the description.
            meanStat(
              "Teleports before 25:00",
              H.T.perGame,
              (v) => v.toFixed(2),
              H.T.provenance,
              "team",
              perGameSub(H.T.perGame.league),
            ),
            rateStat(
              "Map Teleports worth it",
              H.T.paidOff,
              H.T.outcomeProvenance,
              "signal",
            ),
            meanStat(
              "Onto the map before 25:00",
              H.T.awayPerGame,
              (v) => v.toFixed(2),
              H.T.provenance,
              "plain",
              perGameSub(H.T.awayPerGame.league),
            ),
          ]}
          hero={heroRead(
            H.points,
            `${h} uses Teleport like a typical top laner: how often, where it lands and how it ends are all close to the league.`,
            H.T.games,
            H.T.provenance,
          )}
          data={data}
          read="teleports"
          scope={scope}
          onScope={setScope}
          games={T.games}
          description={`When and where he Teleports before 25:00, back to lane or onto the map, and what happens in the 30 seconds after he lands. ${H.T.games} games.`}
          note={
            <>
              GRID doesn't record summoner spells, so a Teleport is read from
              movement: a jump of 4,000+ units faster than any walk or dash that
              doesn't land in base (A20). Checked against junglers and bot
              laners, who don't take Teleport: about 5% of detected Teleports
              may be something else (long-range ultimates). What followed
              (kills, his death, objectives) is GRID events.
            </>
          }
        >
          <Conclusions
            games={T.games}
            points={points}
            typical={`${h} uses Teleport like a typical top laner: how often, where it lands and how it ends are all close to the league.`}
          />

          <Panel className="gap-4">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  How often <SourceTag provenance={T.provenance} />
                </span>
              }
              aside="Before 25:00 · per game"
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
              <MeanTile label="Teleports per game" stat={T.perGame} />
              <MeanTile label="…before 14:00" stat={T.before14PerGame} />
              <MeanTile
                label="…onto the map (away from top)"
                stat={T.awayPerGame}
              />
              <TimeTile label="First Teleport (median)" t={T.first} timer />
              <RateTile label="From base, back to lane" r={T.fromBase} />
              <RateTile label="Landing away from top lane" r={T.away} />
            </div>
          </Panel>

          <WhereItWorks T={T} h={h} />

          {T.drakes ? (
            <Panel className="gap-4">
              <SectionHeader
                title={
                  <span className="flex items-center gap-2">
                    Teleports for drakes <SourceTag provenance={T.provenance} />
                  </span>
                }
                aside={`Drakes taken before 25:00 · a map Teleport landing in the ${T.drakes.window} s before the take`}
              />
              {T.drakes.takenWithTp.n && T.drakes.takenWithoutTp.n ? (
                <p className="m-0 rounded-lg bg-background px-3 py-2 text-[14px] leading-snug">
                  When {h} Teleported in for a drake, his team got it{" "}
                  <b>{pctOf(T.drakes.takenWithTp)}</b> of the time; when he
                  didn&apos;t Teleport in,{" "}
                  <b>{pctOf(T.drakes.takenWithoutTp)}</b>.
                </p>
              ) : null}
              <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
                <RateTile
                  label="Drakes he Teleported in for"
                  r={T.drakes.withTp}
                />
                <RateTile
                  label="His map Teleports that were for a drake"
                  r={T.drakes.tpsForDrake}
                />
                <RateTile
                  label="With his Teleport: his team got the drake"
                  r={T.drakes.takenWithTp}
                  provenance={T.outcomeProvenance}
                />
                <RateTile
                  label="Without his Teleport: his team got the drake"
                  r={T.drakes.takenWithoutTp}
                  provenance={T.outcomeProvenance}
                />
              </div>
              <p className="m-0 text-xs text-subtle">
                Drake takes and which team took them are GRID events; the
                Teleport is read from movement (A20). Both teams' drakes count,
                so "got the drake" is out of every drake taken before 25:00, by
                either team. Association, not cause: a team that's ahead both
                takes more drakes and has more reasons to Teleport.
              </p>
            </Panel>
          ) : null}

          <Panel className="gap-3">
            <button
              type="button"
              onClick={() => setShowGames((v) => !v)}
              aria-expanded={showGames}
              className="flex items-center justify-between gap-3 text-left"
            >
              <span className="font-heading text-[17px] font-semibold">
                {showGames ? "▾" : "▸"} Game by game, with every Teleport on the
                map
              </span>
              <span className="text-xs text-subtle">
                {showGames ? "Hide" : `Show ${games.length} games`}
              </span>
            </button>
            {showGames ? (
              <>
                <p className="m-0 text-xs text-subtle">
                  Latest first. Pick a game, or one of its Teleports, to see it
                  on the map.
                </p>
                <div className="flex flex-wrap items-start gap-4">
                  <div className="min-w-0 flex-[1_1_600px]">
                    <ScrollBox maxHeight={640} label="games">
                      <Table>
                        <GameTableHead h={h}>
                          <TableHead className="text-right">
                            Teleports
                          </TableHead>
                          <TableHead>When, where, what followed</TableHead>
                        </GameTableHead>
                        <TableBody>
                          {games.map((g) => {
                            const on =
                              mapMode === "game" && selGame?.id === g.id;
                            return (
                              <TableRow
                                key={g.id}
                                onClick={() => {
                                  setMapMode("game");
                                  setPick({ game: g.id, tp: null });
                                }}
                                aria-selected={on}
                                className={cn(
                                  "cursor-pointer",
                                  on &&
                                    "bg-surface-hover shadow-[inset_3px_0_0_var(--fl-signal)]",
                                )}
                              >
                                <GameCells g={g} />
                                <TableCell className="tabular text-right">
                                  {g.teleports.length}
                                </TableCell>
                                <TableCell className="text-[12px]">
                                  {g.teleports.length ? (
                                    <span className="flex flex-wrap gap-x-1.5 gap-y-1">
                                      {g.teleports.map((t, i) => (
                                        <button
                                          type="button"
                                          key={i}
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            setMapMode("game");
                                            setPick({
                                              game: g.id,
                                              tp: on && selTp === i ? null : i,
                                            });
                                          }}
                                          className={cn(
                                            "rounded-md border px-1.5 py-0.5 whitespace-nowrap",
                                            on && selTp === i
                                              ? "border-foreground/60 bg-background"
                                              : "border-transparent hover:border-line-strong",
                                          )}
                                        >
                                          {on ? (
                                            <b className="mr-1 tabular">
                                              {i + 1}
                                            </b>
                                          ) : null}
                                          <span className="tabular text-subtle">
                                            {clock(t.t)}
                                          </span>{" "}
                                          {t.fromBase ? "base → " : ""}
                                          {t.dest}{" "}
                                          <span
                                            className={OUTCOME[t.outcome].text}
                                          >
                                            · {t.outcome}
                                          </span>
                                        </button>
                                      ))}
                                    </span>
                                  ) : (
                                    <span className="text-subtle">
                                      none detected
                                    </span>
                                  )}
                                </TableCell>
                              </TableRow>
                            );
                          })}
                        </TableBody>
                      </Table>
                    </ScrollBox>
                  </div>
                  <div className="flex w-full min-w-0 flex-col gap-2 lg:sticky lg:top-20 lg:w-[360px] lg:flex-none">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold">
                        {mapMode === "all"
                          ? `Every landing (${shown.length})`
                          : selGame
                            ? `${formatDate(selGame.date)} vs ${selGame.opponent} · ${selGame.champion}`
                            : "No Teleports in these games"}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setMapMode((m) => (m === "all" ? "game" : "all"))
                        }
                        className="rounded-full border border-line-strong px-3 py-1 text-xs font-semibold text-soft hover:text-foreground"
                      >
                        {mapMode === "all"
                          ? "Back to one game"
                          : "Show every landing"}
                      </button>
                    </div>
                    {mapMode === "all" ? (
                      <>
                        <TeleportMap
                          tps={shown}
                          label={`${h}'s Teleport landings, coloured by what followed`}
                        />
                        <label className="flex items-center gap-2 text-xs">
                          <input
                            type="checkbox"
                            checked={onlyAway}
                            onChange={(e) => setOnlyAway(e.target.checked)}
                          />{" "}
                          Only away from top lane
                        </label>
                      </>
                    ) : selGame ? (
                      <>
                        <TeleportMap
                          tps={selTps}
                          numbered
                          active={selTp}
                          onPick={(i) =>
                            setPick({
                              game: selGame.id,
                              tp: selTp === i ? null : i,
                            })
                          }
                          label={`${h}'s Teleports in this game: where each started and landed`}
                        />
                        <p className="m-0 text-xs text-subtle">
                          Dashed line = from where he Teleported (small dot) to
                          where he landed; numbers follow the order in the game.
                        </p>
                      </>
                    ) : null}
                  </div>
                </div>
              </>
            ) : null}
          </Panel>
        </TopShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== Side-lane time ===================== */

function SideLane({ data }: { data: TopLaneSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const S = data.scopes[scope].side;
    const games = data.games.filter(inScope(scope)).filter((g) => g.sideLane);
    const h = data.player.handle;
    const sp = (m: MeanStat, text: string, hi: string, lo: string, w = 1) =>
      meanPoint(
        m,
        (v, l) => `${text}: ${v} of the time (league ${l})`,
        pct,
        (higher) => (higher ? hi : lo),
        w,
      );

    const points: (Point | null)[] = [
      sp(
        S.alone,
        "Alone in a side lane, 14:00–25:00",
        `${h} spends more time alone in a side lane than most top laners`,
        `${h} spends less time alone in a side lane than most top laners`,
        3,
      ),
      sp(
        S.grouped,
        "Grouped with two or more teammates",
        "he groups with his team more than most",
        "he groups with his team less than most",
        3,
      ),
      sp(
        S.sideLane,
        "In a side lane at all",
        "he lives in side lanes",
        "he leaves side lanes more than most",
        2,
      ),
      sp(
        S.enemyHalf,
        "In the enemy half of a side lane",
        "he pushes deep in side lanes",
        "he stays on his own half of side lanes",
        2,
      ),
      sp(
        S.bot,
        "In bot lane",
        "he often swaps to bot lane",
        "he rarely goes to bot lane",
        1,
      ),
    ];
    return { S, games, h, sp, points };
  };
  const { S, games, h, sp, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <TopShell
          stats={[
            meanStat(
              "Alone in a side lane",
              H.S.alone,
              (v) => `${Math.round(v * 100)}%`,
              H.S.provenance,
              "team",
            ),
            meanStat(
              "Grouped with his team",
              H.S.grouped,
              (v) => `${Math.round(v * 100)}%`,
              H.S.provenance,
              "signal",
            ),
            meanStat(
              "In a side lane at all",
              H.S.sideLane,
              (v) => `${Math.round(v * 100)}%`,
              H.S.provenance,
            ),
          ]}
          hero={heroRead(
            H.points,
            `${h} splits his time like a typical top laner after 14:00: side lane, alone and grouped time are all close to the league.`,
            H.S.games,
            H.S.provenance,
          )}
          data={data}
          read="side-lane"
          scope={scope}
          onScope={setScope}
          games={S.games}
          description={`Where he is after laning, from 14:00 to 25:00: alone in a side lane, grouped with two or more teammates, or deep in the enemy half. ${H.S.games} games.`}
          note={
            <>
              Derived from his positions (A21): a teammate is "with him" within
              2,500 units. It shows where he stands, not why: league-wide, being
              alone in a side lane more often does <strong>not</strong> go with
              more towers taken near him, so don't read it as split-push
              success.
            </>
          }
        >
          <Conclusions
            games={S.games}
            points={points}
            typical={`${h} splits his time like a typical top laner after 14:00: side lane, alone and grouped time are all close to the league.`}
          />

          <Panel className="gap-4">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Where he spends 14:00–25:00{" "}
                  <SourceTag provenance={S.provenance} />
                </span>
              }
              aside="Share of his alive time outside base, average per game"
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
              <MeanTile
                label="Alone in a side lane"
                stat={S.alone}
                format={pct}
              />
              <MeanTile
                label="Grouped with 2+ teammates"
                stat={S.grouped}
                format={pct}
              />
              <MeanTile
                label="In a side lane at all"
                stat={S.sideLane}
                format={pct}
              />
              <MeanTile
                label="Enemy half of a side lane"
                stat={S.enemyHalf}
                format={pct}
              />
              <MeanTile label="In top lane" stat={S.top} format={pct} />
              <MeanTile label="In bot lane" stat={S.bot} format={pct} />
            </div>
          </Panel>

          <Panel className="gap-3">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Side-lane towers near him{" "}
                  <SourceTag provenance={S.checkProvenance} />
                </span>
              }
              aside="Per game, 14:00–25:00"
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
              <MeanTile
                label="Enemy top/bot structures his team took with him within 3,000 units"
                stat={S.structuresNear}
              />
            </div>
            <p className="m-0 text-xs text-subtle">
              Tower takes are GRID events. League-wide, top laners present for
              more tower takes are the ones who group, not the ones alone in a
              side lane (docs/top-analyzer.md).
            </p>
          </Panel>

          <Panel className="gap-3">
            <SectionHeader
              title="Game by game"
              aside={`${games.length} games · latest first`}
            />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Side lane</TableHead>
                  <TableHead className="text-right">Alone</TableHead>
                  <TableHead className="text-right">Grouped</TableHead>
                  <TableHead className="text-right">Enemy half</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => (
                    <TableRow key={g.id}>
                      <GameCells g={g} />
                      <TableCell className="tabular text-right">
                        {pct(g.sideLane!.sideLane)}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {pct(g.sideLane!.alone)}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {pct(g.sideLane!.grouped)}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {pct(g.sideLane!.enemyHalf)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </TopShell>
      </Page>
    </AssumptionsProvider>
  );
}
