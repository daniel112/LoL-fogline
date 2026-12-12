import { BulletList, Panel, SectionHeader, Tile } from "@/components/Panel";
import { NumberMarker, RiftMap } from "@/components/RiftMap";
import { SourceTag } from "@/components/SourceTag";
import type { CampId, ClearGroup, ClearMap, ClearStop, FirstClearSummary, Side } from "@/data/types";
import { OPENING } from "@/lib/labels";
import { campView, CAMP_NAMES, FOUNTAIN, GANK_POINTS, toView } from "@/lib/rift";
import { pct, ratePct } from "@/lib/stats";
import { cn } from "@/lib/utils";

export function OpeningBreakdown({ summary }: { summary: FirstClearSummary }) {
  const rows = summary.openings.map((o) => ({ ...o, info: OPENING[o.type], share: ratePct(o.share), wr: ratePct(o.winRate) }));
  return (
    <Panel aria-labelledby="open-h" role="region" className="min-w-0 flex-[999_1_560px] gap-[18px]">
      <SectionHeader
        id="open-h"
        title={
          <span className="flex items-center gap-2">
            How he opens <SourceTag provenance={summary.openings[0]?.share ?? { source: "derived", assumptions: [] }} />
          </span>
        }
        aside={`Share of ${summary.games} games · win rate when he does it`}
      />
      <div role="img" aria-label={rows.map((r) => `${r.info.label} ${r.share}%`).join(", ")} className="flex h-3.5 overflow-hidden rounded-full bg-background">
        {rows.map((r) => (
          <div key={r.type} className={cn("h-full border-r-2 border-surface", r.info.bg)} style={{ width: `${r.share}%` }} />
        ))}
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
        {rows.map((r) => (
          <Tile key={r.type} className="gap-1.5">
            <span className="flex items-center gap-2 font-semibold">
              <span aria-hidden className={cn("size-2.5 rounded-[3px]", r.info.bg)} />
              {r.info.label}
            </span>
            <span className="flex items-baseline gap-2">
              <span className="tabular font-heading text-[28px] font-bold">{r.share}%</span>
              <span className="text-[13px] text-subtle">{r.share > 0 ? `${summary.openings.find((o) => o.type === r.type)!.share.k} games` : "0 games"}</span>
            </span>
            <span className="text-[13px] text-subtle">{r.info.description}</span>
            {(() => {
              const o = summary.openings.find((x) => x.type === r.type)!;
              return o.share.baseline != null ? (
                <span className="text-xs text-subtle">
                  League {Math.round(o.share.baseline * 100)}%
                  {o.share.notable ? <span className={o.share.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{o.share.direction === "higher" ? " · clearly more" : " · clearly less"}</span> : null}
                </span>
              ) : null;
            })()}
            <span className={cn("text-[13px] font-semibold", r.wr >= 55 ? "text-side-blue-text" : r.wr < 45 ? "text-loss" : "text-subtle")}>
              {summary.openings.find((x) => x.type === r.type)!.winRate.n ? `${r.wr}% win rate` : "—"}
            </span>
          </Tile>
        ))}
      </div>
    </Panel>
  );
}

export function KeyTimings({ summary }: { summary: FirstClearSummary }) {
  return (
    <Panel role="region" aria-labelledby="time-h" className="min-w-0 flex-[1_1_340px] gap-3">
      <SectionHeader id="time-h" title="Key timings" />
      <dl className="m-0 flex flex-col">
        {summary.timings.map((t) => (
          <div key={t.id} className="flex items-baseline justify-between gap-3 border-b border-line py-2.5">
            <dt className="flex flex-col gap-0.5">
              <span className="flex items-center gap-2 font-medium">
                {t.label} <SourceTag provenance={t} />
              </span>
              <span className="text-xs text-subtle">{t.detail}</span>
            </dt>
            <dd className="tabular m-0 font-heading text-xl font-bold whitespace-nowrap">{t.value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

const SEG = ["bg-signal", "bg-side-blue", "bg-ward", "bg-good", "bg-side-red", "bg-soft"];

export function stopName(id: string): string {
  if (id === "back") return "Base";
  if (id.startsWith("gank:")) return `${id.charAt(5).toUpperCase()}${id.slice(6)} gank`;
  if (id.startsWith("enemy:")) return `Enemy ${CAMP_NAMES[id.slice(6) as CampId].toLowerCase()}`;
  return CAMP_NAMES[id as CampId];
}

function stopPoint(st: ClearStop, side: Side) {
  if (st.kind === "back") return toView(FOUNTAIN[side]);
  if (st.kind === "gank") return toView(GANK_POINTS[side][st.lane ?? "mid"]);
  return campView(st.camp!, side, st.owner === "enemy");
}

/** A share bar that adds up to 100%: the top five, the rest as "Other". */
function ShareStrip({ title, items, n }: { title: string; items: { id: string; k: number }[]; n: number }) {
  const top = items.slice(0, 5);
  const other = n - top.reduce((a, b) => a + b.k, 0);
  const rows = [...top.map((x, i) => ({ label: stopName(x.id), k: x.k, cls: SEG[i] })), ...(other > 0 ? [{ label: "Other", k: other, cls: "bg-line-strong" }] : [])];
  return (
    <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-2">
      <span className="text-[13px] font-semibold">{title}</span>
      <div role="img" aria-label={rows.map((r) => `${r.label} ${pct(r.k, n)}%`).join(", ")} className="flex h-3 overflow-hidden rounded-full bg-background">
        {rows.map((r) => (
          <div key={r.label} className={cn("h-full border-r-2 border-surface", r.cls)} style={{ width: `${(100 * r.k) / n}%` }} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-soft">
        {rows.map((r) => (
          <span key={r.label} className="flex items-center gap-1.5">
            <span aria-hidden className={cn("size-2 rounded-[2px]", r.cls)} />
            {r.label} <b className="tabular">{pct(r.k, n)}%</b>
          </span>
        ))}
      </div>
    </div>
  );
}

const ACCENT = [
  { stroke: "stroke-signal", text: "text-signal" },
  { stroke: "stroke-side-blue-text", text: "text-side-blue-text" },
  { stroke: "stroke-ward", text: "text-ward" },
  { stroke: "stroke-good", text: "text-good" },
];

/** What the marks on a start-camp map mean. */
function MapKey({ stroke }: { stroke: string }) {
  const row = "flex items-center gap-2";
  return (
    <ul aria-label="How to read the maps" className="m-0 flex list-none flex-wrap gap-x-6 gap-y-2 p-0 text-[13px] text-subtle">
      <li className={row}>
        <svg width="34" height="18" aria-hidden className="shrink-0"><line x1="3" y1="9" x2="31" y2="9" className={stroke} strokeWidth={4} strokeLinecap="round" /><circle cx="9" cy="9" r="7" className={cn("fill-surface", stroke)} strokeWidth={2} /></svg>
        Numbered: his most common path, in order
      </li>
      <li className={row}>
        <svg width="34" height="18" aria-hidden className="shrink-0"><line x1="3" y1="9" x2="31" y2="9" className={stroke} strokeWidth={4} strokeDasharray="7 5" /></svg>
        Dashed: a trip back to base and out again
      </li>
      <li className={row}>
        <svg width="34" height="18" aria-hidden className="shrink-0"><SkipMark x={17} y={9} r={7} /></svg>
        Crossed out: one of his camps the path skips
      </li>
    </ul>
  );
}

/** A camp he leaves out: a dashed ring with a cross. */
function SkipMark({ x, y, r }: { x: number; y: number; r: number }) {
  const d = r * 0.5;
  return (
    <g className="stroke-foreground/70" strokeWidth={2} fill="none">
      <circle cx={x} cy={y} r={r} strokeDasharray="3 3" className="fill-surface/80" />
      <line x1={x - d} y1={y - d} x2={x + d} y2={y + d} />
      <line x1={x - d} y1={y + d} x2={x + d} y2={y - d} />
    </g>
  );
}

const OWN_CAMPS: CampId[] = ["blue-buff", "gromp", "wolves", "raptors", "red-buff", "krugs"];

/** His own camps the common path leaves out, each placed after the step whose leg passes closest to it (the smallest
 * detour), so "Krugs → skips Red buff → Raptors" reads where he walks past it. Only for paths that take 4+ of his
 * camps: a shorter path splits before it would reach the rest, so nothing is "skipped" yet. */
function skippedCamps(trunk: string[], at: (id: string) => { x: number; y: number }, side: Side): { camp: CampId; after: number }[] {
  const own = trunk.filter((id) => (OWN_CAMPS as string[]).includes(id));
  if (own.length < 4) return [];
  const d = (p: { x: number; y: number }, q: { x: number; y: number }) => Math.hypot(p.x - q.x, p.y - q.y);
  return OWN_CAMPS.filter((c) => !own.includes(c)).map((camp) => {
    const c = campView(camp, side);
    let after = trunk.length - 1, best = Infinity;
    for (let j = 0; j + 1 < trunk.length; j++) {
      const p = at(trunk[j]!), q = at(trunk[j + 1]!);
      const detour = d(p, c) + d(c, q) - d(p, q);
      if (detour < best) [best, after] = [detour, j];
    }
    return { camp, after };
  });
}

/** How many games take the common path, and how far. */
function followText(g: ClearGroup) {
  const n = g.share.k, { path, k, exact } = g.common;
  const steps = g.common.stepsK ?? [];
  if (k >= 2 || !steps.length) {
    if (exact === k) return `${k} of ${n} games take exactly this path.`;
    return `${k} of ${n} games follow this whole path; ${exact} end there, the rest go on differently.`;
  }
  let split = 0;
  steps.forEach((c, j) => { if (c >= 2) split = j; });
  return `${steps[split]} of ${n} games follow it as far as ${stopName(path[split]!)}. After that the order changes from game to game, so the rest is the most common next step each time (${k === 1 ? "one game takes" : `${k} games take`} the whole path).`;
}

/** Where these games' clears end, as a sentence. */
function endsText(g: ClearGroup) {
  const n = g.share.k;
  const where = (id: string) => (id === "back" ? "at base" : id.startsWith("gank:") ? `with a ${id.slice(5)} gank` : `at ${stopName(id)}`);
  const top = g.ends.slice(0, 3);
  const other = n - top.reduce((x, y) => x + y.k, 0);
  const parts = top.map((e, j) => `${where(e.id)} in ${e.k}${j === 0 ? ` of ${n} games` : ""}`);
  if (other > 0) parts.push(`somewhere else in ${other}`);
  const last = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  const backs = g.resets ? ` He went back to base during the clear in ${g.resets} of ${n}.` : "";
  return `His clear ends ${last}.${backs}`;
}

function ClearGroupCard({ g, side, i }: { g: ClearGroup; side: Side; i: number }) {
  const nodes = new Map(g.nodes.map((nd) => [nd.id, nd]));
  const at = (id: string) => stopPoint(nodes.get(id)!, side);
  const trunk = g.common.path;
  const a = ACCENT[i % ACCENT.length]!;
  const skips = skippedCamps(trunk, at, side);
  const seq = trunk
    .flatMap((id, j) => [stopName(id), ...skips.filter((x) => x.after === j).map((x) => `skips ${CAMP_NAMES[x.camp]}`)])
    .join(" → ");
  return (
    <article className="flex flex-col gap-3 rounded-[14px] border border-line bg-surface p-4">
      <div className="flex items-baseline justify-between gap-2.5">
        <h3 className="m-0 font-sans text-base font-semibold">{g.title}</h3>
        <span className={cn("font-heading text-xl font-bold", a.text)}>
          {pct(g.share.k, g.share.n)}% <span className="text-xs font-normal text-subtle">{g.share.k} games</span>
        </span>
      </div>
      <RiftMap label={`Most common first clear from ${stopName(g.start)}: ${seq}`}>
        {trunk.slice(1).map((id, j) => {
          const p = at(trunk[j]!), q = at(id);
          return <line key={`t${j}`} x1={p.x} y1={p.y} x2={q.x} y2={q.y} className={a.stroke} strokeWidth={4} strokeLinecap="round" strokeDasharray={id === "back" || trunk[j]! === "back" ? "8 6" : undefined} />;
        })}
        {skips.map((x) => {
          const p = campView(x.camp, side);
          return <SkipMark key={x.camp} x={p.x} y={p.y} r={13} />;
        })}
        {trunk.map((id, j) => {
          const p = at(id);
          return <NumberMarker key={`n${j}`} x={p.x} y={p.y} n={j + 1} r={14} className={a.stroke} />;
        })}
      </RiftMap>
      <div className="flex flex-col gap-1 text-[13px]">
        <span className="text-soft">
          <b>Most common path:</b> {seq}
        </span>
        <span className="text-subtle">
          {followText(g)}
        </span>
        <span className="text-subtle">{endsText(g)}</span>
      </div>
      <dl className="mt-auto grid grid-cols-2 gap-2 border-t border-line pt-3">
        <div className="flex flex-col gap-0.5">
          <dt className="text-[11px] text-subtle">Typical first gank</dt>
          <dd className="m-0 font-heading text-base font-semibold">{g.firstGank ?? "—"}</dd>
          <SourceTag provenance={g} />
        </div>
        <div className="flex flex-col gap-0.5">
          <dt className="text-[11px] text-subtle">Typical first back</dt>
          <dd className="m-0 font-heading text-base font-semibold">{g.firstBack}</dd>
          <SourceTag provenance={g} />
        </div>
      </dl>
      <p className="m-0 text-[11px] text-subtle">Typical = median of these {g.share.k} games.</p>
    </article>
  );
}

/** One side's first clears. "All games" would need red routes mirrored onto blue's map, so it asks for a side instead. */
export function ClearRoutes({ map, side, onSide }: { map: ClearMap | null | undefined; side: "all" | Side; onSide: (s: Side) => void }) {
  if (side === "all" || !map) {
    return (
      <section aria-labelledby="routes-h" className="flex flex-col gap-3.5">
        <SectionHeader id="routes-h" title="First clear routes" />
        <div role="note" className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-dashed border-line-strong bg-surface px-4 py-3.5">
          <span className="text-[14px] text-soft">
            {side === "all" ? "The camps and scuttles differ by side, so routes are shown one side at a time. Filter by Blue side or Red side to see his routes." : "No first clears to show on this side."}
          </span>
          {side === "all" ? (
            <span className="flex gap-2">
              <button type="button" onClick={() => onSide("blue")} className="rounded-full border border-side-blue/60 px-3 py-1 text-xs font-semibold text-side-blue-text hover:bg-side-blue/10">
                Blue side routes
              </button>
              <button type="button" onClick={() => onSide("red")} className="rounded-full border border-side-red/60 px-3 py-1 text-xs font-semibold text-side-red-text hover:bg-side-red/10">
                Red side routes
              </button>
            </span>
          ) : null}
        </div>
      </section>
    );
  }
  const shown = map.groups.reduce((x, g) => x + g.share.k, 0);
  return (
    <section aria-labelledby="routes-h" className="flex flex-col gap-3.5">
      <SectionHeader
        id="routes-h"
        title={
          <span className="flex items-center gap-2">
            First clear routes on {side} side <SourceTag provenance={map} />
          </span>
        }
        aside={`His ${map.games} ${side}-side games · a clear runs to his first gank, his second rotation or 5:30; backs don't end it`}
      />
      <Panel className="flex-row flex-wrap gap-6">
        <ShareStrip title="Where he starts" items={map.starts} n={map.games} />
        <ShareStrip title="Where his clear ends" items={map.ends} n={map.games} />
        <span className="basis-full text-xs text-subtle">
          He backs during the clear in {map.resets.k} of {map.games} games ({pct(map.resets.k, map.games)}%). Below, one map per start camp with at least 10% of games ({pct(shown, map.games)}% of his {side}-side games): the numbered line is the path most of those games take, faint lines are every other step they took (thicker = more games), dashed = to or from base.
        </span>
      </Panel>
      <MapKey stroke="stroke-signal" />
      <div className="grid grid-cols-[repeat(auto-fit,minmax(300px,1fr))] gap-3.5">
        {map.groups.map((g, i) => (
          <ClearGroupCard key={g.start} g={g} side={side} i={i} />
        ))}
      </div>
    </section>
  );
}

export function Takeaways({ summary }: { summary: FirstClearSummary }) {
  return (
    <section aria-label="Takeaways" className="flex flex-wrap gap-4">
      <Panel className="min-w-0 flex-[999_1_560px] gap-3">
        <SectionHeader as="h2" title="What to expect" />
        <BulletList items={summary.insights.map((i) => i.text)} />
      </Panel>
      <Panel className="min-w-0 flex-[1_1_340px] gap-3 border-[#1C4A66]">
        <SectionHeader as="h2" title="Play against it" />
        <BulletList items={summary.counters} dotClass="bg-c9" />
      </Panel>
    </section>
  );
}
