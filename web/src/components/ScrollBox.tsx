import { ChevronDown } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * A box with a max height that scrolls on its own, and shows when there's more:
 * a fade at the bottom with a "More below" chip (click to scroll), and a fade at the top once scrolled.
 * Both hide at the ends, and nothing shows when the content fits.
 */
export function ScrollBox({ children, className, maxHeight = 440, label }: { children: ReactNode; className?: string; maxHeight?: number; label?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ top: false, bottom: false });

  const measure = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    setEdges({ top: el.scrollTop > 2, bottom: el.scrollTop + el.clientHeight < el.scrollHeight - 2 });
  }, []);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    return () => ro.disconnect();
  }, [measure]);

  return (
    <div className={cn("relative overflow-hidden rounded-xl border border-line", className)}>
      {/* Tables inside keep their header row pinned while the rows scroll. The table's own wrapper must not scroll
          (overflow-x-auto would make it the sticky element's scroll container); this box scrolls both ways instead. */}
      <div
        ref={ref}
        onScroll={measure}
        tabIndex={0}
        aria-label={label}
        className={cn(
          "overflow-auto focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
          "[&_[data-slot=table-container]]:overflow-visible",
          "[&_thead_th]:sticky [&_thead_th]:top-0 [&_thead_th]:z-10 [&_thead_th]:bg-raised [&_thead_th]:shadow-[inset_0_-1px_0_var(--fl-line-strong)]",
        )}
        style={{ maxHeight }}
      >
        {children}
      </div>
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-x-0 top-10 h-8 bg-gradient-to-b from-surface to-transparent transition-opacity",
          edges.top ? "opacity-100" : "opacity-0",
        )}
      />
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-surface via-surface/80 to-transparent transition-opacity",
          edges.bottom ? "opacity-100" : "opacity-0",
        )}
      />
      {edges.bottom ? (
        <button
          type="button"
          onClick={() => ref.current?.scrollBy({ top: ref.current.clientHeight * 0.8, behavior: "smooth" })}
          className="absolute bottom-2 left-1/2 flex -translate-x-1/2 items-center gap-1 rounded-full border border-line-strong bg-raised px-3 py-1 text-xs font-semibold text-soft shadow-sm hover:text-foreground"
        >
          More below <ChevronDown className="size-3.5" aria-hidden />
        </button>
      ) : null}
    </div>
  );
}
