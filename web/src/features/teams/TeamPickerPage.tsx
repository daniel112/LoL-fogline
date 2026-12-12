import { ArrowRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { TeamBanner } from "@/components/TeamBanner";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { source } from "@/data/source";
import type { TeamSummary } from "@/data/types";
import { useData } from "@/data/useData";
import { lastYear, OTHER_REGION, REGIONS, regionOf } from "@/lib/labels";
import { formatDate, formatDateTime, games, winPct } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { paths } from "@/routes";

function TeamCard({ team, inactive = false }: { team: TeamSummary; inactive?: boolean }) {
  return (
    <Link
      to={paths.team(team.id)}
      className={cn(
        "group flex flex-col overflow-hidden rounded-2xl border border-line bg-surface text-foreground no-underline transition hover:-translate-y-0.5 hover:border-line-hover",
        inactive && "border-dashed bg-background",
      )}
    >
      <TeamBanner team={team} height={124} className={cn(inactive && "opacity-60 grayscale-[.7]")} />
      <div className="flex flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="eyebrow">{team.league}</span>
            <span className="truncate font-heading text-[19px] font-bold">{team.name}</span>
          </div>
          <ArrowRight className="mt-5 size-5 shrink-0 text-subtle transition group-hover:translate-x-0.5 group-hover:text-foreground" aria-hidden />
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <span className="tabular text-base font-semibold">
            {team.total.wins}–{team.total.losses} <span className="font-medium text-subtle">· {winPct(team.total)}% wins</span>
          </span>
          <span className="tabular text-xs text-subtle">{games(team.total)} games</span>
        </div>
        {team.lastGame ? (
          <span className="border-t border-line pt-2.5 text-xs text-subtle">
            Last game analysed: <time dateTime={team.lastGame} className="tabular text-soft">{formatDateTime(team.lastGame)}</time>
          </span>
        ) : null}
      </div>
    </Link>
  );
}

export function TeamPickerPage() {
  const state = useData(() => source.listTeams(), []);
  return <Loaded state={state}>{(teams) => <TeamPicker teams={teams} />}</Loaded>;
}

function Hero({ teams }: { teams: TeamSummary[] }) {
  const wall = teams.filter((t) => t.brand?.logoUrl ?? t.logoUrl).slice(0, 16);
  return (
    <header className="relative isolate overflow-hidden border-b border-line">
      {/* A faint wall of team logos behind the title. */}
      <div aria-hidden className="absolute inset-0 -z-20 grid grid-cols-8 gap-8 p-8 opacity-[0.12]">
        {wall.map((t) => (
          <img key={t.id} src={t.brand?.logoUrl ?? t.logoUrl} alt="" className="size-full object-contain brightness-0 invert" />
        ))}
      </div>
      <div className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_25%_65%,color-mix(in_srgb,var(--fl-bg)_45%,transparent),var(--fl-bg)_75%)]" />
      <div className="mx-auto flex min-h-[300px] w-full max-w-[1320px] flex-col justify-end gap-3 px-6 pt-14 pb-12">
        <span className="text-[13px] font-semibold tracking-[0.16em] text-signal uppercase">Pro scouting · the first 14 minutes</span>
        <h1 className="m-0 max-w-[760px] font-heading text-[56px] leading-[0.98] font-bold tracking-tight">Who are you scouting?</h1>
        <p className="m-0 max-w-[640px] text-[17px] text-soft">
          fogline turns 14 minutes of fog into a game plan. Pick a team to see how it plays each side and what every player does before the map opens up.
        </p>
      </div>
      <div className="h-1.5 bg-signal" />
    </header>
  );
}

function TeamPicker({ teams }: { teams: TeamSummary[] }) {
  const [query, setQuery] = useState("");
  const [regionId, setRegionId] = useState<string>("all");
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? teams.filter((t) => [t.name, t.tag, t.league].some((s) => s.toLowerCase().includes(q))) : teams;
  }, [teams, query]);
  // The latest season in the data. A team is "not active" only when its region has games that season
  // and the team doesn't; a region with no games that season (e.g. no 2026 LCK games yet) can't be judged.
  const currentYear = useMemo(() => Math.max(0, ...teams.map((t) => lastYear(t) ?? 0)) || null, [teams]);
  /** Latest game in the whole data set: nothing after this is known. */
  const dataEnd = useMemo(() => teams.reduce<string | null>((m, t) => (t.lastGame && (!m || t.lastGame > m) ? t.lastGame : m), null), [teams]);
  const allGroups = useMemo(
    () =>
      [...REGIONS, OTHER_REGION]
        .map((region) => {
          const inRegion = (t: TeamSummary) => regionOf(t.league).id === region.id;
          const covered = currentYear !== null && teams.some((t) => inRegion(t) && lastYear(t) === currentYear);
          const list = shown.filter(inRegion).sort((a, b) => a.name.localeCompare(b.name));
          const isInactive = (t: TeamSummary) => covered && lastYear(t) !== null && lastYear(t)! < currentYear!;
          return { region, covered, total: teams.filter(inRegion).length, active: list.filter((t) => !isInactive(t)), inactive: list.filter(isInactive) };
        })
        .filter((g) => g.total > 0),
    [shown, teams, currentYear],
  );
  const groups = allGroups.filter((g) => (regionId === "all" || g.region.id === regionId) && g.active.length + g.inactive.length > 0);
  const nothing = groups.length === 0;

  return (
    <>
      <Hero teams={teams} />
      <div className="sticky top-0 z-20 border-b border-line bg-background/90 backdrop-blur">
        <div className="mx-auto flex w-full max-w-[1320px] flex-wrap items-center justify-between gap-3 px-6 py-3">
          <div role="radiogroup" aria-label="Region" className="flex flex-wrap gap-1 rounded-full bg-surface p-1">
            {[{ id: "all", label: "All regions", n: teams.length }, ...allGroups.map((g) => ({ id: g.region.id, label: g.region.label, n: g.total }))].map((r) => (
              <button
                key={r.id}
                type="button"
                role="radio"
                aria-checked={regionId === r.id}
                onClick={() => setRegionId(r.id)}
                className={cn(
                  "flex min-h-9 items-center gap-1.5 rounded-full px-4 text-[13px] font-semibold transition-colors",
                  regionId === r.id ? "bg-signal text-background" : "text-soft hover:text-foreground",
                )}
              >
                {r.label} <span className={cn("tabular text-xs", regionId === r.id ? "opacity-70" : "text-subtle")}>{r.n}</span>
              </button>
            ))}
          </div>
          <div className="relative w-full max-w-[300px]">
            <Label htmlFor="team-search" className="sr-only">
              Find a team
            </Label>
            <Search className="pointer-events-none absolute top-1/2 left-3.5 size-[18px] -translate-y-1/2 text-faint" aria-hidden />
            <Input
              id="team-search"
              type="search"
              placeholder="Find a team, tag or league"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="h-10 rounded-full bg-surface pl-[42px] text-[14px]"
            />
          </div>
        </div>
      </div>
      <Page className="pt-10">
        {groups.map(({ region, covered, active, inactive }) => (
          <section key={region.id} aria-labelledby={`region-${region.id}`} className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="h-6 w-1.5 rounded-sm bg-signal" aria-hidden />
              <h2 id={`region-${region.id}`} className="m-0 text-[22px] font-bold tracking-wide uppercase">
                {region.label}
              </h2>
              <span className="text-[13px] text-subtle">
                {region.detail} · {active.length + inactive.length} {active.length + inactive.length === 1 ? "team" : "teams"}
              </span>
            </div>
            {!covered && currentYear ? (
              <p className="m-0 text-[13px] text-subtle">
                The data has no {currentYear} games for this region yet, so whether these teams are active in {currentYear} can't be checked.
              </p>
            ) : null}
            {active.length && covered && dataEnd ? (
              <div className="flex flex-col gap-1">
                <h3 className="m-0 font-sans text-[15px] font-semibold text-soft">
                  Active in {currentYear} · {active.length} {active.length === 1 ? "team" : "teams"}
                </h3>
                <p className="m-0 max-w-[760px] text-[13px] text-subtle">
                  These teams have {currentYear} games in the data, which runs through {formatDate(dataEnd.slice(0, 10))}. Anything after that isn't
                  covered, so a team could have disbanded or changed its roster since.
                </p>
              </div>
            ) : null}
            {active.length ? (
              <div className="grid grid-cols-[repeat(auto-fill,minmax(270px,1fr))] gap-4">
                {active.map((t) => (
                  <TeamCard key={t.id} team={t} />
                ))}
              </div>
            ) : null}
            {inactive.length ? (
              <div className="mt-2 flex flex-col gap-3">
                <div className="flex flex-col gap-1">
                  <h3 className="m-0 font-sans text-[15px] font-semibold text-soft">
                    Not active in {currentYear}+ · {inactive.length} {inactive.length === 1 ? "team" : "teams"}
                  </h3>
                  <p className="m-0 max-w-[760px] text-[13px] text-subtle">
                    No {currentYear} games in the data. The team may have left the league or disbanded, or plays in a {currentYear} league the
                    data doesn't cover. Their scouting covers earlier seasons only.
                  </p>
                </div>
                <div className="grid grid-cols-[repeat(auto-fill,minmax(270px,1fr))] gap-4">
                  {inactive.map((t) => (
                    <TeamCard key={t.id} team={t} inactive />
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        ))}
        {nothing ? <p className="m-0 text-subtle">No team matches that search.</p> : null}
      </Page>
    </>
  );
}
