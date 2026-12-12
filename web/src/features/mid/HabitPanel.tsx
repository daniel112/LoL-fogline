import { useState } from "react";
import { Panel, SectionHeader } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import type { Habit } from "@/data/types";
import { EffectRow } from "./Stats";

const list = (names: string[]) => (names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`);

/** How an effect reads: shares as percentage points, counts with 2 decimals, map units rounded. */
export function habitFormat(h: Habit) {
  if (h.format === "pct") return (v: number) => `${v >= 0 ? "+" : ""}${Math.round(v * 100)} pts`;
  if (h.unit === "units" || h.format === "int") return (v: number) => `${v >= 0 ? "+" : ""}${Math.round(v)}`;
  return (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
}

/** The chart's message in one or two plain sentences, from the clear effects only. */
export function habitTakeaway(handle: string, role: string, h: Habit): string {
  const p = h.player;
  const f = habitFormat(h);
  const playerLine = !p
    ? `There isn't enough data to say how ${handle} compares with other ${role}s.`
    : p.clear
      ? `${handle} ${h.axis[p.effect > 0 ? 1 : 0]} than an average ${role} whatever he plays (${f(p.effect)}${h.format === "pct" ? "" : ` ${h.unit}`}).`
      : `${handle} himself is about average here once his champions and opponents are taken out.`;
  const less = h.champions.filter((c) => c.clear && c.effect < 0).map((c) => c.level);
  const more = h.champions.filter((c) => c.clear && c.effect > 0).map((c) => c.level);
  if (!less.length && !more.length) return `${playerLine} His usual champions don't clearly change it.`;
  const a = /^[aeiou]/i.test(role) ? "an" : "a";
  const parts = [
    less.length ? `${a} ${role} on ${list(less)} ${h.axis[0]} than on most champions` : null,
    more.length ? `${a} ${role} on ${list(more)} ${h.axis[1]} than on most champions` : null,
  ].filter(Boolean);
  return `${playerLine} His champions also matter, whoever plays them: ${parts.join("; ")}.`;
}

/** Axis edge: the widest interval among the rows shown, so every bar fits. */
function axisFor(h: Habit) {
  const rows = [h.player, ...h.champions].filter(Boolean) as { ci95: [number, number]; effect: number }[];
  const m = Math.max(...rows.flatMap((r) => [Math.abs(r.ci95[0]), Math.abs(r.ci95[1]), Math.abs(r.effect)]), 1e-6);
  return m * 1.05;
}

function Group({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-baseline gap-2 border-b border-line pb-1">
        <span className="eyebrow">{title}</span>
        <span className="text-[11px] text-faint">{note}</span>
      </div>
      {children}
    </div>
  );
}

/**
 * "Is it him or his champions?": for each outcome, the player's own effect (champion, lane opponent and side taken
 * out) and the effect of each of his main champions for any player, from the role's matchup model.
 */
export function HabitPanel({ handle, role, habits, className }: { handle: string; role: "mid" | "jungler" | "support" | "bot laner" | "top laner"; habits: Habit[]; className?: string }) {
  const [picked, setPicked] = useState(habits[0]?.outcome ?? "");
  const h = habits.find((x) => x.outcome === picked) ?? habits[0];
  if (!h) return null;
  const f = habitFormat(h);
  const axis = axisFor(h);
  const unit = h.format === "pct" ? "percentage points" : h.unit;
  // pct units read "points of <what>" (e.g. "points of games", "points of team kills"): the average is "<n>% of <what>".
  const avg = h.format === "pct" ? `${Math.round(h.leagueAverage * 100)}% ${h.unit.replace(/^points /, "")}` : `${h.unit === "units" ? Math.round(h.leagueAverage) : h.leagueAverage.toFixed(2)} ${h.unit}`;
  return (
    <Panel className={className ?? "gap-4"}>
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Is it him or his champions? <SourceTag provenance={h.provenance} />
          </span>
        }
        aside={h.unit === "units" || h.baseline === "even" ? "Compared with an even lane (0)" : `Average ${role}: ${avg}`}
      />
      {habits.length > 1 ? (
        <Segmented label="Outcome" size="sm" value={h.outcome} onChange={setPicked} options={habits.map((x) => ({ value: x.outcome, label: x.label }))} className="w-fit flex-wrap" />
      ) : null}
      <p className="m-0 rounded-lg border border-line-strong bg-background px-3.5 py-3 text-[15px] leading-snug">{habitTakeaway(handle, role, h)}</p>
      <div aria-hidden className="grid grid-cols-[150px_minmax(0,1fr)_110px] items-center gap-3 text-[11px] text-subtle">
        <span />
        <span className="flex justify-between gap-2">
          <span className="text-side-blue-text">← {h.axis[0]}</span>
          <span className="text-right text-signal">{h.axis[1]} →</span>
        </span>
        <span className="text-right">{unit}</span>
      </div>
      {h.player ? (
        <Group title="The player" note="his own habit, with his champions and opponents taken out">
          <EffectRow label={handle} sub={`${h.player.games} games`} e={h.player} axis={axis} format={f} unit={unit} />
        </Group>
      ) : null}
      {h.champions.length ? (
        <Group title="His champions" note={`the champion's effect for any ${role}`}>
          {h.champions.map((c) => (
            <EffectRow key={c.level} label={c.level} sub={`his ${c.playerGames} games`} e={c} axis={axis} format={f} unit={unit} />
          ))}
        </Group>
      ) : null}
      <p className="m-0 text-xs text-subtle">
        Bars show how much each part adds (orange) or takes away (blue); the thin line is the 95% range. Grey = no clear effect (the range includes zero, or the
        effect is too small to matter). A statistical split across all pro games: it shows association, not cause.
      </p>
    </Panel>
  );
}
