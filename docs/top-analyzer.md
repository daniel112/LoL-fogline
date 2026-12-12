# Top lane analyzer

What fogline measures about a top laner, how each number is calculated, and how far to trust it. Code:
`pipeline/fogline/toplane.py` (analysis), `pipeline/fogline/web_top.py` (web export), pages in
`web/src/features/top/TopPages.tsx`.

```bash
cd pipeline
python3.14 -m fogline.cli top --team "Cloud9 Kia"   # → top_lane / top_tp / top_side tables, generated/top_lane.md/.json
python3.14 -m fogline.cli web-export                # → web/public/data/teams/<team>/top-lane/<player>.json
```

`top` is part of `fogline all` (after `bot`; it needs `jungle` for the gank table). It uses the version 6 extractor
facts (levels, checkpoints, plates), like the bot analyzer. Takes ~45 s on every usable game.

League numbers below are from the current data (1,728 usable games, 1,483 with both top laners in top lane).
Regenerate them with `fogline top`; `generated/top_lane.md` is the source of truth.

## What the GRID feed has for top lane

| Data | Source | Notes |
|---|---|---|
| Positions, gold earned, every player | event | every event second; all ten players in each snapshot |
| Level-ups, kills with assists, plates, towers, objectives | event | |
| Checkpoints: exact CS, XP, damage | event | first one between 4:30 and 10:00 in 86% of laned top-laner games (2,544/2,966) |
| **Summoner spells (Teleport, Flash)** | **not in the feed** | Teleport is read from movement (A20) |
| Minion positions, wave state | **not in the feed** | push, freeze and slow-push can't be read |
| Role-quest items (2026) | event | "Top Lane Quest" / "Unleashed Teleport (Top Lane Quest Reward)" seen on some top laners; not used yet |

## Pattern 1: Lane matchup (the 1v1 and the jungle pressure on it)

**Coach question:** does he win his lane alone, does he get killed alone or by the jungler, and does the lane turn
into plates and the first tower?

One row per top laner per game (`top_lane`), lane numbers only for games where **both** top laners laned top (A19).
In 14% of games one didn't (mostly 2025 lane swaps); they keep their row with `laned = 0`.

| Metric | Source | How |
|---|---|---|
| Gold vs lane opponent at 3:00 / 6:00 / 10:00 | event | GRID's running gold-earned total |
| Level vs lane opponent at 3:00 / 6:00 / 10:00 | event | level-up events |
| Exact CS, XP and damage vs lane opponent at the first checkpoint | event | first GRID checkpoint between 4:30 and 10:00 |
| Solo kills / solo deaths before 14:00 | event | he killed (was killed by) the enemy top laner with no assists |
| Deaths before 14:00, and with the enemy jungler involved | event | jungler is the killer or an assist |
| First death of the two top laners | event | |
| Enemy / own jungler ganks top before 14:00 | derived (A4) | from the jungle analyzer's gank table |
| Top plates by 14:00, each team | event | |
| Who loses the top outer tower first | event | |
| Forward position | derived (A19) | share of on-lane positions 1:30–6:00 past the lane's midpoint |

**League baseline:** 0.09 solo kills per game before 14:00; 0.61 deaths, 0.41 of them with the enemy jungler
involved (two thirds of early top deaths involve the jungler); 0.82 enemy jungler ganks top before 14:00; 0.88 top
plates by 14:00.

## Pattern 2: Teleport use

**Coach question:** when and where does he Teleport, is it back to lane or onto the map, and does it pay off?

One row per detected Teleport before 25:00 (`top_tp`).

| Metric | Source | How |
|---|---|---|
| Teleport | derived (A20) | 4,000+ units between two consecutive alive positions at 2,000+ units/s (or, starting out of base with a gap of 8 s or less, 3,000+ units beyond walking at 650 units/s), landing 3,500+ units from both fountains |
| From base | derived (A20) | the jump starts in base: Teleport back to lane after a recall |
| Where it landed | derived (A20) | top / mid / bot lane, drake, baron / grubs pit, river, own / enemy jungle |
| What followed within 30 s | event | takedown by his team within 3,000 units (he's in it), his death, both ("trade"), an objective his team took within 60 s and 3,000 units, or nothing |

**Check** (events the rule doesn't use): the same rule on junglers and bot laners, who don't take Teleport in pro
play, finds **0.09** and **0.14** per game vs **1.80** for top laners (400 games). If all of their rate is noise,
about **6%** of top laners' detected Teleports aren't Teleports (bot-lane mages that do take Teleport, global
ultimates, position glitches). Missed Teleports can't be counted.

Walk allowance (added 2026-12-09, after a Garen Teleport was missed in a teamfight replay: 6,372 units in a 4 s gap
= 1,593 u/s): a Teleport that lands just before a longer gap between samples looks slower than 2,000 u/s. The extra
rule adds 0.24 per game for top laners and 0.03 for junglers / bot laners (false share 5.2% → 6.4%), so about 86% of
what it adds is real; its additions are mostly top laners and Teleport mids. Without the start-out-of-base condition
it picks up homeguard walks out of base after a recall. Written to `generated/accuracy.json` (`top_teleport`) on every run.

Rejected variants: without the fountain distance (only `in_base`), recalls whose next position falls just outside
the base box counted as Teleports (junglers 0.27 per game). Lower speed (1,500 u/s) doubles the junglers' rate.

**League baseline:** 1.86 Teleports per game before 25:00, 28% from base, first one at a median 11:06. 67% land away
from top lane: bot lane 1,435, mid lane 780, baron / grubs 600, drake 571, river 403, own jungle 297, enemy jungle 206.
Of those, within 30 s: nothing 59%, his team gets a takedown with him 19%, he dies 9%, objective 8%, trade 5%.

## Pattern 3: Side-lane time (14:00–25:00)

**Coach question:** after laning, is he alone in a side lane or grouped with his team?

One row per top laner per game (`top_side`), every alive position outside base from 14:00 to 25:00.

| Metric | Source | How |
|---|---|---|
| On a side lane | derived (A21) | top or bot lane (`geo.lane_at`), and which one |
| Alone on a side lane | derived (A21) | no teammate within 2,500 units (positions held up to 5 s) |
| Grouped | derived (A21) | two or more teammates within 2,500 units |
| In the enemy half of a side lane | derived (A21) | |
| Side-lane structures taken near him | event (check) | enemy top/bot-lane structures his team destroyed 14:00–25:00 with him within 3,000 units |

**League baseline:** on a side lane 66% of the time, alone on a side lane 51%, grouped with two or more 23%.

**Check, and what it says about the metric:** being alone on a side lane more often does **not** go with more towers
taken near him: 0.71 per game in the most-alone third of games vs 0.96 in the least-alone third. Grouped top laners
are present for more (grouped) tower takes. So "alone on a side lane" says where he stands, not that a split push
worked; show it as a tendency, never as split-push success.

## Assumptions

| Id | Rule | Measured |
|---|---|---|
| A1 | Roles | 99.2% agreement (see jungle analyzer) |
| A4 | Jungle ganks | gank recall (see jungle analyzer) |
| A19 | Top lane = within 1,500 units of the straight line between the two top outer towers; "laned top" = at least half of the alive positions 1:30–6:00 on it; forward = past the midpoint | positions only, not the wave |
| A20 | Teleport = long fast jump not landing in base (above) | ~5% may not be Teleports |
| A21 | Side-lane time 14:00–25:00: on a side lane / alone / grouped | positions only; not tied to tower takes |

Texts: `profile.ASSUMPTIONS` / `profile.PLAIN`.

## Web export

`web/public/data/teams/<team_id>/top-lane/<player_id>.json` for every rostered top laner (git-ignored), and three
pattern reads on the player (`id` / `kind`): `top-lane` / `top-lane-matchup`, `top-tp` / `top-teleport`,
`top-side` / `top-side-lane`, each with an "At a glance" finding. Pages: `/teams/:teamId/players/:playerId/top/{lane,
teleports,side-lane}`.

Shape (`TopLaneSummary` in `web/src/data/types.ts`; `Rate`, `Mean`, `Dist` as in the bot analyzer):

```ts
interface TopLaneSummary {
  player: { id; handle; teamId; teamName; imageUrl? };
  scopeNote: string;
  scopes: Record<"all" | "blue" | "red", {
    lane: { games; at: { minute: 3 | 6 | 10; goldDiff: Mean; levelDiff: Mean }[];
            checkpoint: { coverage: Rate; time: Dist; csDiff: Mean; xpDiff: Mean; damageDiff: Mean };
            fights: { soloKills; soloDeaths; kills; deaths; deathsJungler: Mean; diesFirst: Rate };   // before 14:00
            ganks: { enemy; enemyWithKill; own: Mean };                                              // A4
            structures: { plates; oppPlates: Mean; towerLostFirst: Rate };
            forward: { share; oppShare: Mean } };                                                    // A19
    teleport: { games; perGame; before14PerGame; awayPerGame: Mean; first: Dist; fromBase; away: Rate;
                destinations: Rate[]; outcomes: Rate[]; paidOff; died: Rate;                         // A20
                paidOffBy: (Rate & {label})[];   // worth it by landing area, league = every top laner's Teleports there
                drakes: { window; withTp; tpsForDrake; takenWithTp; takenWithoutTp: Rate } };       // drakes before 25:00
    side: { games; sideLane; alone; grouped; enemyHalf; top; bot: Mean; structuresNear: Mean };      // A21, shares 0-1
  }>;
  matchups: LaneMatchups;   // web_matchups.by_enemy: goldDiff10, csDiffCheckpoint, soloBalance (as on the bot page)
  habits: Habit[];          // "Is it him or his champions?" from top_matchups.json
  games: TopGame[];   // newest first: gold diffs, checkpoint CS, solo K/D, deaths (with jungler), ganks on him, plates,
                      // first tower, every Teleport (time, landing and origin x/y, destination, outcome), side-lane shares
  notMeasured: string[];
  assumptions: Assumption[];   // A1, A4, A9, A19-A21
}
```

`diesFirst` and `towerLostFirst` compare with an even 50% (`league: 0.5`). Destination and outcome shares are among
Teleports landing away from top lane.

**Teleports for drakes** (`teleport.drakes`): every drake taken before 25:00 in his games (event, both teams'), and
whether one of his map Teleports (A20) landed in the 90 s before the take. `withTp` = share of drakes he Teleported
in for; `tpsForDrake` = share of his map Teleports that were for a drake; `takenWithTp` / `takenWithoutTp` = his
team took it (league ≈ 50% because both teams' drakes count). Association, not cause.

**Which enemy top laners give him a hard lane?** Same section as the bot page (`web_matchups.by_enemy`): per enemy
champion with 8+ games, "harder" / "easier" for him only when gold at 10:00, CS at ~6:30 or solo kills minus solo
deaths is clearly worse / better than every other top laner's against that champion.

**Play against it** lines: Teleport card when he Teleports in for drakes clearly more than the league, or onto the
map clearly more / less; side-lane card when he's alone clearly more (with the league-wide check that it doesn't go
with more towers near him), grouped clearly more, or alone clearly less.

## Player, champion or the enemy top laner? (`top_matchups.py`)

`fogline top-matchups` (in `fogline all`, after `top`) runs the shrinkage model (`jungle_matchups.analyse`) on four
outcomes per laned game: gold vs the enemy top laner at 10:00 (event), CS at the ~6:30 checkpoint (event), share of
1:30–10:00 in the forward half of the lane (A19), and map Teleports before 25:00 (A20). Minimum effects: 150 gold,
2 CS, 5 points, 0.2 Teleports. Output `generated/top_matchups.json` / `.md`, shown as "Is it him or his champions?"
on the Lane matchup page.

First run (2,966 laned games): top lane is mostly the champions. Gold at 10:00 spreads ±232 by champion and only ±66
by player (no player clearly different); CS ±4.7 by champion, ±1.8 by player; lane position ±14 points by champion,
±4 by player. Map Teleports barely depend on anything measured (Shen more, Yorick fewer). Specific pairs matter only
for lane position (e.g. K'Sante vs Gnar).

## Built vs planned

- Built: the three patterns as tables, league baseline, Teleport check, side-lane check, team section in
  `generated/top_lane.md`; web export with At a glance reads, league comparisons with intervals, blue/red split,
  matchup table, per-game rows; the three Fog Read pages, with the Teleport page led by a "where they land, and where they work" table (share and worth-it rate per area vs the league); its Game by game table (collapsed by default) drives a map beside it (a picked game's Teleports numbered with their paths, one Teleport highlighted, or every landing).
- Built: Teleports for drakes, "Play against it" lines on all three cards, the matchup model and its chart, and the
  "which enemy top laners give him a hard lane?" section.
- Planned:
  - Use the 2026 role-quest items (when the Unleashed Teleport is earned) to split Teleports before / after it.
