import { Flag, Skull } from "lucide-react";
import { Panel } from "@/components/Panel";
import { ChampionIcon } from "@/components/ChampionIcon";
import { inkOn } from "@/components/TeamBanner";
import { SourceTag } from "@/components/SourceTag";
import { source } from "@/data/source";
import type { FightEdge, FightSideValue, Provenance, Teamfight, TeamfightGame, TeamfightPlayer } from "@/data/types";
import { useData } from "@/data/useData";
import { mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { FightReplay } from "./FightReplay";
import { gameLabel } from "./TeamfightsPage";

const PRESENT_BY = { died: "died in it", kill: "got a kill", assist: "assisted", ult: "used an ult here", position: "nearby" } as const;

export function FightDetail({
  teamId,
  teamName,
  colour,
  fight,
  game,
  provenance,
}: {
  teamId: string;
  teamName: string;
  colour: string;
  fight: Teamfight;
  game: TeamfightGame;
  provenance: { fight: Provenance; ults: Provenance; advantage: Provenance; objective: Provenance };
}) {
  const state = useData(() => source.getTeamfightGame(teamId, fight.gameId, game.side), [teamId, fight.gameId, game.side]);
  const detail = state.status === "ready" ? state.data.fights[fight.id] : null;
  const a = fight.advantage;
  const opp = game.opponent;
  return (
    <div className="flex flex-col gap-4">
      <Panel className="gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-subtle">
          <span>
            {gameLabel(game)} · {mmss(fight.t0)}–{mmss(fight.t1)} · {fight.kind === "teamfight" ? "Teamfight" : "Skirmish"} · {teamName} on {game.side} side · game{" "}
            {game.won ? "won" : "lost"}
          </span>
          <SourceTag provenance={provenance.fight} />
        </div>
        <Scoreboard fight={fight} teamName={teamName} opp={opp} colour={colour} />
        <p className="m-0 text-[15px] leading-relaxed">{fight.summary}</p>
      </Panel>

      {detail ? (
        <FightReplay fight={fight} players={detail.players} ults={detail.ults} replay={detail.replay} colour={colour} teamName={teamName} opp={opp} provenance={provenance} />
      ) : (
        <Panel>
          <p className="m-0 text-subtle" role="status">
            {state.status === "error" ? state.error.message : "Loading the replay…"}
          </p>
        </Panel>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel className="gap-3">
          <span className="flex items-center justify-between text-sm font-semibold">
            Who had the advantage at the start
            <SourceTag provenance={provenance.advantage} />
          </span>
          <div className="flex items-center justify-between gap-2">
            <TeamPill name={teamName} colour={colour} />
            <span className="text-xs text-faint">vs</span>
            <TeamPill name={opp} colour="var(--fl-side-red)" />
          </div>
          <Advantage label="Players in the fight" v={a.numbers} edge={a.edge.numbers} teamName={teamName} opp={opp} colour={colour} />
          <Advantage label="Ults likely up" v={a.ultsUp} edge={a.edge.ults} teamName={teamName} opp={opp} colour={colour} hint="estimated: no cooldowns in the feed" />
          <Advantage label="Control Wards nearby (last 3 min)" v={a.controlWards} edge={a.edge.vision} teamName={teamName} opp={opp} colour={colour} />
          <Advantage label="Gold" v={a.networth} edge={a.edge.gold} teamName={teamName} opp={opp} colour={colour} format={(x) => `${(x / 1000).toFixed(1)}k`} />
          <p className="m-0 text-xs text-subtle">
            Oracle Lens among those there: {a.lens.us} vs {a.lens.them}
            {a.visionScore ? ` · vision score at ${mmss(a.visionAt ?? 0)}: ${Math.round(a.visionScore.us)} vs ${Math.round(a.visionScore.them)}` : ""}
          </p>
          <p className="m-0 text-xs text-subtle">
            Better position:{" "}
            <strong className={a.better === "them" ? "text-side-red-text" : "text-foreground"} style={a.better === "us" ? { color: colour } : undefined}>
              {a.better === "us" ? teamName : a.better === "them" ? opp : "even"}
            </strong> (ahead on more of players, ults up, Control Wards nearby
            and gold, with 1,000+ gold counting as ahead).
          </p>
        </Panel>
        {detail ? (
          <>
            <ChampionColumn title={teamName} colour={colour} players={detail.players.filter((p) => p.us)} />
            <ChampionColumn title={opp} colour="var(--fl-side-red)" players={detail.players.filter((p) => !p.us)} />
          </>
        ) : null}
      </div>



    </div>
  );
}

function Advantage({
  label,
  v,
  edge,
  teamName,
  opp,
  colour,
  format = (x) => String(x),
  hint,
}: {
  label: string;
  v: FightSideValue;
  edge?: FightEdge;
  teamName: string;
  opp: string;
  colour: string;
  format?: (x: number) => string;
  hint?: string;
}) {
  const total = v.us + v.them;
  const us = total ? (v.us / total) * 100 : 50;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between gap-2 text-[13px]">
        <span className={cn("tabular font-semibold", edge === "us" && "underline decoration-2 underline-offset-4")} style={{ color: colour }} title={teamName}>
          {format(v.us)}
        </span>
        <span className="text-subtle">
          {label}
          {hint ? <span className="text-faint"> · {hint}</span> : null}
        </span>
        <span className={cn("tabular font-semibold text-side-red-text", edge === "them" && "underline decoration-2 underline-offset-4")} title={opp}>
          {format(v.them)}
        </span>
      </div>
      <div className="flex h-2 overflow-hidden rounded-full bg-raised" role="img" aria-label={`${teamName} ${format(v.us)}, ${opp} ${format(v.them)}`}>
        <div style={{ width: `${us}%`, background: colour }} />
        <div className="flex-1 bg-side-red" />
      </div>
    </div>
  );
}

/** Who won, at a glance: both teams (in their replay colours), kills and players each, the winner called out. */
function Scoreboard({ fight, teamName, opp, colour }: { fight: Teamfight; teamName: string; opp: string; colour: string }) {
  const winner = fight.result === "won" ? teamName : fight.result === "lost" ? opp : null;
  const winColour = fight.result === "won" ? colour : fight.result === "lost" ? "var(--fl-side-red)" : undefined;
  const side = (name: string, c: string, kills: number, players: number, won: boolean, right = false) => (
    <div className={cn("flex min-w-0 items-center gap-3", right && "flex-row-reverse text-right")}>
      <div className={cn("flex min-w-0 flex-col gap-1", right && "items-end")}>
        <TeamPill name={name} colour={c} />
        <span className="text-xs text-subtle">
          {players} in the fight{won ? " · won" : ""}
        </span>
      </div>
      <span className={cn("tabular font-heading text-[40px] leading-none font-bold", !won && fight.result !== "trade" && "opacity-45")} style={{ color: c }}>
        {kills}
      </span>
    </div>
  );
  const obj = fight.objective;
  const objTeam = obj ? (obj.by === "us" ? teamName : opp) : null;
  const objColour = obj ? (obj.by === "us" ? colour : "var(--fl-side-red)") : undefined;
  // The fight and the objective can go different ways: losing players but taking the objective can still be fine.
  const headline = !obj
    ? winner
      ? `${winner} won the fight`
      : "Draw: equal kills"
    : winner === objTeam
      ? `${winner} won the fight and took ${obj.name}`
      : winner
        ? `${winner} won the fight, but ${objTeam} took ${obj.name}`
        : `Draw on kills; ${objTeam} took ${obj.name}`;
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-line bg-background px-4 py-3" style={winColour ? { borderColor: `color-mix(in srgb, ${winColour} 55%, transparent)` } : undefined}>
      <div className="flex flex-wrap items-center justify-center gap-2 text-[13px]">
        <span className="text-subtle">Fighting for</span>
        <span className="flex items-center gap-1.5 rounded-full border border-ward/60 bg-ward/15 px-3 py-1 text-[15px] font-bold text-ward">
          <Flag className="size-4" aria-hidden /> {fight.fightingFor ?? "No objective nearby"}
        </span>
        {obj ? (
          <span className="flex items-center gap-1.5 rounded-full px-3 py-1 font-semibold" style={{ background: `color-mix(in srgb, ${objColour} 22%, transparent)`, color: objColour }}>
            → {objTeam} took {obj.name} at {mmss(obj.t)}
          </span>
        ) : fight.fightingFor ? (
          <span className="text-subtle">→ not taken within 60 s</span>
        ) : null}
      </div>
      <span className="text-center text-[16px] font-semibold" style={winColour ? { color: winColour } : undefined}>
        {headline}
      </span>
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
        {side(teamName, colour, fight.kills.us, fight.present.us, fight.result === "won")}
        <span className="text-xs text-faint">kills</span>
        {side(opp, "var(--fl-side-red)", fight.kills.them, fight.present.them, fight.result === "lost", true)}
      </div>
    </div>
  );
}

/** The team's name on a tag in its colour (scouted team's brand colour, opponent red), matching the bars and the replay. */
function TeamPill({ name, colour }: { name: string; colour: string }) {
  const ink = colour.startsWith("#") ? inkOn(colour) : "#fff";
  return (
    <span className="min-w-0 max-w-full truncate rounded-full px-2.5 py-0.5 text-[12px] font-bold" style={{ background: colour, color: ink }}>
      {name}
    </span>
  );
}

function ChampionColumn({ title, colour, players }: { title: string; colour: string; players: TeamfightPlayer[] }) {
  return (
    <Panel className="gap-2 border-t-4" style={{ borderTopColor: colour, backgroundImage: `linear-gradient(to bottom, color-mix(in srgb, ${colour} 12%, transparent), transparent 120px)` }}>
      <span className="flex">
        <TeamPill name={title} colour={colour} />
      </span>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {players.map((p) => (
          <li key={p.id} className={cn("flex items-center gap-3 rounded-lg border border-line bg-background px-3 py-2", !p.present && "opacity-50")}>
            <ChampionIcon name={p.champion} className="size-9 rounded-md" />
            <div className="flex min-w-0 flex-1 flex-col">
              <span className="truncate text-[13px] font-semibold">
                {p.champion} <span className="font-normal text-subtle">· {p.name} · lvl {p.level}</span>
              </span>
              <span className="text-xs text-subtle">
                {p.present ? (p.presentBy ? PRESENT_BY[p.presentBy] : "there") : "not in the fight"}
                {p.takedowns ? ` · ${p.takedowns} takedown${p.takedowns > 1 ? "s" : ""}` : ""}
              </span>
            </div>
            <div className="flex flex-col items-end gap-0.5 text-xs">
              <span className={cn(p.ultUsed ? "text-ward" : p.ultUp === true ? "text-good" : p.ultUp === false ? "text-subtle" : "text-faint")}>
                {p.ultUsed ? `ult at ${mmss(p.ultAt ?? 0)}` : p.ultUp === true ? "ult likely up" : p.ultUp === false ? "ult likely down" : "ult not tracked"}
              </span>
              {p.died ? (
                <span className="flex items-center gap-1 text-loss">
                  <Skull className="size-3" aria-hidden /> died {mmss(p.diedAt ?? 0)}
                </span>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

