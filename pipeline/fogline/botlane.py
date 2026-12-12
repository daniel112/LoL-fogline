"""Bot lane analyzer (docs/bot-analyzer.md): three Fog Reads for the bot duo (bot laner + support).

Tables (one build, every usable game):
  bot_lane    one row per team per game: the duo's lane matchup against the enemy duo
              level-2 race (event: level-up events), gold and levels at 3:00 / 6:00 (event), estimated CS lead at
              3:00 (derived, A16), exact CS / XP / damage / vision at the first mid-game checkpoint (event), kills and
              deaths before 3:00 / 6:00 (event), bot plates by 14:00 (event), forward positioning (derived, A15)
  bot_backs   one row per bot laner and support per game: first back (first purchase after 1:30, A17): time, whether
              it followed a death, gold earned by then and what was bought (events)
  bot_drakes  one row per team per early drake (first two before 20:00): when the bot duo got to the pit vs the
              enemy duo (derived, A18 = the A14 arrival rule applied to the duo), who took it (event)

Facts come from extract.py (levels, checkpoints, plates, snapshots, kills, items, npc_spawns). Games where either
bot laner didn't lane bot (lane swaps, A15) are kept in bot_lane with laned=0 and left out of every lane metric.
Wave state and freezes aren't measured: there's no minion data, and a position + gold freeze rule almost never fired
(docs/bot-analyzer.md, "Tested and left out").
"""
import bisect
import json
import math
import statistics
from collections import Counter, defaultdict

from . import db, geo, paths
from .jungle_objectives import PIT, Track, _spawns, _take
from .mid_priority import _usual_spawns

FEATURE_VERSION = 1
# Bot lane geometry (A15). The pro bot lane cuts the corner, so lane progress is measured along the straight line
# between the two bot outer towers (their average positions in objectives). 0 = own tower, L = enemy tower.
BLUE_T1, RED_T1 = (10600, 1437), (13478, 4405)
LANE_LEN = math.dist(BLUE_T1, RED_T1)
LANE_WIDTH = 1500                 # units either side of the line still counted as bot lane
LANE_FROM, LANE_TO = 90, 360      # "laned bot" is judged on 1:30-6:00
LANED_SHARE = 0.5                 # >= half of the alive positions in that window on bot lane
AT = (180, 360)                   # 3:00 and 6:00
CHECKPOINT = (270, 600)           # first GRID full-state resend in this window = "the ~6:30 checkpoint"
PLATES_BY = 840                   # plates fall at 14:00
BACK_AFTER = 90                   # first back = first purchase after 1:30
BUY_WINDOW = 20                   # purchases within 20 s of the first one = the same shopping trip
TOGETHER = 15                     # duo backed together: both first backs within 15 s, neither after a death
DRAKES = 2                        # first two drakes (spawning before 20:00)
AT_TAKE = 2000                    # duo "there for the take" = both alive within 2,000 units of the pit (as A10)
CLOSER = 500                      # one duo "closer" at spawn = average distance to the pit at least 500 units less
CS_BUCKET = 5                     # estimated CS lead buckets: ahead >= 5 / even / behind >= 5 (A16)
ROLES = ("Bot", "Support")

SCHEMA = """
CREATE TABLE bot_lane (
  game_id TEXT, team_id TEXT, side TEXT, opp_team_id TEXT, patch TEXT, won INT,
  adc_id TEXT, sup_id TEXT, adc_champ TEXT, sup_champ TEXT, opp_adc_id TEXT, opp_sup_id TEXT, opp_adc_champ TEXT,
  opp_sup_champ TEXT, laned INT, adc_lane_share REAL, opp_adc_lane_share REAL,
  lvl2_t INT, opp_lvl2_t INT, lvl2_first TEXT, lvl2_lead_s INT,
  adc_gold_diff_3 INT, duo_gold_diff_3 INT, adc_lvl_diff_3 INT, sup_lvl_diff_3 INT,
  adc_gold_diff_6 INT, duo_gold_diff_6 INT, adc_lvl_diff_6 INT, sup_lvl_diff_6 INT,
  cs3_est REAL, opp_cs3_est REAL, cs3_bucket TEXT,
  cp_t INT, cp_cs INT, cp_opp_cs INT, cp_duo_xp_diff INT, cp_adc_dmg INT, cp_opp_adc_dmg INT, cp_adc_taken INT,
  cp_opp_adc_taken INT, cp_sup_vision REAL, cp_opp_sup_vision REAL,
  kills_3 INT, deaths_3 INT, kills_6 INT, deaths_6 INT, first_bot_kill TEXT, first_bot_kill_t INT,
  plates_14 INT, opp_plates_14 INT, forward_share REAL, opp_forward_share REAL, feature_version INT,
  PRIMARY KEY (game_id, team_id));
CREATE TABLE bot_backs (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, role TEXT, champion TEXT, t INT, after_death INT,
  gold_earned INT, items TEXT, in_base INT, opp_t INT, opp_after_death INT, duo_t INT, together INT,
  feature_version INT, PRIMARY KEY (game_id, player_id));
CREATE TABLE bot_drakes (
  game_id TEXT, team_id TEXT, side TEXT, nth INT, spawn_t INT, adc_arrival INT, sup_arrival INT, duo_arrival INT,
  opp_duo_arrival INT, first TEXT, lead_s INT, in_position INT, adc_dist_60 INT, sup_dist_60 INT,
  adc_dist_0 INT, sup_dist_0 INT, taken_by TEXT, kill_t INT, duo_at_take INT, feature_version INT,
  PRIMARY KEY (game_id, team_id, nth));
"""


# ------------------------------------------------------------------ geometry (A15)

def lane_progress(x, y):
    """Distance along the bot lane from the blue outer tower toward the red one, or None if off bot lane."""
    vx, vy = RED_T1[0] - BLUE_T1[0], RED_T1[1] - BLUE_T1[1]
    u = ((x - BLUE_T1[0]) * vx + (y - BLUE_T1[1]) * vy) / LANE_LEN
    d = abs((x - BLUE_T1[0]) * vy - (y - BLUE_T1[1]) * vx) / LANE_LEN
    return u if d < LANE_WIDTH and -800 < u < LANE_LEN + 800 else None


def from_own_tower(progress, side):
    return progress if side == "blue" else LANE_LEN - progress


# ------------------------------------------------------------------ per-game data

class Game:
    def __init__(self, con, gid):
        self.gid = gid
        self.snaps = defaultdict(list)            # pid -> [(t, x, y, gold, alive)]
        for r in con.execute("SELECT player_id, t, x, y, gold_total, alive FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.snaps[r[0]].append((r[1], r[2], r[3], r[4], r[5]))
        self.ts = {p: [s[0] for s in rows] for p, rows in self.snaps.items()}
        self.kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.levels = defaultdict(list)           # pid -> [(t, level)]
        for r in con.execute("SELECT player_id, t, level FROM levels WHERE game_id=? ORDER BY t", (gid,)):
            self.levels[r[0]].append((r[1], r[2]))
        self.objs = con.execute("SELECT * FROM objectives WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.plates = con.execute("SELECT * FROM plates WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        cps = con.execute("SELECT * FROM checkpoints WHERE game_id=? AND t BETWEEN ? AND ? ORDER BY t",
                          (gid, *CHECKPOINT)).fetchall()
        first_t = cps[0]["t"] if cps else None
        self.cp_t = first_t
        self.cp = {r["player_id"]: r for r in cps if r["t"] == first_t}

    def gold_at(self, pid, t):
        """Total gold earned at t (event: GRID's running total, last value seen at or before t)."""
        i = bisect.bisect_right(self.ts.get(pid, []), t) - 1
        return self.snaps[pid][i][3] if i >= 0 else None

    def level_at(self, pid, t):
        lv = 1
        for tt, l in self.levels.get(pid, []):
            if tt > t:
                break
            lv = l
        return lv

    def level2_t(self, pid):
        return next((t for t, l in self.levels.get(pid, []) if l >= 2), None)

    def lane_share(self, pid):
        """Share of alive positions in 1:30-6:00 on bot lane (A15)."""
        rows = [s for s in self.snaps.get(pid, []) if LANE_FROM <= s[0] <= LANE_TO and s[4]]
        if not rows:
            return None
        return sum(lane_progress(s[1], s[2]) is not None for s in rows) / len(rows)

    def forward_share(self, pid, side):
        """Share of on-lane positions (1:30-6:00, alive) past the lane's midpoint, toward the enemy tower (A15)."""
        prog = [lane_progress(s[1], s[2]) for s in self.snaps.get(pid, []) if LANE_FROM <= s[0] <= LANE_TO and s[4]]
        prog = [p for p in prog if p is not None]
        if not prog:
            return None
        return sum(from_own_tower(p, side) > LANE_LEN / 2 for p in prog) / len(prog)

    def gold_events(self, pid, team_id):
        """Times when this player got non-minion gold: kills/assists, monster last hits, team structures, plates."""
        ev = set()
        for k in self.kills:
            if k["killer_id"] == pid or pid in json.loads(k["assists"] or "[]"):
                ev.add(k["t"])
        for o in self.objs:
            if o["player_id"] == pid or (o["kind"] == "structure" and o["team_id"] == team_id):
                ev.add(o["t"])
        for p in self.plates:
            if p["team_id"] == team_id:
                ev.add(p["t"])
        return sorted(ev)

    def kept_gold(self, pid, team_id, until):
        """Gold gained up to `until`, leaving out every gain that came within 1 s of a non-minion gold event (A16)."""
        ev = self.gold_events(pid, team_id)
        rows = [s for s in self.snaps.get(pid, []) if 0 <= s[0] <= until]
        kept = 0
        for a, b in zip(rows, rows[1:]):
            d = (b[3] or 0) - (a[3] or 0)
            if d <= 0:
                continue
            i = bisect.bisect_left(ev, a[0] - 1)
            if i < len(ev) and ev[i] <= b[0] + 1:
                continue
            kept += d
        return kept


# ------------------------------------------------------------------ CS from gold (A16)

def _ols(X, y):
    n = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(n)] for i in range(n)]
    B = [sum(r[i] * v for r, v in zip(X, y)) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            f = A[j][i] / A[i][i]
            A[j] = [a - f * b for a, b in zip(A[j], A[i])]
            B[j] -= f * B[i]
    w = [0.0] * n
    for i in reversed(range(n)):
        w[i] = (B[i] - sum(A[i][j] * w[j] for j in range(i + 1, n))) / A[i][i]
    return w


def _predict(w, kept, t):
    return w[0] * kept + w[1] * t + w[2]


def cs_training_rows(con, ok):
    """(game_id, era, role, team_id, player_id, t, true_cs, kept_gold) at each game's first checkpoint, lane roles."""
    out = []
    parts = defaultdict(list)
    for p in con.execute("SELECT game_id, player_id, team_id, role FROM participants WHERE role IN ('Top','Mid','Bot')"):
        parts[p["game_id"]].append(p)
    patch = dict(con.execute("SELECT game_id, patch FROM games").fetchall())
    for gid in sorted(ok):
        g = Game(con, gid)
        if g.cp_t is None:
            continue
        for p in parts[gid]:
            c = g.cp.get(p["player_id"])
            if c is None:
                continue
            out.append((gid, (patch[gid] or "").split(".")[0], p["role"], p["team_id"], p["player_id"], g.cp_t,
                        c["minions"], g.kept_gold(p["player_id"], p["team_id"], g.cp_t)))
    return out


def cs_model(rows):
    """Fit on every row; cross-era test (fit on one era, test on the other) on bot laners and lane pairs."""
    w = _ols([[r[7], r[5], 1] for r in rows], [r[6] for r in rows])
    errs, diffs = [], []
    eras = sorted({r[1] for r in rows})
    for test_era in eras:
        train = [r for r in rows if r[1] != test_era]
        test = [r for r in rows if r[1] == test_era]
        if len(train) < 50 or not test:
            continue
        wt = _ols([[r[7], r[5], 1] for r in train], [r[6] for r in train])
        est = {(r[0], r[4]): _predict(wt, r[7], r[5]) for r in test}
        errs += [est[(r[0], r[4])] - r[6] for r in test if r[2] == "Bot"]
        by = defaultdict(list)
        for r in test:
            if r[2] == "Bot":
                by[r[0]].append((r[6], est[(r[0], r[4])]))
        diffs += [(a[0] - b[0], a[1] - b[1]) for v in by.values() if len(v) == 2 for a, b in [v]]
    ae = sorted(abs(e) for e in errs)
    de = sorted(abs(t - e) for t, e in diffs)
    big = [(t, e) for t, e in diffs if abs(e) >= CS_BUCKET]
    acc = {
        "test": "fit on one era (2025 / 2026), tested on the other, against GRID's exact minion count at the ~6:30 "
                "checkpoint; bot laners",
        "players": len(errs), "mae": round(statistics.mean(ae), 2) if ae else None,
        "p90": round(ae[int(0.9 * (len(ae) - 1))], 1) if ae else None, "bias": round(statistics.mean(errs), 2) if errs else None,
        "pairs": len(diffs), "diff_mae": round(statistics.mean(de), 2) if de else None,
        "diff_p90": round(de[int(0.9 * (len(de) - 1))], 1) if de else None,
        "lead_called": len(big), "lead_right_side": sum((t > 0) == (e > 0) for t, e in big),
        "lead_really_5plus": sum(abs(t) >= CS_BUCKET for t, e in big),
        "coef": [round(x, 5) for x in w],
    }
    if big:
        acc["lead_right_side_rate"] = round(acc["lead_right_side"] / len(big), 3)
    return w, acc


# ------------------------------------------------------------------ build

def _duos(parts):
    by = defaultdict(dict)
    for p in parts:
        if p["role"] in ROLES:
            by[p["team_id"]][p["role"]] = p
    return by


def build(con, log=print):
    for t in ("bot_lane", "bot_backs", "bot_drakes"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    games = {g["game_id"]: g for g in con.execute("SELECT * FROM games").fetchall() if g["game_id"] in ok}
    usual = _usual_spawns(con, ok)
    skipped = Counter()

    log("bot lane: fitting CS-from-gold (A16) on the mid-game checkpoints")
    train = cs_training_rows(con, ok)
    w, cs_acc = cs_model(train)
    log(f"bot lane: CS model from {len(train)} lane players; cross-era bot laner error {cs_acc['mae']} CS")

    n = 0
    for gid, g in sorted(games.items(), key=lambda kv: kv[1]["started_at"]):
        parts = con.execute("SELECT * FROM participants WHERE game_id=?", (gid,)).fetchall()
        duos = _duos(parts)
        if len(duos) != 2 or any(set(d) != set(ROLES) for d in duos.values()):
            skipped["game: not one bot laner and one support per team (A1)"] += 1
            continue
        gm = Game(con, gid)
        tids = list(duos)
        share = {tid: gm.lane_share(duos[tid]["Bot"]["player_id"]) for tid in tids}
        laned = all(s is not None and s >= LANED_SHARE for s in share.values())
        if not laned:
            skipped["lane metrics: a bot laner didn't lane bot (lane swap, A15)"] += 1
        est3 = {tid: _predict(w, gm.kept_gold(duos[tid]["Bot"]["player_id"], tid, AT[0]), AT[0]) for tid in tids}
        for tid in tids:
            oid = tids[1] if tid == tids[0] else tids[0]
            me, op = duos[tid], duos[oid]
            a, s, oa, os_ = (me["Bot"]["player_id"], me["Support"]["player_id"], op["Bot"]["player_id"],
                             op["Support"]["player_id"])
            side = me["Bot"]["side"]
            mine, theirs = {a, s}, {oa, os_}
            row = {"lvl2_t": None, "opp_lvl2_t": None, "lvl2_first": None, "lvl2_lead_s": None}
            l2 = [x for x in (gm.level2_t(a), gm.level2_t(s)) if x is not None]
            ol2 = [x for x in (gm.level2_t(oa), gm.level2_t(os_)) if x is not None]
            if laned and l2 and ol2:
                row["lvl2_t"], row["opp_lvl2_t"] = min(l2), min(ol2)
                lead = row["opp_lvl2_t"] - row["lvl2_t"]
                row["lvl2_lead_s"] = lead
                row["lvl2_first"] = "same time" if abs(lead) <= 1 else ("us" if lead > 0 else "them")
            diffs = {}
            for t in AT:
                m = t // 60
                ga, goa = gm.gold_at(a, t), gm.gold_at(oa, t)
                gs, gos = gm.gold_at(s, t), gm.gold_at(os_, t)
                ok_g = laned and None not in (ga, goa, gs, gos)
                diffs[f"adc_gold_diff_{m}"] = ga - goa if ok_g else None
                diffs[f"duo_gold_diff_{m}"] = ga + gs - goa - gos if ok_g else None
                diffs[f"adc_lvl_diff_{m}"] = gm.level_at(a, t) - gm.level_at(oa, t) if laned else None
                diffs[f"sup_lvl_diff_{m}"] = gm.level_at(s, t) - gm.level_at(os_, t) if laned else None
            cs3, ocs3 = (est3[tid], est3[oid]) if laned else (None, None)
            bucket = None
            if cs3 is not None:
                d = cs3 - ocs3
                bucket = "ahead" if d >= CS_BUCKET else "behind" if d <= -CS_BUCKET else "even"
            cp = {k: None for k in ("cp_t", "cp_cs", "cp_opp_cs", "cp_duo_xp_diff", "cp_adc_dmg", "cp_opp_adc_dmg",
                                    "cp_adc_taken", "cp_opp_adc_taken", "cp_sup_vision", "cp_opp_sup_vision")}
            if laned and gm.cp_t is not None and all(p in gm.cp for p in (a, s, oa, os_)):
                c = gm.cp
                cp.update(cp_t=gm.cp_t, cp_cs=c[a]["minions"], cp_opp_cs=c[oa]["minions"],
                          cp_duo_xp_diff=(c[a]["xp"] or 0) + (c[s]["xp"] or 0) - (c[oa]["xp"] or 0) - (c[os_]["xp"] or 0),
                          cp_adc_dmg=c[a]["damage_dealt"], cp_opp_adc_dmg=c[oa]["damage_dealt"],
                          cp_adc_taken=c[a]["damage_taken"], cp_opp_adc_taken=c[oa]["damage_taken"],
                          cp_sup_vision=c[s]["vision_score"], cp_opp_sup_vision=c[os_]["vision_score"])
            team_of = {p["player_id"]: p["team_id"] for p in parts}
            kd = {}
            for t in AT:
                m = t // 60
                kd[f"kills_{m}"] = sum(1 for k in gm.kills if k["t"] <= t and k["victim_id"] in theirs
                                       and team_of.get(k["killer_id"]) == tid) if laned else None
                kd[f"deaths_{m}"] = sum(1 for k in gm.kills if k["t"] <= t and k["victim_id"] in mine) if laned else None
            fk = next((k for k in gm.kills if k["t"] <= AT[1] and k["victim_id"] in mine | theirs), None) if laned else None
            first_kill = None if not fk else ("us" if fk["victim_id"] in theirs else "them")
            plates = sum(1 for p in gm.plates if p["lane"].startswith("bot") and p["t"] <= PLATES_BY and p["team_id"] == tid)
            oplates = sum(1 for p in gm.plates if p["lane"].startswith("bot") and p["t"] <= PLATES_BY and p["team_id"] == oid)
            fwd = gm.forward_share(a, side) if laned else None
            ofwd = gm.forward_share(oa, op["Bot"]["side"]) if laned else None
            con.execute(f"INSERT INTO bot_lane VALUES ({','.join('?' * 53)})", (
                gid, tid, side, oid, g["patch"], int(g["winner_team_id"] == tid),
                a, s, me["Bot"]["champion"], me["Support"]["champion"], oa, os_, op["Bot"]["champion"],
                op["Support"]["champion"], int(laned), share[tid], share[oid],
                row["lvl2_t"], row["opp_lvl2_t"], row["lvl2_first"], row["lvl2_lead_s"],
                diffs["adc_gold_diff_3"], diffs["duo_gold_diff_3"], diffs["adc_lvl_diff_3"], diffs["sup_lvl_diff_3"],
                diffs["adc_gold_diff_6"], diffs["duo_gold_diff_6"], diffs["adc_lvl_diff_6"], diffs["sup_lvl_diff_6"],
                None if cs3 is None else round(cs3, 1), None if ocs3 is None else round(ocs3, 1), bucket,
                *cp.values(), kd["kills_3"], kd["deaths_3"], kd["kills_6"], kd["deaths_6"], first_kill,
                fk["t"] if fk else None, plates if laned else None, oplates if laned else None,
                None if fwd is None else round(fwd, 3), None if ofwd is None else round(ofwd, 3), FEATURE_VERSION))
        _backs(con, gid, gm, duos, parts)
        _drakes(con, gid, g, gm, duos, usual, skipped)
        n += 1
    con.commit()
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    acc["cs_from_gold"] = cs_acc
    acc_path.write_text(json.dumps(acc, indent=1), encoding="utf-8")
    log(f"bot lane v{FEATURE_VERSION} built for {n} games; skipped: {dict(skipped)}")
    return cs_acc


def _first_back(gm, items, kills, pid):
    """(t, after_death, items, in_base) for the player's first purchase after 1:30 (A17)."""
    buys = [i for i in items if i["player_id"] == pid and i["action"] == "purchased" and not i["undone"] and i["t"] > BACK_AFTER]
    if not buys:
        return None
    t = buys[0]["t"]
    died = any(BACK_AFTER < k["t"] <= t and k["victim_id"] == pid for k in kills)
    names = [i["item_name"] for i in buys if i["t"] <= t + BUY_WINDOW and i["item_name"]]
    # Check only: was the player in base around the purchase? A purchase event often carries the position from just
    # before the recall finished, so the purchase's own position isn't enough; snapshots within 15 s are used too.
    x, y = buys[0]["x"], buys[0]["y"]
    near = [s for s in gm.snaps.get(pid, []) if abs(s[0] - t) <= 15]
    in_base = int((x is not None and geo.in_base(x, y)) or any(geo.in_base(s[1], s[2]) for s in near))
    return t, int(died), names, in_base


def _backs(con, gid, gm, duos, parts):
    items = con.execute("SELECT * FROM items WHERE game_id=? ORDER BY t", (gid,)).fetchall()
    tids = list(duos)
    fb = {p["player_id"]: _first_back(gm, items, gm.kills, p["player_id"]) for d in duos.values() for p in d.values()}
    for tid in tids:
        oid = tids[1] if tid == tids[0] else tids[0]
        for role in ROLES:
            p, op, mate = duos[tid][role], duos[oid][role], duos[tid]["Support" if role == "Bot" else "Bot"]
            b, ob, mb = fb[p["player_id"]], fb[op["player_id"]], fb[mate["player_id"]]
            if not b:
                continue
            together = int(bool(mb) and abs(mb[0] - b[0]) <= TOGETHER and not b[1] and not mb[1])
            con.execute("INSERT INTO bot_backs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                gid, p["player_id"], tid, p["side"], role, p["champion"], b[0], b[1], gm.gold_at(p["player_id"], b[0]),
                json.dumps(b[2]), b[3], ob[0] if ob else None, ob[1] if ob else None, mb[0] if mb else None, together,
                FEATURE_VERSION))


def _dist(track, pid, t, point):
    xy = track.at(pid, t)
    return None if xy is None else round(math.dist(xy, point))


def _drakes(con, gid, g, gm, duos, usual, skipped):
    spawns = [s for s in _spawns(con, gid, g["patch"], usual, skipped) if s[0] == "drake"][:DRAKES]
    if not spawns:
        return
    track = Track(con, gid)
    objs = con.execute("SELECT t, target, team_id, player_id FROM objectives WHERE game_id=? AND kind='monster' ORDER BY t",
                       (gid,)).fetchall()
    npc = con.execute("SELECT npc, t FROM npc_spawns WHERE game_id=? ORDER BY t", (gid,)).fetchall()
    pit = PIT["drake"]
    tids = list(duos)
    for _, nth, spawn in spawns:
        nxt = next((r["t"] for r in npc if r["npc"].endswith("Drake") and r["t"] > spawn + 60), None)
        take = _take(objs, "drake", spawn, nxt)
        hi = min(take[1], spawn + 90) if take else spawn + 90
        arr = {}
        for tid in tids:
            a = track.arrival(duos[tid]["Bot"]["player_id"], pit, spawn - 90, hi, spawn)
            s = track.arrival(duos[tid]["Support"]["player_id"], pit, spawn - 90, hi, spawn)
            arr[tid] = (a, s, None if a is None or s is None else max(a, s))
        for tid in tids:
            oid = tids[1] if tid == tids[0] else tids[0]
            a, s, duo = arr[tid]
            opp = arr[oid][2]
            if duo is None and opp is None:
                first, lead = "neither", None
            elif opp is None:
                first, lead = "only us", None
            elif duo is None:
                first, lead = "only them", None
            elif abs(duo - opp) <= 2:
                first, lead = "same time", opp - duo
            else:
                first, lead = ("us" if duo < opp else "them"), opp - duo
            ap, sp = duos[tid]["Bot"]["player_id"], duos[tid]["Support"]["player_id"]
            at_take = None
            if take:
                da, ds = _dist(track, ap, take[1], pit), _dist(track, sp, take[1], pit)
                at_take = int(da is not None and ds is not None and max(da, ds) <= AT_TAKE)
            con.execute("INSERT INTO bot_drakes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                gid, tid, duos[tid]["Bot"]["side"], nth, spawn, a, s, duo, opp, first, lead,
                int(duo is not None and duo <= spawn), _dist(track, ap, spawn - 60, pit), _dist(track, sp, spawn - 60, pit),
                _dist(track, ap, spawn, pit), _dist(track, sp, spawn, pit),
                "none" if not take else ("us" if take[0] == tid else "them"), take[1] if take else None, at_take,
                FEATURE_VERSION))


# ------------------------------------------------------------------ report: validation, league, links, team

def _rows(con, table):
    ok = db.usable_game_ids(con)
    return [dict(r) for r in con.execute(f"SELECT * FROM {table}") if r["game_id"] in ok]


def _share(rows, pred, among=lambda r: True):
    sub = [r for r in rows if among(r)]
    return sum(1 for r in sub if pred(r)), len(sub)


def _fmt_rate(k, n):
    from .profile import wilson
    if not n:
        return "—"
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} ({k}/{n}, {lo:.0%}–{hi:.0%})"


def _mean(vals, signed=True, digits=0):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "—"
    f = f"{'+' if signed else ''}.{digits}f"
    m = statistics.mean(vals)
    if len(vals) < 2:
        return f"{m:{f}} (n={len(vals)})"
    h = 1.96 * statistics.stdev(vals) / math.sqrt(len(vals))
    return f"{m:{f}} ({m - h:{f}} to {m + h:{f}}, n={len(vals)})"


def _duo_dist(r):
    if r is None or r["adc_dist_0"] is None or r["sup_dist_0"] is None:
        return None
    return (r["adc_dist_0"] + r["sup_dist_0"]) / 2


def _mcnemar_p(b, c):
    """Exact two-sided McNemar test on the discordant pairs (b: only the race winner had it, c: only the loser)."""
    n = b + c
    if n == 0:
        return None
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def level2_links(lane):
    """What winning the level-2 race goes with (association). One comparison per game: the duo that won the race vs
    the duo that lost it, same game (paired), exact McNemar test. Ties ('same time') and undecided races left out."""
    by = defaultdict(dict)
    for r in lane:
        if r["lvl2_first"] in ("us", "them"):
            by[r["game_id"]][r["lvl2_first"]] = r
    pairs = [(v["us"], v["them"]) for v in by.values() if "us" in v and "them" in v]
    tests = [
        ("Gets the first kill in bot lane (before 6:00)", lambda r: r["first_bot_kill"] == "us", lambda r: r["first_bot_kill"] is not None),
        ("Kills someone in the enemy duo before 3:00", lambda r: r["kills_3"] > 0, lambda r: r["kills_3"] is not None),
        ("Loses someone in the duo before 3:00", lambda r: r["deaths_3"] > 0, lambda r: r["deaths_3"] is not None),
        ("Loses someone in the duo before 6:00", lambda r: r["deaths_6"] > 0, lambda r: r["deaths_6"] is not None),
        ("Bot laner ahead in gold at 3:00", lambda r: r["adc_gold_diff_3"] > 0, lambda r: r["adc_gold_diff_3"] is not None),
        ("Bot laner ahead in gold at 6:00", lambda r: r["adc_gold_diff_6"] > 0, lambda r: r["adc_gold_diff_6"] is not None),
        ("Bot laner ahead in CS at the ~6:30 checkpoint", lambda r: r["cp_cs"] > r["cp_opp_cs"], lambda r: r["cp_cs"] is not None),
        ("More bot plates by 14:00", lambda r: r["plates_14"] > r["opp_plates_14"], lambda r: r["plates_14"] is not None),
        ("Wins the game", lambda r: r["won"] == 1, lambda r: True),
    ]
    out = []
    for label, pred, has in tests:
        ps = [(w, l) for w, l in pairs if has(w) and has(l)]
        kw, kl = sum(pred(w) for w, _ in ps), sum(pred(l) for _, l in ps)
        b = sum(1 for w, l in ps if pred(w) and not pred(l))
        c = sum(1 for w, l in ps if pred(l) and not pred(w))
        p = _mcnemar_p(b, c)
        out.append({"outcome": label, "games": len(ps), "won_race": [kw, len(ps)], "lost_race": [kl, len(ps)],
                    "p": None if p is None else round(p, 4)})
    return out


def report(con, team_name=None):
    from . import profile
    lane, backs, drakes = _rows(con, "bot_lane"), _rows(con, "bot_backs"), _rows(con, "bot_drakes")
    acc = json.loads((paths.OUT / "accuracy.json").read_text()).get("cs_from_gold", {}) if (paths.OUT / "accuracy.json").exists() else {}
    laned = [r for r in lane if r["laned"]]
    L = ["# Bot lane (bot laner + support)\n",
         "> **Event** = recorded by GRID: level-ups, gold earned, kills, plates, purchases, drake spawns and takes, and the "
         "exact CS / XP / damage / vision at GRID's mid-game checkpoint (~6:30). **Derived**: who laned bot and forward "
         "positioning (A15), CS lead at 3:00 from gold (A16), first back = first purchase after 1:30 (A17), duo arrival "
         "at the drake pit (A18). No wave or minion-position data: push, freeze and slow-push aren't measured.\n",
         f"{len({r['game_id'] for r in lane})} games; {len(laned) // 2} with both bot laners in bot lane "
         f"({(len(lane) - len(laned)) // 2} lane swaps left out of lane metrics).\n",
         "## Checks\n"]
    if acc:
        L.append(f"- **CS from gold (A16)**, {acc['test']}: off by {acc['mae']} CS on average (90% within {acc['p90']}), "
                 f"bias {acc['bias']:+}; lane CS difference off by {acc['diff_mae']} (90% within {acc['diff_p90']}). "
                 f"When the estimate says one bot laner leads by {CS_BUCKET}+, that player really is ahead in "
                 f"{acc['lead_right_side']}/{acc['lead_called']} lanes, and really {CS_BUCKET}+ ahead in "
                 f"{acc['lead_really_5plus']}/{acc['lead_called']}. Only checkable at ~6:30; the 3:00 estimate uses the same formula.")
    cp = [r for r in laned if r["cp_t"] is not None]
    L.append(f"- **Checkpoint coverage:** {len(cp)}/{len(laned)} laned duo-games have a GRID checkpoint between "
             f"{CHECKPOINT[0] // 60}:{CHECKPOINT[0] % 60:02d} and {CHECKPOINT[1] // 60}:00 "
             f"(median {statistics.median([r['cp_t'] for r in cp]) // 60 if cp else '—'} min).")
    k, n = _share(backs, lambda r: r["in_base"] == 1, lambda r: r["in_base"] is not None)
    L.append(f"- **First back (A17):** the player was seen in base within 15 s of {_fmt_rate(k, n)} first purchases "
             "after 1:30 (positions are sparse, so a short recall can fall between two snapshots).")
    for grp, lab in ((("us", "only us"), "won"), (("them", "only them"), "lost")):
        kk, nn = _share(drakes, lambda r: r["taken_by"] == "us", lambda r, g=grp: r["first"] in g and r["taken_by"] != "none")
        L.append(f"- **Drake setup (A18):** team took the drake when its duo **{lab}** the race: {_fmt_rate(kk, nn)}")
    pair = defaultdict(list)
    for r in drakes:
        pair[(r["game_id"], r["nth"])].append(r)
    for nth in range(1, DRAKES + 1):
        cl, fa = [0, 0], [0, 0]
        for r in drakes:
            if r["nth"] != nth or r["taken_by"] == "none":
                continue
            o = next((v for v in pair[(r["game_id"], nth)] if v["team_id"] != r["team_id"]), None)
            d = _duo_dist(r)
            od = _duo_dist(o) if o else None
            if d is None or od is None:
                continue
            if d <= od - CLOSER:
                cl[0] += r["taken_by"] == "us"; cl[1] += 1
            elif d >= od + CLOSER:
                fa[0] += r["taken_by"] == "us"; fa[1] += 1
        L.append(f"- **Drake {nth}, duo closer to the pit at spawn** (by {CLOSER}+ units): team took it {_fmt_rate(*cl)}; "
                 f"when further: {_fmt_rate(*fa)}")
    L.append("\n## Level-2 race: what it goes with (association, league-wide)\n\nOne row per game: the duo that hit "
             "level 2 first vs the duo that didn't, same game (exact McNemar test on the games where only one of them "
             "had it). Gold and CS leads partly *are* the race (reaching level 2 first means more of the first wave was "
             "killed), so they confirm the race measures something real rather than show a consequence.\n\n"
             "| Outcome | Race winner | Race loser | p |\n|---|---|---|---|")
    links = level2_links(lane)
    for x in links:
        p = "—" if x["p"] is None else f"{x['p']:.3g}"
        L.append(f"| {x['outcome']} | {_fmt_rate(*x['won_race'])} | {_fmt_rate(*x['lost_race'])} | {p} |")
    L.append("\n## League baseline (laned duo-games)\n")
    race = [r for r in laned if r["lvl2_first"]]
    L.append(f"- Level 2 race decided (not same time): {_fmt_rate(*_share(race, lambda r: r['lvl2_first'] != 'same time'))}; "
             f"median first level 2 at {statistics.median([r['lvl2_t'] for r in race]) if race else '—'} s")
    L.append(f"- First back: median {statistics.median([r['t'] for r in backs]) if backs else '—'} s; after a death "
             f"{_fmt_rate(*_share(backs, lambda r: r['after_death']))}; duo backed together "
             f"{_fmt_rate(*_share(backs, lambda r: r['together'], lambda r: r['role'] == 'Bot'))}")
    for nth in range(1, DRAKES + 1):
        d = [r for r in drakes if r["nth"] == nth]
        L.append(f"- Drake {nth}: bot duo in position by spawn {_fmt_rate(*_share(d, lambda r: r['in_position']))}; "
                 f"duo arrived at all (by the take or 90 s) {_fmt_rate(*_share(d, lambda r: r['duo_arrival'] is not None))}; "
                 f"median bot laner distance to the pit 60 s before spawn "
                 f"{statistics.median([r['adc_dist_60'] for r in d if r['adc_dist_60'] is not None]) if d else '—'}; "
                 f"duo there for the take {_fmt_rate(*_share(d, lambda r: r['duo_at_take'], lambda r: r['duo_at_take'] is not None))}")
    team = {}
    if team_name:
        tid = profile.team_id_for(con, team_name)
        mine = [r for r in laned if r["team_id"] == tid]
        mb = [r for r in backs if r["team_id"] == tid]
        md = [r for r in drakes if r["team_id"] == tid]
        L.append(f"\n## {team_name}\n")
        L.append(f"- Level-2 race won: {_fmt_rate(*_share(mine, lambda r: r['lvl2_first'] == 'us', lambda r: r['lvl2_first'] in ('us', 'them')))} "
                 f"(league 50% by construction)")
        for m in (3, 6):
            L.append(f"- At {m}:00, bot laner gold vs lane opponent: {_mean([r[f'adc_gold_diff_{m}'] for r in mine])}; "
                     f"duo gold: {_mean([r[f'duo_gold_diff_{m}'] for r in mine])}")
        L.append(f"- Estimated CS at 3:00 (A16): ahead {CS_BUCKET}+ {_fmt_rate(*_share(mine, lambda r: r['cs3_bucket'] == 'ahead', lambda r: r['cs3_bucket']))}, "
                 f"behind {CS_BUCKET}+ {_fmt_rate(*_share(mine, lambda r: r['cs3_bucket'] == 'behind', lambda r: r['cs3_bucket']))}")
        L.append(f"- Exact CS diff at the ~6:30 checkpoint (event): {_mean([r['cp_cs'] - r['cp_opp_cs'] for r in mine if r['cp_cs'] is not None])}")
        L.append(f"- First bot kill before 6:00 is ours: {_fmt_rate(*_share(mine, lambda r: r['first_bot_kill'] == 'us', lambda r: r['first_bot_kill']))}")
        L.append(f"- Bot plates by 14:00: {_mean([r['plates_14'] for r in mine], False, 1)} vs enemy "
                 f"{_mean([r['opp_plates_14'] for r in mine], False, 1)} (league {_mean([r['plates_14'] for r in laned], False, 1)})")
        L.append(f"- First back (bot laner): median {statistics.median([r['t'] for r in mb if r['role'] == 'Bot']) if mb else '—'} s; "
                 f"together with support {_fmt_rate(*_share(mb, lambda r: r['together'], lambda r: r['role'] == 'Bot'))}")
        L.append(f"- Drake 1, duo in position by spawn: {_fmt_rate(*_share(md, lambda r: r['in_position'], lambda r: r['nth'] == 1))}")
        team = {"games": len(mine)}
    md = "\n".join(L) + "\n"
    (paths.OUT / "bot_lane.md").write_text(md, encoding="utf-8")
    (paths.OUT / "bot_lane.json").write_text(json.dumps({"cs_from_gold": acc, "level2_links": links, "team": team},
                                                        indent=1), encoding="utf-8")
    return md
