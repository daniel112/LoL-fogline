# Draft: lane matchups, counter-picks and duos

How fogline judges champion matchups and bot-lane pairings, and what the GRID data can and can't support.
Code: `pipeline/fogline/matchups.py`. Output: `generated/drafts/matchups.md` / `.json` (every pair, for lookups).

```bash
cd pipeline
python3.14 -m fogline.cli extract --all     # every LoL game in the data set (~1,740 games, ~3 min, ~2 GB SQLite)
python3.14 -m fogline.cli validate          # games failing a critical check are excluded (13 of 1,741)
python3.14 -m fogline.cli matchups
```

## Short answer

| Question | Can the data answer it? |
|---|---|
| Did a player pick **after** their lane opponent? | **Yes, exactly.** Draft order is a GRID event; roles are inferred with 99% measured agreement (A1). |
| Which champions **win lane against most opponents**? | **Yes** for top, mid, jungle and support. |
| Is champion A a **specific counter** to champion B? | **Not yet.** No single pair has enough games to separate a counter from general lane strength. |
| Which bot + support **duos have synergy**? | **No measurable synergy** in pro data beyond what the two champions do separately; solo queue data (below) is the way to measure it. |
| Which matchups **win games**? | **No.** Needs ~200 games per pair; pairs repeat 5–100 times. |

## Why gold at 10:00 and not win rate

Telling a 60% matchup from a 50% one takes ~200 games of that exact pair. Lane gold difference at 10:00 is far less
noisy: a single game varies by about ±400–450 gold, so a 300-gold edge shows up in ~15–20 games. The trade-off: it
measures the **laning phase only**. Winning lane and winning the game are different (Jayce is +185 gold at 10 in top
but loses more games than it wins in several matchups) — the report always shows both.

## How it's calculated

All per role, separately for **all games** and **2026 only** (matchups shift with patches).

1. **Lane gold difference at 10:00** for each game: player's total gold minus their lane opponent's, from the last
   snapshot at or before 10:00 (must be within 30 s of it).
2. **Champion lane strength** = the champion's average gold difference against anyone, **shrunk toward 0** in
   proportion to how few games it has. The amount of shrinkage is estimated from the data (empirical Bayes): how much
   champion averages vary beyond what noise alone would produce.
3. **Expected matchup** A vs B = strength(A) − strength(B).
4. **Matchup-specific effect** = observed average − expected, shrunk the same way using how much matchups vary beyond
   champion strength. This is the "counter" part.
5. **Intervals** combine the uncertainty of the matchup effect and of both champions' strengths.
6. **Duo synergy**: same idea on bot + support gold vs the enemy bot + support; synergy = observed − (bot champion's
   usual duo result + support champion's usual duo result), shrunk.
7. **Counter-pick payoff**: average gold difference for the player who picked later in their role, across all games.

### Labels

- **Lane strength** listed only for champions with ≥20 games whose 95% interval excludes 0.
- **Specific counter** only for pairs with ≥10 games whose *matchup-specific* 95% interval excludes 0.
- **Matchup confidence** (in the JSON lookup): High = ≥20 games and the interval excludes 0; Medium = ≥10 games and
  excludes 0; Low = everything else (reference only).
- **Spread** tables state how many champions / pairs the estimate rests on; under 30 pairs it is flagged as unstable.

## What the data shows (current run)

**How much the pick matters for lane gold (all games):**

| Role | Champion lane strength varies by | Specific matchups vary by (beyond strength) |
|---|---|---|
| Top | ~207 g — large | ~37 g — small |
| Mid | ~147 g — large | ~79 g — moderate |
| Jungle | ~117 g — moderate | not measurable |
| Support | ~82 g — moderate | not measurable |
| Bot (carry) | not measurable | ~61 g — moderate |
| Bot + support synergy | — | ~26 g — small |

Reading it: in top and mid, *which* champion you pick moves lane gold a lot; *who it's against* adds a little on
top. Bot-lane carry choice alone doesn't predict lane gold, and no duo performs beyond its two champions.

**Counter-picking doesn't buy lane gold.** Picking after your lane opponent averages −33 gold at 10 for top (95% CI
−54 to −11), and roughly 0 for every other role, with ~50% win rates. Likely reasons: late picks are often chosen for
team fights or scaling rather than lane, and blind picks are champions that are safe in lane anyway.

**Lane-strength examples (all games):** top — Jayce +185, Renekton +151, Rumble +78 vs Sion −144, Ornn −216;
mid — Twisted Fate +296, Cassiopeia +165, Ahri +83 vs Galio −154, Sylas −133; support — Karma +60, Neeko +59 vs
Alistar −68. Check the 2026-only section before using these for a current draft.

## Limits

- **Selection.** Teams pick what they expect to win with, and strong players get their comfort picks. A champion's
  lane strength partly reflects who plays it and when.
- **Player skill isn't separated** from the champion.
- **Patches inside a scope are pooled**; the 2026-only scope (448 games) is the closer match to the current game but
  has much less data.
- **Lane gold at 10:00 is one dimension.** It misses roaming, priority, wave state and scaling.

## Solo queue data (Riot API)

Pro data alone can't separate specific counters or duo synergy from noise, so fogline can crawl **ranked solo queue,
Diamond+**, with each match's **timeline** (gold, XP and CS per minute). It's a Python port of draft-vs's crawler
plus the timeline call draft-vs doesn't make.

```bash
cp .env.example .env            # set RIOT_API_KEY (developer.riotgames.com; dev keys expire every 24 h)
cd pipeline
python3.14 -m fogline.cli crawl-soloq --region na --max-matches 1500     # resumable; Ctrl+C is safe
python3.14 -m fogline.cli crawl-soloq --region kr --min-tier master --days 7
python3.14 -m fogline.cli matchups                                        # adds a solo queue section
```

- **Flow:** league-v4 (Challenger → Diamond I–IV players) → each player's recent ranked solo match ids →
  match + timeline. Two requests per match: a development key (100 requests / 2 min) gives about **1,500 matches an
  hour**; a production key speeds up automatically (limits follow the API's `X-App-Rate-Limit` header).
- **Kept per match:** champion and role (`teamPosition`) for all 10 players, gold/XP/CS at 10:00, gold at 15:00,
  winner, patch. Remakes, non-ranked queues, games under 10 minutes and missing/duplicate positions are skipped
  (reason written to `skipped.txt`).
- **Timeline detail:** Riot's minute frames land a few ms after each minute (e.g. 600,037 ms), so the frame
  *nearest* 10:00 is used (within ±15 s). Taking "the last frame before 10:00" would silently read the 9:00 frame —
  the tests cover this.
- **Champion names** come from Data Dragon (public, cached) and match GRID's names exactly ("Wukong", "K'Sante").
- **How it's used:** solo queue is a **separate scope** in `matchups.md`, never mixed into pro numbers. A
  "Does solo queue transfer to pro?" table correlates each champion's lane strength in solo queue with pro 2026;
  only rely on solo-queue counters for pro drafting in roles where that correlation is clearly positive.
- **Rough volumes needed:** with ±450 gold of single-game noise, a pair needs ~20 games to show a 300-gold effect
  and ~100+ to resolve a 100-gold counter. Popular pairs reach that in ~10–20k matches of one patch.

## Published solo queue data (Firebase)

Solo queue data (Riot API, **never GRID data**) is published to its own Hosting site in the `c9-hackathon`
project, separate from draft-vs's data site so neither deploy can overwrite the other:

| URL | Contents | Caching |
|---|---|---|
| `https://c9-hackathon-fogline.web.app/soloq/manifest.json` | current files per region, games, patches | no-cache |
| `.../soloq/stats-{region}-{version}.json` | lane strength, matchups, duos — computed from solo queue only | immutable |
| `.../soloq/matches-{region}-{version}.jsonl` | one slim record per match: champions + roles, gold/XP/CS @10, gold @15, winner, patch, seed rank | immutable |

**Minimum games.** Readers (UIs, other tools) usually show a number without its interval or shrinkage, so the
published stats leave out anything with too few games instead of flagging it. Per role, an entry is kept only if
`games >= ceil((1.96 × σ / 250)²)`, i.e. its 95% interval is at most ±250 gold, where σ is that role's single-game
spread. In the first pilot that's Top 52, Jungle 39, Mid 43, Bot 60, Support 20 games, and 112 for duos. Every kept
entry has a `games` count; `thresholds` and `hidden` (how many entries were left out) are in the file and the
manifest, and the publish guard rejects any entry below its threshold. At pilot size this keeps 16–34 champions per
role and **no matchups or duos yet**; they appear automatically as the crawl grows.

`fogline publish-soloq --region na --deploy` stages and deploys. `publish.assert_only_soloq` refuses if the folder
holds any other file (e.g. the mixed pro + solo queue `matchups.json`), a stats file with pro scopes, a match record
with extra fields (e.g. a player id) or a non-Riot match id. `players.json` (player ids), `skipped.txt` and the crawl
log never leave the machine. Readers: fetch the manifest first, then the versioned files it names. A public product
needs a registered Riot production key and Riot's "not endorsed" notice.

**First pilot (NA, Diamond II+ seeds, 2026-11-23):** 1,504 matches (patches 16.22–16.23; seeds mostly Master),
35 skipped (2.3%, mostly remakes), 1 game dropped for ending before 10:00, 50 rows spot-checked against the raw API
with 0 mismatches. Solo queue lane gold is about twice as noisy per game as pro (±800–1,000 vs ±400–500), so it
needs ~4× the games per pair. Transfer to pro 2026 (champion lane strength correlation): top r = 0.74 and support
r = 0.79 (both clearly positive); jungle 0.54 and mid 0.30 (intervals include 0); bot not comparable. No specific
counters or duo synergy are measurable yet at this size.

## Still missing

| Need | Why | Source |
|---|---|---|
| Champion attributes | Pool sparse pairs into classes (ranged vs melee top, engage vs enchanter) | Riot Data Dragon tags / attack range |
| Player comfort / champion history | Separate player skill from champion | Player–champion history (partly available in these feeds) |
| Draft intent | Whether a pick was a counter, flex or comfort pick | Not in any feed; coach input |
