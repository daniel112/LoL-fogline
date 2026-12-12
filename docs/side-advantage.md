# Side advantage: how fogline derives it

How fogline decides whether a team really plays better on one side of the map, what might explain it, and how
confident each claim is. Code: `pipeline/fogline/sides.py`. Run it with:

```bash
cd pipeline
python3.14 -m fogline.cli extract --with-league   # team games + the rest of the team's events (league baseline)
python3.14 -m fogline.cli validate && python3.14 -m fogline.cli jungle
python3.14 -m fogline.cli sides --team "Cloud9 Kia"   # → generated/sides/<team>.md / .json
```

Numbers in the worked example below are from the current data (Cloud9 Kia, 142 games). Regenerate them rather
than copying them into other documents: the report is the source of truth.

## 1. The question has two parts

1. **Is the side gap real?** Does the team win more on one side than on the other, by more than chance and more than
   the map itself gives everyone?
2. **Why?** Which things happen more on the stronger side *and* go with winning?

Part 1 is a measurement; part 2 is a search for associations. The second can suggest reasons but cannot prove them.

## 2. Is the side gap real?

**Side win rates (event data).** Each game records which side each team played and who won. Win rate per side is
`wins / games` with a Wilson 95% interval.

**Gap and significance.** The gap is `blue win rate − red win rate`. A Fisher exact test on the 2×2 table
(side × won) gives the chance of a gap at least this large if side made no difference.

**League baseline.** Some of a gap can come from the map or the patch, not the team. fogline extracts every other game
from the same events (games without the scouted team) and measures the league's blue-side win rate. A team's gap only
counts as team-specific if it's clearly bigger than the league's.

**Eras.** 2025 (patch 15) and 2026 (patch 16) are reported separately because the early game and the draft rules
changed (2026 lets a team choose side *or* first pick, so side and pick order are no longer linked).

## 3. Why? Three layers of candidate factors

Every team-game gets ~39 yes/no factors. They are grouped by *when* they're decided, because that's what separates a
possible cause from a symptom:

| Layer | What it means | Factors | Source |
|---|---|---|---|
| **1. Draft** | decided before the game | had first pick; which role made the last pick (mid / top / bot duo); each role **counter-picked** (picked after the enemy player in the same role) | event (draft order); roles use A1 |
| **2. Early actions** | what the jungler, mid and duo chose to do | jungler: started top side; invaded; ganked before finishing the first clear; ganked top / mid / bot before 8:00; 2+ ganks before 8:00; full clear · mid: roamed 2+ times before 14:00; first to the first drake / grubs / Herald; stood further forward than the lane opponent · duo: moved together 3+ times; mid joined a top/bot gank · vision: more than 8 Control Wards before 14:00 | **derived** (A2–A4 jungle, A11 roams, A12 priority, A13 duo, A6 wards) |
| **3. Early outcomes** | how the game is going by 10–15 min | each role ahead of its lane opponent in gold at 10:00; team ahead at 10:00 / 15:00; first blood; first drake; first tower; most early void grubs; Rift Herald plus (derived): a mid roam ended in a takedown (A11); won more early 2v2 fights than lost (A13) | event (gold, kills, objectives; per-role gold uses A1), derived where marked |

Read the layers as a chain: **draft → early actions → early outcomes → win.** A difference in layer 1 or 2 that
lines up with a difference in layer 3 is a possible *why*. A layer-3 factor on its own only describes *how* the gap
shows up (e.g. "they're ahead at 10 more often on blue" says nothing about the reason).

Derived factors rely on assumptions listed in every report (A1 roles, A2 camp clears, A3 first clear, A4 ganks, …).
A2 and A1 have measured accuracy (~90% and 99%); **A4 (ganks) has no way to measure how many detected ganks are real**,
so gank-based factors are scored lower (see §5).

## 4. How each factor is tested

For each factor and era:

1. **Does it happen more on one side?** Rate on blue vs red, Fisher exact test → `side p`.
2. **Does it go with winning?** Win rate when it happens vs when it doesn't (both sides pooled), Fisher exact test →
   `win p`.
3. **How much of the gap could it account for?** Re-weight one side's games to the other side's factor mix and see
   how far the win rate moves (done in both directions and averaged) → `gap share`. Only computed when every
   cell (side × factor yes/no) has at least 4 games.
4. **Is it the map, not the team?** The same side comparison on the league baseline. If the league shows the same
   skew and it covers at least half of the team's skew, the factor is labelled a **map-wide side effect**
   (example: blue side takes Rift Herald far more often for every team).
5. **Multiple testing.** Testing ~39 factors means a few will look significant by luck. Benjamini–Hochberg adjusted
   values (`q`) are reported next to every p.

A factor is listed as a **candidate explanation** only if `side p < 0.1`, `win p < 0.1`, gap share > 10%, and it is
not map-wide. Factors that differ by side but don't clearly go with winning are listed separately as "worth
watching". Factors with fewer than 8 games on either side are not tested.

## 5. Confidence scores

Each claim gets a 0–100 score from a fixed rubric, printed with its breakdown so the reader can see where the points
come from. **High ≥ 70, Medium 45–69, Low < 45.**

### Is the side gap real and team-specific? (max 100)

| Criterion | Points |
|---|---|
| Gap significance (Fisher p) | 40 if p < 0.01 · 28 if < 0.05 · 16 if < 0.1 · 0 otherwise |
| Sample size (smaller side) | 20 if n ≥ 40 · 12 if ≥ 25 · 6 if ≥ 15 |
| Team-specific vs league | 25 if the league shows no side edge (its interval contains 50%) and the team gap ≥ 10 pts, or the team gap ≥ 2× the league gap · 10 if merely larger |
| Same direction in the other era(s) | 15 if all agree · 7 if some do |

### Is a factor associated with the gap? (max 100)

| Criterion | Points |
|---|---|
| Happens more on one side (side p) | 25 if p < 0.01 · 18 if < 0.05 · 10 if < 0.1 |
| Goes with winning (win p) | 25 · 18 · 10 on the same thresholds |
| Survives multiple-testing correction (worst q) | 15 if q < 0.1 · 7 if < 0.25 |
| Team-specific (league skew vs team skew) | 15 if the league skew ≤ ¼ of the team's · 7 if ≤ ½ |
| Data source | 10 event data · 5 derived with measured accuracy (A1, A2) · 0 relies on an unmeasured assumption (A3, A4) |
| Sample in both groups (smaller of with / without) | 10 if n ≥ 20 · 5 if ≥ 10 |

The factor score measures **how strongly a factor is associated with the gap**, not whether it causes it. An outcome
factor (layer 3) can score 100 and still only describe *how* the gap shows up.

## 6. Worked example: Cloud9 Kia, 2026 (patch 16)

**The gap.** Blue 76% (26/34) vs red 50% (22/44): +26 points, Fisher p = 0.02. The rest of the league wins 52% on
blue (56/107, interval 43–62%), i.e. no meaningful map edge. 2025 leans the same way (69% vs 62%, not significant).

> **Gap confidence 80/100 (High)** — significance 28/40 · sample 12/20 (34 blue games) · team-specific 25/25 ·
> same direction in 2025 15/15.

**The chain the data supports.**

| Layer | Finding | Evidence | Confidence |
|---|---|---|---|
| 2. Early action | Blaber ganks **bot** before 8:00 more on blue | 38% of blue games vs 18% of red (league 38% / 33%); C9 wins 81% when it happens (n=21) vs 54% (n=57) | **52 (Medium)**: borderline p-values (0.07 / 0.04), q = 0.24, derived from A4 |
| 3. Outcome | **Bot lane ahead in gold at 10:00** more on blue | 65% vs 39% (league 52% / 48%); win rate 74% vs 49% | **78 (High)**: event data, clearly team-specific |
| 3. Outcome | **Team ahead in gold at 10:00** more on blue | 79% vs 45% (league 54% / 46%); win rate 79% vs 35%; ≈45% of the gap | **100 (High)**, but it describes *how*, not *why* |

**Draft.** No draft factor qualified. One is worth watching: C9's top laner counter-picks in 71% of blue games vs 39%
of red (with the 2026 rules C9 usually picks second when on blue), but the win-rate link is weak (71% vs 51%, p = 0.10).

**Ruled out as C9 traits** (the whole league shows them): blue side takes Rift Herald and most void grubs; red side
takes the first drake; in 2026 the red side usually has first pick.

**Plain-language reading.** On blue side C9 tends to play the early game through bot lane: the jungler shows up bot
more often, bot lane is ahead at 10 more often, and the team is ahead at 10 more often, which is where most of the
blue-side edge appears. That story is consistent across the data but rests on one medium-confidence derived link
(bot ganks); the outcome links are solid.

## 7. In the web app (team page, "Side gap")

`fogline web-export` runs this analysis for **every exported team** (`pipeline/fogline/web_sides.py`) over all of the
team's usable games — the same span as the team page's record — and fills `TeamScouting.sideGap`:

| Field | Meaning |
|---|---|
| `winRate` | blue / red win rate in the analysed games (event), with 95% intervals |
| `drivers` | up to 3 patterns behind the gap, draft and early actions before early outcomes |
| `drivers[].tier` | `candidate` = passes the bar in section 4; `weak` = the closest patterns that miss it (both tests p < 0.25 instead of 0.1), only listed when the gap itself is likely real; shown as "Weak signal" |
| `drivers[].points` | gap share × gap, rounded and **capped so all drivers together never exceed the gap** — overlapping patterns can't simply be added, so the split is approximate (assumption **S1**) |
| `drivers[].confidence` | candidate: the 0–100 factor score band (High → strong, Medium → moderate, Low → weak), number in `confidenceScore`; weak tier: always `weak` |
| `drivers[].frequency` | how often the pattern happens on each side, with the pattern's own provenance (event, or derived + its assumptions) |
| `drivers[].layer` | `draft`, `actions` or `outcomes`; outcome drivers say they show *how*, not *why* |
| `tendencies` | up to 6 things the team does **differently by side** (Fisher p < 0.1, not a map-wide effect every team shows), whether or not they go with winning (`linkedToWinning`), with `sideP`/`sideQ` and the league's rates — scouting information, **not** explanations of the gap |
| `gapConfidence` | the side-gap score with its breakdown (section 5); the breakdown labels are rewritten in plain words for the web (the markdown reports keep the technical ones) |
| `leagueBlueWinRate` | the league baseline (same events, games without this team) |
| `note` | plain explanation: gap could be chance, nothing tested explains it, weak-signal caveat, or outcome caveat |
| `analysed` | `false` only when a team has fewer than 8 games on a side |
| `tendencies[].clarity` | `sideP` in plain words: under 0.01 "very clear", 0.05 "clear", 0.1 "likely". The panel shows this (with a "how often luck would do this" tooltip), never p or q |
| `eras` | `{"2025": SideGap, "2026": SideGap}`: the same analysis and rules for one season at a time (league baseline from that season too). The panel switches between all games and each season; draft and jungle-action drivers often show only within a season (Cloud9 Kia 2026: bot ganks before 8:00) |

**Wording:** nothing in the web panel uses statistics terms (p, q, Fisher, skew). Notes, tooltips and assumption S1 say the same thing in plain words, e.g. "with this many games, a gap this size could easily be luck".

**Rules:** if the gap's own confidence is **Low** (it could be chance), no driver is attributed — not even weak ones —
and the note says so; tendencies are still shown. Weak-tier drivers never appear for Low gaps.

**Current export (44 teams):** drivers for 12 teams (4 candidate only, 4 candidate + weak, 4 weak only); 13 gaps that
could be chance and 3 real gaps with nothing tested explaining them show tendencies only; 10 gaps under 5 points
("no real gap", 9 with tendencies); 6 teams with too few games. Every analysable team has a filled panel.

**Why more patterns:** at first the analysis tested 27 patterns and only 7 teams had drivers. Adding the newer analyses
(jungle style, mid roams and priority, mid–jungle duo play, early vision) raised that to 8 at the full bar and 12 with
the weak tier. More patterns also means more chances for a coincidence; the Benjamini–Hochberg q-values (section 4)
and the weak label account for that.

## 8. Limits

- **Association, not cause.** Opponent strength (C9 may meet different teams on each side), patch, roster changes and
  draft quality are not controlled. A strong opponent choosing red against C9 would look like a red-side weakness.
- **Small samples.** ~35–45 games per side per era. Intervals are wide; one split can move a rate by 10+ points.
- **Baseline scope.** The league baseline is the other games of the same events, not every region.
- **Unmeasured factors.** Mid/late-game play, objective setups after 15:00, and individual matchups are not tested.
  A gap with no candidate explanation may come from there — or be noise.
- **Derived factors** inherit the assumptions in the report's "Assumptions" section; gank detection (A4) has no
  measurable precision.
- **Excluded games.** Games failing a critical integrity check (missing events, K/D/A or draft mismatch, no early-game
  coverage) are dropped from every analysis (`db.usable_game_ids`); all 142 Cloud9 Kia games pass, 6 league games are
  excluded.
