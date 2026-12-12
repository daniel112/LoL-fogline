import { Panel, SectionHeader } from "@/components/Panel";
import { SourceTag } from "@/components/SourceTag";
import type { MidRoamSummary, ModelEffect } from "@/data/types";
import { EffectRow } from "./Stats";

type Model = NonNullable<MidRoamSummary["model"]>;

const list = (names: string[]) =>
  names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`;

/** The chart's message in one or two plain sentences, built from the clear effects only. */
export function roamTakeaway(handle: string, model: Model): string {
  const p = model.player;
  const playerLine = !p
    ? `There isn't enough data to say how ${handle} compares with other mids.`
    : !p.clear
      ? `${handle} roams about as much as an average mid.`
      : `${handle} roams ${p.effect > 0 ? "more" : "less"} than an average mid (${p.effect > 0 ? "+" : ""}${p.effect.toFixed(2)} a game), whatever he plays.`;
  const champs = model.champions.slice(0, 5);
  const less = champs.filter((c) => c.clear && c.effect < 0).map((c) => c.level);
  const more = champs.filter((c) => c.clear && c.effect > 0).map((c) => c.level);
  if (!less.length && !more.length) return `${playerLine} His usual champions don't clearly change how much he roams.`;
  const parts = [
    less.length ? `on ${list(less)} expect him to stay in lane` : null,
    more.length ? `on ${list(more)} expect roams` : null,
  ].filter(Boolean);
  return `${playerLine} His champion picks drive it: ${parts.join("; ")}.`;
}

function Group({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-baseline gap-2 border-b border-line pb-1">
        <span className="eyebrow">{title}</span>
        <span className="text-[11px] text-faint">{note}</span>
      </div>
      {children}
    </div>
  );
}

function Axis() {
  return (
    <div aria-hidden className="grid grid-cols-[150px_minmax(0,1fr)_110px] items-center gap-3 text-[11px] text-subtle">
      <span />
      <span className="flex justify-between">
        <span className="text-side-blue-text">← fewer roams</span>
        <span>average mid</span>
        <span className="text-signal">more roams →</span>
      </span>
      <span className="text-right">roams per game</span>
    </div>
  );
}

export function WhyRoams({ handle, model }: { handle: string; model: Model }) {
  const ahead: ModelEffect | undefined = model.laneState.find((l) => l.level === "ahead");
  return (
    <Panel className="min-w-0 flex-[1_1_440px] gap-4">
      <SectionHeader
        title={
          <span className="flex items-center gap-2">
            Why he roams this much <SourceTag provenance={model.provenance} />
          </span>
        }
        aside={`Compared with an average mid: ${model.leagueAverage.toFixed(2)} roams a game`}
      />
      <p className="m-0 rounded-lg border border-line-strong bg-background px-3.5 py-3 text-[15px] leading-snug">{roamTakeaway(handle, model)}</p>

      <Axis />
      {model.player ? (
        <Group title="The player" note="his own habit, with his champions taken out">
          <EffectRow label={handle} sub={`${model.player.games} games`} e={model.player} />
        </Group>
      ) : null}
      {model.champions.length ? (
        <Group title="His champions" note="how much any mid roams on that champion">
          {model.champions.slice(0, 5).map((c) => (
            <EffectRow key={c.level} label={c.level} sub={`his ${c.playerGames} games`} e={c} />
          ))}
        </Group>
      ) : null}
      {ahead ? (
        <Group title="Lane state" note="any mid">
          <EffectRow label="Ahead in gold at 8:00" e={ahead} />
        </Group>
      ) : null}

      <p className="m-0 text-xs text-subtle">
        Bars show how much each part adds (orange) or takes away (blue) from roams per game; the thin line is the 95% range. Grey = no clear effect
        (the range includes zero). The lane opponent's champion has {model.opponentMeasurable ? "a" : "no"} measurable effect. This is a statistical
        split across all pro games: it shows association, not cause.
      </p>
    </Panel>
  );
}
