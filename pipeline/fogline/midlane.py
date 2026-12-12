"""Mid lane roams (assumption A11), for every mid laner in every usable game.

Tables:
  mid_roams  one row per roam: when, where to, how it started (walk / fast move such as Teleport), what happened
             (kill with the mid involved, team kill, objective, mid died, nothing), lane gold change vs the lane
             opponent over the roam, and what the lane opponent did meanwhile
  mid_game   one row per mid per game: laning check, roam counts/timing/destinations, lane context
             (champions, pick order, gold at 10:00)
Facts used: positions, gold, kills, objectives, draft (GRID events). Everything in these tables is DERIVED (A11)
except the lane context columns, which are events (roles: A1).
"""
import bisect
import json
import math
import statistics
from collections import Counter

from . import db, geo

FEATURE_VERSION = 2
WINDOW = (90, 840)          # 1:30-14:00
AWAY = 3000                 # units from the mid lane centre line
BACK = 2000
SIDE = 5000                 # farthest point beyond this = reached a side area for sure
MIN_SECONDS = 8
MAX_GAP = 25
LANING_CHECK = (90, 360)    # mid must be near the mid lane at least half this time
FAST = 1500                 # units/s: Teleport, dashes, flashes chained
ROTATION_LONG = 90          # away this long = a lane rotation, not a roam
ROTATION_SIDE = 60          # ...or this long in a side lane while a teammate holds mid

SCHEMA = """
CREATE TABLE IF NOT EXISTS mid_roams (
  game_id TEXT, player_id TEXT, seq INT, t0 INT, t1 INT, destination TEXT, half TEXT, territory TEXT,
  far_x REAL, far_y REAL, far_dist INT, kind TEXT, start TEXT, outcome TEXT, takedowns INT, team_kills INT, died INT,
  objective TEXT, gold_delta INT, opponent TEXT, PRIMARY KEY (game_id, player_id, seq));
CREATE TABLE IF NOT EXISTS mid_game (
  game_id TEXT, player_id TEXT, player_name TEXT, team_id TEXT, side TEXT, champion TEXT, opponent_id TEXT,
  opponent_champion TEXT, picked_after_opponent INT, gold_diff10 INT, won INT, patch TEXT, game_date TEXT,
  laning_mid INT, near_mid_share REAL, max_gap INT, roams INT, roams_pre8 INT, first_roam_t INT,
  roams_top INT, roams_bot INT, roams_river INT, roams_with_takedown INT, roams_died INT, roam_gold_delta INT,
  rotations INT, first_rotation_t INT, feature_version INT, PRIMARY KEY (game_id, player_id));
"""


def mid_dist(x, y):
    return abs(x - y) / math.sqrt(2)


class Game:
    def __init__(self, con, gid):
        self.rows = {}
        for r in con.execute("SELECT player_id, t, x, y, gold_total FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.rows.setdefault(r["player_id"], []).append((r["t"], r["x"], r["y"], r["gold_total"]))
        self.ts = {p: [r[0] for r in v] for p, v in self.rows.items()}
        self.kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.dead = {}
        for k in self.kills:
            self.dead.setdefault(k["victim_id"], []).append((k["t"], k["t"] + (k["respawn_s"] or 10)))
        self.objs = con.execute("SELECT * FROM objectives WHERE game_id=? AND kind IN ('monster','structure') ORDER BY t",
                                (gid,)).fetchall()

    def dead_at(self, pid, t, pad=0):
        return any(a <= t < b + pad for a, b in self.dead.get(pid, []))

    def gold(self, pid, t, stale=30):
        ts = self.ts.get(pid, [])
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or t - ts[i] > stale:
            return None
        return self.rows[pid][i][3]

    def samples(self, pid, lo, hi):
        return [r for r in self.rows.get(pid, []) if lo <= r[0] <= hi]


def destination(x, y, side):
    lane = geo.lane_at(x, y)
    if lane in ("Top", "Bot"):
        return f"{lane} lane", lane.lower()
    for name, (px, py) in geo.PITS.items():
        if math.dist((x, y), (px, py)) < 1500:
            return name, "top" if "Baron" in name else "bot"
    for name, (px, py) in geo.SCUTTLES.items():
        if math.dist((x, y), (px, py)) < 1500:
            return ("Top river" if "Top" in name else "Bot river"), "top" if "Top" in name else "bot"
    half = "top" if y > x else "bot"
    mine = (x + y < geo.MAP_SIZE) == (side == "blue")
    return f"{'own' if mine else 'enemy'} jungle ({half} side)", half


def territory(x, y, side):
    return "own half" if (x + y < geo.MAP_SIZE) == (side == "blue") else "enemy half"


def find_roams(g, pid, side, team, opp_pid, team_id):
    rows = [r for r in g.samples(pid, *WINDOW)]
    roams, cur, prev = [], None, None
    for t, x, y, _ in rows:
        dead = g.dead_at(pid, t, pad=5)
        if dead or geo.in_base(x, y):
            if cur:
                cur["end_reason"] = "died" if dead else "base"
                roams.append(cur)
                cur = None
            prev = (t, x, y)
            continue
        d = mid_dist(x, y)
        if cur and t - cur["t1"] > MAX_GAP:
            roams.append(cur)
            cur = None
        if d > AWAY:
            if not cur:
                fast = prev and math.dist((x, y), prev[1:]) / max(t - prev[0], 1) > FAST
                cur = {"t0": t, "t1": t, "far": (x, y, d), "start": "fast move (e.g. Teleport)" if fast else "walked"}
            else:
                cur["t1"] = t
                if d > cur["far"][2]:
                    cur["far"] = (x, y, d)
        elif cur and d < BACK:
            roams.append(cur)
            cur = None
        elif cur:
            cur["t1"] = t
        prev = (t, x, y)
    if cur:
        roams.append(cur)
    roams = [r for r in roams if r["t1"] - r["t0"] >= MIN_SECONDS or r["far"][2] > SIDE]
    out = []
    for r in roams:
        x, y, d = r["far"]
        dest, half = destination(x, y, side)
        lo, hi = r["t0"] - 5, r["t1"] + 15
        win = [k for k in g.kills if lo <= k["t"] <= hi]
        team_kills = [k for k in win if k["killer_type"] == "player" and k["killer_id"] in team and k["victim_id"] not in team]
        takedowns = [k for k in team_kills if k["killer_id"] == pid or pid in json.loads(k["assists"])]
        died = any(k["victim_id"] == pid for k in win)
        obj = next((o for o in g.objs if lo <= o["t"] <= hi and o["team_id"] == team_id
                    and o["x"] is not None and math.dist((o["x"], o["y"]), (x, y)) < 2500), None)
        outcome = ("takedown" if takedowns else "team kill" if team_kills else
                   "objective" if obj else "died" if died else "no kill or objective")
        if died and takedowns:
            outcome = "trade"
        a0, b0 = g.gold(pid, r["t0"]), g.gold(opp_pid, r["t0"]) if opp_pid else None
        a1, b1 = g.gold(pid, r["t1"] + 15), g.gold(opp_pid, r["t1"] + 15) if opp_pid else None
        gold_delta = None if None in (a0, b0, a1, b1) else (a1 - b1) - (a0 - b0)
        opp_note = "unknown"
        if opp_pid:
            os_ = g.samples(opp_pid, r["t0"], r["t1"] + 5)
            away = [s for s in os_ if mid_dist(s[1], s[2]) > AWAY and not geo.in_base(s[1], s[2])]
            if not os_:
                opp_note = "unknown"
            elif g.dead_at(opp_pid, r["t0"]):
                opp_note = "dead"
            elif len(away) * 2 >= len(os_):
                same = any(("top" if s[2] > s[1] else "bot") == half for s in away)
                opp_note = "followed to same side" if same else "roamed elsewhere"
            elif any(geo.in_base(s[1], s[2]) for s in os_):
                opp_note = "recalled"
            else:
                opp_note = "stayed mid"
        dur = r["t1"] - r["t0"]
        mates_mid = False
        for m in team - {pid}:
            ms = g.samples(m, r["t0"], r["t1"])
            if ms and sum(1 for s_ in ms if mid_dist(s_[1], s_[2]) < AWAY and not geo.in_base(s_[1], s_[2])) * 2 >= len(ms):
                mates_mid = True
        kind = "rotation" if dur >= ROTATION_LONG or (dur >= ROTATION_SIDE and "lane" in dest and mates_mid) else "roam"
        out.append({"kind": kind, "mate_held_mid": mates_mid, "t0": r["t0"], "t1": r["t1"], "destination": dest, "half": half, "territory": territory(x, y, side),
                    "far": (x, y, d), "start": r["start"], "outcome": outcome, "takedowns": len(takedowns),
                    "team_kills": len(team_kills), "died": int(died), "objective": obj["target"] if obj else None,
                    "gold_delta": gold_delta, "opponent": opp_note})
    return out


def build(con, log=print):
    con.execute("DROP TABLE IF EXISTS mid_roams")      # derived: always rebuilt (schema may change with the version)
    con.execute("DROP TABLE IF EXISTS mid_game")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    n = 0
    for gm in con.execute("SELECT * FROM games ORDER BY started_at").fetchall():
        gid = gm["game_id"]
        if gid not in ok:
            continue
        parts = {p["player_id"]: p for p in con.execute("SELECT * FROM participants WHERE game_id=?", (gid,))}
        mids = [p for p in parts.values() if p["role"] == "Mid"]
        if len(mids) != 2:
            continue
        g = Game(con, gid)
        picks = {(r["team_id"], r["champion"]): r["seq"] for r in
                 con.execute("SELECT team_id, champion, seq FROM draft WHERE game_id=? AND action='pick'", (gid,))}
        for me in mids:
            opp = next(p for p in mids if p["player_id"] != me["player_id"])
            pid = me["player_id"]
            team = {p for p, v in parts.items() if v["team_id"] == me["team_id"]}
            check = [r for r in g.samples(pid, *LANING_CHECK) if not geo.in_base(r[1], r[2]) and not g.dead_at(pid, r[0])]
            near = sum(1 for r in check if mid_dist(r[1], r[2]) < AWAY) / len(check) if check else 0
            laning = near >= 0.5
            ts = [r[0] for r in g.samples(pid, *WINDOW)]
            gaps = [b - a for a, b in zip(ts, ts[1:])] or [999]
            roams = find_roams(g, pid, me["side"], team, opp["player_id"], me["team_id"]) if laning else []
            rots = [r for r in roams if r["kind"] == "rotation"]
            for i, r in enumerate(roams):
                con.execute("INSERT INTO mid_roams VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    gid, pid, i, r["t0"], r["t1"], r["destination"], r["half"], r["territory"], r["far"][0], r["far"][1],
                    round(r["far"][2]), r["kind"], r["start"], r["outcome"], r["takedowns"], r["team_kills"], r["died"],
                    r["objective"], r["gold_delta"], r["opponent"]))
            sa, sb = picks.get((me["team_id"], me["champion"])), picks.get((opp["team_id"], opp["champion"]))
            ga, gb = g.gold(pid, 600), g.gold(opp["player_id"], 600)
            all_trips, roams = roams, [r for r in roams if r["kind"] == "roam"]
            deltas = [r["gold_delta"] for r in roams if r["gold_delta"] is not None]
            con.execute("INSERT INTO mid_game VALUES (" + ",".join("?" * 28) + ")", (
                gid, pid, (me["player_name"] or "").strip(), me["team_id"], me["side"], me["champion"], opp["player_id"],
                opp["champion"], None if sa is None or sb is None else int(sa > sb),
                None if ga is None or gb is None else ga - gb, int(gm["winner_team_id"] == me["team_id"]), gm["patch"],
                gm["started_at"][:10], int(laning), round(near, 3), max(gaps), len(roams),
                sum(1 for r in roams if r["t0"] < 480), roams[0]["t0"] if roams else None,
                sum(1 for r in roams if r["half"] == "top" and "lane" in r["destination"]),
                sum(1 for r in roams if r["half"] == "bot" and "lane" in r["destination"]),
                sum(1 for r in roams if "lane" not in r["destination"]),
                sum(1 for r in roams if r["outcome"] in ("takedown", "trade")), sum(r["died"] for r in roams),
                round(statistics.mean(deltas)) if deltas else None, len(rots), rots[0]["t0"] if rots else None,
                FEATURE_VERSION))
        n += 1
    con.commit()
    log(f"mid roams v{FEATURE_VERSION} built for {n} games")
