import { ArrowRight, ChevronRight, CircleAlert, MousePointerClick, Swords } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { Segmented } from "@/components/Segmented";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { StickyBar } from "@/components/StickyBar";
import { brandOf, inkOn } from "@/components/TeamBanner";
import { source } from "@/data/source";
import type { TeamScouting, Teamfight, TeamfightBaseline, TeamfightGame, TeamfightSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { toView } from "@/lib/rift";
import { MIN_N, mmss, wilson } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { paths } from "@/routes";
import { FightDetail } from "./FightDetail";
import { FightList, WhyTheyWin } from "./ObjectiveBreakdown";

export function TeamfightsPage() {
  const { teamId = "" } = useParams();
  const state = useData(() => Promise.all([source.getTeam(teamId), source.getTeamfights(teamId)]), [teamId]);
  return <Loaded state={state}>{([team, tf]) => <Teamfights team={team} data={tf} />}</Loaded>;
}

type Scope = "season" | "last10" | "all";

export const RESULT_LABEL = { won: "Won", lost: "Lost", trade: "Draw" } as const;
export const RESULT_FILL = { won: "fill-win", lost: "fill-loss", trade: "fill-neutral" } as const;
export const RESULT_TEXT = { won: "text-win", lost: "text-loss", trade: "text-subtle" } as const;
const pct = (x: number) => Math.round(x * 100);
/** Latest game first: series start time, then game number. */
const gameOrder = (g?: TeamfightGame) => (g ? `${g.date}#${String(g.number).padStart(2, "0")}` : "");
export const gameLabel = (g: TeamfightGame) => `${g.date.slice(0, 10)} · G${g.number}`;

interface Tally {
  n: number;
  won: number;
  lost: number;
  trade: number;
}
const tally = (fs: Teamfight[]): Tally => ({
  n: fs.length,
  won: fs.filter((f) => f.result === "won").length,
  lost: fs.filter((f) => f.result === "lost").length,
  trade: fs.filter((f) => f.result === "trade").length,
});
/** "above" / "below" when there are enough fights and the 95% interval excludes the league's rate. */
function versus(t: Tally, league: number): "above" | "below" | null {
  if (t.n < MIN_N) return null;
  const [lo, hi] = wilson(t.won, t.n);
  return lo > league ? "above" : hi < league ? "below" : null;
}
/** "53 won, 27 lost, 9 drawn": a draw = both teams got the same number of kills. */
const record = (t: Tally) => `${t.won} won, ${t.lost} lost${t.trade ? `, ${t.trade} drawn` : ""}`;

function Teamfights({ team: scouting, data }: { team: TeamScouting; data: TeamfightSummary }) {
  const team = scouting.team;
  const { colour, banner, logoUrl, filter } = brandOf(team);   // colour: readable on the dark page
  const ink = inkOn(banner);
  const headerRef = useRef<HTMLElement>(null);
  const [params, setParams] = useSearchParams();
  const update = (changes: Record<string, string | null>) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v === null) next.delete(k);
          else next.set(k, v);
        }
        return next;
      },
      { replace: true },
    );

  const season = useMemo(() => data.games.reduce((y, g) => (g.date.slice(0, 4) > y ? g.date.slice(0, 4) : y), ""), [data.games]);
  const scope = (params.get("scope") as Scope) || "season";
  const group = params.get("group");
  const fightId = params.get("fight");

  const games = useMemo(() => new Map(data.games.map((g) => [g.id, g])), [data.games]);
  const scopedGames = useMemo(() => {
    const sorted = [...data.games].sort((a, b) => gameOrder(b).localeCompare(gameOrder(a)));
    if (scope === "last10") return sorted.slice(0, 10);
    if (scope === "season") return sorted.filter((g) => g.date.startsWith(season));
    return sorted;
  }, [data.games, scope, season]);
  const inScope = useMemo(() => new Set(scopedGames.map((g) => g.id)), [scopedGames]);
  const fights = useMemo(() => data.fights.filter((f) => inScope.has(f.gameId)), [data.fights, inScope]);
  const teamfights = useMemo(() => fights.filter((f) => f.kind === "teamfight"), [fights]);
  const gameId = params.get("game") && inScope.has(params.get("game")!) ? params.get("game")! : (scopedGames[0]?.id ?? null);
  const selected = data.fights.find((f) => f.id === fightId) ?? null;
  const groupFights = useMemo(() => (group ? teamfights.filter((f) => f.group === group) : teamfights), [teamfights, group]);
  const [showMap, setShowMap] = useState(false);

  // Average team: the team's own league by default (?vs=all for every league), for the same season(s) as the games.
  const vs = params.get("vs") === "all" ? "all" : "own";
  const yearKey = scope === "all" ? "all" : (scopedGames[0]?.date.slice(0, 4) ?? "all");
  const legacy = { label: "league", games: 0, won: data.stats.winRate.league, evenWon: data.stats.evenWinRate.league, byGroup: data.stats.leagueByGroup, splits: data.stats.leagueSplits };
  // Older exports have no baselines: fall back to the single league-wide one.
  const pickBaseline = (m: "own" | "all") => data.baseline?.[m]?.[yearKey] ?? data.baseline?.[m]?.all ?? legacy;
  const bl = pickBaseline(vs);
  const avg = vs === "all" ? "average team across all leagues" : `average ${bl.label} team`;
  const scopeLabel = scope === "season" ? `${season} season` : scope === "last10" ? "last 10 games" : "all games";
  const select = (id: string) => {
    update({ fight: id });
    requestAnimationFrame(() => document.getElementById("fight-detail")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };
  const pickGroup = (g: string | null) => {
    update({ group: g });
    if (g) requestAnimationFrame(() => document.getElementById("tf-objectives")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  return (
    <AssumptionsProvider assumptions={scouting.assumptions}>
      <StickyBar
        watch={headerRef}
        colour={banner}
        ink={ink}
        logoUrl={logoUrl}
        logoFilter={filter}
        crumbs={[{ label: "All teams", to: paths.home() }, { label: team.name, to: paths.team(team.id) }, { label: "Teamfights" }]}
      />
      <header ref={headerRef} style={{ background: banner, color: ink }}>
        <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-6 px-6 pt-5 pb-8">
          <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-sm">
            <Link to={paths.home()} className="no-underline opacity-75 hover:opacity-100" style={{ color: ink }}>
              All teams
            </Link>
            <span className="opacity-40">/</span>
            <Link to={paths.team(team.id)} className="no-underline opacity-75 hover:opacity-100" style={{ color: ink }}>
              {team.name}
            </Link>
            <span className="opacity-40">/</span>
            <span className="font-semibold" aria-current="page">
              Teamfights
            </span>
          </nav>
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex items-end gap-4">
              {logoUrl ? <img src={logoUrl} alt="" className="size-16 object-contain" style={{ filter }} /> : null}
              <div className="flex flex-col gap-1">
                <span className="text-[13px] font-semibold tracking-[0.16em] uppercase opacity-80">
                  {team.name} · {teamfights.length} teamfights in {scopedGames.length} games ({scopeLabel})
                </span>
                <h1 className="m-0 flex items-center gap-3 font-heading text-[44px] leading-none font-bold tracking-tight">
                  <Swords className="size-9" aria-hidden /> Teamfights
                </h1>
              </div>
            </div>
          </div>
        </div>
      </header>

      <Page className="gap-8 pt-8">
        <div className="flex flex-wrap items-center gap-3 text-[13px] text-subtle">
          Games
          <Segmented
            label="Which games"
            value={scope}
            onChange={(v) => update({ scope: v === "season" ? null : v, game: null, fight: null })}
            options={[
              { value: "season", label: `${season} season` },
              { value: "last10", label: "Last 10 games" },
              { value: "all", label: "All games" },
            ]}
          />
          <span className="ml-4">Compare with</span>
          <Segmented
            label="Compare with"
            value={vs}
            onChange={(v) => update({ vs: v === "own" ? null : v })}
            options={[
              { value: "own", label: `${pickBaseline("own").label} teams` },
              { value: "all", label: "All leagues" },
            ]}
          />
        </div>
        <Findings bl={bl} avg={avg} data={data} teamfights={teamfights} name={team.name} scopeLabel={scopeLabel} onPickGroup={pickGroup} />
        <Caveats items={data.caveats} />

        <section id="tf-objectives" aria-labelledby="tf-objectives-h" className="flex scroll-mt-20 flex-col gap-4">
          <SectionHeader id="tf-objectives-h" title="Fights by objective" accent={colour} aside={`Teamfights, ${scopeLabel}`} />
          <div className="grid gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <ObjectiveTable avg={avg} bl={bl} fights={teamfights} league={bl.byGroup} selected={group} onPick={pickGroup} provenance={data.provenance.fight} name={team.name} colour={colour} />
            <Panel className="gap-5">
              <WhyTheyWin games={games} fights={groupFights} group={group} name={team.name} colour={colour} avg={avg} splits={bl.splits} provenance={data.provenance.fight} />
              <div className="border-t border-line pt-4">
                <FightList key={`${group}-${scope}`} fights={groupFights} games={games} selected={fightId} onOpen={select} />
              </div>
              <div className="flex flex-col gap-3 border-t border-line pt-4">
                <button type="button" onClick={() => setShowMap(!showMap)} aria-expanded={showMap} className="self-start text-[13px] font-semibold text-soft hover:text-foreground">
                  {showMap ? "▾ Hide map" : "▸ Show where these fights happen"}
                </button>
                {showMap ? (
                  <>
                    <FightMap fights={groupFights} selected={selected} onSelect={select} />
                    <Legend />
                  </>
                ) : null}
              </div>
            </Panel>
          </div>
        </section>

        <section aria-labelledby="tf-games-h" className="flex flex-col gap-4">
          <SectionHeader id="tf-games-h" title="Game by game" accent={colour} aside="Every fight in one game, in order" />
          <GameStrip
            games={scopedGames}
            gameId={gameId}
            fights={gameId ? fights.filter((f) => f.gameId === gameId) : []}
            skirmishes={params.get("skirmishes") === "1"}
            selected={selected?.id ?? null}
            onGame={(id) => update({ game: id })}
            onSkirmishes={(on) => update({ skirmishes: on ? "1" : null })}
            onSelect={select}
          />
        </section>

        <section id="fight-detail" aria-labelledby="tf-detail" className="flex scroll-mt-20 flex-col gap-4">
          <SectionHeader
            id="tf-detail"
            title={selected && games.get(selected.gameId) ? `The fight: ${team.name} vs ${games.get(selected.gameId)!.opponent}` : "The fight"}
            accent={colour}
            aside={selected ? `${RESULT_LABEL[selected.result]} ${selected.kills.us}–${selected.kills.them} for ${team.name}` : undefined}
          />
          {selected ? (
            <FightDetail teamId={team.id} teamName={team.name} colour={colour} fight={selected} game={games.get(selected.gameId)!} provenance={data.provenance} />
          ) : (
            <Panel>
              <p className="m-0 text-subtle">Open a fight from a finding, the map or a game to see who was there, who had the advantage, and how it went.</p>
            </Panel>
          )}
        </section>
      </Page>
    </AssumptionsProvider>
  );
}

interface Finding {
  text: string;
  detail: string;
  tone: "good" | "bad";
  group?: string;
}

function Findings({ bl, avg, data, teamfights, name, scopeLabel, onPickGroup }: { bl: TeamfightBaseline; avg: string; data: TeamfightSummary; teamfights: Teamfight[]; name: string; scopeLabel: string; onPickGroup: (g: string) => void }) {
  const even = tally(teamfights.filter((f) => f.present.us === f.present.them));
  const evenLeague = bl.evenWon;
  const evenVs = versus(even, evenLeague);
  const findings: (Finding & { gap: number })[] = [];
  const groups = [...new Set(teamfights.map((f) => f.group))];
  for (const g of groups) {
    const t = tally(teamfights.filter((f) => f.group === g));
    const lg = bl.byGroup[g] ?? evenLeague;
    const v = versus(t, lg);
    if (!v || g === "No objective") continue;
    findings.push({
      text: `${v === "above" ? "Win" : "Lose"} ${g} fights: ${pct(t.won / t.n)}% won vs ${pct(lg)}% for the ${avg}`,
      detail: `${record(t)}${t.trade ? " (draw = equal kills)" : ""}`,
      tone: v === "above" ? "good" : "bad",
      group: g,
      gap: Math.abs(t.won / t.n - lg),
    });
  }
  findings.sort((a, b) => (a.tone === b.tone ? b.gap - a.gap : a.tone === "bad" ? -1 : 1));
  const shown = findings.slice(0, 3);
  const verdict = evenVs === "above" ? "better than" : evenVs === "below" ? "worse than" : "about the same as";
  return (
    <Panel className="gap-4 border-fog/40 bg-fog/5">
      <p className="m-0 flex flex-wrap items-center gap-2 font-heading text-[21px] leading-snug font-semibold">
        {even.n
          ? `At even numbers, ${name} win ${pct(even.won / even.n)}% of teamfights (${even.won} of ${even.n}): ${verdict} the ${avg} (${pct(evenLeague)}%).`
          : `No even-numbers teamfights in the ${scopeLabel}.`}
        <SourceTag provenance={data.stats.evenWinRate.provenance} />
      </p>
      {shown.length ? (
        <div className="grid gap-2.5 md:grid-cols-3">
          {shown.map((f) => (
            <button
              key={f.text}
              type="button"
              onClick={() => f.group && onPickGroup(f.group)}
              className={cn(
                "flex flex-col items-start gap-1 rounded-xl border bg-background px-4 py-3 text-left transition-colors hover:bg-surface-hover",
                f.tone === "good" ? "border-good/50" : "border-loss/50",
              )}
            >
              <span className={cn("text-[15px] font-semibold", f.tone === "good" ? "text-good" : "text-loss")}>{f.text}</span>
              <span className="flex items-center gap-1 text-xs text-subtle">
                {f.detail} · see them <ArrowRight className="size-3" aria-hidden />
              </span>
            </button>
          ))}
        </div>
      ) : (
        <p className="m-0 text-sm text-subtle">No objective fight stands out from the {avg} in the {scopeLabel} (needs {MIN_N}+ fights and a clear gap).</p>
      )}
    </Panel>
  );
}

const VERDICT = {
  above: { label: "Better than average", className: "bg-good/15 text-good" },
  below: { label: "Worse than average", className: "bg-loss/15 text-loss" },
  even: { label: "About average", className: "bg-raised text-subtle" },
  unclear: { label: "Not clear yet", className: "border border-line-strong text-subtle" },
  few: { label: "Too few to tell", className: "text-faint" },
} as const;

function ObjectiveTable({ avg, bl, fights, league, selected, onPick, provenance, name, colour }: { avg: string; bl: TeamfightBaseline; fights: Teamfight[]; league: Record<string, number>; selected: string | null; onPick: (g: string | null) => void; provenance: TeamfightSummary["provenance"]["fight"]; name: string; colour: string }) {
  const rows = [...new Set(fights.map((f) => f.group))]
    .map((g) => ({ g, t: tally(fights.filter((f) => f.group === g)) }))
    .sort((a, b) => b.t.n - a.t.n);
  if (!rows.length) return <Panel><p className="m-0 text-subtle">No teamfights in these games.</p></Panel>;
  return (
    <Panel className="gap-0 p-0 sm:p-0">
      <p className="m-0 flex items-center gap-2 border-b border-line px-5 py-2.5 text-xs text-soft">
        <MousePointerClick className="size-3.5" aria-hidden /> Pick an objective to see what decides those fights and list them on the right.
      </p>
      <table className="w-full border-collapse text-[13px]">
        <thead className="text-left text-xs text-subtle">
          <tr>
            <th className="px-5 py-3 font-semibold">Fighting for</th>
            <th className="px-2 py-3 text-right font-semibold">Fights</th>
            <th className="px-2 py-3 text-right font-semibold">{name} win</th>
            <th className="px-2 py-3 text-right font-semibold first-letter:uppercase">{avg.replace(" across all leagues", ", all leagues")}</th>
            <th className="px-5 py-3 text-right font-semibold">
              <SourceTag provenance={provenance} />
            </th>
          </tr>
        </thead>
        <tbody>
          <PickRow label="All teamfights" picked={selected === null} colour={colour} onPick={() => onPick(null)} title="Every teamfight">
            <td className="tabular px-2 py-2.5 text-right text-subtle">{fights.length}</td>
            <td className="tabular px-2 py-2.5 text-right text-[15px] font-semibold">{fights.length ? pct(tally(fights).won / fights.length) : 0}%</td>
            <td className="px-2 py-2.5" />
            <td className="px-5 py-2.5" />
          </PickRow>
          {rows.map(({ g, t }) => {
            const lg = league[g] ?? 0.43;
            const v = versus(t, lg);
            // A big gap on few fights isn't "average": it's not settled yet.
            const verdict = VERDICT[v ?? (t.n < MIN_N ? "few" : Math.abs(t.won / t.n - lg) >= 0.1 ? "unclear" : "even")];
            return (
              <PickRow key={g} label={g} picked={g === selected} colour={colour} onPick={() => onPick(g === selected ? null : g)} title={record(t)}>
                <td className="tabular px-2 py-2.5 text-right text-subtle">{t.n}</td>
                <td className="tabular px-2 py-2.5 text-right text-[15px] font-semibold">{pct(t.won / t.n)}%</td>
                <td className="tabular px-2 py-2.5 text-right text-subtle">{pct(lg)}%</td>
                <td className="px-5 py-2.5 text-right">
                  <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap", verdict.className)}>{verdict.label}</span>
                </td>
              </PickRow>
            );
          })}
        </tbody>
      </table>
      <p className="m-0 border-t border-line px-5 py-3 text-xs leading-relaxed text-subtle">
        Win = more kills than the other team in the fight (a draw, equal kills, counts as not won). The {avg} = {bl.games} games{bl.label === "all leagues" ? " across LCK, LEC, LCS / LTA" : ` in the ${bl.label}`}, fighting for the same thing; switch at the top of the page.
        &ldquo;Better&rdquo; or &ldquo;worse&rdquo; only when the gap is too big to be luck. &ldquo;Not clear yet&rdquo; = a big gap, but not enough fights to rule out luck; with fewer than {MIN_N} fights it&apos;s too early to say.
      </p>
    </Panel>
  );
}

/** A table row that works like a radio button: a marker on the left, a chevron on the right, highlighted when picked. */
function PickRow({ label, picked, colour, onPick, title, children }: { label: string; picked: boolean; colour: string; onPick: () => void; title?: string; children: React.ReactNode }) {
  return (
    <tr
      onClick={onPick}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " " ? (e.preventDefault(), onPick()) : undefined)}
      tabIndex={0}
      aria-selected={picked}
      title={title}
      className={cn("group cursor-pointer border-t border-line hover:bg-surface-hover focus-visible:outline-2", picked && "bg-raised")}
      style={picked ? { boxShadow: `inset 3px 0 0 ${colour}` } : undefined}
    >
      <td className="px-5 py-2.5 font-semibold whitespace-nowrap">
        <span className="flex items-center gap-2.5">
          <span aria-hidden className="flex size-4 shrink-0 items-center justify-center rounded-full border-2" style={{ borderColor: picked ? colour : "var(--fl-line-strong)" }}>
            {picked ? <span className="size-2 rounded-full" style={{ background: colour }} /> : null}
          </span>
          {label}
          <ChevronRight className={cn("size-4 text-faint transition-transform group-hover:translate-x-0.5 group-hover:text-soft", picked && "text-soft")} aria-hidden />
        </span>
      </td>
      {children}
    </tr>
  );
}

function FightMap({ fights, selected, onSelect }: { fights: Teamfight[]; selected: Teamfight | null; onSelect: (id: string) => void }) {
  return (
    <RiftMap label={`Map of ${fights.length} fights`}>
      {fights.map((f) => {
        const p = toView(f.pos);
        return (
          <circle
            key={f.id}
            cx={p.x}
            cy={p.y}
            r={5 + Math.min(f.kills.us + f.kills.them, 8) * 0.8}
            className={cn(RESULT_FILL[f.result], "cursor-pointer stroke-background opacity-85 hover:opacity-100")}
            strokeWidth={1.5}
            onClick={() => onSelect(f.id)}
          >
            <title>{`${mmss(f.t0)} · ${RESULT_LABEL[f.result]} ${f.kills.us}–${f.kills.them} · click to open`}</title>
          </circle>
        );
      })}
      {selected && fights.some((f) => f.id === selected.id) ? (
        <circle cx={toView(selected.pos).x} cy={toView(selected.pos).y} r={15} fill="none" className="stroke-foreground" strokeWidth={2.5} />
      ) : null}
    </RiftMap>
  );
}

function Legend() {
  return (
    <div className="flex flex-wrap items-center gap-4 text-xs text-subtle">
      {(["won", "lost", "trade"] as const).map((r) => (
        <span key={r} className="flex items-center gap-1.5">
          <svg width="10" height="10" aria-hidden>
            <circle cx="5" cy="5" r="5" className={RESULT_FILL[r]} />
          </svg>
          {RESULT_LABEL[r]}
        </span>
      ))}
      <span>Bigger = more kills · click a fight to open it</span>
    </div>
  );
}

function GameStrip({
  games,
  gameId,
  fights,
  skirmishes,
  selected,
  onGame,
  onSkirmishes,
  onSelect,
}: {
  games: TeamfightGame[];
  gameId: string | null;
  fights: Teamfight[];
  skirmishes: boolean;
  selected: string | null;
  onGame: (id: string) => void;
  onSkirmishes: (on: boolean) => void;
  onSelect: (id: string) => void;
}) {
  const game = games.find((g) => g.id === gameId);
  if (!game) return <Panel><p className="m-0 text-subtle">No games in this range.</p></Panel>;
  const shown = fights.filter((f) => skirmishes || f.kind === "teamfight").sort((a, b) => a.t0 - b.t0);
  const W = 1000;
  const x = (t: number) => 20 + (t / Math.max(game.duration, 1)) * (W - 40);
  const ticks = Array.from({ length: Math.floor(game.duration / 300) + 1 }, (_, i) => i * 300);
  return (
    <Panel className="gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-[13px] text-subtle">
          Game
          <select value={game.id} onChange={(e) => onGame(e.target.value)} className="h-[38px] max-w-[340px] rounded-[10px] border border-line-strong bg-surface px-2.5 text-[13px] text-foreground">
            {games.map((g) => (
              <option key={g.id} value={g.id}>
                {gameLabel(g)} vs {g.opponent} · {g.won ? "won" : "lost"}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-[13px] text-subtle">
          <input type="checkbox" checked={skirmishes} onChange={(e) => onSkirmishes(e.target.checked)} className="size-4 accent-[var(--fl-fog)]" />
          Show skirmishes
        </label>
      </div>
      <svg viewBox={`0 0 ${W} 56`} className="block h-auto w-full" role="img" aria-label={`${shown.length} fights in this game on a timeline`}>
        <line x1={20} x2={W - 20} y1={24} y2={24} className="stroke-line-strong" strokeWidth={2} />
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={19} y2={29} className="stroke-line-strong" />
            <text x={x(t)} y={48} textAnchor="middle" fontSize={11} className="fill-faint font-sans">
              {t / 60}:00
            </text>
          </g>
        ))}
        {shown.map((f) => (
          <circle
            key={f.id}
            cx={x(f.t0)}
            cy={24}
            r={f.kind === "teamfight" ? 7 + Math.min(f.kills.us + f.kills.them, 8) * 0.6 : 5}
            className={cn(RESULT_FILL[f.result], "cursor-pointer stroke-background", f.id === selected && "stroke-foreground")}
            strokeWidth={f.id === selected ? 3 : 1.5}
            onClick={() => onSelect(f.id)}
          >
            <title>{`${mmss(f.t0)} · ${f.group} · ${RESULT_LABEL[f.result]} ${f.kills.us}–${f.kills.them}`}</title>
          </circle>
        ))}
      </svg>
      {shown.length ? (
        <div className="flex flex-wrap gap-2">
          {shown.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => onSelect(f.id)}
              className={cn("flex items-center gap-2 rounded-full border border-line-strong px-3 py-1.5 text-[13px] hover:bg-surface-hover", f.id === selected && "border-foreground bg-raised")}
            >
              <span className="tabular text-subtle">{mmss(f.t0)}</span>
              <span>{f.group}</span>
              <span className={cn("tabular font-semibold", RESULT_TEXT[f.result])}>
                {f.kills.us}–{f.kills.them}
              </span>
              {f.kind === "skirmish" ? <span className="text-xs text-faint">skirmish</span> : null}
            </button>
          ))}
        </div>
      ) : (
        <p className="m-0 text-sm text-subtle">No teamfights in this game{skirmishes ? "" : " (try showing skirmishes)"}.</p>
      )}
    </Panel>
  );
}

function Caveats({ items }: { items: string[] }) {
  return (
    <details className="group rounded-2xl border border-line bg-surface px-5 py-3">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-semibold text-soft">
        <CircleAlert className="size-4 text-ward" aria-hidden /> What the data can't see
        <span className="text-xs font-normal text-subtle group-open:hidden">(show)</span>
      </summary>
      <ul className="m-0 mt-3 flex list-disc flex-col gap-1.5 pl-5 text-sm text-subtle">
        {items.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
    </details>
  );
}
