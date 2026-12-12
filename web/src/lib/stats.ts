import type { ChampionRecord, Rate, SideGap, Side, WinLoss } from "@/data/types";

export const games = (r: WinLoss) => r.wins + r.losses;

/** Whole-number percentage, 0 when there's nothing to divide. */
export function pct(k: number, n: number): number {
  return n > 0 ? Math.round((100 * k) / n) : 0;
}

export const winPct = (r: WinLoss) => pct(r.wins, games(r));
export const ratePct = (r: Rate) => pct(r.k, r.n);

/**
 * "Best champs": champions with at least MIN_BEST_GAMES games, ranked by their real win rate (more games
 * breaks ties). Only when no champion has that many games does the list fall back to the shrunk score below.
 */
export const MIN_BEST_GAMES = 3;

/**
 * Fallback score: win rate pulled toward 50% by adding PRIOR_GAMES imaginary games at 50%,
 * so a 2–0 pocket pick doesn't outrank a 12–5 main. Tune PRIOR_GAMES to change the pull.
 */
export const PRIOR_GAMES = 5;
export function shrunkWinRate(c: ChampionRecord): number {
  return (c.wins + PRIOR_GAMES / 2) / (c.games + PRIOR_GAMES);
}

/** A fallback pick is "swayed" when the imaginary games move it this far (0–1) from its real win rate. */
export const SWAYED_GAP = 0.1;

export interface BestChampion {
  record: ChampionRecord;
  /** Set only for fallback picks the imaginary games moved a lot (e.g. 1–0: 100% real, ranked as 58%). */
  swayed?: { score: number };
}

export function mainChampions(champs: ChampionRecord[], count = 3) {
  return [...champs].sort((a, b) => b.games - a.games).slice(0, count);
}

export function bestChampions(champs: ChampionRecord[], count = 3): BestChampion[] {
  const winRate = (c: ChampionRecord) => (c.games > 0 ? c.wins / c.games : 0);
  const enough = champs.filter((c) => c.games >= MIN_BEST_GAMES);
  if (enough.length > 0) {
    return [...enough]
      .sort((a, b) => winRate(b) - winRate(a) || b.games - a.games)
      .slice(0, count)
      .map((record) => ({ record }));
  }
  return [...champs]
    .sort((a, b) => shrunkWinRate(b) - shrunkWinRate(a))
    .slice(0, count)
    .map((record) => {
      const score = shrunkWinRate(record);
      return Math.abs(winRate(record) - score) >= SWAYED_GAP ? { record, swayed: { score } } : { record };
    });
}

/** Side gaps smaller than this (in points) are shown as "even". */
export const SIDE_GAP_THRESHOLD = 5;

export interface SideGapView {
  stronger: Side;
  weaker: Side;
  strongPct: number;
  weakPct: number;
  gap: number;
  unexplained: number;
  even: boolean;
}

export function sideGapView(g: SideGap): SideGapView {
  const blue = ratePct(g.winRate.blue);
  const red = ratePct(g.winRate.red);
  const stronger: Side = red > blue ? "red" : "blue";
  const gap = Math.abs(red - blue);
  const explained = g.drivers.reduce((a, d) => a + d.points, 0);
  return {
    stronger,
    weaker: stronger === "red" ? "blue" : "red",
    strongPct: Math.max(red, blue),
    weakPct: Math.min(red, blue),
    gap,
    unexplained: Math.max(0, gap - explained),
    even: gap < SIDE_GAP_THRESHOLD,
  };
}

/** Wilson 95% interval for k of n, as fractions (same formula as the pipeline's profile.wilson). */
export function wilson(k: number, n: number, z = 1.96): [number, number] {
  if (n === 0) return [0, 1];
  const p = k / n;
  const d = 1 + (z * z) / n;
  const c = (p + (z * z) / (2 * n)) / d;
  const h = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / d;
  return [Math.max(0, c - h), Math.min(1, c + h)];
}

/** Below this many cases a rate is a lead to check, not a tendency (pipeline MIN_N). */
export const MIN_N = 8;

export function mmss(totalSec: number): string {
  const t = Math.max(0, Math.floor(totalSec));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

/** A spread of at most this many seconds (25th to 75th percentile) is tight enough to call a timer. */
export const TIMER_SPREAD_SEC = 120;

/**
 * Plain-words label for the middle half of a timing (25th–75th percentile). With `timer` on (only for
 * timings the player chooses, such as a roam or a back; not level 2, which every lane hits at about
 * the same time) a tight spread on enough games reads "on a timer".
 */
export function spreadLabel(t: { n: number; p25?: number; p75?: number }, fmt: (v: number) => string = mmss, timer = false): string | null {
  if (t.p25 === undefined || t.p75 === undefined) return null;
  const range = `${fmt(t.p25)}–${fmt(t.p75)}`;
  return timer && t.n >= MIN_N && t.p75 - t.p25 <= TIMER_SPREAD_SEC ? `on a timer: half his games ${range}` : `half his games ${range}`;
}

export function initials(name: string): string {
  const parts = name.replace(/[^A-Za-z ]/g, " ").trim().split(/\s+/);
  return parts.length > 1 ? (parts[0]![0]! + parts[1]![0]!).toUpperCase() : name.slice(0, 2).toUpperCase();
}

/** "Oct 12, 2026, 23:47 UTC" from an ISO timestamp (UTC, so every viewer sees the same time). */
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  const date = d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return `${date}, ${time} UTC`;
}

export function formatDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
