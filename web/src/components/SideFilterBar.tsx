import type { ReactNode } from "react";
import type { SideScope } from "@/data/types";
import { cn } from "@/lib/utils";
import { Segmented } from "./Segmented";

const LABEL: Record<SideScope, string> = { all: "All games", blue: "Blue side", red: "Red side" };

/**
 * Pinned to the top of the window while the page scrolls, so the side filter (which changes every number
 * below it) is always visible. The chosen side is colour-coded.
 */
export function SideFilterBar({ value, onChange, games, children }: { value: SideScope; onChange: (v: SideScope) => void; games?: number; children?: ReactNode }) {
  return (
    <div className="sticky top-0 z-30 -mx-6 border-b border-line bg-background/90 px-6 py-2.5 backdrop-blur-md supports-[backdrop-filter]:bg-background/75">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3 text-[13px]">
          {children}
          <span
            className={cn(
              "flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-semibold",
              value === "blue" ? "border-side-blue/50 bg-side-blue/10 text-side-blue-text" : value === "red" ? "border-side-red/50 bg-side-red/10 text-side-red-text" : "border-line-strong text-soft",
            )}
          >
            <span aria-hidden className={cn("size-2 rounded-full", value === "blue" ? "bg-side-blue" : value === "red" ? "bg-side-red" : "bg-subtle")} />
            Showing: {LABEL[value]}
            {games !== undefined ? <span className="font-normal opacity-80">· {games} games</span> : null}
          </span>
        </div>
        <Segmented<SideScope>
          size="sm"
          label="Filter games by side"
          value={value}
          onChange={onChange}
          options={[
            { value: "all", label: "All games" },
            { value: "blue", label: "Blue side" },
            { value: "red", label: "Red side" },
          ]}
        />
      </div>
    </div>
  );
}
