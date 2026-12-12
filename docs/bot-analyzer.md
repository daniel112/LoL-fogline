# Bot lane analyzer

What fogline measures about a bot duo (bot laner + support) in the laning phase, how each number is calculated, and
how far to trust it. Code: `pipeline/fogline/botlane.py` (analysis), `pipeline/fogline/web_bot.py` (web export).

```bash
cd pipeline
python3.14 -m fogline.cli bot --team "Cloud9 Kia"   # → bot_lane / bot_backs / bot_drakes tables, generated/bot_lane.md/.json
python3.14 -m fogline.cli web-export                # → web/public/data/teams/<team>/bot-lane/<player>.json
```

`bot` is part of `fogline all`. It needs the version 6 extractor facts (`levels`, `checkpoints`, `plates`), so after
pulling this change run `fogline all --extract` once.

League numbers below are from the current data (1,728 usable games, 1,377 with both bot laners in bot lane).
Regenerate them with `fogline bot`; `generated/bot_lane.md` is the source of truth.

## What the GRID feed has for bot lane

| Data | Source | Notes |
|---|---|---|
| Positions, gold earned, net worth, every player | event | ~every 3 s in lane (3.3 s average for bot laners 4:00–7:00) |
| Level-ups (`player-completed-increaseLevel`) | event | stored in `levels`; level 2 timing to the second |
| **Checkpoints**: exact CS, XP, damage dealt and taken, vision score, health | event | GRID resends the full game state a few times per game (~6:30, ~13:00, …). 86% of games have one between 4:30 and 10:00 (median 6:00). Stored in `checkpoints`. Levels agree with the level-up events everywhere before 20:00; later the checkpoint level sometimes lags by one |
| Turret plates (`player-completed-destroyTurretPlate<Lane>`) | event | stored in `plates` |
| Item purchases, drake spawns and takes, kills with assists | event | |
| Minion positions, wave state | **not in the feed** | push, freeze and slow-push can't be read directly |
| Summoner spells (Flash) | **not in the feed** | only ultimate casts are logged; positions every ~3 s can't separate a Flash from walking |
| Ward placements other than Control Wards | **not in the feed** | Control Wards: see the jungle analyzer (A6) |

## Pattern 1: Lane Matchup

**Coach question:** who wins the 2v2, how early, and does it turn into anything?

One row per team per game (`bot_lane`), only for games where **both** bot laners laned bot (A15). In 20% of games one
didn't (mostly 2025 lane swaps); those games keep their row with `laned = 0` and are left out of every lane number.

| Metric | Source | How |
|---|---|---|
| **Level-2 race** | event | each duo's first level 2 (bot laner or support, whichever is first). Within 1 s = "same time" (9% of lanes) |
| Gold at 3:00 and 6:00 (bot laner, duo) vs the enemy | event | GRID's running gold-earned total, last value at or before the minute |
| Level at 3:00 and 6:00 (bot laner, support) vs the enemy | event | from the level-up events |
| **CS lead at 3:00** | derived (A16) | estimated from gold; shown only as *ahead 5+ / even / behind 5+* |
| **Exact CS, duo XP, damage dealt / taken, support vision** at the first checkpoint | event | first GRID checkpoint between 4:30 and 10:00; its time is shown |
| Kills on the enemy duo, deaths of our duo, before 3:00 / 6:00 | event | |
| First kill in bot lane (before 6:00) | event | first death of any of the four bot players |
| Bot plates by 14:00, each team | event | |
| Forward position | derived (A15) | share of the bot laner's on-lane positions (1:30–6:00) past the middle of the lane |

### CS from gold (A16)

The feed gives exact CS only at the checkpoints. Between them, every gold gain is counted as farm (or passive income)
unless it came within 1 s of a kill or assist, a monster last hit, an own-team tower, or a plate. A straight-line fit
of the checkpoint CS on that "farm gold" and the game time turns it into CS (no hand-entered minion gold values: the
fit learns them, and it absorbs passive income).

**Measured accuracy** (fit on one era, tested on the other, against the exact checkpoint CS of bot laners at ~6:30):
off by **2.4 CS** on average (90% within 5); the CS *difference* between the two bot laners is off by **3.1** (90%
within 6.7). When the estimate says one bot laner leads by 5+, the right player is ahead in **97%** of lanes
(701/723), and really 5+ ahead in 88% (633/723).

The 3:00 estimate uses the same formula but can't be checked directly (checkpoints before 4:30 are rare). That's why
it's only shown as a lead bucket, never as a CS number.

### What winning level 2 goes with (league-wide)

One comparison per game: the duo that hit level 2 first vs the duo that didn't, in the same game (exact McNemar test on
the games where only one of them had it). 1,254 games with a decided race.

| Outcome | Race winner | Race loser | p |
|---|---|---|---|
| Bot laner ahead in gold at 3:00 | 78% | 21% | < 0.001 |
| Bot laner ahead in gold at 6:00 | 66% | 34% | < 0.001 |
| Bot laner ahead in CS at the ~6:30 checkpoint | 65% | 30% | < 0.001 |
| More bot plates by 14:00 | 38% | 31% | 0.005 |
| Gets the first kill in bot lane (before 6:00, 407 games with one) | 53% | 47% | 0.20 |
| Kills someone in the enemy duo before 3:00 | 4% | 5% | 0.52 |
| Loses someone in the duo before 6:00 | 20% | 21% | 0.45 |
| Wins the game | 52% | 48% | 0.18 |

**Reading:** winning the race (the event-based stand-in for "pushing the first wave") goes with a **gold and CS lead
and more plates**, but **not with more early kills or fewer deaths**, and not clearly with winning the game. The gold
and CS rows partly *are* the race (getting level 2 first means more of the first wave was killed), so they mainly show
the race measures something real. Association, not cause.

## Pattern 2: First back timing

**Coach question:** when does the duo reset, together or alone, and what do they buy?

One row per bot laner and support per game (`bot_backs`).

| Metric | Source | How |
|---|---|---|
| First back time | derived (A17) | first item purchase after 1:30 (purchases are events) = when they reached the shop |
| After a death | event | died between 1:30 and that purchase (9% of first backs) |
| Gold earned by then | event | |
| Items bought | event | every purchase within 20 s of the first one, undone purchases removed |
| Backed together | derived (A17) | bot laner and support both back within 15 s, neither after a death (46% league-wide) |
| Before the lane opponent | derived (A17) | compared only when neither back followed a death |

**Check:** the player is seen in base within 15 s of **96%** of these purchases. A purchase event often carries the
position from just before the recall finished, so the purchase's own position isn't used on its own. League median
first back: 4:21.

**Limit:** the shop time is not the recall start. A player who walks back, or waits in base before buying, looks later.

## Pattern 3: Dragon-side setups

**Coach question:** where is the bot duo in the minute before the first two drakes, does it get to the pit first, and
which team takes them?

One row per team per drake (`bot_drakes`), first two drakes spawning before 20:00 (spawn times and takes are events;
spawns more than 10 s off the patch's usual time are skipped as feed glitches, as in A14).

| Metric | Source | How |
|---|---|---|
| Duo arrival at the pit | derived (A18) | the A14 rule (alive within 1,500 units, from 90 s before spawn; leaving or dying before the spawn resets it), for the bot laner and the support; the duo has arrived when the second one has |
| Race vs the enemy duo, in position by spawn | derived (A18) | as A14 |
| Distance to the pit 60 s before and at spawn | derived (A9) | positions held up to 20 s |
| Duo there for the take | derived (A18, A10) | both alive within 2,000 units of the pit when it died |
| Who took it | event | |

**Checks** (events the rule doesn't use):
- When a duo gets to the pit first, its team takes the drake **76%** of the time (937/1,241 races); when second, 24%.
- Arrival radius: 1,500 gives the clearest split (79% / 21% on a 500-game sample); 2,000 / 2,500 / 3,000 catch more
  arrivals but split less (72% / 66% / 62%). 1,500 is kept, the same as A14.
- **Drake 1 is not a bot-duo play:** the duo reaches the pit in only 12% of first drakes (15% are there for the take),
  and the duo that's closer at spawn takes it 49% of the time (no edge). **Drake 2 is:** the duo arrives in 34% of
  games, and the closer duo's team takes it **62%** of the time (38% when further).

Almost no bot duo is at the pit *when* a drake spawns (0% for drake 1, 2% for drake 2): they rotate after it spawns,
so "in position" is shown but the race and "there for the take" carry the information.

## Assumptions

| Id | Rule | Measured |
|---|---|---|
| A1 | Roles (bot laner = no role-quest item in 2026; heuristic in 2025) | 99.2% agreement (see jungle analyzer) |
| A15 | Bot lane = within 1,500 units of the straight line between the two bot outer towers (the pro lane cuts the corner). "Laned bot" = at least half of the bot laner's alive positions 1:30–6:00 on it. Forward = past the lane's midpoint | positions only, not the wave |
| A16 | CS from gold (above) | 2.4 CS average error, lead direction right 97% at 5+ |
| A17 | First back = first purchase after 1:30 | 96% seen in base within 15 s |
| A18 | Bot duo at the drake: A14's arrival rule applied to both bot players | race winner's team takes it 76% |

Texts: `profile.ASSUMPTIONS` / `profile.PLAIN`. CS accuracy is written to `generated/accuracy.json` (`cs_from_gold`)
on every `fogline bot` run.

## Tested and left out

- **Freezing.** Rule tested: our bot laner alive, 300–1,600 units in front of their own outer tower for 30 s+, still
  farming (gold 40+ above passive income per 30 s), while the enemy bot laner stands at mid-lane or closer and earns no
  more than 15 above passive, with no kills in between (2:30–14:00, outer towers up). Across all 142 Cloud9 Kia games
  only 3 half-minute stretches matched. When the positions look like a freeze, the "frozen out" side still earns ~182
  gold per 30 s (normal farming). Early pro bot lane pushes and crashes waves rather than holding them; a metric that
  reads 0 in almost every game would look like a finding. Not shown.
- **Flash / summoner spells:** not in the feed (see above).

## Web export

`web/public/data/teams/<team_id>/bot-lane/<player_id>.json` for every rostered bot laner (git-ignored), and three
pattern reads on the player (`id` / `kind`): `bot-lane` / `bot-lane-matchup`, `bot-back` / `bot-first-back`,
`bot-drake` / `bot-dragon-setup`, each with an "At a glance" finding. The web app needs these kinds added to
`PatternKind` and detail pages (UI work; see TODO.md).

Shape (`BotLaneSummary`):

```ts
type Rate = { k: number; n: number; ci: [number, number]; reportable: boolean; notable: boolean;
              direction: "higher" | "lower" | null; league: number | null };
type Mean = { value: number | null; n: number; ci: [number, number] | null; league: number | null;
              notable: boolean; direction: "higher" | "lower" | null };
type Dist = { n: number; median?: number; p25?: number; p75?: number; leagueMedian?: number | null };

interface BotLaneSummary {
  player: { id: string; handle: string; teamId: string; teamName: string; imageUrl?: string };
  scopeNote: string;
  scopes: Record<"all" | "blue" | "red", {
    lane: {
      games: number;
      level2: { won: Rate; sameTime: Rate; time: Dist; leadSeconds: Mean; provenance: Provenance };
      at: { minute: 3 | 6; botGoldDiff: Mean; duoGoldDiff: Mean; botLevelDiff: Mean; supportLevelDiff: Mean;
            provenance: Provenance }[];
      csLead3: { bucketSize: number; ahead: Rate; even: Rate; behind: Rate; provenance: Provenance };   // A16
      checkpoint: { coverage: Rate; time: Dist; csDiff: Mean; duoXpDiff: Mean; botDamageDiff: Mean;
                    botDamageTakenDiff: Mean; supportVisionDiff: Mean; provenance: Provenance };
      early: { firstBotKill: Rate; kills3: Mean; deaths3: Mean; kills6: Mean; deaths6: Mean;
               plates14: Mean; oppPlates14: Mean; provenance: Provenance };
      forward: { share: Mean; oppShare: Mean; provenance: Provenance };                                  // A15
    };
    firstBack: BackBlock;          // the bot laner
    supportFirstBack: BackBlock;   // his supports in the same games
    drakes: { drake: 1 | 2; spawns: number; duoArrived: Rate; inPosition: Rate; racesWon: Rate; duoAtTake: Rate;
              taken: Rate; takenWhenFirst: Rate; takenWhenSecond: Rate; botDistance60: Dist;
              botDistanceAtSpawn: Dist; provenance: Provenance; takenProvenance: Provenance }[];
  }>;
  matchups: LaneMatchups;
  level2Links: { rows: { outcome: string; games: number; won_race: [number, number]; lost_race: [number, number];
                         p: number | null }[]; note: string };
  games: BotGame[];                // newest first: champions, level-2 race, gold diffs, CS bucket, checkpoint,
                                   // kills/deaths, plates, both first backs, both drakes (field names as in web_bot.py)
  notMeasured: string[];           // wave state, Flash
  assumptions: Assumption[];       // A1, A9, A15–A18
}
type BackBlock = { games: number; time: Dist; goldEarned: Mean; afterDeath: Rate; together: Rate; beforeOpponent: Rate;
                   items: { item: string; games: number; share: number }[]; provenance: Provenance;
                   itemsProvenance: Provenance };
type LaneMatchups = { vsChampion: Row[]; minGames: number; provenance: Provenance };   // web_matchups.by_enemy
type Raw = { games: number; reportable: boolean; wins: number;
             stats: { level2Won: { k: number; n: number }; goldDiff6: number | null; csDiffCheckpoint: number | null } };
type Row = Raw & { label: string;                                          // enemy bot laner's champion
                   picks: { champion: string; games: number }[];           // his picks into it
                   byPick: (Raw & { champion: string })[];                 // the same numbers per pick
                   vsLeague: { games: number; stats: { level2Won: Rate; goldDiff6: Mean; csDiffCheckpoint: Mean } } };
                   // him vs every other bot laner against that champion (his games left out of the league side)
```

Rates against a fixed 50% (`level2.won`, `early.firstBotKill`, `racesWon`, `beforeOpponent`) use `league: 0.5`.
Matchup rows are raw counts (no shrinkage). The page answers "which enemy bot laners give him a hard lane?": for
each enemy champion with 8+ games, it's "harder for him than for other bot laners" only when level 2, gold at 6:00 or
CS at ~6:30 is clearly worse than `vsLeague` (outside his 95% range), "easier" when clearly better. Below the answer,
one table (rows under 8 games behind a toggle; click a row to split it by his pick). The old champion-vs-champion
table is gone: it repeated the same games in 2–3 game rows, and the matchup model finds no specific pair clearly
different.
`habits: Habit[]` holds the "Is it him or his champions?" chart from `bot_matchups.json` (below); gold and CS use
`format: "int"` / `"number"` with `baseline: "even"` (compared with an even lane, 0).

The First back and Dragon-side cards get a "Play against it" line only when a rate is clearly different: backing
with the support (vs the league), backing before the lane opponent (vs 50%), the duo at the second drake's take (vs
the league), or reaching the pit first (vs 50%). Otherwise `counter` stays null.

## Player, champion or the enemy bot laner? (`bot_matchups.py`)

`fogline bot-matchups` (in `fogline all`, after `bot`) runs the jungle/mid/support shrinkage model
(`jungle_matchups.analyse`) on four outcomes per laned game for the bot laner: level-2 races won (event, games where
one side got there first), his gold minus the enemy bot laner's at 6:00 (event), CS minus the enemy's at the ~6:30
checkpoint (event), and share of 1:30–8:00 in the forward half of the lane (A15). Factors: player, own champion,
enemy bot laner's champion, specific pair; era and side fixed. Minimum effects: 5 points (level 2, forward), 100
gold, 2 CS. Output `generated/bot_matchups.json` / `.md`.

First run (2,754 laned games): level-2 races and forward position depend on both champion (spread ±16 / ±10 points)
and player (±8 / ±5); gold at 6:00 depends on the player a little (±45 gold) and barely on champions; CS at the
checkpoint depends on the player (±2 CS); no specific pair is clearly different for level 2, gold or position. The
supports aren't in the model, so part of a bot laner's "own" effect can be his usual support's. Each game counts once
per bot laner, so lane-vs-lane outcomes appear twice, mirrored.

## Built vs planned

- Built: all three patterns, league comparison, blue/red split, matchup tables, per-game rows, web export, and the
  web detail pages (`web/src/features/bot/`, routes `/teams/:teamId/players/:playerId/bot/{lane,first-back,dragons}`).
- Built: the shrinkage matchup model (`bot_matchups.py`) and its "Is it him or his champions?" chart on the Lane
  Matchup page; "Play against it" lines on all three cards when a rate is clearly different.
- Support-specific reads are the support analyzer's (docs/support-analyzer.md).
