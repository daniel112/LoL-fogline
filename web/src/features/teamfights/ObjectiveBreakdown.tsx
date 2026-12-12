import { useState } from "react";
import { Segmented } from "@/components/Segmented";
import { SourceTag } from "@/components/SourceTag";
import type { Provenance, Teamfight, TeamfightGame, TeamfightSummary } from "@/data/types";
import { MIN_N, mmss, wilson } from "@/lib/stats";
import { cn } from "@/lib/utils";
import { gameLabel, RESULT_LABEL, RESULT_TEXT } from "./TeamfightsPage";

type Verdict = "above" | "below" | "unclear" | "even" | "few";

/** Same rule as the objective table: better / worse when the 95% interval excludes the average team's rate. */
export function verdictOf(hit: number, n: number, avg: number | undefined): Verdict {
  if (n < MIN_N || avg === undefined) return "few";
  const [lo, hi] = wilson(hit, n);
  if (lo > avg) return "above";
  if (hi < avg) return "below";
  return Math.abs(hit / n - avg) >= 0.1 ? "unclear" : "even";
}

const TAG: Record<Verdict, { label: string; className: string } | null> = {
  above: { label: "Better", className: "bg-good/15 text-good" },
  below: { label: "Worse", className: "bg-loss/15 text-loss" },
  unclear: { label: "Not clear yet", className: "border border-line-strong text-subtle" },
  even: null,
  few: { label: "Few fights", className: "text-faint" },
};

const pct = (x: number) => `${Math.round(x * 100)}%`;

interface Row {
  label: string;
  /** How the row reads in the takeaway sentence. */
  phrase?: string;
  hit: number;
  n: number;
  avg: number | undefined;
}

/**
 * "Why they win or lose" for the picked objective (or every teamfight): win rate split by how the fight started
 * (numbers, gold, who ulted first) and what each result led to, each next to the average team's rate for the same
 * objective and split (A26, A28).
 */
export function WhyTheyWin({
  fights,
  group,
  name,
  colour,
  splits,
  provenance,
  games,
  avg,
}: {
  avg: string;
  games: Map<string, TeamfightGame>;
  fights: Teamfight[];
  group: string | null;
  name: string;
  colour: string;
  splits: TeamfightSummary["stats"]["leagueSplits"];
  provenance: Provenance;
}) {
  const lg = splits[group ?? "All"] ?? {};
  const rate = (fs: Teamfight[]) => ({ hit: fs.filter((f) => f.result === "won").length, n: fs.length });
  const by = (pick: (f: Teamfight) => string | null, key: "numbers" | "gold" | "firstUlt" | "side", labels: [string, string, string][]): Row[] =>
    labels.map(([b, label, phrase]) => ({ label, phrase, ...rate(fights.filter((f) => pick(f) === b)), avg: lg[key]?.[b] }));

  const sections: { title: string; hint: string; rows: Row[] }[] = [
    {
      title: "Players at the start",
      hint: "win rate",
      rows: by((f) => f.advantage.edge.numbers, "numbers", [
        ["us", "More players", "with more players"],
        ["even", "Even numbers", "at even numbers"],
        ["them", "Fewer players", "with fewer players"],
      ]),
    },
    {
      title: "Side",
      hint: "win rate",
      rows: by((f) => games.get(f.gameId)?.side ?? null, "side", [
        ["blue", "Blue side", "on blue side"],
        ["red", "Red side", "on red side"],
      ]),
    },
    {
      title: "Gold at the start",
      hint: "win rate",
      rows: by((f) => f.advantage.edge.gold, "gold", [
        ["us", "1,000+ ahead", "when 1,000+ gold ahead"],
        ["even", "Within 1,000", "when gold is within 1,000"],
        ["them", "1,000+ behind", "when 1,000+ gold behind"],
      ]),
    },
    {
      title: "First ult in the fight",
      hint: "win rate",
      rows: by((f) => f.firstUlt, "firstUlt", [
        ["us", `${name} ulted first`, "when they ult first"],
        ["them", "Opponent ulted first", "when the opponent ults first"],
      ]),
    },
  ];
  const won = fights.filter((f) => f.result === "won");
  const lost = fights.filter((f) => f.result === "lost");
  const after: Row[] = [
    { label: "After a won fight, they took one", phrase: "after winning a fight they take an objective", hit: won.filter((f) => f.objective?.by === "us").length, n: won.length, avg: lg.after?.won },
    { label: "After a lost fight, the opponent took one", phrase: "after losing a fight they give up an objective", hit: lost.filter((f) => f.objective?.by === "them").length, n: lost.length, avg: lg.after?.lost },
  ];

  // At a glance: the splits clearly better or worse than the average team, biggest gap first.
  const all = [...sections.flatMap((s) => s.rows.map((r) => ({ ...r, after: false }))), ...after.map((r) => ({ ...r, after: true }))];
  const stand = all
    .map((r) => ({ ...r, v: verdictOf(r.hit, r.n, r.avg) }))
    .filter((r) => r.v === "above" || r.v === "below")
    .sort((a, b) => Math.abs(b.hit / b.n - (b.avg ?? 0)) - Math.abs(a.hit / a.n - (a.avg ?? 0)))
    .slice(0, 2);
  const say = (r: (typeof stand)[number]) =>
    r.after
      ? `${r.phrase} ${pct(r.hit / r.n)} of the time (${avg} ${pct(r.avg ?? 0)})`
      : `${r.phrase}, they win ${pct(r.hit / r.n)} (${avg} ${pct(r.avg ?? 0)})`;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <span className="text-sm font-semibold">
          {group ? `${group} fights` : "All teamfights"}: what decides them
        </span>
        <SourceTag provenance={provenance} />
      </div>
      <p className="m-0 rounded-lg bg-raised px-3 py-2 text-[13px] leading-relaxed">
        {stand.length
          ? stand.map((r, i) => (
              <span key={r.label} className="block">
                <span className={r.v === "above" ? "text-good" : "text-loss"}>{r.v === "above" ? "▲" : "▼"}</span> {i === 0 ? "Stands out" : "Also"}: {say(r)}.
              </span>
            ))
          : `Nothing stands out from the ${avg} here yet: every split is about average or has too few fights.`}
      </p>
      <table className="w-full border-collapse text-[13px]">
        <thead className="text-left text-[11px] text-subtle">
          <tr>
            <th className="pb-1 font-semibold" />
            <th className="pb-1 text-right font-semibold whitespace-nowrap">{name}</th>
            <th className="pb-1 pl-2 text-right font-semibold whitespace-nowrap">Avg</th>
            <th className="pb-1" />
          </tr>
        </thead>
        {[...sections, { title: "Objective within 60 s", hint: "share", rows: after }].map((s) => (
          <tbody key={s.title}>
            <tr>
              <th colSpan={4} className="pt-3 pb-1 text-left text-xs font-semibold text-subtle">
                {s.title}
              </th>
            </tr>
            {s.rows.map((r) => {
              const v = verdictOf(r.hit, r.n, r.avg);
              const tag = TAG[v];
              return (
                <tr key={r.label} className="border-t border-line">
                  <td className="py-1.5 pr-2">
                    {r.label} <span className="text-xs text-faint">· {r.n}</span>
                  </td>
                  <td className="tabular py-1.5 text-right font-semibold" style={{ color: r.n ? colour : undefined }}>
                    {r.n ? pct(r.hit / r.n) : "–"}
                  </td>
                  <td className="tabular py-1.5 pl-2 text-right text-subtle">{r.avg !== undefined ? pct(r.avg) : "–"}</td>
                  <td className="py-1.5 pl-2 text-right">
                    {tag && r.n ? <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap", tag.className)}>{tag.label}</span> : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        ))}
      </table>
      <p className="m-0 text-xs leading-relaxed text-subtle">
        Each row: how often {name} win fights that started that way, next to the {avg} in the same spot (Avg). More players = more of them in the fight
        than the opponent (A26); gold = team gold 1,000+ apart; first ult = the first ultimate used in the fight (A27).
      </p>
    </div>
  );
}

type Filter = "all" | "blue" | "red";
const SHOW = 6;

/** The fights behind the numbers, latest first: click one to open its replay. */
export function FightList({
  fights,
  games,
  selected,
  onOpen,
}: {
  fights: Teamfight[];
  games: Map<string, TeamfightGame>;
  selected: string | null;
  onOpen: (id: string) => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [all, setAll] = useState(false);
  const order = (f: Teamfight) => {
    const g = games.get(f.gameId);
    return g ? `${g.date}#${String(g.number).padStart(2, "0")}#${String(f.t0).padStart(5, "0")}` : "";
  };
  const shown = fights.filter((f) => filter === "all" || games.get(f.gameId)?.side === filter).sort((a, b) => order(b).localeCompare(order(a)));
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-semibold">The fights</span>
        <Segmented
          label="Which side"
          size="sm"
          value={filter}
          onChange={(v) => {
            setFilter(v);
            setAll(false);
          }}
          options={[
            { value: "all", label: "All" },
            { value: "blue", label: "Blue side" },
            { value: "red", label: "Red side" },
          ]}
        />
      </div>
      <ul className="m-0 flex list-none flex-col p-0">
        {(all ? shown : shown.slice(0, SHOW)).map((f) => {
          const g = games.get(f.gameId);
          return (
            <li key={f.id}>
              <button
                type="button"
                onClick={() => onOpen(f.id)}
                className={cn("flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left text-[13px] hover:bg-surface-hover", f.id === selected && "bg-raised")}
              >
                <span
                  aria-label={`${g?.side ?? "?"} side`}
                  title={`${g?.side ?? "?"} side`}
                  className={cn("size-2 shrink-0 rounded-full", g?.side === "blue" ? "bg-side-blue" : "bg-side-red")}
                />
                <span className="min-w-0 flex-1 truncate">
                  {g ? `${gameLabel(g)} vs ${g.opponent}` : f.gameId} <span className="text-subtle">· {mmss(f.t0)}</span>
                </span>
                <span className="tabular text-xs text-subtle">
                  {f.advantage.numbers.us}v{f.advantage.numbers.them}
                </span>
                <span className={cn("tabular w-24 text-right font-semibold", RESULT_TEXT[f.result])}>
                  {RESULT_LABEL[f.result]} {f.kills.us}–{f.kills.them}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {shown.length > SHOW ? (
        <button type="button" onClick={() => setAll(!all)} className="self-start text-xs text-subtle underline-offset-4 hover:underline">
          {all ? "Show fewer" : `Show all ${shown.length}`}
        </button>
      ) : null}
      {!shown.length ? <p className="m-0 text-xs text-subtle">No fights.</p> : null}
    </div>
  );
}
