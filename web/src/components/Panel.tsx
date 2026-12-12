import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

/** The app's card surface. Change padding/radius/border here to restyle every panel. */
export function Panel({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-4 rounded-2xl border border-line bg-surface p-5 sm:p-6", className)} {...props} />;
}

/** Inner tile used inside panels. */
export function Tile({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-1.5 rounded-xl border border-line bg-background p-3.5", className)} {...props} />;
}

/** `accent` (a colour, e.g. the team's) switches to the broadcast style: a colour bar and an uppercase title. */
export function SectionHeader({ id, title, aside, as: Tag = "h2", className, accent }: { id?: string; title: ReactNode; aside?: ReactNode; as?: "h2" | "h3"; className?: string; accent?: string }) {
  return (
    <div className={cn("flex flex-wrap items-baseline justify-between gap-3", accent && "items-center", className)}>
      <Tag id={id} className={cn("m-0 font-semibold", Tag === "h2" ? "text-xl" : "text-[17px]", accent && "flex items-center gap-3 font-bold tracking-wide uppercase")}>
        {accent ? <span aria-hidden className="h-6 w-1.5 shrink-0 rounded-sm" style={{ background: accent }} /> : null}
        {title}
      </Tag>
      {aside ? <div className="text-xs text-subtle">{aside}</div> : null}
    </div>
  );
}

/** Small uppercase label + list of bullet sentences. */
export function BulletList({ items, dotClass = "bg-signal" }: { items: ReactNode[]; dotClass?: string }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-3 p-0">
      {items.map((item, i) => (
        <li key={i} className="flex items-start gap-3">
          <span aria-hidden className={cn("mt-2 size-1.5 shrink-0 rounded-full", dotClass)} />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}
