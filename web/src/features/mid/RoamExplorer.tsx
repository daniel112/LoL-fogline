import { Check, MapPin, MousePointerClick, Waves, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Panel, SectionHeader } from "@/components/Panel";
import { RiftMap } from "@/components/RiftMap";
import { ROLE_ICON } from "@/components/RoleIcon";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import type { MidRoamGame, MidRoamTrip, Provenance } from "@/data/types";
import { toView } from "@/lib/rift";
import { formatDate, mmss } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { DESTS, destGroup, leaguePayoff, PAID, paidOff, payoff, roamConclusions, WINDOWS, windowOf, type Dest, type RoamPeer, type RoamScopeView, type WindowId } from "./roamConclusions";
import { OUTCOME_STYLE } from "./RoamMaps";

type ColourBy = "payoff" | "outcome";

/** Art for each destination card: Riot's minimap / position icons from Community Dragon; the river has no game icon, so it gets a wave. */
const MINIMAP = "https://raw.communitydragon.org/latest/game/assets/ux/minimap/icons";
const DEST_ICON: Record<Dest, string | null> = {
  "Top lane": ROLE_ICON.top,
  "Mid lane": ROLE_ICON.mid,
  "Bot lane": ROLE_ICON.bot,
  "Dragon pit": `${MINIMAP}/dragon.png`,
  "Baron pit": `${MINIMAP}/baron.png`,
  "Baron / top river": `${MINIMAP}/baron.png`,
  River: null,
  Jungle: ROLE_ICON.jungle,
};
function DestIcon({ dest, className }: { dest: Dest; className?: string }) {
  const src = DEST_ICON[dest];
  return src ? <img src={src} alt="" className={cn("object-contain", className)} /> : <Waves aria-hidden className={cn("text-side-blue-text", className)} />;
}

const STRENGTH: Record<"clear" | "lead" | "plain", { label: string; cls: string } | null> = {
  clear: { label: "Clear", cls: "bg-good/15 text-good" },
  lead: { label: "Small sample", cls: "bg-ward/15 text-ward" },
  plain: null,
};

export function RoamExplorer({
  handle,
  trips,
  games,
  scope,
  onPickGame,
  peer = "mid",
  sideTrip = { label: "Lane rotations", one: "lane rotation" },
  provenance = { source: "derived", assumptions: ["A11", "A7"] },
}: {
  handle: string;
  /** kind "roam" = a roam; "rotation" = a side trip shown only on demand (mid: lane rotations; support: drake / bot river trips). */
  trips: MidRoamTrip[];
  games: (Pick<MidRoamGame, "id" | "date" | "opponent" | "champion"> & { pathingFile?: string | null })[];
  scope: RoamScopeView;
  /** Called when a point is clicked: open that game below. */
  onPickGame?: (gameId: string) => void;
  /** Who the averages are: every laned mid or every laned support. */
  peer?: RoamPeer;
  /** Label for the trips that aren't roams (kind "rotation"). */
  sideTrip?: { label: string; one: string };
  provenance?: Provenance;
}) {
  const [colourBy, setColourBy] = useState<ColourBy>("payoff");
  const [win, setWin] = useState<"all" | WindowId>("all");
  const [dest, setDest] = useState<Dest | null>(null);
  const mapRef = useRef<HTMLDivElement>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [showRotations, setShowRotations] = useState(false);
  const gameById = useMemo(() => new Map(games.map((g) => [g.id, g])), [games]);

  const roams = trips.filter((t) => t.kind === "roam");
  const { points, takeaway } = useMemo(() => roamConclusions(handle, roams, scope, peer), [handle, roams, scope, peer]);
  const league = leaguePayoff(scope);
  const inWindow = (t: MidRoamTrip) => win === "all" || windowOf(t) === win;
  const inDest = (t: MidRoamTrip) => dest === null || destGroup(t.destination) === dest;
  const shown = trips.filter((t) => (t.kind === "roam" ? !hidden.has(t.outcome) : showRotations) && inWindow(t) && inDest(t));
  // Only the outcomes this role's export has (supports have no "team kill without him").
  const known = new Set(scope.outcomes.map((o) => o.label));
  const outcomeCounts = Object.keys(OUTCOME_STYLE).filter((o) => !known.size || known.has(o)).map((o) => [o, roams.filter((t) => t.outcome === o && inWindow(t) && inDest(t)).length] as const);
  const rotationsChip = (
    <button
      type="button"
      aria-pressed={showRotations}
      onClick={() => setShowRotations((v) => !v)}
      className={cn(
        "flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium",
        showRotations ? "border-line-strong bg-raised text-foreground" : "border-dashed border-line-strong text-faint",
      )}
    >
      <span aria-hidden className="size-2.5 rotate-45 border-2 border-subtle" /> {sideTrip.label}
    </button>
  );

  // One time window at a time: where his roams went, and how many were worth it.
  const inWin = roams.filter(inWindow);
  const allBars = DESTS.map((d) => ({ d, ...payoff(inWin.filter((t) => destGroup(t.destination) === d)) }));
  // The highlight cards: every destination he roamed to in this window, busiest first.
  const bars = allBars.filter((b) => b.n > 0).sort((a, b) => b.n - a.n);
  const boxes = bars;
  // League share of roams per destination / outcome (all times only: the export has no per-window league shares).
  const destStat = new Map(scope.destinations.map((r) => [r.label, r]));
  const outcomeStat = new Map(scope.outcomes.map((r) => [r.label, r]));
  const gold = scope.goldPerRoam;

  const winTotal = payoff(inWin);
  const maxN = Math.max(1, ...bars.map((b) => b.n));
  const winLabel = win === "all" ? "All times" : WINDOWS.find((w) => w.id === win)!.label;

  const toggle = (o: string) =>
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(o)) next.delete(o);
      else next.add(o);
      return next;
    });

  return (
    <Panel className="gap-5">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Where and when he roams <SourceTag provenance={provenance} />
          </span>
        }
        aside={`${roams.length} roams in ${games.length} games · by when the roam started`}
      />

      {/* War-room layout: the map and its controls on the left, the reading on the right, highlight boxes underneath. */}
      <div className="grid grid-cols-1 overflow-hidden rounded-xl border border-line-strong bg-background lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex min-w-0 flex-col gap-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Segmented
              size="sm"
              label="Time window"
              value={win}
              onChange={setWin}
              options={[{ value: "all", label: "All times" }, ...WINDOWS.map((w) => ({ value: w.id, label: w.label }))]}
            />
            <Segmented
              size="sm"
              label="Colour points by"
              value={colourBy}
              onChange={setColourBy}
              options={[
                { value: "payoff", label: "Worth it?" },
                { value: "outcome", label: "Outcome" },
              ]}
            />
          </div>
          <span className="flex flex-wrap items-center gap-2 text-[13px] text-soft" aria-live="polite">
            Showing <span className="font-semibold text-foreground">{winLabel}</span>
            {dest ? (
              <button
                type="button"
                onClick={() => setDest(null)}
                aria-label={`Showing only roams to ${dest}. Click to show every destination again.`}
                className="flex items-center gap-1.5 rounded-full border border-signal bg-signal/15 py-0.5 pr-2 pl-1 text-[13px] font-semibold text-foreground hover:bg-signal/25"
              >
                <DestIcon dest={dest} className="size-4" /> Only roams to {dest} <X className="size-3.5 text-soft" aria-hidden />
              </button>
            ) : null}
            {win !== "all" || dest ? (
              <button
                type="button"
                onClick={() => {
                  setWin("all");
                  setDest(null);
                }}
                className="rounded-md border border-line-strong px-2 py-0.5 text-xs font-medium hover:bg-raised"
              >
                Clear
              </button>
            ) : null}
          </span>
          <div ref={mapRef} className="mx-auto w-full max-w-[560px]">
            <RiftMap label={`${shown.length} roam end points, ${winLabel}${dest ? `, ${dest}` : ""}`}>
              {shown.map((t, i) => {
                  const v = toView(t);
                  const g = gameById.get(t.gameId);
                  const tip = `${mmss(t.t0)}–${mmss(t.t1)} · ${t.kind === "roam" ? "roam" : sideTrip.one} to ${t.destination.toLowerCase()} · ${OUTCOME_STYLE[t.outcome]?.label ?? t.outcome}${g ? ` · ${formatDate(g.date)} vs ${g.opponent ?? "?"} (${g.champion})` : ""}`;
                  const click = g?.pathingFile && onPickGame ? () => onPickGame(t.gameId) : undefined;
                  const fill = colourBy === "payoff" ? (paidOff(t) ? "fill-signal" : "fill-neutral") : (OUTCOME_STYLE[t.outcome]?.fill ?? "fill-neutral");
                  return (
                    <g key={i} onClick={click} className={click ? "cursor-pointer" : undefined}>
                      <title>
                        {tip}
                        {click ? " · click to open this game" : ""}
                      </title>
                      {t.kind === "roam" ? (
                        <circle cx={v.x} cy={v.y} r={colourBy === "payoff" && paidOff(t) ? 7 : 6} className={fill} fillOpacity={colourBy === "payoff" && !paidOff(t) ? 0.55 : 0.95} stroke="var(--fl-bg)" strokeWidth={1.2} />
                      ) : (
                        <rect x={v.x - 4.5} y={v.y - 4.5} width={9} height={9} transform={`rotate(45 ${v.x} ${v.y})`} fill="none" stroke="var(--fl-text-subtle)" strokeWidth={1.5} />
                      )}
                    </g>
                  );
                })}
            </RiftMap>
          </div>
          {(() => {
            const grouped = colourBy === "payoff";
            const chip = ([o, n]: readonly [string, number]) => {
              const on = !hidden.has(o);
              return (
                <button
                  key={o}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(o)}
                  title={win === "all" && outcomeStat.get(o)?.league != null ? `${n} roams; an average ${peer}: ${Math.round(outcomeStat.get(o)!.league! * 100)}% of roams end this way` : undefined}
                  className={cn(
                    "flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium transition-colors",
                    on ? "border-line-strong bg-raised text-foreground" : "border-dashed border-line-strong text-faint line-through",
                  )}
                >
                  {/* In "Worth it?" mode the group carries the colour (the map has only two); outcome colours would mislead. */}
                  {grouped ? null : <span aria-hidden className={cn("size-2.5 rounded-full", OUTCOME_STYLE[o]!.bg, !on && "opacity-30")} />}
                  {OUTCOME_STYLE[o]!.label}
                  <span className="tabular text-subtle">{n}</span>
                </button>
              );
            };
            if (!grouped)
              return (
                <div role="group" aria-label="Show or hide roam outcomes" className="flex flex-wrap gap-1.5">
                  {outcomeCounts.map(chip)}
                  {rotationsChip}
                </div>
              );
            return (
              <div role="group" aria-label="Show or hide roam outcomes" className="flex flex-col gap-2">
                {[
                  { label: "Worth it", dot: "size-3 bg-signal", items: outcomeCounts.filter(([o]) => PAID.has(o)) },
                  { label: "Not worth it", dot: "size-2.5 bg-neutral opacity-60", items: outcomeCounts.filter(([o]) => !PAID.has(o)) },
                ].map((g) => (
                  <div key={g.label} className="flex flex-wrap items-center gap-1.5">
                    <span className="flex w-[96px] shrink-0 items-center gap-1.5 text-xs font-semibold text-soft">
                      <span aria-hidden className={cn("rounded-full", g.dot)} /> {g.label}
                    </span>
                    {g.items.map(chip)}
                  </div>
                ))}
                <div className="flex flex-wrap items-center gap-1.5 pl-[102px]">{rotationsChip}</div>
              </div>
            );
          })()}
        </div>

        {/* The reading */}
        <aside className="flex flex-col gap-4 border-t border-line-strong bg-raised/40 p-5 lg:border-t-0 lg:border-l">
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-0.5 rounded-lg bg-background p-3">
              <span className="tabular font-heading text-3xl leading-none font-bold">{winTotal.n}</span>
              <span className="text-[11px] tracking-wide text-soft uppercase">roams · {winLabel}</span>
            </div>
            <div className="flex flex-col gap-0.5 rounded-lg bg-background p-3">
              <span className="tabular font-heading text-3xl leading-none font-bold text-signal">{winTotal.n ? `${Math.round(winTotal.rate * 100)}%` : "—"}</span>
              <span className="text-[11px] tracking-wide text-soft uppercase">worth it{league !== null ? ` · avg ${peer} ${Math.round(league * 100)}%` : ""}</span>
            </div>
          </div>
          {gold ? (
            <p className="m-0 -mt-2 text-xs text-soft">
              Gold lead per roam (median):{" "}
              <span className="tabular font-semibold text-foreground">
                {gold.median === undefined ? "—" : `${gold.median >= 0 ? "+" : ""}${Math.round(gold.median)}`}
              </span>{" "}
              · average {peer} {gold.leagueMedian ?? "—"}
            </p>
          ) : null}
          <div className="flex flex-col gap-2.5">
            <span className="eyebrow">What this means</span>
            {takeaway ? <p className="m-0 font-heading text-[16px] leading-snug font-semibold">{takeaway}</p> : null}
            <ul className="m-0 flex list-none flex-col gap-2 p-0 text-[13px]">
              {points.map((c) => (
                <li key={c.text} className="flex items-start gap-2.5">
                  <span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-full bg-signal" />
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
          </div>
          <p className="m-0 mt-auto text-[11px] text-faint">
            "Worth it" = the roam ended in a takedown, a trade or an objective; "Not worth it" = it ended in none of them. "Clear" = the gap from the league is too big to be luck. Small sample = fewer
            than 8 roams: a lead to check in the games, not a habit. Each point is the farthest spot a roam reached; hover it for its time and game{onPickGame ? ", click it to open that game below" : ""}.
          </p>
        </aside>
      </div>

      {/* Highlight boxes: where his roams go and how often they pay, for the chosen time window. Click one to filter the map. */}
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="eyebrow">Where his roams went · {winLabel}</span>
          <span className="flex items-center gap-1.5 text-xs text-soft">
            <MousePointerClick className="size-4 text-signal" aria-hidden /> Pick a card to show only those roams on the map
          </span>
        </div>
        {boxes.length ? (
          <div role="group" aria-label="Destinations: click one to show only those roams on the map" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {boxes.map((b) => {
              const on = dest === b.d;
              const above = league !== null && b.n >= 5 && b.rate >= league + 0.15;
              return (
                <button
                  key={b.d}
                  type="button"
                  aria-pressed={on}
                  onClick={() => {
                    setDest(on ? null : b.d);
                    // Bring the map into view so the filter is visible.
                    if (!on) requestAnimationFrame(() => mapRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }));
                  }}
                  title={`${b.paid} of ${b.n} roams to ${b.d.toLowerCase()} were worth it. Click to show only these on the map.`}
                  className={cn(
                    "group relative isolate flex cursor-pointer flex-col gap-2.5 overflow-hidden rounded-xl border p-4 text-left transition-all hover:-translate-y-0.5 hover:shadow-lg",
                    on
                      ? "-translate-y-0.5 border-signal bg-signal/[0.12] shadow-lg ring-2 ring-signal/50"
                      : above
                        ? "border-signal/50 bg-signal/[0.07] hover:bg-signal/[0.12]"
                        : "border-line-strong bg-background hover:border-line-hover hover:bg-raised",
                    dest && !on && "opacity-50 hover:opacity-100",
                  )}
                >
                  {/* A big faint copy of the icon in the corner, for a bit of broadcast flavour. */}
                  <DestIcon dest={b.d} className="pointer-events-none absolute -right-3 -bottom-3 -z-10 size-24 opacity-[0.07]" />
                  <span className="flex items-center justify-between gap-2 text-sm font-semibold">
                    <span className="flex items-center gap-2">
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-raised">
                        <DestIcon dest={b.d} className="size-5" />
                      </span>
                      {b.d}
                    </span>
                    <span className="tabular flex items-center gap-1 text-xs font-normal text-subtle">
                      {Math.round((100 * b.n) / Math.max(1, winTotal.n))}% of roams
                      {win === "all" && destStat.get(b.d)?.notable ? (
                        <span className={destStat.get(b.d)!.direction === "higher" ? "text-signal" : "text-side-blue-text"}>{destStat.get(b.d)!.direction === "higher" ? "▲" : "▼"}</span>
                      ) : null}
                    </span>
                  </span>
                  <span className="flex items-baseline gap-2">
                    <span className={cn("tabular font-heading text-[36px] leading-none font-bold", above && "text-signal")}>{Math.round(b.rate * 100)}%</span>
                    <span className="text-xs text-soft">worth it</span>
                  </span>
                  <span className="flex flex-col gap-1">
                    <span className="h-1.5 overflow-hidden rounded-full bg-raised" style={{ width: `${Math.max(8, (100 * b.n) / maxN)}%` }}>
                      <span className="block h-full bg-signal" style={{ width: `${b.rate * 100}%` }} />
                    </span>
                    <span className="tabular text-[11px] text-soft">
                      {b.paid} of {b.n} worth it{league !== null ? ` · avg ${peer} ${Math.round(league * 100)}%` : ""}
                    </span>
                    {win === "all" && destStat.get(b.d)?.league != null ? (
                      <span className="tabular text-[11px] text-subtle">An average {peer} sends {Math.round(destStat.get(b.d)!.league! * 100)}% of roams here</span>
                    ) : null}
                  </span>
                  <span
                    className={cn(
                      "mt-auto flex items-center gap-1.5 self-start rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors",
                      on ? "bg-signal text-background" : "bg-raised text-soft group-hover:bg-line-strong group-hover:text-foreground",
                    )}
                  >
                    {on ? <Check className="size-3.5" aria-hidden /> : <MapPin className="size-3.5" aria-hidden />}
                    {on ? "On the map · click again to clear" : "Show on map"}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="m-0 text-[13px] text-faint">No roams in this time window.</p>
        )}
        <p className="m-0 text-[11px] text-faint">
          Card colour: orange = his roams there are clearly more often worth it than an average {peer}'s (at least 5 roams). ▲▼ next to the share = he sends
          clearly more / fewer of his roams there than an average {peer}. Hover an outcome chip under the map for the average {peer}'s share.
        </p>
      </div>
    </Panel>
  );
}
