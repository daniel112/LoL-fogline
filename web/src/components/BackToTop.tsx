import { ArrowUp } from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

/** Floating "Back to top" button, shown once the page has scrolled past roughly one screen. */
export function BackToTop() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const onScroll = () => setShown(window.scrollY > window.innerHeight * 0.8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  const toTop = () => {
    const reduce = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  };
  // Fixed to the bottom of the screen, but inside the same 1320px column as the page content, so it lines up with its right edge.
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-6 z-40">
      <div className="mx-auto flex w-full max-w-[1320px] justify-end px-6">
        <button
          type="button"
          onClick={toTop}
          aria-label="Back to top"
          tabIndex={shown ? 0 : -1}
          aria-hidden={!shown}
          className={cn(
            "pointer-events-auto flex h-12 items-center gap-2 rounded-full bg-signal pr-5 pl-4 text-[14px] font-bold text-background shadow-[0_0_0_4px_color-mix(in_srgb,var(--fl-signal)_22%,transparent),0_10px_28px_rgba(0,0,0,.55)] transition-all duration-200 hover:-translate-y-0.5 hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            shown
              ? "translate-y-0 opacity-100"
              : "pointer-events-none translate-y-3 opacity-0",
          )}
        >
          <ArrowUp className="size-[18px]" strokeWidth={2.5} aria-hidden /> Back to top
        </button>
      </div>
    </div>
  );
}
