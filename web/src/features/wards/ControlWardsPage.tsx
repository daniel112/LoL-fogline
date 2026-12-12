import { Info } from "lucide-react";
import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, readFrom, shareCard } from "@/components/PlayerHero";
import { Panel, SectionHeader } from "@/components/Panel";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { source } from "@/data/source";
import type { ControlWardSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { mmss } from "@/lib/stats";
import { MeanTile } from "@/features/mid/Stats";
import { BeforePlacement } from "./BeforePlacement";
import { WardMapTimeline } from "./WardMapTimeline";

export function ControlWardsPage() {
  const { teamId = "", playerId = "" } = useParams();
  const state = useData(() => source.getControlWards(teamId, playerId), [teamId, playerId]);
  return <Loaded state={state}>{(data) => <ControlWards data={data} />}</Loaded>;
}

function TimeTile({ label, median, league, tag }: { label: string; median?: number; league?: number | null; tag: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label} {tag}
      </span>
      <span className="tabular font-heading text-[28px] font-bold">{median === undefined ? "—" : mmss(median)}</span>
      <span className="tabular text-xs text-subtle">median · league {league ? mmss(league) : "—"}</span>
    </div>
  );
}

/** The Fog Read strip: how many Control Wards he buys and places vs an average mid, and the clearest difference. */
function wardRead(handle: string, s: ControlWardSummary["scopes"]["all"]) {
  const b = s.boughtPerGame;
  const pl = s.placedPerGame;
  if (b.value === null) return null;
  const vs = (m: typeof b) => (m.notable ? (m.direction === "higher" ? "more than" : "fewer than") : "about as many as");
  const text = `${handle} buys ${b.value.toFixed(1)} Control Wards a game, ${vs(b)} an average mid${pl.value !== null ? `, and places about ${pl.value.toFixed(1)}` : ""}.`;
  const clear = b.notable
    ? `Bought: ${b.value.toFixed(1)} a game vs ${b.league?.toFixed(1) ?? "—"} for an average mid, clearly ${b.direction === "higher" ? "more" : "fewer"}.`
    : pl.notable && pl.value !== null
      ? `Placed: ${pl.value.toFixed(1)} a game vs ${pl.league?.toFixed(1) ?? "—"} for an average mid, clearly ${pl.direction === "higher" ? "more" : "fewer"}.`
      : undefined;
  return { text, clear, provenance: s.provenance.bought };
}

function ControlWards({ data }: { data: ControlWardSummary }) {
  const [params, setParams] = useSearchParams();
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const s = data.scopes[scope];
  // The hero stays on all games whatever the side filter says.
  const A = data.scopes.all;
  const { player } = data;
  const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
  const ids = new Set(games.map((g) => g.id));
  const placements = data.placements.filter((p) => ids.has(p.gameId));

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <PlayerHero
          teamId={player.teamId}
          playerId={player.id}
          handle={player.handle}
          teamName={player.teamName}
          role="mid"
          imageUrl={player.imageUrl}
          title="Control Ward placements"
          current="control-wards"
          description={
            <>
              How many Control Wards he buys, when, where he places them, and what he did right before. {A.games} games. {data.scopeNote}
            </>
          }
          stats={[
            { big: A.boughtPerGame.value === null ? "—" : A.boughtPerGame.value.toFixed(1), label: "Bought a game", sub: A.boughtPerGame.league === null ? undefined : `league ${A.boughtPerGame.league.toFixed(1)}`, tone: "team", provenance: A.provenance.bought },
            { big: A.placedPerGame.value === null ? "—" : A.placedPerGame.value.toFixed(1), label: "Placed a game", sub: A.placedPerGame.league === null ? undefined : `league ${A.placedPerGame.league.toFixed(1)}`, tone: "signal", provenance: A.provenance.placed },
            { big: A.firstBuy.median === undefined ? "—" : mmss(A.firstBuy.median), label: "First buy", sub: A.firstBuy.leagueMedian ? `league ${mmss(A.firstBuy.leagueMedian)}` : undefined, tone: "plain", provenance: A.provenance.bought },
          ]}
          read={wardRead(player.handle, A)}
        />

        <div role="note" className="flex items-start gap-3 rounded-xl border border-dashed border-ward/60 bg-ward/10 px-4 py-3">
          <Info className="mt-0.5 size-5 shrink-0 text-ward" aria-hidden />
          <div className="flex flex-col gap-1 text-[13px]">
            <span className="font-semibold">Placements are derived, not recorded</span>
            <span className="text-soft">
              GRID's feed doesn't record ward placements, and doesn't include normal (stealth) wards, trinkets or sweepers at all. Purchases are recorded.
              A placement here is inferred: when a Control Ward leaves his inventory away from the fountain, it's counted as placed where he was standing
              (wards land within ~600 units). That can't be checked against the feed, so treat placements as a strong hint, not a fact.
            </span>
          </div>
        </div>

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={s.games}>
          <PinnedCrumb teamId={player.teamId} handle={player.handle} title="Control Wards" />
        </SideFilterBar>

        <Panel className="gap-4">
          <SectionHeader title="How many, and how early" aside="Per game · 95% interval · league = every mid in the data" />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <div className="flex flex-col gap-1.5">
              <MeanTile label="Bought per game" stat={s.boughtPerGame} format={(v) => v.toFixed(1)} />
              <span className="flex items-center gap-1.5 text-[11px] text-faint">
                <SourceTag provenance={s.provenance.bought} /> recorded by GRID
              </span>
            </div>
            <div className="flex flex-col gap-1.5">
              <MeanTile label="Placed per game" stat={s.placedPerGame} format={(v) => v.toFixed(1)} />
              <span className="flex items-center gap-1.5 text-[11px] text-faint">
                <SourceTag provenance={s.provenance.placed} /> inferred
              </span>
            </div>
            <TimeTile label="First buy" median={s.firstBuy.median} league={s.firstBuy.leagueMedian} tag={<SourceTag provenance={s.provenance.bought} />} />
            <TimeTile label="First placement" median={s.firstPlacement.median} league={s.firstPlacement.leagueMedian} tag={<SourceTag provenance={s.provenance.placed} />} />
          </div>
        </Panel>

        <WardMapTimeline placements={placements} games={games} zones={s.zones} />
        <BeforePlacement games={games} handle={player.handle} />
      </Page>
    </AssumptionsProvider>
  );
}
