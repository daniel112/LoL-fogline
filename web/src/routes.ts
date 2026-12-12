/** URL builders, so links don't hard-code paths. */
export const paths = {
  home: () => "/",
  team: (teamId: string) => `/teams/${encodeURIComponent(teamId)}`,
  player: (teamId: string, playerId: string) => `/teams/${encodeURIComponent(teamId)}?player=${encodeURIComponent(playerId)}`,
  midRoams: (teamId: string, playerId: string) =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/mid/roams`,
  midPriority: (teamId: string, playerId: string) =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/mid/priority`,
  botLane: (teamId: string, playerId: string, read: "lane" | "first-back" | "dragons") =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/bot/${read}`,
  topLane: (teamId: string, playerId: string, read: "lane" | "teleports" | "side-lane") =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/top/${read}`,
  support: (teamId: string, playerId: string, read: "roams" | "vision" | "fights") =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/support/${read}`,
  controlWards: (teamId: string, playerId: string) =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/control-wards`,
  objectiveSetup: (teamId: string, playerId: string) =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/jungle/objectives`,
  /** The mid–jungle 2v2 page (data keyed by the mid). Seen from the jungler, it lives under his id with the mid after it. */
  duo: (teamId: string, midId: string, viewerId?: string) =>
    viewerId && viewerId !== midId
      ? `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(viewerId)}/duo/${encodeURIComponent(midId)}`
      : `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(midId)}/duo`,
  teamfights: (teamId: string, fightId?: string) =>
    `/teams/${encodeURIComponent(teamId)}/teamfights${fightId ? `?fight=${encodeURIComponent(fightId)}` : ""}`,
  jungleFirstClear: (teamId: string, playerId: string) =>
    `/teams/${encodeURIComponent(teamId)}/players/${encodeURIComponent(playerId)}/jungle/first-clear`,
};
