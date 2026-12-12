"""Top lane analyzer (docs/top-analyzer.md): three Fog Reads for the top laner.

Tables (one build, every usable game):
  top_lane   one row per top laner per game: the 1v1 against the enemy top laner
             gold and levels at 3:00 / 6:00 / 10:00 (event), exact CS / XP / damage at the first mid-game checkpoint
             (event), solo kills and deaths, deaths with the enemy jungler involved, plates by 14:00 and who loses the
             top outer tower first (events), ganks top by each jungler before 14:00 (derived, A4), forward position
             (derived, A19)
  top_tp     one row per Teleport (derived, A20): when, from where, where it landed, and what followed within 30 s
             (events: takedowns, his death, objectives his team took)
  top_side   one row per top laner per game: where he spends 14:00-25:00 (derived, A21): on a side lane alone,
             grouped with two or more teammates, in the enemy half of a side lane

Facts come from extract.py (snapshots, kills, levels, checkpoints, plates, objectives). Summoner spells aren't in the
feed: Teleports are read from movement (a long jump faster than any walk or dash, A20). Games where either top laner
didn't lane top (lane swaps, A19) keep their top_lane row with laned=0 and are left out of every lane metric.
"""
import bisect
import json
import math
import statistics
from collections import Counter, defaultdict

from . import db, geo, paths

FEATURE_VERSION = 1
# Top lane geometry (A19): like bot lane (A15), the pro top lane cuts the corner, so lane progress is measured along
# the straight line between the two top outer towers (average positions in objectives). 0 = blue tower, L = red.
BLUE_T1, RED_T1 = (1344, 10563), (4207, 13516)
LANE_LEN = math.dist(BLUE_T1, RED_T1)
LANE_WIDTH = 1500
LANE_FROM, LANE_TO = 90, 360        # "laned top" is judged on 1:30-6:00
LANED_SHARE = 0.5
AT = (180, 360, 600)                # 3:00, 6:00, 10:00
CHECKPOINT = (270, 600)             # first GRID full-state resend in this window (as bot lane)
EARLY = 840                         # 14:00: plates fall, laning phase ends
# Teleport (A20)
TP_MIN_DIST = 4000                  # units between two consecutive alive positions
TP_MIN_SPEED = 2000                 # units/s; the fastest walk + dashes in the data stay well under it
TP_BASE_CLEAR = 3500                # landing at least this far from both fountains (recalls land in base)
# A Teleport that lands just before a longer gap between samples looks slower than TP_MIN_SPEED, so also: a move
# starting out of base that's more than TP_WALK_EXTRA beyond walking TP_WALK units/s for the gap (homeguard after a
# recall is far faster than walking, hence the start-out-of-base condition).
TP_WALK = 650
TP_WALK_EXTRA = 3000
TP_WALK_GAP = 8                     # only gaps up to this many seconds
TP_START_CLEAR = 5000
TP_UNTIL = 1500                     # Teleports before 25:00
TP_FOLLOW = 30                      # outcome window after landing, s
TP_NEAR = 3000                      # a takedown / objective counts when within this many units of the landing
# Side lane (A21)
SIDE_FROM, SIDE_TO = 840, 1500      # 14:00-25:00
NEAR_MATE = 2500                    # teammate "with him" within this many units
GROUPED = 2                         # grouped = at least two teammates near

SCHEMA = """
CREATE TABLE top_lane (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, opp_id TEXT, champion TEXT, opp_champion TEXT,
  patch TEXT, game_date TEXT, won INT, laned INT, lane_share REAL, opp_lane_share REAL,
  gold_diff_3 INT, gold_diff_6 INT, gold_diff_10 INT, lvl_diff_3 INT, lvl_diff_6 INT, lvl_diff_10 INT,
  cp_t INT, cp_cs INT, cp_opp_cs INT, cp_xp_diff INT, cp_dmg INT, cp_opp_dmg INT,
  solo_kills INT, solo_deaths INT, deaths INT, deaths_jungler INT, kills INT,
  first_lane_death TEXT, first_lane_death_t INT,
  enemy_jg_ganks INT, enemy_jg_gank_kills INT, own_jg_ganks INT,
  plates INT, opp_plates INT, first_tower TEXT, first_tower_t INT,
  forward_share REAL, opp_forward_share REAL, feature_version INT,
  PRIMARY KEY (game_id, player_id));
CREATE TABLE top_tp (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, champion TEXT, seq INT, t0 INT, t1 INT,
  x0 REAL, y0 REAL, x1 REAL, y1 REAL, dist INT, from_base INT, origin TEXT, dest TEXT,
  team_takedowns INT, his_takedowns INT, died INT, objective TEXT, outcome TEXT, feature_version INT,
  PRIMARY KEY (game_id, player_id, seq));
CREATE TABLE top_side (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, champion TEXT, samples INT,
  side_lane_share REAL, alone_share REAL, grouped_share REAL, enemy_half_share REAL,
  top_share REAL, bot_share REAL, structures_near INT, feature_version INT,
  PRIMARY KEY (game_id, player_id));
"""


# ------------------------------------------------------------------ geometry (A19)

def lane_progress(x, y):
    """Distance along the top lane from the blue outer tower toward the red one, or None if off top lane."""
    vx, vy = RED_T1[0] - BLUE_T1[0], RED_T1[1] - BLUE_T1[1]
    u = ((x - BLUE_T1[0]) * vx + (y - BLUE_T1[1]) * vy) / LANE_LEN
    d = abs((x - BLUE_T1[0]) * vy - (y - BLUE_T1[1]) * vx) / LANE_LEN
    return u if d < LANE_WIDTH and -800 < u < LANE_LEN + 800 else None


def from_own_tower(progress, side):
    return progress if side == "blue" else LANE_LEN - progress


def tp_dest(x, y, side):
    """Coarse landing area for a Teleport, from the top laner's point of view."""
    for name, p in geo.PITS.items():
        if math.dist((x, y), p) < 2000:
            return "drake" if name.startswith("Dragon") else "baron / grubs"
    lane = geo.lane_at(x, y)
    if lane:
        return f"{lane.lower()} lane"
    if abs((x + y) - geo.MAP_SIZE) < 1600:
        return "river"
    own = (x + y < geo.MAP_SIZE) == (side == "blue")
    return "own jungle" if own else "enemy jungle"


# ------------------------------------------------------------------ per-game data

class Game:
    def __init__(self, con, gid):
        self.gid = gid
        self.snaps = defaultdict(list)            # pid -> [(t, x, y, gold, alive)]
        for r in con.execute("SELECT player_id, t, x, y, gold_total, alive FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.snaps[r[0]].append((r[1], r[2], r[3], r[4], r[5]))
        self.ts = {p: [s[0] for s in rows] for p, rows in self.snaps.items()}
        self.kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.levels = defaultdict(list)
        for r in con.execute("SELECT player_id, t, level FROM levels WHERE game_id=? ORDER BY t", (gid,)):
            self.levels[r[0]].append((r[1], r[2]))
        self.objs = con.execute("SELECT * FROM objectives WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.plates = con.execute("SELECT * FROM plates WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        self.ganks = con.execute("SELECT * FROM jg_ganks WHERE game_id=?", (gid,)).fetchall()
        cps = con.execute("SELECT * FROM checkpoints WHERE game_id=? AND t BETWEEN ? AND ? ORDER BY t",
                          (gid, *CHECKPOINT)).fetchall()
        self.cp_t = cps[0]["t"] if cps else None
        self.cp = {r["player_id"]: r for r in cps if r["t"] == self.cp_t}

    def gold_at(self, pid, t):
        i = bisect.bisect_right(self.ts.get(pid, []), t) - 1
        return self.snaps[pid][i][3] if i >= 0 else None

    def pos_at(self, pid, t, hold=20):
        i = bisect.bisect_right(self.ts.get(pid, []), t) - 1
        if i < 0 or t - self.snaps[pid][i][0] > hold or not self.snaps[pid][i][4]:
            return None
        return self.snaps[pid][i][1:3]

    def level_at(self, pid, t):
        lv = 1
        for tt, l in self.levels.get(pid, []):
            if tt > t:
                break
            lv = l
        return lv

    def lane_rows(self, pid):
        return [s for s in self.snaps.get(pid, []) if LANE_FROM <= s[0] <= LANE_TO and s[4]]

    def lane_share(self, pid):
        rows = self.lane_rows(pid)
        return sum(lane_progress(s[1], s[2]) is not None for s in rows) / len(rows) if rows else None

    def forward_share(self, pid, side):
        prog = [lane_progress(s[1], s[2]) for s in self.lane_rows(pid)]
        prog = [p for p in prog if p is not None]
        return sum(from_own_tower(p, side) > LANE_LEN / 2 for p in prog) / len(prog) if prog else None


def teleports(snaps, until=TP_UNTIL):
    """Long fast jumps between consecutive alive positions that don't land in base (A20): [(t0, t1, x0, y0, x1, y1, d)]."""
    out = []
    for a, b in zip(snaps, snaps[1:]):
        if b[0] > until:
            break
        if not (a[4] and b[4]):
            continue
        d = math.dist(a[1:3], b[1:3])
        dt = b[0] - a[0]
        fast = d / max(dt, 1) > TP_MIN_SPEED
        beyond_walk = dt <= TP_WALK_GAP and d - dt * TP_WALK > TP_WALK_EXTRA and \
            min(math.dist(a[1:3], f) for f in geo.FOUNTAIN.values()) > TP_START_CLEAR
        if d > TP_MIN_DIST and (fast or beyond_walk) and \
                min(math.dist(b[1:3], f) for f in geo.FOUNTAIN.values()) > TP_BASE_CLEAR:
            out.append((a[0], b[0], a[1], a[2], b[1], b[2], round(d)))
    return out


# ------------------------------------------------------------------ build

def build(con, log=print):
    for t in ("top_lane", "top_tp", "top_side"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    games = {g["game_id"]: g for g in con.execute("SELECT * FROM games").fetchall() if g["game_id"] in ok}
    skipped = Counter()
    n = 0
    for gid, g in sorted(games.items(), key=lambda kv: kv[1]["started_at"]):
        parts = con.execute("SELECT * FROM participants WHERE game_id=?", (gid,)).fetchall()
        by = defaultdict(dict)
        for p in parts:
            by[p["team_id"]][p["role"]] = p
        tops = {tid: r.get("Top") for tid, r in by.items()}
        if len(tops) != 2 or None in tops.values():
            skipped["game: not one top laner per team (A1)"] += 1
            continue
        gm = Game(con, gid)
        tids = list(tops)
        share = {tid: gm.lane_share(tops[tid]["player_id"]) for tid in tids}
        laned = all(s is not None and s >= LANED_SHARE for s in share.values())
        if not laned:
            skipped["lane metrics: a top laner didn't lane top (lane swap, A19)"] += 1
        team_of = {p["player_id"]: p["team_id"] for p in parts}
        for tid in tids:
            oid = tids[1] if tid == tids[0] else tids[0]
            me, op = tops[tid], tops[oid]
            _lane_row(con, g, gm, me, op, tid, oid, share, laned, by, team_of)
            _tps(con, gm, me, tid, team_of)
            _side(con, gm, me, tid, by[tid])
        n += 1
    con.commit()
    log(f"top lane v{FEATURE_VERSION} built for {n} games; skipped: {dict(skipped)}")
    return n


def _lane_row(con, g, gm, me, op, tid, oid, share, laned, by, team_of):
    pid, opid, side = me["player_id"], op["player_id"], me["side"]
    gd, ld = {}, {}
    for t in AT:
        a, b = gm.gold_at(pid, t), gm.gold_at(opid, t)
        gd[t] = a - b if laned and None not in (a, b) else None
        ld[t] = gm.level_at(pid, t) - gm.level_at(opid, t) if laned else None
    cp = [None] * 6
    if laned and gm.cp_t is not None and pid in gm.cp and opid in gm.cp:
        c, o = gm.cp[pid], gm.cp[opid]
        cp = [gm.cp_t, c["minions"], o["minions"], (c["xp"] or 0) - (o["xp"] or 0), c["damage_dealt"], o["damage_dealt"]]
    ejg = by[oid]["Jungle"]["player_id"] if by[oid].get("Jungle") else None
    jg = by[tid]["Jungle"]["player_id"] if by[tid].get("Jungle") else None
    early = [k for k in gm.kills if k["t"] <= EARLY]
    ass = lambda k: json.loads(k["assists"] or "[]")
    solo_k = sum(1 for k in early if k["killer_id"] == pid and k["victim_id"] == opid and not ass(k))
    solo_d = sum(1 for k in early if k["killer_id"] == opid and k["victim_id"] == pid and not ass(k))
    deaths = [k for k in early if k["victim_id"] == pid]
    deaths_jg = sum(1 for k in deaths if ejg and (k["killer_id"] == ejg or ejg in ass(k)))
    kills = sum(1 for k in early if k["killer_id"] == pid)
    fl = next((k for k in early if k["victim_id"] in (pid, opid)), None)
    first_death = None if not fl else ("him" if fl["victim_id"] == pid else "opponent")
    eg = [x for x in gm.ganks if x["player_id"] == ejg and x["lane"] == "Top" and x["t0"] <= EARLY]
    og = [x for x in gm.ganks if x["player_id"] == jg and x["lane"] == "Top" and x["t0"] <= EARLY]
    plates = sum(1 for p in gm.plates if p["lane"].startswith("top") and p["t"] <= EARLY and p["team_id"] == tid)
    oplates = sum(1 for p in gm.plates if p["lane"].startswith("top") and p["t"] <= EARLY and p["team_id"] == oid)
    osd = op["side"]
    ft = next((o for o in gm.objs if o["kind"] == "structure" and o["target"] in (f"{side}-turret-top-1", f"{osd}-turret-top-1")), None)
    first_tower = None if not ft else ("us" if ft["target"].startswith(osd) else "them")
    fwd = gm.forward_share(pid, side) if laned else None
    ofwd = gm.forward_share(opid, osd) if laned else None
    lane = (lambda v: v if laned else None)
    con.execute(f"INSERT INTO top_lane VALUES ({','.join('?' * 42)})", (
        g["game_id"], pid, tid, side, opid, me["champion"], op["champion"], g["patch"], (g["started_at"] or "")[:10],
        int(g["winner_team_id"] == tid), int(laned), share[tid], share[oid],
        gd[180], gd[360], gd[600], ld[180], ld[360], ld[600], *cp,
        lane(solo_k), lane(solo_d), lane(len(deaths)), lane(deaths_jg), lane(kills),
        lane(first_death), fl["t"] if fl and laned else None,
        lane(len(eg)), lane(sum(1 for x in eg if x["outcome"] in ("kill", "trade"))), lane(len(og)),
        lane(plates), lane(oplates), first_tower, ft["t"] if ft else None,
        None if fwd is None else round(fwd, 3), None if ofwd is None else round(ofwd, 3), FEATURE_VERSION))


def _tps(con, gm, me, tid, team_of):
    pid, side = me["player_id"], me["side"]
    for seq, (t0, t1, x0, y0, x1, y1, d) in enumerate(teleports(gm.snaps.get(pid, []))):
        near = lambda k: k["vx"] is not None and math.dist((k["vx"], k["vy"]), (x1, y1)) <= TP_NEAR
        win = [k for k in gm.kills if t1 - 5 <= k["t"] <= t1 + TP_FOLLOW]
        team_td = [k for k in win if team_of.get(k["killer_id"]) == tid and team_of.get(k["victim_id"]) != tid and near(k)]
        his_td = [k for k in team_td if k["killer_id"] == pid or pid in json.loads(k["assists"] or "[]")]
        died = int(any(k["victim_id"] == pid for k in win))
        obj = next((o for o in gm.objs if t1 <= o["t"] <= t1 + 60 and o["team_id"] == tid and o["kind"] in ("monster", "structure")
                    and o["x"] is not None and math.dist((o["x"], o["y"]), (x1, y1)) <= TP_NEAR
                    and not (o["target"] or "").startswith("riftScuttler")), None)
        if his_td and not died:
            outcome = "takedown"
        elif his_td and died:
            outcome = "trade"
        elif died:
            outcome = "died"
        elif obj:
            outcome = "objective"
        else:
            outcome = "nothing"
        from_base = int(geo.in_base(x0, y0))
        origin = "base" if from_base else (geo.lane_at(x0, y0) or "map").lower()
        con.execute(f"INSERT INTO top_tp VALUES ({','.join('?' * 22)})", (
            gm.gid, pid, tid, side, me["champion"], seq, t0, t1, x0, y0, x1, y1, d, from_base, origin,
            tp_dest(x1, y1, side), len(team_td), len(his_td), died, obj["target"] if obj else None, outcome, FEATURE_VERSION))


def _side(con, gm, me, tid, mates):
    pid, side = me["player_id"], me["side"]
    rows = [s for s in gm.snaps.get(pid, []) if SIDE_FROM <= s[0] <= SIDE_TO and s[4] and not geo.in_base(s[1], s[2])]
    if len(rows) < 30:
        return
    others = [p["player_id"] for r, p in mates.items() if p["player_id"] != pid]
    on_side = alone = grouped = enemy_half = top = bot = 0
    for t, x, y, _, _ in rows:
        n_near = sum(1 for o in others if (q := gm.pos_at(o, t, 5)) and math.dist(q, (x, y)) <= NEAR_MATE)
        grouped += n_near >= GROUPED
        lane = geo.lane_at(x, y)
        if lane in ("Top", "Bot"):
            on_side += 1
            top += lane == "Top"
            bot += lane == "Bot"
            alone += n_near == 0
            enemy_half += (x + y > geo.MAP_SIZE) == (side == "blue")
    n = len(rows)
    # Check only: enemy side-lane structures his team destroyed 14:00-25:00 while he stood within 3,000 units.
    st = 0
    for o in gm.objs:
        if o["kind"] == "structure" and SIDE_FROM <= o["t"] <= SIDE_TO and o["team_id"] == tid and o["x"] is not None \
                and ("-top-" in o["target"] or "-bot-" in o["target"]):
            q = gm.pos_at(pid, o["t"], 10)
            st += bool(q and math.dist(q, (o["x"], o["y"])) <= 3000)
    con.execute(f"INSERT INTO top_side VALUES ({','.join('?' * 14)})", (
        gm.gid, pid, tid, side, me["champion"], n, round(on_side / n, 3), round(alone / n, 3), round(grouped / n, 3),
        round(enemy_half / n, 3), round(top / n, 3), round(bot / n, 3), st, FEATURE_VERSION))


# ------------------------------------------------------------------ checks + report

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


def _mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def tp_check(con, sample=400):
    """False-positive check for A20: run the same rule on junglers and bot laners, who don't take Teleport."""
    ok = sorted(db.usable_game_ids(con))
    step = max(1, len(ok) // sample)
    picked = ok[::step][:sample]
    out = {}
    for role in ("Top", "Jungle", "Bot"):
        k = n = 0
        for gid in picked:
            for (pid,) in con.execute("SELECT player_id FROM participants WHERE game_id=? AND role=?", (gid, role)):
                snaps = [tuple(r) for r in con.execute(
                    "SELECT t, x, y, gold_total, alive FROM snapshots WHERE game_id=? AND player_id=? AND t<=? ORDER BY t",
                    (gid, pid, TP_UNTIL))]
                k += len(teleports(snaps))
                n += 1
        out[role] = {"players": n, "per_game": round(k / n, 3) if n else None}
    top = out["Top"]["per_game"] or 0
    noise = statistics.mean([out["Jungle"]["per_game"] or 0, out["Bot"]["per_game"] or 0])
    out["est_false_share"] = round(noise / top, 3) if top else None
    out["test"] = ("same rule on junglers and bot laners (no Teleport in pro play, bar the odd bot mage), "
                   f"{len(picked)} games before 25:00")
    return out


def _rows(con, table):
    ok = db.usable_game_ids(con)
    return [dict(r) for r in con.execute(f"SELECT * FROM {table}") if r["game_id"] in ok]


def report(con, team_name=None):
    from . import profile
    lane, tps, side = _rows(con, "top_lane"), _rows(con, "top_tp"), _rows(con, "top_side")
    laned = [r for r in lane if r["laned"]]
    chk = tp_check(con)
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    acc["top_teleport"] = chk
    acc_path.write_text(json.dumps(acc, indent=1), encoding="utf-8")
    games = len({r["game_id"] for r in lane})
    L = ["# Top lane\n",
         "> **Event** = recorded by GRID: gold earned, level-ups, kills with assists, plates, towers, objectives, and "
         "exact CS / XP / damage at GRID's mid-game checkpoint (~6:30). **Derived**: who laned top and forward "
         "position (A19), Teleports (A20, summoner spells aren't in the feed), side-lane time (A21), jungle ganks (A4). "
         "No minion data: wave state isn't measured.\n",
         f"{games} games; {len(laned) // 2} with both top laners in top lane ({(len(lane) - len(laned)) // 2} lane swaps "
         "left out of lane metrics).\n", "## Checks\n",
         f"- **Teleport rule (A20)**, {chk['test']}: top laners {chk['Top']['per_game']} per game, junglers "
         f"{chk['Jungle']['per_game']}, bot laners {chk['Bot']['per_game']}. If junglers' and bot laners' rate is all "
         f"noise, about **{chk['est_false_share']:.0%}** of top laners' detected Teleports aren't Teleports. Missed "
         "Teleports (a gap in positions around the jump) can't be counted.",
         ]
    cp = [r for r in laned if r["cp_t"] is not None]
    L.append(f"- **Checkpoint coverage:** {len(cp)}/{len(laned)} laned top-laner games have a GRID checkpoint between "
             f"4:30 and 10:00.")
    srt = sorted(side, key=lambda r: r["alone_share"])
    third = len(srt) // 3
    lo, hi = srt[:third], srt[-third:]
    if third:
        L.append(f"- **Side lane (A21) vs towers (events):** enemy side-lane structures his team took 14:00–25:00 with "
                 f"him within 3,000 units, per game: {_mean([r['structures_near'] for r in hi], False, 2)} for the third "
                 f"of games where he was most alone on a side lane (≥{hi[0]['alone_share']:.0%} of the time), "
                 f"{_mean([r['structures_near'] for r in lo], False, 2)} for the least alone third "
                 f"(≤{lo[-1]['alone_share']:.0%}). Positions and towers only; not proof of a split-push plan.")
    L.append("\n## League baseline (top laners)\n")
    L.append(f"- Solo kills before 14:00 per game: {_mean([r['solo_kills'] for r in laned], False, 2)}; deaths "
             f"{_mean([r['deaths'] for r in laned], False, 2)}, with the enemy jungler involved "
             f"{_mean([r['deaths_jungler'] for r in laned], False, 2)}")
    L.append(f"- Enemy jungler ganks top before 14:00 (A4): {_mean([r['enemy_jg_ganks'] for r in laned], False, 2)} per game")
    L.append(f"- Top plates by 14:00: {_mean([r['plates'] for r in laned], False, 2)}")
    per_game = Counter((r["game_id"], r["player_id"]) for r in tps)
    n_players = len(lane)
    L.append(f"- Teleports before 25:00 (A20): {len(tps) / n_players:.2f} per game; from base "
             f"{_fmt_rate(*_share(tps, lambda r: r['from_base']))}; first one median "
             f"{_mmss(statistics.median([min(r['t1'] for r in tps if (r['game_id'], r['player_id']) == k) for k in per_game]) if per_game else None)}")
    away = [r for r in tps if r["dest"] != "top lane"]
    L.append(f"- Teleports landing away from top lane: {_fmt_rate(len(away), len(tps))}; where: "
             + ", ".join(f"{d} {c}" for d, c in Counter(r["dest"] for r in away).most_common()))
    L.append(f"- Away-from-top Teleports, outcome within {TP_FOLLOW} s: "
             + ", ".join(f"{o} {_fmt_rate(c, len(away))}" for o, c in Counter(r["outcome"] for r in away).most_common()))
    L.append(f"- 14:00–25:00: share of his time on a side lane {_mean([r['side_lane_share'] * 100 for r in side], False)}, "
             f"alone on a side lane {_mean([r['alone_share'] * 100 for r in side], False)}, grouped with 2+ teammates "
             f"{_mean([r['grouped_share'] * 100 for r in side], False)} (percent of his alive time)")
    if team_name:
        tid = profile.team_id_for(con, team_name)
        mine = [r for r in laned if r["team_id"] == tid]
        mt = [r for r in tps if r["team_id"] == tid]
        ms = [r for r in side if r["team_id"] == tid]
        L.append(f"\n## {team_name}\n")
        for m in (3, 6, 10):
            L.append(f"- Gold vs lane opponent at {m}:00: {_mean([r[f'gold_diff_{m}'] for r in mine])}")
        L.append(f"- Exact CS diff at the ~6:30 checkpoint: {_mean([r['cp_cs'] - r['cp_opp_cs'] for r in mine if r['cp_cs'] is not None])}")
        L.append(f"- Solo kills / solo deaths before 14:00: {_mean([r['solo_kills'] for r in mine], False, 2)} / "
                 f"{_mean([r['solo_deaths'] for r in mine], False, 2)}; enemy jungler ganks top "
                 f"{_mean([r['enemy_jg_ganks'] for r in mine], False, 2)}")
        L.append(f"- First top outer tower lost: ours {_fmt_rate(*_share(mine, lambda r: r['first_tower'] == 'them', lambda r: r['first_tower']))}")
        L.append(f"- Teleports before 25:00: {len(mt) / max(1, len([r for r in lane if r['team_id'] == tid])):.2f} per game; "
                 f"away from top lane {_fmt_rate(*_share(mt, lambda r: r['dest'] != 'top lane'))}")
        L.append(f"- Alone on a side lane 14:00–25:00 (percent of his alive time): {_mean([r['alone_share'] * 100 for r in ms], False)}")
    md = "\n".join(L) + "\n"
    (paths.OUT / "top_lane.md").write_text(md, encoding="utf-8")
    (paths.OUT / "top_lane.json").write_text(json.dumps({"teleport_check": chk}, indent=1), encoding="utf-8")
    return md


def _share(rows, pred, among=lambda r: True):
    sub = [r for r in rows if among(r)]
    return sum(1 for r in sub if pred(r)), len(sub)
