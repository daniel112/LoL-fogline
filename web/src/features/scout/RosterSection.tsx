import { useState } from "react";
import { ROLE_ICON } from "@/components/RoleIcon";
import { ChampionIcon } from "@/components/ChampionIcon";
import { SectionHeader } from "@/components/Panel";
import type { PlayerProfile } from "@/data/types";
import { ROLE_LABEL } from "@/lib/labels";
import { Info } from "lucide-react";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  bestChampions,
  formatDate,
  mainChampions,
  MIN_BEST_GAMES,
  pct,
  PRIOR_GAMES,
} from "@/lib/stats";
import { cn } from "@/lib/utils";

function initials(handle: string) {
  return handle
    .replace(/[^A-Za-z0-9]/g, "")
    .slice(0, 2)
    .toUpperCase();
}

/** The player's photo standing on a band of the team colour, with his role on top. */
function PhotoBand({
  player,
  accent,
  starter,
}: {
  player: PlayerProfile;
  accent: string;
  starter: boolean;
}) {
  const [failed, setFailed] = useState(false);
  return (
    <div
      className={cn(
        "relative overflow-hidden",
        starter ? "h-[210px]" : "h-[150px]",
      )}
      style={{
        background: `linear-gradient(180deg, ${accent}, var(--fl-surface))`,
      }}
    >
      {player.imageUrl && !failed ? (
        <img
          src={player.imageUrl}
          alt=""
          onError={() => setFailed(true)}
          className="absolute inset-x-0 bottom-0 mx-auto h-[92%] object-contain object-bottom transition group-hover:scale-[1.03]"
        />
      ) : (
        <span
          aria-hidden
          className="absolute inset-0 flex items-center justify-center font-heading text-5xl font-bold text-white/45"
        >
          {initials(player.handle)}
        </span>
      )}
      <span className="absolute top-3 left-3 flex items-center gap-1.5 rounded-md bg-black/60 px-2 py-1 text-[11px] font-semibold tracking-wide text-white uppercase backdrop-blur">
        <img src={ROLE_ICON[player.role]} alt="" className="size-3.5" />{" "}
        {ROLE_LABEL[player.role]}
      </span>
      {!starter ? (
        <span className="absolute top-3 right-3 rounded-md border border-dashed border-white/50 bg-black/50 px-2 py-0.5 text-[11px] font-semibold tracking-[0.06em] text-white uppercase">
          Not starting
        </span>
      ) : null}
      <div
        aria-hidden
        className="absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-surface to-transparent"
      />
    </div>
  );
}

function PlayerCard({
  player,
  accent,
  onOpen,
}: {
  player: PlayerProfile;
  accent: string;
  onOpen: () => void;
}) {
  const main = mainChampions(player.champions);
  const maxGames = main[0]?.games ?? 1;
  const best = bestChampions(player.champions);
  const starter = player.starter !== false;
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open ${player.handle}, ${ROLE_LABEL[player.role]}`}
      className={cn(
        "group flex flex-col overflow-hidden rounded-2xl border text-left text-foreground transition hover:-translate-y-0.5 hover:border-line-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        starter
          ? "border-line bg-surface"
          : "border-dashed border-line-strong bg-background",
      )}
    >
      <PhotoBand player={player} accent={accent} starter={starter} />
      <div className="flex flex-col gap-[18px] p-[18px] pt-1">
        <div className="flex flex-col gap-1">
          <span className="font-heading text-[24px] leading-none font-bold">
            {player.handle}
          </span>
          {!starter && player.lastGame ? (
            <span className="text-xs text-subtle">
              {player.gamesForTeam} games for this team · last{" "}
              {formatDate(player.lastGame.slice(0, 10))}
            </span>
          ) : null}
        </div>

        <div className="flex flex-col gap-2">
          <span className="eyebrow">Main champs</span>
          {main.map((c) => (
            <div key={c.champion} className="flex flex-col gap-1">
              <div className="flex justify-between gap-2 text-[13px]">
                <span className="flex items-center gap-2 font-medium">
                  <ChampionIcon name={c.champion} className="size-5" />{" "}
                  {c.champion}
                </span>
                <span className="tabular text-subtle">{c.games} games</span>
              </div>
              <div className="h-1 rounded-full bg-raised">
                <div
                  className="h-1 rounded-full bg-[#8B949E]"
                  style={{ width: `${pct(c.games, maxGames)}%` }}
                />
              </div>
            </div>
          ))}
        </div>

        <div className="flex flex-col gap-2 border-t border-line pt-3.5">
          <span className="eyebrow">Best champs</span>
          {best.map(({ record: c, swayed }) => (
            <div
              key={c.champion}
              className="flex items-baseline justify-between gap-2 text-[13px]"
            >
              <span className="flex items-center gap-2 font-medium">
                <ChampionIcon name={c.champion} className="size-5" />{" "}
                {c.champion}
                {swayed ? (
                  // A span, not a button: the whole card is already a button.
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span
                        role="img"
                        aria-label={`Small sample: ${c.games} ${c.games === 1 ? "game" : "games"}, ranked as ${pct(Math.round(swayed.score * 1000), 1000)}%`}
                        className="inline-flex text-subtle hover:text-foreground"
                      >
                        <Info className="size-3.5" aria-hidden />
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-xs">
                      Only {c.games} {c.games === 1 ? "game" : "games"} on{" "}
                      {c.champion}, so this {pct(c.wins, c.games)}% says little.
                      No champion has {MIN_BEST_GAMES}+ games yet, so best
                      champs are ranked after adding {PRIOR_GAMES} imaginary
                      games at 50%: this one counts as{" "}
                      {pct(Math.round(swayed.score * 1000), 1000)}%.
                    </TooltipContent>
                  </Tooltip>
                ) : null}
              </span>
              <span className="tabular">
                <span className="font-semibold text-side-blue-text">
                  {pct(c.wins, c.games)}%
                </span>{" "}
                <span className="text-subtle">
                  · {c.wins}–{c.games - c.wins}
                </span>
              </span>
            </div>
          ))}
        </div>
      </div>
    </button>
  );
}

export function RosterSection({
  players,
  accent,
  onOpenPlayer,
}: {
  players: PlayerProfile[];
  accent: string;
  onOpenPlayer: (id: string) => void;
}) {
  const starters = players.filter((p) => p.starter !== false);
  const others = players.filter((p) => p.starter === false);
  return (
    <section aria-labelledby="roster-h" className="flex flex-col gap-3.5">
      <SectionHeader
        id="roster-h"
        title="Roster"
        accent={accent}
        aside={
          <span className="text-[13px]">
            Select a player to see their patterns
          </span>
        }
      />
      {others.length ? (
        <span className="eyebrow -mb-1">
          Starters · in the team's latest game
        </span>
      ) : null}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(228px,1fr))] gap-3.5">
        {starters.map((p) => (
          <PlayerCard
            key={p.id}
            player={p}
            accent={accent}
            onOpen={() => onOpenPlayer(p.id)}
          />
        ))}
      </div>
      {others.length ? (
        <div className="mt-2 flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <span className="eyebrow">
              Not starting · {others.length}{" "}
              {others.length === 1 ? "player" : "players"}
            </span>
            <p className="m-0 max-w-[760px] text-xs text-subtle">
              Played for this team in the data but not in its latest game: subs,
              or players who have since left. Sorted by role, most recent first.
            </p>
          </div>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(228px,1fr))] gap-3.5">
            {others.map((p) => (
              <PlayerCard
                key={p.id}
                player={p}
                accent={accent}
                onOpen={() => onOpenPlayer(p.id)}
              />
            ))}
          </div>
        </div>
      ) : null}
      <p className="m-0 max-w-[720px] text-xs text-subtle">
        Best champs: the highest win rates among champions with {MIN_BEST_GAMES}
        + games. A player with none that has {MIN_BEST_GAMES}+ games gets a
        fallback ranked with {PRIOR_GAMES} imaginary games at 50% added; ⓘ marks
        a pick those games moved a lot (e.g. 1–0).
      </p>
    </section>
  );
}
