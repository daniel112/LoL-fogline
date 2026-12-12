import { Loaded, Page } from "@/components/AppShell";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { BotBackBlock, BotGame, BotLaneSummary, BotRate, SideScope } from "@/data/types";
import { formatDate } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { HabitPanel } from "@/features/mid/HabitPanel";
import { MeanTile, ShareBars } from "@/features/mid/Stats";
import {
  BotShell,
  Conclusions,
  MeanCell,
  RateCell,
  RateTile,
  LaneMatchupSection,
  type MatchupMetric,
  OwnPick,
  ResultMark,
  TimeTile,
  clock,
  meanPoint,
  pctOf,
  ratePoint,
  signed,
  useBotLane,
  useScope,
  type Point,
  heroRead,
  meanStat,
  rateStat,
} from "./BotShared";

export function BotLanePage() {
  const state = useBotLane();
  return <Loaded state={state}>{(data) => <LaneMatchup data={data} />}</Loaded>;
}
export function BotFirstBackPage() {
  const state = useBotLane();
  return <Loaded state={state}>{(data) => <FirstBack data={data} />}</Loaded>;
}
export function BotDragonsPage() {
  const state = useBotLane();
  return <Loaded state={state}>{(data) => <Dragons data={data} />}</Loaded>;
}

function Duo({ champ, support }: { champ: string | null; support: string | null }) {
  return (
    <span className="flex items-center gap-1">
      {champ ? <ChampionIcon name={champ} className="size-6" /> : null}
      {support ? <ChampionIcon name={support} className="size-6" /> : null}
    </span>
  );
}

function GameCells({ g }: { g: BotGame }) {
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
        <span className="flex items-center gap-1.5 whitespace-nowrap" title={`${g.champion} + ${g.supportChampion ?? "?"} vs ${g.oppChampion ?? "?"} + ${g.oppSupportChampion ?? "?"}`}>
          <OwnPick>
            <Duo champ={g.champion} support={g.supportChampion} />
          </OwnPick>
          <span className="text-subtle">vs</span>
          <Duo champ={g.oppChampion} support={g.oppSupportChampion} />
        </span>
      </TableCell>
    </>
  );
}

function GameTableHead({ h, children }: { h: string; children: React.ReactNode }) {
  return (
    <TableHeader>
      <TableRow>
        <TableHead>Date</TableHead>
        <TableHead>Opponent</TableHead>
        <TableHead>
          <span className="text-signal">{h} + support</span> vs enemy duo
        </TableHead>
        {children}
      </TableRow>
    </TableHeader>
  );
}

const tone = (v: number | null | undefined) => (v === null || v === undefined || v === 0 ? "" : v > 0 ? "text-signal" : "text-side-blue-text");

/* ===================== Lane Matchup ===================== */

/** Which enemy bot laners give him a hard lane? (shared with the top page.) */
const BOT_METRICS: MatchupMetric[] = [
  { key: "level2Won", label: "Level 2 won", phrase: "level-2 races won", kind: "rate" },
  { key: "goldDiff6", label: "Gold @6", phrase: "gold at 6:00", kind: "mean", signed: true, digits: 0 },
  { key: "csDiffCheckpoint", label: "CS ~6:30", phrase: "CS at ~6:30", kind: "mean", signed: true, digits: 1 },
];

function LaneMatchup({ data }: { data: BotLaneSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const s = data.scopes[scope];
    const L = s.lane;
    const at3 = L.at.find((a) => a.minute === 3)!;
    const at6 = L.at.find((a) => a.minute === 6)!;
    const games = (scope === "all" ? data.games : data.games.filter((g) => g.side === scope)).filter((g) => g.laned);
    const h = data.player.handle;

    const points: (Point | null)[] = [
      ratePoint(L.level2.won, (p) => `${h} and his support hit level 2 first in ${p} of lanes where one duo got there first`, (hi) => (hi ? `${h} and his support usually win the level-2 race` : `${h} and his support usually lose the level-2 race`), 3),
      meanPoint(at6.botGoldDiff, (v) => `Gold vs the enemy bot laner at 6:00: ${v} on average`, (v) => signed(v), (hi) => (hi ? "he's usually ahead in gold by 6:00" : "he usually falls behind in gold by 6:00"), 3),
      meanPoint(at3.botGoldDiff, (v) => `Gold vs the enemy bot laner at 3:00: ${v} on average`, (v) => signed(v), (hi) => (hi ? "he's ahead in gold by 3:00" : "he's behind in gold by 3:00"), 2),
      ratePoint(L.csLead3.ahead, (p) => `5+ CS ahead at 3:00 in ${p} of lanes`, (hi) => (hi ? "he often gets an early CS lead" : "he rarely gets an early CS lead"), 1),
      ratePoint(L.csLead3.behind, (p) => `5+ CS behind at 3:00 in ${p} of lanes`, (hi) => (hi ? "he often falls behind in CS early" : "he rarely falls behind in CS early"), 1),
      meanPoint(L.checkpoint.csDiff, (v) => `Exact CS vs his lane opponent at the ~6:30 checkpoint: ${v}`, (v) => signed(v, 1), (hi) => (hi ? "he's ahead in CS at ~6:30" : "he's behind in CS at ~6:30"), 2),
      ratePoint(L.early.firstBotKill, (p) => `${h} and his support get the first bot-lane kill (before 6:00) in ${p} of lanes that had one`, (hi) => (hi ? `${h} and his support usually draw first blood in lane` : "the enemy duo usually draws first blood in lane"), 2),
      meanPoint(L.early.plates14, (v, l) => `Bot plates ${h} and his support take by 14:00: ${v} a game (league ${l})`, (v) => v.toFixed(1), (hi) => (hi ? `${h} and his support take more bot plates than most` : `${h} and his support take few bot plates`), 1),
      meanPoint(L.early.oppPlates14, (v, l) => `Bot plates the enemy duo takes by 14:00: ${v} a game (league ${l})`, (v) => v.toFixed(1), (hi) => (hi ? `${h} and his support give up bot plates` : `${h} and his support rarely give up bot plates`), 1),
      meanPoint(L.forward.share, (v, l) => `Share of his lane time spent in the forward half of bot lane: ${v} (league ${l})`, (v) => `${Math.round(v * 100)}%`, (hi) => (hi ? "he plays forward in lane" : "he plays back in lane"), 1),
    ];
    return { s, L, at3, at6, games, h, points };
  };
  const { s, L, at3, at6, games, h, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <BotShell
          stats={[
            rateStat("Level-2 races won", H.L.level2.won, H.L.level2.provenance, "team"),
            meanStat("Gold vs his opponent at 6:00", H.at6.botGoldDiff, (v) => signed(v), H.at6.provenance, "signal", "vs the enemy bot laner"),
            meanStat("CS vs his opponent at ~6:30", H.L.checkpoint.csDiff, (v) => signed(v, 1), H.L.checkpoint.provenance, "plain", "vs the enemy bot laner"),
          ]}
          hero={heroRead(H.points, `${h}'s lane looks like a typical bot lane: nothing about the level-2 race, gold, CS or plates stands out from an even lane.`, H.L.games, H.at6.provenance)}
          data={data}
          read="lane"
          scope={scope}
          onScope={setScope}
          games={L.games}
          description={`How his bot lane goes in the first six minutes: who hits level 2 first, gold, levels and CS at 3:00 and 6:00, early kills and plates, and how it changes by matchup. ${H.L.games} laned games.`}
          note={
            <>
              Levels, gold, kills and plates are GRID events, compared with the enemy bot laner (or duo) in the same game. CS at 3:00 is estimated from gold (A16) and only shown as
              ahead / even / behind; exact CS comes from GRID's checkpoint around 6:30. Lane swaps are left out (A15). {data.notMeasured.join(" ")}
            </>
          }
        >
          <Conclusions games={L.games} points={points} typical={`${h}'s lane looks like a typical bot lane: nothing about the level-2 race, gold, CS or plates stands out from an even lane.`} />

          <Panel className="gap-4">
            <SectionHeader title={<span className="flex items-center gap-2">The level-2 race <SourceTag provenance={L.level2.provenance} /></span>} aside="First level-up to 2 in each duo" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
              <RateTile label={`${h} and his support hit level 2 first`} r={L.level2.won} extra={`${L.level2.won.k} of ${L.level2.won.n} races`} />
              <TimeTile label={`${h} and his support's level 2 (median)`} t={L.level2.time} />
              <MeanTile label="Seconds ahead of the enemy duo" stat={L.level2.leadSeconds} format={(v) => signed(v, 1)} />
              <RateTile label="Both duos at the same time (±1 s)" r={L.level2.sameTime} />
            </div>
          </Panel>

          <div className="flex flex-wrap items-start gap-4">
            <Panel className="min-w-0 flex-[2_1_520px] gap-3">
              <SectionHeader title={<span className="flex items-center gap-2">Gold and levels vs the enemy duo <SourceTag provenance={at6.provenance} /></span>} aside="Average per game · 95% range · ▲▼ clearly ahead / behind" />
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Difference</TableHead>
                    <TableHead className="text-right">at 3:00</TableHead>
                    <TableHead className="text-right">at 6:00</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow>
                    <TableCell className="font-medium">His gold vs the enemy bot laner</TableCell>
                    <MeanCell m={at3.botGoldDiff} fmt={(v) => signed(v)} />
                    <MeanCell m={at6.botGoldDiff} fmt={(v) => signed(v)} />
                  </TableRow>
                  <TableRow>
                    <TableCell className="font-medium">Duo gold vs the enemy duo</TableCell>
                    <MeanCell m={at3.duoGoldDiff} fmt={(v) => signed(v)} />
                    <MeanCell m={at6.duoGoldDiff} fmt={(v) => signed(v)} />
                  </TableRow>
                  <TableRow>
                    <TableCell className="font-medium">His level vs the enemy bot laner</TableCell>
                    <MeanCell m={at3.botLevelDiff} fmt={(v) => signed(v, 2)} />
                    <MeanCell m={at6.botLevelDiff} fmt={(v) => signed(v, 2)} />
                  </TableRow>
                  <TableRow>
                    <TableCell className="font-medium">Support's level vs the enemy support</TableCell>
                    <MeanCell m={at3.supportLevelDiff} fmt={(v) => signed(v, 2)} />
                    <MeanCell m={at6.supportLevelDiff} fmt={(v) => signed(v, 2)} />
                  </TableRow>
                </TableBody>
              </Table>
            </Panel>
            <Panel className="min-w-0 flex-[1_1_320px] gap-3">
              <SectionHeader title={<span className="flex items-center gap-2">CS at 3:00 <SourceTag provenance={L.csLead3.provenance} /></span>} aside="Estimated from gold" />
              <ShareBars
                rows={(["ahead", "even", "behind"] as const).map((k) => ({
                  ...L.csLead3[k],
                  label: k === "ahead" ? `${L.csLead3.bucketSize}+ ahead` : k === "even" ? "Even" : `${L.csLead3.bucketSize}+ behind`,
                }))}
              />
              <p className="m-0 text-xs text-subtle">GRID has no CS count at 3:00, so it's estimated from farm gold (A16) and only shown in these three buckets.</p>
            </Panel>
          </div>

          <Panel className="gap-4">
            <SectionHeader
              title={<span className="flex items-center gap-2">At GRID's ~6:30 checkpoint <SourceTag provenance={L.checkpoint.provenance} /></span>}
              aside={`Exact stats · in ${pctOf(L.checkpoint.coverage)} of his games · typically at ${clock(L.checkpoint.time.median)}`}
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
              <MeanTile label="CS vs lane opponent" stat={L.checkpoint.csDiff} format={(v) => signed(v, 1)} />
              <MeanTile label="Duo XP vs enemy duo" stat={L.checkpoint.duoXpDiff} format={(v) => signed(v)} />
              <MeanTile label="Damage to champions vs opponent" stat={L.checkpoint.botDamageDiff} format={(v) => signed(v)} />
              <MeanTile label="Damage taken vs opponent" stat={L.checkpoint.botDamageTakenDiff} format={(v) => signed(v)} />
              <MeanTile label="Support vision score vs enemy support" stat={L.checkpoint.supportVisionDiff} format={(v) => signed(v, 1)} />
            </div>
          </Panel>

          <Panel className="gap-4">
            <SectionHeader title={<span className="flex items-center gap-2">Early fights and plates <SourceTag provenance={L.early.provenance} /></span>} aside="Per game · bot lane only · league = every laned bot duo" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
              <RateTile label="First bot-lane kill (before 6:00)" r={L.early.firstBotKill} extra={`${L.early.firstBotKill.k} of ${L.early.firstBotKill.n} lanes with one`} />
              <MeanTile label="Duo kills by 3:00" stat={L.early.kills3} />
              <MeanTile label="Duo deaths by 3:00" stat={L.early.deaths3} />
              <MeanTile label="Duo kills by 6:00" stat={L.early.kills6} />
              <MeanTile label="Duo deaths by 6:00" stat={L.early.deaths6} />
              <MeanTile label="Bot plates taken by 14:00" stat={L.early.plates14} format={(v) => v.toFixed(1)} />
              <MeanTile label="Bot plates lost by 14:00" stat={L.early.oppPlates14} format={(v) => v.toFixed(1)} />
            </div>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
              <MeanTile label="His time in the forward half of the lane" stat={L.forward.share} format={(v) => `${Math.round(v * 100)}%`} />
              <MeanTile label="Enemy bot laner's time forward" stat={L.forward.oppShare} format={(v) => `${Math.round(v * 100)}%`} />
            </div>
            <p className="m-0 flex items-center gap-1.5 text-xs text-subtle">
              <SourceTag provenance={L.forward.provenance} /> Forward = share of his 1:30–6:00 positions in bot lane past its midpoint, toward the enemy tower (A15). It's where he stands,
              not where the wave is.
            </p>
          </Panel>

          <LaneMatchupSection h={h} role="bot laner" m={data.matchups} metrics={BOT_METRICS} />

          {data.habits?.length ? <HabitPanel handle={h} role="bot laner" habits={data.habits} /> : null}

          {data.level2Links.rows.length ? (
            <Panel className="gap-3">
              <SectionHeader title="Does winning the level-2 race matter?" aside="Every bot lane in the data, not just his" />
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Afterwards…</TableHead>
                      <TableHead className="text-right">Race winner</TableHead>
                      <TableHead className="text-right">Race loser</TableHead>
                      <TableHead className="text-right">Could be chance?</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.level2Links.rows.map((r) => (
                      <TableRow key={r.outcome}>
                        <TableCell className="font-medium">{r.outcome}</TableCell>
                        <TableCell className="tabular text-right">{pctOf({ k: r.won_race[0], n: r.won_race[1] })}</TableCell>
                        <TableCell className="tabular text-right">{pctOf({ k: r.lost_race[0], n: r.lost_race[1] })}</TableCell>
                        <TableCell className={cn("tabular text-right", r.p !== null && r.p < 0.05 ? "text-good" : "text-subtle")}>
                          {r.p === null ? "—" : r.p < 0.001 ? "no (p < 0.001)" : r.p < 0.05 ? `no (p = ${r.p.toFixed(3)})` : `yes (p = ${r.p.toFixed(2)})`}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              <p className="m-0 text-xs text-subtle">{data.level2Links.note}</p>
            </Panel>
          ) : null}

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} laned games · latest first`} />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">Level 2</TableHead>
                  <TableHead className="text-right">Gold @3</TableHead>
                  <TableHead className="text-right">Gold @6</TableHead>
                  <TableHead className="text-right">CS @3</TableHead>
                  <TableHead className="text-right">CS ~6:30</TableHead>
                  <TableHead className="text-right">K/D by 6</TableHead>
                  <TableHead className="text-right">Plates</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => {
                    const l2 = g.level2?.first;
                    return (
                      <TableRow key={g.id}>
                        <GameCells g={g} />
                        <TableCell className={cn("text-right whitespace-nowrap", l2 === "us" ? "text-signal" : l2 === "them" ? "text-side-blue-text" : "text-subtle")}>
                          {l2 === "us" ? "first" : l2 === "them" ? "second" : l2 === "same time" ? "same time" : "—"}
                          {g.level2?.t ? <span className="block text-[11px] text-subtle">{clock(g.level2.t)}</span> : null}
                        </TableCell>
                        <TableCell className={cn("tabular text-right", tone(g.botGoldDiff3))}>{signed(g.botGoldDiff3)}</TableCell>
                        <TableCell className={cn("tabular text-right", tone(g.botGoldDiff6))}>{signed(g.botGoldDiff6)}</TableCell>
                        <TableCell className={cn("text-right", g.csLead3 === "ahead" ? "text-signal" : g.csLead3 === "behind" ? "text-side-blue-text" : "text-subtle")}>{g.csLead3 ?? "—"}</TableCell>
                        <TableCell className={cn("tabular text-right", g.checkpoint && tone(g.checkpoint.cs - g.checkpoint.oppCs))}>
                          {g.checkpoint ? signed(g.checkpoint.cs - g.checkpoint.oppCs) : "—"}
                        </TableCell>
                        <TableCell className="tabular text-right">{g.kills6 === null ? "—" : `${g.kills6}/${g.deaths6}`}</TableCell>
                        <TableCell className="tabular text-right">{g.plates14 === null ? "—" : `${g.plates14}–${g.oppPlates14}`}</TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </ScrollBox>
            <span className="text-[11px] text-subtle">Gold and CS: him vs the enemy bot laner. K/D: kills and deaths by {h} and his support in bot lane by 6:00. Plates: taken–lost by 14:00.</span>
          </Panel>
        </BotShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== First back ===================== */

function BackPanel({ title, b, who }: { title: string; b: BotBackBlock; who: string }) {
  return (
    <Panel className="min-w-0 flex-[1_1_440px] gap-4">
      <SectionHeader title={<span className="flex items-center gap-2">{title} <SourceTag provenance={b.provenance} /></span>} aside={`${b.games} games`} />
      <div className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3">
        <TimeTile label="First back (median)" t={b.time} timer />
        <MeanTile label="Gold earned by then" stat={b.goldEarned} format={(v) => Math.round(v).toLocaleString("en-US")} />
        <RateTile label="Back after a death" r={b.afterDeath} />
        <RateTile label="Backs with his lane partner" r={b.together} />
        {b.beforeOpponent.n ? <RateTile label={`Backs before the enemy ${who}`} r={b.beforeOpponent} /> : null}
      </div>
      {b.items.length ? (
        <div className="flex flex-col gap-2">
          <span className="flex items-center gap-2 text-xs text-subtle">
            Most common first buys <SourceTag provenance={b.itemsProvenance} />
          </span>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {b.items.map((i) => (
              <li key={i.item} className="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)_72px] items-center gap-3 text-[13px]">
                <span className="truncate">{i.item}</span>
                <span className="h-2 rounded-full bg-raised">
                  <span className="block h-2 rounded-full bg-signal" style={{ width: `${Math.round(i.share * 100)}%` }} />
                </span>
                <span className="tabular text-right">
                  {Math.round(i.share * 100)}% <span className="text-subtle">({i.games})</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Panel>
  );
}

function FirstBack({ data }: { data: BotLaneSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const s = data.scopes[scope];
    const b = s.firstBack;
    const sb = s.supportFirstBack;
    const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
    const h = data.player.handle;
    const lm = b.time.leagueMedian;
    const timing: Point | null =
      b.time.median !== undefined && lm !== undefined && lm !== null && Math.abs(b.time.median - lm) >= 20
        ? { text: `His first back is typically at ${clock(b.time.median)}, vs ${clock(lm)} for most bot laners.`, strength: b.time.n < 8 ? "lead" : "plain" }
        : b.time.median !== undefined
          ? { text: `His first back is typically at ${clock(b.time.median)} (league ${clock(lm)}).`, strength: "plain" }
          : null;
    const points: (Point | null)[] = [
      timing,
      ratePoint(b.beforeOpponent, (p) => `He backs before the enemy bot laner in ${p} of games`, (hi) => (hi ? `${h} usually backs before the enemy bot laner` : `${h} usually backs after the enemy bot laner`), 3),
      ratePoint(b.together, (p) => `He backs together with his support in ${p} of games`, (hi) => (hi ? "the duo usually backs together" : "the duo usually backs separately"), 2),
      ratePoint(b.afterDeath, (p) => `His first back comes after a death in ${p} of games`, (hi) => (hi ? "his first back often follows a death" : "his first back rarely follows a death"), 2),
      meanPoint(b.goldEarned, (v, l) => `Gold earned by his first back: ${v} (league ${l})`, (v) => Math.round(v).toLocaleString("en-US"), (hi) => (hi ? "he backs with more gold than most" : "he backs with less gold than most"), 1),
      ratePoint(sb.afterDeath, (p) => `His support's first back comes after a death in ${p} of games`, (hi) => (hi ? "his support often dies before backing" : "his support rarely dies before backing"), 1),
    ];
    return { s, b, sb, games, h, lm, timing, points };
  };
  const { s, b, sb, games, h, lm, timing, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <BotShell
          stats={[
            { big: clock(H.b.time.median), label: "First back (median)", sub: `league ${clock(H.lm)}`, tone: "team", provenance: H.b.provenance },
            rateStat("Backs before his opponent", H.b.beforeOpponent, H.b.provenance, "signal"),
            rateStat("Backs with his support", H.b.together, H.b.provenance),
          ]}
          hero={heroRead(H.points, `${h}'s first back looks typical: its timing, who he goes with and what came before it don't stand out from the league.`, H.b.games, H.b.provenance)}
          data={data}
          read="first-back"
          scope={scope}
          onScope={setScope}
          games={b.games}
          description="When he and his support first go back to buy, compared with the league and the enemy bot laner, whether they go together or after a death, and what they buy."
          note={
            <>
              Purchases are GRID events. A "first back" is the first item bought after 1:30 (A17): that's when he reached the shop, not when he started recalling, so walking back
              or waiting looks later. "Together" = he and his support both bought within 15 seconds of each other, neither after a death.
            </>
          }
        >
          <Conclusions games={b.games} points={points} typical={`${h}'s first back looks typical: its timing, who he goes with and what came before it don't stand out from the league.`} />
          <div className="flex flex-wrap items-start gap-4">
            <BackPanel title={`${h}'s first back`} b={b} who="bot laner" />
            <BackPanel title="His support's first back" b={sb} who="support" />
          </div>

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead className="text-right">His back</TableHead>
                  <TableHead className="text-right">Enemy bot laner</TableHead>
                  <TableHead>He bought</TableHead>
                  <TableHead className="text-right">Support's back</TableHead>
                  <TableHead>Support bought</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => {
                    const fb = g.firstBack;
                    const sfb = g.supportFirstBack;
                    return (
                      <TableRow key={g.id}>
                        <GameCells g={g} />
                        <TableCell className="tabular text-right whitespace-nowrap">
                          {clock(fb?.t)}
                          {fb?.afterDeath ? <span className="block text-[11px] text-side-red-text">after a death</span> : fb?.together ? <span className="block text-[11px] text-subtle">with support</span> : null}
                        </TableCell>
                        <TableCell className={cn("tabular text-right", fb?.oppT && fb.t < fb.oppT ? "text-signal" : "")}>{clock(fb?.oppT)}</TableCell>
                        <TableCell className="max-w-[260px] text-[12px] text-soft">{fb?.items.join(", ") || "—"}</TableCell>
                        <TableCell className="tabular text-right whitespace-nowrap">
                          {clock(sfb?.t)}
                          {sfb?.afterDeath ? <span className="block text-[11px] text-side-red-text">after a death</span> : null}
                        </TableCell>
                        <TableCell className="max-w-[260px] text-[12px] text-soft">{sfb?.items.join(", ") || "—"}</TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </ScrollBox>
            <span className="text-[11px] text-subtle">Orange enemy time = he backed first.</span>
          </Panel>
        </BotShell>
      </Page>
    </AssumptionsProvider>
  );
}

/* ===================== Dragon-side setups ===================== */

const NTH = { 1: "1st drake", 2: "2nd drake" } as const;

function DrakeChip({ d, h }: { d: BotGame["drakes"][number]; h: string }) {
  const first = d.first === "us" || d.first === "only us" ? "his duo" : d.first === "them" || d.first === "only them" ? "enemy duo" : "neither duo";
  const firstLabel = first === "his duo" ? `${h} and his support` : first === "enemy duo" ? "the enemy duo" : "neither duo";
  const cls = first === "his duo" ? "bg-signal/20 text-signal" : first === "enemy duo" ? "bg-side-blue/20 text-side-blue-text" : "bg-raised text-subtle";
  const taken = d.takenBy === "us" ? "his team took it" : d.takenBy === "them" ? "enemy took it" : "not taken";
  return (
    <span className="flex items-center gap-2 whitespace-nowrap">
      <span
        title={`${NTH[d.drake]} at ${clock(d.spawnT)}: first there: ${firstLabel}; ${taken}`}
        className={cn("inline-flex h-6 items-center rounded-md px-2 text-[11px] font-semibold", cls, d.takenBy === "us" && "ring-1 ring-good")}
      >
        {first === "neither duo" ? "neither" : first === "his duo" ? "first" : "second"}
      </span>
      <span className="tabular text-[11px] text-subtle">{d.botDistance60 === null ? "" : `${(d.botDistance60 / 1000).toFixed(1)}k away at −60 s`}</span>
    </span>
  );
}

function Dragons({ data }: { data: BotLaneSummary }) {
  const [scope, setScope] = useScope();
  const heroOf = (scope: SideScope) => {
    const s = data.scopes[scope];
    const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
    const h = data.player.handle;
    const name = (d: 1 | 2) => (d === 1 ? "the first drake" : "the second drake");
    const points: (Point | null)[] = s.drakes.flatMap((d) => [
      ratePoint(d.duoArrived, (p) => `${h} and his support get to ${name(d.drake)} (both of them, before it dies) in ${p} of games`, (hi) => (hi ? `${h} and his support show up at ${name(d.drake)} more than most` : `${h} and his support rarely come to ${name(d.drake)}`), 3),
      ratePoint(d.racesWon, (p) => `When both duos come to ${name(d.drake)}, ${h} and his support get there first in ${p}`, (hi) => (hi ? `${h} and his support beat the enemy duo to ${name(d.drake)}` : `the enemy duo beats ${h} and his support to ${name(d.drake)}`), 2),
      ratePoint(d.taken, (p) => `His team takes ${name(d.drake)} in ${p} of games`, (hi) => (hi ? `his team usually takes ${name(d.drake)}` : `his team usually gives up ${name(d.drake)}`), 1),
    ]);
    return { s, games, h, name, points };
  };
  const { s, games, h, name, points } = heroOf(scope);
  const H = heroOf("all");

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <BotShell
          stats={H.s.drakes[0]
              ? [
                  rateStat("At the 1st drake", H.s.drakes[0].duoArrived, H.s.drakes[0].provenance, "team"),
                  rateStat("Races to it won", H.s.drakes[0].racesWon, H.s.drakes[0].provenance, "signal"),
                  rateStat("1st drakes taken", H.s.drakes[0].taken, H.s.drakes[0].takenProvenance),
                ]
              : undefined}
          hero={heroRead(H.points, `${h} and his support play the first two drakes like a typical bot lane: when they get there, and how it goes, don't stand out.`, H.s.drakes[0]?.spawns ?? 0, H.s.drakes[0]?.provenance ?? data.matchups.provenance)}
          data={data}
          read="dragons"
          scope={scope}
          onScope={setScope}
          games={s.drakes[0]?.spawns ?? 0}
          description="Where the bot duo is around the first two drakes: do both of them get to the pit, before the enemy duo, are they there for the take, and which team takes it."
          note={
            <>
              Drake spawns and takes are GRID events. "At the pit" is worked out from positions (A18, the same rule as the jungle's objective setup): the bot laner and support are
              both alive and within 1,500 units of the pit, from 90 seconds before it spawns; walking past and leaving again doesn't count. Who took it is a team result.
            </>
          }
        >
          <Conclusions games={s.drakes[0]?.spawns ?? 0} points={points} typical={`${h} and his support play the first two drakes like a typical bot lane: when they get there, and how it goes, don't stand out.`} />

          <Panel className="gap-3">
            <SectionHeader title={<span className="flex items-center gap-2">The first two drakes <SourceTag provenance={s.drakes[0]?.provenance ?? data.matchups.provenance} /></span>} aside="▲▼ clearly above / below the league (or an even 50%)" />
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead />
                    {s.drakes.map((d) => (
                      <TableHead key={d.drake} className="text-right">
                        {NTH[d.drake]} <span className="font-normal text-subtle">({d.spawns} spawns)</span>
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(
                    [
                      ["Duo got there (both, before it died)", "duoArrived"],
                      ["Duo there when it spawned", "inPosition"],
                      ["First of the two duos", "racesWon"],
                      ["Duo there for the take", "duoAtTake"],
                      ["His team took it", "taken"],
                      [`…when ${h} and his support were first`, "takenWhenFirst"],
                      ["…when the enemy duo was first", "takenWhenSecond"],
                    ] as [string, keyof (typeof s.drakes)[number]][]
                  ).map(([label, key]) => (
                    <TableRow key={key}>
                      <TableCell className="font-medium">
                        <span className="flex items-center gap-2">
                          {label}
                          {(key === "taken" || key.startsWith("takenWhen")) && s.drakes[0] ? <SourceTag provenance={s.drakes[0].takenProvenance} /> : null}
                        </span>
                      </TableCell>
                      {s.drakes.map((d) => (
                        <RateCell key={d.drake} r={d[key] as BotRate} />
                      ))}
                    </TableRow>
                  ))}
                  <TableRow>
                    <TableCell className="font-medium">His distance from the pit 60 s before (median)</TableCell>
                    {s.drakes.map((d) => (
                      <TableCell key={d.drake} className="tabular text-right">
                        {d.botDistance60.median === undefined ? "—" : Math.round(d.botDistance60.median).toLocaleString("en-US")}
                        <span className="block text-[11px] text-subtle">lg {d.botDistance60.leagueMedian ? Math.round(d.botDistance60.leagueMedian).toLocaleString("en-US") : "—"}</span>
                      </TableCell>
                    ))}
                  </TableRow>
                  <TableRow>
                    <TableCell className="font-medium">…when it spawned (median)</TableCell>
                    {s.drakes.map((d) => (
                      <TableCell key={d.drake} className="tabular text-right">
                        {d.botDistanceAtSpawn.median === undefined ? "—" : Math.round(d.botDistanceAtSpawn.median).toLocaleString("en-US")}
                        <span className="block text-[11px] text-subtle">lg {d.botDistanceAtSpawn.leagueMedian ? Math.round(d.botDistanceAtSpawn.leagueMedian).toLocaleString("en-US") : "—"}</span>
                      </TableCell>
                    ))}
                  </TableRow>
                </TableBody>
              </Table>
            </div>
            <p className="m-0 text-xs text-subtle">
              "First of the two duos" only counts drakes at least one duo came to; the comparison is an even 50%. Distances are in map units (the map is about 15,000 across; bot lane
              to the drake pit is roughly 3,000–4,000).
            </p>
          </Panel>

          <Panel className="gap-3">
            <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
            <span className="flex flex-wrap items-center gap-3 text-[11px] text-subtle">
              <span className="flex items-center gap-1.5">
                <span className="inline-block size-3 rounded bg-signal/40" /> {h} and his support were first at the pit
              </span>
              <span className="flex items-center gap-1.5">
                <span className="inline-block size-3 rounded bg-side-blue/40" /> the enemy duo was first
              </span>
              <span className="flex items-center gap-1.5">
                <span className="inline-block size-3 rounded ring-1 ring-good" /> his team took it
              </span>
            </span>
            <ScrollBox maxHeight={520} label="games">
              <Table>
                <GameTableHead h={h}>
                  <TableHead>1st drake</TableHead>
                  <TableHead>2nd drake</TableHead>
                </GameTableHead>
                <TableBody>
                  {games.map((g) => (
                    <TableRow key={g.id}>
                      <GameCells g={g} />
                      {[1, 2].map((n) => {
                        const d = g.drakes.find((x) => x.drake === n);
                        return <TableCell key={n}>{d ? <DrakeChip d={d} h={h} /> : <span className="text-subtle">—</span>}</TableCell>;
                      })}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </ScrollBox>
          </Panel>
        </BotShell>
      </Page>
    </AssumptionsProvider>
  );
}
