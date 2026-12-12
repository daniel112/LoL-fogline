import type { CampId, MapPoint, PathSample, Side } from "@/data/types";

/**
 * Summoner's Rift geometry, all in GRID game units (origin at the blue-side corner, y up).
 *
 * MAP_FRAME is the area Riot's minimap image (Data Dragon map11.png) covers, the same frame
 * draft-vs uses, so a game position drawn with toView() lands on the right spot of the real map.
 */
export const MAP_FRAME = { min: { x: -120, y: -120 }, max: { x: 14870, y: 14980 } };
/** SVG viewBox size used by every map drawing. */
export const VIEW = 500;
/** Riot's Summoner's Rift minimap, loaded from Data Dragon. The image rarely changes between patches. */
export const DDRAGON_VERSION = "16.23.1";
export const MAP_IMAGE_URL = `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VERSION}/img/map/map11.png`;

const W = MAP_FRAME.max.x - MAP_FRAME.min.x;
const H = MAP_FRAME.max.y - MAP_FRAME.min.y;

/** Game units → SVG coordinates (y flipped so blue base sits bottom-left). */
export function toView(p: MapPoint): { x: number; y: number } {
  return { x: ((p.x - MAP_FRAME.min.x) / W) * VIEW, y: (1 - (p.y - MAP_FRAME.min.y) / H) * VIEW };
}

/** SVG coordinates → game units. */
export function fromView(x: number, y: number): MapPoint {
  return { x: (x / VIEW) * W + MAP_FRAME.min.x, y: (1 - y / VIEW) * H + MAP_FRAME.min.y };
}

type JungleCamp = Exclude<CampId, "scuttle-top" | "scuttle-bot">;

/** Camp centres, from pipeline/fogline/geo.py (keep the two in sync). */
const CAMPS: Record<Side, Record<JungleCamp, MapPoint>> = {
  blue: {
    "blue-buff": { x: 3821, y: 8101 }, gromp: { x: 2288, y: 8448 }, wolves: { x: 3783, y: 6495 },
    raptors: { x: 6957, y: 5395 }, "red-buff": { x: 7772, y: 4030 }, krugs: { x: 8394, y: 2641 },
  },
  red: {
    "blue-buff": { x: 11032, y: 6982 }, gromp: { x: 12703, y: 6443 }, wolves: { x: 11008, y: 8387 },
    raptors: { x: 7852, y: 9474 }, "red-buff": { x: 7101, y: 10900 }, krugs: { x: 6317, y: 12216 },
  },
};
const SCUTTLES: Record<"scuttle-top" | "scuttle-bot", MapPoint> = {
  "scuttle-top": { x: 4400, y: 9600 },
  "scuttle-bot": { x: 10500, y: 5170 },
};

/** Objective pits (geo.py PITS). Grubs, Herald and Baron share the top pit. */
export const OBJECTIVES: Record<"dragon" | "grubs" | "herald" | "baron", MapPoint> = {
  dragon: { x: 9866, y: 4414 },
  grubs: { x: 5007, y: 10471 },
  herald: { x: 5007, y: 10471 },
  baron: { x: 5007, y: 10471 },
};

/** Atakhan's two pits (jungle_objectives.ATAKHAN_PIT: median jungler last-hit spot on each river). */
export const ATAKHAN_PITS = { top: { x: 3215, y: 11484 }, bot: { x: 11623, y: 3588 } } as const;

/** Fountains (geo.py FOUNTAIN). */
export const FOUNTAIN: Record<Side, MapPoint> = { blue: { x: 394, y: 461 }, red: { x: 14340, y: 14391 } };

/**
 * Where a jungler from `side` typically enters each lane to gank: the lane just on their side of the river.
 * Approximate; used to place sample paths and labels, never to detect ganks.
 */
export const GANK_POINTS: Record<Side, Record<"top" | "mid" | "bot", MapPoint>> = {
  blue: { top: { x: 1300, y: 10500 }, mid: { x: 6500, y: 6900 }, bot: { x: 10500, y: 1300 } },
  red: { top: { x: 4300, y: 13500 }, mid: { x: 8300, y: 7900 }, bot: { x: 13500, y: 4300 } },
};

/** A camp's position for a jungler on `side` (enemy = the other side's camp). */
export function campPoint(camp: CampId, side: Side, enemy = false): MapPoint {
  if (camp === "scuttle-top" || camp === "scuttle-bot") return SCUTTLES[camp];
  const owner: Side = enemy ? (side === "blue" ? "red" : "blue") : side;
  return CAMPS[owner][camp];
}

export function campView(camp: CampId, side: Side, enemy = false) {
  return toView(campPoint(camp, side, enemy));
}

export function allCampsView(): { x: number; y: number }[] {
  const out: { x: number; y: number }[] = [];
  for (const side of ["blue", "red"] as const) for (const p of Object.values(CAMPS[side])) out.push(toView(p));
  for (const p of Object.values(SCUTTLES)) out.push(toView(p));
  return out;
}

export const CAMP_NAMES: Record<CampId, string> = {
  "blue-buff": "Blue buff",
  gromp: "Gromp",
  wolves: "Wolves",
  raptors: "Raptors",
  "red-buff": "Red buff",
  krugs: "Krugs",
  "scuttle-top": "Top scuttle",
  "scuttle-bot": "Bot scuttle",
};

/** Gaps longer than this between samples are held, not interpolated (matches the pipeline report). */
const MAX_GAP = 20;
/** Faster than this (units/s) between samples is a recall, Teleport or respawn: jump, don't draw a line (data contract). */
export const MAX_SPEED = 1500;

/** True when two samples shouldn't be joined by a line. */
export function isJump(a: PathSample, b: PathSample): boolean {
  const dt = b.t - a.t;
  return dt > MAX_GAP || (dt > 0 && Math.hypot(b.x - a.x, b.y - a.y) / dt > MAX_SPEED);
}

/** Position at time t from sorted path samples. */
export function positionAt(path: PathSample[], t: number): MapPoint | null {
  if (!path.length) return null;
  let lo = 0;
  let hi = path.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (path[mid]!.t <= t) lo = mid + 1;
    else hi = mid;
  }
  if (lo === 0) return path[0]!;
  if (lo === path.length) return path[path.length - 1]!;
  const a = path[lo - 1]!;
  const b = path[lo]!;
  if (isJump(a, b)) return a;
  const f = (t - a.t) / Math.max(b.t - a.t, 1);
  return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
}
