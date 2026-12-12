import { useEffect, useState } from "react";
import type { BotLaneSummary, SupportSummary, TopLaneSummary, ControlWardSummary, MidPrioritySummary, ObjectiveSetupSummary, DuoSummary, JungleFirstClear, MidRoamSummary, GamePositions, PathingGame, TeamScouting, TeamSummary, TeamfightSummary, TeamfightGameDetail } from "./types";
import { sampleSource } from "./sample";
import { hasJsonData, jsonSource } from "./json-source";

/**
 * Everything the UI needs from the data side. Swap the implementation, not the screens:
 * `json` reads what `fogline web-export` writes to web/public/data/ (git-ignored),
 * `sample` serves made-up data for design work.
 */
export interface ScoutingSource {
  readonly kind: "sample" | "json";
  listTeams(): Promise<TeamSummary[]>;
  getTeam(teamId: string): Promise<TeamScouting>;
  getJungleFirstClear(teamId: string, playerId: string): Promise<JungleFirstClear>;
  getMidRoams(teamId: string, playerId: string): Promise<MidRoamSummary>;
  getControlWards(teamId: string, playerId: string): Promise<ControlWardSummary>;
  getObjectiveSetup(teamId: string, playerId: string): Promise<ObjectiveSetupSummary>;
  getMidPriority(teamId: string, playerId: string): Promise<MidPrioritySummary>;
  getBotLane(teamId: string, playerId: string): Promise<BotLaneSummary>;
  getTopLane(teamId: string, playerId: string): Promise<TopLaneSummary>;
  getSupport(teamId: string, playerId: string): Promise<SupportSummary>;
  getDuo(teamId: string, midId: string): Promise<DuoSummary>;
  getTeamfights(teamId: string): Promise<TeamfightSummary>;
  /** One game's fight details from the team's view (side = the team's side that game). */
  getTeamfightGame(teamId: string, gameId: string, side: "blue" | "red"): Promise<TeamfightGameDetail>;
  /** A per-game pathing file, by the path a summary gives (e.g. "players/<id>/games/<game>.json"). */
  getPathingGame(file: string): Promise<PathingGame>;
  /** Every player's positions in one game, by the path a summary gives (e.g. "games/<game>/positions.json"). */
  getGamePositions(file: string): Promise<GamePositions>;
}

/**
 * VITE_DATA_SOURCE=sample|json forces one; otherwise GRID data is used whenever
 * web/public/data/teams.json exists, and sample data when it doesn't.
 */
const forced = import.meta.env.VITE_DATA_SOURCE as string | undefined;
let resolved: Promise<ScoutingSource> | null = null;

export function getSource(): Promise<ScoutingSource> {
  resolved ??=
    forced === "json"
      ? Promise.resolve(jsonSource)
      : forced === "sample"
        ? Promise.resolve(sampleSource)
        : hasJsonData().then((ok) => (ok ? jsonSource : sampleSource));
  return resolved;
}

/** Convenience wrappers for screens. */
export const source = {
  listTeams: () => getSource().then((s) => s.listTeams()),
  getTeam: (teamId: string) => getSource().then((s) => s.getTeam(teamId)),
  getJungleFirstClear: (teamId: string, playerId: string) => getSource().then((s) => s.getJungleFirstClear(teamId, playerId)),
  getMidRoams: (teamId: string, playerId: string) => getSource().then((s) => s.getMidRoams(teamId, playerId)),
  getControlWards: (teamId: string, playerId: string) => getSource().then((s) => s.getControlWards(teamId, playerId)),
  getObjectiveSetup: (teamId: string, playerId: string) => getSource().then((s) => s.getObjectiveSetup(teamId, playerId)),
  getMidPriority: (teamId: string, playerId: string) => getSource().then((s) => s.getMidPriority(teamId, playerId)),
  getBotLane: (teamId: string, playerId: string) => getSource().then((s) => s.getBotLane(teamId, playerId)),
  getTopLane: (teamId: string, playerId: string) => getSource().then((s) => s.getTopLane(teamId, playerId)),
  getSupport: (teamId: string, playerId: string) => getSource().then((s) => s.getSupport(teamId, playerId)),
  getDuo: (teamId: string, midId: string) => getSource().then((s) => s.getDuo(teamId, midId)),
  getTeamfights: (teamId: string) => getSource().then((s) => s.getTeamfights(teamId)),
  getTeamfightGame: (teamId: string, gameId: string, side: "blue" | "red") => getSource().then((s) => s.getTeamfightGame(teamId, gameId, side)),
  getPathingGame: (file: string) => getSource().then((s) => s.getPathingGame(file)),
  getGamePositions: (file: string) => getSource().then((s) => s.getGamePositions(file)),
};

export function useSourceKind(): ScoutingSource["kind"] | null {
  const [kind, setKind] = useState<ScoutingSource["kind"] | null>(null);
  useEffect(() => {
    getSource().then((s) => setKind(s.kind));
  }, []);
  return kind;
}
