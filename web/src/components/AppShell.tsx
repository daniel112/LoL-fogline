import type { ReactNode } from "react";
import { Link, Outlet } from "react-router";
import { BackToTop } from "@/components/BackToTop";
import { useSourceKind } from "@/data/source";
import type { DataState } from "@/data/useData";
import { paths } from "@/routes";

function Logo() {
  return (
    <Link to={paths.home()} className="flex min-h-11 items-center gap-2.5 rounded-lg px-2 text-foreground no-underline hover:bg-raised">
      <svg width="26" height="26" viewBox="0 0 26 26" fill="none" className="stroke-side-blue" strokeWidth={2} strokeLinecap="round" aria-hidden>
        <path d="M3 9h12" />
        <path d="M3 13h20" />
        <path d="M11 17h12" />
        <circle cx="19" cy="9" r="2.5" />
      </svg>
      <span className="font-heading text-xl font-bold tracking-tight">fogline</span>
    </Link>
  );
}

export function AppShell() {
  const kind = useSourceKind();
  return (
    <div className="min-h-screen overflow-x-clip bg-background">
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-[1320px] flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <Logo />
          {kind ? (
            <span className="rounded-full border border-line-strong px-2.5 py-1 text-xs text-subtle">{kind === "json" ? "GRID data" : "Sample data"}</span>
          ) : null}
        </div>
      </header>
      <Outlet />
      <BackToTop />
      <footer className="border-t border-line">
        <p className="mx-auto max-w-[1320px] px-6 py-4 text-xs text-faint">
          fogline isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or
          managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
        </p>
        <p className="mx-auto max-w-[1320px] px-6 pb-4 text-xs text-faint tabular-nums">fogline {__APP_VERSION__}</p>
      </footer>
    </div>
  );
}

/** Page container with the app's max width and gutters. */
export function Page({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <main className={`mx-auto flex max-w-[1320px] flex-col gap-9 px-6 pt-9 pb-20 ${className}`}>{children}</main>;
}

/** Loading / error states for a data-backed page. Renders children only when data is ready. */
export function Loaded<T>({ state, children }: { state: DataState<T>; children: (data: T) => ReactNode }) {
  if (state.status === "loading")
    return (
      <Page>
        <p className="text-subtle" role="status">
          Loading…
        </p>
      </Page>
    );
  if (state.status === "error")
    return (
      <Page>
        <div role="alert" className="flex flex-col gap-2">
          <h1 className="text-2xl font-bold">Couldn't load this page</h1>
          <p className="text-subtle">{state.error.message}</p>
          <Link to={paths.home()}>Back to all teams</Link>
        </div>
      </Page>
    );
  return <>{children(state.data)}</>;
}
