# Mid analyzer

What fogline analyses about a mid laner, how each pattern is calculated, and how far to trust it.

| | |
|---|---|
| **Status** | All three patterns **built** for every mid in every usable pro game: roams (+ matchup breakdown), priority & river control, mid–jungle duo. Lane context (pick order, gold at 10:00) built. |
| **Commands** | `python3.14 -m fogline.cli mid` (roams + validation) · `mid-profile --team "<team>"` (scouting profile per mid) · `mid-matchups-more` (priority/duo vs matchup) · `mid-matchups --team "<team>"` (player / champion / matchup breakdown) · `mid-priority --team "<team>"` (objective races, forward position) · `mid-jungle --team "<team>"` (duo trips, joined ganks, 2v2 skirmishes) · `pathing-export --all-teams` (web maps for every team, includes roams) · `matchups` (lane strength by champion) |
| **Code** | `pipeline/fogline/midlane.py`, `midlane_checks.py`, `pathing.py` |
| **Outputs** | SQLite `mid_roams`, `mid_game` · `generated/mid_validation.md` · `generated/mid_roam_matchups.md/.json` · `web/public/data/players/<id>/games/*.json` (`roams`) |
| **Details** | [mid-roams.md](mid-roams.md) (full roam method and validation) |

Every number is labelled **event** (recorded by GRID) or **derived** (inferred under the assumptions in
`profile.ASSUMPTIONS`). Derived values are never described as verified.

---

## Pattern 1: Roams — when, where, and whether they pay off  ·  **built**

**Coach question:** *Does their mid leave lane to affect side lanes, and is it worth it?*

**What's measured** (1:30–14:00)
- Roams per game, before 8:00, first roam time
- Destination: top lane, bot lane, dragon pit, baron pit, river, own/enemy jungle
- How it started: walked, or a fast move (Teleport, global ultimates)
- Outcome: takedown, trade, team kill without the mid, objective, mid died, nothing
- Cost: change in gold lead over the lane opponent across the roam (gold is event data)
- Lane opponent's response: followed to the same side, stayed mid, roamed elsewhere, recalled
- **Lane rotations** (mid moves to a side lane for a team swap) are counted separately — they aren't roams

**How it's calculated (A11)**
A mid is *away* when alive, out of base and **> 3,000 units** from the mid lane's centre line (beyond their own
raptors, wolves and buffs), and *back* within 2,000. A trip lasts ≥ 8 s or reaches a side area (> 5,000). Trips of
≥ 90 s, or ≥ 60 s in a side lane while a teammate holds mid, are **rotations**. Lane-swap games (mid near the mid
lane under half of 1:30–6:00) are excluded. Thresholds come from the measured position distribution.

**How far to trust it**
- **Recall 97%:** mid takedowns far from the mid lane that fall inside a detected trip (1,903 / 1,969). This shows
  trips aren't missed or cut short; it doesn't show intent.
- **Face validity:** with no champion information, the detection ranks roaming champions highest (Taliyah 1.85,
  Galio 1.80, Ryze 1.74 roams per game) and lane-bound control mages lowest (Azir 1.04, Orianna 1.16, Viktor 1.21);
  Twisted Fate has the most fast-move starts (25%).
- Roams (median 24 s, lane opponent stayed mid 31%) and rotations (median 97 s, opponent followed 70%) behave as two
  different things, which supports the split.
- **Precision can't be measured** (intent isn't in the feed). **No wave data**: a roam on a crashed wave and one that
  loses a wave look the same; the gold change is the only cost measure.

**Example:** league 1.47 roams / game; Cloud9 Kia's **Loki 1.49**, **APA 1.78** (APA roams more and rotates less).

---

## Pattern 2: Priority and river control — who moves first  ·  **built**

**Coach question:** *When an objective is coming up, is their mid first to the river?*

**What's measured** (every game where both mids laned mid: 1,668 games)
- For the **first scuttles, first drake, first void grubs and first herald**: did each mid come, who arrived first,
  by how many seconds, and which team took it
- **Forward position**: how far along the mid lane toward the enemy base each mid stands during 1:30–8:00 (both mids
  in lane), and the difference vs the lane opponent at the same moments
- Per player: share of objective "races" won (baseline 50%: it's one mid vs the other) and average forward position

**How it's calculated (A12)**
- **Spawn times are GRID events** (`game-respawned-*TierNPC`, stored in `npc_spawns`), not hard-coded: they differ by
  era (2026: scuttles 2:52, drake 4:53, grubs 7:53, herald 14:56) and even within 2025 (grubs at 5:53 on some
  patches, 7:53 on others). A spawn more than 10 s off its patch's usual time is treated as a feed glitch and skipped
  (1 case).
- A mid **arrives** when alive and within 2,500 units of the objective, between 60 s before it spawns and when it
  dies (or 90 s after spawning). First arrival = priority; "only us"/"only them" = the other mid never came.
- **Forward position** = distance along the mid lane from the map centre toward the enemy base, paired with the lane
  opponent's position within 2 s.

**How far to trust it** (checked against events the metric doesn't use)

| Check | Result |
|---|---|
| Mid won the race → team took the objective | **59–66%** (scuttle 59%, drake 63%, grubs 66%, herald 59%) vs **34–41%** when the mid lost it |
| Forward position ↔ lane gold lead at 10:00 | **r = 0.37** (95% CI 0.34–0.40, 3,336 mid-games) |
| Forward position → objective races | further-forward mids win **56%** of races vs 44% |

Limits: **no wave or minion data**, so "priority" is read from movement, not from who pushed the wave. Arriving at
the river isn't the same as contributing to the fight; the objective outcome is reported alongside for that reason.

**League baseline:** a mid comes to the first scuttle in 27% of games, first drake 55%, first grubs 58%, first herald
82%; when both mids come, the first one is typically 12–34 s ahead.

**Example (Cloud9 Kia):** **Loki stands further back than his lane opponents** (−140 units, 95% CI −256 to −25 —
clear) and wins 45–57% of objective races; **APA** tends to stand forward (+131, interval includes 0) and won 66% of
first-drake races (19/29, not yet clearly above 50%).

**Commands / outputs:** `python3.14 -m fogline.cli mid-priority --team "<team>"` → SQLite `mid_priority`,
`mid_forward`, `generated/mid_priority.md/.json`; per game in the web export as `priority`. In the web app: the mid's
**Lane priority** Fog Read (`web-export` → `teams/<id>/mid-priority/<player>.json`, `pipeline/fogline/web_mid_priority.py`),
with the scouting profile's recommendations and the "is it him or his champions?" split from `mid-matchups-more`.

---

## Pattern 3: Playing with the jungler — the mid–jungle 2v2  ·  **built**

**Coach question:** *Does their mid play with their jungler (invades, scuttle fights, ganks), and does it work?*

**What's measured** (1:30–14:00, every usable game, both teams: 3,456 team-games)
- **Duo trips:** the mid off-lane together with their own jungler — how often, where (river, own/enemy jungle, side
  lanes) and what came of it (takedown, trade, objective, died, nothing)
- **Joining the jungler's side-lane ganks:** share of the jungler's top/bot ganks (jungle analyzer, A4) the mid came to
- **2v2 skirmishes:** early kill clusters with both teams' mid and jungler present, and who won them (kills are events)
- Duo gold lead at 10:00 (mid + jungler vs mid + jungler, event) for context

**How it's calculated (A13)**
- A duo trip = the mid more than 1,500 units from the mid lane's centre line and within 2,000 units of their jungler
  for ≥ 5 s (positions held up to 20 s, A9). The off-lane rule matters: the mid lane runs through the middle of the
  map, so a jungler farming raptors is often near the mid without them playing together. Measured: mids are
  off-lane next to their jungler only ~2% of the early game, so trips are counted as episodes, not a time share.
- Joined a gank = within 2,500 units of the jungler at any point during it.
- Skirmish = kills within 20 s and 3,000 units; a team's duo was there when both its mid and jungler took part (kill,
  assist, death) or stood within 2,500 units of the first kill.

**How far to trust it** (checked against signals the detection doesn't use)

| Check | Result |
|---|---|
| Duo trips at early objectives | Duo trips cover ~5% of the early game, but the taking team's mid and jungler were on one for **35%** of early drakes, grubs and heralds (9,459) — ~7× chance |
| Stable habit, not noise | A mid's duo trips per game in odd vs even games: **r = 0.48** (31 mids with ≥ 40 games) |
| Face validity (champions) | Highest: Taliyah 3.00, Ryze 2.87, Ahri 2.69, Galio 2.55; lowest: Azir 2.04, Orianna 2.11, Viktor 2.22 — matches the roam results without using them |

Limits: being near the jungler isn't proof of a coordinated play; there's no ping/voice data, and skirmish presence
is positional. Duo trips and roams overlap (a mid roaming with the jungler is both) and are reported separately.

**League baseline:** 2.49 duo trips per team-game (median 13 s; 23% end in a takedown, 7% a trade, 25% an objective,
6% a death); mids join 27% of their jungler's top/bot ganks; 0.92 2v2+ skirmishes per game.

**Example (Cloud9 Kia):** **APA + Blaber** made duo trips more often than average (3.02 / game, 95% CI 2.59–3.45 —
notable); **Loki + Blaber** 2.61 / game (about average), won their 2v2 skirmishes 45–38, and Loki joined 33% of
Blaber's side-lane ganks.

**Commands / outputs:** `python3.14 -m fogline.cli mid-jungle --team "<team>"` (needs `jungle` for ganks) → SQLite
`duo_trips`, `duo_skirmishes`, `duo_game`, `generated/mid_jungle.md/.json`; per game in the web export as `duo` (in
both the mid's and the jungler's files). The 2v2 page's game view loads every player's snapshot positions for
the game (`web_duo.write_positions`, `data/games/<game>/positions.json`, event data) and draws the eight outside the
duo faded for context, with a faded cross where anyone died (kill events) until he respawns; they feed no number.

---

## Lane context (all patterns)  ·  **built**

Shown next to every mid game and heatmap, so behaviour can be read against the draft:
- **Pick order** in the lane: picked before or after the lane opponent (event; "likely counter-pick" when later —
  order only, not intent)
- **Gold difference at 10:00** vs the lane opponent (event)
- Heatmaps split by pick order (picked first / picked after the lane opponent)

## Tying behaviour to the matchup  ·  **built**

**Coach question:** *Their mid rarely roams on Viktor against Akali — is that the player, the champion, or the
counter-pick?*

**How it's calculated** (`fogline mid-matchups`, `pipeline/fogline/roam_matchups.py`)
Each laned-mid game's roam count (A11) is split into parts, fitted together across all 3,388 pro games:

> roams = league average + era + **lane state** (gold lead at 8:00: behind / even / ahead) + **player** +
> **own champion** + **lane opponent's champion** + **specific pair**

- Player, champion, opponent and pair are **shrunk toward 0 by sample size** (empirical Bayes: how much each kind of
  effect varies beyond noise is estimated from the data). 95% intervals use the matching formula; they ignore the
  uncertainty in the other parts, so they're slightly narrow.
- An effect is **clear** only if its interval excludes 0, it's at least ±0.1 roams/game, and that kind of effect has
  a measurable spread at all.
- **Held-out test:** does adding the opponent or the pair predict roams on unseen games better than player + champion?
- **Lane state as the in-between step:** each opponent effect is also fitted without lane state.
- **Draft order:** what's left after player, champion and lane state, split by whether the opponent picked after our
  mid (likely counter-pick).
- **Per game** (for the scouted team, also in the web export as `roamBreakdown`): observed vs expected roams, each
  part with its interval, a verdict ("mostly the champion", "no habit stands out", ...), and a note when a game is
  ≥ 1 roam from expected ("game-specific, not a habit").

**What it found (all pro games)**

| Part | Does it change roaming? |
|---|---|
| **Own champion** | **Yes, the biggest driver.** Spread ~0.26 roams/game. Clear: Taliyah +0.37, Galio +0.30, Ryze +0.27, Aurora +0.22, Ahri +0.15; Azir −0.38, Orianna −0.27, Viktor −0.24, Yone −0.24 |
| **Player** | **Yes, smaller.** Spread ~0.16. Clear: Bdd +0.29, APA +0.22, Faker +0.21; kyeahoo −0.17 |
| **Lane state at 8:00** | Small: ahead +0.16 roams/game; even/behind ≈ 0 |
| **Lane opponent's champion** | **Not measurable** (spread ~0.01). No opponent clearly changes how much a mid roams |
| **Specific pair** | **Not measurable** |
| **Draft order** (opponent picked later) | No clear effect for any opponent (closest: Galio −0.44, CI −0.91 to +0.03) |

Held-out: player + champion improve prediction by ~5%; adding the opponent or the pair adds **nothing**.

**So, for "Viktor rarely roams vs Akali":** the data says mids on Viktor roam less than average whoever they face
(−0.24/game); there's no measurable extra effect from facing Akali, from the specific pair, or from Akali being
picked later. Roam rates are noisy (±1.1 per game), so effects under ~0.2 roams/game, and anything pair-specific,
can't be seen with ~3,400 games.

### Priority and duo play vs the matchup

Same model (`fogline mid-matchups-more`, `pipeline/fogline/mid_matchups.py`; era + side + player + champion + lane
opponent + pair), on three outcomes:

| Outcome | What drives it | Lane opponent / pair |
|---|---|---|
| Forward position vs lane opponent (A12) | **Own champion and the lane opponent's champion** (each ±~220 units): e.g. LeBlanc +384, Cassiopeia +259; Sylas −385, Azir −275. Held-out prediction improves from +10% (player + champion) to +17% with the opponent | **The matchup matters here.** Partly by construction: the measure is relative to the opponent, so champion and opponent effects mirror each other. Pairs add little (+1 point) |
| Early objectives the mid came to (A12) | **Own champion** (Taliyah +0.20, Ryze +0.17; Viktor −0.26, Azir −0.24 of 3) | no clear effect |
| Duo trips with the jungler (A13) | **Own champion** (Taliyah +0.51, Ryze +0.43; Azir −0.37) and player | no clear effect |

Output: `generated/mid_matchups.md/.json`. The mid scouting profile uses these after-champion player effects to say
whether a tendency is the player's own habit or mostly their champion picks.

## Mid scouting profile  ·  **built**

`fogline mid-profile --team "<team>"` (`pipeline/fogline/mid_profile.py`) → `generated/profiles/mid-<player>.md/.json`:
roams, priority and duo play in one page per mid, across all of the player's games (any team), for all / 2025 / 2026.
Each metric vs the league (every other laned mid in the same era), with k/n or a mean and a 95% interval, "notable" only
when the interval excludes the league, and recommendations only on notable differences. Each recommendation says
whether the tendency survives accounting for champion picks and lane opponents; if not, it says so and is marked
*moderate*.

Example: **Loki** — "gives up lane space" (−140 units vs lane opponents) is notable, but mostly explained by his
champion picks and opponents (his own effect −64, CI −171 to +42). **APA** — roams more than most mids (1.78 / game,
a personal habit: +0.22 after champions), wins the race to dragon (65% of 60 races), and comes to the first scuttles
twice as often as the league.

## How results are reported

Same rules as the jungle analyzer: k/n with 95% intervals, league baselines, "notable" only when the interval
excludes the baseline, nothing with n < 8 called a tendency, eras reported separately, unusable games excluded.
