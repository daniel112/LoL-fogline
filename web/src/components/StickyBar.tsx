import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { Link } from "react-router";
import { cn } from "@/lib/utils";

export interface Crumb {
  label: string;
  to?: string;
}

/**
 * A slim bar pinned to the top once `watch` (the page's big header) has scrolled out of view, so the
 * breadcrumb and key numbers stay in sight. Coloured like the header: `colour` with `ink` text.
 */
export function StickyBar({
  watch,
  colour,
  ink,
  logoUrl,
  logoFilter,
  crumbs,
  aside,
}: {
  watch: RefObject<HTMLElement | null>;
  colour: string;
  ink: string;
  logoUrl?: string;
  logoFilter?: string;
  crumbs: Crumb[];
  aside?: ReactNode;
}) {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = watch.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setShown(!e!.isIntersecting), { threshold: 0 });
    io.observe(el);
    return () => io.disconnect();
  }, [watch]);
  return (
    <div
      aria-hidden={!shown}
      className={cn(
        "fixed inset-x-0 top-0 z-30 shadow-[0_6px_20px_rgba(0,0,0,.45)] transition-[transform,visibility] duration-200",
        shown ? "visible translate-y-0" : "invisible -translate-y-full",
      )}
      style={{ background: colour, color: ink }}
    >
      <div className="mx-auto flex min-h-14 w-full max-w-[1320px] items-center justify-between gap-4 px-6 py-2">
        <nav aria-label="Pinned breadcrumb" className="flex min-w-0 items-center gap-3">
          {logoUrl ? <img src={logoUrl} alt="" className="size-8 shrink-0 object-contain" style={{ filter: logoFilter }} /> : null}
          <ol className="m-0 flex min-w-0 list-none items-center gap-2 p-0 text-sm">
            {crumbs.map((c, i) => (
              <li key={i} className="flex min-w-0 items-center gap-2">
                {i ? <span className="opacity-40">/</span> : null}
                {c.to ? (
                  <Link to={c.to} className="truncate no-underline opacity-75 hover:opacity-100" style={{ color: ink }}>
                    {c.label}
                  </Link>
                ) : (
                  <span aria-current="page" className="truncate font-heading text-base font-bold">
                    {c.label}
                  </span>
                )}
              </li>
            ))}
          </ol>
        </nav>
        {aside ? <div className="flex shrink-0 items-center gap-2">{aside}</div> : null}
      </div>
      <div className="h-1 bg-black/20" />
    </div>
  );
}

/** A compact number for the sticky bar, e.g. "90–52 record". */
export function StickyStat({ big, small, background, color }: { big: ReactNode; small: string; background?: string; color?: string }) {
  return (
    <span className="flex items-baseline gap-1.5 rounded-md px-2.5 py-1" style={{ background: background ?? "rgba(13,17,23,.25)", color }}>
      <span className="tabular font-heading text-[17px] font-bold">{big}</span>
      <span className="text-[11px] font-semibold tracking-wide uppercase opacity-85">{small}</span>
    </span>
  );
}
