import type { MidRoamScope, MidRoamTrip, TimeStat } from "@/data/types";
import { MIN_N, mmss, wilson } from "@/lib/stats";

/**
 * Turns a mid's (or a support's) roams into plain conclusions for analysts. Rules (kept strict on purpose):
 * - "Worth it" = the roam ended in a takedown, a trade (takedown but he died) or an objective.
 * - Something is called unusual only when the league's rate is outside his 95% interval.
 * - Anything resting on fewer than MIN_N roams is marked as a small sample: a lead to check, not a habit.
 */

export const PAID = new Set(["takedown", "trade", "objective"]);
export const paidOff = (t: MidRoamTrip) => PAID.has(t.outcome);

export const WINDOWS = [
  { id: "early", label: "1:30–6:00", from: 90, to: 360 },
  { id: "mid", label: "6:00–10:00", from: 360, to: 600 },
  { id: "late", label: "10:00–14:00", from: 600, to: 841 },
] as const;
export type WindowId = (typeof WINDOWS)[number]["id"];

/** Mid destinations, plus the support's "Mid lane" and "Baron / top river" (web_support.py groups the top river with the Baron pit). */
export const DESTS = ["Top lane", "Mid lane", "Bot lane", "Dragon pit", "Baron pit", "Baron / top river", "River", "Jungle"] as const;
export type Dest = (typeof DESTS)[number];

/** Same grouping as the export (pipeline/fogline/web_mid.py). */
export function destGroup(d: string): Dest | "Other" {
  if ((DESTS as readonly string[]).includes(d)) return d as Dest;
  const l = d.toLowerCase();
  if (l.includes("river")) return "River";
  if (l.includes("jungle")) return "Jungle";
  return "Other";
}
export const windowOf = (t: MidRoamTrip): WindowId | undefined => WINDOWS.find((w) => t.t0 >= w.from && t.t0 < w.to)?.id;

/** What the roam map and conclusions need from a scope: the mid scope as is, or a support scope mapped onto it. */
export type RoamScopeView = Pick<MidRoamScope, "roamsBefore8PerGame" | "firstRoam" | "destinations" | "outcomes"> & { goldPerRoam?: TimeStat };
/** Who "average" means: every laned mid or every laned support. */
export type RoamPeer = "mid" | "support";

export interface Payoff {
  n: number;
  paid: number;
  rate: number;
  ci: [number, number];
}
export function payoff(trips: MidRoamTrip[]): Payoff {
  const paid = trips.filter(paidOff).length;
  return { n: trips.length, paid, rate: trips.length ? paid / trips.length : 0, ci: wilson(paid, trips.length) };
}

/** League share of roams that were worth it, from the scope's outcome baselines. */
export function leaguePayoff(scope: RoamScopeView): number | null {
  const parts = scope.outcomes.filter((o) => PAID.has(o.label)).map((o) => o.league);
  return parts.some((p) => p === null) ? null : parts.reduce<number>((a, p) => a + (p ?? 0), 0);
}

export interface Conclusion {
  text: string;
  /** "clear" = the interval excludes the league; "lead" = small sample; "plain" = a description. */
  strength: "clear" | "lead" | "plain";
}

const pct = (x: number) => `${Math.round(x * 100)}%`;
const winLabel = (id: WindowId) => WINDOWS.find((w) => w.id === id)!.label;
/** The window as a phrase after a verb: "between 10:00 and 14:00" (the bare label reads as an adjective: "his 10:00–14:00 roams"). */
const winSpan = (id: WindowId) => `between ${winLabel(id).replace("–", " and ")}`;

export function roamConclusions(handle: string, roams: MidRoamTrip[], scope: RoamScopeView, peer: RoamPeer = "mid"): { points: Conclusion[]; takeaway: string | null } {
  const points: Conclusion[] = [];
  const league = leaguePayoff(scope);
  if (!roams.length) return { points: [{ text: `${handle} didn't roam in these games.`, strength: "plain" }], takeaway: null };

  // 1. Timing: early roaming vs the league (only when clear), else where the volume sits.
  const pre8 = scope.roamsBefore8PerGame;
  if (pre8.notable && pre8.value !== null && pre8.league !== null) {
    points.push({
      text: `He ${pre8.direction === "lower" ? "barely roams early" : `roams early more than most ${peer}s`}: ${pre8.value.toFixed(2)} roams a game before 8:00 vs the league's ${pre8.league.toFixed(2)}.`,
      strength: "clear",
    });
  }
  const byWin = WINDOWS.map((w) => ({ w, trips: roams.filter((t) => windowOf(t) === w.id) }));
  const busiest = [...byWin].sort((a, b) => b.trips.length - a.trips.length)[0]!;

  // 2. Most dangerous window. Only windows with at least MIN_N roams can carry a conclusion or the headline;
  //    a smaller window with a high payoff is shown as a flagged lead, never as the headline.
  const rated = byWin.filter((x) => x.trips.length >= 3).map((x) => ({ ...x, p: payoff(x.trips) }));
  const solid = rated.filter((x) => x.p.n >= MIN_N).sort((a, b) => b.p.rate - a.p.rate)[0];
  const lead = rated.filter((x) => x.p.n < MIN_N && (!solid || x.p.rate > solid.p.rate)).sort((a, b) => b.p.rate - a.p.rate)[0];

  /** The destination most of a window's roams go to, if it's a real share (>= 40%). */
  const mainDest = (trips: MidRoamTrip[]) => {
    const d = DESTS.map((dest) => ({ dest, p: payoff(trips.filter((t) => destGroup(t.destination) === dest)) })).sort((a, b) => b.p.n - a.p.n)[0];
    return d && d.p.n / trips.length >= 0.4 ? d : null;
  };
  const destText = (d: { dest: Dest; p: Payoff } | null, total: number) =>
    d ? `, most often toward the ${d.dest.toLowerCase()} (${d.p.n} of the ${total}; ${d.p.paid} were worth it)` : "";

  let dangerous: { label: string; where: string; clear: boolean } | null = null;
  if (solid && league !== null && solid.p.rate > league) {
    const clear = solid.p.ci[0] > league;
    const d = mainDest(solid.trips);
    dangerous = { label: winLabel(solid.w.id), where: d ? ` toward the ${d.dest.toLowerCase()}` : "", clear };
    points.push({
      text:
        `His ${winLabel(solid.w.id)} roams are worth it most often: ${solid.p.paid} of ${solid.p.n} (${pct(solid.p.rate)}, league ${pct(league)})` +
        destText(d, solid.p.n) +
        (clear ? "." : ". Not clearly above the league yet."),
      strength: clear ? "clear" : "plain",
    });
  }
  if (lead && league !== null && lead.p.rate > league) {
    const d = mainDest(lead.trips);
    points.push({
      text: `Only ${lead.p.n} roams ${winSpan(lead.w.id)}, but ${lead.p.paid} were worth it${destText(d, lead.p.n)}. Too few to call a habit: check these games.`,
      strength: "lead",
    });
  }

  // 3. The busiest window, if it isn't the one above: how often it actually pays off.
  const p = payoff(busiest.trips);
  const busiestClearlyLow = league !== null && p.n >= MIN_N && p.ci[1] < league;
  if (busiest.trips.length && (!solid || busiest.w.id !== solid.w.id || !dangerous)) {
    const share = busiest.trips.length / roams.length;
    const vsLeague =
      league === null ? "" : busiestClearlyLow ? `: clearly below the league's ${pct(league)}` : `: not clearly different from the league's ${pct(league)}`;
    points.push({
      text: `Most of his roams start ${winSpan(busiest.w.id)} (${busiest.trips.length} of ${roams.length}, ${pct(share)}), and ${p.paid} were worth it (${pct(p.rate)})${vsLeague}.`,
      strength: busiestClearlyLow ? "clear" : "plain",
    });
  }

  // Coach takeaway: only from conclusions with at least MIN_N roams behind them.
  const first = scope.firstRoam.median;
  const busyLabel = winLabel(busiest.w.id);
  // Lead with the clearest finding: a clear high payoff, then a clear low one, then unclear ones.
  let takeaway: string | null = null;
  const also = dangerous && solid && busiest.w.id !== solid.w.id;
  if (dangerous?.clear) {
    takeaway = `Respect his ${dangerous.label} roams${dangerous.where}: that's when they win fights.` + (also ? ` His ${busyLabel} roams are more frequent but less often worth it.` : "");
  } else if (busiestClearlyLow) {
    takeaway =
      `Most of his roams start ${winSpan(busiest.w.id)}, but only ${pct(p.rate)} of them are worth it, against ${pct(league!)} for an average ${peer}: he leaves lane, but seldom gets a takedown or an objective for it.` +
      (also ? ` His ${dangerous!.label} roams${dangerous!.where} have done better, though not clearly yet.` : "");
  } else if (dangerous) {
    takeaway =
      `Watch his ${dangerous.label} roams${dangerous.where}: they've been worth it most often, though not yet clearly more than an average ${peer}'s.` +
      (also ? ` His ${busyLabel} roams are more frequent but less often worth it.` : "");
  } else if (first !== undefined) {
    takeaway = `His roams are worth it about as often as an average ${peer}'s. Expect the first one around ${mmss(first)}, most of them ${winSpan(busiest.w.id)}.`;
  }
  return { points, takeaway };
}
