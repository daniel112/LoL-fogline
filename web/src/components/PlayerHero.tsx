import { CloudFog, LayoutGrid } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { ChampionIcon, useChampionIcon } from "@/components/ChampionIcon";
import { ROLE_ICON } from "@/components/RoleIcon";
import { SourceTag } from "@/components/SourceTag";
import { brandOf, inkOn } from "@/components/TeamBanner";
import { source } from "@/data/source";
import type { PatternKind, PlayerProfile, Provenance, Role, TeamScouting } from "@/data/types";
import { useData } from "@/data/useData";
import { PlayerSheet } from "@/features/scout/PlayerSheet";
import { ROLE_LABEL } from "@/lib/labels";
import { patternHref, patternsFor } from "@/lib/patterns";
import { mainChampions } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { paths } from "@/routes";

const ROLE_ORDER: Role[] = ["top", "jungle", "mid", "bot", "support"];
const ROLE_LETTER: Record<Role, string> = { top: "T", jungle: "J", mid: "M", bot: "B", support: "S" };

/** Data Dragon champion icon URL -> that champion's splash art. */
const splashOf = (iconUrl?: string) => iconUrl?.replace(/\/cdn\/[^/]+\/img\/champion\/([^/.]+)\.png$/, "/cdn/img/champion/splash/$1_0.jpg");

/** Where a teammate's tile goes: the same kind of read if he has it, else his first analysed read, else the team page with his sheet open. */
function teammateHref(p: PlayerProfile, current: PatternKind): string {
  const reads = patternsFor(p).filter((x) => x.glance);
  const pick = reads.find((x) => x.kind === current) ?? reads[0];
  const href = pick ? patternHref(pick, p.teamId, p.id) : null;
  return href ?? paths.player(p.teamId, p.id);
}

/** A headline number in the hero (the broadcast "stat card"). */
export interface HeroStat {
  big: string;
  label: string;
  /** e.g. "average mid 1.5". */
  sub?: string;
  /** team = team colour, signal = the orange highlight, plain = dark glass. */
  tone?: "team" | "signal" | "plain";
  provenance: Provenance;
}

/** The page's one-line takeaway for the Fog Read strip. */
export interface HeroRead {
  text: string;
  clear?: string;
  provenance: Provenance;
}

/** A headline card for a share (k of n), with the league's share (or another baseline) under it. */
export function shareCard(label: string, r: { k: number; n: number; league?: number | null }, provenance: Provenance, tone: HeroStat["tone"] = "plain", sub?: string): HeroStat {
  const league = r.league === null || r.league === undefined ? undefined : `league ${Math.round(r.league * 100)}%`;
  return { big: r.n ? `${Math.round((100 * r.k) / r.n)}%` : "—", label, sub: sub ?? league, tone, provenance };
}

/** The Fog Read strip from a page's own conclusions: its takeaway, plus the first finding marked Clear. */
export function readFrom(takeaway: string | null | undefined, points: { text: string; strength: string }[], provenance: Provenance): HeroRead | null {
  return takeaway ? { text: takeaway, clear: points.find((x) => x.strength === "clear")?.text, provenance } : null;
}

export interface PlayerHeroProps {
  teamId: string;
  playerId: string;
  /** Shown while the team file loads, and when the player isn't in it. */
  handle: string;
  teamName: string;
  role: Role;
  imageUrl?: string;
  /** The Fog Read this page shows, e.g. "Roams". */
  title: string;
  current: PatternKind;
  description?: ReactNode;
  /** A second player shown beside this one (the mid–jungle duo page). */
  partner?: { handle: string; imageUrl?: string };
  /** Up to three headline numbers, shown on the right of the hero. */
  stats?: HeroStat[];
  /** The page's one-line takeaway, shown as a "Fog Read" strip under the hero; `clear` = its clearest supporting finding. */
  read?: HeroRead | null;
}

/**
 * Broadcast-style header for every Fog Read page: the player's most-played champion's splash art, his photo
 * on the team colour, the breadcrumb, then a bar to switch teammate, switch Fog Read, or open his overview.
 * Full width even inside <Page> (the app shell clips the horizontal overflow).
 */
export function PlayerHero(props: PlayerHeroProps) {
  const { teamId, playerId, handle, teamName, role, imageUrl, title, current, description, partner, stats, read } = props;
  const state = useData(() => source.getTeam(teamId), [teamId]);
  const data: TeamScouting | null = state.status === "ready" ? state.data : null;
  const profile = data?.players.find((p) => p.id === playerId) ?? null;
  const { colour, logoUrl } = data ? brandOf(data.team) : { colour: "var(--fl-raised)", logoUrl: undefined };
  const pool = profile ? mainChampions(profile.champions, 4) : [];
  const splash = splashOf(useChampionIcon(pool[0]?.champion));
  const [overview, setOverview] = useState(false);
  const [params] = useSearchParams();
  const { pathname } = useLocation();
  const side = params.get("side");
  const withSide = (href: string) => href + (side && !href.includes("?") ? `?side=${side}` : "");

  const teammates = data
    ? ROLE_ORDER.map((r) => (r === role ? profile : data.players.find((p) => p.starter !== false && p.role === r))).filter((p): p is PlayerProfile => !!p)
    : [];
  const reads = profile
    ? patternsFor(profile)
        .filter((p) => p.glance && !p.glance.sample)
        .map((p) => ({ p, href: patternHref(p, teamId, playerId) }))
        .filter((x): x is { p: (typeof x)["p"]; href: string } => x.href !== null)
    : [];

  return (
    <div className="-mt-6 ml-[calc(50%-50vw)] flex w-screen flex-col">
      <header className="relative isolate overflow-hidden bg-background">
        {splash ? <img src={splash} alt="" aria-hidden className="fl-kenburns absolute inset-0 -z-20 h-full w-full object-cover object-[70%_20%] opacity-90" /> : null}
        <div
          aria-hidden
          className="absolute inset-0 -z-10"
          style={{
            background: "linear-gradient(90deg, var(--fl-bg) 16%, color-mix(in srgb, var(--fl-bg) 82%, transparent) 42%, color-mix(in srgb, var(--fl-bg) 15%, transparent) 78%, color-mix(in srgb, var(--fl-bg) 35%, transparent))",
          }}
        />
        <div aria-hidden className="absolute inset-x-0 bottom-0 -z-10 h-32 bg-gradient-to-t from-background to-transparent" />

        <div className="mx-auto flex min-h-[360px] w-full max-w-[1320px] flex-col justify-between gap-8 px-6 pt-5 pb-9">
          <nav aria-label="Breadcrumb" className="text-sm">
            <ol className="m-0 flex list-none flex-wrap items-center gap-2 p-0 text-soft">
              <li>
                <Link to={paths.home()} className="text-soft no-underline hover:text-foreground">
                  All teams
                </Link>
              </li>
              <li aria-hidden className="text-faint">
                /
              </li>
              <li>
                <Link to={paths.team(teamId)} className="text-soft no-underline hover:text-foreground">
                  {data?.team.name ?? teamName}
                </Link>
              </li>
              <li aria-hidden className="text-faint">
                /
              </li>
              <li>
                <Link to={paths.player(teamId, playerId)} className="text-soft no-underline hover:text-foreground">
                  {handle}
                </Link>
              </li>
              <li aria-hidden className="text-faint">
                /
              </li>
              <li aria-current="page" className="font-semibold text-foreground">
                {title}
              </li>
            </ol>
          </nav>

          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-8">
          <div className="flex flex-wrap items-end gap-6">
            <div className="relative flex shrink-0">
              {[{ handle, imageUrl }, ...(partner ? [partner] : [])].map((p, i) => (
                <div key={p.handle} className={cn("relative", i && "-ml-8")}>
                  {p.imageUrl ? (
                    <img src={p.imageUrl} alt="" className="size-[124px] rounded-2xl bg-raised object-cover object-top" style={{ boxShadow: `0 0 0 3px ${colour}` }} />
                  ) : (
                    <div className="flex size-[124px] items-center justify-center rounded-2xl font-heading text-4xl font-bold" style={{ background: colour }}>
                      {p.handle.slice(0, 2)}
                    </div>
                  )}
                </div>
              ))}
              {logoUrl ? (
                <img src={logoUrl} alt="" className="absolute -right-3 -bottom-3 size-11 rounded-xl bg-background object-contain p-1.5 ring-2 ring-background" />
              ) : null}
            </div>
            <div className="flex min-w-0 flex-col gap-2">
              <span className="flex flex-wrap items-center gap-2 text-[13px] font-semibold tracking-[0.14em] text-soft uppercase">
                <span className="inline-flex items-center gap-1 rounded-[5px] border border-fog/40 bg-fog/10 px-1.5 py-px text-[12px] tracking-normal text-fog normal-case">
                  <CloudFog className="size-3.5" aria-hidden /> Fog Read
                </span>
                <img src={ROLE_ICON[role]} alt="" className="size-4 opacity-80" />
                {data?.team.name ?? teamName} · {ROLE_LABEL[role]}
              </span>
              <h1 className="m-0 flex flex-col gap-1">
                <span className="font-heading text-[64px] leading-[0.9] font-bold tracking-tight">
                  {handle}
                  {partner ? <span className="text-soft"> + {partner.handle}</span> : null}
                </span>
                <span className="font-heading text-[26px] leading-tight font-semibold text-fog">{title}</span>
              </h1>
              {pool.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {pool.map((c) => (
                    <span key={c.champion} title={`${c.champion}: ${c.games} games`} className="flex items-center gap-1.5 rounded-full bg-black/50 py-1 pr-2.5 pl-1 text-xs backdrop-blur">
                      <ChampionIcon name={c.champion} className="size-6 rounded-full" /> {c.games}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
          {stats?.length ? (
            <div className="flex flex-wrap gap-2">
              {stats.map((st) => {
                const bg = st.tone === "team" ? colour : st.tone === "signal" ? "var(--fl-signal)" : "color-mix(in srgb, var(--fl-bg) 60%, transparent)";
                const ink = st.tone === "team" && colour.startsWith("#") ? inkOn(colour) : st.tone === "signal" ? "var(--fl-bg)" : undefined;
                return (
                  <div key={st.label} className="flex min-w-[150px] flex-col gap-1 rounded-lg px-5 py-4 backdrop-blur" style={{ background: bg, color: ink }}>
                    <span className="tabular font-heading text-[44px] leading-none font-bold">{st.big}</span>
                    <span className="flex items-center gap-1.5 text-[13px] font-semibold tracking-wide uppercase">
                      {st.label}
                    </span>
                    <span className="flex items-center gap-1.5 text-[11px]">
                      <span className="opacity-80">{st.sub}</span>
                      <span className="ml-auto rounded-[5px] bg-background/85 text-foreground">
                        <SourceTag provenance={st.provenance} />
                      </span>
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}
          </div>
          {description ? <p className="m-0 max-w-[760px] text-[15px] text-soft">{description}</p> : null}
        </div>
        <div aria-hidden className="h-1.5" style={{ background: colour }} />
      </header>

      {read ? (
        <div className="border-b border-line bg-surface">
          <div className="mx-auto flex w-full max-w-[1320px] items-stretch px-6">
            <span className="flex shrink-0 items-center gap-1.5 px-4 text-xs font-bold tracking-[0.16em] uppercase" style={{ background: colour, color: colour.startsWith("#") ? inkOn(colour) : undefined }}>
              <CloudFog className="size-4" aria-hidden /> Fog Read
            </span>
            <div className="flex min-w-0 flex-1 flex-col gap-1.5 px-5 py-4">
              <p className="m-0 flex flex-wrap items-center gap-2 font-heading text-[20px] leading-snug font-semibold">
                {read.text} <SourceTag provenance={read.provenance} />
              </p>
              {read.clear ? (
                <span className="flex items-start gap-2 text-[13px] text-soft">
                  <span className="mt-0.5 rounded bg-good/20 px-1.5 py-0.5 text-[10px] font-bold tracking-wider text-good uppercase">Clear</span> {read.clear}
                </span>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}

      <div className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-[1320px] flex-wrap items-center gap-x-5 gap-y-3 px-6 py-3">
          {teammates.length > 1 ? (
            <nav aria-label="Switch player" className="flex items-center gap-1 rounded-full bg-background p-1">
              {teammates.map((p) => {
                const on = p.id === playerId;
                const cls = cn(
                  "flex min-h-9 items-center gap-1.5 rounded-full px-2.5 text-[13px] font-semibold no-underline transition-colors",
                  on ? "bg-raised text-foreground" : "text-subtle hover:bg-raised/60 hover:text-foreground",
                );
                const inner = (
                  <>
                    <img src={ROLE_ICON[p.role]} alt="" className={cn("size-4", !on && "opacity-70")} />
                    {on ? p.handle : <span className="sr-only">{ROLE_LETTER[p.role]}</span>}
                  </>
                );
                return on ? (
                  <span key={p.id} aria-current="page" className={cls}>
                    {inner}
                  </span>
                ) : (
                  <Link key={p.id} to={withSide(teammateHref(p, current))} title={`${p.handle} · ${ROLE_LABEL[p.role]}`} aria-label={`${p.handle}, ${ROLE_LABEL[p.role]}`} className={cls}>
                    {inner}
                  </Link>
                );
              })}
            </nav>
          ) : null}
          <nav aria-label={`${handle}'s Fog Reads`} className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setOverview(true)}
              disabled={!profile}
              className="flex min-h-9 items-center gap-1.5 rounded-full border border-dashed border-line-hover px-3.5 text-[13px] font-semibold text-soft hover:border-fog/60 hover:text-foreground disabled:opacity-50"
            >
              <LayoutGrid className="size-3.5" aria-hidden /> Overview
            </button>
            {reads.map(({ p, href }) => {
              // A jungler can have one 2v2 read per mid: then the URL picks the chip, not just the kind.
              const on = p.kind === current && (reads.filter((r) => r.p.kind === current).length === 1 || href === pathname);
              return (
                <Link
                  key={p.id}
                  to={withSide(href)}
                  aria-current={on ? "page" : undefined}
                  className={cn(
                    "flex min-h-9 items-center rounded-full border px-3.5 text-[13px] font-semibold no-underline transition-colors",
                    on ? "border-transparent text-background" : "border-line-strong text-soft hover:border-fog/50 hover:text-foreground",
                  )}
                  style={on ? { background: "var(--fl-fog)" } : undefined}
                >
                  {p.title}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>
      {data ? <PlayerSheet team={data.team} player={overview ? profile : null} onClose={() => setOverview(false)} /> : null}
    </div>
  );
}

/** Compact crumb for the pinned side-filter bar: the team colour, logo, and "Player · Read". */
export function PinnedCrumb({ teamId, handle, title }: { teamId: string; handle: string; title: string }) {
  const state = useData(() => source.getTeam(teamId), [teamId]);
  const brand = state.status === "ready" ? brandOf(state.data.team) : null;
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <span aria-hidden className="h-6 w-1.5 shrink-0 rounded-sm" style={{ background: brand?.colour ?? "var(--fl-line-hover)" }} />
      {brand?.logoUrl ? <img src={brand.logoUrl} alt="" className="size-6 shrink-0 object-contain" /> : null}
      <span className="truncate font-semibold">
        {handle} <span className="text-subtle">·</span> <span className="text-fog">{title}</span>
      </span>
    </span>
  );
}
