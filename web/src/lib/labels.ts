import type { Confidence, OpeningType, Role, Side } from "@/data/types";

/* Display names and colour classes in one place, so wording and colours change here only. */

export const ROLE_LABEL: Record<Role, string> = { top: "Top", jungle: "Jungle", mid: "Mid", bot: "Bot", support: "Support" };

export const ROLE_BG: Record<Role, string> = {
  top: "bg-role-top",
  jungle: "bg-role-jungle",
  mid: "bg-role-mid",
  bot: "bg-role-bot",
  support: "bg-role-support",
};

export const SIDE_LABEL: Record<Side, string> = { blue: "Blue side", red: "Red side" };
export const SIDE_BG: Record<Side, string> = { blue: "bg-side-blue", red: "bg-side-red" };
export const SIDE_TEXT: Record<Side, string> = { blue: "text-side-blue-text", red: "text-side-red-text" };
export const SIDE_BORDER: Record<Side, string> = { blue: "border-side-blue", red: "border-side-red" };

export const OPENING: Record<OpeningType, { label: string; description: string; bg: string; fill: string }> = {
  "full-clear": { label: "Full clear", description: "Five or more camps before his first gank or back.", bg: "bg-side-blue-text", fill: "fill-side-blue-text" },
  "level-3-gank": { label: "Early gank", description: "Ganks before finishing the first clear (level 2–4).", bg: "bg-signal", fill: "fill-signal" },
  invade: { label: "Invade", description: "Takes at least one enemy camp in the first clear.", bg: "bg-invade", fill: "fill-invade" },
  other: { label: "Partial clear", description: "Fewer than five camps, no gank or invade, then back.", bg: "bg-neutral", fill: "fill-neutral" },
};

/**
 * Home-page regions, in display order. A team's league (from GRID event names) decides its region;
 * leagues not listed here go under "Other".
 */
export const REGIONS: { id: string; label: string; detail: string; leagues: string[] }[] = [
  { id: "americas", label: "LTA / LCS", detail: "Americas", leagues: ["LCS", "LTA", "LTA North", "LTA South", "LTA Cross-Conference"] },
  { id: "lck", label: "LCK", detail: "Korea", leagues: ["LCK"] },
  { id: "lec", label: "LEC", detail: "EMEA", leagues: ["LEC"] },
];
export const OTHER_REGION = { id: "other", label: "Other", detail: "Other leagues", leagues: [] as string[] };

export function regionOf(league: string) {
  return REGIONS.find((r) => r.leagues.includes(league)) ?? OTHER_REGION;
}

/** Year of a team's latest game in the data, or null when unknown (sample data). */
export function lastYear(team: { lastGame?: string }): number | null {
  return team.lastGame ? Number(team.lastGame.slice(0, 4)) : null;
}

export const CONFIDENCE_LABEL: Record<Confidence, string> = {
  strong: "Strong signal",
  moderate: "Moderate signal",
  weak: "Weak signal",
};
