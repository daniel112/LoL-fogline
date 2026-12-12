import { campPoint, FOUNTAIN, fromView, GANK_POINTS, OBJECTIVES } from "@/lib/rift";
import type {
  CampClear,
  CampId,
  FirstClearSummary,
  GankEvent,
  JungleFirstClear,
  JungleGame,
  OpeningType,
  PathSample,
  Rate,
  RoutePattern,
  Side,
  SideScope,
} from "../types";
import { SAMPLE_ASSUMPTIONS } from "./assumptions";

/* Made-up jungle data for design work. Nothing here comes from GRID. */

type Stop = CampId | `enemy:${CampId}` | "gank-top" | "gank-mid" | "gank-bot" | "base" | "dragon" | "grubs";

const OPENINGS: Record<string, [Stop, number][]> = {
  full: [["red-buff", 107], ["krugs", 125], ["raptors", 148], ["wolves", 172], ["blue-buff", 190], ["gromp", 205], ["scuttle-top", 222], ["gank-top", 245]],
  fullAlt: [["blue-buff", 107], ["gromp", 122], ["wolves", 142], ["raptors", 165], ["red-buff", 185], ["krugs", 203], ["scuttle-bot", 222], ["gank-bot", 240]],
  lvl3: [["red-buff", 107], ["krugs", 125], ["raptors", 148], ["gank-mid", 165], ["wolves", 205], ["blue-buff", 222], ["gromp", 236], ["scuttle-top", 252]],
  invade: [["blue-buff", 107], ["gromp", 122], ["wolves", 142], ["enemy:raptors", 170], ["scuttle-bot", 200], ["red-buff", 225], ["krugs", 243]],
};
const TAIL: [Stop, number][] = [["base", 268], ["raptors", 330], ["gank-mid", 375], ["krugs", 420], ["dragon", 480], ["base", 540], ["blue-buff", 600], ["grubs", 660], ["gank-top", 720], ["wolves", 780], ["dragon", 840], ["raptors", 900]];
const OPENING_TYPE: Record<string, OpeningType> = { full: "full-clear", fullAlt: "full-clear", lvl3: "level-3-gank", invade: "invade" };
const FIRST_BACK = 268;

/** Where each stop is, in game units, for a jungler on `side`. */
function stopPoint(stop: Stop, side: Side) {
  if (stop === "dragon" || stop === "grubs") return OBJECTIVES[stop];
  if (stop === "base") return FOUNTAIN[side];
  if (stop.startsWith("gank-")) return GANK_POINTS[side][stop.slice(5) as "top" | "mid" | "bot"];
  if (stop.startsWith("enemy:")) return campPoint(stop.slice(6) as CampId, side, true);
  return campPoint(stop as CampId, side);
}

function buildPath(route: [Stop, number][], side: Side): PathSample[] {
  const full: [Stop, number][] = [["base", 0], ["base", 70], ...route];
  const at = (t: number) => {
    for (let i = 0; i < full.length - 1; i++) {
      const [s0, t0] = full[i]!;
      const [s1, t1] = full[i + 1]!;
      if (t < t1) {
        const a = stopPoint(s0, side);
        const b = stopPoint(s1, side);
        const travel = Math.min(28, t1 - t0);
        const leave = t1 - travel;
        if (t <= leave) return a;
        const f = (t - leave) / travel;
        return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
      }
    }
    return stopPoint(full[full.length - 1]![0], side);
  };
  const out: PathSample[] = [];
  for (let t = 0; t <= 900; t += 5) {
    out.push({ t, ...at(t) });
  }
  return out;
}

interface GameSpec {
  date: string;
  opponent: string;
  side: Side;
  result: "win" | "loss";
  champion: string;
  enemyChampion: string;
  open: keyof typeof OPENINGS;
  duration: number;
  ganks: string[];
  wards: [number, number, number][];
  objectives: ["dragon" | "grubs", number, boolean, string][];
}

const GAMES: GameSpec[] = [
  { date: "2026-11-14", opponent: "Iron Reef", side: "red", result: "win", champion: "Vi", enemyChampion: "Lee Sin", open: "lvl3", duration: 1882, ganks: ["Kill on enemy mid (Flash burned)", "No kill, forced Flash", "Kill on enemy top"], wards: [[320, 330, 300], [240, 300, 430], [300, 200, 650]], objectives: [["dragon", 480, true, "Taken"], ["grubs", 660, true, "Taken 2 of 3"], ["dragon", 840, false, "Lost"]] },
  { date: "2026-11-09", opponent: "Harbor Wolves", side: "blue", result: "loss", champion: "Xin Zhao", enemyChampion: "Viego", open: "full", duration: 2045, ganks: ["No kill", "Enemy jungler counter-ganked", "Kill on enemy top"], wards: [[300, 330, 320], [180, 160, 610]], objectives: [["dragon", 480, false, "Lost"], ["grubs", 660, true, "Taken 3 of 3"], ["dragon", 840, false, "Lost"]] },
  { date: "2026-11-02", opponent: "Aether Esports", side: "red", result: "win", champion: "Vi", enemyChampion: "Maokai", open: "full", duration: 1727, ganks: ["Kill on enemy top", "No kill", "Kill on enemy top"], wards: [[330, 320, 310], [160, 170, 600], [260, 300, 760]], objectives: [["dragon", 480, true, "Taken"], ["grubs", 660, true, "Taken 3 of 3"], ["dragon", 840, true, "Taken"]] },
  { date: "2026-10-26", opponent: "Solstice Six", side: "blue", result: "win", champion: "Sejuani", enemyChampion: "Xin Zhao", open: "fullAlt", duration: 2170, ganks: ["Kill on enemy bot (2 for 0)", "No kill", "No kill"], wards: [[340, 340, 290], [200, 140, 640]], objectives: [["dragon", 480, true, "Taken"], ["grubs", 660, true, "Taken 1 of 3"], ["dragon", 840, true, "Taken"]] },
  { date: "2026-10-19", opponent: "Vantage Gaming", side: "red", result: "loss", champion: "Xin Zhao", enemyChampion: "Wukong", open: "invade", duration: 1798, ganks: ["No kill", "Died to a 2v2", "No kill"], wards: [[250, 300, 180], [320, 340, 470]], objectives: [["dragon", 480, false, "Lost"], ["grubs", 660, false, "Lost"], ["dragon", 840, false, "Lost"]] },
  { date: "2026-10-12", opponent: "Iron Reef", side: "blue", result: "win", champion: "Wukong", enemyChampion: "Vi", open: "full", duration: 1961, ganks: ["Kill on enemy top", "No kill", "Kill on enemy mid"], wards: [[310, 340, 300], [170, 150, 620]], objectives: [["dragon", 480, true, "Taken"], ["grubs", 660, true, "Taken 2 of 3"], ["dragon", 840, true, "Taken"]] },
];

function buildGame(spec: GameSpec, i: number): JungleGame {
  const route = [...OPENINGS[spec.open]!, ...TAIL];
  const enemySide: Side = spec.side === "blue" ? "red" : "blue";
  const firstClear: CampClear[] = [];
  const ganks: GankEvent[] = [];
  let gi = 0;
  for (const [stop, t] of route) {
    const p = stopPoint(stop, spec.side);
    if (stop.startsWith("gank-")) {
      const outcome = spec.ganks[gi++] ?? "No kill";
      ganks.push({ t, ...p, lane: stop.slice(5) as GankEvent["lane"], withKill: outcome.startsWith("Kill"), outcome });
    } else if (t < FIRST_BACK && stop !== "base" && stop !== "dragon" && stop !== "grubs") {
      const enemy = stop.startsWith("enemy:");
      firstClear.push({ t, ...p, camp: (enemy ? stop.slice(6) : stop) as CampId, enemy });
    }
  }
  return {
    id: `g${i + 1}`,
    date: spec.date,
    opponent: spec.opponent,
    side: spec.side,
    result: spec.result,
    champion: spec.champion,
    durationSec: spec.duration,
    opening: OPENING_TYPE[spec.open]!,
    path: buildPath(route, spec.side),
    enemyJungler: { champion: spec.enemyChampion, path: buildPath([...OPENINGS[spec.open === "fullAlt" ? "full" : "fullAlt"]!, ...TAIL], enemySide) },
    firstClear,
    ganks,
    wards: spec.wards.map(([x, y, t]) => ({ t, ...fromView(x, y) })),
    objectives: spec.objectives.map(([kind, t, taken, detail]) => {
      return { t, kind, taken, detail, ...OBJECTIVES[kind] };
    }),
  };
}

const d = (k: number, n: number, assumptions = ["A2", "A3"]): Rate => ({ k, n, source: "derived", assumptions });
const ev = (k: number, n: number): Rate => ({ k, n, source: "event", assumptions: [] });

function summary(
  games: number,
  counts: [number, number, number, number],
  wins: [number, number, number, number],
  t: { start: string; firstCamp: string; full: string; gank: string; gankSplit: string; scuttle: string; back: string },
  insights: string[],
  counters: string[],
): FirstClearSummary {
  const types: OpeningType[] = ["full-clear", "level-3-gank", "invade", "other"];
  return {
    games,
    openings: types.map((type, i) => ({ type, share: d(counts[i]!, games, i === 1 ? ["A2", "A3", "A4"] : ["A2", "A3"]), winRate: ev(wins[i]!, counts[i]!) })),
    timings: [
      { id: "start", label: "Start", detail: "Which buff he starts on", value: t.start, source: "derived", assumptions: ["A2", "A3", "A7"] },
      { id: "first-camp", label: "First camp done", detail: "Median", value: t.firstCamp, source: "derived", assumptions: ["A2"] },
      { id: "full-clear", label: "Full clear done", detail: "Median, full-clear games", value: t.full, source: "derived", assumptions: ["A2", "A3"] },
      { id: "first-gank", label: "First gank", detail: t.gankSplit, value: t.gank, source: "derived", assumptions: ["A4", "A1"] },
      { id: "first-scuttle", label: "First scuttle", detail: "Side and median time", value: t.scuttle, source: "event", assumptions: [] },
      { id: "first-back", label: "First back", detail: "Median", value: t.back, source: "derived", assumptions: ["A5"] },
    ],
    insights: insights.map((text) => ({ text, provenance: { source: "derived", assumptions: ["A2", "A3", "A4"] } })),
    counters,
  };
}

const SCOPES: Record<SideScope, FirstClearSummary> = {
  all: summary(24, [13, 6, 3, 2], [8, 4, 1, 1], { start: "Red buff 63%", firstCamp: "1:47", full: "3:12", gank: "3:31", gankSplit: "Top 42% · Mid 21% · Bot 37%", scuttle: "Top 58% · 3:22", back: "4:05" }, [
    "Usually full-clears (13 of 24 games), starting at red buff and finishing at top scuttle around 3:22.",
    "His first gank lands top 42% of the time, right after taking top scuttle.",
    "Level 3 ganks are almost always mid (5 of 6), around 2:45 after Red → Krugs → Raptors.",
    "He rarely invades (3 of 24) and lost 2 of those 3 games.",
  ], [
    "Have your top laner play safe from 3:15 to 4:00, when he arrives from top scuttle.",
    "Ward your mid-side raptors entrance by 2:30 to spot a level 3 mid gank.",
    "Contest top scuttle at 3:15 when your mid has priority.",
  ]),
  blue: summary(11, [7, 2, 1, 1], [5, 1, 0, 1], { start: "Red buff 73%", firstCamp: "1:47", full: "3:10", gank: "3:38", gankSplit: "Top 55% · Mid 18% · Bot 27%", scuttle: "Top 64% · 3:20", back: "4:08" }, [
    "On blue side he full-clears in 7 of 11 games and ends top side.",
    "First gank goes top in more than half of these games (55%).",
    "Level 3 ganks are rare on blue side (2 of 11).",
  ], [
    "Expect him at top scuttle around 3:20. Have top play safe and mid ready to move.",
    "A deep ward on his top-side blue buff around 3:00 confirms the route early.",
  ]),
  red: summary(13, [6, 4, 2, 1], [3, 3, 1, 0], { start: "Red buff 54%", firstCamp: "1:48", full: "3:14", gank: "3:22", gankSplit: "Top 31% · Mid 23% · Bot 46%", scuttle: "Bot 54% · 3:25", back: "4:02" }, [
    "On red side he looks for a level 3 gank more often (4 of 13) and wins 3 of those games.",
    "His first gank goes bot 46% of the time, toward the dragon side.",
    "Both of his invades came on red side, into the enemy raptors.",
  ], [
    "Ward your raptors entrance by 2:20 in games where his team is on red side.",
    "Keep bot lane's wave near your tower from 3:00 until he shows up.",
  ]),
};

const routeStops = (key: keyof typeof OPENINGS): RoutePattern["stops"] =>
  OPENINGS[key]!.filter(([s]) => !s.startsWith("gank-")).map(([s]) => {
    const enemy = s.startsWith("enemy:");
    const camp = (enemy ? s.slice(6) : s) as CampId;
    return { camp, owner: enemy ? "enemy" : camp.startsWith("scuttle") ? "neutral" : "own" };
  });

const ROUTES: RoutePattern[] = [
  { id: "full-red-top", title: "Full clear, red to top scuttle", opening: "full-clear", share: d(9, 24), stops: routeStops("full"), note: "Ends top side at 3:22, then usually ganks top.", source: "derived", assumptions: ["A2", "A3"] },
  { id: "lvl3-mid", title: "Level 3 gank mid", opening: "level-3-gank", share: d(5, 24, ["A2", "A3", "A4"]), stops: routeStops("lvl3").slice(0, 3), note: "Gank lands around 2:45. Kill or Flash in 4 of 5.", source: "derived", assumptions: ["A2", "A3", "A4"] },
  { id: "full-blue-bot", title: "Full clear, blue to bot scuttle", opening: "full-clear", share: d(4, 24), stops: routeStops("fullAlt"), note: "Used into weak bot lanes. Ends near dragon at 3:40.", source: "derived", assumptions: ["A2", "A3"] },
];

export function sampleJungleFirstClear(player: { id: string; handle: string; teamId: string; teamName: string }): JungleFirstClear {
  return {
    player,
    scopes: SCOPES,
    routes: ROUTES,
    // Sample games are shared by every jungler, so never list a team as its own opponent.
    games: GAMES.map((g, i) => buildGame(g.opponent === player.teamName ? { ...g, opponent: "Nightkite" === player.teamName ? "Harbor Wolves" : "Nightkite" } : g, i)),
    assumptions: SAMPLE_ASSUMPTIONS,
    sample: true,
  };
}
