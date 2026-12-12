import { createContext, useContext, type ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Assumption, Provenance } from "@/data/types";
import { cn } from "@/lib/utils";

const AssumptionsContext = createContext<Assumption[]>([]);

export function AssumptionsProvider({ assumptions, children }: { assumptions: Assumption[]; children: ReactNode }) {
  return <AssumptionsContext.Provider value={assumptions}>{children}</AssumptionsContext.Provider>;
}

/**
 * Says where a number comes from: "Event" (GRID recorded it) or "Derived" (inferred).
 * Hover or focus shows the assumptions a derived number rests on.
 */
export function SourceTag({ provenance, className }: { provenance: Provenance; className?: string }) {
  const all = useContext(AssumptionsContext);
  const derived = provenance.source === "derived";
  const used = provenance.assumptions.map((id) => all.find((a) => a.id === id) ?? { id, name: id, text: "" });
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          className={cn(
            "inline-flex h-5 items-center rounded-[5px] border px-1.5 text-[10px] font-semibold tracking-[0.06em] uppercase",
            derived ? "border-dashed border-line-hover text-subtle" : "border-line-strong text-soft",
            className,
          )}
          aria-label={derived ? `Derived from ${provenance.assumptions.join(", ") || "fogline heuristics"}` : "Event: recorded by GRID"}
        >
          {derived ? "Derived" : "Event"}
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs">
        {derived ? (
          <div className="flex flex-col gap-1.5">
            <span className="font-semibold">Inferred by fogline, not recorded by GRID.</span>
            {used.map((a) => (
              <span key={a.id}>
                <b>
                  {a.id} {a.name}
                </b>
                {a.text ? `: ${a.text}` : ""}
                {a.measuredAccuracy ? ` (measured: ${a.measuredAccuracy})` : ""}
              </span>
            ))}
          </div>
        ) : (
          <span>Recorded directly in the GRID event feed.</span>
        )}
      </TooltipContent>
    </Tooltip>
  );
}
