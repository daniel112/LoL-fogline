# Data contract: per-player pathing

Positions for **any player, any role, any champion**: full paths, heatmaps, deaths, takedowns, recalls, control
wards and objective presence. Produced by `pipeline/fogline/pathing.py`; read by the web app.

```bash
cd pipeline
python3.14 -m fogline.cli pathing-export --all-teams   # every team → web/public/data/players/ (git-ignored); --team "<team>" for one
```

The command re-checks every file it writes (K/D/A against GRID's final box score, path against the snapshot
table, map bounds, heatmap totals) and prints the result. Current run: **710 player-games, 0 problems**, including
each lane pick checked against the draft table and pick-order heatmaps adding up to the combined ones.

## Files

```
web/public/data/players/
├── teams/<teamId>.json          PathingTeamIndex   who has pathing data
└── <playerId>/
    ├── index.json               PlayerPathingIndex games list + heatmaps (load first)
    └── games/<gameId>.json      PlayerPathingGame  one game, full detail (load on demand, ~30 KB)
```

Cloud9 Kia: 7 players (Thanatos, Blaber, Loki, APA, Zven, Tactical, Vulcan), 23 MB in total.

## Types

Coordinates are GRID Summoner's Rift units (0–14870, origin bottom-left = blue base), the same as `MapPoint` in
`web/src/data/types.ts`. Times are game seconds.

```ts
/** [t, x, y]: compact PathSample. Convert with ([t, x, y]) => ({ t, x, y }). */
export type PathTuple = [number, number, number];

export interface PathingTeamIndex {
  team: { id: string; name: string };
  players: { id: string; handle: string; games: number }[];
}

export interface HeatmapCells {
  role: Role;                       // "top" | "jungle" | "mid" | "bot" | "support"
  side: "all" | Side;
  champion: string | null;          // null = all champions
  phase: "laning" | "mid" | "late" | "all";
  /** Lane pick order. "first" = picked before the lane opponent, "last" = after (likely counter-pick).
   *  Split only for all-champion heatmaps (champion === null); champion heatmaps are always "all". */
  lanePick: "all" | "first" | "last" | "unknown";
  games: number;                    // games behind this heatmap
  seconds: number;                  // total seconds counted (= sum of cells)
  cells: [ix: number, iy: number, seconds: number][];   // sparse; ix/iy 0..grid-1, iy 0 = bottom
}

export interface PlayerPathingIndex {
  player: { id: string; handle: string; teamId: string; teamName: string };   // team of his latest exported game; games cover every exported team
  roles: Partial<Record<Role, number>>;            // games per role
  champions: { role: Role; champion: string; games: number }[];
  heatmapGrid: {
    cells: number;                                  // 48 → each cell ≈ 310 units
    mapUnits: number;                               // 14870
    origin: string;
    phases: Record<"laning" | "mid" | "late", [number, number | null]>;   // seconds; laning 0–840, mid 840–1500, late 1500+
    minGamesForChampion: number;                    // champion-filtered heatmaps exist only for champions with ≥ 3 games
    lanePick: string;                               // explanation of the lanePick split
  };
  heatmaps: HeatmapCells[];                         // every role × side × (all | champion) × phase combination
  games: PlayerPathingGameEntry[];                  // latest first
  provenance: Record<string, Provenance>;
  assumptions: Assumption[];                        // A1, A5, A6, A9, A10, A11, A12, A13
}

export interface PlayerPathingGameEntry {
  id: string; date: string; patch: string; opponent: string; side: Side; result: "win" | "loss";
  champion: string; role: Role; roleMethod: string; durationSec: number;
  deaths: number; recalls: number; controlWards: number;
  laneOpponentChampion: string | null;
  lanePick: "first" | "last" | "unknown";
  laneGoldDiff10: number | null;                    // gold vs lane opponent at 10:00 (null if no snapshot within 30 s)
  roams: number | null; rotations: number | null;   // mid laners only (A11)
  file: string;                                     // "games/<gameId>.json", relative to the player folder
}

export interface PlayerPathingGame {
  id: string; playerId: string; date: string; patch: string; opponent: string;
  side: Side; result: "win" | "loss"; champion: string; role: Role; durationSec: number;
  path: PathTuple[];                                // every position GRID recorded (median every 2 s)
  laneOpponent: { champion: string; player: string; path: PathTuple[] } | null;
  deaths: { t: number; x: number | null; y: number | null; respawnSec: number | null;
            killer: string | "execution"; assisters: string[] }[];
  takedowns: { t: number; type: "kill" | "assist"; victim: string; x: number | null; y: number | null }[];
  recalls: number[];                                // seconds the player arrived in base (not respawns)
  controlWards: (MapPoint & { t: number })[];
  objectives: { t: number; kind: "dragon" | "grubs" | "herald" | "baron" | "atakhan"; target: string;
                x: number; y: number; takenByTeam: boolean; present: boolean; distance: number | null }[];
  laneDraft: LaneDraft;
  laneGoldDiff10: number | null;
  /** Mid laners only (null for other roles): roams and lane rotations 1:30–14:00 (A11, docs/mid-roams.md). */
  roams: MidRoams | null;
  /** Mid laners only: why this mid roamed as much as they did (docs/mid-analyzer.md). Null if not computed. */
  roamBreakdown: RoamBreakdown | null;
  /** Mid laners only: objective races and forward position (A12, docs/mid-analyzer.md pattern 2). */
  priority: MidPriority | null;
  /** Mid and jungler files: this team's mid-jungle duo play (A13, docs/mid-analyzer.md pattern 3). */
  duo: Duo | null;
  provenance: Record<string, Provenance>;
}

export interface Duo {
  mid: string; jungler: string;
  trips: { t0: number; t1: number; area: string; x: number; y: number;
           outcome: "takedown" | "trade" | "objective" | "died" | "nothing" }[];
  sideGanks: number; sideGanksMidJoined: number;      // jungler's top/bot ganks before 14:00, and how many the mid joined
  skirmishes: { t0: number; t1: number; x: number; y: number; area: string; ourDuoThere: true;
                theirDuoThere: boolean; ourKills: number; theirKills: number }[];   // only ones our duo was in
  duoGoldDiff10: number | null;                        // (mid + jungler) gold vs theirs at 10:00, event
}

export interface MidPriority {
  objectives: {
    objective: "scuttle" | "drake" | "grubs" | "herald";       // first of each
    spawnT: number;                                 // GRID spawn event (game seconds)
    myArrival: number | null; opponentArrival: number | null;  // within 2,500 units, spawn-60 s .. kill (or +90 s)
    first: "us" | "them" | "same time" | "only us" | "only them" | "neither";
    leadSec: number | null;                         // positive = we arrived first by this much
    takenBy: "us" | "them" | "none";                // event
    scuttleSide: "top" | "bot" | null;
  }[];
  forward: { meanUnits: number; vsOpponentUnits: number; aheadShare: number; samples: number } | null;   // 1:30-8:00
}

export interface RoamBreakdown {
  observed: number;                                 // roams this game
  expected: number;                                 // league average + all parts
  league_average: number;                           // for this era
  parts: { part: "lane state at 8:00" | "player" | "champion" | "lane opponent's champion" | "this specific pair";
           level: string; effect: number; ci95: [number, number]; games: number;
           clear: boolean }[];                      // clear = interval excludes 0, |effect| >= 0.1, and measurable at all
  verdict: string;                                  // e.g. "mostly the champion (-0.27 roams/game)"
  game_specific: string | null;                     // set when the game is >= 1 roam from expected
}

export interface MidRoams {
  lanedMid: boolean;                                // false = lane-swap game, no trips detected
  trips: {
    t0: number; t1: number;                         // left lane / came back (game seconds)
    kind: "roam" | "rotation";
    destination: string;                            // "Top lane", "Bot lane", "Dragon pit", "Baron pit", "Top river", ...
    x: number; y: number;                           // farthest point reached
    start: "walked" | "fast move (e.g. Teleport)";
    outcome: "takedown" | "trade" | "team kill" | "objective" | "died" | "no kill or objective";
    objective: string | null;
    goldDelta: number | null;                       // change in gold lead vs lane opponent over the trip (+15 s)
    laneOpponent: "followed to same side" | "stayed mid" | "roamed elsewhere" | "recalled" | "dead" | "unknown";
  }[];
}

export interface LaneDraft {
  myChampion: string;
  opponentChampion: string | null;
  myPick: number | null;                            // 1..10: position among the game's 10 picks
  opponentPick: number | null;
  /** True = this player locked in after the lane opponent. That's the ORDER only: a later pick may be a counter,
   *  a flex or a comfort pick, and the feed can't say which. Show it as "picked after lane opponent (likely counter)". */
  pickedAfterOpponent: boolean | null;
  teamHadFirstPick: boolean;
  picks: { n: number; team: "us" | "them"; champion: string }[];     // full pick order
  bans: { team: "us" | "them"; champion: string }[];
}
```

## Provenance (what to tag in the UI)

| Field | Source | Assumptions |
|---|---|---|
| `path`, `laneOpponent.path` | event | (lane opponent's role: A1) |
| `deaths`, `takedowns` | event | |
| `objectives` (time, place, which team took it) | event | |
| `objectives[].present` | derived | A10: alive and within 2,000 units of the kill |
| `recalls` | derived | A5: arrived in base after 1:30, no death in the previous 5 s |
| `controlWards` | derived | A6: Control Ward left the inventory outside the fountain = placed at the player's position (±600 units). Other ward types aren't in the feed |
| `heatmaps` | derived | A9: position held up to 20 s after the last snapshot; dead time and longer gaps excluded (93–95% of game time is covered) |
| `role` | derived | A1 |
| `laneDraft` (pick order, bans) | event | A1 (which pick is the *lane* opponent) |
| `laneGoldDiff10` | event | A1 |
| `roams` (mid laners) | derived | A11 (+ A1); outcome kills/objectives and gold are events |
| `roamBreakdown` (mid laners) | derived | A11 (+ A1); statistical split, association not proof |
| `priority` (mid laners) | derived | A12 (+ A1); spawn times and `takenBy` are events |
| `duo` (mid and jungler) | derived | A13 (+ A4 ganks, A9, A1); kills and gold are events |

Every file also carries this table as `provenance`, and `index.json` includes the assumption texts.

## Notes for drawing

- **Paths:** draw samples in order but **don't connect points more than ~20 s or ~1,500 units/s apart**: those are
  recalls, deaths, Teleports or long gaps without a position (A9). Never interpolate across them.
- **Heatmaps:** cell `(ix, iy)` covers x ∈ [ix, ix+1) × 14870/48 and y likewise, with y up. Normalise by `seconds`
  (or by `games`) to compare players or champions.
- **Small samples:** show `games` next to any champion-filtered heatmap; a 3-game heatmap is a sketch, not a habit.
- **Counter-pick context:** show `laneDraft` and `laneGoldDiff10` next to every heatmap and game, and offer the
  `lanePick` split ("picked first" vs "picked after lane opponent"). Across all pro games, picking after the lane
  opponent does **not** win more lane gold on average (`docs/draft-matchups.md`), so present it as context,
  not as an explanation on its own.
- **Roams:** draw each trip from the path between `t0` and `t1`, mark `kind` (roam vs rotation) differently, and
  show `outcome` and the lane opponent's response. Rotations are team lane swaps, not plays.
- **Side matters:** blue and red laning heatmaps are mirror-ish images; compare sides separately, as the export does.
