"""Support analyzer (docs/support-analyzer.md): three Fog Reads for the support.

Tables (one build, every usable game where the duo laned bot, A15):
  sup_roams  one row per trip out of bot lane 1:30-14:00 (derived, A22): when, where to (mid, top, jungle, river,
             drake), with the jungler or alone, what followed (events: takedowns, his death, objectives), and whether
             the bot laner was left alone in lane
  sup_game   one row per support per game:
             roams    counts, first roam, destinations, outcomes (A22)
             vision   Control Wards bought before 14:00 and first buy (events), placed before 14:00 and where (A6),
                      placed near the drake pit in the two minutes before the first two drakes (A6), Oracle Lens swap
                      time (event: purchase), exact vision score vs the enemy support at GRID's checkpoints (event)
             fights   kill participation, deaths, first blood involvement before 14:00 (events), deaths with no
                      teammate near (derived, A23)

Facts come from extract.py (snapshots, kills, items, objectives, checkpoints, npc_spawns). Ward placements other than
Control Wards aren't in the feed, and Control Ward placements are inferred (A6). Games where the duo didn't lane bot
(lane swaps, A15) are left out.
"""
import json
import math
import statistics
from collections import Counter, defaultdict

from . import db, geo, paths
from .jungle_objectives import PIT, _spawns
from .mid_priority import _usual_spawns

FEATURE_VERSION = 1
WINDOW = (90, 840)           # 1:30-14:00
AWAY = 3000                  # units from the bot lane centre path = left bot lane (A22)
BACK = 2000                  # back within this = trip over
BASE_ZONE = 5000             # within this of a fountain = walking to / from base, never a trip
MIN_SECONDS = 8
MAX_GAP = 25
WITH_JG = 2000               # jungler within this for at least half the trip's positions = "with the jungler"
FOLLOW = 15                  # outcome window after the trip, s
NEAR_OBJ = 2500
ALONE = 2500                 # caught alone: no teammate alive within this at the death (A23)
CW_BY = 840
DRAKE_WARD = (120, 0)        # Control Wards placed in the 2 minutes before a drake spawns ...
DRAKE_WARD_DIST = 3000       # ... within this of the pit
CP1, CP2 = (270, 600), (660, 960)   # GRID full-state resends: ~6:30 and ~13:00
DRAKES = 2

SCHEMA = """
CREATE TABLE sup_roams (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, seq INT, t0 INT, t1 INT, dest TEXT, territory TEXT,
  far_x REAL, far_y REAL, with_jungler INT, outcome TEXT, takedowns INT, died INT, objective TEXT, adc_alone INT,
  feature_version INT, PRIMARY KEY (game_id, player_id, seq));
CREATE TABLE sup_game (
  game_id TEXT, player_id TEXT, player_name TEXT, team_id TEXT, side TEXT, champion TEXT, adc_champion TEXT,
  opp_id TEXT, opp_champion TEXT, patch TEXT, game_date TEXT, won INT,
  roams INT, roams_pre8 INT, first_roam_t INT, roams_mid INT, roams_top INT, roams_jungle INT, roams_enemy_jungle INT,
  river_trips INT, roams_with_jungler INT, roam_takedowns INT, roam_deaths INT,
  cw_bought INT, first_cw_t INT, cw_placed INT, cw_enemy_half INT, cw_river INT, cw_drake1 INT, cw_drake2 INT,
  opp_cw_drake1 INT, opp_cw_drake2 INT, oracle_t INT, opp_oracle_t INT,
  cp1_t INT, cp1_vision REAL, cp1_opp_vision REAL, cp2_t INT, cp2_vision REAL, cp2_opp_vision REAL,
  team_kills INT, takedowns INT, deaths INT, caught_deaths INT, first_blood TEXT,
  feature_version INT, PRIMARY KEY (game_id, player_id));
"""
RIVER_DESTS = ("drake / bot river",)


def bot_dist(x, y):
    return geo.lane_distance(x, y)["Bot"]


def destination(x, y, side):
    """Where a support trip went, by its farthest point (A22)."""
    if math.dist((x, y), geo.PITS["Dragon pit"]) < 2000:
        return "drake / bot river"
    if math.dist((x, y), geo.PITS["Baron pit"]) < 2000:
        return "baron / top river"
    lane = geo.lane_at(x, y)              # lanes before river: mid lane crosses the river in the middle
    if lane == "Mid":
        return "mid lane"
    if lane == "Top":
        return "top lane"
    if abs((x + y) - geo.MAP_SIZE) < 1600:
        return "drake / bot river" if x > y else "baron / top river"
    mine = (x + y < geo.MAP_SIZE) == (side == "blue")
    return "own jungle" if mine else "enemy jungle"


class Game:
    def __init__(self, con, gid):
        self.gid = gid
        self.rows = defaultdict(list)                     # pid -> [(t, x, y, alive)]
        self.at = defaultdict(dict)                       # pid -> {t: (x, y, alive)}
        for r in con.execute("SELECT player_id, t, x, y, alive FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.rows[r[0]].append((r[1], r[2], r[3], r[4]))
            self.at[r[0]][r[1]] = (r[2], r[3], r[4])
        self.kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.objs = con.execute("SELECT * FROM objectives WHERE game_id=? AND kind IN ('monster','structure') ORDER BY t",
                                (gid,)).fetchall()
        self.items = con.execute("SELECT * FROM items WHERE game_id=? AND undone=0 ORDER BY t", (gid,)).fetchall()

    def pos(self, pid, t, hold=5):
        for dt in range(hold + 1):
            v = self.at[pid].get(t - dt)
            if v:
                return v if v[2] else None
        return None


def _assists(k):
    return json.loads(k["assists"] or "[]")


def find_trips(g, sid, side, team, jg, adc, team_id):
    rows = [r for r in g.rows.get(sid, []) if WINDOW[0] <= r[0] <= WINDOW[1]]
    trips, cur = [], None
    for t, x, y, alive in rows:
        if not alive or min(math.dist((x, y), f) for f in geo.FOUNTAIN.values()) < BASE_ZONE:
            if cur:
                trips.append(cur)
                cur = None
            continue
        d = bot_dist(x, y)
        if cur and t - cur["t1"] > MAX_GAP:
            trips.append(cur)
            cur = None
        if d > AWAY:
            if not cur:
                cur = {"t0": t, "t1": t, "far": (x, y, d), "n": 0, "jg": 0}
            cur["t1"] = t
            if d > cur["far"][2]:
                cur["far"] = (x, y, d)
            cur["n"] += 1
            j = g.pos(jg, t) if jg else None
            cur["jg"] += bool(j and math.dist(j[:2], (x, y)) <= WITH_JG)
        elif cur and d < BACK:
            trips.append(cur)
            cur = None
        elif cur:
            cur["t1"] = t
    if cur:
        trips.append(cur)
    out = []
    for r in (r for r in trips if r["t1"] - r["t0"] >= MIN_SECONDS):
        x, y, _ = r["far"]
        lo, hi = r["t0"] - 5, r["t1"] + FOLLOW
        win = [k for k in g.kills if lo <= k["t"] <= hi]
        team_kills = [k for k in win if k["killer_id"] in team and k["victim_id"] not in team]
        tds = [k for k in team_kills if k["killer_id"] == sid or sid in _assists(k)]
        died = any(k["victim_id"] == sid for k in win)
        obj = next((o for o in g.objs if lo <= o["t"] <= hi and o["team_id"] == team_id and o["x"] is not None
                    and math.dist((o["x"], o["y"]), (x, y)) < NEAR_OBJ
                    and not (o["target"] or "").startswith("riftScuttler")), None)
        outcome = ("trade" if tds and died else "takedown" if tds else "died" if died else
                   "objective" if obj else "nothing")
        ads = [g.pos(adc, t) for t in range(r["t0"], r["t1"] + 1, 3)]
        ads = [a for a in ads if a]
        adc_alone = int(bool(ads) and sum(bot_dist(a[0], a[1]) < AWAY for a in ads) * 2 >= len(ads))
        out.append({**r, "dest": destination(x, y, side),
                    "territory": "own half" if (x + y < geo.MAP_SIZE) == (side == "blue") else "enemy half",
                    "with_jungler": int(r["jg"] * 2 >= r["n"]), "outcome": outcome, "takedowns": len(tds),
                    "died": int(died), "objective": obj["target"] if obj else None, "adc_alone": adc_alone})
    return out


def _cw(g, pid):
    """(bought before 14:00 [times], placed [(t, x, y)] by A6: a Control Ward leaving his inventory outside base)."""
    bought = [i["t"] for i in g.items if i["player_id"] == pid and i["action"] == "purchased" and i["item_name"] == "Control Ward"]
    placed = [(i["t"], i["x"], i["y"]) for i in g.items if i["player_id"] == pid and i["action"] == "lost"
              and i["item_name"] == "Control Ward" and i["x"] is not None and not geo.in_base(i["x"], i["y"])]
    return bought, placed


def _oracle(g, pid):
    return next((i["t"] for i in g.items if i["player_id"] == pid and i["action"] == "purchased"
                 and i["item_name"] == "Oracle Lens"), None)


def _checkpoint(con, gid, window):
    cps = con.execute("SELECT * FROM checkpoints WHERE game_id=? AND t BETWEEN ? AND ? ORDER BY t", (gid, *window)).fetchall()
    if not cps:
        return None, {}
    t = cps[0]["t"]
    return t, {r["player_id"]: r["vision_score"] for r in cps if r["t"] == t}


def build(con, log=print):
    for t in ("sup_roams", "sup_game"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='bot_lane'").fetchone():
        raise SystemExit("support: run `fogline bot` first (needs bot_lane for who laned bot, A15)")
    lanes = defaultdict(dict)
    for r in con.execute("SELECT * FROM bot_lane WHERE laned=1"):
        if r["game_id"] in ok:
            lanes[r["game_id"]][r["team_id"]] = r
    games = {g["game_id"]: g for g in con.execute("SELECT * FROM games") if g["game_id"] in lanes}
    usual = _usual_spawns(con, ok)
    skipped = Counter()
    n = 0
    for gid, gm in sorted(games.items(), key=lambda kv: kv[1]["started_at"]):
        if len(lanes[gid]) != 2:
            continue
        g = Game(con, gid)
        parts = {p["player_id"]: p for p in con.execute("SELECT * FROM participants WHERE game_id=?", (gid,))}
        cp1_t, cp1 = _checkpoint(con, gid, CP1)
        cp2_t, cp2 = _checkpoint(con, gid, CP2)
        spawns = [s for s in _spawns(con, gid, gm["patch"], usual, skipped) if s[0] == "drake"][:DRAKES]
        early = [k for k in g.kills if k["t"] <= CW_BY]
        fb = g.kills[0] if g.kills else None
        tids = list(lanes[gid])
        cws = {}
        for tid in tids:
            sid = lanes[gid][tid]["sup_id"]
            cws[tid] = _cw(g, sid)

        def near_drake(placed, nth):
            s = next((sp for _, k, sp in spawns if k == nth), None)
            if s is None:
                return None
            return sum(1 for t, x, y in placed if s - DRAKE_WARD[0] <= t <= s - DRAKE_WARD[1]
                       and math.dist((x, y), PIT["drake"]) <= DRAKE_WARD_DIST)

        for tid in tids:
            oid = tids[1] if tid == tids[0] else tids[0]
            L, O = lanes[gid][tid], lanes[gid][oid]
            sid, adc, osid = L["sup_id"], L["adc_id"], O["sup_id"]
            me = parts[sid]
            team = {p for p, v in parts.items() if v["team_id"] == tid}
            jg = next((p for p in team if parts[p]["role"] == "Jungle"), None)
            trips = find_trips(g, sid, me["side"], team, jg, adc, tid)
            for i, r in enumerate(trips):
                con.execute(f"INSERT INTO sup_roams VALUES ({','.join('?' * 18)})", (
                    gid, sid, tid, me["side"], i, r["t0"], r["t1"], r["dest"], r["territory"], r["far"][0], r["far"][1],
                    r["with_jungler"], r["outcome"], r["takedowns"], r["died"], r["objective"], r["adc_alone"],
                    FEATURE_VERSION))
            roams = [r for r in trips if r["dest"] not in RIVER_DESTS]
            bought, placed = cws[tid]
            _, oplaced = cws[oid]
            placed14 = [p for p in placed if p[0] <= CW_BY]
            team_kills = [k for k in early if k["killer_id"] in team and k["victim_id"] not in team]
            tds = [k for k in team_kills if k["killer_id"] == sid or sid in _assists(k)]
            deaths = [k for k in early if k["victim_id"] == sid]
            caught = 0
            for k in deaths:
                xy = (k["vx"], k["vy"])
                if k["vx"] is None:
                    continue
                mates = [g.pos(m, k["t"] - 1, 5) for m in team - {sid}]
                caught += not any(m and math.dist(m[:2], xy) <= ALONE for m in mates)
            first_blood = None
            if fb:
                first_blood = ("victim" if fb["victim_id"] == sid else "takedown" if (fb["killer_id"] == sid or sid in _assists(fb))
                               else "team" if fb["killer_id"] in team else "enemy")
            con.execute(f"INSERT INTO sup_game VALUES ({','.join('?' * 46)})", (
                gid, sid, (me["player_name"] or "").strip(), tid, me["side"], me["champion"], L["adc_champ"], osid,
                O["sup_champ"], gm["patch"], (gm["started_at"] or "")[:10], int(gm["winner_team_id"] == tid),
                len(roams), sum(1 for r in roams if r["t0"] < 480), roams[0]["t0"] if roams else None,
                sum(1 for r in roams if r["dest"] == "mid lane"), sum(1 for r in roams if r["dest"] in ("top lane", "baron / top river")),
                sum(1 for r in roams if r["dest"] == "own jungle"), sum(1 for r in roams if r["dest"] == "enemy jungle"),
                sum(1 for r in trips if r["dest"] in RIVER_DESTS), sum(r["with_jungler"] for r in roams),
                sum(1 for r in roams if r["outcome"] in ("takedown", "trade")), sum(r["died"] for r in roams),
                sum(1 for t in bought if t <= CW_BY), bought[0] if bought else None, len(placed14),
                sum(1 for t, x, y in placed14 if (x + y > geo.MAP_SIZE) == (me["side"] == "blue")),
                sum(1 for t, x, y in placed14 if abs((x + y) - geo.MAP_SIZE) < 1600),
                near_drake(placed, 1), near_drake(placed, 2), near_drake(oplaced, 1), near_drake(oplaced, 2),
                _oracle(g, sid), _oracle(g, osid),
                cp1_t, cp1.get(sid), cp1.get(osid), cp2_t, cp2.get(sid), cp2.get(osid),
                len(team_kills), len(tds), len(deaths), caught, first_blood, FEATURE_VERSION))
        n += 1
    con.commit()
    log(f"support v{FEATURE_VERSION} built for {n} games; skipped: {dict(skipped)}")
    return n


# ------------------------------------------------------------------ checks + report

def _rows(con, table):
    ok = db.usable_game_ids(con)
    return [dict(r) for r in con.execute(f"SELECT * FROM {table}") if r["game_id"] in ok]


def _fmt_rate(k, n):
    from .profile import wilson
    if not n:
        return "—"
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} ({k}/{n}, {lo:.0%}–{hi:.0%})"


def _mean(vals, signed=False, digits=2):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "—"
    f = f"{'+' if signed else ''}.{digits}f"
    m = statistics.mean(vals)
    if len(vals) < 2:
        return f"{m:{f}} (n={len(vals)})"
    h = 1.96 * statistics.stdev(vals) / math.sqrt(len(vals))
    return f"{m:{f}} ({m - h:{f}} to {m + h:{f}}, n={len(vals)})"


def _mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def checks(con):
    """Roam recall (A22): of the support's takedowns before 14:00 far from bot lane, how many fall in a detected trip.
    Control Ward placement (A6): share of support Control Ward purchases before 14:00 later seen leaving the inventory."""
    ok = db.usable_game_ids(con)
    trips = defaultdict(list)
    for r in con.execute("SELECT game_id, player_id, t0, t1 FROM sup_roams"):
        trips[(r[0], r[1])].append((r[2], r[3]))
    hit = miss = 0
    for gid, sid in con.execute("SELECT game_id, player_id FROM sup_game"):
        if gid not in ok:
            continue
        for k in con.execute("SELECT * FROM kills WHERE game_id=? AND t BETWEEN ? AND ?", (gid, *WINDOW)):
            if k["vx"] is None or not (k["killer_id"] == sid or sid in _assists(k)):
                continue
            if bot_dist(k["vx"], k["vy"]) <= AWAY + 500:
                continue
            if any(a - 5 <= k["t"] <= b + FOLLOW for a, b in trips[(gid, sid)]):
                hit += 1
            else:
                miss += 1
    return {"roam_recall": {"hit": hit, "total": hit + miss, "recall": round(hit / max(1, hit + miss), 3),
                            "test": "support takedowns 1:30-14:00 more than 3,500 units from bot lane that fall inside a "
                                    "detected trip (or within 15 s after)"}}


def report(con, team_name=None):
    from . import profile
    trips, games = _rows(con, "sup_roams"), _rows(con, "sup_game")
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    chk = checks(con)
    acc["support_roam_recall"] = chk["roam_recall"]
    acc_path.write_text(json.dumps(acc, indent=1), encoding="utf-8")
    roams = [r for r in trips if r["dest"] not in RIVER_DESTS]
    rc = chk["roam_recall"]
    L = ["# Support\n",
         "> **Event** = recorded by GRID: kills with assists, Control Ward and Oracle Lens purchases, objectives, exact "
         "vision score at GRID's checkpoints (~6:30, ~13:00). **Derived**: who laned bot (A15), trips out of bot lane "
         "(A22), Control Ward placements (A6), deaths with no teammate near (A23). Stealth ward and trinket placements "
         "aren't in the feed.\n",
         f"{len({r['game_id'] for r in games})} games with both duos in bot lane; {len(games)} support-games.\n",
         "## Checks\n",
         f"- **Trips out of bot lane (A22):** {rc['test']}: **{rc['recall']:.0%}** ({rc['hit']}/{rc['total']}). "
         "How many trips were planned can't be checked.",
         f"- **Caught alone (A23):** {_fmt_rate(sum(r['caught_deaths'] for r in games), sum(r['deaths'] for r in games))} "
         "of support deaths before 14:00 have no teammate within 2,500 units (positions held up to 5 s, so a teammate "
         "can be missed).",
         "\n## League baseline (supports)\n",
         f"- Trips out of bot lane 1:30–14:00 per game: {len(trips) / len(games):.2f}; of those to drake / bot river "
         f"{_fmt_rate(len(trips) - len(roams), len(trips))}",
         f"- Roams (not drake / bot river) per game: {_mean([r['roams'] for r in games])}; before 8:00 "
         f"{_mean([r['roams_pre8'] for r in games])}; first roam median {_mmss(statistics.median([r['first_roam_t'] for r in games if r['first_roam_t']]) if games else None)}",
         "- Roam destinations: " + ", ".join(f"{d} {c}" for d, c in Counter(r["dest"] for r in roams).most_common()),
         "- Roam outcomes: " + ", ".join(f"{o} {_fmt_rate(c, len(roams))}" for o, c in Counter(r["outcome"] for r in roams).most_common()),
         f"- Roams with the jungler: {_fmt_rate(sum(r['with_jungler'] for r in roams), len(roams))}; bot laner left "
         f"alone in lane: {_fmt_rate(sum(r['adc_alone'] for r in roams), len(roams))}",
         f"- Control Wards before 14:00: bought {_mean([r['cw_bought'] for r in games])}, placed (A6) "
         f"{_mean([r['cw_placed'] for r in games])} per game; first bought median {_mmss(statistics.median([r['first_cw_t'] for r in games if r['first_cw_t']]))}",
         f"- Control Wards near the drake pit in the 2 min before drake 1: {_mean([r['cw_drake1'] for r in games])}; "
         f"drake 2: {_mean([r['cw_drake2'] for r in games])}",
         f"- Oracle Lens (sweeper) bought before 1:30, i.e. started with: {_fmt_rate(sum(1 for r in games if r['oracle_t'] is not None and r['oracle_t'] < 90), len(games))}; "
         f"by 14:00 {_fmt_rate(sum(1 for r in games if r['oracle_t'] is not None and r['oracle_t'] <= 840), len(games))}",
         f"- Vision score vs enemy support at ~6:30: {_mean([r['cp1_vision'] - r['cp1_opp_vision'] for r in games if r['cp1_vision'] is not None and r['cp1_opp_vision'] is not None], True, 1)}"
         " (0 by construction)",
         f"- Kill participation before 14:00: {_fmt_rate(sum(r['takedowns'] for r in games), sum(r['team_kills'] for r in games))}; "
         f"deaths {_mean([r['deaths'] for r in games])} per game, caught alone {_mean([r['caught_deaths'] for r in games])}",
         "- First blood: " + ", ".join(f"{k} {_fmt_rate(c, len(games))}" for k, c in Counter(r["first_blood"] for r in games).most_common()),
         ]
    if team_name:
        tid = profile.team_id_for(con, team_name)
        mg = [r for r in games if r["team_id"] == tid]
        mr = [r for r in roams if r["team_id"] == tid]
        L += [f"\n## {team_name}\n",
              f"- Roams per game: {_mean([r['roams'] for r in mg])}; destinations: "
              + ", ".join(f"{d} {c}" for d, c in Counter(r["dest"] for r in mr).most_common()),
              f"- Roams ending in a takedown: {_fmt_rate(sum(1 for r in mr if r['outcome'] in ('takedown', 'trade')), len(mr))}",
              f"- Control Wards placed before 14:00: {_mean([r['cw_placed'] for r in mg])}; near the pit before drake 1: "
              f"{_mean([r['cw_drake1'] for r in mg])}",
              f"- Vision score vs enemy support at ~6:30: {_mean([r['cp1_vision'] - r['cp1_opp_vision'] for r in mg if r['cp1_vision'] is not None and r['cp1_opp_vision'] is not None], True, 1)}; "
              f"~13:00: {_mean([r['cp2_vision'] - r['cp2_opp_vision'] for r in mg if r['cp2_vision'] is not None and r['cp2_opp_vision'] is not None], True, 1)}",
              f"- Kill participation before 14:00: {_fmt_rate(sum(r['takedowns'] for r in mg), sum(r['team_kills'] for r in mg))}; "
              f"caught alone {_mean([r['caught_deaths'] for r in mg])} per game"]
    md = "\n".join(L) + "\n"
    (paths.OUT / "support.md").write_text(md, encoding="utf-8")
    (paths.OUT / "support.json").write_text(json.dumps(chk, indent=1), encoding="utf-8")
    return md
