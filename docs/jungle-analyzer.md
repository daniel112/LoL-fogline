# Jungle analyzer

What fogline analyses about a jungler, how each pattern is calculated, and how far to trust it.

| | |
|---|---|
| **Status** | Built: all three patterns, for every jungler in every usable pro game (3,474 jungler-games) |
| **Commands** | `python3.14 -m fogline.cli jungle` (features + accuracy checks) · `jungle-objectives --team "<team>"` (objective setup, A14) · `jungle-matchups --team "<team>"` (player / champion / enemy jungler breakdown) · `profile --team "<team>"` (scouting profile) · `pathing-export --all-teams` (web maps, every team) |
| **Code** | `pipeline/fogline/jungle.py`, `jungle_checks.py`, `jungle_objectives.py`, `profile.py` |
| **Outputs** | SQLite `jg_game`, `jg_camp_visits`, `jg_ganks` · `generated/profiles/<team>.md/.json` · `generated/jungle_validation.md` · `web/public/data/players/` |
| **Read first** | `generated/jungle_validation.md` (accuracy) and the profile's "Assumptions" section |

Every number is labelled **event** (recorded by GRID) or **derived** (inferred under the assumptions A1–A14 listed
in `profile.ASSUMPTIONS`). Derived values are never described as verified.

---

## Pattern 1: First clear and pathing

**Coach question:** *Where does their jungler start, which way do they path, and do they invade?*

**What's measured**
- Start camp and start side (top / bot half of the map), per map side
- Route to the first back, e.g. `Red Buff > Krugs > Raptors > Wolves > GANK Mid 2:33`, with back markers
- Where the first clear finishes (predicts where they show up next, e.g. scuttle side)
- Invades (enemy camps in the first clear), full clears (≥ 5 camps without a gank), first back time

**How it's calculated**
1. GRID has **no events for small camps** (buffs, gromp, wolves, raptors, krugs). A camp counts as cleared when the
   jungler's position is within ~1,050 units of its centre and either **≥ 30 gold above passive income** arrives
   before the next camp (camp gold appears in the *next* snapshot, after the jungler walked off) **or** they stay
   **≥ 8 s**. Kill/assist gold is never credited to a camp; a camp can't be cleared again before it respawns (A2).
2. The first clear runs from 0:40 until the first gank, the first camp cleared a second time, or 5:30 (A3).
3. **Scuttle kills are GRID events** and are used directly.
4. A recall = arriving in base after 1:30 without a death in the previous 5 s (A5).
5. Pathing stats use only games whose jungler positions are dense enough (max gap ≤ 45 s in 1:00–5:00).

**How far to trust it**
- **Camp-clear rule: 92% precision, 91% recall**, measured by running the same rule on scuttle crabs (the only camp
  with kill events) and scoring it against GRID's scuttle events (3,006 / 3,269 claims correct).
  Adjacent camps (gromp/blue buff, red buff/krugs) can swap credit.
- Path density: high for 2,622 jungler-games, medium 818, low 34 (low ones are excluded from pathing stats).

**Example (Cloud9 Kia, 2026):** on red side Blaber starts top side in 35/44 games, finishes the clear bot side
(32/44) and takes bot scuttle first (34/44, median 3:09).

---

## Pattern 2: Ganks and lane focus

**Coach question:** *When does their jungler gank, which lane, and does it work?*

**What's measured**
- First gank time; ganks before 8:00 and 15:00; share of pre-8:00 ganks per lane (top / mid / bot)
- Ganking before finishing the first clear (level 2–3 ganks)
- Outcome: kill (jungler involved or not), trade, jungler died, no kill

**How it's calculated (A4)**
A gank = between 2:30 and 15:00, the jungler is alive (not just respawned), away from camps and base, **standing on a
lane** and within **1,800 units of an enemy laner who is in that lane**. Sightings within 25 s merge into one gank.
"With a kill" = a team kill from 5 s before to 15 s after.

**How far to trust it**
- **Recall 65%:** of laning-phase kills where the jungler took part against an enemy laner, 65% fall inside a
  detected gank (3,974 / 6,067). Misses are mostly river and jungle-entrance fights, which by design aren't lane
  ganks.
- **Precision can't be measured** from the feed (no way to know a gank was intended). Every gank-based number is
  labelled derived (A4) and scores lower in confidence ratings.

**Example (Cloud9 Kia, 2026):** 50% of Blaber's pre-8:00 ganks go mid (39/78) vs 39% for opponents — notable.

---

## Pattern 3: Objectives and vision  ·  objective setup **built**

**Coach question:** *Which objectives does their jungler prioritise, is he there before they spawn, and does he beat
our jungler to them?*

**What's measured**
- **Objective setup** (`fogline jungle-objectives`, table `jg_objectives`, assumption **A14**), for every drake that
  spawns before 20:00, the first void grubs and the Rift Herald, and separately the first scuttle crabs (which one he
  goes to, top or bot; his scuttle = the one he reached first; when the junglers go to different ones there's no race).
  Late objectives are measured the same way and reported on their own: drakes spawning from 20:00 (`drake_late`; the
  Elder is left out), every Baron spawn (spawn events before 18:20 are feed glitches and skipped), and Atakhan (2025 games only: it was
  removed in 2026; void grubs and the Rift Herald remain). GRID
  doesn't say which river Atakhan's pit is on, so the pit comes from where it died (top or bot half), placed at the
  median spot junglers last-hit it on that river: (3215, 11484) top, (11623, 3588) bot, spread about 280 units, so the
  1,500-unit arrival radius covers it. Atakhan games where it wasn't killed are skipped (19 of 1,283).
  Validation, as for the early ones: the team that wins the race takes it 79% of the time (late drakes), 67% (Baron),
  65% (Atakhan).
  Per objective:
  - at the pit when it spawns ("in position"), and when he arrives relative to the spawn (**derived**)
  - who got there first, him or the enemy jungler (**derived**)
  - players of each team near the pit at spawn, and everyone's position at that moment (**derived**)
  - Control Wards placed near the pit from 2 min before the spawn until the take: his, his team's, theirs (derived, A6)
  - who took it, when, who landed the last hit, and whether the enemy jungler was there for his team's take
    (takes and last hits are **events**)
- Share of the game's two first scuttles taken (**event**)
- Team's first epic monster, first drake of the game, majority of early grubs (**event**)
- Jungler's share of epic last-hits (**event**: who landed the killing blow; Smite itself isn't in the feed)
- Control Ward placements per game and the most common zones (derived, A6)

**How it's calculated**
- Spawn times are GRID `game-respawned-*TierNPC` events (`npc_spawns`). A first spawn more than 10 s off the patch's
  usual time is treated as a feed glitch and skipped (same rule as the mid analyzer's A12).
- **Arrival** = the first time he's alive within **1,500 units** of the pit, between 90 s before the spawn and the take
  (or 90 s after spawning). Before the spawn, an arrival only counts if he stays: moving more than 3,000 units away,
  dying, or not being near it at the spawn moment resets it. "In position" = arrived by the spawn.
- **Who was first** compares his arrival with the enemy jungler's (within 2 s = same time).
- Team counts use positions held up to 20 s (A9) and a 2,000-unit radius (same as A10).
- Monster kills, their positions and the killing player are GRID events. For grubs, the take goes to the team that
  killed most of the wave-1 grubs.
- **Control Wards** have no placement event: a Control Ward leaving the inventory outside the fountain is treated
  as placed at the jungler's position (wards land within ~600 units). Other ward types and ward lifetimes aren't in
  the feed (A6).
- Zones are nearest-area labels on approximate map geometry (A7).

**How far to trust it**
- Checked against takes, which the arrival rule doesn't use (all junglers, usable games): when a jungler reaches the
  pit first his team takes it **70%** of the time for drakes, **75%** for grubs and **71%** for the Herald, vs 30% /
  25% / 29% when the enemy jungler is first. The first version (2,500-unit radius, no "stays" rule) only gave 57% /
  49% / 54%: 2,500 units reaches the nearest jungle camps (~2,100 units away), and junglers passing by a minute early
  counted as set up.
- Scuttle: the junglers go to different first scuttles in ~70% of games (blue side mostly top, red side mostly bot),
  so races are rarer (n = 472 each way) and a weaker check: first there → his team takes that scuttle 61% vs 39%.
  48% of junglers are at their scuttle when it spawns, so scuttle is kept out of the headline numbers.
- League baseline: at the pit by spawn 14% (drakes), 13% (grubs), 17% (Herald); median arrival 15–22 s after spawn.
  Late: 19% (drakes after 20:00), 11% (Baron, which is often not taken right at spawn), 6% (Atakhan); median arrival
  11 s, 33 s and 37 s after spawn.
- Objective takes are a **team** result and partly reflect how often the team is ahead.
- No independent check exists for Control Ward placement (A6). Positions are known about every 2 s, so arrival times
  are approximate.
- **Checked and set aside: steals and smite fights** (columns `steal`, `both_at_kill`, `team_near_kill`,
  `opp_near_kill` stay in `jg_objectives`; not on the web page). For drakes, Herald, Baron and Atakhan:
  - *Possible steal* (A24): the taking team's jungler landed the last hit, the other jungler was within 1,500 units of
    the pit, and the taking team was outnumbered there by 2+ (or one player against two or more). 74 takes in the data
    (0.6%). The prototype's looser rule (`prototypes/lol_jungle_report.py`) flagged 3-7%, and those takes' jungler
    last-hit share (84-86%) matched ordinary takes (87%). Too rare to say anything about a jungler (Blaber: 3 in 142
    games, all against his team), so not shown.
  - *Smite fight*: both junglers alive within 1,500 units of the pit when it died (2,088 objectives). Numbers decide
    most of it: the team with more players near the pit takes it 72% of the time, even numbers 50%, fewer 28%. After
    adjusting for numbers, a jungler's result isn't a stable trait: two random halves of each jungler's games don't
    agree (correlation -0.11 to +0.08 over five splits, 28-31 junglers with 20+ fights per half), and the spread
    between junglers with 40+ fights (0.044) is smaller than chance alone gives (0.054). So "wins smite fights" can't
    be told apart from luck in this data, and it isn't shown.
- **Contest or trade?** (assumption **A25**, `web_objectives._contest`, top of the Objective setup page). The coach
  question: should we contest objectives against this jungler's team, or trade across the map? Only habits that repeat
  from game to game can answer it, so every objective measure was put through a split-half check (two random halves of
  each jungler's games, 42-43 junglers with 30+ objectives per half; Spearman-Brown reliability, early / late):
  | Measure | All games | Within wins | Within losses |
  |---|---|---|---|
  | Players up at the pit when it died | 0.61 / 0.72 | 0.41 | 0.39 |
  | Team's Control Wards near the pit | 0.92 / 0.83 | 0.88 | 0.86 |
  | His team took it | 0.62 / 0.69 | 0.19 | 0.10 |
  | Beats the enemy jungler there | 0.29 / 0.66 | 0.28 | 0.02 |
  | At the pit by spawn | 0.19 / 0.13 | | |
  | Teammates near at spawn | 0.14 / 0.29 | | |
  "Took it" and "beats the enemy jungler" only look stable because they follow winning (the numbers edge correlates
  0.82 with win rate across junglers); within wins or losses they're noise. The read therefore uses:
  - the numbers edge (his team's players alive within 2,000 units minus theirs when it died), compared with the
    league within wins and within losses, so a strong team isn't mistaken for one that always groups;
  - his team's Control Wards near the pit (A6) as a lean when numbers are normal.
  Why these matter, league-wide, when both teams have someone at the pit: the side with more players takes it 84% of
  the time, even numbers 50%, fewer 16%; at even numbers, more Control Wards at the pit 55% vs fewer 45%.
  Verdict: *trade* (more players than the league in wins or losses), *contest* (fewer), else *lean contest* / *lean
  trade* (Control Wards clearly fewer / more), else *no lean*. Per-game averages, 95% intervals over games. Of 34
  junglers with 40+ games: 1 trade, 2 contest, 14 lean contest, 9 lean trade, 8 no lean. Blaber (Cloud9 Kia): lean
  contest (numbers normal in wins and losses; Control Wards 1.73 vs league 1.93).
  The same test decides what the page's "What this means" box and the roster card's "At a glance" may lead with:
  the Contest or trade read, his team's Control Wards near the pit, his share of last hits on his team's takes
  (reliability 0.71; 0.57 within wins, 0.38 within losses) and his first scuttle (0.42). "At the pit by spawn"
  (overall, late, per objective), teammates near at spawn, races and takes stay as context bullets, saying they don't
  repeat or that they follow winning; they're never the headline and never marked "Clear".
- **Not available:** Smite usage, summoner spells, wave state, stealth/trinket wards, ward kills by location.

**Outputs:** `generated/jungle_objectives.md/.json` (validation, league, team table) · web: the "Objective setup" Fog
Read (`web/public/data/teams/<team>/objective-setup/<player>.json`, `pipeline/fogline/web_objectives.py`).

**Example (Cloud9 Kia, 2026):** first drake of the game 60% (47/78) vs 40% for opponents — notable; control wards
7.9 per game, mostly bot-side river.

---

## Tying jungle behaviour to the matchup  ·  **built**

**Coach question:** *Does their jungler path or gank differently because of the enemy jungler, or is it them and their
champion?*

**How it's calculated** (`fogline jungle-matchups`, `pipeline/fogline/jungle_matchups.py`) — the same model as the mid
roam breakdown: each behaviour per game = league + era + map side + **player** + **own champion** + **enemy jungler's
champion** + **specific pair**, each shrunk by sample size, with 95% intervals, a held-out prediction test, and a
draft-order check (enemy jungler picked later). Behaviours: invades (A2, A3), top-side start (A2, A3), ganking before
finishing the first clear (A3, A4), ganks before 8:00 (A4). No lane-state term: these choices happen before 8:00.
Every section states how many were tested and how many would look "clear" by chance; results at chance level are
labelled as noise, and effects that don't improve held-out prediction are labelled weak.

**What it found (3,456 jungler-games)**

| Behaviour | What drives it | Enemy jungler / pair |
|---|---|---|
| Ganks before 8:00 | **Player** (spread ±0.18) and **own champion** (±0.14): e.g. Ivern +0.34, Nidalee +0.26, Sejuani +0.16; Xin Zhao −0.17, Wukong −0.16 | no clear effect |
| Ganking before finishing the first clear | **Player** (±8 points) and own champion (Sejuani +7, Pantheon −5) | no clear effect |
| Top-side start | **Player** (e.g. ON −13 points, Gryffinn +11) | enemy-jungler effects exist but don't improve held-out prediction → weak |
| Invades | nothing clear beyond chance | pair hits at chance level |

So: **jungle habits come from the player and their champion; the enemy jungler doesn't measurably change them.**
Cloud9 Kia's **Blaber** ganks less before finishing his first clear (−14 points, CI −21 to −7) and less before 8:00
(−0.27, CI −0.41 to −0.13) than his champions would predict — a personal full-clear style.

Output: `generated/jungle_matchups.md/.json`. In the web app: "Is it him or his champions?" on the jungler's first-clear
page (`JungleFirstClear.habits`, written by `web_jungle.py`).

## Web export

The first-clear summaries, routes and per-game first clears and ganks are exported for the web app by
`web_jungle.py` (`fogline web-export`), with full per-game paths, Control Wards and objectives in the per-player
pathing files (`fogline pathing-export`, [data-contract-pathing.md](data-contract-pathing.md)).
First clear routes are exported per side in `scopes.<blue|red>.clearMap` (`_clear_map`). Exact camp orders rarely
repeat (Blaber: 60 distinct orders in 73 red-side games), so "top 3 routes" would each be a few percent. Instead:
where he starts and where the clear ends (each adds up to 100%), how often he backs during the clear, and for each start
camp with 10%+ of games the common path to the end of the clear: at each step, what most of the games still on it do
next, stopping where at least as many of them end as take any one next step. A back doesn't stop it: after a back the
camp order often differs in every game (Blaber red side, Raptors start: 3 of 8 reach base after Raptors → Red buff →
Krugs, then three different orders), so the path goes on with the most common next step (ties: the step the whole group
takes most often from there), and `common.stepsK` records how many games are still on it at each step; the card says
how far 2+ games agree. A route is the whole stored first clear (camps, `[back]` markers drawn as a trip to
base, and the gank that ends it). The page shows one side at a time, drawn on that side's camps and scuttles; All games
asks for a side. Each start-camp group also carries the median `firstBack` / `firstGank` (derived), shown as two labelled stats under the map; the map draws only that path; own camps a path of 4+ own camps leaves out are crossed out and named in the path
after the leg that passes closest to them (smallest detour; e.g. Blaber red side, Krugs start: Red buff skipped in 19 of
21 games; he walks past it for ~2 s with no camp gold, and he reaches Krugs at 1:13–1:16 with only starting gold, so it
wasn't taken before). Where the other games go is a sentence under the map ("His clear ends at Bot scuttle in 13 of 21 games, …"), not
on the map.

## How results are reported

- Rates show **k/n** with a **95% interval**, and are compared with a **baseline** (the opposing junglers in the same
  games). "Notable" = the interval excludes the baseline; nothing with n < 8 is called a tendency.
- 2025 (patch 15) and 2026 (patch 16) are reported separately (role quests changed the early game).
- Recommendations fire only on notable differences or strong side predictability, and list their evidence and
  assumptions.
- Games failing a critical integrity check are excluded everywhere (`db.usable_game_ids`).

## Not covered yet

- Objective **steals** (the single-game prototype has a contested/steal heuristic; not in the pipeline yet)
- Counter-jungling after the first clear; jungler tracking for the enemy (where they are at 6–10 min)
