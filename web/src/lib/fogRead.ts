import type { Provenance, Rate, Side, SideGap, SideGapDriver, SideGapEra } from "@/data/types";
import { MIN_N, SIDE_GAP_THRESHOLD, sideGapView } from "@/lib/stats";

/**
 * The one-line Fog Read under the team banner. The banner tiles already show the side win rates, so
 * the read says something they don't, trying in order:
 *   1. "driver": the strongest reason behind the side gap (strong/moderate driver, not weak-tier),
 *      with how much winning swings on it;
 *   2. "trend":  the side gap moved a lot between seasons (grew, closed or flipped), and the season
 *      with the bigger gap (both, for a flip) has at least Medium gap confidence;
 *   3. "league": whether the gap is the team's own or just the league's blue/red split
 *      ("matches the league" only when the league itself leans that way by 5+ points);
 *   4. "winrate": the plain side win rates, as before.
 */
export type FogReadKind = "driver" | "trend" | "league" | "winrate";

export interface FogRead {
  kind: FogReadKind;
  text: string;
  provenance: Provenance;
}

/** Season-to-season change in the gap (points) worth leading with. */
export const TREND_SHIFT = 10;
/** Points the team's gap must exceed the league's by to call it "their own". */
const LEAGUE_MARGIN = SIDE_GAP_THRESHOLD;

const pct = (r: Rate) => (r.n > 0 ? Math.round((100 * r.k) / r.n) : 0);
const lowerFirst = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

function driverRead(g: SideGap, stronger: Side, weaker: Side): FogRead | null {
  const usable = g.drivers
    .filter(
      (d: SideGapDriver) =>
        d.tier !== "weak" &&
        (d.confidence === "strong" || d.confidence === "moderate") &&
        d.frequency[stronger].n > 0 &&
        d.frequency[weaker].n > 0 &&
        d.winRateWith.n > 0 &&
        d.winRateWithout.n > 0 &&
        pct(d.frequency[stronger]) > pct(d.frequency[weaker]),
    )
    .sort((a, b) => b.points - a.points);
  const d = usable[0];
  if (!d) return null;
  return {
    kind: "driver",
    text:
      `Their ${stronger}-side edge: ${lowerFirst(d.title)} in ${pct(d.frequency[stronger])}% of ${stronger} games vs ${pct(d.frequency[weaker])}% on ${weaker}. ` +
      `They win ${pct(d.winRateWith)}% when it happens, ${pct(d.winRateWithout)}% when it doesn't.`,
    provenance: d.frequency[stronger],
  };
}

function trendRead(g: SideGap): FogRead | null {
  const keys = (["2025", "2026"] as SideGapEra[]).filter((k) => {
    const e = g.eras?.[k];
    return e && e.winRate.blue.n >= MIN_N && e.winRate.red.n >= MIN_N;
  });
  const [then, now] = keys.map((k) => ({ year: k, wr: g.eras![k]!.winRate }));
  if (!then || !now) return null;
  // Signed gap: positive = blue is the stronger side.
  const signed = (wr: Record<Side, Rate>) => pct(wr.blue) - pct(wr.red);
  const a = signed(then.wr);
  const b = signed(now.wr);
  const pair = (wr: Record<Side, Rate>) => `${pct(wr.blue)}% on blue vs ${pct(wr.red)}% on red`;
  const provenance = now.wr.blue;
  // Only lead with a change the season analysis itself trusts: a Low-confidence season gap is noise.
  const trusted = (k: SideGapEra) => (g.eras![k]!.gapConfidence?.band ?? "Low") !== "Low";
  if (Math.abs(a) >= SIDE_GAP_THRESHOLD && Math.abs(b) >= SIDE_GAP_THRESHOLD && Math.sign(a) !== Math.sign(b)) {
    if (!trusted(then.year) || !trusted(now.year)) return null;
    const side = (x: number) => (x > 0 ? "blue" : "red");
    return {
      kind: "trend",
      text: `Their side lean flipped: stronger on ${side(a)} in ${then.year}, on ${side(b)} in ${now.year} (${pair(now.wr)}).`,
      provenance,
    };
  }
  const shift = Math.abs(b) - Math.abs(a);
  if (Math.abs(shift) < TREND_SHIFT) return null;
  if (!trusted(shift > 0 ? now.year : then.year)) return null;
  return {
    kind: "trend",
    text:
      shift > 0
        ? `The side gap is growing: ${pair(now.wr)} in ${now.year}, up from ${Math.abs(a)} points in ${then.year}.`
        : `The side gap is closing: ${pair(now.wr)} in ${now.year}, down from ${Math.abs(a)} points in ${then.year}.`,
    provenance,
  };
}

function leagueRead(g: SideGap, stronger: Side, gap: number): FogRead | null {
  const lb = g.leagueBlueWinRate;
  if (!lb || lb.n < MIN_N) return null;
  const leagueBlue = pct(lb);
  // League gap in the team's stronger-side terms (blue wins vs red wins in the same games).
  const leagueGap = stronger === "blue" ? 2 * leagueBlue - 100 : 100 - 2 * leagueBlue;
  const text =
    leagueGap < SIDE_GAP_THRESHOLD || gap - leagueGap >= LEAGUE_MARGIN
      ? `The ${gap}-point ${stronger}-side lean is their own: league-wide, blue side wins ${leagueBlue}% of games.`
      : `The ${stronger}-side lean matches the league: blue side wins ${leagueBlue}% of games league-wide.`;
  return { kind: "league", text, provenance: lb };
}

export function fogRead(g: SideGap): FogRead {
  const v = sideGapView(g);
  if (!v.even) {
    const d = driverRead(g, v.stronger, v.weaker);
    if (d) return d;
  }
  const t = trendRead(g);
  if (t) return t;
  if (!v.even) {
    const l = leagueRead(g, v.stronger, v.gap);
    if (l) return l;
  }
  return {
    kind: "winrate",
    text: v.even
      ? `No real side gap: ${v.strongPct}% wins on ${v.stronger} side, ${v.weakPct}% on ${v.weaker}.`
      : `Stronger on ${v.stronger} side by ${v.gap} points: ${v.strongPct}% wins vs ${v.weakPct}% on ${v.weaker}.`,
    provenance: g.winRate.blue,
  };
}
