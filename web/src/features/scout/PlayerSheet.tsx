import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { FogIcon } from "@/components/FogRead";
import { Link } from "react-router";
import { PlayerAvatar } from "@/components/Avatars";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Tile } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { Segmented } from "@/components/Segmented";
import { AtAGlance } from "./AtAGlance";
import { SourceTag } from "@/components/SourceTag";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { PatternLink, PlayerProfile, SideScope, TeamSummary } from "@/data/types";
import { ROLE_LABEL } from "@/lib/labels";
import { patternHref, patternsFor } from "@/lib/patterns";
import { pct } from "@/lib/stats";

function PatternCard({ pattern, team, player }: { pattern: PatternLink; team: TeamSummary; player: PlayerProfile }) {
  const href = patternHref(pattern, team.id, player.id);
  return (
    <div className="flex items-start gap-3.5 rounded-xl border border-dashed border-line-hover p-4">
      <div aria-hidden className="flex size-16 shrink-0 items-center justify-center rounded-lg border border-line bg-background">
        <svg width="40" height="40" viewBox="0 0 40 40" fill="none" className="stroke-line-hover" strokeWidth={1.5} strokeLinecap="round">
          <path d="M4 36L36 4" />
          <path d="M4 4h10M4 4v10" />
          <path d="M36 36H26M36 36V26" />
          <circle cx="20" cy="20" r="3" />
        </svg>
      </div>
      <div className="flex flex-col gap-1">
        <span className="font-semibold">{pattern.title}</span>
        <span className="text-[13px] text-subtle">{pattern.summary}</span>
        {href ? (
          <Button asChild variant="outline" className="mt-1 h-9 self-start rounded-lg px-3 text-[13px] font-semibold text-side-blue-text">
            <Link to={href}>
              Open full analysis <ExternalLink aria-hidden />
            </Link>
          </Button>
        ) : null}
      </div>
    </div>
  );
}

export function PlayerSheet({ team, player, onClose }: { team: TeamSummary; player: PlayerProfile | null; onClose: () => void }) {
  const games = player?.champions.reduce((a, c) => a + c.games, 0) ?? 0;
  const wins = player?.champions.reduce((a, c) => a + c.wins, 0) ?? 0;
  // Champion pool, optionally for one side only (games and wins on that side; champions he never played there drop out).
  const [poolSide, setPoolSide] = useState<SideScope>("all");
  const hasSides = !!player?.champions.length && player.champions.every((c) => c.bySide);
  const side = hasSides ? poolSide : "all";
  const pool = (player?.champions ?? [])
    .map((c) => (side === "all" ? c : { ...c, games: c.bySide![side].games, wins: c.bySide![side].wins }))
    .filter((c) => c.games > 0)
    .sort((a, b) => b.games - a.games || b.wins - a.wins);
  const poolGames = pool.reduce((a, c) => a + c.games, 0);

  return (
    <Sheet open={!!player} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="gap-7 overflow-y-auto border-line-strong bg-surface p-6 data-[side=right]:w-full data-[side=right]:sm:max-w-[min(1040px,94vw)]">
        {player ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-5 pr-10">
            <SheetHeader className="flex-row items-center gap-4 p-0">
              <PlayerAvatar handle={player.handle} role={player.role} imageUrl={player.imageUrl} size="lg" />
              <div className="flex flex-col gap-1">
                <SheetTitle className="font-heading text-[26px] font-bold">{player.handle}</SheetTitle>
                <SheetDescription className="flex items-center gap-2 text-subtle">
                  {ROLE_LABEL[player.role]} · {team.name}
                  {player.roleProvenance ? <SourceTag provenance={player.roleProvenance} /> : null}
                </SheetDescription>
              </div>
            </SheetHeader>

            <div className="grid min-w-[300px] flex-[0_1_420px] grid-cols-3 gap-2.5">
              {[
                ["Games", String(games)],
                ["Win rate", `${pct(wins, games)}%`],
                ["Champions", String(player.champions.length)],
              ].map(([label, value]) => (
                <Tile key={label}>
                  <span className="text-xs text-subtle">{label}</span>
                  <span className="tabular font-heading text-2xl font-bold">{value}</span>
                </Tile>
              ))}
            </div>
            </div>

            {/* Two columns on wide screens: champion pool | patterns. */}
            <div className="grid items-start gap-7 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            <section aria-labelledby="pool-h" className="flex flex-col gap-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <h3 id="pool-h" className="m-0 flex items-center gap-2 text-[17px] font-semibold">
                  Champion pool <SourceTag provenance={{ source: "event", assumptions: [] }} />
                </h3>
                <span className="text-xs text-subtle">
                  {pool.length} champions{side === "all" ? "" : ` · ${poolGames} ${side} side games`}
                </span>
              </div>
              {hasSides ? (
                <Segmented<SideScope>
                  size="sm"
                  label="Champion pool by side"
                  value={side}
                  onChange={setPoolSide}
                  className="self-start"
                  options={[
                    { value: "all", label: "All games" },
                    { value: "blue", label: "Blue side" },
                    { value: "red", label: "Red side" },
                  ]}
                />
              ) : null}
              {/* Long pools scroll inside this box (about 9 rows) instead of stretching the panel. */}
              <ScrollBox label="Champion pool" maxHeight={380} className="[&_thead_th]:sticky [&_thead_th]:top-0 [&_thead_th]:z-10 [&_thead_th]:bg-background [&_[data-slot=table-container]]:overflow-visible">
                <Table className="tabular text-[13px]">
                  <TableHeader>
                    <TableRow className="bg-background hover:bg-background">
                      <TableHead className="px-3.5 text-subtle">Champion</TableHead>
                      <TableHead className="px-3.5 text-right text-subtle">Games</TableHead>
                      <TableHead className="px-3.5 text-right text-subtle">Record</TableHead>
                      <TableHead className="px-3.5 text-right text-subtle">Win rate</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {pool.map((c) => (
                      <TableRow key={c.champion}>
                        <TableCell className="px-3.5 font-medium">
                          <span className="flex items-center gap-2">
                            <ChampionIcon name={c.champion} /> {c.champion}
                          </span>
                        </TableCell>
                        <TableCell className="px-3.5 text-right">{c.games}</TableCell>
                        <TableCell className="px-3.5 text-right text-subtle">
                          {c.wins}–{c.games - c.wins}
                        </TableCell>
                        <TableCell className="px-3.5 text-right font-semibold text-side-blue-text">{pct(c.wins, c.games)}%</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </ScrollBox>
            </section>

            <section aria-labelledby="patterns-h" className="flex flex-col gap-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <h3 id="patterns-h" className="m-0 flex items-center gap-2 text-[17px] font-semibold" title="Lane-specific macro analysis: what this player does in the fog of war, and when">
                  <FogIcon className="size-5" /> Fog Reads
                </h3>
                <span className="text-xs text-subtle">{player.patterns.length ? `${player.patterns.length} of ${patternsFor(player).length} analysed` : player.role === "jungle" ? "First clear: sample analysis" : "Analysis to be defined"}</span>
              </div>
              {patternsFor(player).map((pt) => (
                <PatternCard key={pt.id} pattern={pt} team={team} player={player} />
              ))}
            </section>
            </div>

            <AtAGlance patterns={patternsFor(player)} />
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
