import { Info } from "lucide-react";
import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, readFrom, shareCard } from "@/components/PlayerHero";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { source } from "@/data/source";
import type { MidPriorityGame, MidPriorityScope, MidPrioritySummary, Recommendation, ShareStat } from "@/data/types";
import { useData } from "@/data/useData";
import { MIN_N, formatDate } from "@/lib/stats";
import { cn } from "@/lib/utils";
import type { Conclusion } from "./roamConclusions";
import { HabitPanel } from "./HabitPanel";
import { MeanTile, NotableBadge } from "./Stats";
import { OwnPick } from "@/features/bot/BotShared";

export function MidPriorityPage() {
  const { teamId = "", playerId = "" } = useParams();
  const state = useData(() => source.getMidPriority(teamId, playerId), [teamId, playerId]);
  return <Loaded state={state}>{(data) => <MidPriority data={data} />}</Loaded>;
}

const STRENGTH = {
  clear: { label: "Clear", cls: "bg-good/15 text-good" },
  lead: { label: "Small sample", cls: "bg-ward/15 text-ward" },
  plain: null,
} as const;

const p = (r: ShareStat) => (r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—");
const lg = (x: number | null) => (x === null ? "—" : `${Math.round(x * 100)}%`);
const units = (v: number) => `${v >= 0 ? "+" : ""}${Math.round(v).toLocaleString("en-US")}`;
/** A typical mage's attack range (Ahri, Syndra: 550 units): a yardstick for lane distances readers can picture. */
const MAGE_RANGE = 550;
/** A distance in units as a share of a mage's attack range: "about half a mage's attack range". */
function reach(v: number): string {
  const r = Math.abs(v) / MAGE_RANGE;
  if (r < 0.15) return "a step or two";
  if (r < 0.375) return "about a quarter of a mage's attack range";
  if (r < 0.625) return "about half a mage's attack range";
  if (r < 0.875) return "about three quarters of a mage's attack range";
  if (r < 1.25) return "about one mage's attack range";
  return `about ${Math.round(r * 2) / 2} mage attack ranges`;
}
/** Headline word for the lane position: only "forward" / "pushed back" when the gap is clear. */
function laneWord(f: MidPriorityScope["forward"]): string {
  if (f.value === null) return "—";
  if (!f.notable) return "Even";
  return f.direction === "higher" ? "Forward" : "Pushed back";
}
const IN_TEXT: Record<string, string> = { drake: "drakes", grubs: "void grubs", herald: "the Rift Herald", scuttle: "scuttle" };

/** Plain conclusions, same rules as the other Fog Reads: "clearly" only when the league (or 50%) is outside the 95% interval. */
function conclusions(handle: string, s: MidPriorityScope): { points: Conclusion[]; takeaway: string } {
  const points: (Conclusion & { headline?: string })[] = [];
  const f = s.forward;
  if (f.value !== null) {
    const far = `${Math.abs(Math.round(f.value)).toLocaleString("en-US")} units`;
    points.push(
      f.notable
        ? {
            text: `From 1:30 to 8:00 he stands ${far} (${reach(f.value)}) ${f.direction === "higher" ? "further up the lane than" : "further back than"} his lane opponent on average, clearly not even.`,
            strength: "clear",
            headline: f.direction === "higher" ? `${handle} plays forward in lane and usually has priority` : `${handle} gives up lane space to his opponent`,
          }
        : { text: `From 1:30 to 8:00 he stands about level with his lane opponent: ${far} ${f.value >= 0 ? "ahead" : "behind"} on average, ${reach(f.value)}.`, strength: "plain" },
    );
  }
  const a = s.aheadShare;
  if (a.value !== null) {
    points.push({ text: `He's the further-forward mid in ${Math.round(a.value)}% of moments (league ${a.league === null ? "—" : Math.round(a.league)}%).`, strength: a.notable ? "clear" : "plain" });
  }
  const rw = s.racesWon;
  if (rw.n) {
    points.push(
      rw.notable
        ? {
            text: `He's the first of the two mids to drakes, void grubs and the Rift Herald in ${p(rw)} of races (${rw.k}/${rw.n}), clearly ${rw.direction === "higher" ? "ahead of" : "behind"} an even 50%.`,
            strength: "clear",
            headline: rw.direction === "higher" ? "usually beats the enemy mid to early objectives" : "usually gets to early objectives after the enemy mid",
          }
        : { text: `He's the first of the two mids to drakes, void grubs and the Rift Herald in ${p(rw)} of races (${rw.k}/${rw.n}): an even split.`, strength: rw.n < MIN_N ? "lead" : "plain" },
    );
  }
  for (const b of s.byObjective) {
    const c = b.came;
    if (c.notable && c.n >= MIN_N) {
      points.push({
        text: `He comes to ${IN_TEXT[b.objective]} ${p(c)} of the time (${c.k}/${c.n}) vs ${lg(c.league)} for most mids, clearly ${c.direction === "higher" ? "more" : "less"}.`,
        strength: "clear",
        headline: c.direction === "higher" ? `he shows up at ${IN_TEXT[b.objective]} more than most mids` : `he rarely comes to ${IN_TEXT[b.objective]}`,
      });
    }
    const r = b.racesWon;
    if (r.notable && r.n >= MIN_N && b.objective !== "scuttle") {
      points.push({
        text: `${b.label}: first of the two mids in ${p(r)} of races (${r.k}/${r.n}), clearly ${r.direction === "higher" ? "ahead" : "behind"}.`,
        strength: "clear",
      });
    }
  }
  const g = s.goldDiff10;
  if (g.value !== null && g.notable) {
    points.push({ text: `Gold vs his lane opponent at 10:00: ${units(g.value)} on average, clearly ${g.direction === "higher" ? "ahead" : "behind"}.`, strength: "clear" });
  }
  const lead = points.filter((x) => x.headline);
  const takeaway = lead.length
    ? `${lead
        .slice(0, 2)
        .map((x, i) => (i === 0 ? x.headline! : x.headline!.replace(/^he /, "")))
        .join(", and ")}.`.replace(/^./, (c) => c.toUpperCase())
    : `${handle} plays lane priority like a typical mid: neither his lane position nor who gets to objectives first stands out from the league.`;
  return { points: points.map(({ text, strength }) => ({ text, strength })), takeaway };
}

function RateTile({ label, r, tag, baseline }: { label: string; r: ShareStat; tag: React.ReactNode; baseline?: string }) {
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
        {r.k} of {r.n} · {baseline ?? `league ${lg(r.league)}`}
      </span>
    </div>
  );
}

function ShareCell({ r, baseline }: { r: ShareStat; baseline?: string }) {
  return (
    <TableCell className="tabular text-right">
      <span className={cn("inline-flex items-center gap-1 font-semibold", r.n < MIN_N && "text-subtle")}>
        {p(r)}
        {r.notable ? <span className={r.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{r.direction === "higher" ? "▲" : "▼"}</span> : null}
      </span>
      <span className="block text-[11px] text-subtle">
        {r.k}/{r.n} · {baseline ?? `lg ${lg(r.league)}`}
      </span>
    </TableCell>
  );
}

function RecommendationCard({ r }: { r: Recommendation }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border border-line bg-background p-4">
      <span className="flex items-center justify-between gap-2">
        <span className="font-heading text-[15px] font-semibold">{r.title}</span>
        <span className="flex items-center gap-1.5">
          <span
            className={cn(
              "rounded-[5px] px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.06em] uppercase",
              r.strength === "strong" ? "bg-good/15 text-good" : "bg-ward/15 text-ward",
            )}
          >
            {r.strength}
          </span>
          <SourceTag provenance={{ source: r.source, assumptions: r.assumptions }} />
        </span>
      </span>
      <span className="text-[14px]">{r.advice}</span>
      <span className="text-xs text-subtle">{r.evidence}</span>
    </div>
  );
}

const OBJ_SHORT: Record<string, string> = { scuttle: "S", drake: "D", grubs: "G", herald: "H" };

/** One objective in the game list: who got there first (colour) and who took it (outline). */
function ObjectiveChip({ o }: { o: MidPriorityGame["objectives"][number] }) {
  const first = o.first === "us" || o.first === "only us" ? "him" : o.first === "them" || o.first === "only them" ? "enemy mid" : "neither mid";
  const cls = first === "him" ? "bg-signal/20 text-signal" : first === "enemy mid" ? "bg-side-blue/20 text-side-blue-text" : "bg-raised text-subtle";
  const taken = o.takenBy === "us" ? "his team took it" : o.takenBy === "them" ? "enemy took it" : "not taken";
  return (
    <span
      title={`${o.objective}: first there: ${first}; ${taken}`}
      aria-label={`${o.objective}: first there: ${first}; ${taken}`}
      className={cn("inline-flex size-6 items-center justify-center rounded-md text-[11px] font-bold", cls, o.takenBy === "us" && "ring-1 ring-good")}
    >
      {OBJ_SHORT[o.objective]}
    </span>
  );
}

function MidPriority({ data }: { data: MidPrioritySummary }) {
  const [params, setParams] = useSearchParams();
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const s = data.scopes[scope];
  const { player } = data;
  const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
  const { points, takeaway } = conclusions(player.handle, s);
  const pv = s.provenance;
  // The hero stays on all games whatever the side filter says.
  const A = data.scopes.all;
  const hc = conclusions(player.handle, A);

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <PlayerHero
          teamId={player.teamId}
          playerId={player.id}
          handle={player.handle}
          teamName={player.teamName}
          role="mid"
          imageUrl={player.imageUrl}
          title="Lane priority"
          current="mid-priority"
          description={
            <>
              Does he push his lane opponent back or give up ground, and which of the two mids gets to drakes, void grubs, the Rift Herald and scuttle first. {A.games}{" "}
              games. {data.scopeNote}
            </>
          }
          stats={[
            {
              big: laneWord(A.forward),
              label: "Lane position vs his opponent",
              sub:
                A.forward.value === null
                  ? undefined
                  : `${Math.abs(Math.round(A.forward.value)).toLocaleString("en-US")} units ${A.forward.value >= 0 ? "further up" : "further back"} on average (${reach(A.forward.value)}), 1:30–8:00`,
              tone: "team",
              provenance: A.provenance.forward,
            },
            {
              big: A.aheadShare.value === null ? "—" : `${Math.round(A.aheadShare.value)}%`,
              label: "Time as the forward mid",
              sub: A.aheadShare.league === null ? undefined : `league ${Math.round(A.aheadShare.league)}%`,
              tone: "signal",
              provenance: A.provenance.forward,
            },
            shareCard("Races to objectives won", A.racesWon, A.provenance.races, "plain", "an even split 50%"),
          ]}
          read={readFrom(hc.takeaway, hc.points, A.provenance.forward)}
        />

        <div role="note" className="flex items-start gap-3 rounded-xl border border-dashed border-line-hover bg-surface px-4 py-3">
          <Info className="mt-0.5 size-5 shrink-0 text-subtle" aria-hidden />
          <span className="text-[13px] text-soft">
            Gold, objective spawns and takes are recorded by GRID. Lane position and who got to an objective first are worked out from positions (known about every 2
            seconds). There's no minion wave data, so "priority" here means where the mids stand and who moves first, not who has the wave pushed.
          </span>
        </div>

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={s.games}>
          <PinnedCrumb teamId={player.teamId} handle={player.handle} title="Lane priority" />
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
          <p className="m-0 text-[11px] text-faint">
            "Clear" = the gap is too big to be luck: with this many games, his real value is almost certainly above (or below) the league's. For races between the two
            mids and for lane position, the comparison is an even lane. "Small sample" = fewer than 8 cases, too few to tell.
          </p>
        </div>

        {data.recommendations.length ? (
          <Panel className="gap-3">
            <SectionHeader title="How to play against him" aside="From his mid scouting profile · strong = 30+ games and a clear effect" />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(320px,1fr))] gap-3">
              {data.recommendations.map((r) => (
                <RecommendationCard key={r.title} r={r} />
              ))}
            </div>
          </Panel>
        ) : null}

        <Panel className="gap-4">
          <SectionHeader
            title={
              <span className="flex items-center gap-2">
                Lane position, 1:30–8:00 <SourceTag provenance={pv.forward} />
              </span>
            }
            aside="Per game · 95% interval · league = every other laned mid"
          />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <MeanTile label="Units further forward than his opponent" stat={s.forward} format={units} />
            <MeanTile label="% of the time he's the further-forward mid" stat={s.aheadShare} format={(v) => `${Math.round(v)}%`} />
            <MeanTile label="Gold vs lane opponent at 10:00" stat={s.goldDiff10} format={units} />
          </div>
          <p className="m-0 text-xs text-subtle">
            Forward = distance along the mid lane toward the enemy base, compared with his lane opponent at the same moment (a minion wave is about 700 units long).
            Across all games, standing further forward goes with being ahead in gold at 10:00. <SourceTag provenance={pv.gold} /> Gold is a GRID event.
          </p>
        </Panel>

        <div className="flex flex-wrap items-start gap-4">
          <Panel className="min-w-0 flex-[2_1_560px] gap-3">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  Getting to objectives <SourceTag provenance={pv.races} />
                </span>
              }
              aside="▲▼ clearly above / below the league (or an even 50%)"
            />
            <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
              <RateTile label="Early objectives he came to" r={s.came} tag={<SourceTag provenance={pv.races} />} />
              <RateTile label="First of the two mids" r={s.racesWon} tag={<SourceTag provenance={pv.races} />} baseline="even = 50%" />
            </div>
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Objective</TableHead>
                    <TableHead className="text-right">He came</TableHead>
                    <TableHead className="text-right">First of the two mids</TableHead>
                    <TableHead className="text-right">Taken when he was first</TableHead>
                    <TableHead className="text-right">Taken when enemy mid first</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {s.byObjective.map((b) => (
                    <TableRow key={b.objective}>
                      <TableCell className="font-semibold">{b.label}</TableCell>
                      <ShareCell r={b.came} />
                      <ShareCell r={b.racesWon} baseline="even 50%" />
                      <ShareCell r={b.takenWhenFirst} />
                      <ShareCell r={b.takenWhenSecond} />
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <p className="m-0 text-xs text-subtle">
              "Came" = he got within 2,500 units of it between 60 s before it spawned and when it died. "First of the two mids" counts spawns where at least one mid
              came. Early objectives = the first drake, void grubs and Rift Herald. <SourceTag provenance={pv.taken} /> Takes are GRID events and a team result.
            </p>
          </Panel>
          {data.habits.length ? <HabitPanel handle={player.handle} role="mid" habits={data.habits} className="min-w-0 flex-[1_1_440px] gap-4" /> : null}
        </div>

        <Panel className="gap-3">
          <SectionHeader title="Game by game" aside={`${games.length} games · latest first`} />
          <span className="flex flex-wrap items-center gap-3 text-[11px] text-subtle">
            <span className="flex items-center gap-1.5">
              <span className="inline-block size-3 rounded bg-signal/40" /> he was the first mid there
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block size-3 rounded bg-side-blue/40" /> the enemy mid was first
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block size-3 rounded bg-raised" /> neither mid came
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block size-3 rounded ring-1 ring-good" /> his team took it
            </span>
            <span>S scuttle · D drake · G grubs · H Herald</span>
          </span>
          <ScrollBox maxHeight={520} label="games">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Opponent</TableHead>
                  <TableHead>
                    <span className="text-signal">{player.handle}</span> vs enemy mid
                  </TableHead>
                  <TableHead className="text-right">Forward</TableHead>
                  <TableHead className="text-right">Ahead</TableHead>
                  <TableHead className="text-right">Gold @10</TableHead>
                  <TableHead>Objectives</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {games.map((g) => (
                  <TableRow key={g.id}>
                    <TableCell className="tabular whitespace-nowrap">
                      {formatDate(g.date)}
                      <span className={cn("ml-2 text-[11px] font-semibold", g.result === "win" ? "text-good" : "text-subtle")}>{g.result === "win" ? "W" : "L"}</span>
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      {g.opponent} <span className="text-[11px] text-subtle">{g.side}</span>
                    </TableCell>
                    <TableCell>
                      <span className="flex items-center gap-1.5 whitespace-nowrap">
                        <OwnPick>
                          <ChampionIcon name={g.champion} className="size-6" /> {g.champion}
                        </OwnPick>
                        <span className="text-subtle">vs</span>
                        {g.opponentChampion ? <ChampionIcon name={g.opponentChampion} className="size-6" /> : null} {g.opponentChampion ?? "—"}
                      </span>
                    </TableCell>
                    <TableCell className={cn("tabular text-right", g.forward !== null && g.forward > 0 ? "text-signal" : "text-side-blue-text")}>
                      {g.forward === null ? "—" : units(g.forward)}
                    </TableCell>
                    <TableCell className="tabular text-right">{g.aheadShare === null ? "—" : `${Math.round(g.aheadShare * 100)}%`}</TableCell>
                    <TableCell className="tabular text-right">{g.goldDiff10 === null ? "—" : units(g.goldDiff10)}</TableCell>
                    <TableCell>
                      <span className="flex gap-1">
                        {g.objectives.map((o) => (
                          <ObjectiveChip key={`${o.objective}-${o.spawnT}`} o={o} />
                        ))}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </ScrollBox>
        </Panel>
      </Page>
    </AssumptionsProvider>
  );
}
