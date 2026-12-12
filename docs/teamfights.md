# Teamfight analysis

**Status (2026-12-09): fight definition (A26), ult activations (A27) and team variables (A28–A29) agreed. v1 built for Cloud9 Kia: `fogline teamfights` (A26–A28) and the Teamfights page; fight style and team categories (A29) next.** This page is the spec the pipeline will follow. Next feature
after the five role analyzers: how a team fights, from Cloud9's point of view (a coach scouting an opponent).

## What the data has

| Data | In the feed? | Where in `fogline.sqlite` |
|---|---|---|
| Ultimate (R) casts | Yes: `player-used-ability` is sent **only for R** | `ults` (time, player, caster x/y) |
| Q / W / E, summoner spells (Flash, Teleport, …) | No | none (Teleport is inferred from movement, A20) |
| Damage events | No (no `player-damaged-player` in LoL) | per-player totals only in `checkpoints` (~every 6.5 min) |
| Kills | Yes | `kills` (killer, victim, assists, both positions, gold) |
| Positions | Sampled: about one per player every 3 s | `snapshots` |
| Objectives taken | Yes | `objectives` |

Raw `ults` rows are **not** ults used: Jayce, Nidalee and Elise R are form swaps, Corki R is ammo, and Annie, Ivern,
Viktor, Ahri, Jhin and Taliyah R include pet commands or recasts (~198 rows per game in all). They must be cleaned
into ult activations before they mean anything ([A27](#ult-activations-a27-derived), agreed).

## The definition (A26, derived)

1. **Group kills into one fight.** A kill joins the current group if it comes at most **15 s** after the group's last
   kill and lies within **3,000 units** of the group's running centre (mean victim position). Otherwise it starts a
   new group.
2. **Who was in it.** A player is *present* if they killed, died or assisted in the group, used an ult within 2,500
   units of the centre in the window, or have a snapshot within **2,500 units** of the centre from **10 s before the
   first kill to 3 s after the last**.
3. **Teamfight:** at least **3 players present from each side** and at least **2 kills**.
4. **Skirmish:** every other kill group (one kill, or fewer than 3 players on a side). Kept and labelled, not
   dropped.
5. **Start:** the earlier of the first kill and the first nearby ult activation, but no more than 10 s before the
   first kill. **End:** the last kill + 3 s.
6. **What it led to:** any objective taken within **60 s** of the end (`objectives`).
7. **Not in v1:** fights with no kills (ult exchanges from both sides with nobody dying, ~2.2 a game, ~0.5 with 4+
   different ulters). They come in v2 as their own category, after the ult cleanup.

Constants go in the analysis module (`teamfights.py`: `KILL_GAP`, `KILL_RADIUS`, `PRESENCE_RADIUS`, `PRE_WINDOW`,
`POST_WINDOW`, `MIN_PER_SIDE`, `MIN_KILLS`, `FOLLOW_UP`), with A26 in `profile.py` `ASSUMPTIONS` and `PLAIN`.

## Why these thresholds

Measured on 300 random valid games (2026-12-09):

| Max gap between kills | Kill groups with 3+ kills, per game |
|---|---|
| 10 s | 3.39 |
| 15 s | 3.56 |
| 20 s | 3.63 |
| 30 s | 3.69 |

The gap hardly matters, so 15 s it is. Who was there matters much more than how many died: with a 2,500-unit
presence radius,

| | 3+ present each side | fewer than 3 on a side |
|---|---|---|
| 2+ kills | **5.28 / game** | 0.60 |
| 1 kill | 3.42 | 4.67 |

So the definition gives ~5.3 teamfights a game, against 3.6 for a "3+ kills" rule that misses a 2-for-0 with four a
side. The radius is not sensitive (1,500 → 5.09, 3,500 → 5.39). 3v3 rather than 4v4 keeps objective fights where
someone is side-laning; one-kill groups are often a pick before a fight that never happened, so they stay skirmishes.

## Ult activations (A27, derived)

**Agreed 2026-12-09.** Turns raw `ults` rows into `ult_casts`: one row per use of an ult. Measured on all 1,737
games. The target shape is an ordinary single-cast ult: the 74 champions without recasts average **~6.5 activations
per player-game**, with the 5th-percentile gap between activations at ~90 s.

1. **Duplicates.** GRID often sends an R cast twice, same second and same position (Leona 269 of 2,217 rows; Vi, Xin
   Zhao, Skarner similar). Casts by the same player ≤ 1 s apart are one cast. Applies to every champion.
2. **Not an ult (dropped):** Jayce, Nidalee, Elise. Their R is a form swap (130–320 rows a game, no plateau at any
   window).
3. **Low-cooldown R (`kind = 'spam'`):** Corki (missile ammo), Anivia (toggle, waveclear), Karma (Mantra, ~34 a game),
   LeBlanc (Mimic, ~26), Sylas (hijack and stolen-ult casts are both his R and can't be told apart). Kept in
   `ult_casts`, never counted as the first ult, an engage or an ult held.
4. **Recasts and pet commands merge into one activation.** A cast within W seconds of the previous cast (chained from
   the last cast) belongs to the same activation; the number of casts is kept. W is where activations per game stop
   falling and the gap between activations jumps to ordinary-ult levels:

   | W | Champions | Activations per player-game |
   |---|---|---|
   | 5 s | Viktor, Aurora, Lucian, Jhin, Jarvan IV, Draven, Ornn, Nocturne | 5.3–9.2 |
   | 10 s | Gwen, Wukong, Akali, Twisted Fate, Zed, Taliyah, Naafiri | 6.6–8.1 |
   | 20 s | Ahri, Viego, Pyke (kill resets merge; recast count kept) | 4.9–8.4 |
   | 45 s | Annie, Ivern (first cast is the ult, later casts are Tibbers / Daisy commands) | 8.3 / 9.7 |

   Annie and Ivern are the weakest fit: commands run as long as the pet lives, so there's no clean plateau.
5. **Ults cast away from the fight (extends A26).** Normally ~5% of the ults in a fight are cast more than 2,500 units
   from its centre (caster position at cast). Two lists link an ult to a fight at any distance inside the fight
   window:
   - **Travel ults** (the caster arrives at the fight, so the caster **counts as present**): Twisted Fate (63% cast
     > 2,500 units out), Pantheon (61%), Shen (46%), Taliyah (45%), Ryze, Galio, Nocturne, Sion.
   - **Long-range ults** (the caster does **not** count as present): Xerath, Caitlyn, Ziggs, Ashe, Senna, Ezreal,
     Jinx, Gangplank, Jhin.
6. **New champions.** Anything not listed gets rule 1 only. A check in `checks` flags any champion with > 12
   activations per player-game or a 5th-percentile activation gap < 30 s, so a new recast mechanic gets noticed
   instead of inflating counts.

Rules live in `teamfights.py` as one table (`ULT_RULES`: champion → `drop` / `spam` / merge window / `travel` /
`long_range`), with A27 in `profile.py` `ASSUMPTIONS` and `PLAIN`.

**Limits:** Cho'Gath (~12 a game) likely includes R on monsters for stacks; the feed doesn't say what an ult hit, so
it stays an ordinary ult. Windows were measured, not taken from patch notes; a recast change in a patch can shift
them (the rule 6 check should catch it). Nothing here says whether an ult was off cooldown, so "ult held" stays an
inference (v2).

## Is one team the better teamfighter? (requirements, 2026-12-09)

The user's three variables. Every team is categorised on each one, against the league, with the usual rules
(k/n, 95% interval, n ≥ 8, "clear" only when the interval excludes the league):

1. **Aligned champion synergy & roles**
2. **Smart positioning & target selection**, including **fight style**: front-to-back, dive, poke, pick, etc.
3. **Numbers, vision and cooldowns**

### Measurement (A28–A29, derived; agreed 2026-12-09)

| Variable | Signals we can measure | Source |
|---|---|---|
| 1. Synergy & roles | Comp make-up from champion fight roles (frontline, engage, dive, poke, peel, backline carry; A29); ult coordination: share of fights where 2+ of the team's ults land within 3 s; which roles are present vs missing (side laner absent); does the carry survive the fight | `draft`, `participants.role`, `ult_casts`, `fights` |
| 2. Positioning & targeting | **Targeting:** role of the first enemy killed (carry vs frontline) and kill order; **positioning:** team spread and frontline–backline gap in the 10 s before the first kill, how far the first ult went into the enemy (dive depth), who died first on each side, arrival spread (do they arrive together); **fight style** per team per fight (below) | `kills`, `snapshots`, `ult_casts` |
| 3. Numbers, vision, cooldowns | **Numbers:** present per side at the start and by the end (A26); **cooldowns:** ults likely up at fight start (level ≥ 6 is an event; up = time since last activation ≥ the champion's measured cooldown, A28); **vision:** Control Wards placed near the fight zone in the 3 min before (A6), Oracle Lens holders, latest vision-score checkpoint; **gold:** net-worth gap at start | `levels`, `ult_casts`, `items`, `checkpoints`, `snapshots` |

**Fight style (A29).** Two readings, shown side by side:
- **Draft-expected style:** from the team's champion fight roles (e.g. 2+ engage/dive champions = dive; 2+ poke =
  poke; frontline + 2 backline carries = front-to-back; else mixed). Champion fight roles are **measured**, not
  hand-picked: per champion, how often its ult opens a fight, its usual distance to the enemy at the first kill, and
  long-range / travel ults (A27); Data Dragon classes only as a fallback for rarely played champions.
- **Observed style in that fight:** dive = first ult or first kill lands on the enemy backline from the team's
  frontline side; front-to-back = enemy frontline dies first and the team's backline stays behind its frontline;
  poke = long-range ults before the first kill and the fight opens from range; pick = first kill well before the rest
  and outnumbering after.

**Per-fight advantage (A28).** Before the fight: numbers, ults likely up, vision near the fight, gold, each shown as
its own bar per team (no single blended score until we've checked which inputs actually predict the result). After:
who won (kills and objective that followed). "Better position" = ahead on more inputs at the start; the page shows
which ones.

**What they were fighting for:** the objective alive or spawning within 90 s and near the fight (`npc_spawns`,
`objectives`), else the nearest tower or the map zone; plus what was actually taken within 60 s of the end.

**Team categories:** per variable a label (clearly above / about / clearly below the league), with the fights it's
built from. The headline question, "better teamfighter", is fight win rate **when numbers are even at the start**,
then broken down by the three variables to say why.

### Final implementation must include

- **Caveat on what's tracked**, on the page: no damage or healing totals per fight, no Q/W/E or summoner spells
  (Flash, Teleport), no HP during fights, no stealth ward placements, cooldowns estimated, positions every ~3 s.
- **Map of teamfights for the selected team:** where their fights happen (colour by won / lost, filter by kind, game
  phase and objective).
- **Select a fight** to see: the champions in it (present, ult used, ult likely up, died), who had the advantage on
  vision, ult cooldowns and numbers, and each team's fight style in that fight (draft-expected and observed).
- **Per-fight summary:** what they were fighting for, which team had the better position on our variables and when
  (game time), and how it ended.

## How far to trust it

- Positions are sampled ~every 3 s, so a flank or a late arrival can be missed; that's why killers, victims,
  assisters and nearby ulters always count as present.
- No Flash, Teleport or Q/W/E: "who started it" can only mean the first ult.
- No damage events, so a fight is only seen if someone dies (until v2).
- Derived, not verified: say so wherever fight numbers appear.

## Built (v1, 2026-12-09)

- `pipeline/fogline/teamfights.py` (`fogline teamfights`, in `fogline all` after `support-matchups`): `ult_casts`
  (A27, `ULT_RULES` as `DROP` / `SPAM` / `MERGE` / `TRAVEL` / `LONG_RANGE`), `fights`, `fight_players`, `fight_ults`
  (A26) with the A28 inputs. Ult cooldowns = 10th percentile of a champion's gaps between uses, league-wide.
  Unit tests: `pipeline/tests/test_teamfights.py`.
- Checks (`checks` table, `teamfight_kills`, not critical): fight kills match the kill events and GRID's box score in
  all 1,728 usable games. Rule 6 flags no champion beyond the two known ones (`KNOWN_HIGH`: Ezreal, a short poke
  cooldown, ~16 uses a game; Cho'Gath, likely Feast on monsters).
- Result: 9,155 teamfights (5.31 a game) and 15,142 skirmishes. Having more players present goes with winning
  (blue with more players: 829 won, 240 lost); ults likely up is a weak edge on its own (45.7% vs 39.5%).
- Web: `web_teamfights.py` (`TEAMS = ["Cloud9 Kia"]`) and the Teamfights page (`/teams/:teamId/teamfights`, linked
  from the team page's Teamfights section). Redesigned findings-first the same day (the first version showed all 715
  fights as dots and rows): this season by default; headline + up to three findings (objective groups clearly
  better / worse than the league); Fights by objective with a map of the picked group only; Game by game timeline
  strip; trimmed fight detail (summary, advantage, champions).
- Replay (same day): each fight plays back from 30 s before to 20 s after (`web_teamfights.REPLAY_BEFORE` /
  `REPLAY_AFTER`), with positions interpolated between ~3 s samples (never across a recall / Teleport jump), a gold
  ring + "R" badge while the ult is likely up (level 6 reached and no use within the estimated cooldown, A28), a gold
  burst for 2 s after a cast, and dead champions dimmed with a cross until they're seen alive again (death times are
  events). The play-by-play lists every ult used in the window, including ones just before or after the fight.
- Teleports in the replay: `toplane.teleports` (A20) run for every player and all game long, minus jumps within 8 s
  of the player's own travel ult (`TRAVEL_ULT_MATCH`), landing within the replay window. The feed only shows the
  jump (last position before, first after; usually 1–3 s apart), so the ~4 s channel animation before landing is
  assumed timing, not an event. C9: 911 Teleports across 618 of 1,909 fights and skirmishes.
- Not yet: fight style and champion fight roles (A29), per-variable team categories, other teams' exports,
  kill-less ult exchanges.

## Plan

**v1, pipeline** (built)
1. Ult activations (A27): drop form swaps and ammo ults, merge recasts within each champion's recast window, from a
   small per-champion rules table.
2. `fights` table: start, end, centre, map zone, kind (teamfight / skirmish), players present per side, kills each
   way, winner, gold swing, objective that followed.
3. `fight_ults`: which ults were used and in what order, the first ulter, seconds before the first kill; ults held
   (present, no activation; inferred, cooldowns unknown).
4. Integrity checks in `checks`: every kill in exactly one group, kill totals match GRID's final box score.

**v2, per-opponent pages** (see [Is one team the better teamfighter?](#is-one-team-the-better-teamfighter-requirements-2026-12-09) and its must-haves)
- When and where they fight (phase, objective setups, map).
- How they start fights: first ulter, typical engage ult.
- Ult timing before objectives; fights taken with key ults down.
- Results by numbers (even / ahead / behind) and fight-to-objective conversion.
- Who's missing from fights, and whether it costs them.
- Kill-less ult exchanges as their own category.

### What decides them (2026-12-10)

The map beside the objective table was replaced (it mostly showed that Dragon fights happen at Dragon). For the
picked objective, or every teamfight, the page now shows the team's win rate split by how the fight started, next
to the average team's rate for the same objective and split (`web_teamfights._split_keys`, exported as
`stats.leagueSplits`; every teamfight counted once per side):

| Split | Buckets | Source |
|---|---|---|
| Players at the start | more / even / fewer (`edge.numbers`) | derived (A26) |
| Side | blue / red (the team's side that game) | event |
| Gold at the start | 1,000+ ahead / within 1,000 / 1,000+ behind (`edge.gold`) | derived (A28) |
| First ult in the fight | team / opponent (`first_ult_side`) | derived (A27) |
| Objective within 60 s | after a win the team took one; after a loss the opponent did | event objectives, derived fights |

Tags use the table's rule (Wilson 95% vs the average team; "Not clear yet" for a 10+ point gap that isn't settled;
under 8 fights "Few fights"); a takeaway line names the two biggest clear gaps. The fight list and the map (now
optional) sit under it. Results are worded won / lost / drawn (a draw = equal kills), not "trades".

### Baseline and map state (2026-12-10)

- **Average team** = the scouted team's own league by default (`web_teamfights._baselines`): each side of each
  teamfight counts in its team's home league (the league of most of its games; LCS and LTA North are one league,
  cross-conference events count for each side's home league), for the same season as the games in view (or all
  seasons). "All leagues" uses every teamfight. Exported as `baseline.own / baseline.all`, keyed by season.
- **Replay map state**: monster spawns from `npc_spawns` and kills from `objectives` (events) give each pit's
  monster up / countdown to its next spawn (`_monsters`; the three Void Grubs count as one camp). Towers and
  inhibitors use fixed map positions (`STRUCTURES`; the feed's position is the killer's), down from their destruction
  (event); inhibitors are drawn back up 5 minutes later (game rule, not an event).

### Every team (2026-12-10)

- `web-export` now writes the Teamfights page for all 44 teams. Each game's fight details are stored once
  (`data/teamfights/<gameId>.json`, blue side's view) and flipped in the browser for the red-side team; ~300 MB for
  1,728 games plus ~41 MB of per-team summaries.
- First cross-team read (latest season, even numbers vs own league, 95% interval): clearly better: Gen.G (57% vs 43%),
  T1, Dplus KIA (LCK 2025); LYON (55% vs 42%), Cloud9 Kia (LCS 2026); G2 (55%), Karmine Corp (LEC 2026). Clearly
  worse: BNK FearX, DRX, Nongshim, DN Freecs; Dignitas, Shopify Rebellion, Cupid; GIANTX, Shifters, SK Gaming,
  Team Heretics; Rogue (2025); Fluxo W7M.

