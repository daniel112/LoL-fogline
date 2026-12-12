import { useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, readFrom, shareCard } from "@/components/PlayerHero";
import { PlayerAvatar } from "@/components/Avatars";
import { Panel, SectionHeader } from "@/components/Panel";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { source } from "@/data/source";
import type { DuoSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { cn } from "@/lib/utils";
import { MeanTile, NotableBadge, ShareBars } from "@/features/mid/Stats";
import { DuoGameView } from "./DuoGameView";
import { DuoMap } from "./DuoMap";
import { duoConclusions } from "./duoConclusions";

export function DuoPage() {
  // The data is keyed by the mid. From the jungler's side the URL is /players/<jungler>/duo/<mid>.
  const { teamId = "", playerId = "", midId } = useParams();
  const mid = midId ?? playerId;
  const state = useData(() => source.getDuo(teamId, mid), [teamId, mid]);
  return <Loaded state={state}>{(data) => <Duo data={data} viewerId={playerId} />}</Loaded>;
}

const STRENGTH = {
  clear: { label: "Clear", cls: "bg-good/15 text-good" },
  lead: { label: "Small sample", cls: "bg-ward/15 text-ward" },
  plain: null,
} as const;

function RateTile({ label, k, n, league, direction, extra, tag }: { label: string; k: number; n: number; league: number | null; direction?: "higher" | "lower" | null; extra?: string; tag: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label} <span className="flex items-center gap-1.5"><NotableBadge direction={direction} />{tag}</span>
      </span>
      <span className="tabular font-heading text-[28px] font-bold">{n ? `${Math.round((100 * k) / n)}%` : "—"}</span>
      <span className="tabular text-xs text-subtle">
        {extra ?? `${k} of ${n}`} · league {league === null ? "—" : `${Math.round(league * 100)}%`}
      </span>
    </div>
  );
}

function Duo({ data, viewerId }: { data: DuoSummary; viewerId: string }) {
  const [params, setParams] = useSearchParams();
  const [picked, setPicked] = useState<string | null>(null);
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const s = data.scopes[scope];
  const { player, partner } = data;
  const jungler = partner?.handle ?? "his jungler";
  const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
  const ids = new Set(games.map((g) => g.id));
  const trips = data.trips.filter((t) => ids.has(t.gameId));
  const skirmishes = data.skirmishes.filter((x) => ids.has(x.gameId));
  const { points, takeaway } = duoConclusions(player.handle, jungler, s);
  // The hero stays on all games whatever the side filter says.
  const A = data.scopes.all;
  const hc = duoConclusions(player.handle, jungler, A);
  // Seen from the jungler: he is the page's player (header, teammate and read switchers), the mid is his partner.
  const asJungler = data.partners.find((p) => p.id === viewerId && p.id !== player.id) ?? null;

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <PlayerHero
          teamId={player.teamId}
          playerId={asJungler ? asJungler.id : player.id}
          handle={asJungler ? asJungler.handle : player.handle}
          teamName={player.teamName}
          role={asJungler ? "jungle" : "mid"}
          imageUrl={asJungler ? asJungler.imageUrl : player.imageUrl}
          title="Mid–jungle 2v2"
          current="mid-jungle-duo"
          partner={asJungler ? { handle: player.handle, imageUrl: player.imageUrl } : partner ? { handle: partner.handle, imageUrl: partner.imageUrl } : undefined}
          description={
            <>
              How often they play off-lane together from 1:30 to 14:00, whether {player.handle} joins {jungler}'s ganks, and how their early 2v2s go. {A.games}{" "}
              games. Being near each other isn't proof of a planned play: there's no ping or voice data.
            </>
          }
          stats={[
            { big: A.tripsPerGame.value === null ? "—" : A.tripsPerGame.value.toFixed(2), label: "Duo trips a game", sub: A.tripsPerGame.league === null ? undefined : `league ${A.tripsPerGame.league.toFixed(2)}`, tone: "team", provenance: A.provenance.trips },
            shareCard("Early 2v2s won", A.twoVsTwo, A.provenance.skirmishes, "signal"),
            shareCard("Joins his side-lane ganks", A.gankJoin, A.provenance.ganks),
          ]}
          read={readFrom(hc.takeaway, hc.points, A.provenance.trips)}
        />

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={s.games}>
          <PinnedCrumb teamId={player.teamId} handle={`${player.handle} + ${jungler}`} title="2v2" />
        </SideFilterBar>

        <div className="flex flex-col gap-3 rounded-2xl border border-line-strong bg-surface p-5">
          <span className="eyebrow">What this means</span>
          <p className="m-0 font-heading text-[17px] leading-snug font-semibold">{takeaway}</p>
          <ul className="m-0 flex list-none flex-col gap-2 p-0 text-[13px]">
            {points.map((c) => (
              <li key={c.text} className="flex items-start gap-2.5">
                <span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-full bg-c9" />
                <span>
                  {c.text}{" "}
                  {STRENGTH[c.strength] ? (
                    <span className={cn("ml-1 rounded-[5px] px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.06em] whitespace-nowrap uppercase", STRENGTH[c.strength]!.cls)}>
                      {STRENGTH[c.strength]!.label}
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
          <p className="m-0 text-[11px] text-faint">"Clear" = the gap from the league is too big to be luck: with this many games, their real rate is almost certainly above (or below) the league's. "Small
            sample" = fewer than 8 cases, too few to tell.</p>
        </div>

        <Panel className="gap-4">
          <SectionHeader title="How much they play together" aside="Per game · 95% interval · league = every mid + jungler in the data" />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <MeanTile label="Duo trips per game" stat={s.tripsPerGame} />
            <RateTile label="Joins his side-lane ganks" {...s.gankJoin} tag={<SourceTag provenance={s.provenance.ganks} />} />
            <RateTile
              label="Early 2v2s won"
              {...s.twoVsTwo}
              extra={`${s.twoVsTwo.k}–${s.twoVsTwo.lost} (${s.twoVsTwo.n - s.twoVsTwo.k - s.twoVsTwo.lost} even)`}
              tag={<SourceTag provenance={s.provenance.skirmishes} />}
            />
            <MeanTile label="Duo gold lead at 10:00" stat={s.duoGold10} format={(v) => `${v >= 0 ? "+" : ""}${Math.round(v)}`} />
          </div>
        </Panel>

        <div className="flex flex-wrap items-start gap-4">
          <Panel className="min-w-0 flex-[1_1_440px] gap-4">
            <SectionHeader
              title={
                <span className="flex items-center gap-2">
                  How their trips end <SourceTag provenance={s.provenance.trips} />
                </span>
              }
              aside={`${s.tripOutcomes[0]?.n ?? 0} duo trips`}
            />
            <ShareBars rows={s.tripOutcomes} color="bg-signal" />
          </Panel>
          {data.partners.length > 1 ? (
            <Panel className="min-w-0 flex-[1_1_440px] gap-3">
              <SectionHeader title={`${player.handle} with each jungler`} aside="All games" />
              {data.partners.map((p) => (
                <div key={p.id} className="flex items-center gap-3 border-b border-line py-2 text-[13px]">
                  <PlayerAvatar handle={p.handle} role="jungle" imageUrl={p.imageUrl} size="sm" />
                  <span className="min-w-0 flex-1 font-semibold">{p.handle}</span>
                  <span className="tabular text-subtle">{p.games} games</span>
                  <span className="tabular">{p.tripsPerGame.toFixed(2)} trips/game</span>
                  <span className="tabular text-subtle">
                    2v2 {p.twoVsTwo.won}–{p.twoVsTwo.lost}
                  </span>
                </div>
              ))}
            </Panel>
          ) : null}
        </div>

        <DuoMap
          trips={trips}
          skirmishes={skirmishes}
          games={games}
          areas={s.tripAreas}
          onPickGame={(id) => {
            setPicked(id);
            requestAnimationFrame(() => document.getElementById("duo-game")?.scrollIntoView({ block: "start" }));
          }}
        />
        <DuoGameView games={games} trips={trips} skirmishes={skirmishes} mid={player.handle} gameId={picked} onGameChange={setPicked} />
      </Page>
    </AssumptionsProvider>
  );
}
