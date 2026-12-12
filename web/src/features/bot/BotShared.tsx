import { ChevronRight, Info } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { PinnedCrumb, PlayerHero, type HeroRead, type HeroStat } from "@/components/PlayerHero";
import { ChampionIcon } from "@/components/ChampionIcon";
import { Panel, SectionHeader } from "@/components/Panel";
import { ScrollBox } from "@/components/ScrollBox";
import { SideFilterBar } from "@/components/SideFilterBar";
import { SourceTag } from "@/components/SourceTag";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { source } from "@/data/source";
import type { BotLaneSummary, BotRate, LaneMatchupRaw, LaneMatchupRow, LaneMatchups, MatchupPick, MeanStat, Provenance, SideScope } from "@/data/types";
import { useData } from "@/data/useData";
import { MIN_N, mmss, spreadLabel } from "@/lib/stats";
import { cn } from "@/lib/utils";
import type { Conclusion } from "@/features/mid/roamConclusions";
import { NotableBadge } from "@/features/mid/Stats";

/** Bot lane Fog Reads: three pages over one export (teams/<id>/bot-lane/<player>.json, docs/bot-analyzer.md). */

export type BotRead = "lane" | "first-back" | "dragons";

export const READ_TITLE: Record<BotRead, string> = { lane: "Lane Matchup", "first-back": "First back timing", dragons: "Dragon-side setups" };
const READ_KIND = { lane: "bot-lane-matchup", "first-back": "bot-first-back", dragons: "bot-dragon-setup" } as const;

export function useBotLane() {
  const { teamId = "", playerId = "" } = useParams();
  return useData(() => source.getBotLane(teamId, playerId), [teamId, playerId]);
}

export function useScope(): [SideScope, (v: SideScope) => void] {
  const [params, setParams] = useSearchParams();
  const scope = (["all", "blue", "red"] as const).find((s) => s === params.get("side")) ?? "all";
  return [scope, (v) => setParams(v === "all" ? {} : { side: v }, { replace: true })];
}

/* ---------- formatting ---------- */

export const pctOf = (r: { k: number; n: number }) => (r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—");
export const lg = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `${Math.round(x * 100)}%`);
export const signed = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "—" : `${v >= 0 ? "+" : ""}${digits ? v.toFixed(digits) : Math.round(v).toLocaleString("en-US")}`;
export const clock = (s: number | null | undefined) => (s === null || s === undefined ? "—" : mmss(s));

/* ---------- page shell ---------- */

export function BotShell({
  data,
  read,
  description,
  note,
  scope,
  onScope,
  games,
  children,
  stats,
  hero,
}: {
  data: BotLaneSummary;
  read: BotRead;
  description: ReactNode;
  note: ReactNode;
  scope: SideScope;
  onScope: (v: SideScope) => void;
  games: number;
  children: ReactNode;
  stats?: HeroStat[];
  hero?: HeroRead;
}) {
  const { player } = data;
  return (
    <>
      <PlayerHero
        teamId={player.teamId}
        playerId={player.id}
        handle={player.handle}
        teamName={player.teamName}
        role="bot"
        imageUrl={player.imageUrl}
        title={READ_TITLE[read]}
        current={READ_KIND[read]}
        description={
          <>
            {description} {data.scopeNote}
          </>
        }
        stats={stats}
        read={hero}
      />

      <div role="note" className="flex items-start gap-3 rounded-xl border border-dashed border-line-hover bg-surface px-4 py-3">
        <Info className="mt-0.5 size-5 shrink-0 text-subtle" aria-hidden />
        <span className="text-[13px] text-soft">{note}</span>
      </div>

      <SideFilterBar value={scope} onChange={onScope} games={games}>
        <PinnedCrumb teamId={player.teamId} handle={player.handle} title={READ_TITLE[read]} />
      </SideFilterBar>

      {children}
    </>
  );
}

/* ---------- hero highlight summary (shared by bot, top and support pages) ---------- */

/** The page's Fog Read strip: the same takeaway as "What this means", plus its clearest finding. */
export function heroRead(points: (Point | null)[], typical: string, games: number, provenance: Provenance): HeroRead {
  const ps = points.filter(Boolean) as Point[];
  if (!games) return { text: "No games for this filter: switch back to All games.", provenance };
  const lead = ps.filter((p) => p.headline && p.strength === "clear").sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0))[0];
  return { text: takeaway(ps, typical), clear: (lead ?? ps.find((p) => p.strength === "clear"))?.text, provenance };
}

/** A headline card for a rate (share of games, races…), with the league (or an even 50%) under it. */
export function rateStat(label: string, r: BotRate, provenance: Provenance, tone: HeroStat["tone"] = "plain"): HeroStat {
  const sub = r.league === null || r.league === undefined ? undefined : r.league === 0.5 ? "an even split 50%" : `league ${lg(r.league)}`;
  return { big: pctOf(r), label, sub, tone, provenance };
}

/** A headline card for an average; `sub` overrides the "league …" line (e.g. for differences vs the lane opponent). */
export function meanStat(label: string, m: MeanStat, fmt: (v: number) => string, provenance: Provenance, tone: HeroStat["tone"] = "plain", sub?: string): HeroStat {
  return { big: m.value === null ? "—" : fmt(m.value), label, sub: sub ?? (m.league === null ? undefined : `league ${fmt(m.league)}`), tone, provenance };
}

/* ---------- "What this means" ---------- */

const STRENGTH = {
  clear: { label: "Clear", cls: "bg-good/15 text-good" },
  lead: { label: "Small sample", cls: "bg-ward/15 text-ward" },
  plain: null,
} as const;

export type Point = Conclusion & { headline?: string; weight?: number };

/** Takeaway = the two strongest headlines; otherwise the "typical" sentence. */
export function takeaway(points: Point[], typical: string) {
  const lead = points.filter((p) => p.headline).sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0));
  if (!lead.length) return typical;
  return `${lead
    .slice(0, 2)
    .map((p) => p.headline!)
    .join("; ")}.`.replace(/^./, (c) => c.toUpperCase());
}

/** A plain sentence about a rate, tagged "Clear" only when the league (or 50%) is outside the 95% interval. */
export function ratePoint(r: BotRate, text: (pct: string, base: string) => string, headline?: (higher: boolean) => string, weight = 1): Point | null {
  if (!r.n) return null;
  const base = r.league === 0.5 ? "an even 50%" : `the league's ${lg(r.league)}`;
  const t = `${text(pctOf(r), base)} (${r.k}/${r.n})`;
  if (r.notable) return { text: `${t}, clearly ${r.direction === "higher" ? "above" : "below"} ${base}.`, strength: "clear", headline: headline?.(r.direction === "higher"), weight };
  // Not clearly different: say so in plain words (the league value sits inside his 95% interval).
  if (r.n < MIN_N) return { text: `${t}: too few cases to tell.`, strength: "lead" };
  return { text: `${t}: no clear difference (a gap this size could be chance).`, strength: "plain" };
}

export function meanPoint(m: MeanStat, text: (v: string, league: string) => string, fmt: (v: number) => string, headline?: (higher: boolean) => string, weight = 1): Point | null {
  if (m.value === null) return null;
  const t = text(fmt(m.value), m.league === null ? "—" : fmt(m.league));
  if (m.notable) return { text: `${t}: clearly ${m.direction === "higher" ? "higher" : "lower"}.`, strength: "clear", headline: headline?.(m.direction === "higher"), weight };
  return null;
}

export function Conclusions({ points, typical, games }: { points: (Point | null)[]; typical: string; games: number }) {
  const ps = points.filter(Boolean) as Point[];
  if (!games) typical = "No games for this filter: switch back to All games.";
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-line-strong bg-surface p-5">
      <span className="eyebrow">What this means</span>
      <p className="m-0 font-heading text-[17px] leading-snug font-semibold">{takeaway(ps, typical)}</p>
      <ul className="m-0 flex list-none flex-col gap-2 p-0 text-[13px]">
        {ps.map((c) => (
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
      <p className="m-0 text-[11px] text-faint">
        "Clear" = the gap is too big to be luck: with this many games, his real value is almost certainly above (or below) the league's. Races between the two
        duos and gold or level differences compare with an even lane. "Small sample" = fewer than 8 cases, too few to tell.
      </p>
    </div>
  );
}

/* ---------- tiles and cells ---------- */

export function RateTile({ label, r, provenance, baseline, extra }: { label: string; r: BotRate; provenance?: Provenance; baseline?: string; extra?: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label}
        <span className="flex items-center gap-1.5">
          <NotableBadge direction={r.direction} />
          {provenance ? <SourceTag provenance={provenance} /> : null}
        </span>
      </span>
      <span className={cn("tabular font-heading text-[28px] font-bold", r.n < MIN_N && "text-subtle")}>{pctOf(r)}</span>
      <span className="tabular text-xs text-subtle">
        {extra ?? `${r.k} of ${r.n}`} · {baseline ?? (r.league === 0.5 ? "even = 50%" : `league ${lg(r.league)}`)}
      </span>
    </div>
  );
}

/** A timing tile: median with the middle half (worded by spreadLabel), against the league median. */
export function TimeTile({ label, t, provenance, fmt = clock, timer = false }: { label: string; t: { n: number; median?: number; p25?: number; p75?: number; leagueMedian?: number | null }; provenance?: Provenance; fmt?: (v: number) => string; timer?: boolean }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border border-line bg-background p-3.5">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label} {provenance ? <SourceTag provenance={provenance} /> : null}
      </span>
      <span className="tabular font-heading text-[28px] font-bold">{t.median === undefined ? "—" : fmt(t.median)}</span>
      <span className="tabular text-xs text-subtle">
        {spreadLabel(t, fmt, timer) ? `${spreadLabel(t, fmt, timer)} · ` : ""}
        {t.leagueMedian !== undefined && t.leagueMedian !== null ? `league ${fmt(t.leagueMedian)}` : `${t.n} games`}
      </span>
    </div>
  );
}

export function RateCell({ r, className }: { r: BotRate; className?: string }) {
  return (
    <TableCell className={cn("tabular text-right", className)}>
      <span className={cn("inline-flex items-center gap-1 font-semibold", r.n < MIN_N && "text-subtle")}>
        {pctOf(r)}
        {r.notable ? <span className={r.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{r.direction === "higher" ? "▲" : "▼"}</span> : null}
      </span>
      <span className="block text-[11px] text-subtle">
        {r.k}/{r.n} · {r.league === 0.5 ? "even 50%" : `lg ${lg(r.league)}`}
      </span>
    </TableCell>
  );
}

export function MeanCell({ m, fmt, className }: { m: MeanStat; fmt: (v: number) => string; className?: string }) {
  return (
    <TableCell className={cn("tabular text-right", className)}>
      <span className="inline-flex items-center gap-1 font-semibold">
        {m.value === null ? "—" : fmt(m.value)}
        {m.notable ? <span className={m.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{m.direction === "higher" ? "▲" : "▼"}</span> : null}
      </span>
      <span className="block text-[11px] text-subtle">
        {m.ci ? `${fmt(m.ci[0])} to ${fmt(m.ci[1])}` : `${m.n} games`}
        {m.league !== null && m.league !== 0 ? ` · lg ${fmt(m.league)}` : ""}
      </span>
    </TableCell>
  );
}

export function ResultMark({ result }: { result: "win" | "loss" }) {
  return <span className={cn("ml-2 text-[11px] font-semibold", result === "win" ? "text-good" : "text-subtle")}>{result === "win" ? "W" : "L"}</span>;
}

/** The scouted player's own champion(s) in a "X vs Y" matchup cell: boxed in the signal colour (as on the bot lane pages). */
export function OwnPick({ children }: { children: ReactNode }) {
  return <span className="inline-flex items-center gap-1 rounded-md bg-signal/15 px-1 py-0.5 ring-1 ring-signal/50">{children}</span>;
}

/** The scouted player's champions into one matchup, boxed like OwnPick: icon and game count, most played first. */
export function PicksCell({ picks, max = 3 }: { picks?: MatchupPick[]; max?: number }) {
  if (!picks?.length) return <span className="text-faint">—</span>;
  const rest = picks.slice(max);
  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap">
      {picks.slice(0, max).map((p) => (
        <span key={p.champion} title={`${p.champion}: ${p.games} game${p.games === 1 ? "" : "s"}`}>
          <OwnPick>
            <ChampionIcon name={p.champion} className="size-5" />
            <span className="tabular text-xs">{p.games}</span>
          </OwnPick>
        </span>
      ))}
      {rest.length ? (
        <span className="text-xs text-subtle" title={rest.map((p) => `${p.champion} ${p.games}`).join(", ")}>
          +{rest.length}
        </span>
      ) : null}
    </span>
  );
}


/* ===================== Which enemy laners give him a hard lane? (bot, top) ===================== */

/** One column of the matchup section. */
export interface MatchupMetric {
  key: string;
  /** Column header. */
  label: string;
  /** In a sentence, e.g. "gold at 6:00". */
  phrase: string;
  /** rate: k/n games; ratio: k/n summed over games (shown as a percentage); mean: average per game. */
  kind: "rate" | "ratio" | "mean";
  digits?: number;
  /** A difference vs the lane opponent (shown with + / −); counts and averages are shown plain. */
  signed?: boolean;
  /** Which way is better for him (default higher). "none": a style, not good or bad: never coloured, never decides. */
  better?: "higher" | "lower" | "none";
}

const signedNum = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(d)}`);
/** Orange / blue only when he's clearly better / worse than other players against that champion. */
/** "better" / "worse" for him, or null when not clearly different (or the metric isn't good or bad). */
function judge(m: MatchupMetric, s?: { notable?: boolean; direction?: string | null }): "better" | "worse" | null {
  if (!s?.notable || m.better === "none") return null;
  const up = s.direction === "higher";
  return (m.better === "lower" ? !up : up) ? "better" : "worse";
}
const judgeTone = (j: "better" | "worse" | null) => (j === "better" ? "text-signal" : j === "worse" ? "text-side-blue-text" : "");
const pctOfKN = (r: { k: number; n: number } | null) => (r && r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—");

function rawCell(raw: LaneMatchupRaw, m: MatchupMetric) {
  const v = raw.stats[m.key];
  if (m.kind === "rate") {
    const r = v as { k: number; n: number } | null;
    return r && r.n ? `${r.k}/${r.n}` : "—";
  }
  if (m.kind === "ratio") return pctOfKN(v as { k: number; n: number } | null);
  return fmtMean(m, v as number | null);
}

function fmtMean(m: MatchupMetric, v: number | null | undefined) {
  if (v === null || v === undefined) return "—";
  return m.signed ? signedNum(v, m.digits ?? 0) : v.toFixed(m.digits ?? 0);
}

function othersCell(row: LaneMatchupRow, m: MatchupMetric) {
  const s = row.vsLeague.stats[m.key];
  if (!s || s.league === null || s.league === undefined) return "—";
  return m.kind === "mean" ? fmtMean(m, s.league) : `${Math.round(s.league * 100)}%`;
}

/** The section's answer: per enemy champion with enough games, is it clearly harder (or easier) for him than for others? */
function matchupTakeaway(h: string, role: string, rows: LaneMatchupRow[], min: number, metrics: MatchupMetric[]) {
  const enough = rows.filter((r) => r.games >= min);
  const lines = enough.map((r) => {
    const js = metrics.map((m) => judge(m, r.vsLeague.stats[m.key]));
    const worse = js.includes("worse");
    const better = js.includes("better");
    const facts = metrics.flatMap((m) => {
      const x = r.vsLeague.stats[m.key];
      if (!x || x.league === null || x.league === undefined) return [];
      const tone = judgeTone(judge(m, x));
      if (m.kind !== "mean") {
        const rr = x as BotRate;
        if (!rr.n) return [];
        const mine = m.kind === "rate" ? `${rr.k}/${rr.n}` : pctOfKN(rr);
        return [{ text: `${mine} ${m.phrase} (others ${Math.round((rr.league ?? 0) * 100)}%)`, tone }];
      }
      const mm = x as MeanStat;
      return mm.value === null ? [] : [{ text: `${fmtMean(m, mm.value)} ${m.phrase} (others ${fmtMean(m, mm.league)})`, tone }];
    });
    const verdict =
      worse && !better
        ? `harder for him than for other ${role}s`
        : better && !worse
          ? `easier for him than for other ${role}s`
          : worse
            ? "mixed: better on some numbers, worse on others"
            : `about the same for him as for other ${role}s`;
    return { label: r.label, games: r.games, tone: worse && !better ? "bad" : better && !worse ? "good" : "", verdict, facts };
  });
  const hard = lines.filter((l) => l.tone === "bad").map((l) => l.label);
  const easy = lines.filter((l) => l.tone === "good").map((l) => l.label);
  const head = !enough.length
    ? `No enemy ${role}'s champion has ${min}+ games against ${h} yet, so no matchup can be read.`
    : hard.length
      ? `Draft note: ${hard.join(", ")} ${hard.length > 1 ? "give" : "gives"} ${h} more trouble than other ${role}s get from ${hard.length > 1 ? "them" : "it"}.`
      : easy.length
        ? `No enemy champion clearly gives ${h} extra trouble; he does better than other ${role}s against ${easy.join(", ")}.`
        : `No enemy champion clearly gives ${h} more (or less) trouble than it gives other ${role}s.`;
  // Lines that say something first; matchups that play out as for anyone else are folded into one sentence.
  const same = lines.filter((l) => !l.tone && !l.verdict.startsWith("mixed"));
  return { head, lines: lines.filter((l) => !same.includes(l)), same, small: rows.length - enough.length };
}

function MatchupRows({ r, metrics, open, onToggle }: { r: LaneMatchupRow; metrics: MatchupMetric[]; open: boolean; onToggle: () => void }) {
  return (
    <>
      <TableRow className={cn(!r.reportable && "text-subtle", "cursor-pointer")} onClick={onToggle} aria-expanded={open}>
        <TableCell className="font-medium">
          <span className="flex items-center gap-2 whitespace-nowrap">
            <ChevronRight className={cn("size-3.5 text-faint transition-transform", open && "rotate-90")} aria-hidden />
            <ChampionIcon name={r.label} className="size-5" /> {r.label}
          </span>
        </TableCell>
        <TableCell>
          <PicksCell picks={r.picks} />
        </TableCell>
        <TableCell className="tabular text-right">{r.games}</TableCell>
        {metrics.map((m) => (
          <TableCell key={m.key} className="tabular text-right">
            <span className={cn(r.reportable && judgeTone(judge(m, r.vsLeague.stats[m.key])))}>{rawCell(r, m)}</span>
            <span className="block text-[11px] text-faint">others {othersCell(r, m)}</span>
          </TableCell>
        ))}
        <TableCell className="tabular text-right">
          {r.wins}/{r.games}
        </TableCell>
      </TableRow>
      {open
        ? r.byPick.map((p) => (
            <TableRow key={p.champion} className="bg-background/60 text-subtle">
              <TableCell className="pl-9 text-xs">
                <span className="flex items-center gap-1.5 whitespace-nowrap">
                  <OwnPick>
                    <ChampionIcon name={p.champion} className="size-4" /> {p.champion}
                  </OwnPick>
                  <span className="text-faint">vs</span> {r.label}
                </span>
              </TableCell>
              <TableCell />
              <TableCell className="tabular text-right text-xs">{p.games}</TableCell>
              {metrics.map((m) => (
                <TableCell key={m.key} className="tabular text-right text-xs">
                  {rawCell(p, m)}
                </TableCell>
              ))}
              <TableCell className="tabular text-right text-xs">
                {p.wins}/{p.games}
              </TableCell>
            </TableRow>
          ))
        : null}
    </>
  );
}

/** "Which enemy <role>s give him a hard lane?": the answer first, then one table as the evidence. */
export function LaneMatchupSection({ h, role, m, metrics, title, aside }: { h: string; role: string; m: LaneMatchups; metrics: MatchupMetric[]; title?: string; aside?: string }) {
  const [showSmall, setShowSmall] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  if (!m.vsChampion.length) return null;
  const t = matchupTakeaway(h, role, m.vsChampion, m.minGames, metrics);
  const rows = showSmall ? m.vsChampion : m.vsChampion.filter((r) => r.games >= m.minGames);
  return (
    <Panel className="gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            {title ?? `Which enemy ${role}s give him a hard lane?`} <SourceTag provenance={m.provenance} />
          </span>
        }
        aside={aside ?? `His laned games vs every other ${role} against the same champion`}
      />
      <div className="flex flex-col gap-2 rounded-lg border border-line-strong bg-background px-3.5 py-3">
        <p className="m-0 text-[15px] leading-snug">{t.head}</p>
        {t.lines.length ? (
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-sm">
            {t.lines.map((l) => (
              <li key={l.label} className="flex items-start gap-2">
                <ChampionIcon name={l.label} className="mt-0.5 size-5 shrink-0" />
                <span>
                  <span className={cn("font-medium", l.tone === "bad" ? "text-side-blue-text" : l.tone === "good" ? "text-signal" : "")}>
                    vs {l.label} ({l.games} games): {l.verdict}.
                  </span>{" "}
                  <span className="text-subtle">
                    {l.facts.map((f, i) => (
                      <span key={i}>
                        {i ? "; " : ""}
                        <span className={f.tone}>{f.text}</span>
                      </span>
                    ))}
                    .
                  </span>
                </span>
              </li>
            ))}
          </ul>
        ) : null}
        {t.same.length ? (
          <p className="m-0 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm text-subtle">
            About the same for him as for other {role}s against
            {t.same.map((l, i) => (
              <span key={l.label} className="inline-flex items-center gap-1 whitespace-nowrap" title={l.facts.map((f) => f.text).join("; ")}>
                <ChampionIcon name={l.label} className="size-4" /> {l.label} ({l.games}){i < t.same.length - 1 ? "," : "."}
              </span>
            ))}
          </p>
        ) : null}
        <p className="m-0 text-xs text-faint">
          "Harder" only when a number is clearly worse than other {role}s' against that champion (outside his 95% range); the numbers that decide it are coloured.{" "}
          {t.small ? `${t.small} other matchups have under ${m.minGames} games and aren't read.` : ""}
        </p>
      </div>
      <ScrollBox maxHeight={420} label="Matchups by enemy champion">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Enemy {role}</TableHead>
              <TableHead>{h}'s picks</TableHead>
              <TableHead className="text-right">Games</TableHead>
              {metrics.map((x) => (
                <TableHead key={x.key} className="text-right">
                  {x.label}
                </TableHead>
              ))}
              <TableHead className="text-right">Won</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <MatchupRows key={r.label} r={r} metrics={metrics} open={open === r.label} onToggle={() => setOpen(open === r.label ? null : r.label)} />
            ))}
          </TableBody>
        </Table>
      </ScrollBox>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-[11px] text-faint">
          Numbers are {h}'s vs the enemy {role}; "others" = every other {role} against that champion. <span className="text-signal">Orange</span> /{" "}
          <span className="text-side-blue-text">blue</span> = clearly better / worse than others. Click a row to split it by {h}'s pick. Raw averages, no adjustment.
        </span>
        {t.small ? (
          <button type="button" onClick={() => setShowSmall(!showSmall)} className="rounded-md border border-line-strong px-2.5 py-1 text-xs text-subtle hover:text-foreground">
            {showSmall ? `Hide matchups under ${m.minGames} games` : `Show ${t.small} matchups under ${m.minGames} games`}
          </button>
        ) : null}
      </div>
    </Panel>
  );
}
