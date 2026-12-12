import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { PinnedCrumb, PlayerHero, readFrom, shareCard } from "@/components/PlayerHero";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider } from "@/components/SourceTag";
import { source } from "@/data/source";
import type { JungleFirstClear, SideScope } from "@/data/types";
import { useData } from "@/data/useData";
import { HabitPanel } from "@/features/mid/HabitPanel";
import { GameHeatmap } from "./GameHeatmap";
import { ClearRoutes, KeyTimings, OpeningBreakdown, Takeaways } from "./FirstClearSummary";

export function FirstClearPage() {
  const { teamId = "", playerId = "" } = useParams();
  const state = useData(() => source.getJungleFirstClear(teamId, playerId), [teamId, playerId]);
  return <Loaded state={state}>{(data) => <FirstClear data={data} />}</Loaded>;
}

function FirstClear({ data }: { data: JungleFirstClear }) {
  const [params, setParams] = useSearchParams();
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const summary = data.scopes[scope];
  // The hero is the first thing readers see: it stays on all games whatever the side filter says.
  const hero = data.scopes.all;
  const { player } = data;

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <Page className="gap-8 pt-6">
        <PlayerHero
          teamId={player.teamId}
          playerId={player.id}
          handle={player.handle}
          teamName={player.teamName}
          role="jungle"
          imageUrl={player.imageUrl}
          title="First clear route"
          current="jungle-first-clear"
          description={
            <>
              How he opens the game: his first camp until his first gank, his second rotation or 5:30 (a back doesn't end it), over {hero.games} games.{data.scopeNote ? ` ${data.scopeNote}` : ""}
            </>
          }
          stats={hero.timings.slice(0, 3).map((t, i) => ({ big: t.value, label: t.label, tone: i === 0 ? "team" : i === 1 ? "signal" : "plain", provenance: t }))}
          read={hero.insights[0] ? { text: hero.insights[0].text, clear: hero.insights[1]?.text, provenance: hero.insights[0].provenance } : null}
        />

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={summary.games}>
          <PinnedCrumb teamId={player.teamId} handle={player.handle} title="First clear" />
        </SideFilterBar>

        {data.sample ? (
          <div role="note" className="flex flex-col gap-1 rounded-xl border border-dashed border-signal/60 bg-signal/10 px-4 py-3">
            <span className="font-semibold">Sample analysis</span>
            <span className="text-[13px] text-soft">
              The player is real; the numbers, routes and games below are made up until the jungle analysis is exported from the pipeline.
            </span>
          </div>
        ) : null}

        <div className="flex flex-wrap items-stretch gap-4">
          <OpeningBreakdown summary={summary} />
          <KeyTimings summary={summary} />
        </div>
        <ClearRoutes side={scope} map={summary.clearMap} onSide={(s) => setParams({ side: s }, { replace: true })} />
        <Takeaways summary={summary} />
        {data.habits?.length ? <HabitPanel handle={player.handle} role="jungler" habits={data.habits} /> : null}
        <GameHeatmap games={data.games} playerHandle={player.handle} />
      </Page>
    </AssumptionsProvider>
  );
}
