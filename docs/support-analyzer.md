# Support analyzer

What fogline measures about a support, how each number is calculated, and how far to trust it. Code:
`pipeline/fogline/supportlane.py` (analysis), `pipeline/fogline/web_support.py` (web export), pages in
`web/src/features/support/SupportPages.tsx`.

```bash
cd pipeline
python3.14 -m fogline.cli support --team "Cloud9 Kia"   # → sup_roams / sup_game tables, generated/support.md/.json
python3.14 -m fogline.cli web-export                    # → web/public/data/teams/<team>/support/<player>.json
```

`support` is part of `fogline all` (after `bot`, whose `bot_lane` table says which duos laned bot, A15). Takes ~80 s.

League numbers below are from the current data: 1,377 games where both duos laned bot (2,754 support-games). Lane
swaps are left out. Regenerate them with `fogline support`; `generated/support.md` is the source of truth.

## What the GRID feed has for supports

| Data | Source | Notes |
|---|---|---|
| Positions, every player | event | all ten players in each snapshot |
| Kills with assists, objectives | event | |
| Control Ward purchases | event | placements are inferred: a Control Ward leaving the inventory outside base (A6) |
| Oracle Lens (sweeper) purchase | event | trinket swaps show up as purchases |
| Vision score | event | only at GRID's checkpoints (~6:30, ~13:00), exact |
| **Stealth ward / trinket ward placements** | **not in the feed** | "deep ward" reads can't be built |
| Summoner spells, wave state | **not in the feed** | |

## Pattern 1: Roams (trips out of bot lane)

**Coach question:** when does the support leave bot lane, where to, with the jungler or alone, and does it pay off?

One row per trip (`sup_roams`), 1:30–14:00.

| Metric | Source | How |
|---|---|---|
| Trip | derived (A22) | alive, 5,000+ units from both fountains, 3,000+ units from the bot lane's centre path for 8 s+, until back within 2,000 |
| Where | derived (A22, A7) | farthest point: drake / bot river (counted apart, not a roam), mid lane, top lane, baron / top river, own / enemy jungle |
| With the jungler | derived (A22) | jungler within 2,000 units for at least half the trip |
| Bot laner left alone | derived (A22, A15) | the bot laner stayed in bot lane for at least half the trip |
| What followed (to 15 s after) | event | takedown he took part in, his death, both ("trade"), objective his team took within 2,500 units, or nothing |

**Check** (events the rule doesn't use): of the support's takedowns before 14:00 more than 3,500 units from bot lane,
**98%** (2,358/2,404) fall inside a detected trip. Whether a trip was planned can't be checked.

Rejected variant: with only the base box (`geo.in_base`) as "base", red-side and blue-side supports walking between
fountain and bot lane passed a corner the lane geometry doesn't count as bot lane, and showed up as "top lane" roams.
Anything within 5,000 units of a fountain now ends a trip.

**League baseline:** 4.59 trips per game, 25% of them to drake / bot river. 3.45 roams per game, 1.17 before 8:00,
first roam at a median 5:54. Where: top lane 3,089, mid lane 2,908, baron / top river 2,780, own jungle 645, enemy
jungle 73. Outcome: nothing 70%, takedown 16%, objective 6%, died 5%, trade 4%. With the jungler 25%; bot laner left
alone in lane 35%.

## Pattern 2: Vision control

**Coach question:** how much does he invest in vision, where do his Control Wards go, does he ward the drake before it
spawns, and does he out-vision the enemy support?

One row per support per game (`sup_game`).

| Metric | Source | How |
|---|---|---|
| Control Wards bought before 14:00, first buy | event | purchases |
| Control Wards placed before 14:00, in the enemy half, in the river | derived (A6, A7) | |
| Control Wards near the drake pit before drakes 1 and 2 (his and the enemy support's) | derived (A6) | placed within 3,000 units of the pit in the 2 minutes before it spawns |
| Started with Oracle Lens (sweeper) | event | bought before 1:30 |
| Vision score vs the enemy support at ~6:30 and ~13:00 | event | GRID checkpoints (first in 4:30–10:00 and in 11:00–16:00) |

**League baseline:** 4.0 Control Wards bought and 2.7 placed before 14:00, first bought at a median 4:52. Near the pit
before drake 1: 0.07 per game; before drake 2: 0.34. 52% start with Oracle Lens; all have it by 14:00 (so the swap
time itself isn't informative).

## Pattern 3: Early fights

**Coach question:** is he in the team's early kills, does he get caught alone, and who draws first blood?

| Metric | Source | How |
|---|---|---|
| Kill participation before 14:00 | event | his takedowns / his team's kills |
| Deaths before 14:00 | event | |
| Caught alone | derived (A23) | died with no living teammate within 2,500 units (positions held up to 5 s) |
| First blood | event | he got it or assisted, his team got it without him, he died, the enemy got it on someone else |

**League baseline:** kill participation 65%; 0.70 deaths per game before 14:00, 0.12 of them caught alone (17% of
support deaths). First blood: he takes part 29%, his team without him 21%, he's the victim 11%, the enemy on someone
else 39%.

## Player, champion or the enemy support? (`support_matchups.py`)

The champion and matchup tables are raw averages, so a gap there can be his champion pool or his opponents rather
than him. `fogline support-matchups` fits the jungle model (`jungle_matchups.analyse`, as `mid_matchups.py` does) on
six outcomes per laned support-game: before 14:00, roams (A22), Control Wards placed (A6), kill participation,
deaths and the share of his roams that paid off (takedown, trade or objective within 15 s; A22), plus his vision
score minus the enemy support's at GRID's ~13:00 checkpoint (event). Each is split into era, side, player, own champion, the enemy support's champion and the specific pair; all
but era and side are shrunk by sample size, with 95% intervals, a held-out test and the draft-order check. Output:
`generated/support_matchups.json` / `.md`. Minimum effects: 0.2 roams, 0.2 Control Wards, 5 points of kill
participation, 0.1 deaths, 5 points of roam payoff, 2 vision score.

What it finds (2,754 support-games): Control Wards placed are mostly the player (30 clear player effects vs ~2
expected by chance; champions move it less, e.g. Nami −0.5); roams depend on both the player and the champion (Leona,
Bard, Nautilus, Poppy +0.3–0.4; Nami, Seraphine, Milio −0.4); kill participation barely depends on any of them (adding
player and champion improves held-out error by 0.6%); no specific pair is clearly different for any outcome. For
Vulcan, the raw "fewer Control Wards than the league" disappears (own effect −0.00), while dying less is his own
(−0.25 deaths a game, clear).

Roam payoff barely depends on anything measured (player spread ±6 points, but the two "clear" players are at chance
level; champions ±4, none clear): whether a roam pays off isn't a stable trait of the support or his champion here.
Vision score at ~13:00 is mostly the player (±1.6; e.g. huhi +2.7, Busio −2.5), with no champion clearly different.

The Vision control card's "Play against it" line, only when clear: he wards the drake pit before drake 2 more (or
less) than the league, else he places clearly more (or fewer) Control Wards before 14:00.

## Assumptions

| Id | Rule | Measured |
|---|---|---|
| A1 | Roles | 99.2% agreement (see jungle analyzer) |
| A6 | Control Ward placements | see jungle analyzer |
| A15 | Who laned bot (lane swaps left out) | see bot analyzer |
| A22 | Trips out of bot lane (above) | 98% of far-from-lane takedowns fall in a detected trip |
| A23 | Caught alone: no teammate within 2,500 units at his death | positions only |

Texts: `profile.ASSUMPTIONS` / `profile.PLAIN`; roam recall is written to `generated/accuracy.json`
(`support_roam_recall`) on every run.

## Web export

`web/public/data/teams/<team_id>/support/<player_id>.json` for every rostered support (git-ignored), and three pattern
reads on the player (`id` / `kind`): `sup-roam` / `support-roams`, `sup-wards` / `support-vision`, `sup-fights` /
`support-fights`, each with an "At a glance" finding. They replace the old placeholder cards ("Ward timings vs dragon
spawn", "Roam windows", "Deep ward zones": deep wards aren't in the feed). Pages:
`/teams/:teamId/players/:playerId/support/{roams,vision,fights}`.

Shape (`SupportSummary` in `web/src/data/types.ts`; `Rate`, `Mean`, `Dist` as in the bot analyzer):

```ts
interface SupportSummary {
  player: { id; handle; teamId; teamName; imageUrl? };
  scopeNote: string;
  scopes: Record<"all" | "blue" | "red", {
    roams: { games; perGame; before8PerGame; riverTripsPerGame: Mean; first: Dist;
             destinations: Rate[]; outcomes: Rate[];                       // shares among roams
             paidOff; died; withJungler; adcAlone; enemyHalf: Rate;        // A22
             windows: { id; label; perGame: Mean; paidOff; died: Rate }[] };   // 1:30-6:00, 6:00-10:00, 10:00-14:00
    vision: { games; bought; placed; enemyHalf; river: Mean; firstBuy: Dist;
              drake: { drake: 1 | 2; his; opp: Mean; any: Rate }[];        // A6
              oracleStart: Rate; visionDiff: { checkpoint; diff: Mean; time: Dist }[];
              zones: Rate[] };                                             // placements per map area, whole game
    fights: { games; killParticipation: Rate; takedowns; deaths; caughtAlone: Mean;   // A23
              firstBlood: Rate[] };                                        // takedown / team / victim / enemy
  }>;
  habits: Habit[];   // "Is it him or his champions?" (support_matchups.json), as on the jungle / mid pages
  matchups: LaneMatchups;   // web_matchups.by_enemy, as on the bot / top pages: per enemy support's champion, his
                            // roamsPerGame, roamsPaid (k/n roams), wardsPlacedPerGame, killParticipation (k/n team
                            // kills), deathsPerGame; his picks and a per-pick split; vsLeague = every other support
  placements: { gameId; t; x; y; zone }[];   // every inferred Control Ward placement (A6), whole game
  games: SupportGame[];   // newest first: every trip (times, farthest x/y, destination, jungler, bot laner alone,
                          // outcome), Control Wards, Oracle start, vision diffs, kill participation, deaths, first blood
  notMeasured: string[];
  assumptions: Assumption[];   // A1, A6, A7, A9, A15, A22, A23
}
```

## Built vs planned

- Built: the three patterns as tables, league baseline, roam check, team section in `generated/support.md`; web export
  with At a glance reads, league comparisons with intervals, blue/red split, per-game rows; the three Fog Read pages,
  including the mid roams page's map and destination cards (`RoamExplorer`, fed support roams: drake / bot river trips are the side trips shown on demand,
  own and enemy jungle merge into one Jungle card) and a Control Ward placement map (whole game, scrubbed by game time,
  with each map area's share vs the league; the mid Control Ward page's `WardMapTimeline`); on the Early fights page,
  **Which enemy supports change his game?** (the shared lane matchup section: per enemy champion with 8+ games, clearly
  better or worse for him than for other supports on roam payoff, Control Wards placed, kill participation or deaths;
  roams a game is shown but never decides, since more roams isn't better or worse; matchups that play out as for anyone
  else are folded into one line; one table with his picks, click a row to split by pick), and the "Is it him or his
  champions?" chart from `support_matchups.py` under it. The old "by his champion" table is gone: the chart answers
  what his champions change, and the per-pick split shows his raw numbers.
- Built: vision score and roam payoff in the matchup model; a "Play against it" line on the Vision control card.
