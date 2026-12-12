# Opponent scouting

One command builds everything fogline knows about the teams the scouted team plays, and an index of highlights.
Code: `pipeline/fogline/scouting.py`.

```bash
cd pipeline
python3.14 -m fogline.cli scout-opponents [--team "Cloud9 Kia"]   # ~3 min → generated/scouting/README.md
python3.14 -m fogline.cli web-export                               # picks up the opponents' maps
```

`fogline all` runs it too (after `pathing-export`, before `web-export`).

## What it builds

For every opponent the scouted team faced in its most recent era (2026, patch 16), most recent first:

| Piece | Scope | Output |
|---|---|---|
| Side report | the team, all usable games; league baseline = other games of the same events | `generated/sides/<team>.md` ([side-advantage.md](side-advantage.md)) |
| Jungle profile | the **current** jungler (from the team's latest game), across **all of that player's games on every team** | `generated/profiles/jungle-<player>.md` ([jungle-analyzer.md](jungle-analyzer.md)) |
| Mid profiles | every mid who played for the team, all of their games | `generated/profiles/mid-<player>.md` ([mid-analyzer.md](mid-analyzer.md)) |
| Index | one section per opponent | `generated/scouting/README.md` / `.json` |

## Why per player, not per team

Five of the seven 2026 opponents used two or three junglers. A team-level jungle profile would blend them; the
matchup breakdown showed jungle habits are mostly personal (player + own champion), so the profile follows the current
jungler across teams instead. Mid profiles already worked that way.

## Integrity rules

- Teams are keyed by **id**, never by name (Team Liquid appears as "Team Liquid", "Team Liquid Alienware" and "Team
  Liquid Honda"; the index lists the other names).
- Only games that passed every critical integrity check are used (`db.usable_game_ids`).
- The index **copies** lines from the underlying reports (strength, event/derived, assumption ids) — it never
  rewords a finding into a stronger claim. Side gaps show their confidence band; patterns are only listed when the gap
  isn't "could be chance".
- Per-game web maps and roam breakdowns are no longer written here: `pathing-export --all-teams` (the stage before
  this one in `fogline all`) exports every team, re-checks every file (K/D/A against GRID's final box score, paths
  against the snapshot table, map bounds) and fails the build if any game file has a problem.

## Current run (Cloud9 Kia's 2026 opponents)

LYON, Team Liquid Alienware, Shopify Rebellion, Sentinels, FlyQuest, Disguised, Dignitas — 42 to 113 usable games
each. Per-game maps now cover every team (`pathing-export --all-teams`), so a player's games for his earlier teams
(e.g. APA before he joined Cloud9 Kia) have maps too.

## Limits

- Profiles describe tendencies with intervals; small samples (a current player with few games) produce few or no
  "notable" findings, which the index shows as "nothing notable vs the baseline".
- Jungle profile baseline = the junglers they faced; mid profile baseline = every other laned mid in the same era.
- Everything derived is inferred under the listed assumptions and is not VOD-verified.
