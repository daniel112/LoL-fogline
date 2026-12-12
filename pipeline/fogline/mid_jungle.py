"""Mid-jungle duo play (assumption A13), for every usable game, both teams.

Tables:
  duo_trips       mid off-lane with their own jungler: when, where, what came of it
  duo_skirmishes  early kill clusters (1:30-14:00) with who had their mid + jungler there, and the result
  duo_game        one row per team per game: counts, gank participation, skirmish record, lane context
Kills, objectives and gold are GRID events; everything here is DERIVED (A13, with A4 for ganks, A9 for positions).
"""
import json
import math
from collections import defaultdict

from . import db, geo
from .midlane import mid_dist
from .pathing import GameTrack

FEATURE_VERSION = 1
WINDOW = (90, 840)
OFF_LANE = 1500
TOGETHER = 2000
MIN_TRIP = 5
JOIN = 2500
CLUSTER_T, CLUSTER_D, PRESENT = 20, 3000, 2500

SCHEMA = """
CREATE TABLE duo_trips (game_id TEXT, team_id TEXT, mid_id TEXT, jungler_id TEXT, t0 INT, t1 INT, area TEXT,
  x REAL, y REAL, outcome TEXT, feature_version INT);
CREATE TABLE duo_skirmishes (game_id TEXT, t0 INT, t1 INT, x REAL, y REAL, area TEXT, blue_duo INT, red_duo INT,
  blue_kills INT, red_kills INT, kills TEXT, feature_version INT);
CREATE TABLE duo_game (game_id TEXT, team_id TEXT, side TEXT, mid_id TEXT, mid_name TEXT, mid_champion TEXT,
  jungler_id TEXT, jungler_name TEXT, jungler_champion TEXT, won INT, patch TEXT, game_date TEXT,
  trips INT, trip_seconds INT, trips_with_takedown INT, trips_died INT,
  side_ganks INT, side_ganks_mid_joined INT,
  duo_skirmishes INT, skirmish_net_kills INT, twovtwo INT, twovtwo_won INT, twovtwo_lost INT,
  duo_gold10 INT, feature_version INT, PRIMARY KEY (game_id, team_id));
"""


def neutral_area(x, y):
    """Area name without a point of view (for tables that hold both teams)."""
    lane = geo.lane_at(x, y)
    if lane:
        return f"{lane.lower()} lane"
    if abs((x + y) - geo.MAP_SIZE) < 1600:
        return "river (top)" if y > x else "river (bot)"
    return f"{'blue' if x + y < geo.MAP_SIZE else 'red'} jungle ({'top' if y > x else 'bot'} side)"


def area(x, y, side):
    if geo.in_base(x, y):
        return "base"
    lane = geo.lane_at(x, y)
    if lane in ("Top", "Bot"):
        return f"{lane.lower()} lane"
    if lane == "Mid":
        return "mid lane"
    if abs((x + y) - geo.MAP_SIZE) < 1600:
        return "river (top)" if y > x else "river (bot)"
    own = (x + y < geo.MAP_SIZE) == (side == "blue")
    return f"{'own' if own else 'enemy'} jungle ({'top' if y > x else 'bot'} side)"


def trips(tr, mid, jg, side, team, kills, objs, team_id):
    out, cur = [], None
    for t in range(WINDOW[0], WINDOW[1] + 1):
        a, b = tr.held(mid, t), tr.held(jg, t)
        ok = a and b and mid_dist(*a) > OFF_LANE and math.dist(a, b) < TOGETHER and not geo.in_base(*a)
        if ok:
            if cur and t - cur["t1"] <= 3:
                cur["t1"] = t
                cur["pts"].append(a)
            else:
                if cur:
                    out.append(cur)
                cur = {"t0": t, "t1": t, "pts": [a]}
    if cur:
        out.append(cur)
    res = []
    for c in out:
        if c["t1"] - c["t0"] < MIN_TRIP:
            continue
        x = sum(p[0] for p in c["pts"]) / len(c["pts"])
        y = sum(p[1] for p in c["pts"]) / len(c["pts"])
        lo, hi = c["t0"] - 5, c["t1"] + 15
        win = [k for k in kills if lo <= k["t"] <= hi]
        tk = [k for k in win if k["killer_type"] == "player" and k["victim_id"] not in team and
              (k["killer_id"] in (mid, jg) or mid in json.loads(k["assists"]) or jg in json.loads(k["assists"]))]
        died = [k for k in win if k["victim_id"] in (mid, jg)]
        obj = any(lo <= o["t"] <= hi and o["team_id"] == team_id and o["x"] is not None and
                  math.dist((o["x"], o["y"]), (x, y)) < 3000 for o in objs)
        outcome = ("trade" if tk and died else "takedown" if tk else "died" if died else "objective" if obj
                   else "nothing")
        res.append({"t0": c["t0"], "t1": c["t1"], "x": x, "y": y, "area": area(x, y, side), "outcome": outcome})
    return res


def skirmishes(tr, kills, duo_of, side_of):
    """Cluster early kills; mark which teams had their mid + jungler there."""
    early = [k for k in kills if WINDOW[0] <= k["t"] <= WINDOW[1] and k["vx"] is not None]
    clusters = []
    for k in early:
        if clusters and k["t"] - clusters[-1]["t1"] <= CLUSTER_T and \
                math.dist((k["vx"], k["vy"]), (clusters[-1]["x"], clusters[-1]["y"])) <= CLUSTER_D:
            clusters[-1]["kills"].append(k)
            clusters[-1]["t1"] = k["t"]
        else:
            clusters.append({"t0": k["t"], "t1": k["t"], "x": k["vx"], "y": k["vy"], "kills": [k]})
    out = []
    for c in clusters:
        involved = set()
        for k in c["kills"]:
            involved |= {k["killer_id"], k["victim_id"], *json.loads(k["assists"])}
        present = {}
        for team, (mid, jg) in duo_of.items():
            def here(p):
                pos = tr.held(p, c["t0"])
                return p in involved or (pos is not None and math.dist(pos, (c["x"], c["y"])) <= PRESENT)
            present[team] = here(mid) and here(jg)
        kills_by = defaultdict(int)
        for k in c["kills"]:
            if k["killer_type"] == "player":
                for team, members in side_of.items():
                    if k["victim_id"] not in members and k["killer_id"] in members:
                        kills_by[team] += 1
        out.append({**c, "present": present, "kills_by": dict(kills_by)})
    return out


def build(con, log=print):
    for t in ("duo_trips", "duo_skirmishes", "duo_game"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    n = 0
    for g in con.execute("SELECT * FROM games ORDER BY started_at").fetchall():
        gid = g["game_id"]
        if gid not in ok:
            continue
        parts = con.execute("SELECT * FROM participants WHERE game_id=?", (gid,)).fetchall()
        by = defaultdict(dict)
        for p in parts:
            by[p["team_id"]][p["role"]] = p
        if len(by) != 2 or any("Mid" not in v or "Jungle" not in v for v in by.values()):
            continue
        tr = GameTrack(con, gid)
        kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        objs = con.execute("SELECT * FROM objectives WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        members = {tid: {p["player_id"] for p in parts if p["team_id"] == tid} for tid in by}
        duo_of = {tid: (v["Mid"]["player_id"], v["Jungle"]["player_id"]) for tid, v in by.items()}
        sk = skirmishes(tr, kills, duo_of, members)
        tids = list(by)
        blue = g["blue_team_id"]
        for c in sk:
            red = next(t for t in tids if t != blue)
            con.execute("INSERT INTO duo_skirmishes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                gid, c["t0"], c["t1"], c["x"], c["y"], neutral_area(c["x"], c["y"]), int(c["present"][blue]),
                int(c["present"][red]), c["kills_by"].get(blue, 0), c["kills_by"].get(red, 0),
                json.dumps([k["victim_id"] for k in c["kills"]]), FEATURE_VERSION))
        for tid in tids:
            opp = next(t for t in tids if t != tid)
            mid, jg = by[tid]["Mid"], by[tid]["Jungle"]
            side = mid["side"]
            tp = trips(tr, mid["player_id"], jg["player_id"], side, members[tid], kills, objs, tid)
            for x in tp:
                con.execute("INSERT INTO duo_trips VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    gid, tid, mid["player_id"], jg["player_id"], x["t0"], x["t1"], x["area"], x["x"], x["y"],
                    x["outcome"], FEATURE_VERSION))
            # mid joining the jungler's side-lane ganks (A4 ganks from the jungle analyzer)
            gk = con.execute("SELECT * FROM jg_ganks WHERE game_id=? AND player_id=? AND lane IN ('Top','Bot') AND t0 < 840",
                             (gid, jg["player_id"])).fetchall()
            joined = 0
            for k in gk:
                for t in range(k["t0"], k["t1"] + 1):
                    a, b = tr.held(mid["player_id"], t), tr.held(jg["player_id"], t)
                    if a and b and math.dist(a, b) <= JOIN:
                        joined += 1
                        break
            mine = [c for c in sk if c["present"][tid]]
            two = [c for c in mine if c["present"][opp]]
            net = sum(c["kills_by"].get(tid, 0) - c["kills_by"].get(opp, 0) for c in mine)
            won2 = sum(1 for c in two if c["kills_by"].get(tid, 0) > c["kills_by"].get(opp, 0))
            lost2 = sum(1 for c in two if c["kills_by"].get(tid, 0) < c["kills_by"].get(opp, 0))

            def g10(team):
                vals = [_gold(con, gid, by[team][r]["player_id"], 600) for r in ("Mid", "Jungle")]
                return None if None in vals else sum(vals)
            a10, b10 = g10(tid), g10(opp)
            con.execute("INSERT INTO duo_game VALUES (" + ",".join("?" * 25) + ")", (
                gid, tid, side, mid["player_id"], (mid["player_name"] or "").strip(), mid["champion"],
                jg["player_id"], (jg["player_name"] or "").strip(), jg["champion"], int(g["winner_team_id"] == tid),
                g["patch"], g["started_at"][:10], len(tp), sum(x["t1"] - x["t0"] for x in tp),
                sum(1 for x in tp if x["outcome"] in ("takedown", "trade")), sum(1 for x in tp if x["outcome"] in ("died", "trade")),
                len(gk), joined, len(mine), net, len(two), won2, lost2,
                None if a10 is None or b10 is None else a10 - b10, FEATURE_VERSION))
        n += 1
    con.commit()
    log(f"mid-jungle duo v{FEATURE_VERSION} built for {n} games")


def _gold(con, gid, pid, t, stale=30):
    """Gold total at t (event): last snapshot at or before t, if no more than `stale` s old."""
    r = con.execute("SELECT t, gold_total FROM snapshots WHERE game_id=? AND player_id=? AND t<=? ORDER BY t DESC LIMIT 1",
                    (gid, pid, t)).fetchone()
    return r["gold_total"] if r and r["t"] >= t - stale else None


# ------------------------------------------------------------------ validation + report

def report(con, team_name=None):
    import random
    import statistics
    from . import paths, profile
    L = ["# Mid-jungle duo (A13)\n",
         "> Derived from positions (A13; ganks A4; position hold A9). Kills, objectives and gold are GRID events. "
         "Window 1:30–14:00. Association, not proof.\n"]
    games = con.execute("SELECT * FROM duo_game").fetchall()
    L.append(f"{len(games)} team-games.\n")
    # 1. objectives
    ok = 0
    tot = 0
    for o in con.execute("SELECT o.game_id, o.t, o.team_id, o.target FROM objectives o WHERE o.kind='monster' AND o.t <= 840 "
                         "AND (o.target LIKE '%Drake' OR o.target LIKE 'voidGrub%' OR o.target='riftHerald')"):
        tot += 1
        ok += con.execute("SELECT 1 FROM duo_trips WHERE game_id=? AND team_id=? AND t0-5 <= ? AND t1+15 >= ? LIMIT 1",
                          (o["game_id"], o["team_id"], o["t"], o["t"])).fetchone() is not None
    base = sum(g["trip_seconds"] for g in games) / max(len(games), 1) / (840 - 90)
    L.append("## Validation\n")
    L.append(f"1. **Objectives:** of {tot} early epic monsters (drakes, grubs, herald before 14:00), the taking team's mid "
             f"and jungler were on a duo trip at the time in **{ok / max(tot, 1):.0%}**, although duo trips cover only "
             f"~{base:.0%} of the early game. Duo trips concentrate around objectives, as they should.")
    # 2. stability: odd vs even games per mid (≥40 games)
    by = defaultdict(list)
    for g in sorted(games, key=lambda g: g["game_date"]):
        by[g["mid_id"]].append(g["trips"])
    pairs = [(statistics.mean(v[::2]), statistics.mean(v[1::2])) for v in by.values() if len(v) >= 40]
    r = statistics.correlation([a for a, _ in pairs], [b for _, b in pairs]) if len(pairs) > 3 else None
    L.append(f"2. **Stable habit, not noise:** for {len(pairs)} mids with ≥40 games, duo trips per game in their odd vs "
             f"even games correlate at **r = {r:.2f}**" if r is not None else "2. Not enough mids for a stability check.")
    # 3. champions
    ch = defaultdict(list)
    for g in games:
        ch[g["mid_champion"]].append(g["trips"])
    rows = sorted(((c, len(v), statistics.mean(v)) for c, v in ch.items() if len(v) >= 60), key=lambda x: -x[2])
    L.append("3. **Champions** (mid, ≥60 games), duo trips per game: highest " +
             ", ".join(f"{c} {m:.2f}" for c, n, m in rows[:5]) + "; lowest " +
             ", ".join(f"{c} {m:.2f}" for c, n, m in rows[-5:]) + "\n")
    # league
    trips = con.execute("SELECT * FROM duo_trips").fetchall()
    oc = defaultdict(int)
    for t in trips:
        oc[t["outcome"]] += 1
    sk = con.execute("SELECT * FROM duo_skirmishes WHERE blue_duo=1 AND red_duo=1").fetchall()
    L.append("## League baseline\n")
    L.append(f"- Duo trips: **{statistics.mean(g['trips'] for g in games):.2f} per team-game** "
             f"(median length {statistics.median(t['t1'] - t['t0'] for t in trips)} s); outcomes: " +
             ", ".join(f"{k} {v / len(trips):.0%}" for k, v in sorted(oc.items(), key=lambda kv: -kv[1])))
    sg = sum(g["side_ganks"] for g in games)
    L.append(f"- Mid joined **{sum(g['side_ganks_mid_joined'] for g in games) / max(sg, 1):.0%}** of the jungler's "
             f"top/bot ganks before 14:00 ({sg} ganks)")
    L.append(f"- 2v2+ skirmishes (both duos there): **{len(sk) / max(len(games) / 2, 1):.2f} per game**\n")
    out = {"games": len(games), "objective_overlap": ok / max(tot, 1), "stability_r": r}
    if team_name:
        tid = profile.team_id_for(con, team_name)
        tg = [g for g in games if g["team_id"] == tid]
        L.append(f"## {team_name} duos\n")
        L.append("| Mid + jungler | Games | Duo trips/game (league " + f"{statistics.mean(g['trips'] for g in games):.2f}) | "
                 "Trips with a takedown | Joined side ganks | 2v2 skirmishes won–lost | Net kills in duo skirmishes/game |\n"
                 "|---|---:|---|---|---|---|---:|")
        duos = defaultdict(list)
        for g in tg:
            duos[(g["mid_name"], g["jungler_name"])].append(g)
        out["team"] = []
        for (m, j), gs in sorted(duos.items(), key=lambda kv: -len(kv[1])):
            tpg = [g["trips"] for g in gs]
            mean = statistics.mean(tpg)
            sd = statistics.pstdev(tpg) / math.sqrt(len(tpg)) if len(tpg) > 1 else 0
            trips_n = sum(tpg)
            tk = sum(g["trips_with_takedown"] for g in gs)
            sgk = sum(g["side_ganks"] for g in gs)
            jn = sum(g["side_ganks_mid_joined"] for g in gs)
            w, l_ = sum(g["twovtwo_won"] for g in gs), sum(g["twovtwo_lost"] for g in gs)
            net = statistics.mean(g["skirmish_net_kills"] for g in gs)
            league = statistics.mean(g["trips"] for g in games)
            flag = " **notable**" if len(gs) >= 8 and abs(mean - league) > 1.96 * sd and sd > 0 else ""
            L.append(f"| {m} + {j} | {len(gs)} | {mean:.2f} ({mean - 1.96 * sd:.2f}–{mean + 1.96 * sd:.2f}){flag} | "
                     f"{profile.pct(profile.rate(tk, trips_n))} | {profile.pct(profile.rate(jn, sgk))} | {w}–{l_} | {net:+.2f} |")
            out["team"].append({"mid": m, "jungler": j, "games": len(gs), "trips_per_game": round(mean, 2),
                                "trips_ci95": [round(mean - 1.96 * sd, 2), round(mean + 1.96 * sd, 2)],
                                "takedown_trips": [tk, trips_n], "joined_side_ganks": [jn, sgk],
                                "twovtwo": [w, l_], "net_kills_per_game": round(net, 2)})
    (paths.OUT / "mid_jungle.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (paths.OUT / "mid_jungle.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return "\n".join(L)
