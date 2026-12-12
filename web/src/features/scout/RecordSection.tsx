import { Panel, SectionHeader } from "@/components/Panel";
import { Segmented } from "@/components/Segmented";
import type { SeasonRecord, Side, SideGap } from "@/data/types";
import { SIDE_BG, SIDE_LABEL, SIDE_TEXT } from "@/lib/labels";
import { games, winPct } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { SideGapPanel, type SideGapEraView } from "./SideGapPanel";

export type RecordView = "overall" | "sides";

function Legend({ items }: { items: [string, string][] }) {
  return (
    <div className="flex gap-3.5 text-xs text-subtle">
      {items.map(([cls, label]) => (
        <span key={label} className="flex items-center gap-1.5">
          <span aria-hidden className={cn("size-2 rounded-[2px]", cls)} />
          {label}
        </span>
      ))}
    </div>
  );
}

function OverallBody({ rec }: { rec: SeasonRecord }) {
  const p = winPct(rec.overall);
  return (
    <>
      <div className="flex items-baseline gap-2.5">
        <span className="tabular font-heading text-[32px] font-bold">
          {rec.overall.wins}–{rec.overall.losses}
        </span>
        <span className="text-[15px] font-semibold text-side-blue-text">{p}%</span>
      </div>
      <div role="img" aria-label={`${rec.overall.wins} wins, ${rec.overall.losses} losses`} className="h-1.5 overflow-hidden rounded-full bg-loss">
        <div className="h-full bg-win" style={{ width: `${p}%` }} />
      </div>
      <Legend items={[["bg-win", "Wins"], ["bg-loss", "Losses"]]} />
    </>
  );
}

function SidesBody({ rec }: { rec: SeasonRecord }) {
  const sides: Side[] = ["blue", "red"];
  const pcts = { blue: winPct(rec.bySide.blue), red: winPct(rec.bySide.red) };
  const diff = pcts.blue - pcts.red;
  const lean = Math.abs(diff) < 5 ? null : diff > 0 ? "blue" : "red";
  return (
    <>
      {sides.map((s) => (
        <div key={s} className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-2">
            <span className="flex items-center gap-2 text-[13px] font-semibold">
              <span aria-hidden className={cn("size-2.5 rounded-[3px]", SIDE_BG[s])} />
              {SIDE_LABEL[s]}
            </span>
            <span className="tabular">
              <span className="font-heading text-xl font-bold">
                {rec.bySide[s].wins}–{rec.bySide[s].losses}
              </span>{" "}
              <span className={cn("text-sm font-semibold", SIDE_TEXT[s])}>{pcts[s]}%</span>
            </span>
          </div>
          <div role="img" aria-label={`${SIDE_LABEL[s]}: ${rec.bySide[s].wins} wins, ${rec.bySide[s].losses} losses`} className="h-1.5 overflow-hidden rounded-full bg-raised">
            <div className={cn("h-full", SIDE_BG[s])} style={{ width: `${pcts[s]}%` }} />
          </div>
        </div>
      ))}
      <span className={cn("text-xs font-semibold", lean ? SIDE_TEXT[lean] : "text-subtle")}>
        {lean ? `Stronger on ${lean} side, +${Math.abs(diff)} pts` : "Even across sides"}
      </span>
    </>
  );
}

export function RecordSection({
  records,
  sideGap,
  accent,
  view,
  onViewChange,
  sideEra,
  onSideEraChange,
}: {
  records: SeasonRecord[];
  sideGap: SideGap;
  accent?: string;
  view: RecordView;
  onViewChange: (v: RecordView) => void;
  sideEra: SideGapEraView;
  onSideEraChange: (e: SideGapEraView) => void;
}) {
  return (
    <section aria-labelledby="record-h" className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHeader id="record-h" title="Record" accent={accent} />
        <Segmented
          label="Record view"
          value={view}
          onChange={onViewChange}
          options={[
            { value: "overall", label: "Overall" },
            { value: "sides", label: "By side" },
          ]}
        />
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3.5">
        {records.map((rec) => (
          <Panel key={rec.label} className={cn("gap-3 rounded-[14px] px-5 py-[18px] sm:px-5 sm:py-[18px]", rec.isTotal && "border-line-hover")}>
            <div className="flex items-baseline justify-between">
              <span className="text-[13px] font-semibold text-subtle">{rec.label}</span>
              <span className="tabular text-[13px] text-subtle">{games(rec.overall)} games</span>
            </div>
            {view === "overall" ? <OverallBody rec={rec} /> : <SidesBody rec={rec} />}
          </Panel>
        ))}
      </div>
      {view === "sides" ? <SideGapPanel gap={sideGap} era={sideEra} onEraChange={onSideEraChange} /> : null}
    </section>
  );
}
