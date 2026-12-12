import type { ScoutingSource } from "./source";
import type { BotLaneSummary, SupportSummary, TopLaneSummary, ControlWardSummary, MidPrioritySummary, ObjectiveSetupSummary, DuoSummary, JungleFirstClear, MidRoamSummary, GamePositions, PathingGame, TeamScouting, TeamSummary, TeamfightSummary, TeamfightGameDetail } from "./types";
import { sampleJungleFirstClear } from "./sample/jungle";

/**
 * Reads pipeline output from web/public/data/ (git-ignored), written by
 * `python3.14 -m fogline.cli web-export` (pipeline/fogline/web_export.py):
 *   data/teams.json             TeamSummary[]
 *   data/teams/{teamId}.json    TeamScouting
 *   data/teams/{teamId}/jungle-first-clear/{playerId}.json   JungleFirstClear (falls back to flagged sample content)
 *   data/teams/{teamId}/mid-roams/{playerId}.json           MidRoamSummary
 *   data/teams/{teamId}/mid-priority/{playerId}.json        MidPrioritySummary
 *   data/teams/{teamId}/bot-lane/{playerId}.json            BotLaneSummary (all three bot reads)
 *   data/teams/{teamId}/top-lane/{playerId}.json            TopLaneSummary (all three top reads)
 *   data/teams/{teamId}/support/{playerId}.json             SupportSummary (all three support reads)
 *   data/teams/{teamId}/teamfights.json                     TeamfightSummary (v1: Cloud9 only)
 *   data/teams/{teamId}/teamfights/{gameId}.json            TeamfightGameDetail (players and ults per fight)
 */
const base = `${import.meta.env.BASE_URL}data/`;

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(base + path);
  if (!res.ok) throw new Error(`Couldn't load data/${path} (${res.status}). Run \`fogline web-export\` first.`);
  return (await res.json()) as T;
}

/** True when the export exists (Vite serves index.html for missing files, so check the type too). */
export async function hasJsonData(): Promise<boolean> {
  try {
    const res = await fetch(base + "teams.json", { method: "GET" });
    return res.ok && (res.headers.get("content-type") ?? "").includes("json");
  } catch {
    return false;
  }
}

const enc = encodeURIComponent;

export const jsonSource: ScoutingSource = {
  kind: "json",
  getMidRoams: (teamId, playerId) => getJson<MidRoamSummary>(`teams/${enc(teamId)}/mid-roams/${enc(playerId)}.json`),
  getPathingGame: (file) => getJson<PathingGame>(file),
  getGamePositions: (file) => getJson<GamePositions>(file),
  getDuo: (teamId, midId) => getJson<DuoSummary>(`teams/${enc(teamId)}/duo/${enc(midId)}.json`),
  getControlWards: (teamId, playerId) => getJson<ControlWardSummary>(`teams/${enc(teamId)}/control-wards/${enc(playerId)}.json`),
  getObjectiveSetup: (teamId, playerId) => getJson<ObjectiveSetupSummary>(`teams/${enc(teamId)}/objective-setup/${enc(playerId)}.json`),
  getMidPriority: (teamId, playerId) => getJson<MidPrioritySummary>(`teams/${enc(teamId)}/mid-priority/${enc(playerId)}.json`),
  getBotLane: (teamId, playerId) => getJson<BotLaneSummary>(`teams/${enc(teamId)}/bot-lane/${enc(playerId)}.json`),
  getTopLane: (teamId, playerId) => getJson<TopLaneSummary>(`teams/${enc(teamId)}/top-lane/${enc(playerId)}.json`),
  getSupport: (teamId, playerId) => getJson<SupportSummary>(`teams/${enc(teamId)}/support/${enc(playerId)}.json`),
  getTeamfights: (teamId) => getJson<TeamfightSummary>(`teams/${enc(teamId)}/teamfights.json`),
  // Stored once per game from blue side's view ("us" = blue); flipped here for the red-side team.
  getTeamfightGame: (_teamId, gameId, side) =>
    getJson<TeamfightGameDetail>(`teamfights/${enc(gameId)}.json`).then((d) => (side === "red" ? flipTeamfightGame(d) : d)),
  listTeams: () => getJson<TeamSummary[]>("teams.json"),
  getTeam: (teamId) => getJson<TeamScouting>(`teams/${enc(teamId)}.json`),
  async getJungleFirstClear(teamId, playerId): Promise<JungleFirstClear> {
    try {
      return await getJson<JungleFirstClear>(`teams/${enc(teamId)}/jungle-first-clear/${enc(playerId)}.json`);
    } catch {
      // Not exported for this player: fall back to flagged sample content below.
    }
    const team = await getJson<TeamScouting>(`teams/${enc(teamId)}.json`);
    const player = team.players.find((p) => p.id === playerId);
    if (!player) throw new Error(`No player "${playerId}" on ${team.team.name}'s latest roster.`);
    // Real identity, sample analysis until the jungle export lands.
    return sampleJungleFirstClear({ id: player.id, handle: player.handle, teamId: team.team.id, teamName: team.team.name });
  },
};

const swap = <T extends string | null>(v: T): T => (v === "us" ? "them" : v === "them" ? "us" : v) as T;

/** A game's fight details from the other team's view. */
function flipTeamfightGame(d: TeamfightGameDetail): TeamfightGameDetail {
  const fights: TeamfightGameDetail["fights"] = {};
  for (const [id, f] of Object.entries(d.fights)) {
    fights[id] = {
      players: f.players.map((p) => ({ ...p, us: !p.us })),
      ults: f.ults.map((u) => ({ ...u, us: !u.us })),
      replay: {
        ...f.replay,
        objectives: (f.replay.objectives ?? []).map((o) => ({ ...o, by: swap(o.by) })),
        structures: (f.replay.structures ?? []).map((s) => ({ ...s, owner: swap(s.owner) })),
        monsters: (f.replay.monsters ?? []).map((m) => ({ ...m, by: swap(m.by) })),
      },
    };
  }
  return { ...d, fights };
}

