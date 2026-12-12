"""Mid priority and river control (assumption A12), for every mid laner in every usable game.

Tables:
  mid_priority  one row per mid per objective: spawn time (event), when each mid arrived, who was first, who took it
  mid_forward   one row per mid per game: forward position along the mid lane vs the lane opponent (1:30-8:00)
Spawn times come from GRID's game-respawned-*TierNPC events (npc_spawns). Everything else is DERIVED (A12).
"""
import bisect
import math
import statistics
from collections import Counter, defaultdict

from . import db, geo
from .midlane import AWAY, mid_dist

FEATURE_VERSION = 1
ARRIVE = 2500                 # units from the objective
BEFORE, AFTER = 60, 90        # window around the spawn
SPAWN_TOLERANCE = 10          # seconds off the patch's usual spawn time = feed glitch → skip
FORWARD_WINDOW = (90, 480)    # 1:30-8:00
PAIR_TOLERANCE = 2            # both mids' snapshots within this many seconds
OBJECTIVES = {   # kind → (npc ids that spawn it, position(s))
    "scuttle": (("riftScuttlerTop", "riftScuttlerBot"), (geo.SCUTTLES["Top Scuttle"], geo.SCUTTLES["Bot Scuttle"])),
    "drake": (None, (geo.PITS["Dragon pit"],)),
    "grubs": (("voidGrub1",), (geo.PITS["Baron pit"],)),
    "herald": (("riftHerald",), (geo.PITS["Baron pit"],)),
}

SCHEMA = """
CREATE TABLE mid_priority (
  game_id TEXT, player_id TEXT, objective TEXT, spawn_t INT, my_arrival INT, opp_arrival INT, first TEXT,
  lead_s INT, taken_by TEXT, my_side_of_map TEXT, feature_version INT, PRIMARY KEY (game_id, player_id, objective));
CREATE TABLE mid_forward (
  game_id TEXT, player_id TEXT, samples INT, forward_mean REAL, forward_diff_mean REAL, ahead_share REAL,
  feature_version INT, PRIMARY KEY (game_id, player_id));
"""


def forward(x, y, side):
    """Distance along the mid lane from the map centre toward the ENEMY base (units); positive = forward."""
    v = (x + y - geo.MAP_SIZE) / math.sqrt(2)
    return v if side == "blue" else -v


def _first_spawn(con, gid, kind):
    ids, _ = OBJECTIVES[kind]
    rows = con.execute("SELECT npc, MIN(t) t FROM npc_spawns WHERE game_id=? GROUP BY npc", (gid,)).fetchall()
    if kind == "drake":
        ts = [r["t"] for r in rows if r["npc"].endswith("Drake")]
    else:
        ts = [r["t"] for r in rows if r["npc"] in ids]
    return min(ts) if ts else None


def _usual_spawns(con, ok):
    """Most common first-spawn time per (patch, objective), to spot glitched spawn events."""
    seen = defaultdict(Counter)
    for g in con.execute("SELECT game_id, patch FROM games"):
        if g["game_id"] not in ok:
            continue
        for kind in OBJECTIVES:
            t = _first_spawn(con, g["game_id"], kind)
            if t is not None:
                seen[(g["patch"], kind)][t] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items()}


class Pos:
    def __init__(self, con, gid):
        self.rows = defaultdict(list)
        for r in con.execute("SELECT player_id, t, x, y FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.rows[r["player_id"]].append((r["t"], r["x"], r["y"]))
        self.dead = defaultdict(list)
        for k in con.execute("SELECT t, victim_id, respawn_s FROM kills WHERE game_id=?", (gid,)):
            self.dead[k["victim_id"]].append((k["t"], k["t"] + (k["respawn_s"] or 10)))

    def dead_at(self, pid, t):
        return any(a <= t < b for a, b in self.dead[pid])

    def arrival(self, pid, points, lo, hi):
        """(time, index of the point reached) of the first arrival, or (None, None)."""
        for t, x, y in self.rows[pid]:
            if lo <= t <= hi and not self.dead_at(pid, t):
                d = [math.dist((x, y), p) for p in points]
                if min(d) <= ARRIVE:
                    return t, d.index(min(d))
        return None, None


def build(con, log=print):
    con.execute("DROP TABLE IF EXISTS mid_priority")
    con.execute("DROP TABLE IF EXISTS mid_forward")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    usual = _usual_spawns(con, ok)
    skipped = Counter()
    n = 0
    for g in con.execute("SELECT * FROM games ORDER BY started_at").fetchall():
        gid = g["game_id"]
        if gid not in ok:
            continue
        laned = {r["player_id"]: r for r in con.execute("SELECT * FROM mid_game WHERE game_id=? AND laning_mid=1", (gid,))}
        if len(laned) != 2:
            continue       # forward position and "who's first" need both mids actually in mid lane
        parts = {p["player_id"]: p for p in con.execute("SELECT * FROM participants WHERE game_id=? AND role='Mid'", (gid,))}
        pos = Pos(con, gid)
        objs = con.execute("SELECT t, target, team_id FROM objectives WHERE game_id=? AND kind='monster' ORDER BY t", (gid,)).fetchall()
        mids = list(laned)
        for kind, (ids, points) in OBJECTIVES.items():
            spawn = _first_spawn(con, gid, kind)
            if spawn is None:
                skipped[f"{kind}: no spawn event"] += 1
                continue
            if abs(spawn - usual.get((g["patch"], kind), spawn)) > SPAWN_TOLERANCE:
                skipped[f"{kind}: spawn time off the patch's usual (feed glitch)"] += 1
                continue
            match = (lambda tg: tg.endswith("Drake")) if kind == "drake" else (lambda tg, ids=ids: tg in ids or
                                                                             (kind == "grubs" and tg.startswith("voidGrub")))
            killed = next((o for o in objs if o["t"] >= spawn and match(o["target"])), None)
            hi = min(killed["t"], spawn + AFTER) if killed else spawn + AFTER
            reached = {pid: pos.arrival(pid, points, spawn - BEFORE, hi) for pid in mids}
            arr = {pid: v[0] for pid, v in reached.items()}
            for me in mids:
                opp = next(p for p in mids if p != me)
                a, b = arr[me], arr[opp]
                if a is None and b is None:
                    first, lead = "neither", None
                elif b is None:
                    first, lead = "only us", None
                elif a is None:
                    first, lead = "only them", None
                elif abs(a - b) <= 2:
                    first, lead = "same time", a - b
                else:
                    first, lead = ("us" if a < b else "them"), b - a
                taken = "none" if not killed else ("us" if killed["team_id"] == parts[me]["team_id"] else "them")
                half = None
                if kind == "scuttle" and reached[me][1] is not None:
                    half = "top" if reached[me][1] == 0 else "bot"
                con.execute("INSERT INTO mid_priority VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (gid, me, kind, spawn, a, b, first, lead, taken, half, FEATURE_VERSION))
        # forward position, both mids in lane at (nearly) the same moment
        sides = {pid: parts[pid]["side"] for pid in mids}
        A, B = mids
        tb = [r[0] for r in pos.rows[B]]
        diffs, fa, fb = [], [], []
        for t, x, y in pos.rows[A]:
            if not (FORWARD_WINDOW[0] <= t <= FORWARD_WINDOW[1]):
                continue
            i = bisect.bisect_left(tb, t)
            cand = [j for j in (i - 1, i) if 0 <= j < len(tb) and abs(tb[j] - t) <= PAIR_TOLERANCE]
            if not cand:
                continue
            _, bx, by = pos.rows[B][cand[0]]
            if pos.dead_at(A, t) or pos.dead_at(B, t) or mid_dist(x, y) > AWAY or mid_dist(bx, by) > AWAY \
                    or geo.in_base(x, y) or geo.in_base(bx, by):
                continue
            va, vb = forward(x, y, sides[A]), forward(bx, by, sides[B])
            fa.append(va)
            fb.append(vb)
            diffs.append(va - vb)
        for me, mine, theirs in ((A, fa, fb), (B, fb, fa)):
            if len(diffs) >= 10:
                d = [m - o for m, o in zip(mine, theirs)]
                con.execute("INSERT INTO mid_forward VALUES (?,?,?,?,?,?,?)",
                            (gid, me, len(d), round(statistics.mean(mine)), round(statistics.mean(d)),
                             round(sum(1 for v in d if v > 0) / len(d), 3), FEATURE_VERSION))
        n += 1
    con.commit()
    log(f"mid priority v{FEATURE_VERSION} built for {n} games; skipped objectives: {dict(skipped)}")
    return skipped


# ------------------------------------------------------------------ report (validation + league + team)

WON = ("us", "only us")
LOST = ("them", "only them")


def _rate(k, n):
    from .profile import rate
    return rate(k, n)


def report(con, team_name=None):
    import json
    from . import paths, profile
    L = ["# Mid priority and river control (A12)\n",
         "> Derived from positions (A12); spawn times, objective kills and gold are GRID events. 'Won the race' = this "
         "mid reached the objective first (or was the only mid to come) between 60 s before it spawned and when it "
         "died. No wave data: priority is read from movement.\n"]
    rows = con.execute("SELECT * FROM mid_priority").fetchall()
    games = len({r["game_id"] for r in rows})
    L.append(f"{games} games where both mids laned mid.\n")
    # validation
    L.append("## Validation against events the metric didn't use\n")
    L.append("| Objective | Team took it when its mid **won** the race | ...when it **lost** the race |\n|---|---|---|")
    val = {}
    for kind in OBJECTIVES:
        t = defaultdict(lambda: [0, 0])
        for r in rows:
            if r["objective"] == kind and r["taken_by"] != "none" and r["first"] in WON + LOST:
                g = "won" if r["first"] in WON else "lost"
                t[g][0] += r["taken_by"] == "us"
                t[g][1] += 1
        val[kind] = {g: (k / n if n else None, n) for g, (k, n) in t.items()}
        L.append(f"| {kind} | {t['won'][0] / max(t['won'][1], 1):.0%} (n={t['won'][1]}) | {t['lost'][0] / max(t['lost'][1], 1):.0%} (n={t['lost'][1]}) |")
    fr = con.execute("SELECT f.forward_diff_mean fd, m.gold_diff10 g FROM mid_forward f JOIN mid_game m USING (game_id, player_id) "
                     "WHERE m.gold_diff10 IS NOT NULL").fetchall()
    r_ = statistics.correlation([x["fd"] for x in fr], [x["g"] for x in fr])
    z, se = math.atanh(r_), 1 / math.sqrt(len(fr) - 3)
    L.append(f"\nForward position vs lane gold at 10:00: **r = {r_:.2f}** (95% CI {math.tanh(z - 1.96 * se):.2f} to "
             f"{math.tanh(z + 1.96 * se):.2f}, n = {len(fr)}). Standing further forward goes with winning lane.\n")
    # league presence
    L.append("## League baseline\n\n| Objective | A mid arrived (either) | Both arrived | Typical lead when both arrive |\n|---|---:|---:|---:|")
    for kind in OBJECTIVES:
        rs = [r for r in rows if r["objective"] == kind]
        per_game = defaultdict(list)
        for r in rs:
            per_game[r["game_id"]].append(r)
        anyone = sum(1 for v in per_game.values() if v[0]["first"] != "neither")
        both = sum(1 for v in per_game.values() if v[0]["first"] in ("us", "them", "same time"))
        leads = [abs(r["lead_s"]) for r in rs if r["first"] in ("us", "them")]
        L.append(f"| {kind} | {anyone / max(len(per_game), 1):.0%} | {both / max(len(per_game), 1):.0%} | "
                 f"{statistics.median(leads) if leads else '—'} s |")
    out = {"games": games, "validation": {k: {g: {"rate": v[0], "n": v[1]} for g, v in d.items()} for k, d in val.items()},
           "forward_vs_gold10_r": round(r_, 3)}
    if team_name:
        tid = profile.team_id_for(con, team_name)
        L.append(f"\n## {team_name} mids\n")
        L.append("Races = games where at least one mid came. Baseline for 'won the race' is 50% (it's one mid vs the "
                 "other). Forward = average distance ahead of the lane opponent along the mid lane, 1:30–8:00.\n")
        L.append("| Player | Games | Drake races won | Grub races won | Herald races won | Scuttle races won | Forward vs opponent |\n|---|---:|---|---|---|---|---:|")
        players = defaultdict(list)
        for r in con.execute("SELECT DISTINCT p.game_id, p.player_id, m.player_name FROM mid_priority p JOIN mid_game m "
                             "USING (game_id, player_id) WHERE m.team_id=?", (tid,)):
            players[(r["player_id"], r["player_name"])].append(r["game_id"])
        out["team"] = {"name": team_name, "players": []}
        for (pid, name), gids in sorted(players.items(), key=lambda kv: -len(kv[1])):
            cells, pj = [], {"player": name, "games": len(gids)}
            for kind in ("drake", "grubs", "herald", "scuttle"):
                rs = con.execute(f"SELECT first FROM mid_priority WHERE player_id=? AND objective=? AND first IN "
                                 f"('us','only us','them','only them') AND game_id IN ({','.join('?' * len(gids))})",
                                 (pid, kind, *gids)).fetchall()
                k = sum(1 for r in rs if r["first"] in WON)
                rt = _rate(k, len(rs))
                cells.append(f"{profile.pct(rt)}" + (" **notable**" if rt["reportable"] and (rt["ci"][0] > 0.5 or rt["ci"][1] < 0.5) else ""))
                pj[kind] = rt
            fd = [r["forward_diff_mean"] for r in con.execute(
                f"SELECT forward_diff_mean FROM mid_forward WHERE player_id=? AND game_id IN ({','.join('?' * len(gids))})", (pid, *gids))]
            m = statistics.mean(fd) if fd else None
            sd = statistics.pstdev(fd) / math.sqrt(len(fd)) if len(fd) > 1 else None
            pj["forward"] = {"mean": None if m is None else round(m), "ci95": None if sd is None else [round(m - 1.96 * sd), round(m + 1.96 * sd)]}
            L.append(f"| {name} | {len(gids)} | " + " | ".join(cells) + f" | {'—' if m is None else f'{m:+.0f} ({m - 1.96 * sd:+.0f} to {m + 1.96 * sd:+.0f})'} |")
            out["team"]["players"].append(pj)
    (paths.OUT / "mid_priority.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (paths.OUT / "mid_priority.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return "\n".join(L)
