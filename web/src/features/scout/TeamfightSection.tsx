import { inkOn } from "@/components/TeamBanner";
import { ArrowRight, Swords } from "lucide-react";
import { Link } from "react-router";
import { Panel, SectionHeader } from "@/components/Panel";
import { SourceTag } from "@/components/SourceTag";
import type { TeamfightGlance, TeamfightRate } from "@/data/types";
import { cn } from "@/lib/utils";
import { paths } from "@/routes";

const pct = (r: TeamfightRate) => Math.round((r.k / Math.max(r.n, 1)) * 100);

/** Team page entry to the Teamfights page (docs/teamfights.md, v1). Shown only for teams with a teamfight export. */
export function TeamfightSection({ teamId, teamName, glance, accent }: { teamId: string; teamName: string; glance: TeamfightGlance; accent: string }) {
  const even = glance.evenWinRate;
  const verdict = even.clear === "above" ? "clearly better than their league" : even.clear === "below" ? "clearly worse than their league" : "about their league's average";
  return (
    <section aria-labelledby="teamfights-h" className="flex flex-col gap-4">
      <SectionHeader id="teamfights-h" title="Teamfights" accent={accent} aside="New · v1" />
      <Panel className="flex-row flex-wrap items-center justify-between gap-5">
        <div className="flex flex-col gap-1.5">
          <p className="m-0 flex flex-wrap items-center gap-2 font-heading text-[19px] font-semibold">
            At even numbers {teamName} win {pct(even)}% of teamfights: {verdict} ({Math.round(even.league * 100)}%).
            <SourceTag provenance={even.provenance} />
          </p>
          <span className="text-sm text-subtle">
            {glance.teamfights} teamfights in {glance.games} games ({glance.perGame.value.toFixed(1)} a game, their league {glance.perGame.league.toFixed(1)}) · {pct(glance.winRate)}% won overall.
            Where they fight, who had the advantage, and every fight's breakdown.
          </span>
        </div>
        <Link
          to={paths.teamfights(teamId)}
          className={cn("flex min-h-10 items-center gap-2 rounded-full px-4 text-[13px] font-semibold no-underline")}
          style={{ background: accent, color: inkOn(accent) }}
        >
          <Swords className="size-4" aria-hidden /> Open teamfights <ArrowRight className="size-4" aria-hidden />
        </Link>
      </Panel>
    </section>
  );
}
