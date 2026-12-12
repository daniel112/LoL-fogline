import { SourceTag } from "@/components/SourceTag";
import type { PatternLink } from "@/data/types";
import { cn } from "@/lib/utils";

/**
 * "At a glance": one card per Fog Read with its key finding and what to do about it.
 * Reads that aren't analysed yet show a placeholder, so the layout is ready as analyses land.
 */
export function AtAGlance({ patterns }: { patterns: PatternLink[] }) {
  const analysed = patterns.filter((p) => p.glance).length;
  return (
    <section aria-labelledby="glance-h" className="flex flex-col gap-2.5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 id="glance-h" className="m-0 text-[17px] font-semibold">
          At a glance
        </h3>
        <span className="text-xs text-subtle">
          Summary of Fog Reads · {analysed} of {patterns.length} analysed
        </span>
      </div>
      <div className="grid gap-3 md:grid-cols-[repeat(auto-fit,minmax(260px,1fr))]">
        {patterns.map((p) => (p.glance ? <GlanceCard key={p.id} pattern={p} /> : <GlancePlaceholder key={p.id} pattern={p} />))}
      </div>
    </section>
  );
}

function GlanceCard({ pattern }: { pattern: PatternLink }) {
  const g = pattern.glance!;
  return (
    <article className={cn("flex flex-col gap-2.5 rounded-xl border bg-background p-4", g.sample ? "border-dashed border-signal/50" : "border-line")}>
      <div className="flex items-center justify-between gap-2">
        <span className="eyebrow">{pattern.title}</span>
        <span className="flex shrink-0 items-center gap-1.5">
          {g.sample ? <span className="rounded-[5px] bg-signal/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.06em] text-signal uppercase">Sample</span> : null}
          <SourceTag provenance={g.provenance} />
        </span>
      </div>
      <p className="m-0 font-heading text-lg leading-snug font-semibold">{g.headline}</p>
      {g.detail ? <p className="m-0 text-[13px] text-subtle">{g.detail}</p> : null}
      {g.counter ? (
        <div className="mt-auto flex flex-col gap-1 rounded-lg border border-line-strong p-2.5">
          <span className="eyebrow">Play against it</span>
          <span className="text-[13px]">{g.counter}</span>
        </div>
      ) : null}
    </article>
  );
}

function GlancePlaceholder({ pattern }: { pattern: PatternLink }) {
  return (
    <article className="flex flex-col gap-2.5 rounded-xl border border-dashed border-line-hover p-4">
      <span className="eyebrow">{pattern.title}</span>
      <div aria-hidden className="flex flex-col gap-2 pt-0.5">
        <span className="h-3.5 w-4/5 rounded bg-raised" />
        <span className="h-2.5 w-full rounded bg-raised/70" />
        <span className="h-2.5 w-3/5 rounded bg-raised/70" />
      </div>
      <p className="m-0 mt-auto text-xs text-faint">The key finding shows here once this read is analysed.</p>
    </article>
  );
}
