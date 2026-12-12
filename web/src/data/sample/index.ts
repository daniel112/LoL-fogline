import type { ScoutingSource } from "../source";
import { sampleJungleFirstClear } from "./jungle";
import { sampleTeams } from "./teams";

const delay = <T,>(value: T) => new Promise<T>((resolve) => setTimeout(() => resolve(value), 120));

const needsExport = () => Promise.reject(new Error("Mid roam analysis comes from GRID data. Run `fogline mid` and `fogline web-export` first."));

export const sampleSource: ScoutingSource = {
  kind: "sample",
  getMidRoams: needsExport,
  getPathingGame: needsExport,
  getGamePositions: needsExport,
  getControlWards: needsExport,
  getObjectiveSetup: needsExport,
  getMidPriority: needsExport,
  getBotLane: needsExport,
  getTopLane: needsExport,
  getSupport: needsExport,
  getDuo: needsExport,
  getTeamfights: needsExport,
  getTeamfightGame: needsExport,
  listTeams: () => delay(sampleTeams().map((t) => t.team)),
  async getTeam(teamId) {
    const team = sampleTeams().find((t) => t.team.id === teamId);
    if (!team) throw new Error(`No team "${teamId}".`);
    return delay(team);
  },
  async getJungleFirstClear(teamId, playerId) {
    const team = sampleTeams().find((t) => t.team.id === teamId);
    const player = team?.players.find((p) => p.id === playerId);
    if (!team || !player) throw new Error(`No player "${playerId}" on team "${teamId}".`);
    if (player.role !== "jungle") throw new Error(`${player.handle} isn't a jungler.`);
    return delay(sampleJungleFirstClear({ id: player.id, handle: player.handle, teamId: team.team.id, teamName: team.team.name }));
  },
};
