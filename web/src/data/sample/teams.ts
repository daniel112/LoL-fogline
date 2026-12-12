import type {
  ChampionRecord,
  PlayerProfile,
  Rate,
  Role,
  SeasonRecord,
  Side,
  SideGap,
  SideGapDriver,
  TeamScouting,
  TeamSummary,
} from "../types";
import { SAMPLE_ASSUMPTIONS } from "./assumptions";

/* Made-up teams and numbers for design work. Nothing here comes from GRID. */

const TEAMS = [
  { id: "hbw", name: "Harbor Wolves", tag: "HBW", league: "LCS", color: "#1F4E8C" },
  { id: "nkt", name: "Nightkite", tag: "NKT", league: "LEC", color: "#5B3A8C" },
  { id: "ssx", name: "Solstice Six", tag: "SSX", league: "LCK", color: "#7A4E12" },
  { id: "irf", name: "Iron Reef", tag: "IRF", league: "LTA North", color: "#1E6B5A" },
  { id: "vgg", name: "Vantage Gaming", tag: "VGG", league: "LTA South", color: "#8C2F3A" },
  { id: "aet", name: "Aether Esports", tag: "AET", league: "LEC", color: "#3A5A8C" },
];

const HANDLES = ["Kestrel", "Moth", "Orrin", "Vale", "Quill", "Juno", "Brask", "Tidal", "Sable", "Ferro", "Lumen", "Cairn", "Wren", "Onyx", "Pike", "Rook", "Ember", "Halden", "Nyx", "Tarn", "Corvo", "Ilex", "Drift", "Bram", "Sorrel", "Vesk", "Alder", "Myre", "Flint", "Ashby"];
const ROLES: Role[] = ["top", "jungle", "mid", "bot", "support"];
const POOLS: Record<Role, string[]> = {
  top: ["K'Sante", "Rumble", "Gnar", "Renekton", "Jax", "Aatrox", "Ambessa"],
  jungle: ["Vi", "Xin Zhao", "Sejuani", "Maokai", "Lee Sin", "Wukong", "Skarner"],
  mid: ["Azir", "Orianna", "Taliyah", "Ahri", "Sylas", "Yone", "Hwei"],
  bot: ["Kalista", "Varus", "Kai'Sa", "Ezreal", "Xayah", "Jhin", "Ashe"],
  support: ["Rell", "Nautilus", "Alistar", "Rakan", "Braum", "Leona", "Renata Glasc"],
};

type DriverTemplate = Omit<SideGapDriver, "frequency" | "winRateWith" | "winRateWithout" | "points"> & {
  strong: number;
  weak: number;
  wrWith: number;
  wrWithout: number;
};

const DRIVERS: Record<Side, DriverTemplate[]> = {
  red: [
    { id: "top-counterpick", title: "Top lane gets the counterpick", shortLabel: "top counterpick", detail: "Red side picks last, so their top laner picks into an enemy top that is already locked in.", strong: 78, weak: 24, wrWith: 72, wrWithout: 45, confidence: "strong", counter: "On blue side against them, ban their top laner's go-to counters or take a flex pick so the top matchup stays hidden until late." },
    { id: "drake-vision", title: "Support wards bot-side river ~1:30 before first drake", shortLabel: "early drake vision", detail: "Wards land in the river and enemy raptors before the 5:00 spawn, so they see the setup first.", strong: 71, weak: 38, wrWith: 69, wrWithout: 48, confidence: "moderate", counter: "Sweep the bot-side river around 3:30 and move to the pit before their support does." },
    { id: "early-bot-gank", title: "Jungler starts top side, first gank bot by 3:30", shortLabel: "early bot gank", detail: "On red side the full clear ends next to bot lane, which lines up a level 4 gank.", strong: 64, weak: 31, wrWith: 66, wrWithout: 50, confidence: "moderate", counter: "Ward the bot tri-bush by 3:00 and keep bot lane safe until their jungler shows up." },
  ],
  blue: [
    { id: "first-pick", title: "First pick on a contested power champion", shortLabel: "first-pick power champ", detail: "Blue side picks first, so they lock the strongest contested mid or jungle pick.", strong: 74, weak: 20, wrWith: 70, wrWithout: 46, confidence: "strong", counter: "On red side against them, spend bans on the contested power picks they like to first-pick." },
    { id: "mid-grubs", title: "Mid lane priority into grubs at 6:00", shortLabel: "mid priority to grubs", detail: "Mid pushes the wave and joins the jungler on top-side grubs.", strong: 68, weak: 35, wrWith: 67, wrWithout: 49, confidence: "moderate", counter: "Pick a mid that can match the push, and ward top-side river by 5:15." },
    { id: "support-roam", title: "Bot lane shoves first wave, support roams mid", shortLabel: "early support roam", detail: "An early bot push frees the support to roam mid around 2:45.", strong: 59, weak: 29, wrWith: 64, wrWithout: 51, confidence: "weak", counter: "Ping the missing support quickly and give mid lane a ward on the bot-side entrance." },
  ],
};

function rng(seed: number) {
  let s = seed;
  return () => {
    s = (s * 9301 + 49297) % 233280;
    return s / 233280;
  };
}

const event = (k: number, n: number): Rate => ({ k, n, source: "event", assumptions: [] });
const derived = (k: number, n: number, assumptions: string[]): Rate => ({ k, n, source: "derived", assumptions });

function buildTeam(index: number): TeamScouting {
  const t = TEAMS[index]!;
  const r = rng(index * 97 + 13);

  const years = ["2025", "2026"].map((label) => {
    const games = 18 + Math.floor(r() * 22);
    const wins = Math.round(games * (0.35 + r() * 0.4));
    const blueGames = Math.round(games * (0.42 + r() * 0.16));
    let blueWins = Math.max(0, Math.min(blueGames, wins, Math.round((wins * blueGames) / games + (r() - 0.5) * 6)));
    let redWins = wins - blueWins;
    if (redWins > games - blueGames) {
      redWins = games - blueGames;
      blueWins = wins - redWins;
    }
    const rec: SeasonRecord = {
      label,
      isTotal: false,
      overall: { wins, losses: games - wins },
      bySide: {
        blue: { wins: blueWins, losses: blueGames - blueWins },
        red: { wins: redWins, losses: games - blueGames - redWins },
      },
    };
    return rec;
  });
  const sum = (f: (s: SeasonRecord) => number) => years.reduce((a, s) => a + f(s), 0);
  const total: SeasonRecord = {
    label: "Total",
    isTotal: true,
    overall: { wins: sum((s) => s.overall.wins), losses: sum((s) => s.overall.losses) },
    bySide: {
      blue: { wins: sum((s) => s.bySide.blue.wins), losses: sum((s) => s.bySide.blue.losses) },
      red: { wins: sum((s) => s.bySide.red.wins), losses: sum((s) => s.bySide.red.losses) },
    },
  };
  const games = total.overall.wins + total.overall.losses;

  const players: PlayerProfile[] = ROLES.map((role, ri) => {
    const handle = HANDLES[(index * 5 + ri) % HANDLES.length]!;
    const pool = [...POOLS[role]].sort(() => r() - 0.5).slice(0, 5 + Math.floor(r() * 3));
    const weights = pool.map(() => 0.15 + r() * r() * 3);
    const wsum = weights.reduce((a, b) => a + b, 0);
    const champions: ChampionRecord[] = pool.map((champion, i) => {
      const g = Math.max(1, Math.round((games * weights[i]!) / wsum));
      const w = Math.min(g, Math.round(g * (0.25 + r() * 0.6)));
      return { champion, games: g, wins: w };
    });
    return { id: `${t.id}-${role}`, teamId: t.id, handle, role, champions, patterns: [] };
  });

  const blueN = total.bySide.blue.wins + total.bySide.blue.losses;
  const redN = total.bySide.red.wins + total.bySide.red.losses;
  const bluePct = total.bySide.blue.wins / blueN;
  const redPct = total.bySide.red.wins / redN;
  const gap = Math.round(Math.abs(redPct - bluePct) * 100);
  const stronger: Side = redPct > bluePct ? "red" : "blue";
  const strongN = stronger === "red" ? redN : blueN;
  const weakN = stronger === "red" ? blueN : redN;
  const shares = [0.42, 0.27, 0.15];
  const drivers: SideGapDriver[] =
    gap < 5
      ? []
      : DRIVERS[stronger].map((d, i) => {
          const { strong, weak, wrWith, wrWithout, ...rest } = d;
          const strongK = Math.round((strong / 100) * strongN);
          const weakK = Math.round((weak / 100) * weakN);
          const withN = strongK + weakK;
          const frequency = {
            [stronger]: derived(strongK, strongN, ["S1"]),
            [stronger === "red" ? "blue" : "red"]: derived(weakK, weakN, ["S1"]),
          } as Record<Side, Rate>;
          return {
            ...rest,
            frequency,
            winRateWith: derived(Math.round((wrWith / 100) * withN), withN, ["S1"]),
            winRateWithout: derived(Math.round((wrWithout / 100) * (games - withN)), games - withN, ["S1"]),
            points: Math.max(1, Math.round(gap * shares[i]!)),
          };
        });
  const sideGap: SideGap = {
    winRate: { blue: event(total.bySide.blue.wins, blueN), red: event(total.bySide.red.wins, redN) },
    drivers,
  };

  const team: TeamSummary = { ...t, total: total.overall };
  return { team, records: [...years, total], sideGap, players, assumptions: SAMPLE_ASSUMPTIONS };
}

let cache: TeamScouting[] | null = null;
export function sampleTeams(): TeamScouting[] {
  cache ??= TEAMS.map((_, i) => buildTeam(i));
  return cache;
}
