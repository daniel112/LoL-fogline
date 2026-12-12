import type { PatternLink, PlayerProfile, Role } from "@/data/types";
import { paths } from "@/routes";

/** The lane-specific patterns each role's profile shows. Add a `kind` once a detail page exists. */
export const DEFAULT_PATTERNS: Record<Role, PatternLink[]> = {
  top: [
    { id: "top-lane", title: "Lane matchup", summary: "Gold, levels and CS vs his lane opponent, solo kills and deaths, how often junglers come top, plates and the first tower." },
    { id: "top-tp", title: "Teleport use", summary: "How often he Teleports, back to lane or onto the map, where it lands, and whether it's worth it." },
    { id: "top-side", title: "Side-lane time (14:00–25:00)", summary: "After laning: alone in a side lane, grouped with the team, or in the enemy half." },
  ],
  jungle: [
    {
      id: "jg-first-clear",
      kind: "jungle-first-clear",
      title: "First clear route (0:00–3:30)",
      summary: "Start camp, clear type (full clear, level 3 gank, invade), timings and a per-game pathing heatmap.",
      // Matches the sample first-clear page until the jungle analysis is exported.
      glance: {
        headline: "Full-clears in 54% of games",
        detail: "Starts at red buff and ends at top scuttle around 3:22; first gank goes top 42% of the time.",
        counter: "Top lane plays safe from 3:15 to 4:00, when he arrives from top scuttle.",
        provenance: { source: "derived", assumptions: ["A2", "A3", "A4"] },
        sample: true,
      },
    },
    { id: "jg-objectives", title: "Objective setup", summary: "How he sets up for drakes, void grubs and the Rift Herald: is he at the pit when they spawn, does he get there before the enemy jungler, and which team takes them." },
  ],
  mid: [
    { id: "mid-roam", title: "Roams", summary: "Roams per game vs the league, where he goes, how it ends, and why (player vs champion)." },
    { id: "mid-priority", title: "Lane priority", summary: "Who stands further forward in mid lane, and which mid gets to drakes, void grubs, the Rift Herald and scuttle first." },
    { id: "mid-vision", title: "Control Ward placements", summary: "Derived: GRID doesn't record ward placements. How many he buys, when, where he places them, and what he did right before." },
    { id: "mid-obj", title: "Mid–jungle 2v2", summary: "How often he plays off-lane with his jungler, joins his ganks and wins early 2v2s." },
  ],
  bot: [
    { id: "bot-lane", title: "Lane Matchup", summary: "Level-2 race, gold, levels and CS at 3:00 and 6:00, early kills and plates, by matchup." },
    { id: "bot-back", title: "First back timing", summary: "When they reset, and what they buy." },
    { id: "bot-drake", title: "Dragon-side setups", summary: "Positioning in the minute before dragon spawns." },
  ],
  support: [
    { id: "sup-roam", title: "Roams", summary: "When he leaves bot lane before 14:00, where to, with the jungler or alone, and whether it's worth it." },
    { id: "sup-wards", title: "Vision control", summary: "Control Wards bought and placed, warding the drake before it spawns, sweeper, and vision score vs the enemy support." },
    { id: "sup-fights", title: "Early fights", summary: "Kill participation, deaths and getting caught alone before 14:00, first blood, and a breakdown by champion and matchup." },
  ],
};

/** The role's default Fog Reads, with any read the data exported (same id) replacing its default; new ids are added first. */
export function patternsFor(player: PlayerProfile): PatternLink[] {
  const exported = new Map(player.patterns.map((p) => [p.id, p]));
  const defaults = DEFAULT_PATTERNS[player.role];
  const merged = defaults.map((d) => exported.get(d.id) ?? d);
  const extra = player.patterns.filter((p) => !defaults.some((d) => d.id === p.id));
  // Analysed reads first (stable: keeps the role's order), placeholders last.
  return [...merged, ...extra].sort((a, b) => Number(!a.glance) - Number(!b.glance));
}

/** The detail page of a Fog Read, or null when it has none yet. */
export function patternHref(pattern: PatternLink, teamId: string, playerId: string): string | null {
  switch (pattern.kind) {
    case "jungle-first-clear":
      return paths.jungleFirstClear(teamId, playerId);
    case "jungle-objectives":
      return paths.objectiveSetup(teamId, playerId);
    case "mid-roams":
      return paths.midRoams(teamId, playerId);
    case "mid-priority":
      return paths.midPriority(teamId, playerId);
    case "control-wards":
      return paths.controlWards(teamId, playerId);
    case "mid-jungle-duo":
      return pattern.targetPlayerId ? paths.duo(teamId, pattern.targetPlayerId, playerId) : paths.duo(teamId, playerId);
    case "bot-lane-matchup":
      return paths.botLane(teamId, playerId, "lane");
    case "bot-first-back":
      return paths.botLane(teamId, playerId, "first-back");
    case "bot-dragon-setup":
      return paths.botLane(teamId, playerId, "dragons");
    case "top-lane-matchup":
      return paths.topLane(teamId, playerId, "lane");
    case "top-teleport":
      return paths.topLane(teamId, playerId, "teleports");
    case "top-side-lane":
      return paths.topLane(teamId, playerId, "side-lane");
    case "support-roams":
      return paths.support(teamId, playerId, "roams");
    case "support-vision":
      return paths.support(teamId, playerId, "vision");
    case "support-fights":
      return paths.support(teamId, playerId, "fights");
    default:
      return null;
  }
}
