# Mid lane: roams and lane rotations

How fogline detects when a mid laner leaves lane during the laning phase, and what happens when they do.
Code: `pipeline/fogline/midlane.py` (detection), `midlane_checks.py` (validation). Every value here is
**derived** under assumption **A11** (roles: A1), except the lane context (champions, pick order, gold), which is
event data.

```bash
cd pipeline
python3.14 -m fogline.cli mid               # all mids in all usable games → mid_roams / mid_game tables + generated/mid_validation.md
python3.14 -m fogline.cli pathing-export    # adds roams to each mid's game files (web)
```

## Definition (A11)

Positions come from GRID's event snapshots (median every 2 s). Between **1:30 and 14:00**:

| Rule | Value | Why |
|---|---|---|
| **Away** from lane | > 3,000 units from the mid lane's centre line | Own raptors, wolves and buffs sit 1,100–3,000 units away: taking them isn't a roam. Scuttle and the dragon/baron pits are ~3,700–3,900; side lanes 6,000+. |
| **Back** in lane | < 2,000 units | The gap between the two thresholds stops a mid on the edge from flickering in and out |
| A **trip** | away ≥ 8 s, or reaching > 5,000 units (side area) | Ignores single stray positions (a dash, a long-range poke) |
| Gaps | up to 25 s between positions inside one trip | Longer gaps end the trip |
| Ends | back in lane, recall, or death | |
| **Lane rotation** (not a roam) | ≥ 90 s away, or ≥ 60 s in a side lane while a teammate holds mid | A mid swapping to a side lane is a team-wide shift, not a play |
| Excluded games | the "mid" spent under half of 1:30–6:00 near the mid lane | Lane swaps: the role is right but the lane isn't |

Thresholds come from the measured distribution: across mid laners, the median position is ~400 units from the mid
line, and the 90th percentile ~6,600 (a side lane).

### What's recorded per trip

| Field | Meaning | Basis |
|---|---|---|
| `kind` | `roam` or `rotation` | A11 |
| `destination` | Top lane / Bot lane / Dragon pit / Baron pit / Top or Bot river / own or enemy jungle (top or bot side) — the farthest point reached | A11 + map areas (A7) |
| `start` | `walked`, or `fast move` (> 1,500 units/s: Teleport, global ultimates) | A11 |
| `outcome` | `takedown` (team kill with the mid getting the kill or an assist), `trade` (takedown and the mid died), `team kill` (mid not involved), `objective` (team took a monster or tower near the destination), `died`, or `no kill or objective` — from 5 s before the trip to 15 s after | kills/objectives are events; the window is A11 |
| `goldDelta` | change in the mid's gold lead over the lane opponent from the start of the trip to 15 s after it ends | gold is event data |
| `laneOpponent` | what the lane opponent did: `followed to same side`, `stayed mid`, `roamed elsewhere`, `recalled`, `dead` | A11 |

## Validation

| Check | Result |
|---|---|
| **Recall on kill events:** mid takedowns 1:30–14:00 where the victim died > 4,000 units from the mid lane (GRID kill position) that fall inside a detected trip | **97%** (1,903 / 1,969). Being far from mid at a kill almost guarantees being "away", so this mostly shows trips aren't cut short or missed. It doesn't show what the mid intended. |
| **Face validity:** roams per game by champion, across all pro games (the detection never sees the champion) | Roaming champions rank highest — Taliyah 1.85, Galio 1.80, Ryze 1.74, Aurora 1.70, Ahri 1.64 — and lane-bound control mages lowest — Azir 1.04, Syndra 1.12, Orianna 1.16, Viktor 1.21 |
| **Fast-move starts** by champion | Twisted Fate highest (25% of trips, his ultimate), then Yone, Corki, Jayce |
| **Roam vs rotation split** | Roams: median 24 s, lane opponent stayed mid in 31%. Rotations: median 97 s, lane opponent followed to the same side in 70% — two different behaviours |
| **Precision** (are detected roams "real" roams?) | Not measurable from the feed |

## League baseline (all pro games, 3,388 mids who laned mid)

1.47 roams and 0.80 rotations per game; 0.24 roams before 8:00. Roams: 25% end in a takedown, 5% in a death, 50% in
neither. Destinations: bot lane 39%, top lane 33%, dragon pit 10%, baron pit 9%.

C9: **Loki** 1.49 roams / game (0.86 rotations), **APA** 1.78 (0.55 rotations) — APA roams more and rotates less than
the league average. (Ties to matchups: see "Next" below.)

## Limits

- **No wave data.** A roam on a crashed wave and one that throws a wave look the same; `goldDelta` is the only cost
  measure, and it also moves with things outside the roam.
- **Intent isn't visible.** A mid walking to a side lane for a fight that never happens is still a trip; a roam that
  turns back after 6 s isn't.
- **The 14:00 cut-off** is the end of the laning phase (plates); later movement is "map play", not roaming.
- All rates are pooled across patches unless filtered.

## Next

Tie roam behaviour to the matchup: split each mid's roam rate into **player**, **champion**, **lane opponent's
champion**, **specific pair** and **lane state** effects, each with an interval, plus the draft-order check
(does the effect appear only when the opponent picked later?). It's the same method `docs/draft-matchups.md`
applies to lane gold.
