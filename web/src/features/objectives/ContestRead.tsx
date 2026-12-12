import { Panel, SectionHeader } from "@/components/Panel";
import { SourceTag } from "@/components/SourceTag";
import type { ContestRead, MeanStat } from "@/data/types";
import { cn } from "@/lib/utils";

/** "Contest or trade?": a coach-facing call on objectives (web_objectives._contest, A25). */

const pct = (r: { k: number; n: number }) => (r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—");

const VERDICT = {
  trade: { label: "Trade", cls: "bg-signal/15 text-signal" },
  "lean trade": { label: "Lean trade", cls: "bg-signal/10 text-signal" },
  contest: { label: "Contest", cls: "bg-good/15 text-good" },
  "lean contest": { label: "Lean contest", cls: "bg-good/10 text-good" },
  neutral: { label: "No lean", cls: "bg-line text-soft" },
} as const;

function headline(c: ContestRead, team: string) {
  const T = c.leagueTakeBy;
  switch (c.verdict) {
    case "trade":
      return {
        head: `Don't contest even fights at objectives: trade across the map.`,
        why: `${team} brings more players to the pit than other teams, in wins and in losses. When both teams are there, the side with fewer players takes it only ${pct(T.fewer)} of the time.`,
      };
    case "contest":
      return {
        head: `Contest their objectives: they often arrive short-handed.`,
        why: `${team} has fewer players at the pit than other teams in the same situation (wins vs wins, losses vs losses). With more players there, teams take it ${pct(T.more)} of the time: group first, then fight at the pit.`,
      };
    case "lean contest":
      return {
        head: `Their numbers at objectives are normal, but their vision there is light: set up early and contest.`,
        why: `${team} places fewer Control Wards around objectives than other teams. At even numbers, the team with more Control Wards at the pit takes it ${pct(T.evenMoreWards)} of the time (vs ${pct(T.even)} overall).`,
      };
    case "lean trade":
      return {
        head: `Their numbers at objectives are normal, but they ward them heavily: sweep before contesting, or trade.`,
        why: `${team} places more Control Wards around objectives than other teams. At even numbers, the team with more Control Wards at the pit takes it ${pct(T.evenMoreWards)} of the time.`,
      };
    default:
      return {
        head: `No habit to play around: decide on the game state.`,
        why: `${team}'s numbers and vision at objectives are like other teams'. Numbers decide these fights (more players at the pit: ${pct(T.more)}, even: ${pct(T.even)}, fewer: ${pct(T.fewer)}), so contest when you have them.`,
      };
  }
}

/** "1.0 more" / "0.8 fewer": a numbers edge in words, one decimal. */
const edgeWords = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : Math.abs(v) < 0.05 ? "even" : `${Math.abs(v).toFixed(1)} ${v > 0 ? "more" : "fewer"}`;
const oneDp = (v: number | null | undefined) => (v === null || v === undefined ? "—" : v.toFixed(1));

/** One plain-language tile: what it measures, his team's value in words, other teams' value, and whether it clearly differs. */
function Tile({ title, s, fmt, unit, compare }: { title: string; s: MeanStat; fmt: (v: number | null | undefined) => string; unit: string; compare: string }) {
  const tone = !s.notable ? "" : s.direction === "higher" ? "text-signal" : "text-side-blue-text";
  const range = s.ci ? `Likely range for this team: ${fmt(s.ci[0])} to ${fmt(s.ci[1])} (95%), from ${s.n} games.` : `${s.n} games.`;
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5" title={range}>
      <span className="text-xs text-subtle">{title}</span>
      <span className="flex flex-col">
        <span className={cn("tabular font-heading text-[24px] leading-tight font-bold", tone)}>{fmt(s.value)}</span>
        <span className="text-[13px] font-semibold text-soft">{unit}</span>
      </span>
      <span className="tabular text-xs text-subtle">
        {compare}: {fmt(s.league)} · {s.n} games
      </span>
      <span className={cn("text-xs font-semibold", s.notable ? tone : "text-soft")}>
        {s.notable ? (s.direction === "higher" ? "▲ clearly more than other teams" : "▼ clearly fewer than other teams") : "About the same as other teams"}
      </span>
    </div>
  );
}

export function ContestReadPanel({ c, team }: { c: ContestRead; team: string }) {
  const v = VERDICT[c.verdict];
  const h = headline(c, team);
  return (
    <Panel className="gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Contest or trade? <SourceTag provenance={c.provenance} />
          </span>
        }
        aside={`${c.objectives} drakes, grubs, Heralds, Barons, Atakhans in ${c.games} games`}
      />
      <div className="flex flex-col gap-1.5">
        <span className="flex flex-wrap items-center gap-2.5">
          <span className={cn("rounded-md px-2 py-0.5 text-[11px] font-bold tracking-[0.06em] uppercase", v.cls)}>{v.label}</span>
          <span className="font-heading text-[17px] font-semibold">{h.head}</span>
        </span>
        <span className="text-[13px] text-soft">{h.why}</span>
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
        <Tile title="Games they went on to win: players at each objective" s={c.edgeWins} fmt={edgeWords} unit="players than the enemy, when it died" compare="Other teams in games they won" />
        <Tile title="Games they went on to lose: players at each objective" s={c.edgeLosses} fmt={edgeWords} unit="players than the enemy, when it died" compare="Other teams in games they lost" />
        <Tile title="Vision at objectives" s={c.wards} fmt={oneDp} unit="Control Wards near the pit, per objective" compare="Other teams" />
      </div>
      <span className="text-[11px] text-faint">
        Players at the pit: his team's players near the objective when it died, minus the enemy's, averaged per game. Split by who won the game, not the objective:
        teams that win the game group up more, so their won games are compared with other teams' won games, and lost games with lost games. Hover a tile for the likely range. Built only on habits that repeat from game to game: the numbers edge and Control Wards
        near the pit. Who gets there first, who's at the pit by spawn, who took it and who wins Smite fights were tested and don't repeat once wins and losses are
        separated, so they don't decide this. The team that wins Smite fights couldn't be identified: GRID has no Smite or monster-health data (A25).
      </span>
    </Panel>
  );
}
