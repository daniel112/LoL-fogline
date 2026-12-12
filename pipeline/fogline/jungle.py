"""Jungler features per game, built from the extracted facts in SQLite. Every inferred value carries
its basis, so a reader can tell observed facts (GRID events) from inferences (position + gold).

Tables written:
  jg_camp_visits  every time the jungler stood at a camp in the first clear, with credited gold
  jg_ganks        laning-phase ganks (2:30–15:00), inferred
  jg_game         one row per jungler per game: the scouting features + confidence
"""
import bisect
import json
import math
import statistics

from . import geo

FEATURE_VERSION = 3
CLEAR_GOLD = 30            # credited gold (above passive) for a camp visit to count as a clear
MIN_DWELL = 8              # ...or seconds spent at the camp (gold often lands after the jungler walked off)
PASSIVE_GOLD = 2.04        # gold/s after 1:05 (approximate, patch-dependent)
FIRST_CLEAR_END = 330      # stop reading the first clear after 5:30 if no back happened
LANE_PHASE = (150, 900)
GANK_RADIUS = 1800

SCHEMA = """
CREATE TABLE IF NOT EXISTS jg_camp_visits (
  game_id TEXT, player_id TEXT, seq INT, camp TEXT, camp_side TEXT, own INT, half TEXT,
  t0 INT, t1 INT, gold INT, cleared INT, note TEXT);
CREATE TABLE IF NOT EXISTS jg_ganks (
  game_id TEXT, player_id TEXT, t0 INT, t1 INT, lane TEXT, x REAL, y REAL, outcome TEXT, kills INT,
  jungler_died INT, jungler_involved INT);
CREATE TABLE IF NOT EXISTS jg_game (
  game_id TEXT, player_id TEXT, player_name TEXT, team_id TEXT, opp_team_id TEXT, side TEXT, champion TEXT,
  won INT, patch TEXT, game_date TEXT, role_method TEXT,
  sampling_max_gap INT, sampling_median_gap REAL, path_confidence TEXT,
  start_camp TEXT, start_own INT, start_half TEXT, start_t INT,
  first_clear TEXT, first_clear_halves TEXT, camps_first_clear INT, enemy_camps_first_clear INT,
  first_back_t INT, first_scuttle TEXT, first_scuttle_t INT,
  ganks_pre_8 INT, ganks_pre_15 INT, first_gank_t INT, first_gank_lane TEXT,
  ganks_top INT, ganks_mid INT, ganks_bot INT, gank_kills INT,
  control_wards INT, control_ward_zones TEXT,
  epic_secured_team INT, epic_lasthit_jg INT, steals INT,
  gold_diff_8 INT, gold_diff_14 INT,
  feature_version INT, PRIMARY KEY (game_id, player_id));
"""


class Track:
    def __init__(self, con, gid):
        self.rows = {}
        for r in con.execute("SELECT player_id, t, x, y, gold_total, alive FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.rows.setdefault(r["player_id"], []).append((r["t"], r["x"], r["y"], r["gold_total"]))
        self.ts = {p: [r[0] for r in rs] for p, rs in self.rows.items()}
        self.dead = {}
        for k in con.execute("SELECT t, victim_id, respawn_s FROM kills WHERE game_id=?", (gid,)):
            self.dead.setdefault(k["victim_id"], []).append((k["t"], k["t"] + (k["respawn_s"] or 10)))

    def at(self, pid, t):
        """Last known (x, y, gold) at or before t; None if no data. No interpolation (positions can jump)."""
        ts = self.ts.get(pid)
        if not ts:
            return None
        i = bisect.bisect_right(ts, t) - 1
        return self.rows[pid][max(i, 0)][1:]

    def dead_at(self, pid, t, pad=0):
        return any(a <= t < b + pad for a, b in self.dead.get(pid, []))


def first_recall(track, pid, until=600):
    """First time the jungler is in base after 1:30 without having just died (a recall, not a respawn)."""
    for t, x, y, _ in track.rows.get(pid, []):
        if 90 < t <= until and geo.in_base(x, y) and not track.dead_at(pid, t, pad=5):
            return t
    return None


def first_clear(track, pid, side, kill_times=(), stop_at=FIRST_CLEAR_END, scuttles=(), scuttle_radius=0):
    """The first clear: camp visits from 0:40 until the first gank (stop_at), the first camp cleared a second
    time, or 5:30. Backs don't end it (early recalls happen); they're kept as markers.

    Camp deaths aren't events, so clears are inferred: gold gained between two snapshots is credited to the
    camp the jungler was last at (the gold usually shows in the next snapshot), never kill/assist gold;
    standing >= MIN_DWELL s at a camp also counts. Scuttle kills are GRID events and are used directly."""
    rows = track.rows.get(pid, [])
    visits, last, prev, backs, in_base_before = [], None, None, [], False
    for t, x, y, gold in rows:
        if t < 0:
            continue
        if t > stop_at:
            break
        base = geo.in_base(x, y)
        if t > 90 and base and not in_base_before and not track.dead_at(pid, t, pad=5):
            backs.append(t)
        in_base_before = base
        if base:
            last, prev = None, (t, x, y, gold)   # gold earned while in base isn't camp gold
            continue
        if prev is not None and last is not None and gold is not None and prev[3] is not None:
            if any(prev[0] < k <= t for k in kill_times):
                last["kill_gold_skipped"] = True   # kill/assist gold in this interval: never credit it to a camp
            else:
                passive = PASSIVE_GOLD * (t - prev[0]) if t > 65 else 0
                last["gold"] += max(round(gold - prev[3] - passive), 0)
        prev = (t, x, y, gold)
        if t < 40:
            continue
        c = geo.nearest_camp(x, y, scuttle_radius=scuttle_radius)   # 0: scuttles come from events, not positions
        if not c:
            continue
        cside, name, _ = c
        label = (cside, name)
        if last is None or last["label"] != label:
            last = {"label": label, "camp": name, "camp_side": cside, "own": cside == side if cside else None,
                    "half": geo.camp_half(cside, name), "t0": t, "t1": t, "gold": 0, "note": ""}
            visits.append(last)
        else:
            last["t1"] = t
    # decide clears. A camp can't be cleared again before it respawns (that gold belongs to the previous
    # clear); a camp cleared again AFTER respawning means the second rotation started → stop there.
    last_clear, prev_cleared, end_reason, kept = {}, None, "gank" if stop_at < FIRST_CLEAR_END else "5:30", []
    for v in visits:
        respawn = geo.RESPAWN.get(v["camp"], geo.SMALL_CAMP_RESPAWN)
        lc = last_clear.get(v["label"])
        if lc is not None and v["t0"] - lc < respawn:
            v["cleared"], v["basis"], v["note"] = False, "", "revisit before respawn"
            if prev_cleared:
                prev_cleared["gold"] += v["gold"]
            kept.append(v)
            continue
        dwell = v["t1"] - v["t0"]
        by_gold, by_dwell = v["gold"] >= CLEAR_GOLD, dwell >= MIN_DWELL
        if v["camp_side"] is None and lc is not None:
            continue   # scuttle (held-out test only): ignore repeat visits
        v["cleared"] = by_gold or by_dwell
        if v["cleared"] and lc is not None:
            end_reason = "second rotation"
            break
        v["basis"] = "gold+dwell" if by_gold and by_dwell else "gold" if by_gold else "dwell" if by_dwell else ""
        v["note"] = v["basis"] if v["cleared"] else "passing through"
        if v.get("kill_gold_skipped"):
            v["note"] += " (kill gold excluded)"
        if v["cleared"]:
            last_clear[v["label"]] = v["t1"]
            prev_cleared = v
        kept.append(v)
    end_t = kept[-1]["t1"] if kept else stop_at
    route = []
    for v in kept:
        if not v["cleared"]:
            continue
        if route and route[-1].get("label") == v["label"]:
            route[-1]["t1"] = v["t1"]
        else:
            route.append(dict(v))
    for s_ in scuttles:
        if s_["t"] <= max(end_t, stop_at if end_reason == "gank" else end_t) + 20:
            name = "Top Scuttle" if s_["target"] == "riftScuttlerTop" else "Bot Scuttle"
            route.append({"camp": name, "camp_side": None, "own": None, "half": geo.camp_half(None, name),
                          "t0": s_["t"], "t1": s_["t"], "basis": "event", "cleared": True})
    for bt in backs:
        if bt <= end_t:
            route.append({"camp": f"[back {bt // 60}:{bt % 60:02d}]", "camp_side": None, "own": None, "half": None,
                          "t0": bt, "t1": bt, "basis": "position", "cleared": True, "marker": True})
    route.sort(key=lambda v: v["t0"])
    return kept, route, end_reason


def find_ganks(con, gid, track, pid, team_id, parts):
    enemy_laners = [p for p, r in parts.items() if r["team_id"] != team_id and r["role"] != "Jungle"]
    hits = []
    for t, x, y, _ in track.rows.get(pid, []):
        if not (LANE_PHASE[0] <= t <= LANE_PHASE[1]) or track.dead_at(pid, t, pad=5):
            continue
        if geo.in_base(x, y) or geo.nearest_camp(x, y, 900, 700):
            continue
        for e in enemy_laners:
            ep = track.at(e, t)
            if not ep or track.dead_at(e, t):
                continue
            lane = geo.lane_at(ep[0], ep[1])
            if lane and math.dist((x, y), ep[:2]) < GANK_RADIUS:
                hits.append((t, lane, x, y, geo.lane_at(x, y) is not None))
                break
    ganks = []
    for t, lane, x, y, in_lane in hits:
        if ganks and ganks[-1]["lane"] == lane and t - ganks[-1]["t1"] <= 25:
            ganks[-1]["t1"] = t
            ganks[-1]["in_lane"] |= in_lane
        else:
            ganks.append({"t0": t, "t1": t, "lane": lane, "x": x, "y": y, "in_lane": in_lane})
    ganks = [g for g in ganks if g["in_lane"]]
    kills = con.execute("SELECT * FROM kills WHERE game_id=?", (gid,)).fetchall()
    team = {p for p, r in parts.items() if r["team_id"] == team_id}
    for g in ganks:
        win = [k for k in kills if g["t0"] - 5 <= k["t"] <= g["t1"] + 15]
        got = [k for k in win if k["killer_id"] in team and k["victim_id"] not in team]
        died = any(k["victim_id"] == pid for k in win)
        g["kills"], g["died"] = len(got), died
        g["involved"] = any(k["killer_id"] == pid or pid in json.loads(k["assists"]) for k in got)
        g["outcome"] = ("trade" if got and died else "kill" if got else "jungler died" if died else "no kill")
    return ganks


def build(con, team_id=None, log=print):
    con.executescript(SCHEMA)
    gids = [r[0] for r in con.execute("SELECT game_id FROM games ORDER BY started_at")]
    for gid in gids:
        for t in ("jg_camp_visits", "jg_ganks", "jg_game"):
            con.execute(f"DELETE FROM {t} WHERE game_id=?", (gid,))
        g = con.execute("SELECT * FROM games WHERE game_id=?", (gid,)).fetchone()
        parts = {r["player_id"]: r for r in con.execute("SELECT * FROM participants WHERE game_id=?", (gid,))}
        track = Track(con, gid)
        junglers = {r["team_id"]: pid for pid, r in parts.items() if r["role"] == "Jungle"}
        objs = con.execute("SELECT * FROM objectives WHERE game_id=? AND kind='monster'", (gid,)).fetchall()
        epic = [o for o in objs if "Scuttler" not in o["target"]]
        for tid, pid in junglers.items():
            p = parts[pid]
            side = p["side"]
            opp = next(t for t in junglers if t != tid)
            # sampling quality in 1:00–5:00 decides how far to trust pathing
            ts = [t for t in track.ts.get(pid, []) if 60 <= t <= 300]
            gaps = [b - a for a, b in zip(ts, ts[1:])] or [999]
            mx = max(gaps)
            conf = "high" if mx <= 20 else "medium" if mx <= 45 else "low"
            kill_times = [k["t"] for k in con.execute("SELECT t, killer_id, assists FROM kills WHERE game_id=?", (gid,))
                          if k["killer_id"] == pid or pid in json.loads(k["assists"])]
            ganks = find_ganks(con, gid, track, pid, tid, parts)
            scuttles = [o for o in objs if "Scuttler" in o["target"] and o["player_id"] == pid]
            stop_at = min(ganks[0]["t0"], FIRST_CLEAR_END) if ganks else FIRST_CLEAR_END
            visits, route, end_reason = first_clear(track, pid, side, kill_times, stop_at, scuttles)
            back_t = first_recall(track, pid)
            for i, v in enumerate(visits):
                con.execute("INSERT INTO jg_camp_visits VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (gid, pid, i, v["camp"], v["camp_side"], None if v["own"] is None else int(v["own"]),
                             v["half"], v["t0"], v["t1"], v["gold"], int(v["cleared"]), v["note"]))
            jungle_route = [v for v in route if v["camp_side"]]
            start = jungle_route[0] if jungle_route else None
            halves = []
            for v in route:
                if v.get("half") and (not halves or halves[-1] != v["half"]):
                    halves.append(v["half"])
            scut = scuttles[0] if scuttles else None
            for gk in ganks:
                con.execute("INSERT INTO jg_ganks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (gid, pid, gk["t0"], gk["t1"], gk["lane"], gk["x"], gk["y"], gk["outcome"], gk["kills"],
                             int(gk["died"]), int(gk["involved"])))
            route_txt = " > ".join(v["camp"] if v["camp_side"] is None else ("" if v["own"] else "enemy ") + v["camp"]
                                   for v in route)
            if end_reason == "gank" and ganks:
                route_txt += f" > GANK {ganks[0]['lane']} {ganks[0]['t0'] // 60}:{ganks[0]['t0'] % 60:02d}"
            wards = [w for w in con.execute("SELECT * FROM items WHERE game_id=? AND player_id=? AND action='lost' "
                                            "AND item_name='Control Ward'", (gid, pid))
                     if w["x"] is not None and min(math.dist((w["x"], w["y"]), f) for f in geo.FOUNTAIN.values()) > 1800]
            zones = {}
            for w in wards:
                z = geo.zone(w["x"], w["y"], side)
                zones[z] = zones.get(z, 0) + 1
            team_epic = [o for o in epic if o["team_id"] == tid]

            def gdiff(t):
                a, b = track.at(pid, t), track.at(junglers[opp], t)
                return (a[2] - b[2]) if a and b and a[2] is not None and b[2] is not None else None
            con.execute("INSERT INTO jg_game VALUES (" + ",".join("?" * 41) + ")", (
                gid, pid, p["player_name"], tid, opp, side, p["champion"], int(g["winner_team_id"] == tid),
                g["patch"], g["started_at"][:10], p["role_method"], mx, statistics.median(gaps), conf,
                start["camp"] if start else None, int(start["own"]) if start else None,
                start["half"] if start else None, start["t0"] if start else None,
                route_txt,
                " > ".join(halves), len(jungle_route), sum(1 for v in jungle_route if not v["own"]),
                back_t, scut["target"] if scut else None, scut["t"] if scut else None,
                sum(1 for gk in ganks if gk["t0"] < 480), len(ganks),
                ganks[0]["t0"] if ganks else None, ganks[0]["lane"] if ganks else None,
                sum(1 for gk in ganks if gk["lane"] == "Top"), sum(1 for gk in ganks if gk["lane"] == "Mid"),
                sum(1 for gk in ganks if gk["lane"] == "Bot"), sum(1 for gk in ganks if gk["kills"]),
                len(wards), json.dumps(zones), len(team_epic), sum(1 for o in team_epic if o["player_id"] == pid),
                None, gdiff(480), gdiff(840), FEATURE_VERSION))
    con.commit()
    log(f"jungle features v{FEATURE_VERSION} built for {len(gids)} games")
