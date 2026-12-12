import { PinnedCrumb, PlayerHero } from "@/components/PlayerHero";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { Panel, SectionHeader } from "@/components/Panel";
import { SideFilterBar } from "@/components/SideFilterBar";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { source } from "@/data/source";
import type { MidRoamSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { mmss, spreadLabel } from "@/lib/stats";
import { leaguePayoff, payoff, roamConclusions } from "./roamConclusions";
import { MeanTile, ShareBars } from "./Stats";
import { WhyRoams } from "./WhyRoams";
import { RoamExplorer } from "./RoamExplorer";
import { RoamGameView } from "./RoamMaps";

export function MidRoamsPage() {
  const { teamId = "", playerId = "" } = useParams();
  const state = useData(() => source.getMidRoams(teamId, playerId), [teamId, playerId]);
  return <Loaded state={state}>{(data) => <MidRoams data={data} />}</Loaded>;
}

function MidRoams({ data }: { data: MidRoamSummary }) {
  const [params, setParams] = useSearchParams();
  const [pickedGame, setPickedGame] = useState<string | null>(null);
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  const s = data.scopes[scope];
  const { player, model } = data;
  const games = scope === "all" ? data.games : data.games.filter((g) => g.side === scope);
  const gameIds = new Set(games.map((g) => g.id));
  const trips = data.trips.filter((t) => gameIds.has(t.gameId));
  const prov = s.provenance;
  const pct = (k: number, n: number) => (n ? `${Math.round((100 * k) / n)}%` : "—");
  // Hero headline: roams a game, how often they're worth it, first roam; and the page's one-line read.
  const roams = trips.filter((t) => t.kind === "roam");
  const { points, takeaway } = roamConclusions(player.handle, roams, s);
  const worth = payoff(roams);
  const league = leaguePayoff(s);
  const roamProv = { source: "derived" as const, assumptions: ["A11", "A7"] };
  // The hero stays on all games whatever the side filter says.
  const A = data.scopes.all;
  const allRoams = data.trips.filter((t) => t.kind === "roam");
  const hc = roamConclusions(player.handle, allRoams, A);
  const hWorth = payoff(allRoams);
  const hLeague = leaguePayoff(A);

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
          title="Roams"
          current="mid-roams"
          stats={[
            { big: A.roamsPerGame.value?.toFixed(1) ?? "—", label: "Roams a game", sub: `average mid ${A.roamsPerGame.league?.toFixed(1) ?? "—"}`, tone: "team", provenance: A.provenance },
            {
              big: hWorth.n ? `${Math.round(hWorth.rate * 100)}%` : "—",
              label: "Worth it",
              sub: hLeague !== null ? `average mid ${Math.round(hLeague * 100)}%` : undefined,
              tone: "signal",
              provenance: roamProv,
            },
            {
              big: A.firstRoam.median === undefined ? "—" : mmss(A.firstRoam.median),
              label: "First roam",
              sub: A.firstRoam.leagueMedian ? `average mid ${mmss(A.firstRoam.leagueMedian)}` : undefined,
              tone: "plain",
              provenance: A.provenance,
            },
          ]}
          read={hc.takeaway ? { text: hc.takeaway, clear: hc.points.find((p) => p.strength === "clear")?.text, provenance: roamProv } : null}
          description={
            <>
              When he leaves mid lane between 1:30 and 14:00, where he goes, and whether it's worth it. {A.games} games. {data.scopeNote}
            </>
          }
        />

        <SideFilterBar value={scope} onChange={(v) => setParams(v === "all" ? {} : { side: v }, { replace: true })} games={s.games}>
          <PinnedCrumb teamId={player.teamId} handle={player.handle} title="Roams" />
        </SideFilterBar>

        <Panel className="gap-4">
          <SectionHeader
            title={
              <span className="flex items-center gap-2">
                How often he roams <SourceTag provenance={prov} />
              </span>
            }
            aside="Per game · 95% interval · league = every laned mid in the data"
          />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
            <MeanTile label="Roams per game" stat={s.roamsPerGame} />
            <MeanTile label="Roams before 8:00" stat={s.roamsBefore8PerGame} />
            <MeanTile label="Lane rotations per game" stat={s.rotationsPerGame} />
            <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
              <span className="text-xs text-subtle">First roam (median)</span>
              <span className="tabular font-heading text-[28px] font-bold">{s.firstRoam.median === undefined ? "—" : mmss(s.firstRoam.median)}</span>
              <span className="tabular text-xs text-subtle">
                {spreadLabel(s.firstRoam, mmss, true) ? `${spreadLabel(s.firstRoam, mmss, true)} · ` : ""}
                league {s.firstRoam.leagueMedian ? mmss(s.firstRoam.leagueMedian) : "—"}
              </span>
            </div>
          </div>
          <p className="m-0 text-xs text-subtle">
            A roam = he leaves the mid lane area (over 3,000 units from it) for a side of the map and comes back. Lane rotations (a team lane swap, 90 s+ away)
            are counted separately and aren't roams.
          </p>
        </Panel>

        <RoamExplorer
          handle={player.handle}
          scope={s}
          trips={trips}
          games={games}
          onPickGame={(id) => {
            setPickedGame(id);
            requestAnimationFrame(() => document.getElementById("roam-game")?.scrollIntoView({ block: "start" }));
          }}
        />

        <div className="flex flex-wrap items-start gap-4">
          <Panel className="min-w-0 flex-[1_1_440px] gap-4">
            <SectionHeader title="What his lane opponent does" aside="While he's away" />
            <ShareBars rows={s.laneOpponent} color="bg-invade" />
            <p className="m-0 text-xs text-subtle">
              {pct(s.fastMoveStarts.k, s.fastMoveStarts.n)} of his roams start with a fast move (Teleport or a global ultimate)
              {s.fastMoveStarts.baseline?.rate != null ? `; league ${Math.round(s.fastMoveStarts.baseline.rate * 100)}%` : ""}.
            </p>
          </Panel>

          {model ? <WhyRoams handle={player.handle} model={model} /> : null}
        </div>

        <RoamGameView games={games} handle={player.handle} gameId={pickedGame} onGameChange={setPickedGame} />
      </Page>
    </AssumptionsProvider>
  );
}
