# fogline

Macro scouting for League of Legends, built on GRID event data for the Sky's The Limit 2026 (Cloud9 x JetBrains) hackathon.

fogline reads a team's past games and surfaces what they do in the fog of war, and when:

- **Jungle pathing:** start side, clear order and first move in the first 5–10 minutes.
- **Vision:** where and when wards go down, and what they set up (for example, support wards the bot-side jungle ~2 min before dragon spawns, or ahead of a gank).
- **Picks:** champion pools and pick/ban tendencies.
- **Win conditions:** what a team's wins have in common.

The goal is not just the pattern but the reason behind it, so a coach can plan around it. It's built from Cloud9's point of view: a C9 coach scouting an opponent for game prep.

### Why "fogline"

**Fog** is the fog of war, the part of the map you can't see, where jungle paths, ward placements and objective setups happen. **Line** is a timeline: fogline doesn't just show where a team goes in the fog, it shows when (first clear done by 3:12, wards down ~1:30 before dragon, first gank at 3:31). Together: reading the opponent's plan inside the fog, laid out over time.

**Logo:** `brand/fogline-logo-3x2.svg` (font embedded) and `brand/fogline-logo-3x2.png` (1200×800): a path through Summoner's Rift leaves the map and becomes a timeline, the two halves of the name. To re-render the PNG after editing the SVG: `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --window-size=1200,800 --screenshot="$PWD/brand/fogline-logo-3x2.png" "file://$PWD/brand/fogline-logo-3x2.svg"`. The browser-tab icon is separate (`web/public/favicon.svg`).

## Getting started on a new machine

None of the analysis is committed (the GRID data license forbids it), so a fresh clone builds it locally once.
Until you do, the web app runs on made-up **sample data**.

**1. Prerequisites**

- **Python 3.14** (the pipeline uses the built-in `compression.zstd`; nothing to `pip install`). Check with
  `python3.14 --version`. On macOS: `brew install python@3.14`.
- **Node 24** (`.nvmrc`; 20.19+ works): `nvm install && nvm use`.
- **~6 GB free disk:** GRID data ~2.6 GB, `generated/fogline.sqlite` ~2 GB, web exports ~750 MB.

**2. Get the GRID data** next to this repo (never inside it, never commit it — [Data rules](#data-rules)):

```bash
cd ..   # the folder that contains fogline/
git clone --filter=blob:none --sparse https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git
cd stl-hackathon-2026-grid-starter && git sparse-checkout set lol meta && cd ../fogline
```

fogline only needs `lol/` and `meta/`. Put it elsewhere if you like and set `STL_DATA_DIR` in step 3.

**3. Configure and check**

```bash
cp .env.example .env                                  # STL_DATA_DIR defaults to ../stl-hackathon-2026-grid-starter
cd pipeline && python3.14 -m fogline.cli check        # → "data dir: … (found)"
```

**4. Build the analysis** (first time: `--extract` is required; ~20 min on an 8-core Mac: ~3 min extract + ~20 min for
the 23 stages, of which ~6 min is the per-game maps for all 44 teams; one status line per stage):

```bash
python3.14 -m fogline.cli all --extract
```

It reads every GRID feed into `generated/fogline.sqlite`, runs the integrity checks and every analysis, and writes
the web app's data to `web/public/data/`. Full output goes to `generated/build.log`; it stops at the first failed
stage. Later runs without `--extract` reuse the database (only needed again if the data or `EXTRACTOR_VERSION`
changes; the bot lane analysis needed version 6, which adds level-ups, GRID's mid-game stat checkpoints and turret
plates).

**5. Images (optional, needs internet)**

```bash
python3.14 -m fogline.cli player-photos   # finds player photo URLs on Leaguepedia
python3.14 -m fogline.cli team-logos      # logo URLs for teams the shared list misses
python3.14 -m fogline.cli web-export      # re-export so the app picks them up
```

Team logos also come from the sibling **draft-vs** repo (`../draft-vs/team-logos/SOURCES.tsv`); without it, set
`TEAM_LOGOS_DIR` or expect missing logos. Images are never copied: the app loads them from Leaguepedia and Riot's
Data Dragon, and falls back to initials.

**6. Run the app**

```bash
cd .. && npm install && npm run dev                  # http://localhost:5174
```

**Check it worked:** the header shows **"GRID data"** (not "Sample data"), teams appear grouped by region, and every
stage in step 4 printed `ok`.

**Optional: solo queue.** Not needed to run the app. Crawling needs a Riot API key (`RIOT_API_KEY` in `.env`); see
[Data sources](#data-sources-pro-games--solo-queue) and [docs/draft-matchups.md](docs/draft-matchups.md).

**Tests:** `cd pipeline && python3.14 -m unittest discover -s tests` (fake APIs only).

**If something goes wrong**

| Symptom | Fix |
|---|---|
| `check` says `MISSING` | The data repo isn't at `STL_DATA_DIR`; fix the path in `.env`. |
| `ModuleNotFoundError: compression` | You ran an older Python; use `python3.14`. |
| `all` says the database is empty | Run `all --extract` (first build). |
| A stage prints `FAIL` | Read the end of `generated/build.log`; fix, then rerun `all` (stages are safe to rerun). |
| App header says "Sample data" | `web/public/data/teams.json` is missing: finish step 4, or set `VITE_DATA_SOURCE=json` in `.env`. |
| No team logos | draft-vs isn't next to fogline: set `TEAM_LOGOS_DIR` or run `team-logos` (step 5). |

## Data sources: pro games + solo queue

fogline combines two kinds of data, because each answers a question the other can't:

| | **GRID pro data** (main source) | **Riot API solo queue** (supporting source) |
|---|---|---|
| What it is | Event feeds of ~1,740 pro games (LCK, LEC, LTA, LCS, 2025–2026) | Ranked solo queue games, Diamond II+ / Master+, with per-minute timelines |
| Tells us | **What a team does**: jungle pathing, ganks, vision, drafts, side tendencies, win conditions | **How champions perform in lane right now**: gold at 10:00 by champion and matchup on the current patch |
| Why we need it | Scouting a specific team only works with that team's games | Pro data is too small to measure champion matchups: each pair repeats ~5–100 times over ~30 patches, and no specific counter or duo synergy was measurable from it |
| Limits | Small samples per team; positions sampled per event | Not pro play (no draft order, different coordination); laning phase only |

Together they support recommendations like *"Team A's top laner tends to pick X; on this patch X loses lane to Y, so consider Y"*: the first half comes from GRID, the second from solo queue.

How far solo queue can be trusted for pro drafting is measured, not assumed: fogline correlates each champion's lane strength in solo queue with pro play, per role. In the first 1,500-match pilot it carries over clearly for **top** (r = 0.74) and **support** (r = 0.79), not yet for jungle or mid. Champion lane strength is usable now; **specific counters and duo synergy need a larger crawl** (~10–20k matches of one patch) before they're reliable. Solo queue entries with too few games to be reliable are left out of the published data entirely, and every number shows its game count. Details: [docs/draft-matchups.md](docs/draft-matchups.md).

The two sources are kept apart: solo queue is always its own section, never mixed into pro numbers, and solo queue data is published on its own (to `https://c9-hackathon-fogline.web.app/soloq/`). Raw GRID data never leaves the machine; only fogline's analysed output (the web export) is hosted, with the app.

## The web app

`npm run dev` → http://localhost:5174. Details and where to change the UI: [web/README.md](web/README.md).

- **Team picker:** each team is a card topped by its banner (official logo on its brand colour), with a sticky bar to filter by region or search. Teams are grouped by region (LTA / LCS, LCK, LEC). In regions the data covers for the latest season, teams split into "Active in <year>" (they have games that season; a note says the data runs through its last game date, so a team could have disbanded or changed since) and "Not active in <year>+" (no games that season). LCK has no 2026 games yet, so it gets a note instead of a split. Every team card, and the scout page header, shows when its last analysed game started (UTC).
- **Scout a team:** a header in the team's brand colour with its logo, record and blue/red win rates (once it scrolls away, a slim bar with the breadcrumb and those numbers stays pinned to the top), then a "Fog Read" banner (one line the win-rate tiles don't already say, with a button that opens the side-gap explanation: the strongest reason behind the side gap and how much winning swings on it; else a big season-to-season change in the gap (grew, closed or flipped, only when that season's gap confidence is Medium or High); else whether the gap is the team's own or the league's; else the plain side win rates); the roster comes first as photo cards on the team colour, then the record by year, overall or by side; the side gap and (where analysed) the patterns behind it; the roster: the five starters from the team's latest game, then everyone else who played for the team (marked "Not starting", with games for the team and their last game), all with player photos, roles, main champs (most played) and best champs (highest win rate among champions with 3+ games; a player with no champion at 3+ games falls back to win rate pulled toward 50% by 5 imaginary games, with an ⓘ on picks that pull moved a lot, such as 1–0).
- **Fog Read pages (every role):** a broadcast header with the player's most-played champion's splash art, his photo on the team colour, the breadcrumb, a highlight summary (three headline cards on the right: the read's key numbers vs the league, the first in the team colour and the second in orange, each tagged event or derived; and a **Fog Read** strip under the header with the page's one-line takeaway and its clearest finding, marked *Clear*; both always cover all games, so the first thing a reader sees doesn't change when the side filter below it does), a role-icon switcher to jump to a teammate, tabs for his other Fog Reads and an Overview button that opens his player sheet. When the header scrolls away, the side filter bar stays pinned with the team colour, logo and "Player · Read".
- **Player panel:** a wide side panel with games, win rate and champion count, then the champion pool (an **All games / Blue side / Red side** toggle shows games, record and win rate on one side only, so you can see which champions he plays more on each side; scrolls inside its own box with the header pinned, so a long pool doesn't stretch the panel; a fade and a "More below" chip show when there's more to scroll) beside **Fog Reads**, the lane-specific macro analysis (what the player does in the fog of war, and when); one column on narrow screens. Below them, **At a glance** summarises Fog Reads: one card per read with its key finding and how to play against it. Reads that aren't analysed yet show a placeholder; the jungle first-clear card shows its sample finding, labelled Sample. Junglers link to the first-clear and objective setup pages. Fog Reads share one mark, a fog-cloud icon in their own colour: on the panel's heading, as a "Fog Read" tag on each detail page, and in a **Fog Reads** switcher under every detail page's header that lists that player's analysed reads (any role) and keeps the side filter when you switch.
- **Mid roams** (real GRID analysis, every rostered mid): headline cards = roams a game, worth it, first roam; how often he roams vs the league (per game, with 95% intervals; before 8:00; lane rotations kept separate), first roam time, where he goes, how roams end, what his lane opponent does meanwhile, and *why* he roams this much: a plain-language takeaway (e.g. "roams about as much as an average mid; on Azir, Orianna or Yone expect him to stay in lane") above bars for the player's own habit, his champions and lane state, each vs an average mid, with "no clear effect" where the data can't tell (from the mid analyzer's model). **Where and when he roams** (war-room layout): one panel with the map on the left (time window: All times, 1:30–6:00, 6:00–10:00, 10:00–14:00; colour points by worth it / outcome; a "Showing …" line with Clear; outcome chips to hide or show outcomes; each point is a roam's farthest spot, hover for its time and game, click to open that game) and the reading on the right: roams and worth-it share for the window vs an average mid, then **What this means**, conclusions generated from the data, each tagged *Clear* (the league's rate is outside his 95% range) or *Small sample* (under 8 roams: a lead to check, never the headline), led by a one-line coach takeaway. It sits right under "How often he roams" and replaces the separate "Where he goes" / "How it ends" bars: the reading also shows the median gold lead per roam vs the average mid, and each outcome chip's tooltip gives the average mid's share. Underneath, a card for each destination he roamed to in that window, busiest first, in rows of three. Each card has its icon (Riot's position icons for top lane, bot lane and jungle, the dragon and Baron minimap icons from Community Dragon, a wave for the river), his share of roams (▲▼ when clearly above / below the league), % worth it with a bar and the average mid's rate, and for All times the share an average mid sends there; orange when clearly more often worth it than the average mid (at least 5 roams). The cards are buttons ("Pick a card to show only those roams on the map", a "Show on map" pill on each): picking one filters the map, scrolls it into view, rings the card in orange with "On the map", dims the others and shows an "Only roams to …" chip above the map (click it or the card again to clear). Then a game-by-game view (latest first) with his 1:30–14:00 path, each roam drawn on top, and the game's "observed vs expected" verdict. Per-game maps come from `pathing-export --all-teams` (every team; part of `fogline all`). Method: [docs/mid-analyzer.md](docs/mid-analyzer.md).
- **Mid Control Ward placements** (every rostered mid; replaces the old "River vision" read): opens with a notice that placements are **derived**, because GRID records Control Ward purchases but no ward placements, and no stealth wards, trinkets or sweepers. A placement = a Control Ward leaving his inventory away from the fountain, counted where he stood (A6). Shows wards bought and placed per game and first buy / first placement vs the league, a map of every placement scrubbed through game time (0:00 → now or the last 5 minutes, points or heatmap, Play; a placements-per-5-minutes strip above the slider shows when they go down) next to where they go by zone, and a per-game "Before he placed it" view: pick a game and a ward, then scrub or replay his movement in the minute before it.
- **Jungle objective setup** (every rostered jungler): a **Contest or trade?** call at the top (should you contest objectives against this team or trade across the map, from the two objective habits that repeat game to game: how many more players they have at the pit when it dies, compared within wins and within losses, and their Control Wards there; A25; its three tiles say it in words, e.g. "1.0 more players than the enemy, when it died" next to other teams' value and whether it clearly differs, with the 95% range on hover), then for every drake that spawns before 20:00, the first void grubs and the Rift Herald, then on their own the late objectives (drakes from 20:00, every Baron, and Atakhan in 2025 games; it was removed in 2026) (and, shown on their own, the first scuttle crabs: which one he goes to, top or bot, and whether he gets there first), whether he's at the pit when it spawns, when he typically arrives, whether he beats the enemy jungler there, how many teammates are near at spawn, Control Wards near the pit (inferred, A6), who takes it and who lands the last hit, each vs the league; a by-objective table, a check of how often his team takes it when he's first vs second, and a map of where he is at every spawn (coloured by who took it; click one for all ten players' positions at that moment). Spawns, takes and last hits are events; arrivals and positions are derived (A14). Method: docs/jungle-analyzer.md pattern 3.
- **Top lane reads** (every rostered top laner; three pages linked to each other, each with an At a glance finding, **What this means** (Clear / Small sample tags), the side filter and a game-by-game table). **Lane matchup**: gold and levels vs his lane opponent at 3:00, 6:00 and 10:00, exact CS, XP and damage at GRID's ~6:30 checkpoint, solo kills and deaths and deaths with the enemy jungler before 14:00, ganks top by each jungler (A4), plates, who loses the top outer tower first, time in the forward half of the lane (A19), **Which enemy top laners give him a hard lane?** (per enemy champion with 8+ games, clearly harder or easier for him than for other top laners, then one table with his picks; click a row to split by pick) and **Is it him or his champions?** for gold at 10:00, CS at ~6:30, lane position and map Teleports. **Teleport use** (counts are before 25:00, and the headline cards say so): GRID doesn't record summoner spells, so Teleports are read from movement (A20, ~5% may be something else): per game, before 14:00, onto the map, first Teleport time, back to lane from base; **Where his Teleports land, and where they work**: one table of each area (bot lane, Drake, mid lane, Baron / grubs, river, each jungle) with his share of map Teleports and how often a Teleport there is worth it (a takedown, trade or objective within 30 s; events), each next to every top laner's rate for the same area, under a one-line takeaway (objective fights vs lanes, and any area where he clearly differs); **Teleports for drakes** (share of drakes taken before 25:00 he Teleported in for in the 90 s before, and how often his team got the drake with his Teleport vs without it); **Game by game** (collapsed until opened) with the map beside it: pick a game to see its Teleports numbered on the map (dashed line from where each started), or one Teleport to highlight it; "Show every landing" switches the map to all of them. **Side-lane time** (14:00–25:00): alone in a side lane, grouped with two or more teammates, in the enemy half, top vs bot lane (A21), with the check that being alone in a side lane doesn't go with more towers near him. Method: [docs/top-analyzer.md](docs/top-analyzer.md).
- **Support reads** (every rostered support; three pages linked to each other, each with an At a glance finding, **What this means** (Clear / Small sample tags), the side filter and a game-by-game table; laned games only, lane swaps left out). **Roams**: trips out of bot lane 1:30–14:00 read from positions (A22; league-wide 98% of his takedowns far from bot lane fall in a detected trip): per game, before 8:00, trips to drake / bot river counted apart, first roam, with the jungler, bot laner left alone, where to, what follows within 15 s (takedown, trade, objective, his death; events), and the same **Where and when he roams** map as the mid roams page: time-window tabs, colour by "Worth it?" or outcome, outcome chips to show or hide, drake / bot river trips on demand, the reading next to the map (roams, % worth it vs an average support, What this means), and a card per destination (mid lane, top lane, Baron / top river, jungle) with its "worth it" rate; pick a card to show only those roams. **Vision control**: Control Wards bought (event) and placed (A6) before 14:00, in the enemy half and the river, near the drake pit in the 2 minutes before drakes 1 and 2 (his and the enemy support's), starting with Oracle Lens, vision score vs the enemy support at GRID's ~6:30 and ~13:00 checkpoints, and a map of every Control Ward placement over the whole game (scrub or play through game time; share per map area vs the league). **Early fights**: kill participation, takedowns, deaths and deaths caught alone (A23) before 14:00, who draws first blood, **Which enemy supports change his game?** (per enemy champion with 8+ games, clearly better or worse for him than for other supports on roam payoff, Control Wards placed, kill participation or deaths, then one table with his picks; click a row to split by pick), then **Is it him or his champions?** for roams, Control Wards placed, kill participation, deaths, roams that were worth it and vision score vs the enemy support at ~13:00 (the same shrinkage model as the jungle and mid pages: his own effect after his champions, the enemy support and side are taken out, and his main champions' effect for any support). Stealth ward placements aren't in the feed and aren't shown. Method: [docs/support-analyzer.md](docs/support-analyzer.md).
- **Bot lane reads** (every rostered bot laner; three pages, with links between them and an At a glance finding each; every page opens with **What this means** (Clear / Small sample tags), has the side filter and ends with a game-by-game table). **Lane Matchup**: level-2 race, gold and levels at 3:00 and 6:00, CS lead at 3:00 estimated from gold (A16, shown only as ahead / even / behind), exact CS, XP, damage and vision at GRID's ~6:30 checkpoint, early kills, plates, time in the forward half of the lane (A15), **Which enemy bot laners give him a hard lane?**: for each enemy champion with 8+ games, whether it's clearly harder (or easier) for him than for other bot laners against it (level 2, gold at 6:00, CS at ~6:30), then one table with his picks into each enemy champion (click a row to split by his pick; under 8 games behind a toggle), **Is it him or his champions?** for level-2 races won, gold at 6:00, CS at ~6:30 and time forward in lane (the same shrinkage model as the jungle, mid and support pages), and, league-wide, what winning the level-2 race goes with. **First back timing**: when he and his support first shop, together or not, vs the lane opponent, and what they buy (A17). **Dragon-side setups**: the bot duo before the first two drakes, who gets to the pit first, whether they're there for the take, who takes it, and how far he is from the pit 60 s before (A18). Push/freeze and Flash aren't in the data and aren't shown. Method: [docs/bot-analyzer.md](docs/bot-analyzer.md).
- **Teamfights** (every team; a Teamfights section on the team page opens `/teams/:teamId/teamfights`): every kill group in every game, split into teamfights (2+ kills, 3+ players a side) and skirmishes (A26), with ults turned into ult uses (A27). Built findings-first for game prep: a **Games** switch (this season by default, last 10 games, all games) and a **Compare with** switch: the average team is the scouted team's own league by default (each team's home league; LCS and LTA North count as one; the same season as the games, or every season under "All games"), or every league (LCK, LEC, LCS / LTA); the headline (win rate at even numbers vs the average team) with up to three findings, objective fights where the team is clearly better or worse than the average team (e.g. "Win Dragon fights: 60% won vs 42% for the average team", with "53 won, 27 lost, 9 drawn"; a draw = equal kills; click one to see those fights); a collapsed "What the data can't see" note; **Fights by objective** (rows work like radio buttons, with an "All teamfights" row first; Dragon, Elder Dragon, Baron, Atakhan, Herald / Grubs, Towers & base, Scuttle, No objective: fights, the team's win %, the average team's win % for the same objective, and a plain verdict: Better / Worse than average when the 95% interval excludes the average, Not clear yet for a gap of 10+ points that isn't settled, About average, or Too few to tell under 8 fights; won / lost / drawn on hover); beside it **what decides them** for the picked objective (or every teamfight): a takeaway line naming the splits that stand out, then the team's win rate vs the average team's by players at the start (more / even / fewer), side (blue / red), gold (1,000+ ahead / within 1,000 / behind) and who ulted first, plus how often a won fight led to an objective within 60 s and a lost one gave one up, each tagged Better / Worse / Not clear yet; **the fights** behind it (latest first, all / blue side / red side, click to open); and the map of those fights behind "Show where these fights happen"; **Game by game** (pick a game, latest first: its fights in order on a timeline strip, skirmishes on request); and **The fight** (titled with both teams, e.g. "The fight: Cloud9 Kia vs LYON"): a scoreboard first (what they were fighting for, highlighted, and who took it; who won the fight, said together with the objective, e.g. "LYON won the fight, but Cloud9 Kia took Baron"; each team's kills and players in its replay colour; which side the scouted team played), then a one-line summary (when, what for, who had the better position and why, result, what was taken after), who had the advantage at the start (players, ults likely up, Control Wards nearby, gold; Oracle Lens and vision score in small print; A28) next to both teams' champions, each side tagged with its team's name in its colour (the scouted team's brand colour, the opponent red), written for an analyst scouting any team (in the fight or not, ult used / likely up / down, died, takedowns), and a **replay** you can play or scrub from 30 s before the fight to 20 s after: every champion's icon moving on a map zoomed to the fight (zoom further with + / −, a pinch or Ctrl/⌘ + scroll, drag to move, Fit to reset; icons keep their size so a crowded fight spreads out) (team colour vs red, an 8 s trail; positions sampled every ~3 s and drawn in between), a gold ring and "R" badge while the ult is likely up (A28, estimated), a gold burst when an ult is cast, Teleports (A20, from movement: a purple swirl while channelling, a dashed line to a pulsing landing ring, a burst on landing; travel ults are left out), and a dimmed icon with a cross from the moment a champion dies until they're seen alive again; beside it a live **At mm:ss** box (each pit's monster up since when, or a countdown to its next spawn; towers and inhibitors standing per team) and a play-by-play of every ult, Teleport, death, monster spawn and objective taken in the window; the map also shows every tower (square) and inhibitor (diamond) in its team's colour, dashed when down (inhibitors come back after 5 minutes), and each pit's monster ("Baron up" in gold, or "Elder Dragon 1:23" until it spawns; spawns are events, structure positions are the fixed map positions) (objectives highlighted in the taking team's colour and flagged on the map and scrub bar; the replay runs on until the objective the fight led to is taken) (click a line to jump there), with markers on the scrub bar. Fight style per team (A29) comes next. Method: [docs/teamfights.md](docs/teamfights.md).
- **Mid lane priority** (every rostered mid): does he stand further forward or further back than his lane opponent from 1:30 to 8:00 (units, share of the time he's the further-forward mid, gold at 10:00), and which of the two mids gets to drakes, void grubs, the Rift Herald and scuttle first, each vs the league or an even 50%, with how often his team takes the objective when he's first vs second. Opens with **What this means** (Clear / Small sample tags) and **How to play against him** (the mid scouting profile's recommendations, strong or moderate, with their evidence); **Is it him or his champions?** splits lane position, objectives he comes to and trips with his jungler into his own habit and his champions' effect (mid matchup model); a game-by-game table shows each game's lane position and, per objective, which mid got there first and who took it. Lane position and races are derived (A12); gold and takes are events. Method: docs/mid-analyzer.md pattern 2.
- **Mid–jungle 2v2** (every rostered mid; one page per pair: the mid with his jungler on this team, across every game they played together; linked from the mid's panel and, worded from his side, from each of the team's junglers he paired with): a "What this means" takeaway (Clear / Small sample tags), duo trips per game (mid off-lane next to his jungler), share of the jungler's side-lane ganks the mid joins, early 2v2 record and duo gold at 10:00, each vs the league; how their trips end, the mid's record with each jungler partner, a map of where they go together and where their 2v2s happen (outcome toggles, time filter, click to open the game), and a per-game view of both players' paths 1:30–14:00 with scrubbing, trips and fights (the other eight players are drawn faded the whole time, teammates ringed blue and enemies red, a little stronger around takedowns, so a roam has context; a faded cross, blue for his team and red for the enemy, marks where anyone died until he respawns). Derived (A13): being near each other isn't proof of a planned play. Method: docs/mid-analyzer.md pattern 3.
- **Jungler first clear** (real GRID analysis, every rostered jungler): how he opens (full clear, early gank, invade, partial clear; each vs the league, "clearly more/less" only when the 95% interval excludes it, with its win rate), key timings (start camp, first camp done, full clear done, first gank and pre-8:00 lane split, first scuttle, first back), **First clear routes**, one side at a time (Blue side or Red side filter; All games asks for a side): where he starts and where his clear ends (each adds up to 100%), how often he backs during it, and for each start camp with 10%+ of games a map of only the most common path, numbered (backs drawn as a dashed trip to base, the gank that ends it, and any of his camps it skips crossed out and named in the path, e.g. "Krugs → skips Red buff → Raptors"), running to the end of the clear even after a back (when games split after a back, the card says how far 2+ games agree), with how often games follow it, a sentence on where the clears end and his typical first gank and first back, what to expect and how to play against it, and a per-game view (latest first). The game view starts on the **first clear** (0:00 to the end of that game's clear: first gank, second rotation or 5:30; backs don't end it) and switches to the **laning phase** (to 15:00) for later ganks, control wards and objectives; paths load per game and never join points across recalls or Teleports. Per-game paths come from `pathing-export --all-teams`. Below the takeaways, **Is it him or his champions?** splits early ganks, ganks before 8:00, invades and top-side starts into his own habit (champion and enemy jungler taken out) and the effect of each of his main champions for any jungler (jungle matchup model). Method: [docs/jungle-analyzer.md](docs/jungle-analyzer.md).
- On every Fog Read page, the **side filter** (All / Blue / Red) sits in a bar pinned to the top of the window, colour-coded with the game count, so the chosen side stays visible while scrolling.
- Long tables scroll inside their own box with the header row pinned, so the column names stay visible however far down you scroll.
- Every number is tagged **Event** (GRID recorded it) or **Derived** (inferred; hover for the assumptions).
- Real data: teams, records, rosters, champion pools and the mid roam, mid Control Ward, mid–jungle 2v2, jungle first-clear, jungle objective setup, mid lane priority, bot lane, top lane and support Fog Reads come from the pipeline (`web-export`), and so do the **side-gap reasons** for every team with enough games: patterns that happen more on the stronger side and go with winning (draft, jungle, mid, duo, vision and early-game patterns; points capped at the gap), "weak signal" leads for real gaps nothing else explains, "could be chance" when the gap itself is weak, and the team's side tendencies (what they do differently by side) for every analysable team. The panel switches between all games, 2025 and 2026 (draft and jungle patterns often only show within one season), and shows how sure the gap is (0–100 with its breakdown), the league's blue-side win rate, and each pattern's tier, score and whether it is an early outcome. Method: [docs/side-advantage.md](docs/side-advantage.md). Still sample, and labelled so: the first-clear page for any jungler the export doesn't cover.
- Images aren't GRID data and load from their public sources: logos and player photos (roster, player panel, and the header of each Fog Read page) from Leaguepedia, champion icons and the minimap from Riot's Data Dragon. Team banners (home cards and team page header) use each team's official logo from LoL Esports on its brand colour (`pipeline/fogline/team_brand.json`).
- The footer shows the app's version (see [Deploying](#deploying)).
- Paused: the Bo1 draft simulation (designed on the canvas mock; resumes when there's more data).

## Deploying

The hosted app is a Docker container ([Dockerfile](Dockerfile), nginx in [docker/nginx.conf](docker/nginx.conf)) on Cloud Run. It is **public by default**: anyone with the URL can open it, the scouting data included. Search engines are asked not to index it (`X-Robots-Tag: noindex`). It can also be put behind HTTP basic auth on every path.

```bash
sh scripts/deploy-cloud-run.sh               # public
PASSWORD=1 sh scripts/deploy-cloud-run.sh    # password on every path (user c9)
```

- Run `fogline web-export` (or `fogline all`) first: the image bakes in `web/public/data/` as it is on your machine and is built with `VITE_DATA_SOURCE=json`. Deploy again after re-running the pipeline.
- The footer shows the deployed version: `v<commit count> · <commit> · <UTC build date>` (`-dirty` after the commit when `web/`, `Dockerfile` or `docker/` had uncommitted changes). Locally it reads `… · dev`.
- Needs `gcloud` (signed in), Docker, and billing on the GCP project. Settings: `GCP_PROJECT` (default `c9-hackathon`), `GCP_REGION` (`us-central1`), `SERVICE` (`fogline`), `PASSWORD` (`0`), `BASIC_AUTH_USER` (`c9`).
- With `PASSWORD=1`, the first run asks for the site password and stores it only in Secret Manager (`fogline-password`). To change it: `printf '%s' 'new-password' | gcloud secrets versions add fogline-password --data-file=-`, then deploy again.
- Locally: `docker build -t fogline . && docker run --rm -p 8080:80 -e PUBLIC=1 fogline` → http://localhost:8080 (or `-e BASIC_AUTH_PASSWORD=pick-one` for user `c9`). With neither set the container refuses to start.

## Layout

```
c9 hackathon/
├── stl-hackathon-2026-grid-starter/   GRID data (never commit it)
└── fogline/
    ├── pipeline/       Python 3.14 analysis (fogline/ package, prototypes/ for early reports)
    ├── web/            React + shadcn/ui app that shows the scouting output (see web/README.md)
    ├── docs/           role analyzers, method write-ups and data contracts — start at docs/README.md
    ├── generated/      derived output (git-ignored)
    ├── docker/         nginx config and the start-up script that turns basic auth on or off
    └── scripts/        check-no-data.sh, deploy-cloud-run.sh
```

## Setup

First time on a machine: follow [Getting started on a new machine](#getting-started-on-a-new-machine). After that:

```bash
cd pipeline && python3.14 -m fogline.cli all     # rebuild the analysis (add --extract if the data or extractor changed)
cd .. && npm run dev                              # http://localhost:5174
```

## Pipeline (Cloud9 Kia by default)

**Rebuild everything in the right order** (one line per stage, full output in `generated/build.log`, stops at the
first failure, ~18 min including per-game maps for every team; `--extract` re-reads every GRID feed first, +3 min):

```bash
cd pipeline && python3.14 -m fogline.cli all [--extract] [--team "Cloud9 Kia"]
```

The individual stages, for working on one analysis:

```bash
cd pipeline
python3.14 -m fogline.cli extract  [--team "Cloud9 Kia"]   # GRID feeds → generated/fogline.sqlite (facts only)
python3.14 -m fogline.cli validate                         # integrity checks → generated/validation.md
python3.14 -m fogline.cli jungle                           # jungler features + accuracy checks → generated/jungle_validation.md, accuracy.json
python3.14 -m fogline.cli profile [--team "Cloud9 Kia"]    # scouting profile + recommendations → generated/profiles/<team>.json/.md
python3.14 -m fogline.cli mid                              # mid roams + lane rotations for every mid → mid_roams/mid_game tables, generated/mid_validation.md (method: docs/mid-roams.md)
python3.14 -m fogline.cli mid-matchups [--team "Cloud9 Kia"]  # roams split into player / champion / opponent / pair / lane state → generated/mid_roam_matchups.md (run before pathing-export)
python3.14 -m fogline.cli mid-priority [--team "Cloud9 Kia"]  # objective races (scuttle/drake/grubs/herald) + forward position → generated/mid_priority.md (needs `mid` first)
python3.14 -m fogline.cli jungle-objectives [--team "Cloud9 Kia"]  # jungler objective setup: arrivals at drake/grubs/Herald and late drakes/Baron/Atakhan, team near the pit, Control Wards, takes → generated/jungle_objectives.md (A14)
python3.14 -m fogline.cli bot [--team "Cloud9 Kia"]           # bot duo: level-2 race, gold/CS at 3:00 and 6:00, checkpoint stats, first back, drake setups → generated/bot_lane.md (A15–A18)
python3.14 -m fogline.cli bot-matchups [--team "Cloud9 Kia"]  # level-2 races / gold at 6:00 / CS at ~6:30 / forward in lane vs player, champion, enemy bot laner → generated/bot_matchups.md (needs `bot`; web-export reads it)
python3.14 -m fogline.cli top [--team "Cloud9 Kia"]           # top laner: lane 1v1 (gold, CS, solo kills, jungle pressure, plates, first tower), Teleports, side-lane time 14:00-25:00 → generated/top_lane.md (A19–A21; method: docs/top-analyzer.md)
python3.14 -m fogline.cli top-matchups [--team "Cloud9 Kia"]  # gold at 10:00 / CS at ~6:30 / forward in lane / map Teleports vs player, champion, enemy top laner → generated/top_matchups.md (needs `top`; web-export reads it)
python3.14 -m fogline.cli teamfights [--team "Cloud9 Kia"]    # teamfights v1 for every game: ult uses (A27) → ult_casts, kill groups (A26) → fights / fight_players / fight_ults with advantage inputs (A28); prints integrity checks and the team's record (method: docs/teamfights.md)
python3.14 -m fogline.cli support [--team "Cloud9 Kia"]       # support: roams out of bot lane, Control Wards / Oracle Lens / vision score, kill participation and caught-alone deaths → generated/support.md (A22–A23; method: docs/support-analyzer.md; needs `bot` first)
python3.14 -m fogline.cli support-matchups [--team "Cloud9 Kia"]  # roams / Control Wards placed / kill participation / deaths / roam payoff / vision score vs player, champion, enemy support → generated/support_matchups.md (needs `support`; web-export reads it)
python3.14 -m fogline.cli mid-jungle [--team "Cloud9 Kia"]    # mid–jungle duo trips, joined ganks, 2v2 skirmishes → generated/mid_jungle.md (needs `jungle` first)
python3.14 -m fogline.cli mid-matchups-more [--team "Cloud9 Kia"]  # forward position / objectives / duo trips vs player, champion, lane opponent → generated/mid_matchups.md
python3.14 -m fogline.cli mid-profile [--team "Cloud9 Kia"]  # one scouting page per mid (roams, priority, duo) → generated/profiles/mid-<player>.md
python3.14 -m fogline.cli jungle-matchups [--team "Cloud9 Kia"]  # jungle behaviour vs player, champion, enemy jungler → generated/jungle_matchups.md
python3.14 -m fogline.cli scout-opponents [--team "Cloud9 Kia"]  # every 2026 opponent: side report, current jungler + mid profiles, web maps → generated/scouting/README.md (docs/opponent-scouting.md)
python3.14 -m fogline.cli pathing-export --all-teams           # per-player paths + heatmaps for every team (each player once, all his games) → web/public/data/players/ (contract: docs/data-contract-pathing.md); --team "<team>" for one team only. Incremental: skips players whose inputs are unchanged since the last run (fingerprints in generated/pathing_fingerprints.json cover the export code, EXTRACTOR_VERSION, each game and the per-game analysis rows it reads); --force rewrites everyone
python3.14 -m fogline.cli sides   [--team "Cloud9 Kia"]    # side win rates + why → generated/sides/<team>.json/.md (method: docs/side-advantage.md)
python3.14 -m fogline.cli matchups                         # lane strength, counters, duos → generated/drafts/matchups.json/.md (method: docs/draft-matchups.md)
python3.14 -m fogline.cli player-photos                    # find each rostered player's Leaguepedia photo URL → generated/player-photos/SOURCES.tsv (no downloads)
python3.14 -m fogline.cli team-logos                       # Leaguepedia logo URLs for teams draft-vs's logo list misses (e.g. LYON, Rogue) → generated/team-logos/SOURCES.tsv
python3.14 -m fogline.cli web-export                       # teams, records, rosters, champion pools, mid roam, mid Control Ward, mid–jungle 2v2, jungle first-clear, objective setup, bot lane, top lane and support summaries + image URLs → web/public/data/ (run `jungle`, `mid`, `mid-matchups`, `jungle-objectives`, `bot`, `bot-matchups`, `top`, `top-matchups`, `support`, `support-matchups` and `mid-jungle` first)
python3.14 -m fogline.cli crawl-soloq --region na --max-matches 1500   # Riot API solo queue Diamond+ with timelines → generated/soloq/ (needs RIOT_API_KEY in .env; resumable)
python3.14 -m unittest discover -s tests                         # tests (fake APIs: never call Riot or Leaguepedia)
# league baseline (other games in the team's events, used only for comparison); `extract --all` = every LoL game (needed for matchups):
python3.14 -m fogline.cli extract --with-league && python3.14 -m fogline.cli validate && python3.14 -m fogline.cli jungle
```

Three layers, so heuristics can change without re-reading feeds:

1. **Facts** (`extract.py`): snapshots (every player's position + gold at each event second), kills with assists, objectives, items (undos applied), ults, draft, GRID's final box score. Drops what GRID gets wrong: events after `series-ended-game`, stray events with impossible clocks, state carried by `grid-*` bookkeeping events, ghost roster entries.
2. **Checks** (`validate.py`): event-derived K/D/A and objectives vs GRID's own final box score, winner/sides/champions vs `meta/`, draft vs champions played, role inference, snapshot density, physical sanity.
3. **Features** (`roles.py`, `jungle.py`): every inferred value records its basis (quest item / heuristic; gold / dwell / event) and a confidence, and `jungle_checks.py` measures accuracy against signals the inference didn't use. Games failing a critical check (`db.CRITICAL_CHECKS`: missing events, K/D/A or draft mismatch, no early-game coverage) are excluded from every analysis via `db.usable_game_ids`. Profiles label every value **event** (recorded by GRID) or **derived** (inferred under assumptions A1–A23 and S1, listed with their measured accuracy at the end of each profile).

Prototype reports (written to `generated/`):

```bash
python3.14 pipeline/prototypes/lol_jungle_report.py <seriesId> [gameNumber]
```

**Test accounts in GRID's data.** A few games list a placeholder account instead of the real player (G2 Esports,
2026-06-07: "LECTest1" in BrokenBlade's top lane). `db.PLAYER_ALIASES` maps each one to the real player, and
`db.apply_player_aliases` rewrites the ID in every table after `extract` and at the start of `validate` (so it's part
of `fogline all`). Add an entry there when another one turns up; the scan for obvious ones (names with "test", "tbd",
league codes and so on) found only this one. A placeholder *team*, "TBD-1" (one 2025 game vs Isurus Estral), isn't
one of the exported teams, so it's left alone.

## Data rules

The GRID data is licensed for this hackathon only. Raw GRID data (the event feeds and `generated/fogline.sqlite`) never leaves the machine. Analysed and transformed output (the web export in `web/public/data/`) may leave it: it's baked into the hosted app. Never commit either: `.gitignore` covers the usual paths, and `npm run check-data` must pass before every push.

Solo queue data comes from the Riot API under Riot's API terms. It's stored in `generated/soloq/` (git-ignored; player ids in `players.json` never leave the machine) and published only through `fogline publish-soloq`, which refuses to upload anything that isn't solo queue data. `RIOT_API_KEY` lives in `.env` and is never printed or committed. A public product needs a registered Riot production key and Riot's "isn't endorsed by Riot Games" notice.
