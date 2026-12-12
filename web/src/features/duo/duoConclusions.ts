import type { DuoScope, ShareStat } from "@/data/types";
import { MIN_N, wilson } from "@/lib/stats";
import type { Conclusion } from "@/features/mid/roamConclusions";

/**
 * Plain conclusions about a mid–jungle duo. Same rules as the roam conclusions: "clearly" only when the league is
 * outside the 95% interval and n >= MIN_N; the headline leads with the clearest finding.
 */

const PAID = ["takedown", "trade", "objective"];
const pct = (x: number) => `${Math.round(x * 100)}%`;

function paidShare(rows: ShareStat[]) {
  const n = rows[0]?.n ?? 0;
  const k = rows.filter((r) => PAID.includes(r.label)).reduce((a, r) => a + r.k, 0);
  const league = rows.filter((r) => PAID.includes(r.label)).reduce((a, r) => a + (r.league ?? 0), 0);
  return { k, n, rate: n ? k / n : 0, ci: wilson(k, n), league };
}

export function duoConclusions(mid: string, jungler: string, s: DuoScope): { points: Conclusion[]; takeaway: string } {
  const points: (Conclusion & { weight: number; headline: string })[] = [];
  const both = `${mid} and ${jungler}`;

  // 1. How often they play together off-lane.
  const tr = s.tripsPerGame;
  if (tr.value !== null && tr.league !== null) {
    points.push(
      tr.notable
        ? {
            text: `${both} play off-lane together clearly ${tr.direction === "higher" ? "more" : "less"} than most duos: ${tr.value.toFixed(2)} trips a game vs ${tr.league.toFixed(2)}.`,
            strength: "clear",
            weight: 3,
            headline: `${both} play together ${tr.direction === "higher" ? "more" : "less"} than most duos`,
          }
        : {
            text: `They play off-lane together about as often as most duos (${tr.value.toFixed(2)} trips a game, league ${tr.league.toFixed(2)}).`,
            strength: "plain",
            weight: 0,
            headline: "",
          },
    );
  }

  // 2. Joining the jungler's side-lane ganks.
  const gj = s.gankJoin;
  if (gj.n) {
    const lead = gj.n < MIN_N;
    points.push({
      text:
        `${mid} joins ${gj.k} of ${jungler}'s ${gj.n} side-lane ganks (${pct(gj.k / gj.n)}, league ${pct(gj.league ?? 0)})` +
        (gj.notable ? `: clearly ${gj.direction === "higher" ? "more" : "less"} than most mids.` : lead ? ". Small sample." : "."),
      strength: gj.notable ? "clear" : lead ? "lead" : "plain",
      weight: gj.notable ? 2 : 0,
      headline: gj.notable ? (gj.direction === "higher" ? `${mid} follows ${jungler}'s side-lane ganks` : `${mid} rarely joins ${jungler}'s side-lane ganks`) : "",
    });
  }

  // 3. Early 2v2s.
  const tv = s.twoVsTwo;
  if (tv.n) {
    const even = tv.n - tv.k - tv.lost;
    const lead = tv.n < MIN_N;
    points.push({
      text:
        `Early 2v2s (both duos there): won ${tv.k}, lost ${tv.lost}${even ? `, ${even} even` : ""} — ${pct(tv.k / tv.n)} won vs the league's ${pct(tv.league ?? 0)}` +
        (tv.notable ? `, clearly ${tv.direction === "higher" ? "better" : "worse"} than most duos.` : lead ? ". Small sample." : ", not clearly different."),
      strength: tv.notable ? "clear" : lead ? "lead" : "plain",
      weight: tv.notable ? 4 : 0,
      headline: tv.notable ? (tv.direction === "higher" ? "they win their early 2v2s" : "they lose their early 2v2s") : "",
    });
  }

  // 4. Where they go together, and whether those trips pay off.
  const top = [...s.tripAreas].sort((a, b) => b.k - a.k)[0];
  const paid = paidShare(s.tripOutcomes);
  if (top && top.k) {
    points.push({
      text: `Most of their trips go to the ${top.label.toLowerCase()} (${top.k} of ${top.n}, league ${pct(top.league ?? 0)} of trips)${top.notable ? `: clearly ${top.direction === "higher" ? "more" : "less"} than most duos` : ""}.`,
      strength: top.notable ? "clear" : "plain",
      weight: top.notable ? 1 : 0,
      headline: top.notable
        ? `${top.direction === "higher" ? "mostly" : "rarely"} in the ${top.label.toLowerCase()} (${pct(top.k / top.n)} of their trips vs ${pct(top.league ?? 0)} for most duos)`
        : "",
    });
  }
  if (paid.n) {
    const clearHi = paid.n >= MIN_N && paid.ci[0] > paid.league;
    const clearLo = paid.n >= MIN_N && paid.ci[1] < paid.league;
    points.push({
      text: `${paid.k} of ${paid.n} trips were worth it (takedown, trade or objective: ${pct(paid.rate)}, league ${pct(paid.league)})${clearHi ? ", clearly above most duos" : clearLo ? ", clearly below most duos" : ""}.`,
      strength: clearHi || clearLo ? "clear" : "plain",
      weight: clearHi || clearLo ? 2 : 0,
      headline: clearHi ? "their trips are worth it more often than most" : clearLo ? "their trips are rarely worth it" : "",
    });
  }

  const lead = [...points].filter((p) => p.headline).sort((a, b) => b.weight - a.weight);
  const areaInHeadline = lead.slice(0, 2).some((p) => /^(mostly|rarely) in /.test(p.headline));
  const where = top && top.k && !areaInHeadline ? ` Watch the ${top.label.toLowerCase()}, where most of their trips go.` : "";
  const freqTypical = !lead.some((p) => p.headline.includes("than most duos"));
  const takeaway = lead.length
    ? (freqTypical && /^(mostly|rarely) in /.test(lead[0]!.headline) ? `${both} team up about as often as most duos, but ` : "") +
      `${lead
        .slice(0, 2)
        .map((p, i) => (i === 0 && !(freqTypical && /^(mostly|rarely) in /.test(p.headline)) ? p.headline[0]!.toUpperCase() + p.headline.slice(1) : p.headline))
        .join(", and ")}.${where}`
    : `${both} look like a typical duo: nothing about how often they team up, or how it goes, stands out from the league.${where}`;
  return { points: points.map(({ text, strength }) => ({ text, strength })), takeaway };
}
