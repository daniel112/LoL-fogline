/**
 * Domain types for the fogline web app. The UI only ever reads these shapes, so a data source
 * (sample data today, pipeline JSON later) just has to produce them.
 *
 * Provenance follows the pipeline's rule: every number says whether GRID recorded it ("event")
 * or fogline inferred it ("derived"), and derived numbers list the assumption ids they rest on
 * (see `Assumption`, mirrored from pipeline/fogline/profile.py ASSUMPTIONS).
 */

export type Side = "blue" | "red";
export type Role = "top" | "jungle" | "mid" | "bot" | "support";
export type MetricSource = "event" | "derived";

export interface Provenance {
  source: MetricSource;
  /** Assumption ids, e.g. ["A2", "A3"]. Empty for event metrics. */
  assumptions: string[];
}

/** A count out of a total, like the pipeline's {k, n, rate, ci}. */
export interface Rate extends Provenance {
  k: number;
  n: number;
  /** 95% interval as fractions, when the source provides one. */
  ci?: [number, number];
  /** False when the sample is too small to report a rate with confidence. */
  reportable?: boolean;
}

export interface Assumption {
  id: string;
  /** Plain-language name, e.g. "How roles are worked out". Show this, not the id. */
  name: string;
  /** One or two plain sentences for tooltips (profile.PLAIN). */
  text: string;
  /** Full method text for a "details" view or the docs (profile.ASSUMPTIONS). */
  detail?: string;
  /** Plain sentence on the measured check ("Checked: …"), when one exists. */
  measuredAccuracy?: string | null;
}

export interface WinLoss {
  wins: number;
  losses: number;
}

export interface SeasonRecord {
  label: string;
  isTotal: boolean;
  overall: WinLoss;
  bySide: Record<Side, WinLoss>;
}

export interface TeamBrand {
  color: string;
  logoUrl: string;
  /** How to draw the logo on the colour. */
  logo: "white" | "black" | "original";
  /** "logo" = the logo's main colour; "hand" = picked by hand (black, white or many-coloured logo). */
  colorBasis: "logo" | "hand";
}
export interface TeamSummary {
  id: string;
  name: string;
  tag: string;
  league: string;
  /** Brand colour for the team badge (hex). */
  color: string;
  logoUrl?: string;
  /** Official logo (LoL Esports) and brand colour, for team banners. */
  brand?: TeamBrand;
  total: WinLoss;
  /** ISO time of the team's latest game in the data. */
  lastGame?: string;
}

export interface ChampionRecord {
  champion: string;
  games: number;
  wins: number;
  /** Same counts split by the side his team played on. Missing in sample data and older exports. */
  bySide?: Record<Side, { games: number; wins: number }>;
}

export type PatternKind =
  | "jungle-first-clear"
  | "jungle-objectives"
  | "mid-roams"
  | "mid-priority"
  | "control-wards"
  | "mid-jungle-duo"
  | "bot-lane-matchup"
  | "bot-first-back"
  | "bot-dragon-setup"
  | "top-lane-matchup"
  | "top-teleport"
  | "top-side-lane"
  | "support-roams"
  | "support-vision"
  | "support-fights";

/** The one-line result of an analysed Fog Read, shown in the player's "At a glance" summary. */
export interface PatternGlance {
  /** The key finding, e.g. "Full-clears in 54% of games". */
  headline: string;
  /** Supporting detail: timings, splits. */
  detail?: string;
  /** What to do about it. */
  counter?: string;
  provenance: Provenance;
  /** True while the finding is made-up sample content. */
  sample?: boolean;
}

export interface PatternLink {
  id: string;
  title: string;
  summary: string;
  /** Set when a detail page exists for this pattern. */
  kind?: PatternKind;
  /** Set once the read is analysed; without it the summary shows a placeholder. */
  glance?: PatternGlance;
  /** When the detail page belongs to another player (e.g. a jungler's link to his mid's duo page). */
  targetPlayerId?: string;
}

export interface PlayerProfile {
  id: string;
  teamId: string;
  handle: string;
  role: Role;
  /** GRID has no role field, so roles are inferred (assumption A1). */
  roleProvenance?: Provenance & {
    method?: string;
    confidence?: string;
    /** Ready-made sentence on how THIS player's role was worked out, e.g. "Vulcan carried the Support Quest item…". */
    explanation?: string;
    gamesByMethod?: { roleItem: number; roleItemsAndPosition: number; positionAndFarm: number };
  };
  /** In the team's most recent game. Missing (sample data) counts as a starter. */
  starter?: boolean;
  /** Games he played for this team in the data. */
  gamesForTeam?: number;
  /** Start time of his latest game for this team (ISO, UTC). */
  lastGame?: string;
  imageUrl?: string;
  champions: ChampionRecord[];
  /** Empty = use the default patterns for the role (src/lib/patterns.ts). */
  patterns: PatternLink[];
}

export type Confidence = "strong" | "moderate" | "weak";

export interface SideGapDriver {
  id: string;
  title: string;
  shortLabel: string;
  detail: string;
  /** How often the pattern happens on each side. */
  frequency: Record<Side, Rate>;
  winRateWith: Rate;
  winRateWithout: Rate;
  /** Win-rate points of the side gap this pattern accounts for. */
  points: number;
  confidence: Confidence;
  counter: string;
  /** "candidate" passes the full bar; "weak" is the closest pattern that misses it (p < 0.25), a lead to check. */
  tier?: "candidate" | "weak";
  /** "outcomes" = early results (gold leads, first blood, objectives): they show how the gap appears, not why. */
  layer?: "draft" | "actions" | "outcomes";
  /** The pattern's 0–100 score behind `confidence`; null for weak-tier patterns. */
  confidenceScore?: number | null;
}

/** Something the team does differently by side, whether or not it goes with winning. Scouting info, not a reason. */
export interface SideTendency {
  id: string;
  title: string;
  shortLabel: string;
  moreOn: Side;
  frequency: Record<Side, Rate>;
  sideP: number;
  sideQ: number | null;
  /** sideP in plain words: under 0.01 "very clear", 0.05 "clear", 0.1 "likely". The UI shows this, never p or q. */
  clarity?: "very clear" | "clear" | "likely";
  linkedToWinning: boolean;
  /** League rates on each side (same events, games without this team), as fractions. */
  league: Record<Side, number | null>;
  layer: "draft" | "actions" | "outcomes";
}

export interface SideGapScore {
  score: number;
  band: "High" | "Medium" | "Low";
  breakdown: { criterion: string; points: number; max: number }[];
}

export type SideGapEra = "2025" | "2026";

export interface SideGap {
  winRate: Record<Side, Rate>;
  drivers: SideGapDriver[];
  /** False when the reasons behind the gap haven't been analysed for this team yet. */
  analysed?: boolean;
  /** How sure the gap itself is real (0–100, with its breakdown). */
  gapConfidence?: SideGapScore;
  /** League baseline: how often blue side wins in the same events, games without this team. */
  leagueBlueWinRate?: Rate;
  /** Plain explanation when the gap could be chance, nothing explains it, or the drivers need a caveat. */
  note?: string;
  tendencies?: SideTendency[];
  /** The same analysis for one season at a time; the top level is all games. */
  eras?: Partial<Record<SideGapEra, Omit<SideGap, "eras">>>;
}

export interface TeamScouting {
  team: TeamSummary;
  records: SeasonRecord[];
  sideGap: SideGap;
  players: PlayerProfile[];
  assumptions: Assumption[];
  /** Teamfight headline for the team page, when the team has a teamfight export (v1: Cloud9 only). */
  teamfights?: TeamfightGlance;
}

/* ---------- Jungle: first clear ---------- */

export type OpeningType = "full-clear" | "level-3-gank" | "invade" | "other";

export interface Opening {
  type: OpeningType;
  share: Rate & { baseline?: number | null; notable?: boolean | null; direction?: "higher" | "lower" | null };
  winRate: Rate;
}

export interface TimingStat extends Provenance {
  id: string;
  label: string;
  detail: string;
  value: string;
}

export interface Insight {
  text: string;
  provenance: Provenance;
}

export interface FirstClearSummary {
  games: number;
  openings: Opening[];
  timings: TimingStat[];
  insights: Insight[];
  counters: string[];
  /** One side's first clears (side scopes only): starts and ends that add up to 100%, and the paths from each main start. */
  clearMap?: ClearMap | null;
}

/** A first-clear stop: a camp, a trip to base, or the gank that ends the clear. Ids: "krugs", "enemy:wolves", "back", "gank:mid". */
export interface ClearStop {
  id: string;
  camp?: CampId;
  owner: "own" | "enemy" | "neutral";
  kind?: "back" | "gank";
  lane?: "top" | "mid" | "bot";
}

export interface ClearGroup extends Provenance {
  start: string;
  title: string;
  share: Rate;
  nodes: ClearStop[];
  /** The common path to the end of the clear: at each step what most of the games still on it do next, until as many
   * end as go on. k = games that follow all of it, exact = games whose whole route is it, stepsK = games still on it
   * at each step. */
  common: { path: string[]; k: number; exact: number; stepsK?: number[] };
  ends: { id: string; k: number }[];
  /** Games in this group with a back during the clear. */
  resets: number;
  /** Median time of his first back and first gank in these games (derived). */
  firstBack: string;
  firstGank: string | null;
}

export interface ClearMap extends Provenance {
  games: number;
  starts: { id: string; k: number }[];
  ends: { id: string; k: number }[];
  resets: Rate;
  groups: ClearGroup[];
}

export type CampId =
  | "blue-buff"
  | "gromp"
  | "wolves"
  | "raptors"
  | "red-buff"
  | "krugs"
  | "scuttle-top"
  | "scuttle-bot";

export interface RouteStop {
  camp: CampId;
  /** Whose camp, from the jungler's point of view. Routes are drawn for a blue-side jungler. */
  owner: "own" | "enemy" | "neutral";
}

export interface RoutePattern extends Provenance {
  id: string;
  title: string;
  opening: OpeningType;
  share: Rate;
  stops: RouteStop[];
  note: string;
}

/** Summoner's Rift game units (0..14870), origin bottom-left, as in GRID. */
export interface MapPoint {
  x: number;
  y: number;
}

export interface PathSample extends MapPoint {
  /** Game time in seconds. */
  t: number;
}

export interface CampClear extends MapPoint {
  t: number;
  camp: CampId;
  enemy: boolean;
}

export interface GankEvent extends MapPoint {
  t: number;
  lane: "top" | "mid" | "bot";
  withKill: boolean;
  outcome: string;
}

export interface WardEvent extends MapPoint {
  t: number;
}

export interface ObjectiveEvent extends MapPoint {
  t: number;
  kind: "dragon" | "grubs" | "herald" | "baron" | "atakhan";
  taken: boolean;
  detail: string;
}

export interface JungleGame {
  id: string;
  /** ISO date. */
  date: string;
  opponent: string;
  side: Side;
  result: "win" | "loss";
  champion: string;
  durationSec: number;
  opening: OpeningType;
  /** The whole first clear as text, e.g. "Raptors → Krugs → Base (1:57) → Gromp → Gank mid 3:36". */
  route?: string;
  /** When he first went back (seconds). */
  firstBack?: number | null;
  /** When the first clear ended (seconds): his first gank, his second rotation or 5:30; backs don't end it. */
  clearEnd?: number | null;
  enemyChampion?: string | null;
  /** Per-game pathing file (pathing-export). When set, path/wards/objectives load from it on demand. */
  pathingFile?: string | null;
  path: PathSample[];
  enemyJungler?: { champion: string; path: PathSample[] };
  firstClear: CampClear[];
  ganks: GankEvent[];
  wards: WardEvent[];
  objectives: ObjectiveEvent[];
}

export type SideScope = "all" | Side;

export interface JungleFirstClear {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopes: Record<SideScope, FirstClearSummary>;
  /** Older exports and the sample only; the page now uses scopes.<side>.clearMap. */
  routes?: RoutePattern[];
  /** Latest first. */
  games: JungleGame[];
  assumptions: Assumption[];
  /** True when the analysis below the header is made-up sample content. */
  sample?: boolean;
  scopeNote?: string;
  /** "Is it him or his champions?" from the jungle matchup model (generated/jungle_matchups.json). */
  habits?: Habit[];
}

/* ---------- Mid: roams (Fog Read, docs/mid-analyzer.md, A11) ---------- */

/** A per-game average with a 95% interval, against the league's average. */
export interface MeanStat {
  value: number | null;
  n: number;
  ci: [number, number] | null;
  league: number | null;
  /** True when the league average is outside the interval and n >= 8. */
  notable: boolean;
  direction: "higher" | "lower" | null;
}

/** Share of roams with some property, with its interval, against the league share. */
export interface ShareStat {
  label: string;
  k: number;
  n: number;
  ci: [number, number];
  reportable: boolean;
  notable?: boolean;
  direction?: "higher" | "lower" | null;
  league: number | null;
}

export interface TimeStat {
  n: number;
  median?: number;
  p25?: number;
  p75?: number;
  leagueMedian?: number | null;
}

export interface MidRoamScope {
  games: number;
  roamsPerGame: MeanStat;
  roamsBefore8PerGame: MeanStat;
  rotationsPerGame: MeanStat;
  firstRoam: TimeStat;
  roams: number;
  destinations: ShareStat[];
  outcomes: ShareStat[];
  laneOpponent: ShareStat[];
  fastMoveStarts: { k: number; n: number; ci: [number, number]; baseline?: { rate: number | null } };
  goldPerRoam: TimeStat;
  provenance: Provenance;
}

export interface ModelEffect {
  level: string;
  games: number;
  effect: number;
  ci95: [number, number];
  clear: boolean;
}

export interface MidRoamGame {
  id: string;
  date: string;
  opponent: string | null;
  side: Side;
  result: "win" | "loss";
  champion: string;
  opponentChampion: string | null;
  pickedAfterOpponent: boolean | null;
  goldDiff10: number | null;
  roams: number;
  roamsBefore8: number;
  rotations: number;
  firstRoam: number | null;
  /** Path to the per-game pathing file under data/, when exported (pathing-export). */
  pathingFile: string | null;
  expectedRoams: number | null;
  verdict: string | null;
}

export interface MidRoamTrip {
  gameId: string;
  t0: number;
  t1: number;
  kind: "roam" | "rotation";
  destination: string;
  x: number;
  y: number;
  outcome: string;
  goldDelta: number | null;
  laneOpponent: string;
  start: string;
}

export interface MidRoamSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, MidRoamScope>;
  model: {
    leagueAverage: number;
    spread: Record<string, number>;
    player: ModelEffect | null;
    champions: (ModelEffect & { playerGames: number })[];
    laneState: ModelEffect[];
    opponentMeasurable: boolean;
    provenance: Provenance;
  } | null;
  /** Latest first. */
  games: MidRoamGame[];
  trips: MidRoamTrip[];
  hasPathing: boolean;
  assumptions: Assumption[];
}

/** One game from pathing-export (docs/data-contract-pathing.md); only the fields the mid page uses. */
export interface PathingGame {
  controlWards?: { t: number; x: number; y: number }[];
  objectives?: { t: number; kind: "dragon" | "grubs" | "herald" | "baron" | "atakhan"; target: string; x: number; y: number; takenByTeam: boolean; present: boolean }[];
  id: string;
  champion: string;
  durationSec: number;
  path: [number, number, number][];
  laneOpponent: { champion: string; player: string; path: [number, number, number][] } | null;
  roams: { lanedMid: boolean; trips: (Omit<MidRoamTrip, "gameId"> & { objective: string | null })[] } | null;
  roamBreakdown: {
    observed: number;
    expected: number;
    league_average: number;
    parts: { part: string; level: string; effect: number; ci95: [number, number]; games: number; clear: boolean }[];
    verdict: string;
    game_specific: string | null;
  } | null;
  laneGoldDiff10: number | null;
}

/* ---------- Mid: Control Ward placements (Fog Read; purchases are events, placements derived under A6) ---------- */

export interface TimingBucket {
  /** Seconds; `to` null = this time and later. */
  from: number;
  to: number | null;
  k: number;
  n: number;
  league: number | null;
}

export interface WardPlacement {
  t: number;
  x: number;
  y: number;
  /** Map area, from his side's point of view (own / enemy jungle). */
  zone: string;
}

export interface ControlWardScope {
  games: number;
  boughtPerGame: MeanStat;
  placedPerGame: MeanStat;
  firstBuy: TimeStat;
  firstPlacement: TimeStat;
  buyTiming: TimingBucket[];
  placeTiming: TimingBucket[];
  zones: ShareStat[];
  provenance: { bought: Provenance; placed: Provenance };
}

export interface ControlWardGame {
  id: string;
  date: string;
  opponent: string;
  side: Side;
  result: "win" | "loss";
  champion: string;
  durationSec: number;
  /** Purchase times (event). */
  bought: number[];
  /** Inferred placements (A6). */
  placed: WardPlacement[];
  pathingFile: string | null;
}

export interface ControlWardSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, ControlWardScope>;
  /** Latest first. */
  games: ControlWardGame[];
  placements: (WardPlacement & { gameId: string })[];
  assumptions: Assumption[];
}

/* ---------- Mid–jungle 2v2 (Fog Read; docs/mid-analyzer.md pattern 3, A13) ---------- */

export interface DuoScope {
  games: number;
  tripsPerGame: MeanStat;
  skirmishesPerGame: MeanStat;
  skirmishNetKillsPerGame: MeanStat;
  duoGold10: MeanStat;
  /** Share of the jungler's top/bot ganks the mid joined. */
  gankJoin: Omit<ShareStat, "label">;
  /** Early 2v2s (both duos present): k = won, plus lost; the rest were even. */
  twoVsTwo: Omit<ShareStat, "label"> & { lost: number };
  tripOutcomes: ShareStat[];
  tripAreas: ShareStat[];
  provenance: { trips: Provenance; ganks: Provenance; skirmishes: Provenance; gold: Provenance };
}

export interface DuoPartner {
  id: string;
  handle: string;
  imageUrl?: string;
  games: number;
  tripsPerGame: number;
  twoVsTwo: { won: number; lost: number; n: number };
  gankJoin: { k: number; n: number };
}

/** Every player's positions 1:30–14:00 in one game (snapshots, event data), one sample per 2 s. */
export interface GamePositions {
  gameId: string;
  /** Every death 1:30–14:00 (kill events): where the victim died, and seconds until he respawned. */
  deaths?: { t: number; id: string; champion: string; side: Side; x: number; y: number; respawn: number | null }[];
  players: { id: string; champion: string; side: Side; role: string | null; path: [number, number, number][] }[];
}

export interface DuoGame {
  id: string;
  /** Everyone's positions for the game view (`GamePositions`), loaded when the game is opened. */
  positionsFile?: string | null;
  date: string;
  opponent: string;
  side: Side;
  result: "win" | "loss";
  champion: string;
  jungler: string;
  junglerId: string;
  junglerChampion: string;
  trips: number;
  twoVsTwo: { won: number; lost: number };
  gankJoin: { k: number; n: number };
  duoGold10: number | null;
  pathingFile: string | null;
  junglerPathingFile: string | null;
}

export interface DuoTrip {
  gameId: string;
  t0: number;
  t1: number;
  x: number;
  y: number;
  area: string;
  outcome: "takedown" | "trade" | "objective" | "died" | "nothing";
  jungler: string;
}

export interface DuoSkirmish {
  gameId: string;
  t: number;
  x: number;
  y: number;
  area: string;
  /** Both teams' mid + jungler were there. */
  twoVsTwo: boolean;
  ourKills: number;
  theirKills: number;
  result: "won" | "lost" | "even";
}

export interface DuoSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  /** The jungler he played with most. */
  partner: DuoPartner | null;
  partners: DuoPartner[];
  scopeNote: string;
  scopes: Record<SideScope, DuoScope>;
  /** Latest first. */
  games: DuoGame[];
  trips: DuoTrip[];
  skirmishes: DuoSkirmish[];
  assumptions: Assumption[];
}

/** "Contest or trade?" (web_objectives._contest, A25). Numbers edge = his team's players near the pit when it died
 *  minus theirs (drakes, grubs, Herald, Baron, Atakhan); per-game averages, intervals over games. */
export interface ContestRead {
  objectives: number;
  games: number;
  edge: MeanStat;
  /** Same, in his team's wins vs the league's wins, and losses vs losses (the edge goes with winning). */
  edgeWins: MeanStat;
  edgeLosses: MeanStat;
  /** Share of objectives where his team had fewer players near the pit when it died. */
  outnumbered: ShareStat;
  /** His team's Control Wards near the pit per objective (A6). */
  wards: MeanStat;
  /** League: when both teams had someone at the pit, takes by the side with more / even / fewer players; and at even numbers with more Control Wards. */
  leagueTakeBy: Record<"more" | "even" | "fewer" | "evenMoreWards", { k: number; n: number }>;
  verdict: "trade" | "contest" | "lean trade" | "lean contest" | "neutral";
  basis: "numbers" | "wards" | null;
  provenance: Provenance;
}

/** Jungle "Objective setup" Fog Read (pipeline/fogline/web_objectives.py; assumption A14). */
/** Early: scuttle, drakes before 20:00, grubs, Herald. Late: drakes from 20:00 (Elder left out), every Baron, Atakhan. */
export type EarlyObjective = "scuttle" | "drake" | "grubs" | "herald" | "drake_late" | "baron" | "atakhan";

export interface ObjectiveSetupBlock {
  /** Jungler-objective rows (one per early objective spawn in his games). */
  spawns: number;
  /** At the pit (within 1,500 units) by the time it spawned. Derived (A14). */
  inPosition: ShareStat;
  /** Arrival relative to the spawn, seconds (negative = before it spawned); only spawns he reached. */
  arrival: { n: number; median?: number; p25?: number; p75?: number; leagueMedian?: number | null };
  /** Got there before the enemy jungler, among spawns where at least one jungler came. Baseline 50%. */
  racesWon: ShareStat;
  /** His team took it, among objectives that were taken. Event. */
  taken: ShareStat;
  takenWhenFirst: ShareStat;
  takenWhenSecond: ShareStat;
  /** He landed the last hit, among his team's takes. Event. */
  lastHit: ShareStat;
  /** The enemy jungler was at the pit when his team took it. Derived. */
  contested: ShareStat;
  /** Players near the pit at spawn (his team incl. him / the other team). Derived. */
  teamNear: MeanStat;
  oppNear: MeanStat;
  /** Control Wards placed near the pit from 2 min before the spawn until the take (A6). */
  wardsMine: MeanStat;
  wardsTeam: MeanStat;
}

export interface ObjectiveSetupScope extends ObjectiveSetupBlock {
  games: number;
  /** Drakes from 20:00, Baron and Atakhan together (the top-level numbers are the early objectives only). */
  late?: ObjectiveSetupBlock;
  byObjective: (ObjectiveSetupBlock & { objective: EarlyObjective; label: string; phase?: "early" | "late" })[];
  /** "Contest or trade?" (A25), from the objective habits that repeat game to game. */
  contest?: ContestRead;
  /** Which first scuttle he goes to (top / bot), among games where he reached one, vs the league on the same map side. */
  scuttleSide: ShareStat[];
  provenance: { spawn: Provenance; taken: Provenance; arrival: Provenance; wards: Provenance; };
}

export interface ObjectiveSpawn {
  objective: EarlyObjective;
  /** 1st, 2nd… drake of the game; 1 for grubs and Herald. */
  nth: number;
  spawnT: number;
  myArrival: number | null;
  oppArrival: number | null;
  /** "split" = scuttle only: each jungler went to a different scuttle (no race). */
  first: "us" | "them" | "only us" | "only them" | "same time" | "neither" | "split";
  /** Scuttle: the scuttle he went to, and the one the enemy jungler went to (null = didn't reach one).
   *  Atakhan: the river its pit was on that game (both the same). */
  half?: "top" | "bot" | null;
  oppHalf?: "top" | "bot" | null;
  inPosition: boolean;
  teamNear: number;
  oppNear: number;
  takenBy: "us" | "them" | "none";
  killT: number | null;
  lastHit: boolean;
  oppJunglerAtKill: boolean | null;
  wardsMine: number;
  wardsTeam: number;
  wardsOpp: number;
  /** Everyone's position at spawn time (held up to 20 s; missing when dead or not seen). */
  positions: { role: Role; ally: boolean; me: boolean; x: number; y: number }[];
}

export interface ObjectiveSetupGame {
  id: string;
  date: string;
  opponent: string;
  side: Side;
  result: "win" | "loss";
  champion: string | null;
  durationSec: number;
  objectives: ObjectiveSpawn[];
}

export interface ObjectiveSetupSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, ObjectiveSetupScope>;
  /** Latest first. */
  games: ObjectiveSetupGame[];
  assumptions: Assumption[];
}

/* ---------- "Is it him or his champions?" (matchup models, docs/mid-analyzer.md section 4) ---------- */

/** One outcome split into the player's own effect and his champions' effects (any player on that champion). */
export interface Habit {
  outcome: string;
  label: string;
  /** Unit of the effect, e.g. "units", "ganks", "of games" (format "pct": effects are shares, shown as points). */
  unit: string;
  /** Words for the two ends of the axis: [less, more]. */
  axis: [string, string];
  /** "pct": shares, shown as points; "int": whole numbers (gold); "number": two decimals. */
  format: "number" | "pct" | "int";
  /** "even": a difference vs the lane opponent, compared with an even lane (0) rather than the league average. */
  baseline?: "even";
  leagueAverage: number;
  /** The player's effect after champion, lane opponent and side are taken out; null when he isn't in the model. */
  player: ModelEffect | null;
  /** His most played champions (up to 5), each with the effect of that champion for any player. */
  champions: (ModelEffect & { playerGames: number })[];
  provenance: Provenance;
}

/** A scouting recommendation from the role profiles (generated/profiles/*.md). */
export interface Recommendation {
  title: string;
  advice: string;
  evidence: string;
  strength: "strong" | "moderate";
  source: "derived";
  assumptions: string[];
}

/* ---------- Mid: lane priority (Fog Read, docs/mid-analyzer.md, A12) ---------- */

export type MidObjective = "drake" | "grubs" | "herald" | "scuttle";

export interface MidPriorityObjective {
  objective: MidObjective;
  label: string;
  /** Share of spawns he got to (between 60 s before the spawn and the kill). */
  came: ShareStat;
  /** First of the two mids, among spawns at least one mid came to; baseline 50%. */
  racesWon: ShareStat;
  takenWhenFirst: ShareStat;
  takenWhenSecond: ShareStat;
}

export interface MidPriorityScope {
  games: number;
  /** Units further up the mid lane than his lane opponent, 1:30-8:00 (derived, A12). */
  forward: MeanStat;
  /** Percent of 1:30-8:00 snapshots he stands further forward than his lane opponent. */
  aheadShare: MeanStat;
  /** Gold vs his lane opponent at 10:00 (event). */
  goldDiff10: MeanStat;
  /** Drakes, grubs and Herald together. */
  came: ShareStat;
  racesWon: ShareStat;
  byObjective: MidPriorityObjective[];
  provenance: { forward: Provenance; races: Provenance; gold: Provenance; taken: Provenance };
}

export interface MidPriorityGame {
  id: string;
  date: string;
  opponent: string;
  side: "blue" | "red";
  result: "win" | "loss";
  champion: string;
  opponentChampion: string | null;
  forward: number | null;
  aheadShare: number | null;
  goldDiff10: number | null;
  objectives: {
    objective: MidObjective;
    spawnT: number;
    myArrival: number | null;
    oppArrival: number | null;
    /** "us" / "them" = both mids came, who was first; "only us" / "only them"; "neither". */
    first: string;
    takenBy: "us" | "them" | "none";
  }[];
}

export interface MidPrioritySummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, MidPriorityScope>;
  habits: Habit[];
  /** The mid scouting profile's recommendations (roams, priority, duo). */
  recommendations: Recommendation[];
  /** Latest first. */
  games: MidPriorityGame[];
  assumptions: Assumption[];
}

/* ---------- Bot lane (Fog Reads, docs/bot-analyzer.md, A15-A18) ---------- */

/** A k/n rate vs the league (or a fixed 50% for races between the two duos). */
export type BotRate = Omit<ShareStat, "label"> & { label?: string };

export interface BotLaneBlock {
  games: number;
  level2: { won: BotRate; sameTime: BotRate; time: TimeStat; leadSeconds: MeanStat; provenance: Provenance };
  at: { minute: 3 | 6; botGoldDiff: MeanStat; duoGoldDiff: MeanStat; botLevelDiff: MeanStat; supportLevelDiff: MeanStat; provenance: Provenance }[];
  /** CS lead at 3:00 only as a bucket (estimated, A16). */
  csLead3: { bucketSize: number; ahead: BotRate; even: BotRate; behind: BotRate; provenance: Provenance };
  /** GRID's exact stat checkpoint around 6:30. */
  checkpoint: {
    coverage: BotRate;
    time: TimeStat;
    csDiff: MeanStat;
    duoXpDiff: MeanStat;
    botDamageDiff: MeanStat;
    botDamageTakenDiff: MeanStat;
    supportVisionDiff: MeanStat;
    provenance: Provenance;
  };
  early: { firstBotKill: BotRate; kills3: MeanStat; deaths3: MeanStat; kills6: MeanStat; deaths6: MeanStat; plates14: MeanStat; oppPlates14: MeanStat; provenance: Provenance };
  /** Share of 1:30-6:00 positions in the forward part of the lane (A15). */
  forward: { share: MeanStat; oppShare: MeanStat; provenance: Provenance };
}

export interface BotBackBlock {
  games: number;
  time: TimeStat;
  goldEarned: MeanStat;
  afterDeath: BotRate;
  together: BotRate;
  beforeOpponent: BotRate;
  items: { item: string; games: number; share: number }[];
  provenance: Provenance;
  itemsProvenance: Provenance;
}

export interface BotDrakeBlock {
  drake: 1 | 2;
  spawns: number;
  duoArrived: BotRate;
  inPosition: BotRate;
  racesWon: BotRate;
  duoAtTake: BotRate;
  taken: BotRate;
  takenWhenFirst: BotRate;
  takenWhenSecond: BotRate;
  botDistance60: TimeStat;
  botDistanceAtSpawn: TimeStat;
  provenance: Provenance;
  takenProvenance: Provenance;
}

/** His champions into one enemy champion, most played first. */
export type MatchupPick = { champion: string; games: number };

/** His raw lane numbers in a set of games (no adjustment). stats: per metric, a k/n count (rates) or a mean. */
export interface LaneMatchupRaw {
  games: number;
  reportable: boolean;
  wins: number;
  stats: Record<string, { k: number; n: number } | number | null>;
}

/** One enemy laner's champion: his numbers against it, his picks into it, and every other player's (web_matchups.py). */
export interface LaneMatchupRow extends LaneMatchupRaw {
  label: string;
  picks: MatchupPick[];
  /** The same numbers split by his champion (most played first). */
  byPick: (LaneMatchupRaw & { champion: string })[];
  /** Him vs every other player in the role against this champion (league values leave out his games). Higher = better for him. */
  vsLeague: { games: number; stats: Record<string, BotRate | MeanStat> };
}

export interface LaneMatchups {
  vsChampion: LaneMatchupRow[];
  minGames: number;
  provenance: Provenance;
}

export interface BotBack {
  t: number;
  afterDeath: boolean;
  items: string[];
  oppT?: number | null;
  together?: boolean | null;
}

export interface BotGame {
  id: string;
  date: string;
  opponent: string;
  side: "blue" | "red";
  result: "win" | "loss";
  champion: string;
  support: string | null;
  supportChampion: string | null;
  oppChampion: string | null;
  oppSupportChampion: string | null;
  durationSec: number;
  /** False when the duo didn't lane bot (lane swap): lane numbers left out. */
  laned: boolean;
  level2: { first: string; t: number | null; oppT: number | null } | null;
  botGoldDiff3: number | null;
  botGoldDiff6: number | null;
  duoGoldDiff3: number | null;
  duoGoldDiff6: number | null;
  csLead3: "ahead" | "even" | "behind" | null;
  checkpoint: { t: number; cs: number; oppCs: number; duoXpDiff: number | null } | null;
  kills6: number | null;
  deaths6: number | null;
  firstBotKill: string | null;
  plates14: number | null;
  oppPlates14: number | null;
  firstBack: BotBack | null;
  supportFirstBack: BotBack | null;
  drakes: {
    drake: 1 | 2;
    spawnT: number;
    duoArrival: number | null;
    oppDuoArrival: number | null;
    first: string;
    inPosition: boolean;
    botDistance60: number | null;
    botDistanceAtSpawn: number | null;
    duoAtTake: boolean;
    takenBy: "us" | "them" | "none";
  }[];
}

export interface BotLaneSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, { lane: BotLaneBlock; firstBack: BotBackBlock; supportFirstBack: BotBackBlock; drakes: BotDrakeBlock[] }>;
  matchups: LaneMatchups;
  /** League-wide: how the level-2 race winner and loser compare afterwards. */
  level2Links: { rows: { outcome: string; games: number; won_race: [number, number]; lost_race: [number, number]; p: number | null }[]; note: string };
  /** "Is it him or his champions?" from the bot matchup model (generated/bot_matchups.json); empty without it. */
  habits?: Habit[];
  /** Latest first. */
  games: BotGame[];
  notMeasured: string[];
  assumptions: Assumption[];
}

/* ---------- Top lane (Fog Reads, docs/top-analyzer.md, A19-A21) ---------- */

export interface TopLaneBlock {
  games: number;
  at: { minute: 3 | 6 | 10; goldDiff: MeanStat; levelDiff: MeanStat; provenance: Provenance }[];
  /** GRID's exact stat checkpoint around 6:30. */
  checkpoint: { coverage: BotRate; time: TimeStat; csDiff: MeanStat; xpDiff: MeanStat; damageDiff: MeanStat; provenance: Provenance };
  /** Before 14:00. diesFirst: of the two top laners, he's the first to die (vs an even 50%). */
  fights: { soloKills: MeanStat; soloDeaths: MeanStat; kills: MeanStat; deaths: MeanStat; deathsJungler: MeanStat; diesFirst: BotRate; provenance: Provenance };
  /** Jungle ganks on top lane before 14:00 (A4). */
  ganks: { enemy: MeanStat; enemyWithKill: MeanStat; own: MeanStat; provenance: Provenance };
  /** towerLostFirst: his top outer tower falls before the enemy's (vs an even 50%). */
  structures: { plates: MeanStat; oppPlates: MeanStat; towerLostFirst: BotRate; provenance: Provenance };
  forward: { share: MeanStat; oppShare: MeanStat; provenance: Provenance };
}

export interface TopTeleportBlock {
  games: number;
  /** Map Teleports worth it (takedown, trade or objective within 30 s), split by where they landed; league = every
   * top laner's Teleports to the same place. Missing in older exports. */
  paidOffBy?: (BotRate & { label: string })[];
  perGame: MeanStat;
  before14PerGame: MeanStat;
  awayPerGame: MeanStat;
  /** Time of each game's first Teleport. */
  first: TimeStat;
  fromBase: BotRate;
  away: BotRate;
  /** Among Teleports landing away from top lane. */
  destinations: ShareStat[];
  outcomes: ShareStat[];
  paidOff: BotRate;
  died: BotRate;
  /** Drakes taken before 25:00 (events) vs his map Teleports landing in the `window` seconds before the take (A20). */
  drakes?: {
    window: number;
    /** Share of drakes he Teleported in for. */
    withTp: BotRate;
    /** Share of his map Teleports that were for a drake. */
    tpsForDrake: BotRate;
    /** His team took the drake: when he Teleported in / when he didn't. */
    takenWithTp: BotRate;
    takenWithoutTp: BotRate;
  };
  provenance: Provenance;
  outcomeProvenance: Provenance;
}

/** Shares of his alive time 14:00-25:00 (0-1), per game; structuresNear is a per-game count. */
export interface TopSideBlock {
  games: number;
  sideLane: MeanStat;
  alone: MeanStat;
  grouped: MeanStat;
  enemyHalf: MeanStat;
  top: MeanStat;
  bot: MeanStat;
  structuresNear: MeanStat;
  provenance: Provenance;
  checkProvenance: Provenance;
}

export interface TopTeleport extends MapPoint {
  t: number;
  fromX: number;
  fromY: number;
  fromBase: boolean;
  dest: string;
  outcome: "takedown" | "trade" | "objective" | "died" | "nothing";
}

export interface TopGame {
  id: string;
  date: string;
  opponent: string;
  side: "blue" | "red";
  result: "win" | "loss";
  champion: string;
  oppChampion: string | null;
  durationSec: number;
  /** False when a top laner didn't lane top (lane swap): lane numbers left out. */
  laned: boolean;
  goldDiff3: number | null;
  goldDiff6: number | null;
  goldDiff10: number | null;
  checkpoint: { t: number; cs: number; oppCs: number } | null;
  soloKills: number | null;
  soloDeaths: number | null;
  deaths: number | null;
  deathsJungler: number | null;
  enemyJgGanks: number | null;
  plates: number | null;
  oppPlates: number | null;
  firstTower: "us" | "them" | null;
  teleports: TopTeleport[];
  sideLane: { sideLane: number; alone: number; grouped: number; enemyHalf: number } | null;
}

export interface TopLaneSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, { lane: TopLaneBlock; teleport: TopTeleportBlock; side: TopSideBlock }>;
  matchups: LaneMatchups;
  /** "Is it him or his champions?" from the top matchup model (generated/top_matchups.json); empty without it. */
  habits?: Habit[];
  /** Latest first. */
  games: TopGame[];
  notMeasured: string[];
  assumptions: Assumption[];
}

/* ---------- Support (Fog Reads, docs/support-analyzer.md, A22-A23) ---------- */

export interface SupportRoamBlock {
  games: number;
  perGame: MeanStat;
  before8PerGame: MeanStat;
  /** Trips to drake / bot river: counted apart, not roams. */
  riverTripsPerGame: MeanStat;
  first: TimeStat;
  /** Shares among roams. */
  destinations: ShareStat[];
  outcomes: ShareStat[];
  paidOff: BotRate;
  died: BotRate;
  withJungler: BotRate;
  adcAlone: BotRate;
  enemyHalf: BotRate;
  /** Roams by when they started (1:30–6:00, 6:00–10:00, 10:00–14:00), as on the mid roams page. */
  windows: { id: "early" | "mid" | "late"; label: string; perGame: MeanStat; paidOff: BotRate; died: BotRate }[];
  provenance: Provenance;
  outcomeProvenance: Provenance;
}

export interface SupportVisionBlock {
  games: number;
  bought: MeanStat;
  firstBuy: TimeStat;
  placed: MeanStat;
  enemyHalf: MeanStat;
  river: MeanStat;
  /** Control Wards within 3,000 units of the pit in the 2 minutes before drakes 1 and 2. */
  drake: { drake: 1 | 2; his: MeanStat; opp: MeanStat; any: BotRate }[];
  oracleStart: BotRate;
  visionDiff: { checkpoint: string; diff: MeanStat; time: TimeStat }[];
  /** Share of his Control Ward placements (whole game, A6) per map area, with the league's. */
  zones: ShareStat[];
  provenance: Provenance;
  placedProvenance: Provenance;
}

export interface SupportFightsBlock {
  games: number;
  killParticipation: BotRate;
  takedowns: MeanStat;
  deaths: MeanStat;
  caughtAlone: MeanStat;
  /** takedown = he's in it; team = his team without him; victim = he died; enemy = enemy got it on someone else. */
  firstBlood: ShareStat[];
  provenance: Provenance;
  caughtProvenance: Provenance;
}

export interface SupportRoam extends MapPoint {
  t0: number;
  t1: number;
  dest: string;
  withJungler: boolean;
  adcAlone: boolean;
  outcome: "takedown" | "trade" | "objective" | "died" | "nothing";
}

export interface SupportGame {
  id: string;
  date: string;
  opponent: string;
  side: "blue" | "red";
  result: "win" | "loss";
  champion: string;
  adcChampion: string | null;
  oppChampion: string | null;
  durationSec: number;
  /** Every trip out of bot lane, drake / bot river included. */
  roams: SupportRoam[];
  controlWards: { bought: number; placed: number; firstBuy: number | null; drake1: number | null; drake2: number | null };
  oracleStart: boolean;
  /** Vision score minus the enemy support's at ~6:30 and ~13:00. */
  visionDiff: [number | null, number | null];
  takedowns: number;
  teamKills: number;
  deaths: number;
  caughtAlone: number;
  firstBlood: "takedown" | "team" | "victim" | "enemy" | null;
}

/** Raw totals / averages per champion, no adjustment; greyed under `minGames`. */

export interface SupportSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<SideScope, { roams: SupportRoamBlock; vision: SupportVisionBlock; fights: SupportFightsBlock }>;
  /** Latest first. */
  games: SupportGame[];
  /** By his champion and by the enemy support's champion, all sides. */
  matchups: LaneMatchups;
  /** "Is it him or his champions?" from the support matchup model (generated/support_matchups.json). */
  habits: Habit[];
  /** Every inferred Control Ward placement (A6), whole game, all his games. */
  placements: (WardPlacement & { gameId: string })[];
  notMeasured: string[];
  assumptions: Assumption[];
}

/* ---------- Teamfights (docs/teamfights.md, v1) ---------- */

/** A rate with its 95% interval and the league's rate over every team's teamfights. */
export interface TeamfightRate {
  k: number;
  n: number;
  lo: number;
  hi: number;
  league: number;
  /** Set when n >= 8 and the interval excludes the league. */
  clear: "above" | "below" | null;
  provenance: Provenance;
}

export interface TeamfightGlance {
  teamfights: number;
  games: number;
  perGame: { value: number; league: number; provenance: Provenance };
  winRate: TeamfightRate;
  evenWinRate: TeamfightRate;
}

export type FightResult = "won" | "lost" | "trade";
export type FightSideValue = { us: number; them: number };
export type FightEdge = "us" | "them" | "even";

export interface TeamfightGame {
  id: string;
  date: string;
  patch: string;
  side: Side;
  opponent: string;
  won: boolean;
  duration: number;
  /** Game number in its series. */
  number: number;
}

export interface Teamfight {
  /** "<gameId>:<n>" */
  id: string;
  gameId: string;
  kind: "teamfight" | "skirmish";
  t0: number;
  t1: number;
  firstKill: number;
  pos: MapPoint;
  zone: string;
  /** Coarse "what it was for": Dragon, Elder Dragon, Baron, Atakhan, Herald / Grubs, Towers & base, Scuttle, No objective. */
  group: string;
  result: FightResult;
  kills: FightSideValue;
  present: FightSideValue;
  fightingFor: string | null;
  objective: { name: string; t: number; by: "us" | "them" } | null;
  firstUlt: "us" | "them" | null;
  advantage: {
    numbers: FightSideValue;
    ultsUp: FightSideValue;
    controlWards: FightSideValue;
    lens: FightSideValue;
    networth: FightSideValue;
    visionScore: FightSideValue | null;
    visionAt: number | null;
    goldGain: FightSideValue;
    edge: { numbers: FightEdge; ults: FightEdge; vision: FightEdge; gold: FightEdge };
    better: FightEdge;
  };
  summary: string;
}

export type FightOutcomeTable = Record<string, { n: number; won: number; lost: number; trade: number }>;

/** One average-team baseline: rates over every teamfight appearance in it (each fight once per side). */
export interface TeamfightBaseline {
  /** "LCS", "LTA North / LCS", "all leagues". */
  label: string;
  games: number;
  won: number;
  evenWon: number;
  byGroup: Record<string, number>;
  splits: TeamfightSummary["stats"]["leagueSplits"];
}

export interface TeamfightSummary {
  team: { id: string; name: string };
  /** Average team to compare with: own = the team's league (a side counts in its team's home league; LCS and LTA
   *  North are one league), all = every league; keyed by season ("2026") and "all". */
  baseline: { own: Record<string, TeamfightBaseline>; all: Record<string, TeamfightBaseline> };
  games: TeamfightGame[];
  stats: {
    games: number;
    teamfights: number;
    perGame: TeamfightGlance["perGame"];
    winRate: TeamfightRate;
    evenWinRate: TeamfightRate;
    firstUlt: TeamfightRate;
    conversion: TeamfightRate;
    byNumbers: FightOutcomeTable;
    byPosition: FightOutcomeTable;
    /** League win share per objective group (teamfights, every team's side of each fight). */
    leagueByGroup: Record<string, number>;
    /** Average team's rates per objective group ("All" = every teamfight): win rate by numbers / gold edge and first
     *  ult at the start (us / even / them), and after.won / after.lost = share followed by an objective within 60 s. */
    leagueSplits: Record<string, Partial<Record<"numbers" | "gold" | "firstUlt" | "side" | "after", Record<string, number>>>>;
  };
  fights: Teamfight[];
  caveats: string[];
  provenance: { fight: Provenance; ults: Provenance; advantage: Provenance; objective: Provenance };
}

export interface TeamfightPlayer {
  id: string;
  name: string;
  champion: string;
  role: string | null;
  us: boolean;
  present: boolean;
  presentBy: "died" | "kill" | "assist" | "ult" | "position" | null;
  died: boolean;
  diedAt: number | null;
  takedowns: number;
  ultUsed: boolean;
  ultAt: number | null;
  /** null = not counted (no ult yet tracked for this champion, or a low-cooldown R). */
  ultUp: boolean | null;
  level: number;
  networth: number | null;
  pos: MapPoint | null;
}

export interface TeamfightUlt {
  player: string;
  champion: string;
  us: boolean;
  t: number;
  casts: number;
  kind: "ult" | "spam";
  reach: "normal" | "travel" | "long_range";
  pos: MapPoint | null;
}

/** Everything needed to replay a fight: positions from 30 s before to 20 s after, deaths, and ult timing (A28). */
export interface TeamfightReplay {
  from: number;
  /** 20 s after the fight, or 5 s after the objective it led to (up to 60 s after). */
  to: number;
  /** Every objective taken in the window (event): epic monsters, towers, inhibitors, scuttle. */
  objectives: { t: number; name: string; by: "us" | "them"; pos: MapPoint | null }[];
  /** Every tower and inhibitor at its fixed position; down = [from, until] (until null = for good; inhibitors respawn). */
  structures: { id: string; name: string; owner: "us" | "them"; kind: "turret" | "inhibitor"; pos: MapPoint; down: [number, number | null][] }[];
  /** Epic monsters (events): spawned at `spawn`, taken at `taken` (null = not by the end of the data). */
  monsters: { name: string; pit: "dragon" | "baron" | "atakhan"; spawn: number; taken: number | null; by: "us" | "them" | null; pos: MapPoint | null }[];
  players: Record<
    string,
    {
      /** [t, x, y, alive (1/0)], about every 3 s; one sample either side of the window. */
      samples: [number, number, number, number][];
      /** Death times (event) from a minute before the window to its end. */
      deaths: number[];
      /** Teleports (derived, A20): last seen at `from` at t0, next seen landed at `to` at t1. Travel ults are left out. */
      teleports: { t0: number; t1: number; from: MapPoint; to: MapPoint; fromZone: string }[];
      /** null = not estimated (form swap or low-cooldown R). Ready = level 6 reached and no use within the cooldown. */
      ult: { level6: number | null; cooldown: number; uses: number[] } | null;
    }
  >;
}

export interface TeamfightGameDetail {
  gameId: string;
  fights: Record<string, { players: TeamfightPlayer[]; ults: TeamfightUlt[]; replay: TeamfightReplay }>;
}
