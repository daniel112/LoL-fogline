import { Tile } from "@/components/Panel";
import type { MeanStat, ModelEffect, ShareStat } from "@/data/types";
import { cn } from "@/lib/utils";

const pctOf = (k: number, n: number) => (n ? Math.round((100 * k) / n) : 0);

/** "Above/below league" badge, shown only when the difference is clear (interval excludes the league). */
export function NotableBadge({ direction }: { direction?: "higher" | "lower" | null }) {
  if (!direction) return null;
  return (
    <span className={cn("rounded-[5px] px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.06em] uppercase", direction === "higher" ? "bg-signal/15 text-signal" : "bg-side-blue/15 text-side-blue-text")}>
      {direction === "higher" ? "Above league" : "Below league"}
    </span>
  );
}

/** A per-game average tile: value, its 95% interval, and the league average. */
export function MeanTile({ label, stat, format = (v: number) => v.toFixed(2) }: { label: string; stat: MeanStat; format?: (v: number) => string }) {
  return (
    <Tile className="gap-1">
      <span className="flex items-center justify-between gap-2 text-xs text-subtle">
        {label} <NotableBadge direction={stat.direction} />
      </span>
      <span className="tabular font-heading text-[28px] font-bold">{stat.value === null ? "—" : format(stat.value)}</span>
      <span className="tabular text-xs text-subtle">
        {stat.ci ? `95%: ${format(stat.ci[0])}–${format(stat.ci[1])} · ` : ""}league {stat.league === null ? "—" : format(stat.league)}
      </span>
    </Tile>
  );
}

/** Horizontal share bars with a tick for the league's share. */
export function ShareBars({ rows, color = "bg-signal", minN = 8 }: { rows: ShareStat[]; color?: string; minN?: number }) {
  return (
    <div className="flex flex-col gap-2.5">
      {rows.map((r) => {
        const p = pctOf(r.k, r.n);
        const league = r.league === null ? null : Math.round(r.league * 100);
        return (
          <div key={r.label} className="grid grid-cols-[132px_minmax(0,1fr)_92px] items-center gap-3 text-[13px]">
            <span className="text-soft">{r.label}</span>
            <div className="relative h-2 rounded-full bg-raised" role="img" aria-label={`${r.label}: ${p}% (${r.k} of ${r.n}); league ${league ?? "—"}%`}>
              <div className={cn("h-2 rounded-full", color, r.n < minN && "opacity-50")} style={{ width: `${p}%` }} />
              {league !== null ? <span aria-hidden className="absolute -top-1 h-4 w-0.5 rounded bg-foreground/70" style={{ left: `calc(${league}% - 1px)` }} /> : null}
            </div>
            <span className="tabular flex items-center justify-end gap-1.5 text-right">
              <span className="font-semibold">{p}%</span>
              <span className="text-subtle">({r.k})</span>
              {r.notable ? <span aria-label={r.direction === "higher" ? "above league" : "below league"} className={r.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{r.direction === "higher" ? "▲" : "▼"}</span> : null}
            </span>
          </div>
        );
      })}
      <span className="flex items-center gap-2 text-[11px] text-faint">
        <span aria-hidden className="h-3 w-0.5 rounded bg-foreground/70" /> league share · ▲▼ clearly above / below the league (too big a gap to be luck)
      </span>
    </div>
  );
}

const AXIS = 0.6; // roams/game shown either side of zero
const signed = (v: number, digits = 2) => `${v >= 0 ? "+" : ""}${v.toFixed(digits)}`;

/**
 * One effect from a matchup model: a bar from zero with its 95% interval. Faded when not clear.
 * `axis` = the value shown at either edge; `format` = how a value reads (default: roams per game, 2 decimals).
 */
export function EffectRow({
  label,
  sub,
  e,
  axis = AXIS,
  format = (v: number) => signed(v),
  unit = "roams per game",
}: {
  label: string;
  sub?: string;
  e: ModelEffect;
  axis?: number;
  format?: (v: number) => string;
  unit?: string;
}) {
  const x = (v: number) => `${50 + (Math.max(-axis, Math.min(axis, v)) / axis) * 50}%`;
  const lo = Math.min(e.ci95[0], e.ci95[1]);
  const hi = Math.max(e.ci95[0], e.ci95[1]);
  return (
    <div className="grid grid-cols-[150px_minmax(0,1fr)_110px] items-center gap-3 text-[13px]">
      <span className="flex flex-col">
        <span className="font-medium">{label}</span>
        {sub ? <span className="text-[11px] text-subtle">{sub}</span> : null}
      </span>
      <div className="relative h-5" role="img" aria-label={`${label}: ${format(e.effect)} ${unit}, 95% interval ${format(lo)} to ${format(hi)}${e.clear ? ", clear" : ", not clear"}`}>
        <span aria-hidden className="absolute top-0 bottom-0 left-1/2 w-px bg-line-hover" />
        <span aria-hidden className="absolute top-1/2 h-px -translate-y-1/2 bg-subtle" style={{ left: x(lo), right: `calc(100% - ${x(hi)})` }} />
        <span
          aria-hidden
          className={cn("absolute top-1/2 h-2.5 -translate-y-1/2 rounded-sm", e.clear ? (e.effect >= 0 ? "bg-signal" : "bg-side-blue") : "bg-neutral/60")}
          style={e.effect >= 0 ? { left: "50%", width: `calc(${x(e.effect)} - 50%)` } : { left: x(e.effect), width: `calc(50% - ${x(e.effect)})` }}
        />
      </div>
      <span className={cn("tabular flex flex-col items-end text-right", e.clear ? "text-foreground" : "text-subtle")}>
        <span className="font-semibold">{format(e.effect)}</span>
        {e.clear ? null : <span className="text-[11px] font-normal">no clear effect</span>}
      </span>
    </div>
  );
}
