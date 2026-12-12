import { Info, Search } from "lucide-react";
import { Panel, Tile } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Side, SideGap, SideGapDriver, SideGapEra, SideGapScore, SideTendency } from "@/data/types";
import { CONFIDENCE_LABEL } from "@/lib/labels";
import { ratePct, sideGapView } from "@/lib/stats";
import { cn } from "@/lib/utils";

/** "all" = every analysed game; otherwise one season on its own (draft and jungle patterns often only show there). */
export type SideGapEraView = "all" | SideGapEra;

/** Segment shades per stronger side, strongest driver first. */
const SHADES: Record<Side, string[]> = {
  red: ["bg-side-red", "bg-side-red-text", "bg-[#FFA198]"],
  blue: ["bg-side-blue", "bg-side-blue-text", "bg-[#A5D0FF]"],
};
const SIDE_TEXT: Record<Side, string> = { red: "text-side-red-text", blue: "text-side-blue-text" };
const BAND_TEXT: Record<SideGapScore["band"], string> = { High: "text-foreground", Medium: "text-soft", Low: "text-subtle" };
const CLARITY_LABEL: Record<NonNullable<SideTendency["clarity"]>, string> = {
  "very clear": "Very clear difference",
  clear: "Clear difference",
  likely: "Likely a real difference",
};
const CLARITY_HELP: Record<NonNullable<SideTendency["clarity"]>, string> = {
  "very clear": "With this many games, a split this uneven would almost never happen by luck (under 1 in 100).",
  clear: "With this many games, a split this uneven would rarely happen by luck (under 1 in 20).",
  likely: "Probably a real habit, but with this many games luck could still explain it (under 1 in 10).",
};
const cap = (s: string) => s[0]!.toUpperCase() + s.slice(1);
const pct = (x: number | null | undefined) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);

/** How sure the gap itself is real, with the rubric behind the score on hover. */
function GapConfidence({ score }: { score: SideGapScore }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line-strong px-2.5 text-xs font-semibold text-soft hover:border-line-hover"
          aria-label={`Gap confidence ${score.score} out of 100, ${score.band}`}
        >
          Gap confidence <span className={cn("tabular", BAND_TEXT[score.band])}>{score.score}/100 · {score.band}</span>
          <Info className="size-3.5 text-subtle" aria-hidden />
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm">
        <div className="flex flex-col gap-1.5">
          <span className="font-semibold">How sure can we be that the gap is real, not luck? Points for:</span>
          {score.breakdown.map((b) => (
            <span key={b.criterion} className="flex justify-between gap-4">
              <span>{b.criterion}</span>
              <span className="tabular shrink-0">
                {b.points}/{b.max}
              </span>
            </span>
          ))}
        </div>
      </TooltipContent>
    </Tooltip>
  );
}

function LeagueBaseline({ gap }: { gap: Omit<SideGap, "eras"> }) {
  const lg = gap.leagueBlueWinRate;
  if (!lg || !lg.n) return null;
  return (
    <span className="flex items-center gap-1.5 text-xs text-subtle">
      League: blue side wins {ratePct(lg)}% of {lg.n} games <SourceTag provenance={lg} />
    </span>
  );
}

function Note({ text }: { text?: string }) {
  if (!text) return null;
  return (
    <div className="flex max-w-[860px] gap-2.5 rounded-[10px] border border-dashed border-line-hover p-3 text-[13px] text-soft">
      <Info className="mt-0.5 size-4 shrink-0 text-subtle" aria-hidden />
      <span>{text}</span>
    </div>
  );
}

function DriverCard({ d, rank, shade, strongSide, gap }: { d: SideGapDriver; rank: number; shade: string; strongSide: Side; gap: number }) {
  const weakSide: Side = strongSide === "red" ? "blue" : "red";
  const weakTier = d.tier === "weak";
  return (
    <article className={cn("flex flex-col gap-3.5 rounded-[14px] border bg-background p-[18px]", weakTier ? "border-dashed border-line-hover" : "border-line")}>
      <div className="flex items-start justify-between gap-2.5">
        <div className="flex items-start gap-2.5">
          <span className={cn("flex size-[26px] shrink-0 items-center justify-center rounded-lg text-[13px] font-bold text-background", shade)}>{rank}</span>
          <h4 className="m-0 text-[15px] leading-snug font-semibold">{d.title}</h4>
        </div>
        <span className="shrink-0 rounded-md bg-raised px-2 py-0.5 text-[11px] font-semibold text-soft">
          {CONFIDENCE_LABEL[d.confidence]}
          {!weakTier && d.confidenceScore != null ? <span className="tabular text-subtle"> · {d.confidenceScore}/100</span> : null}
        </span>
      </div>
      {d.layer === "outcomes" ? (
        <span className="-mt-1.5 self-start rounded-md border border-dashed border-line-hover px-2 py-0.5 text-[11px] text-subtle">
          Early outcome: shows how the gap appears, not why
        </span>
      ) : null}
      {weakTier ? (
        <span className="-mt-1.5 text-xs text-subtle">Only a hint: with this many games it could still be luck. A lead to check in the games, not an explanation.</span>
      ) : null}
      <p className="m-0 text-[13px] text-subtle">{d.detail}</p>

      <div className="flex flex-col gap-2">
        <span className="eyebrow flex items-center gap-2">
          How often it happens <SourceTag provenance={d.frequency[strongSide]} />
        </span>
        {[strongSide, weakSide].map((s) => {
          const p = ratePct(d.frequency[s]);
          return (
            <div key={s} className="grid grid-cols-[82px_minmax(0,1fr)_40px] items-center gap-2.5 text-[13px]">
              <span className="text-soft">{cap(s)} games</span>
              <div className="h-1.5 overflow-hidden rounded-full bg-raised">
                <div className={cn("h-full", s === strongSide ? (s === "red" ? "bg-side-red" : "bg-side-blue") : "bg-neutral")} style={{ width: `${p}%` }} />
              </div>
              <span className="tabular text-right font-semibold">{p}%</span>
            </div>
          );
        })}
      </div>

      <div className="grid grid-cols-2 gap-2.5">
        <Tile className="bg-surface px-3 py-2.5">
          <span className="text-xs text-subtle">Win rate when it happens</span>
          <span className="tabular font-heading text-xl font-bold">{ratePct(d.winRateWith)}%</span>
        </Tile>
        <Tile className="bg-surface px-3 py-2.5">
          <span className="text-xs text-subtle">When it doesn't</span>
          <span className="tabular font-heading text-xl font-bold text-subtle">{ratePct(d.winRateWithout)}%</span>
        </Tile>
      </div>

      <span className={cn("text-[13px] font-semibold", SIDE_TEXT[strongSide])}>
        Accounts for +{d.points} of the {gap} pt gap
      </span>

      <div className="flex flex-col gap-1 rounded-[10px] border border-line-strong p-3">
        <span className="eyebrow">Play against it</span>
        <span className="text-[13px]">{d.counter}</span>
      </div>

    </article>
  );
}

/** What the team does differently by side (scouting info), whether or not it goes with winning. */
function Tendencies({ items }: { items?: SideTendency[] }) {
  if (!items?.length) return null;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex max-w-[860px] flex-col gap-1">
        <h4 className="m-0 text-[15px] font-semibold">What they do differently by side</h4>
        <p className="m-0 text-xs text-subtle">
          Things this team does noticeably more on one side, beyond what every team does on that side. They're useful for scouting, but they
          don't explain the gap: only the ones marked "goes with winning" also come with more wins.
        </p>
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(300px,1fr))] gap-3">
        {items.map((t) => (
          <article key={t.id} className="flex flex-col gap-2.5 rounded-[12px] border border-line bg-background p-3.5">
            <div className="flex items-start justify-between gap-2">
              <span className="text-[13px] leading-snug font-semibold">{t.title}</span>
              <span className={cn("shrink-0 text-xs font-semibold", SIDE_TEXT[t.moreOn])}>More on {t.moreOn}</span>
            </div>
            {(["blue", "red"] as Side[]).map((s) => {
              const p = ratePct(t.frequency[s]);
              return (
                <div key={s} className="grid grid-cols-[44px_minmax(0,1fr)_96px] items-center gap-2 text-xs">
                  <span className="text-soft">{cap(s)}</span>
                  <div className="h-1.5 overflow-hidden rounded-full bg-raised">
                    <div className={cn("h-full", s === "red" ? "bg-side-red" : "bg-side-blue")} style={{ width: `${p}%` }} />
                  </div>
                  <span className="tabular text-right">
                    <span className="font-semibold">{p}%</span> <span className="text-subtle">of {t.frequency[s].n}</span>
                  </span>
                </div>
              );
            })}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px] text-subtle">
              <span className="tabular">
                Other teams: blue {pct(t.league.blue)} · red {pct(t.league.red)}
              </span>
              <Tooltip>
                <TooltipTrigger asChild>
                  <button type="button" className="inline-flex items-center gap-1 hover:text-foreground">
                    {CLARITY_LABEL[t.clarity ?? "likely"]} <Info className="size-3" aria-hidden />
                  </button>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs">{CLARITY_HELP[t.clarity ?? "likely"]}</TooltipContent>
              </Tooltip>
              <SourceTag provenance={t.frequency.blue} />
              {t.linkedToWinning ? (
                <span className="rounded-md bg-raised px-1.5 py-0.5 font-semibold text-soft">Goes with winning</span>
              ) : null}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

export function SideGapPanel({ gap: all, era, onEraChange }: { gap: SideGap; era: SideGapEraView; onEraChange: (e: SideGapEraView) => void }) {
  const eraKeys = (["2025", "2026"] as SideGapEra[]).filter((k) => all.eras?.[k]);
  const shown: SideGapEraView = era !== "all" && all.eras?.[era] ? era : "all";
  const gap: Omit<SideGap, "eras"> = shown === "all" ? all : all.eras![shown]!;
  const v = sideGapView(gap);
  const total = gap.winRate.blue.n + gap.winRate.red.n;
  const scope = shown === "all" ? `across ${total} games` : `across ${total} games in ${shown}`;

  const toolbar =
    eraKeys.length > 0 ? (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="Side gap season"
          size="sm"
          value={shown}
          onChange={onEraChange}
          options={[{ value: "all", label: "All games" }, ...eraKeys.map((k) => ({ value: k, label: k }))]}
        />
        <span className="max-w-[460px] text-xs text-subtle">
          One season at a time often shows draft and jungle patterns that the all-games view averages away.
        </span>
      </div>
    ) : null;

  const meta = (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      {gap.gapConfidence ? <GapConfidence score={gap.gapConfidence} /> : null}
      <LeagueBaseline gap={gap} />
    </div>
  );

  if (gap.analysed === false)
    return (
      <Panel className="mt-1.5 gap-4">
        {toolbar}
        <span className="eyebrow flex items-center gap-2 text-xs">
          <Search className="size-4" aria-hidden /> Side gap <SourceTag provenance={gap.winRate.blue} />
        </span>
        <h3 className="m-0 text-[22px] font-bold">
          {v.even ? "No real side gap" : `Stronger on ${v.stronger} side by ${v.gap} pts`}
        </h3>
        <p className="m-0 max-w-[760px] text-subtle">
          Blue {ratePct(gap.winRate.blue)}% vs red {ratePct(gap.winRate.red)}% {scope}.
        </p>
        <Note text={gap.note ?? "The patterns behind this gap haven't been analysed for this team yet."} />
      </Panel>
    );

  if (v.even)
    return (
      <Panel className="mt-1.5 gap-4">
        {toolbar}
        <h3 className="m-0 text-lg font-semibold">No real side gap</h3>
        <p className="m-0 text-subtle">
          Blue {ratePct(gap.winRate.blue)}% vs red {ratePct(gap.winRate.red)}% {scope}: within 5 points, so there's nothing to explain.
        </p>
        {meta}
        <Tendencies items={gap.tendencies} />
      </Panel>
    );

  if (gap.drivers.length === 0)
    return (
      <Panel className="mt-1.5 gap-[22px] border-line-strong">
        {toolbar}
        <div className="flex max-w-[760px] flex-col gap-1.5">
          <span className="eyebrow flex items-center gap-2 text-xs">
            <Search className="size-4" aria-hidden /> Side gap <SourceTag provenance={gap.winRate.blue} />
          </span>
          <h3 className="m-0 text-[22px] font-bold">
            Stronger on {v.stronger} side by {v.gap} pts
          </h3>
          <p className="m-0 text-subtle">
            {cap(v.stronger)} {v.strongPct}% vs {v.weaker} {v.weakPct}% {scope}.
          </p>
        </div>
        {meta}
        <Note text={gap.note} />
        <Tendencies items={gap.tendencies} />
      </Panel>
    );

  const shades = SHADES[v.stronger];
  const segments = [
    { width: v.weakPct, cls: "bg-line-strong", value: `${v.weakPct}%`, label: `${cap(v.weaker)} side baseline` },
    ...gap.drivers.map((d, i) => ({ width: d.points, cls: shades[i] ?? "bg-neutral", value: `+${d.points}`, label: d.shortLabel })),
    ...(v.unexplained > 0 ? [{ width: v.unexplained, cls: "bg-neutral", value: `+${v.unexplained}`, label: "other / unexplained" }] : []),
  ];

  return (
    <Panel className="mt-1.5 gap-[22px] border-line-strong">
      {toolbar}
      <div className="flex max-w-[760px] flex-col gap-1.5">
        <span className="eyebrow flex items-center gap-2 text-xs">
          <Search className="size-4" aria-hidden /> Side gap explained <SourceTag provenance={{ source: "derived", assumptions: ["S1"] }} />
        </span>
        <h3 className="m-0 text-[22px] font-bold">Why they're stronger on {v.stronger} side</h3>
        <p className="m-0 text-subtle">
          {cap(v.stronger)} {v.strongPct}% vs {v.weaker} {v.weakPct}% {scope}. These patterns show up more on {v.stronger} side and come with more wins.
        </p>
      </div>
      {meta}

      <div className="flex flex-col gap-2.5">
        <div className="flex flex-wrap justify-between gap-3 text-xs text-subtle">
          <span>Where the {v.gap} pt gap comes from</span>
          <span>Win rate, 0–100%</span>
        </div>
        <div
          role="img"
          aria-label={`${cap(v.weaker)} side ${v.weakPct}%, plus ${gap.drivers.map((d) => `${d.points} from ${d.shortLabel}`).join(", ")}${v.unexplained ? `, plus ${v.unexplained} unexplained` : ""}, gives ${v.stronger} side ${v.strongPct}%`}
          className="flex h-[30px] overflow-hidden rounded-lg border border-line bg-background"
        >
          {segments.map((s, i) => (
            <div key={i} className={cn("h-full shrink-0 border-r-2 border-surface", s.cls)} style={{ width: `${s.width}%` }} />
          ))}
        </div>
        <div className="flex flex-wrap gap-x-[18px] gap-y-2 text-xs">
          {segments.map((s, i) => (
            <span key={i} className="flex items-center gap-1.5">
              <span aria-hidden className={cn("size-2.5 rounded-[3px]", s.cls)} />
              <span className="tabular font-semibold">{s.value}</span>
              <span className="text-subtle">{s.label}</span>
            </span>
          ))}
          <span className={cn("font-semibold", SIDE_TEXT[v.stronger])}>
            = {cap(v.stronger)} side {v.strongPct}%
          </span>
        </div>
      </div>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(300px,1fr))] gap-3.5">
        {gap.drivers.map((d, i) => (
          <DriverCard key={d.id} d={d} rank={i + 1} shade={shades[i] ?? "bg-neutral"} strongSide={v.stronger} gap={v.gap} />
        ))}
      </div>
      <Note text={gap.note} />
      <Tendencies items={gap.tendencies} />
      <p className="m-0 max-w-[760px] text-xs text-subtle">
        These patterns line up with wins; they don't prove the cause. Check the games behind any pattern seen in only a few of them.
      </p>
    </Panel>
  );
}
