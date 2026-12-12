# fogline docs

## Role analyzers

One page per analysed role: the three main patterns, how each is calculated, how far to trust it, and what's
built vs planned. Every role fogline analyses must have one (see `CLAUDE.md`).

| Role | Page | Status |
|---|---|---|
| Jungle | [jungle-analyzer.md](jungle-analyzer.md) | first clear & pathing, ganks & lane focus, objectives & vision, matchup breakdown, web export — built |
| Mid | [mid-analyzer.md](mid-analyzer.md) | roams, priority & river control, mid–jungle 2v2, matchup breakdowns, scouting profile — built |
| Top | [top-analyzer.md](top-analyzer.md) | lane matchup (gold, CS, solo kills, jungle pressure, plates, first tower), Teleport use (A20) and Teleports for drakes, side-lane time, matchup model (`top-matchups`), web export and pages — built |
| Bot | [bot-analyzer.md](bot-analyzer.md) | lane matchup (level-2 race, gold, CS, checkpoint stats), first back, drake setups, matchup model (`bot-matchups`), web export and pages — built |
| Support | [support-analyzer.md](support-analyzer.md) | roams out of bot lane (A22), vision control (Control Wards, Oracle Lens, vision score), early fights (kill participation, caught alone A23), matchup model (`support-matchups`), web export and pages — built |

## Method write-ups

| Page | Covers |
|---|---|
| [mid-roams.md](mid-roams.md) | Mid roam and lane-rotation detection in detail (A11) |
| [opponent-scouting.md](opponent-scouting.md) | One command for every opponent: side report, current jungler and mid profiles, web maps, highlights index |
| [side-advantage.md](side-advantage.md) | Blue/red win-rate gaps and what explains them, with confidence scores |
| [draft-matchups.md](draft-matchups.md) | Lane strength, counters, counter-pick payoff, duo synergy; solo queue data |
| [teamfights.md](teamfights.md) | Teamfights: fight definition (A26) and ult activations (A27) agreed; v1 built for Cloud9 (`fogline teamfights`, Teamfights page); fight style (A29) next |

## Data contracts (pipeline → web app)

| Page | Covers |
|---|---|
| [data-contract-pathing.md](data-contract-pathing.md) | Per-player paths, heatmaps, deaths, recalls, wards, lane draft, roams |

## Conventions used everywhere

- Every number is **event** (recorded by GRID) or **derived** (inferred). Derived numbers list the assumptions they
  rest on (A1–A23 and S1, `pipeline/fogline/profile.py` `ASSUMPTIONS`), and measured accuracy where a check exists.
  Nothing derived is described as verified.
- Rates show k/n and a 95% interval; tendencies need n ≥ 8 and are compared with a baseline.
- Games failing a critical integrity check are excluded from every analysis (`db.usable_game_ids`).

## Where the rules live

| What | Where |
|---|---|
| Assumptions A1–A13, S1 (method text + which accuracy check backs each) | `pipeline/fogline/profile.py` `ASSUMPTIONS` |
| Plain-language versions for the app's tooltips | `profile.py` `PLAIN`, `_plain_measured`, `web_assumptions()` |
| Measured accuracy numbers | `generated/accuracy.json`, written by `jungle_checks.py` / `midlane_checks.py` |
| Which games are usable at all | `db.py` `CRITICAL_CHECKS`, `usable_game_ids`; checks in `validate.py` `check_game` |
| Roles (A1) | `roles.py` `QUEST_ROLE`, `SUPPORT_ITEMS`, heuristic fallback |
| Map geometry (camps, pits, fountains, respawns) | `geo.py` |
| Jungle clears, ganks, first clear (A2–A6) | `jungle.py` constants (`CLEAR_GOLD`, `MIN_DWELL`, `GANK_RADIUS`, `LANE_PHASE`, …) |
| Mid roams (A11) | `midlane.py` constants (`WINDOW`, `AWAY`, `SIDE`, `ROTATION_*`, …) |
| Top lane, Teleports, side-lane time (A19–A21) | `toplane.py` (`LANE_WIDTH`, `TP_MIN_DIST`, `TP_MIN_SPEED`, `TP_WALK`, `TP_WALK_EXTRA`, `TP_BASE_CLEAR`, `NEAR_MATE`) |
| Support trips, vision, caught alone (A22–A23) | `supportlane.py` (`AWAY`, `BASE_ZONE`, `WITH_JG`, `ALONE`, `DRAKE_WARD`) |
| Mid priority / river control (A12) | `mid_priority.py` (`ARRIVE`, `SPAWN_TOLERANCE`, `FORWARD_WINDOW`) |
| Mid–jungle duo trips (A13) | `mid_jungle.py` (`OFF_LANE`, `TOGETHER`, `MIN_TRIP`, `JOIN`) |
| Reporting rules (min sample, "notable", intervals) | `profile.py` `MIN_N`, `rate`, `wilson` |
| Side gaps: factors, layers, scoring (S1) | `sides.py` `FACTORS`, `LAYER_OF`, `score_gap`, `score_factor` |
| Side gaps in the app: drivers, weak tier, tendencies, wording | `web_sides.py` `MAX_DRIVERS`, `WEAK_P`, `MIN_PER_SIDE`, `_texts` |
| Matchup models (minimum effects, factors) | `jungle_matchups.py`, `mid_matchups.py`, `bot_matchups.py`, `top_matchups.py`, `support_matchups.py`, `roam_matchups.py` `MIN_EFFECT`; lane gold in `matchups.py` |

When a rule changes: bump the module's `FEATURE_VERSION`, update the assumption text in `ASSUMPTIONS` **and** `PLAIN`,
and update the role's analyzer doc.
