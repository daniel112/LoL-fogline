import type { MeanStat, ObjectiveSetupScope, ShareStat } from "@/data/types";
import { MIN_N } from "@/lib/stats";
import type { Conclusion } from "@/features/mid/roamConclusions";

/**
 * Plain conclusions about a jungler's objective setup. Same rules as the other Fog Reads: "clearly" only when the
 * league (or 50% for races) is outside the 95% interval and n >= MIN_N.
 *
 * Only habits that repeat from game to game can lead (split-half check, docs/jungle-analyzer.md "Contest or trade?"):
 * the Contest or trade read (numbers at the pit, compared within wins and losses), his team's Control Wards near the
 * pit, his share of last hits and his first scuttle. "At the pit by spawn", teammates near at spawn, races to the pit
 * and who took it don't repeat once wins and losses are separated: they stay as context, marked as such, never the
 * headline and never "Clear".
 */
const FOLLOWS_WINS = " This mostly follows how often his team wins, so it isn't a habit to plan around.";
const NOT_STABLE = " This doesn't repeat reliably from game to game, so treat it as context, not a habit.";

const pct = (k: number, n: number) => `${n ? Math.round((100 * k) / n) : 0}%`;
const lg = (x: number | null) => (x === null ? "—" : `${Math.round(x * 100)}%`);
const secs = (s: number) => (s < 0 ? `${Math.round(-s)} s before it spawns` : s === 0 ? "right as it spawns" : `${Math.round(s)} s after it spawns`);

type Point = Conclusion & { weight: number; headline: string };

function share(r: ShareStat, text: (more: boolean) => string, headline: (more: boolean) => string, weight: number, plain: string, caveat?: string): Point | null {
  if (!r.n) return null;
  if (r.notable && caveat) {
    // Clearly different in these games, but not a repeatable habit: say so, don't lead with it.
    return { text: text(r.direction === "higher") + caveat, strength: "plain", weight: 0, headline: "" };
  }
  if (r.notable) {
    const more = r.direction === "higher";
    return { text: text(more), strength: "clear", weight, headline: headline(more) };
  }
  return { text: plain + (r.n < MIN_N ? " Small sample." : ""), strength: r.n < MIN_N ? "lead" : "plain", weight: 0, headline: "" };
}

function mean(m: MeanStat, label: string, headline: (more: boolean) => string, weight: number): Point | null {
  if (m.value === null || m.league === null) return null;
  return m.notable
    ? { text: `${label}: ${m.value.toFixed(1)} vs the league's ${m.league.toFixed(1)}, clearly ${m.direction === "higher" ? "more" : "fewer"}.`, strength: "clear", weight, headline: headline(m.direction === "higher") }
    : null;
}

export function objectiveConclusions(handle: string, s: ObjectiveSetupScope): { points: Conclusion[]; takeaway: string } {
  const points: Point[] = [];
  const add = (p: Point | null) => p && points.push(p);

  // The Contest or trade read leads when it has a call: it's built only on habits that repeat game to game.
  const c = s.contest;
  if (c && c.basis === "numbers") {
    const more = c.verdict === "trade";
    const w = c.edgeWins, l = c.edgeLosses;
    const f = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}`);
    points.push({
      text: `When an objective dies, his team has ${f(w.value)} players more than the enemy near the pit in wins (league ${f(w.league)}) and ${f(l.value)} in losses (league ${f(l.league)}): ${more ? "more" : "fewer"} than other teams in the same situation.`,
      strength: "clear",
      weight: 3,
      headline: more ? "his team brings more players to objectives than most, win or lose: trade rather than contest" : "his team often arrives at objectives short-handed: contest them",
    });
  }
  const ip = s.inPosition;

  add(
    share(
      ip,
      (more) => `${handle} is at the pit when it spawns in ${pct(ip.k, ip.n)} of early objectives (${ip.k}/${ip.n}), clearly ${more ? "more" : "less"} often than most junglers (${lg(ip.league)}).`,
      (more) => (more ? `${handle} is set up at objectives before they spawn more than most junglers` : `${handle} is rarely set up at objectives when they spawn`),
      3,
      `${handle} is at the pit when it spawns in ${pct(ip.k, ip.n)} of early objectives (${ip.k}/${ip.n}), vs the league's ${lg(ip.league)}: no clear difference (a gap this size could be chance).`,
      NOT_STABLE,
    ),
  );

  const a = s.arrival;
  if (a.median !== undefined && a.leagueMedian !== null && a.leagueMedian !== undefined) {
    points.push({ text: `When he comes, he typically gets there ${secs(a.median)} (league: ${secs(a.leagueMedian)}).`, strength: a.n < MIN_N ? "lead" : "plain", weight: 0, headline: "" });
  }

  const rw = s.racesWon;
  add(
    share(
      rw,
      (more) => `He beats the enemy jungler to the pit in ${pct(rw.k, rw.n)} of races (${rw.k}/${rw.n}): clearly ${more ? "ahead" : "behind"} (an even matchup is 50%).`,
      (more) => (more ? "usually gets there before the enemy jungler" : "usually arrives after the enemy jungler"),
      3,
      `He beats the enemy jungler to the pit in ${pct(rw.k, rw.n)} of races (${rw.k}/${rw.n}), not clearly different from 50%.`,
      FOLLOWS_WINS,
    ),
  );

  const tk = s.taken;
  add(
    share(
      tk,
      (more) => `His team takes ${pct(tk.k, tk.n)} of early objectives (${tk.k}/${tk.n}), clearly ${more ? "more" : "less"} than the league's ${lg(tk.league)}. That's a team result, and partly reflects how often the team is ahead.`,
      (more) => (more ? "his team takes more early objectives than most" : "his team takes fewer early objectives than most"),
      2,
      `His team takes ${pct(tk.k, tk.n)} of early objectives (${tk.k}/${tk.n}, league ${lg(tk.league)}).`,
      FOLLOWS_WINS,
    ),
  );

  // Late objectives (drakes from 20:00, Baron, Atakhan): only when clearly different from the league.
  const late = s.late;
  if (late) {
    const li = late.inPosition;
    if (li.notable && li.n >= MIN_N) {
      const more = li.direction === "higher";
      points.push({
        text: `Late objectives (drakes after 20:00, Baron, and Atakhan in 2025 games): at the pit by spawn ${pct(li.k, li.n)} of the time (${li.k}/${li.n}) vs ${lg(li.league)} for most junglers, clearly ${more ? "more" : "less"}.${NOT_STABLE}`,
        strength: "plain",
        weight: 0,
        headline: "",
      });
    }
    const lr = late.racesWon;
    if (lr.notable && lr.n >= MIN_N) {
      const more = lr.direction === "higher";
      points.push({
        text: `Late objectives: he beats the enemy jungler to the pit in ${pct(lr.k, lr.n)} of races (${lr.k}/${lr.n}), clearly ${more ? "ahead" : "behind"} (even is 50%).${FOLLOWS_WINS}`,
        strength: "plain",
        weight: 0,
        headline: "",
      });
    }
  }

  const f = s.takenWhenFirst;
  const l = s.takenWhenSecond;
  if (f.n >= MIN_N && l.n >= MIN_N) {
    points.push({
      text: `When he gets there first, his team takes it ${pct(f.k, f.n)} of the time (${f.k}/${f.n}); when the enemy jungler is first, ${pct(l.k, l.n)} (${l.k}/${l.n}). League: ${lg(f.league)} vs ${lg(l.league)}.`,
      strength: "plain",
      weight: 0,
      headline: "",
    });
  }

  // The objective he sets up for most and least, when clearly different from the league.
  for (const b of s.byObjective) {
    const r = b.inPosition;
    if (r.notable && r.n >= MIN_N) {
      const more = r.direction === "higher";
      points.push({
        text: `${b.label}: at the pit by spawn ${pct(r.k, r.n)} of the time (${r.k}/${r.n}) vs ${lg(r.league)} for most junglers, clearly ${more ? "more" : "less"}.${NOT_STABLE}`,
        strength: "plain",
        weight: 0,
        headline: "",
      });
    }
  }

  // Which first scuttle he goes to, when clearly different from the league.
  const side = s.scuttleSide?.find((r) => r.notable && r.direction === "higher");
  if (side) {
    points.push({
      text: `First scuttle: he goes to the ${side.label.toLowerCase()} in ${pct(side.k, side.n)} of games (${side.k}/${side.n}) vs ${lg(side.league)} for most junglers.`,
      strength: "clear",
      weight: 1,
      headline: `he usually starts at the ${side.label.toLowerCase()}`,
    });
  }

  const tn = mean(s.teamNear, "Teammates near the pit at spawn (including him)", () => "", 0);
  if (tn) points.push({ ...tn, text: tn.text + NOT_STABLE, strength: "plain", weight: 0, headline: "" });
  // Same numbers as the Contest or trade panel (all objectives it covers, per game), so the two agree.
  const cw = s.contest?.wards ?? s.wardsTeam;
  if (cw.notable && cw.value !== null && cw.league !== null) {
    const more = cw.direction === "higher";
    points.push({
      text: `His team's Control Wards near the pit before an objective dies: ${cw.value.toFixed(2)} vs the league's ${cw.league.toFixed(2)}, clearly ${more ? "more" : "fewer"}.`,
      strength: "clear",
      weight: 2,
      headline: more ? "his team wards objectives heavily: sweep before contesting" : "his team wards objectives lightly: set up early and contest",
    });
  }
  const lh = s.lastHit;
  if (lh.notable) {
    points.push({
      text: `He lands the last hit on ${pct(lh.k, lh.n)} of his team's takes (${lh.k}/${lh.n}) vs ${lg(lh.league)} for most junglers.`,
      strength: "clear",
      weight: 1,
      headline: lh.direction === "higher" ? "he secures the last hit himself" : "teammates often land the last hit",
    });
  }

  const lead = points.filter((p) => p.headline).sort((x, y) => y.weight - x.weight);
  const takeaway = lead.length
    ? `${lead
        .slice(0, 2)
        .map((p, i, all) => {
          if (i === 0) return p.headline[0]!.toUpperCase() + p.headline.slice(1);
          // "His team takes…, and wards…" rather than repeating the subject.
          const subject = all[0]!.headline.startsWith("his team ") ? "his team " : `${handle} `;
          return p.headline.startsWith(subject) ? p.headline.slice(subject.length) : p.headline;
        })
        .join(", and ")}.`
    : `No objective habit to play around: ${handle}'s team brings the usual numbers and vision to objectives.`;
  // Habits first, then context (stable sort keeps the order within each).
  const rank = (p: Point) => (p.strength === "clear" ? 0 : 1);
  return { points: [...points].sort((x, y) => rank(x) - rank(y)).map(({ text, strength }) => ({ text, strength })), takeaway };
}
