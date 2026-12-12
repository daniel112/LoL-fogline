"""Jungle scouting profile for one team, built from jg_game / jg_ganks / objectives.

Rules that keep it honest:
  * every rate carries k/n and a Wilson 95% interval; nothing under MIN_N is called a tendency
  * "notable" only when the interval excludes the baseline rate (the other junglers in the same games)
  * pathing stats only use games whose jungler snapshots are dense enough (path_confidence high/medium)
  * eras are split (2025 = patch 15, 2026 = patch 16: role quests changed the early game)
  * every recommendation lists the numbers that triggered it
Writes generated/profiles/<team>.json and .md (git-ignored: derived data).
"""
import json
import math
import re
import statistics
from collections import Counter, defaultdict

from . import paths

MIN_N = 8
PATH_OK = ("high", "medium")

# Every derived number rests on one or more of these. Measured accuracy (where a check exists) is filled in
# from generated/accuracy.json by jungle_checks.py.
ASSUMPTIONS = {
    "A1": ("Roles", "GRID's role field is empty. 2026 games: role from the role-quest item each player carries "
           "(bot = the one without). 2025 games: jungle = most jungle CS, support = support item / lowest CS, "
           "bot = closest to the support early, mid = closest to the mid diagonal, top = the rest.", "role_heuristic"),
    "A2": ("Camp clears", "Small camps have no kill events. A camp counts as cleared when the jungler's snapshot is within "
           "~1050 units of its centre and either >=30 gold above passive income (~2.04 g/s) arrives before the next camp, or "
           "they stay >=8 s. Kill/assist gold is never credited to a camp; a camp can't be cleared again before it respawns.",
           "camp_clear"),
    "A3": ("First clear", "Built from A2: camps from 0:40 until the first gank, the first camp cleared a second time, or "
           "5:30. Start camp = first camp; invade = enemy camp in it; full clear = >=5 camps without a gank. Only games "
           "with jungler snapshots no more than 45 s apart (1:00-5:00) are used.", None),
    "A4": ("Ganks", "Jungler alive, not at a camp or in base, standing on a lane and within 1800 units of an enemy laner "
           "who is in lane, between 2:30 and 15:00; sightings within 25 s merge into one gank. 'With a kill' = a team "
           "kill from 5 s before to 15 s after. How many detected ganks are real can't be measured from the feed.",
           "gank_recall"),
    "A5": ("Recalls", "A recall = a player appearing in their base after 1:30 without having died in the previous 5 s "
           "(otherwise it's a respawn). First back = the first one.", None),
    "A6": ("Control wards", "A Control Ward leaving a player's inventory outside the fountain = placed at that player's "
           "position (wards land within ~600 units). Other ward types aren't in the feed.", None),
    "A7": ("Map areas", "Camp centres, lanes and river are approximate Summoner's Rift geometry; zone names are "
           "nearest-area labels.", None),
    "A8": ("Baseline", "'Opponents' = the other jungler in the same games. Only games involving the scouted team are "
           "extracted, so this is not a league-wide average.", None),
    "A9": ("Time spent in an area", "Positions are only known when an event happens (median every 2 s). For heatmaps a "
           "player is assumed to stay where last seen for up to 20 s; longer gaps and time spent dead are not counted. "
           "Fast moves (Teleport, dashes) are never interpolated.", None),
    "A10": ("Presence at objectives", "A player counts as present at an epic monster kill when alive and within "
            "2,000 units of where it died (the killer's position).", None),
    "A11": ("Mid roams", "Between 1:30 and 14:00 a mid laner is 'away' when alive, out of base and more than 3,000 units "
            "from the mid lane's centre line (beyond their own raptors, wolves and buffs), and 'back' within 2,000 units. "
            "A roam is an away stretch lasting at least 8 s or reaching more than 5,000 units (a side lane), with gaps "
            "of up to 25 s between positions. Destination = the farthest point reached. Outcome looks at kills and "
            "objectives from 5 s before to 15 s after. Games where the mid spent under half of 1:30-6:00 near the mid "
            "lane (lane swaps) are excluded. Trips of 90 s or more, or 60 s or more in a side lane while a teammate holds mid, "
            "are counted as lane rotations, not roams. Wave state isn't in the feed, so whether a roam was 'free' can't "
            "be seen.",
            "mid_roam_recall"),
    "A12": ("Mid priority", "Objective spawn times are GRID events (spawns more than 10 s off the patch's usual time are "
            "treated as feed glitches and skipped). A mid 'arrives' at an objective when alive and within 2,500 units of "
            "it, between 60 s before it spawns and when it dies (or 90 s after spawning); the mid who arrives first had "
            "priority. Forward position = how far along the mid lane toward the enemy base a mid stands (1:30-8:00, both "
            "mids in lane), compared with the lane opponent at the same moments. There's no wave or minion data, so "
            "priority is read from movement, not from wave state.", None),
    "S1": ("Side patterns", "A pattern counts toward a team's side gap only when all of these hold: it happens "
           "clearly more on the stronger side (a split that uneven would happen by luck less than 1 time in 10), games "
           "with it are won clearly more often, it accounts for more than a tenth of the gap, and other teams in the same "
           "events don't show the same lean. Its points are worked out by asking how the weaker side's win rate would "
           "change if the pattern happened there as often as on the stronger side. Patterns overlap (a gold lead often "
           "comes with first blood), so the split is rough and never adds up to more than the gap. It shows what goes "
           "with winning, not proof of the cause. Method: docs/side-advantage.md.", None),
    "A14": ("Jungle objective setup", "Early objectives = the first scuttle crabs, every drake that spawns before 20:00, "
            "the first void grubs and the Rift Herald; late objectives = drakes spawning from 20:00 (Elder left out), every "
            "Baron spawn and Atakhan (2025 games only; removed in 2026), whose pit (top or bot river) is taken from where it died and placed at the median "
            "spot junglers last-hit it on that river (games where it wasn't killed are skipped); spawn times are GRID events (first spawns more than 10 s off the patch's usual time are "
            "skipped as feed glitches). A jungler 'arrives' when alive and within 1,500 units of the pit, between 90 s "
            "before the spawn and the take (or 90 s after spawning); before the spawn an arrival only counts if he stays (moving more than 3,000 units away, dying, or not being near it at the spawn moment resets it). 'In position' = arrived by the spawn. Team counts = "
            "players alive within 2,000 units of the pit at spawn time, positions held up to 20 s (A9). Control Wards "
            "near it = placed (A6) within 3,000 units of the pit from 2 min before the spawn until the take. Scuttle: each "
            "jungler's scuttle is the one he reached first; if they went to different ones there's no race. Takes and "
            "last hits are events; Smite isn't in the feed.", None),
    "A13": ("Mid-jungle duo", "Between 1:30 and 14:00. A duo trip = the mid is more than 1,500 units from the mid lane's "
            "centre line and within 2,000 units of their own jungler for at least 5 s (positions held up to 20 s, A9). "
            "The mid joined a gank when within 2,500 units of the jungler during it (gank detection: A4). A skirmish "
            "= kills within 20 s and 3,000 units of each other; a team's duo was present when both its mid and jungler "
            "took part (kill, assist, death) or stood within 2,500 units of the first kill.", None),
    "A15": ("Bot lane", "Bot laner and support from A1. Pro bot lane cuts the corner, so bot lane = within 1,500 units of "
            "the straight line between the two bot outer towers. A bot laner 'laned bot' when at least half of their "
            "alive positions from 1:30 to 6:00 are on it; games where either bot laner didn't (lane swaps) are left out "
            "of lane metrics. Forward = share of on-lane positions (1:30-6:00) past the lane's midpoint, toward the "
            "enemy tower. Positions only, not wave state: push, freeze and slow-push aren't measured.", None),
    "A16": ("CS from gold", "GRID only gives exact CS at a few mid-game checkpoints (~6:30, ~13:00). Between them, CS is "
            "estimated from gold: every gold gain except those within 1 s of a kill, assist, monster last hit, own-team "
            "tower or plate is counted as farm (plus passive income), and a straight-line fit of the checkpoint CS on that "
            "gold and the game time turns it into CS. Shown only as a lead bucket (ahead 5+ / even / behind 5+), never "
            "as an exact number.", "cs_from_gold"),
    "A17": ("First back", "First back = the player's first item purchase after 1:30 (purchases are GRID events). It "
            "marks when they reached the shop, not when the recall started; a player who walks back or waits before "
            "buying looks later. 'After a death' = they died between 1:30 and that purchase. 'Together' = bot laner "
            "and support both back within 15 s of each other, neither after a death.", None),
    "A18": ("Bot duo at the drake", "Same arrival rule as A14 (alive and within 1,500 units of the pit, from 90 s before "
            "the spawn; leaving or dying before the spawn resets it), applied to the bot laner and the support. The "
            "duo has arrived when the second of the two has. First two drakes only.", None),
    "A19": ("Top lane", "Top laner from A1. Pro top lane cuts the corner, so top lane = within 1,500 units of the "
            "straight line between the two top outer towers. A top laner 'laned top' when at least half of their alive "
            "positions from 1:30 to 6:00 are on it; games where either top laner didn't (lane swaps) are left out of "
            "lane metrics. Forward = share of on-lane positions (1:30-6:00) past the lane's midpoint. A solo kill = he "
            "killed the enemy top laner with no assists (event). Positions only, not wave state.", None),
    "A20": ("Teleport", "Summoner spells aren't in the GRID feed, so a Teleport = a move of more than 4,000 units "
            "between two consecutive alive positions, faster than 2,000 units/s (or, when the move starts out of base and "
            "the gap is 8 s or less, more than 3,000 units beyond walking at 650 units/s: a Teleport that lands just "
            "before a longer gap between samples looks slower), landing more than 3,500 units from "
            "both fountains (recalls land in base), before 25:00. Global ultimates that move the champion look the "
            "same. What followed = within 30 s of landing: takedowns by his team within 3,000 units (event), his "
            "death (event), an objective his team took within 60 s and 3,000 units (event).", "top_teleport"),
    "A21": ("Side lane", "From 14:00 to 25:00, every alive position of the top laner outside base: on a side lane "
            "(top or bot lane, geo.lane_at), alone there (no teammate within 2,500 units, positions held up to 5 s), "
            "grouped (two or more teammates within 2,500 units), or in the enemy half of a side lane. Where he stands, "
            "not why: being alone in a side lane isn't proof of a split-push plan.", None),
    "A22": ("Support trips", "Support and bot laner from A1, only games where both duos laned bot (A15). From 1:30 to "
            "14:00, a trip = the support alive, more than 5,000 units from both fountains (walks to and from base don't count), more than 3,000 units from the bot lane's centre path for "
            "at least 8 s, ending when back within 2,000 units (positions held up to 25 s). Where = its farthest point: "
            "drake / bot river (counted apart, not as a roam), mid lane, top lane, baron / top river, own or enemy jungle. "
            "With the jungler = jungler within 2,000 units for at least half the trip. What followed (events, within 15 s "
            "after): a takedown he took part in, his death, an objective his team took within 2,500 units.", "support_roam_recall"),
    "A23": ("Caught alone", "A support death before 14:00 with no living teammate within 2,500 units of where he died "
            "(positions held up to 5 s). Says nobody was close, not why he was there.", None),
    "A24": ("Possible objective steal", "A drake, Rift Herald, Baron or Atakhan counts as a possible steal when the taking "
            "team's jungler landed the last hit, the other team's jungler was within 1,500 units of the pit when it died, "
            "and the taking team was outnumbered there (within 2,000 units, alive) by two or more players, or had only "
            "one player there against two or more (1 v 1 is a Smite duel, not counted). GRID has no Smite or damage events, so this can't confirm a "
            "steal: it flags about 0.6% of takes. A looser rule (outnumbered by one) flagged 3-7%, and those takes looked "
            "like any other (the jungler's last-hit share was the same), so it wasn't used.", None),
    "A25": ("Contest or trade", "Read from the two objective habits that repeat across a jungler's games (two random "
            "halves of his games agree): his team's numbers edge near the pit when a drake, void grubs, Herald, Baron or "
            "Atakhan dies (his team's players alive within 2,000 units minus theirs), and his team's Control Wards near "
            "it. The edge goes with winning, so it's compared with the league within wins and within losses; per-game "
            "averages, 95% intervals over games. Races to the pit, 'at the pit by spawn', who took it and Smite fights "
            "(both junglers there) were tested and don't repeat once wins and losses are separated, so they don't "
            "decide the read.", None),
    "A26": ("Teamfights", "Kills on players are grouped into one fight when each comes at most 15 s after the group's last "
            "kill and within 3,000 units of its running centre (mean victim position). A player is present if they "
            "killed, died or assisted in it, used an ult near it (travel ults at any distance), or were within 2,500 "
            "units of the centre from 10 s before the first kill to 3 s after the last (positions are sampled every "
            "~3 s). Teamfight = at least 3 present on each side and at least 2 kills; every other group is a "
            "skirmish. Won = more kills than the other side; equal kills = a trade. Fights with no kills aren't seen.",
            None),
    "A27": ("Ults used", "GRID sends only R casts. Casts by one player 1 s apart or less are one cast (GRID often sends "
            "them twice); Jayce, Nidalee and Elise R (form swaps) are dropped; recasts and pet commands within a "
            "measured window merge into one use (5 s: Viktor, Aurora, Lucian, Jhin, Jarvan IV, Draven, Ornn, "
            "Nocturne; 10 s: Gwen, Wukong, Akali, Twisted Fate, Zed, Taliyah, Naafiri; 20 s: Ahri, Viego, Pyke; 45 s: "
            "Annie, Ivern). Corki, Anivia, Karma, LeBlanc and Sylas R are low-cooldown and never count as an ult held. "
            "Travel ults (Twisted Fate, Pantheon, Shen, Taliyah, Ryze, Galio, Nocturne, Sion) and long-range ults "
            "(Xerath, Caitlyn, Ziggs, Ashe, Senna, Ezreal, Jinx, Gangplank, Jhin) belong to a fight at any distance.",
            None),
    "A28": ("Fight advantage", "At the start of a fight, per team: players present (A26); ults likely up = level 6+ "
            "(event) and no ult used within that champion's estimated cooldown (the 10th percentile of its gaps "
            "between uses, league-wide; real cooldowns depend on rank and ability haste, which the feed doesn't give); "
            "Control Wards placed within 3,000 units of the fight in the 3 min before (A6); Oracle Lens holders among "
            "those present; vision score at GRID's latest checkpoint; net worth. 'Better position' = ahead on more of "
            "players present, ults up, Control Wards near and net worth (1,000+ gold). Stealth wards, health and "
            "summoner spells aren't in the feed.", None),
}
# where each metric comes from: "event" = recorded by GRID; "derived" = inferred under the listed assumptions
METRIC_SOURCES = {
    "win": ("event", []), "invade_any": ("derived", ["A2", "A3"]), "invade_2plus": ("derived", ["A2", "A3"]),
    "gank_before_clear_done": ("derived", ["A2", "A3", "A4"]), "full_clear_5plus": ("derived", ["A2", "A3", "A4"]),
    "first_back": ("derived", ["A5"]), "first_scuttles_share": ("event", []), "scuttle_blue": ("event", []),
    "scuttle_red": ("event", []), "gank_pre8_any": ("derived", ["A4", "A1"]), "first_gank_time": ("derived", ["A4", "A1"]),
    "pre8_gank_lanes": ("derived", ["A4", "A1"]), "first_gank_lane": ("derived", ["A4", "A1"]),
    "gank_kill_rate_pre15": ("derived", ["A4"]), "control_wards_per_game": ("derived", ["A6"]),
    "control_ward_zones": ("derived", ["A6", "A7"]), "first_epic_kind": ("event", []), "first_drake_of_game": ("event", []),
    "grubs_majority": ("event", []), "epic_lasthit_share": ("event", []), "jg_gold_diff_8": ("event", []),
    "jg_gold_diff_14": ("event", []), "ahead_at_14": ("event", []), "champions": ("event", []),
    "start_blue": ("derived", ["A2", "A3", "A7"]), "start_red": ("derived", ["A2", "A3", "A7"]),
    "finish_blue": ("derived", ["A2", "A3"]), "finish_red": ("derived", ["A2", "A3"]),
    "opening_blue": ("derived", ["A2", "A3"]), "opening_red": ("derived", ["A2", "A3"]),
}
# every derived metric also depends on A1 (who the jungler is) and A8 for comparisons; listed once in the header


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def rate(k, n, base=None):
    lo, hi = wilson(k, n)
    out = {"k": k, "n": n, "rate": k / n if n else None, "ci": [round(lo, 3), round(hi, 3)], "reportable": n >= MIN_N}
    if base:
        bk, bn = base
        br = bk / bn if bn else None
        out["baseline"] = {"k": bk, "n": bn, "rate": br}
        out["notable"] = bool(n >= MIN_N and br is not None and (br < lo or br > hi))
        out["direction"] = None if not out["notable"] else ("higher" if out["rate"] > br else "lower")
    return out


def tstats(vals):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return {"n": 0}
    q = statistics.quantiles(vals, n=4) if len(vals) >= 4 else [vals[0], statistics.median(vals), vals[-1]]
    return {"n": len(vals), "median": statistics.median(vals), "p25": q[0], "p75": q[-1]}


def mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def pct(r):
    return "—" if r.get("rate") is None else f"{r['rate']:.0%} ({r['k']}/{r['n']})"


def team_id_for(con, name):
    r = con.execute("SELECT blue_team_id FROM games WHERE blue_team=? UNION SELECT red_team_id FROM games WHERE red_team=?",
                    (name, name)).fetchone()
    if not r:
        raise SystemExit(f"team '{name}' not found in extracted games")
    return r[0]


def _rows(con, where, args):
    from . import db
    ok = db.usable_game_ids(con)
    return [r for r in con.execute(f"SELECT j.*, g.started_at, g.event FROM jg_game j JOIN games g USING (game_id) WHERE {where} "
                                   "ORDER BY g.started_at", args).fetchall() if r["game_id"] in ok]


def team_objectives(con, game_id, team_id):
    """First epic monster of each kind for this team, and whether they got the game's first drake / most grubs."""
    objs = con.execute("SELECT t, target, team_id FROM objectives WHERE game_id=? AND kind='monster' ORDER BY t", (game_id,)).fetchall()
    drakes = [o for o in objs if o["target"].endswith("Drake")]
    grubs = [o for o in objs if o["target"].startswith("voidGrub") and o["t"] < 900]
    epics = [o for o in objs if o["team_id"] == team_id and (o["target"].endswith("Drake") or o["target"].startswith("voidGrub")
                                                             or o["target"] == "riftHerald")]
    first = epics[0] if epics else None
    kind = None if not first else ("Drake" if first["target"].endswith("Drake") else
                                   "Void Grubs" if first["target"].startswith("voidGrub") else "Herald")
    return {
        "first_epic_kind": kind, "first_epic_t": first["t"] if first else None,
        "first_drake_ours": (drakes[0]["team_id"] == team_id) if drakes else None,
        "grubs_majority": (sum(1 for o in grubs if o["team_id"] == team_id) * 2 > len(grubs)) if grubs else None,
    }


def section(con, rows, base_rows):
    """All metrics for one slice of games, each compared with the same metric on base_rows."""
    out = {"games": len(rows)}
    if not rows:
        return out
    path = [r for r in rows if r["path_confidence"] in PATH_OK]
    bpath = [r for r in base_rows if r["path_confidence"] in PATH_OK]
    out["path_games"] = len(path)
    out["win"] = rate(sum(r["won"] for r in rows), len(rows))

    # starts
    for side in ("blue", "red"):
        sp = [r for r in path if r["side"] == side and r["start_camp"]]
        c = Counter((("" if r["start_own"] else "enemy ") + r["start_camp"]) for r in sp)
        top_half = sum(1 for r in sp if r["start_half"] == "top")
        bsp = [r for r in bpath if r["side"] == side and r["start_camp"]]
        out[f"start_{side}"] = {
            "n": len(sp), "camps": c.most_common(),
            "top_side_start": rate(top_half, len(sp), (sum(1 for r in bsp if r["start_half"] == "top"), len(bsp))),
        }
        # where does the first clear finish (last half visited) → where they show up next
        fin = Counter((r["first_clear_halves"] or "").split(" > ")[-1] or "?" for r in sp)
        out[f"finish_{side}"] = fin.most_common()
        seqs = Counter(" > ".join([s.strip() for s in re.sub(r"\[back[^\]]*\]", "", r["first_clear"] or "").split(">")
                                   if s.strip() and "GANK" not in s][:3]) for r in sp)
        out[f"opening_{side}"] = seqs.most_common(3)

    def flag(rs, f):
        return sum(1 for r in rs if f(r)), len(rs)
    out["invade_any"] = rate(*flag(path, lambda r: (r["enemy_camps_first_clear"] or 0) >= 1),
                             flag(bpath, lambda r: (r["enemy_camps_first_clear"] or 0) >= 1))
    out["invade_2plus"] = rate(*flag(path, lambda r: (r["enemy_camps_first_clear"] or 0) >= 2),
                               flag(bpath, lambda r: (r["enemy_camps_first_clear"] or 0) >= 2))
    out["gank_before_clear_done"] = rate(*flag(path, lambda r: "GANK" in (r["first_clear"] or "")),
                                         flag(bpath, lambda r: "GANK" in (r["first_clear"] or "")))
    out["full_clear_5plus"] = rate(*flag(path, lambda r: (r["camps_first_clear"] or 0) >= 5 and "GANK" not in (r["first_clear"] or "")),
                                   flag(bpath, lambda r: (r["camps_first_clear"] or 0) >= 5 and "GANK" not in (r["first_clear"] or "")))
    out["first_back"] = tstats([r["first_back_t"] for r in path])
    out["first_back_baseline"] = tstats([r["first_back_t"] for r in bpath])

    # scuttle (event-based: facts)
    def first_scuttles(rs):
        """Of the two first scuttles of each game (first kill of Top and of Bot), how many this jungler took."""
        took = tot = 0
        for r in rs:
            for tgt in ("riftScuttlerTop", "riftScuttlerBot"):
                o = con.execute("SELECT player_id FROM objectives WHERE game_id=? AND target=? ORDER BY t LIMIT 1",
                                (r["game_id"], tgt)).fetchone()
                if o:
                    tot += 1
                    took += o["player_id"] == r["player_id"]
        return took, tot
    out["first_scuttles_share"] = rate(*first_scuttles(rows), first_scuttles(base_rows))
    for side in ("blue", "red"):
        sr = [r for r in rows if r["side"] == side and r["first_scuttle"]]
        out[f"scuttle_{side}"] = Counter("Top" if r["first_scuttle"].endswith("Top") else "Bot" for r in sr).most_common()
        out[f"scuttle_time_{side}"] = tstats([r["first_scuttle_t"] for r in sr])

    # ganks (inferred)
    def ganks(rs, upto):
        res = []
        for r in rs:
            res += con.execute("SELECT * FROM jg_ganks WHERE game_id=? AND player_id=? AND t0 < ?",
                               (r["game_id"], r["player_id"], upto)).fetchall()
        return res
    g8, bg8 = ganks(rows, 480), ganks(base_rows, 480)
    g15 = ganks(rows, 900)
    out["gank_pre8_any"] = rate(*flag(rows, lambda r: (r["ganks_pre_8"] or 0) > 0), flag(base_rows, lambda r: (r["ganks_pre_8"] or 0) > 0))
    out["first_gank_time"] = tstats([r["first_gank_t"] for r in rows])
    out["first_gank_time_baseline"] = tstats([r["first_gank_t"] for r in base_rows])
    lanes = Counter(g["lane"] for g in g8)
    blanes = Counter(g["lane"] for g in bg8)
    out["pre8_gank_lanes"] = {l: rate(lanes[l], len(g8), (blanes[l], len(bg8))) for l in ("Top", "Mid", "Bot")}
    out["pre8_ganks_per_game"] = round(len(g8) / len(rows), 2)
    out["pre8_ganks_per_game_baseline"] = round(len(bg8) / max(len(base_rows), 1), 2)
    out["first_gank_lane"] = Counter(r["first_gank_lane"] for r in rows if r["first_gank_lane"]).most_common()
    out["gank_kill_rate_pre15"] = rate(sum(1 for g in g15 if g["kills"]), len(g15))

    # vision (control wards only)
    zones = Counter()
    for r in rows:
        zones.update(json.loads(r["control_ward_zones"] or "{}"))
    out["control_wards_per_game"] = round(sum(r["control_wards"] for r in rows) / len(rows), 1)
    out["control_wards_per_game_baseline"] = round(sum(r["control_wards"] for r in base_rows) / max(len(base_rows), 1), 1)
    out["control_ward_zones"] = zones.most_common(6)

    # objectives (facts)
    obj = [team_objectives(con, r["game_id"], r["team_id"]) for r in rows]
    bobj = [team_objectives(con, r["game_id"], r["team_id"]) for r in base_rows]
    out["first_epic_kind"] = Counter(o["first_epic_kind"] for o in obj if o["first_epic_kind"]).most_common()
    out["first_drake_of_game"] = rate(sum(1 for o in obj if o["first_drake_ours"]), sum(1 for o in obj if o["first_drake_ours"] is not None),
                                      (sum(1 for o in bobj if o["first_drake_ours"]), sum(1 for o in bobj if o["first_drake_ours"] is not None)))
    out["grubs_majority"] = rate(sum(1 for o in obj if o["grubs_majority"]), sum(1 for o in obj if o["grubs_majority"] is not None),
                                 (sum(1 for o in bobj if o["grubs_majority"]), sum(1 for o in bobj if o["grubs_majority"] is not None)))
    out["epic_lasthit_share"] = rate(sum(r["epic_lasthit_jg"] for r in rows), sum(r["epic_secured_team"] for r in rows))

    # gold vs opposing jungler (fact)
    out["jg_gold_diff_8"] = tstats([r["gold_diff_8"] for r in rows])
    out["jg_gold_diff_14"] = tstats([r["gold_diff_14"] for r in rows])
    out["ahead_at_14"] = rate(sum(1 for r in rows if (r["gold_diff_14"] or 0) > 0), sum(1 for r in rows if r["gold_diff_14"] is not None))

    champs = defaultdict(lambda: [0, 0])
    for r in rows:
        champs[r["champion"]][0] += 1
        champs[r["champion"]][1] += r["won"]
    out["champions"] = sorted(([c, g, w] for c, (g, w) in champs.items()), key=lambda x: -x[1])[:8]
    return out


# ------------------------------------------------------------------ recommendations

def recommendations(p):
    """Rule table → advice. Each rule fires only on reportable (n >= MIN_N) numbers and states its evidence."""
    recs = []

    def add(title, advice, evidence, strength, based_on=()):
        recs.append({"title": title, "advice": advice, "evidence": evidence, "strength": strength,
                     "source": "derived" if set(based_on) - {"A8"} else "event", "assumptions": list(based_on)})

    inv = p["invade_any"]
    if inv.get("notable") and inv["direction"] == "higher":
        common = Counter()
        for side in ("blue", "red"):
            for camp, n in p[f"start_{side}"]["camps"]:
                if camp.startswith("enemy"):
                    common[camp.removeprefix("enemy ")] += n
        top = common.most_common(1)
        add("Expect an early invade",
            "Ward your jungle entrances before ~1:15 and don't start alone on the side they invade"
            + (f" (most often your {top[0][0]})" if top else "") + ". If your level 1–3 is stronger, hold that camp with "
            "lanes nearby; if weaker, start on the opposite side and take their camps on the other side of the map.",
            f"Enemy camp taken in the first clear in {pct(inv)} of games vs {inv['baseline']['rate']:.0%} for opponents "
            f"(95% CI {inv['ci'][0]:.0%}–{inv['ci'][1]:.0%}).", "strong", ["A2", "A3", "A8"])

    for side in ("blue", "red"):
        st = p[f"start_{side}"]
        ts = st["top_side_start"]
        if st["n"] < MIN_N:
            continue
        top_rate = ts["rate"] or 0
        if not (top_rate >= 0.7 or top_rate <= 0.3):
            continue
        start_half = "top" if top_rate >= 0.7 else "bot"
        k = ts["k"] if start_half == "top" else ts["n"] - ts["k"]
        fin = dict(p[f"finish_{side}"])
        fin_half = max(fin, key=fin.get) if fin else None
        scut = dict(p[f"scuttle_{side}"])
        scut_half = max(scut, key=scut.get) if scut else None
        st_t = p[f"scuttle_time_{side}"]
        camps = ", ".join(f"{c} {n}" for c, n in st["camps"][:3])
        add(f"{side.capitalize()} side: starts {start_half} side",
            f"When they're on {side} side, expect a {start_half}-side start ({camps})"
            + (f", the clear ending {fin_half.lower()} side" if fin_half and fin[fin_half] / ts["n"] >= 0.65
               else "; where the clear ends varies")
            + "."
            + (f" Their first scuttle is usually {scut_half.lower()} side (median {mmss(st_t.get('median'))}): contest it or "
               f"ward that river, and treat the {'bot' if scut_half == 'Top' else 'top'} side as the safer side to push early."
               if scut_half and scut[scut_half] / max(sum(scut.values()), 1) >= 0.65 else ""),
            f"{start_half}-side start {k}/{ts['n']} on {side} (95% CI {ts['ci'][0]:.0%}–{ts['ci'][1]:.0%} for top-side); "
            f"clear finished {fin_half} in {fin.get(fin_half, 0)}/{ts['n']}; first scuttle {scut_half} in {scut.get(scut_half, 0)}/{sum(scut.values())}.",
            "strong" if (top_rate >= 0.8 or top_rate <= 0.2) else "moderate", ["A2", "A3", "A7"])

    gb = p["gank_before_clear_done"]
    fc = p["full_clear_5plus"]
    if gb["reportable"] and gb.get("direction") == "higher":
        add("Early gank before finishing the clear",
            f"Lanes should respect a gank before ~{mmss(p['first_gank_time'].get('p25'))}–{mmss(p['first_gank_time'].get('median'))}; "
            "ward river by 2:30 on the side their clear ends.",
            f"Ganked before finishing the first clear in {pct(gb)} vs {gb['baseline']['rate']:.0%} for opponents.", "strong",
            ["A2", "A3", "A4", "A8"])
    elif fc.get("notable") and fc["direction"] == "higher":
        add("Full-clear tendency",
            f"Lanes can play forward until their first back (~{mmss(p['first_back'].get('median'))}). Use that window for lane "
            "priority and to contest the scuttle on the side their clear ends.",
            f"5+ camps without a gank in {pct(fc)} (opponents {fc['baseline']['rate']:.0%}).", "strong", ["A2", "A3", "A4", "A8"])

    lanes = p["pre8_gank_lanes"]
    tot = lanes["Top"]["n"]
    if tot >= MIN_N:
        lane, r = max(lanes.items(), key=lambda kv: kv[1]["rate"] or 0)
        if r.get("notable") and r["direction"] == "higher":
            add(f"Early ganks go {lane}",
                f"Your {lane.lower()} laner should track them before 8:00 (ward their side's river/tri-brush around their first gank "
                f"time, median {mmss(p['first_gank_time'].get('median'))}).",
                f"{lane}: {r['k']}/{tot} of their ganks before 8:00 ({r['rate']:.0%}, 95% CI {r['ci'][0]:.0%}–{r['ci'][1]:.0%}) "
                f"vs {r['baseline']['rate']:.0%} for opponents.", "moderate", ["A4", "A1", "A8"])

    fd, gm = p["first_drake_of_game"], p["grubs_majority"]
    if fd.get("notable") or gm.get("notable"):
        pref = "drake" if (fd["rate"] or 0) > (gm["rate"] or 0) + 0.1 else "grubs" if (gm["rate"] or 0) > (fd["rate"] or 0) + 0.1 else None
        if pref:
            add(f"Objective priority: {pref}",
                f"Expect their early setups around {'dragon' if pref == 'drake' else 'void grubs'}; trade the opposite objective "
                "or set vision 60–90 s before it spawns.",
                f"First drake of the game {pct(fd)} (opponents {fd['baseline']['rate']:.0%}); majority of early grubs {pct(gm)}. "
                "Team-level result: partly reflects how often this team wins, not only jungle choices.", "moderate", ["A8"])

    if p["control_ward_zones"]:
        z, n = p["control_ward_zones"][0]
        add("Where their jungler's control wards go",
            f"Sweep {z} before contesting nearby objectives.",
            f"{n} of their jungler's control wards in this zone across {p['games']} games "
            f"({p['control_wards_per_game']} per game; opponents {p['control_wards_per_game_baseline']}).", "info", ["A6", "A7"])
    return recs


# ------------------------------------------------------------------ output

def build(con, team_name, team_id=None, player_id=None):
    """Jungle profile for a team (all its junglers) or, with `player_id`, for one jungler across ALL of their games
    (any team): jungle habits are mostly personal (docs/jungle-analyzer.md), so scouting profiles the current jungler.
    Baseline = the opposing junglers in the same games either way."""
    tid = team_id or team_id_for(con, team_name)
    if player_id:
        rows = _rows(con, "j.player_id = ?", (player_id,))
        base = _rows(con, "j.player_id != ? AND j.game_id IN (SELECT game_id FROM jg_game WHERE player_id = ?)",
                     (player_id, player_id))
    else:
        rows = _rows(con, "j.team_id = ?", (tid,))
        base = _rows(con, "j.team_id != ? AND j.game_id IN (SELECT game_id FROM jg_game WHERE team_id = ?)", (tid, tid))
    eras = {"all": lambda r: True, "2025 (patch 15)": lambda r: r["patch"].startswith("15."),
            "2026 (patch 16)": lambda r: r["patch"].startswith("16.")}
    prof = {"team": team_name, "team_id": tid,
            "junglers": Counter(r["player_name"] for r in rows).most_common(),
            "date_range": [rows[0]["game_date"], rows[-1]["game_date"]] if rows else None,
            "player_id": player_id,
            "baseline": "opposing junglers in the same games",
            "feature_version": rows[0]["feature_version"] if rows else None,
            "metric_sources": {k: {"source": v[0], "assumptions": v[1]} for k, v in METRIC_SOURCES.items()},
            "assumptions": _assumptions(), "eras": {}}
    for name, f in eras.items():
        rs, bs = [r for r in rows if f(r)], [r for r in base if f(r)]
        if rs:
            sec = section(con, rs, bs)
            for key, (src, ass) in METRIC_SOURCES.items():
                v = sec.get(key)
                targets = list(v.values()) if key == "pre8_gank_lanes" and v else [v]
                for tgt in targets:
                    if isinstance(tgt, dict):
                        tgt["source"], tgt["assumptions"] = src, ass
            sec["recommendations"] = recommendations(sec) if len(rs) >= MIN_N else []
            prof["eras"][name] = sec
    out = paths.OUT / "profiles"
    out.mkdir(parents=True, exist_ok=True)
    who = team_name if not player_id else f"jungle-{rows[0]['player_name'].strip() if rows else player_id}"
    slug = re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-")
    (out / f"{slug}.json").write_text(json.dumps(prof, indent=1, default=str), encoding="utf-8")
    md = to_markdown(prof)
    (out / f"{slug}.md").write_text(md, encoding="utf-8")
    return prof, md


def _assumptions():
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    out = []
    for aid, (name, text, acc_key) in ASSUMPTIONS.items():
        a = acc.get(acc_key) if acc_key else None
        measured = None
        if acc_key == "camp_clear" and a:
            measured = f"precision {a['precision']:.0%}, recall {a['recall']:.0%} ({a['test']})"
        elif acc_key == "gank_recall" and a:
            measured = f"recall {a['recall']:.0%}: {a['hit']}/{a['total']} ({a['test']}); precision not measurable"
        elif acc_key == "mid_roam_recall" and a:
            measured = f"recall {a['recall']:.0%}: {a['hit']}/{a['total']} ({a['test']}); precision not measurable"
        elif acc_key == "role_heuristic" and a:
            measured = f"{a['agree']}/{a['total']} = {a['rate']:.1%} ({a['test']})"
        elif acc_key == "support_roam_recall" and a:
            measured = f"{a['recall']:.0%} of far-from-lane takedowns fall in a detected trip ({a['hit']}/{a['total']})"
        elif acc_key == "top_teleport" and a:
            measured = (f"{a['Top']['per_game']} per game for top laners vs {a['Jungle']['per_game']} (junglers) and "
                        f"{a['Bot']['per_game']} (bot laners), who don't take Teleport: ~{a['est_false_share']:.0%} "
                        f"may not be Teleports ({a['test']})")
        elif acc_key == "cs_from_gold" and a:
            measured = (f"off by {a['mae']} CS on average; leads of 5+ point at the right player in "
                        f"{a['lead_right_side']}/{a['lead_called']} lanes ({a['test']})")
        out.append({"id": aid, "name": name, "assumption": text, "measured_accuracy": measured})
    return out


# Plain-language versions of ASSUMPTIONS for the web app's tooltips (coach-facing: no jargon, no thresholds beyond
# what a coach needs). The full method text stays in ASSUMPTIONS and the docs. Keep both in sync when a rule changes.
PLAIN = {
    "A1": ("How roles are worked out",
           "GRID doesn't record roles, so fogline works them out. From 2026, every player carries a role item (Top, "
           "Jungle, Mid or Support Quest; the bot laner is the one without). For 2025 games, before those items existed, "
           "the role comes from where the player spends the early game and how much they farm."),
    "A2": ("How jungle camps are counted",
           "GRID doesn't log small jungle camps. A camp counts as cleared when the jungler stands at it and earns its "
           "gold, or stays there for 8 seconds or more."),
    "A3": ("How the first clear is read",
           "The first clear is every camp taken from the start until the first gank, the second round of camps, or "
           "5:30. An invade = an enemy camp in it; a full clear = 5 or more camps with no gank."),
    "A4": ("How ganks are found",
           "A gank = the jungler steps into a lane next to an enemy laner between 2:30 and 15:00. Whether a gank was "
           "planned can't be told from the data."),
    "A5": ("How recalls are found", "A recall = the player shows up in their base without having just died."),
    "A6": ("How Control Wards are placed",
           "GRID doesn't log ward placements. When a Control Ward leaves a player's inventory outside their base, it "
           "counts as placed where the player was standing (within a few steps). Other ward types aren't in the data."),
    "A7": ("Map area names", "Area names (river, raptors, bot lane, …) are approximate zones on the map."),
    "A8": ("Who 'opponents' are",
           "'Opponents' = the junglers this player or team faced in the same games, not the whole league."),
    "A9": ("Time spent in an area",
           "Positions are only known when something happens in the game (about every 2 seconds). In between, a player "
           "is assumed to stay where they were seen for up to 20 seconds. Time spent dead isn't counted."),
    "A10": ("Who was at an objective", "'There' = alive and close to where the objective died."),
    "A11": ("What counts as a roam",
            "A roam = the mid leaves lane, well past their own jungle camps, between 1:30 and 14:00 for at least 8 "
            "seconds. Longer trips where a teammate holds mid count as a lane swap, not a roam."),
    "A12": ("Who moves first",
            "Who got to an objective first = which mid arrived near it first, from a minute before it spawned. Forward "
            "position = how far up the lane the mid stands compared with the lane opponent. There's no minion data, so "
            "this is read from movement, not from who pushed the wave."),
    "A14": ("Objective setup",
            "'At the objective' = alive and close to the pit, from 90 seconds before it spawns; walking past and leaving "
            "again doesn't count. 'In position' = there, and still there, when it spawns. Positions are known about every 2 seconds, so arrival times are approximate. "
            "Atakhan (2025 games only; it was removed in 2026): its pit isn't in the data, so it's placed on the river where Atakhan died, at the spot junglers usually kill it."),
    "A13": ("Mid and jungler together",
            "'Together' = the mid is out of lane and next to their jungler for 5 seconds or more. Being close isn't proof "
            "of a planned play."),
    "A15": ("Who laned bot",
            "Bot lane = the stretch between the two bot outer towers. A duo counts as laning bot when the bot laner "
            "spends most of 1:30-6:00 there; lane swaps are left out. 'Forward' = how often the bot laner stands past "
            "the middle of the lane. There's no minion data, so this is where players stand, not where the wave is."),
    "A16": ("CS estimated from gold",
            "GRID gives exact CS only around 6:30. At 3:00, CS is estimated from the gold a player earned, leaving out "
            "gold from kills, assists, towers and plates. It's only shown as ahead by 5+, even, or behind by 5+."),
    "A17": ("How the first back is found",
            "First back = the first time the player buys something after 1:30. That's when they reached the shop, not "
            "when they started recalling."),
    "A18": ("Bot duo at the drake",
            "'At the drake' = the bot laner and support are both alive and close to the pit, from 90 seconds before it "
            "spawns; walking past and leaving again doesn't count."),
    "A19": ("Who laned top",
            "Top lane = the stretch between the two top outer towers. A top laner counts as laning top when he "
            "spends most of 1:30-6:00 there; lane swaps are left out. 'Forward' = how often he stands past the middle "
            "of the lane. There's no minion data, so this is where players stand, not where the wave is."),
    "A20": ("How Teleports are found",
            "GRID doesn't record summoner spells. A Teleport is a jump across the map faster than any walk or dash "
            "that doesn't land in base. A few long-range ultimates look the same. Checked by running the same rule "
            "on junglers and bot laners, who don't take Teleport."),
    "A21": ("Side-lane time",
            "From 14:00 to 25:00: how much of the time he's in a side lane, alone there (no teammate close), or "
            "grouped with two or more teammates. Where he stands, not why."),
    "A22": ("How support roams are found",
            "A trip = the support leaves bot lane for 8 seconds or more before 14:00. Trips to drake or bot river are "
            "counted apart; the rest (mid, top, the jungles) are roams. Checked against kills: almost every takedown "
            "he's in far from bot lane happens during a detected trip. Whether a trip was planned can't be checked."),
    "A23": ("Caught alone",
            "He died before 14:00 with no teammate close by. It says nobody was near, not why he was there."),
    "A24": ("Possible objective steal",
            "His jungler took the last hit while the other team's jungler was at the pit and his team was clearly "
            "outnumbered there. There's no Smite data, so it's a likely steal, not a confirmed one."),
    "A25": ("Contest or trade",
            "Based on how many more players his team has at the objective when it dies, compared with other teams in "
            "wins and in losses, and on their Control Wards there. Only habits that repeat from game to game are used; "
            "who wins Smite fights couldn't be measured reliably."),
    "A26": ("Teamfights",
            "A fight is two or more kills close together in time and place with at least three players from each "
            "team there; smaller ones are skirmishes. Who was there comes from positions sampled every few seconds, "
            "so a late arrival can be missed. Fights where nobody died aren't counted."),
    "A27": ("Ults used",
            "GRID records only ultimate casts. Repeat casts of one ult (Ahri's dashes, Jhin's shots, Annie's Tibbers "
            "commands) count as one use; Jayce, Nidalee and Elise form swaps aren't ults; Corki, Anivia, Karma, "
            "LeBlanc and Sylas cast R too often to tell when it's held."),
    "A28": ("Fight advantage",
            "Who was better set up when the fight started: players there, ults likely ready (estimated: the feed has no "
            "cooldowns), Control Wards placed nearby in the last 3 minutes, and gold. No health, stealth wards or Flash."),
    "S1": ("Why a team does better on one side",
           "A pattern helps explain a side gap when it happens more on the stronger side and comes with more wins. The "
           "points are approximate, and it's correlation, not cause."),
}


def _plain_measured(acc_key, acc):
    """Measured accuracy in coach language, or None."""
    a = acc.get(acc_key) if acc_key else None
    if not a:
        return None
    if acc_key == "role_heuristic":
        return (f"Checked: the 2025 method gives the same role as the role items for {a['rate']:.1%} of players "
                f"({a['agree']:,} of {a['total']:,}).")
    if acc_key == "camp_clear":
        return (f"Checked: right about {round(a['precision'] * 10)} times in 10, tested on scuttle crabs (the one camp "
                "GRID does log).")
    if acc_key == "gank_recall":
        return (f"Checked: catches {a['recall']:.0%} of the kills a jungler takes part in on laners; the rest are mostly "
                "river fights. How many detected ganks were planned can't be checked.")
    if acc_key == "cs_from_gold":
        return (f"Checked against GRID's exact CS at ~6:30: off by about {round(a['mae'])} CS on average. When it says "
                f"one bot laner is 5+ CS ahead, the right player is ahead {a['lead_right_side']} times out of "
                f"{a['lead_called']}.")
    if acc_key == "support_roam_recall":
        return (f"Checked: {a['recall']:.0%} of the takedowns he's in far from bot lane before 14:00 happen during a "
                "detected trip. Whether each trip was planned can't be checked.")
    if acc_key == "top_teleport":
        return (f"Checked: the same rule finds {a['Top']['per_game']:.2f} per game for top laners but only "
                f"{a['Jungle']['per_game']:.2f} for junglers and {a['Bot']['per_game']:.2f} for bot laners, who don't "
                f"take Teleport, so about {a['est_false_share']:.0%} of detected Teleports may be something else.")
    if acc_key == "mid_roam_recall":
        return (f"Checked: {a['recall']:.0%} of mid kills far from mid lane happen during a detected roam. Whether each "
                "roam was planned can't be checked.")
    return None


def web_assumptions(ids=None):
    """Assumptions for the web app: `text` = plain summary (shown in tooltips), `detail` = full method text,
    `measuredAccuracy` = plain-language check result. `ids` limits the list (None = all)."""
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    out = []
    for aid, (name, text, acc_key) in ASSUMPTIONS.items():
        if ids is not None and aid not in ids:
            continue
        plain_name, plain = PLAIN.get(aid, (name, text))
        out.append({"id": aid, "name": plain_name, "text": plain, "detail": text,
                    "measuredAccuracy": _plain_measured(acc_key, acc)})
    return out


def to_markdown(p):
    L = [f"# Jungle scouting profile: {p['team']}\n",
         f"Junglers: {', '.join(f'{n} ({g})' for n, g in p['junglers'])} · {p['date_range'][0]} → {p['date_range'][1]} · "
         f"features v{p['feature_version']}\n",
         "> **How to read this.** Values marked **event** are recorded directly by GRID. Values marked **derived** are "
         "inferred from positions, gold and timing under the assumptions listed at the end (A1–A8); treat them as "
         "strong indications, not certainties. Rates show k/n and a 95% interval; **notable** means the interval "
         f"excludes the opponents' rate. Nothing with n < {MIN_N} is called a tendency.\n"]
    for era, s in p["eras"].items():
        L.append(f"\n## {era} — {s['games']} games (pathing from {s.get('path_games', 0)}) · win {pct(s['win'])}\n")
        if s.get("recommendations"):
            L.append("### Recommendations\n")
            for r in s["recommendations"]:
                basis = ("event data" + (" vs baseline (A8)" if r["assumptions"] else "")) if r["source"] == "event" \
                    else "derived: " + ", ".join(r["assumptions"])
                L.append(f"- **{r['title']}** _({r['strength']}; {basis})_ — {r['advice']}  \n  Evidence: {r['evidence']}")
            L.append("")

        def row(label, r):
            b = r.get("baseline")
            note = " **notable " + r["direction"] + "**" if r.get("notable") else ("" if r["reportable"] else " _(small n)_")
            src = "event" if r.get("source") == "event" else "derived (" + ", ".join(r.get("assumptions", [])) + ")"
            return (f"| {label} | {src} | {pct(r)} | {r['ci'][0]:.0%}–{r['ci'][1]:.0%} | "
                    f"{'' if not b else f'{b['rate']:.0%} ({b['k']}/{b['n']})'} |{note} |")
        L.append("### Tendencies vs baseline\n\n| Metric | Source | Team | 95% CI | Opponents | |\n|---|---|---|---|---|---|")
        for label, key in (("Invades (≥1 enemy camp in first clear)", "invade_any"), ("Invades (≥2 enemy camps)", "invade_2plus"),
                           ("Ganks before finishing first clear", "gank_before_clear_done"), ("Full clear (≥5 camps, no gank)", "full_clear_5plus"),
                           ("Share of the game's two first scuttles", "first_scuttles_share"), ("Ganks at least once before 8:00", "gank_pre8_any"),
                           ("First drake of the game", "first_drake_of_game"), ("Majority of early void grubs", "grubs_majority")):
            L.append(row(label, s[key]))
        for lane in ("Top", "Mid", "Bot"):
            L.append(row(f"Share of pre-8:00 ganks → {lane}", s["pre8_gank_lanes"][lane]))
        L.append("")
        L.append(f"- First gank: median {mmss(s['first_gank_time'].get('median'))} (IQR {mmss(s['first_gank_time'].get('p25'))}–"
                 f"{mmss(s['first_gank_time'].get('p75'))}, n={s['first_gank_time']['n']}); opponents median {mmss(s['first_gank_time_baseline'].get('median'))}")
        L.append(f"- First back: median {mmss(s['first_back'].get('median'))}; opponents {mmss(s['first_back_baseline'].get('median'))}")
        L.append(f"- Pre-8:00 ganks per game: {s['pre8_ganks_per_game']} (opponents {s['pre8_ganks_per_game_baseline']}); "
                 f"pre-15:00 ganks with a kill: {pct(s['gank_kill_rate_pre15'])}")
        for side in ("blue", "red"):
            st = s[f"start_{side}"]
            L.append(f"- **{side.capitalize()} side** (n={st['n']}): starts " + ", ".join(f"{c} {k}" for c, k in st["camps"][:4])
                     + f" · top-side start {pct(st['top_side_start'])} · finishes clear on " + ", ".join(f"{h} {k}" for h, k in s[f'finish_{side}'])
                     + " · common openings: " + "; ".join(f"`{o}` ×{k}" for o, k in s[f'opening_{side}'])
                     + " · first scuttle: " + ", ".join(f"{h} {k}" for h, k in s[f'scuttle_{side}']))
        L.append(f"- Control wards/game: {s['control_wards_per_game']} (opponents {s['control_wards_per_game_baseline']}); "
                 "top zones: " + ", ".join(f"{z} {k}" for z, k in s["control_ward_zones"]))
        L.append(f"- Team's first epic monster: " + ", ".join(f"{k} {v}" for k, v in s["first_epic_kind"])
                 + f" · jungler last-hit share of epics: {pct(s['epic_lasthit_share'])}")
        L.append(f"- Jungler gold vs opposing jungler: @8 median {s['jg_gold_diff_8'].get('median')}, @14 median "
                 f"{s['jg_gold_diff_14'].get('median')}; ahead at 14 in {pct(s['ahead_at_14'])}")
        L.append("- Champions (games, wins): " + ", ".join(f"{c} {g}/{w}" for c, g, w in s["champions"]))
    L.append("\n## Assumptions behind derived values\n")
    for a in p["assumptions"]:
        L.append(f"- **{a['id']} {a['name']}.** {a['assumption']}"
                 + (f"  \n  _Measured:_ {a['measured_accuracy']}" if a["measured_accuracy"] else "  \n  _Measured:_ no independent check available"))
    return "\n".join(L) + "\n"
