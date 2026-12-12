import { ArrowDown, ChevronsUpDown, CloudFog } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { Loaded, Page } from "@/components/AppShell";
import { AssumptionsProvider, SourceTag } from "@/components/SourceTag";
import { StickyBar, StickyStat } from "@/components/StickyBar";
import { brandOf, inkOn } from "@/components/TeamBanner";
import { source } from "@/data/source";
import type { Provenance, TeamScouting } from "@/data/types";
import { useData } from "@/data/useData";
import { fogRead } from "@/lib/fogRead";
import { formatDateTime, games, sideGapView, winPct } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { paths } from "@/routes";
import { PlayerSheet } from "./PlayerSheet";
import type { SideGapEraView } from "./SideGapPanel";
import { RecordSection, type RecordView } from "./RecordSection";
import { RosterSection } from "./RosterSection";
import { TeamfightSection } from "./TeamfightSection";

const EVENT: Provenance = { source: "event", assumptions: [] };

export function ScoutPage() {
  const { teamId = "" } = useParams();
  const state = useData(() => source.getTeam(teamId), [teamId]);
  return <Loaded state={state}>{(data) => <Scout data={data} />}</Loaded>;
}

function StatBlock({
  big,
  small,
  background,
  color,
}: {
  big: ReactNode;
  small: string;
  background: string;
  color: string;
}) {
  return (
    <div
      className="flex min-w-[132px] flex-col gap-1 rounded-md px-5 py-4"
      style={{ background, color }}
    >
      <span className="tabular font-heading text-[38px] leading-none font-bold">
        {big}
      </span>
      <span className="flex items-center gap-2 text-[12px] font-semibold tracking-wide uppercase">
        {small}{" "}
        <SourceTag
          provenance={EVENT}
          className="border-current/40 text-current"
        />
      </span>
    </div>
  );
}

function Scout({ data }: { data: TeamScouting }) {
  const { team, records, sideGap, players } = data;
  // View state lives in the URL, so a coach can share or bookmark exactly what they see.
  const [params, setParams] = useSearchParams();
  const view: RecordView =
    params.get("record") === "sides" ? "sides" : "overall";
  const eraParam = params.get("sideEra");
  const sideEra: SideGapEraView =
    eraParam === "2025" || eraParam === "2026" ? eraParam : "all";
  const playerId = params.get("player");
  const player = players.find((p) => p.id === playerId) ?? null;
  const update = (key: string, value: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === null) next.delete(key);
        else next.set(key, value);
        return next;
      },
      { replace: true },
    );

  const headerRef = useRef<HTMLElement>(null);
  const { colour, banner, logoUrl, filter } = brandOf(team);
  const ink = inkOn(banner);
  const total = records.find((r) => r.isTotal) ?? records[records.length - 1];
  const v = sideGapView(sideGap);
  const read = fogRead(sideGap);
  const showWhy = () => {
    update("record", "sides");
    requestAnimationFrame(() =>
      document
        .getElementById("record-h")
        ?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  };

  return (
    <AssumptionsProvider assumptions={data.assumptions}>
      <StickyBar
        watch={headerRef}
        colour={banner}
        ink={ink}
        logoUrl={logoUrl}
        logoFilter={filter}
        crumbs={[{ label: "All teams", to: paths.home() }, { label: team.name }]}
        aside={
          total ? (
            <>
              <StickyStat big={`${total.overall.wins}–${total.overall.losses}`} small="record" background="rgba(13,17,23,.78)" color="#fff" />
              <StickyStat big={`${winPct(total.bySide.blue)}%`} small="blue" background="var(--fl-side-blue)" color="var(--fl-bg)" />
              <StickyStat big={`${winPct(total.bySide.red)}%`} small="red" background="var(--fl-side-red)" color="var(--fl-bg)" />
            </>
          ) : null
        }
      />
      <header
        ref={headerRef}
        className="relative isolate overflow-hidden"
        style={{ background: banner, color: ink }}
      >
        <div
          aria-hidden
          className="absolute inset-0 -z-10"
          style={{
            background:
              "linear-gradient(115deg, rgba(255,255,255,.18) 0%, rgba(255,255,255,0) 40%), radial-gradient(ellipse at 90% 130%, rgba(0,0,0,.28), transparent 60%)",
          }}
        />
        {logoUrl ? (
          <img
            src={logoUrl}
            alt=""
            aria-hidden
            className="absolute top-1/2 right-[2%] -z-10 h-[150%] max-w-[55%] -translate-y-1/2 object-contain opacity-[0.14]"
            style={{ filter }}
          />
        ) : null}
        <div className="mx-auto flex min-h-[320px] w-full max-w-[1320px] flex-col justify-between gap-8 px-6 pt-5 pb-10">
          <nav
            aria-label="Breadcrumb"
            className="flex flex-wrap items-center justify-between gap-3 text-sm"
          >
            <span className="flex items-center gap-2">
              <Link
                to={paths.home()}
                className="no-underline opacity-75 hover:opacity-100"
                style={{ color: ink }}
              >
                All teams
              </Link>
              <span className="opacity-40">/</span>
              <span className="font-semibold" aria-current="page">
                {team.name}
              </span>
            </span>
            <Link
              to={paths.home()}
              className="flex min-h-9 items-center gap-1.5 rounded-full border border-current/30 px-3.5 text-[13px] font-semibold no-underline hover:bg-black/10"
              style={{ color: ink }}
            >
              <ChevronsUpDown className="size-4" aria-hidden /> Change team
            </Link>
          </nav>
          <div className="flex flex-wrap items-end justify-between gap-8">
            <div className="flex items-end gap-5">
              {logoUrl ? (
                <img
                  src={logoUrl}
                  alt={`${team.name} logo`}
                  className="size-[112px] object-contain drop-shadow-[0_6px_18px_rgba(0,0,0,.25)]"
                  style={{ filter }}
                />
              ) : null}
              <div className="flex flex-col gap-1.5">
                <span className="text-[13px] font-semibold tracking-[0.16em] uppercase opacity-80">
                  {team.league} · scouting report · {games(team.total)} games
                  analysed
                </span>
                <h1 className="m-0 font-heading text-[60px] leading-[0.92] font-bold tracking-tight">
                  {team.name}
                </h1>
                {team.lastGame ? (
                  <span className="text-[13px] opacity-80">
                    Last game analysed:{" "}
                    <time dateTime={team.lastGame} className="tabular">
                      {formatDateTime(team.lastGame)}
                    </time>
                  </span>
                ) : null}
              </div>
            </div>
            {total ? (
              <div className="flex flex-wrap gap-2">
                <StatBlock
                  big={`${total.overall.wins}–${total.overall.losses}`}
                  small="record"
                  background="rgba(13,17,23,.78)"
                  color="#fff"
                />
                <StatBlock
                  big={`${winPct(total.bySide.blue)}%`}
                  small="blue side wins"
                  background="var(--fl-side-blue)"
                  color="var(--fl-bg)"
                />
                <StatBlock
                  big={`${winPct(total.bySide.red)}%`}
                  small="red side wins"
                  background="var(--fl-side-red)"
                  color="var(--fl-bg)"
                />
              </div>
            ) : null}
          </div>
        </div>
      </header>

      <div className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-[1320px] flex-wrap items-stretch px-6">
          <span
            className="flex items-center gap-2 px-4 py-3 text-xs font-bold tracking-[0.16em] uppercase"
            style={{ background: colour, color: inkOn(colour) }}
          >
            <CloudFog className="size-4" aria-hidden /> Fog Read
          </span>
          <div className="flex flex-1 flex-wrap items-center justify-between gap-3 px-5 py-4">
            <p className="m-0 flex flex-wrap items-center gap-2 font-heading text-[20px] leading-snug font-semibold">
              {read.text} <SourceTag provenance={read.provenance} />
            </p>
            <button
              type="button"
              onClick={showWhy}
              className={cn("flex min-h-9 items-center gap-1.5 rounded-full border border-fog/50 bg-fog/10 px-4 text-[13px] font-semibold text-foreground transition-colors hover:border-fog hover:bg-fog/20", view !== "sides" && "fl-nudge")}
            >
              Why? See the side gap <ArrowDown className="size-3.5" aria-hidden />
            </button>
          </div>
        </div>
      </div>

      <Page className="pt-10">
        <RosterSection
          players={players}
          accent={colour}
          onOpenPlayer={(id) => update("player", id)}
        />
        {data.teamfights ? (
          <TeamfightSection teamId={team.id} teamName={team.name} glance={data.teamfights} accent={colour} />
        ) : null}
        <RecordSection
          records={records}
          sideGap={sideGap}
          accent={colour}
          view={view}
          onViewChange={(v) => update("record", v === "sides" ? "sides" : null)}
          sideEra={sideEra}
          onSideEraChange={(e) => update("sideEra", e === "all" ? null : e)}
        />
      </Page>
      <PlayerSheet
        team={team}
        player={player}
        onClose={() => update("player", null)}
      />
    </AssumptionsProvider>
  );
}
