"""Jungle objective setup (assumption A14), for every jungler in every usable game.

Table:
  jg_objectives  one row per jungler per objective: the early ones (the first scuttle crabs, every drake that spawns
                 before 20:00, the first void grubs, the Rift Herald) and the late ones (drakes spawning from 20:00
                 until the Elder, every Baron spawn, Atakhan): when it spawned (event), when each jungler got there (derived), how many of each team
                 stood near it at spawn (derived), Control Wards placed near it before the take (derived, A6), who took
                 it and who landed the last hit (events).

Spawn times come from GRID's game-respawned-*TierNPC events (npc_spawns); takes and last hits from monster-kill events.
Arrivals and "near" counts come from positions (A14, holding a position up to 20 s like A9).
"""
import bisect
import json
import math
import statistics
from collections import Counter, defaultdict

from . import db, geo, paths
from .mid_priority import _usual_spawns

FEATURE_VERSION = 6
ARRIVE = 1500                 # units from the pit = "at the objective" (2,500 reached the nearest camps, ~2,100 away,
                              # and winning the race then didn't predict the take; see docs/jungle-analyzer.md)
NEAR = 2000                   # units from the pit = "near it" for team counts (same as A10)
LEAVE = 3000                  # before the spawn, moving this far from the pit undoes an arrival
WARD_NEAR = 3000              # Control Wards placed this close to the pit count as objective wards
BEFORE, AFTER = 90, 90        # arrival window: from 90 s before the spawn until the take (or 90 s after spawn)
HOLD = 20                     # a position is held this long after it was seen (A9)
DRAKE_UNTIL = 1200            # drakes that spawn before 20:00; later ones are "drake_late"
BARON_FROM = 1100             # a Baron spawn event earlier than this is a feed glitch (Baron spawns at 20:00 or later)
SPAWN_TOLERANCE = 10
FOUNTAIN_RADIUS = 1800
PIT = {"drake": geo.PITS["Dragon pit"], "drake_late": geo.PITS["Dragon pit"], "grubs": geo.PITS["Baron pit"],
       "herald": geo.PITS["Baron pit"], "baron": geo.PITS["Baron pit"]}
# Atakhan's pit is on the top or bot river (decided in-game). GRID gives no pit position, so the pit is the median spot
# where junglers last-hit Atakhan on each side (A14); the game's side comes from where Atakhan died. Unkilled: skipped.
ATAKHAN_PIT = {"top": (3215, 11484), "bot": (11623, 3588)}
SCUTTLE = {"top": geo.SCUTTLES["Top Scuttle"], "bot": geo.SCUTTLES["Bot Scuttle"]}
SCUTTLE_NPC = {"top": "riftScuttlerTop", "bot": "riftScuttlerBot"}
KINDS = ["scuttle", "drake", "grubs", "herald", "drake_late", "baron", "atakhan"]
# Possible steal (A24): the taking team's jungler landed the last hit, the other team's jungler was at the pit (within
# ARRIVE) when it died, and the taking team was outnumbered near it (within NEAR) by 2+ players, or had only one
# player there against two or more (a 1 v 1 is a Smite duel between junglers, not a steal). The prototype's looser rule
# (outnumbered by one, or only the other jungler close) flagged 3-7% of takes and its last hits looked like any other
# take's; this one flags ~0.6% (74 takes in the data), about how rare steals are. No Smite or damage events, so this can't confirm a steal.
# Scuttle and grubs (a wave of three kills) are left out.
STEAL_KINDS = ("drake", "herald", "drake_late", "baron", "atakhan")
# Smite fight (A25): both junglers alive within ARRIVE of the pit when it died (same objectives as steals). The
# column both_at_kill is set on both junglers' rows; team_near_kill / opp_near_kill give the numbers around it.

SCHEMA = """
CREATE TABLE jg_objectives (
  game_id TEXT, player_id TEXT, team_id TEXT, side TEXT, objective TEXT, nth INT, spawn_t INT,
  my_arrival INT, opp_arrival INT, first TEXT, lead_s INT, in_position INT,
  team_near INT, opp_near INT, taken_by TEXT, kill_t INT, last_hit INT, opp_jg_at_kill INT,
  cw_mine INT, cw_team INT, cw_opp INT, half TEXT, opp_half TEXT, positions TEXT,
  team_near_kill INT, opp_near_kill INT, steal TEXT, both_at_kill INT, feature_version INT,
  PRIMARY KEY (game_id, player_id, objective, nth));
"""


class Track:
    def __init__(self, con, gid):
        self.rows = defaultdict(list)
        for r in con.execute("SELECT player_id, t, x, y FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            self.rows[r["player_id"]].append((r["t"], r["x"], r["y"]))
        self.ts = {p: [r[0] for r in rs] for p, rs in self.rows.items()}
        self.dead = defaultdict(list)
        for k in con.execute("SELECT t, victim_id, respawn_s FROM kills WHERE game_id=?", (gid,)):
            self.dead[k["victim_id"]].append((k["t"], k["t"] + (k["respawn_s"] or 10)))

    def dead_at(self, pid, t):
        return any(a <= t < b for a, b in self.dead[pid])

    def at(self, pid, t):
        """Position at t: last seen within HOLD seconds and alive, else None."""
        ts = self.ts.get(pid, [])
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or t - ts[i] > HOLD or self.dead_at(pid, t):
            return None
        return self.rows[pid][i][1:]

    def arrival(self, pid, point, lo, hi, spawn):
        """When he got to the pit and stayed: the first time in [lo, hi] he's alive within ARRIVE of it, counting a
        held position at lo. Before the spawn, leaving (more than LEAVE away) or dying resets it, so passing by a
        minute early doesn't count as being set up."""
        start = None
        p = self.at(pid, lo)
        if p and math.dist(p, point) <= ARRIVE:
            start = lo
        checked = False                     # whether the "still there at spawn" check has run
        for t, x, y in self.rows[pid]:
            if t <= lo:
                continue
            if t > hi:
                break
            if not checked and t >= spawn:
                checked = True
                if start is not None:
                    q = self.at(pid, spawn)
                    if q is None or math.dist(q, point) > LEAVE:
                        start = None        # gone (or not seen) by the time it spawned
                    else:
                        return start
            dead, d = self.dead_at(pid, t), math.dist((x, y), point)
            if start is not None and t < spawn and (dead or d > LEAVE):
                start = None
            if start is None and not dead and d <= ARRIVE:
                if t >= spawn:
                    return t
                start = t
        return start


def _spawns(con, gid, patch, usual, skipped):
    """[(objective, nth, spawn_t)] for the early objectives of one game."""
    rows = con.execute("SELECT npc, t FROM npc_spawns WHERE game_id=? ORDER BY t", (gid,)).fetchall()
    out = []
    # The two first scuttle crabs spawn together (~3:30); one row covers both, with the side each jungler went to.
    sc = [r["t"] for r in rows if r["npc"] in SCUTTLE_NPC.values()]
    if not sc:
        skipped["scuttle: no spawn event"] += 1
    elif abs(min(sc) - usual.get((patch, "scuttle"), min(sc))) > SPAWN_TOLERANCE:
        skipped["scuttle: spawn time off the patch's usual (feed glitch)"] += 1
    else:
        out.append(("scuttle", 1, min(sc)))
    drakes = sorted({r["t"] for r in rows if r["npc"].endswith("Drake")})
    if drakes and abs(drakes[0] - usual.get((patch, "drake"), drakes[0])) > SPAWN_TOLERANCE:
        skipped["drake: first spawn off the patch's usual (feed glitch)"] += 1
        drakes = []
    last = None
    for t in drakes:
        if last is not None and t - last < 120:      # duplicate / glitch: drakes respawn 5 min after a take
            skipped["drake: spawn too soon after the previous one"] += 1
            continue
        kind = "drake" if t <= DRAKE_UNTIL else "drake_late"
        out.append((kind, len([o for o in out if o[0] == kind]) + 1, t))
        last = t
    last = None
    for t in sorted({r["t"] for r in rows if r["npc"] == "baron"}):
        if t < BARON_FROM:
            skipped["baron: spawn event before 18:20 (feed glitch)"] += 1
            continue
        if last is not None and t - last < 120:
            skipped["baron: spawn too soon after the previous one"] += 1
            continue
        out.append(("baron", len([o for o in out if o[0] == "baron"]) + 1, t))
        last = t
    ak = [r["t"] for r in rows if r["npc"].endswith("Atakhan")]
    if ak:
        out.append(("atakhan", 1, min(ak)))
    for kind, npc in (("grubs", "voidGrub1"), ("herald", "riftHerald")):
        ts = [r["t"] for r in rows if r["npc"] == npc]
        if not ts:
            skipped[f"{kind}: no spawn event"] += 1
            continue
        if abs(ts[0] - usual.get((patch, kind), ts[0])) > SPAWN_TOLERANCE:
            skipped[f"{kind}: spawn time off the patch's usual (feed glitch)"] += 1
            continue
        out.append((kind, 1, ts[0]))
    return out


def _take(objs, kind, spawn, next_spawn):
    """(team_id, kill_t, last-hit player) of the objective that spawned at `spawn`, or None."""
    if kind in ("drake", "drake_late"):
        k = next((o for o in objs if o["t"] >= spawn - 2 and o["target"].endswith("Drake")
                  and (next_spawn is None or o["t"] < next_spawn)), None)
        return (k["team_id"], k["t"], k["player_id"]) if k else None
    if kind in SCUTTLE_NPC:                  # "top" / "bot": that scuttle's first kill
        k = next((o for o in objs if o["t"] >= spawn - 2 and o["target"] == SCUTTLE_NPC[kind]), None)
        return (k["team_id"], k["t"], k["player_id"]) if k else None
    if kind in ("herald", "baron", "atakhan"):
        match = {"herald": lambda t: t == "riftHerald", "baron": lambda t: t == "baron",
                 "atakhan": lambda t: t.endswith("Atakhan")}[kind]
        k = next((o for o in objs if o["t"] >= spawn - 2 and match(o["target"])
                  and (next_spawn is None or o["t"] < next_spawn)), None)
        return (k["team_id"], k["t"], k["player_id"]) if k else None
    # grubs: the wave-1 grubs (killed before the second wave spawns); taken by whoever got most of them
    wave = [o for o in objs if o["target"].startswith("voidGrub") and o["t"] >= spawn - 2
            and (next_spawn is None or o["t"] < next_spawn)]
    if not wave:
        return None
    team = Counter(o["team_id"] for o in wave).most_common(1)[0][0]
    first = next(o for o in wave if o["team_id"] == team)
    return team, wave[0]["t"], first["player_id"]


def build(con, log=print):
    con.execute("DROP TABLE IF EXISTS jg_objectives")
    con.executescript(SCHEMA)
    ok = db.usable_game_ids(con)
    usual = _usual_spawns(con, ok)
    skipped = Counter()
    n = 0
    for g in con.execute("SELECT * FROM games ORDER BY started_at").fetchall():
        gid = g["game_id"]
        if gid not in ok:
            continue
        parts = con.execute("SELECT player_id, team_id, side, role FROM participants WHERE game_id=?", (gid,)).fetchall()
        jgs = [p for p in parts if p["role"] == "Jungle"]
        if len(jgs) != 2 or jgs[0]["team_id"] == jgs[1]["team_id"]:
            skipped["game: not one jungler per team (A1)"] += 1
            continue
        team_of = {p["player_id"]: p["team_id"] for p in parts}
        role_of = {p["player_id"]: p["role"] for p in parts}
        track = Track(con, gid)
        objs = con.execute("SELECT t, target, team_id, player_id, x, y FROM objectives WHERE game_id=? AND kind='monster' "
                           "ORDER BY t", (gid,)).fetchall()
        npc_rows = con.execute("SELECT npc, t FROM npc_spawns WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        wards = [(r["t"], r["player_id"], r["x"], r["y"]) for r in con.execute(
            "SELECT t, player_id, x, y FROM items WHERE game_id=? AND item_name='Control Ward' AND undone=0 "
            "AND action='lost' AND x IS NOT NULL", (gid,))
            if min(math.dist((r["x"], r["y"]), f) for f in geo.FOUNTAIN.values()) > FOUNTAIN_RADIUS]
        for kind, nth, spawn in _spawns(con, gid, g["patch"], usual, skipped):
            if kind in ("drake", "drake_late"):
                nxt = next((r["t"] for r in npc_rows if r["npc"].endswith("Drake") and r["t"] > spawn + 60), None)
            elif kind == "baron":
                nxt = next((r["t"] for r in npc_rows if r["npc"] == "baron" and r["t"] > spawn + 60), None)
            elif kind == "grubs":
                nxt = next((r["t"] for r in npc_rows if r["npc"] == "voidGrub1" and r["t"] > spawn + 60), None)
            else:
                nxt = None
            if kind == "scuttle":
                # Each jungler's scuttle = the one he reached first (arrival judged up to 90 s after spawn).
                went = {}
                for j in jgs:
                    best = None
                    for half, pt in SCUTTLE.items():
                        tk = _take(objs, half, spawn, None)
                        t = track.arrival(j["player_id"], pt, spawn - BEFORE, min(tk[1], spawn + AFTER) if tk else spawn + AFTER, spawn)
                        if t is not None and (best is None or t < best[1]):
                            best = (half, t)
                    went[j["player_id"]] = best[0] if best else None
            for me in jgs:
                my_id, opp = me["player_id"], next(j for j in jgs if j is not me)
                tid, oid = me["team_id"], opp["team_id"]
                half = opp_half = None
                if kind == "scuttle":
                    half, opp_half = went[my_id], went[opp["player_id"]]
                    target = half or opp_half
                    if target is None:       # neither jungler came: judge the scuttle that died first
                        first_kill = next((o for o in objs if o["t"] >= spawn - 2 and o["target"] in SCUTTLE_NPC.values()), None)
                        target = next((h for h, n_ in SCUTTLE_NPC.items() if first_kill and first_kill["target"] == n_), None)
                    if target is None:
                        skipped["scuttle: nobody came and neither died"] += 1
                        continue
                    pit, take = SCUTTLE[target], _take(objs, target, spawn, None)
                elif kind == "atakhan":
                    take = _take(objs, kind, spawn, None)
                    k = take and next((o for o in objs if o["t"] == take[1] and o["target"].endswith("Atakhan")), None)
                    if not k or k["x"] is None:
                        skipped["atakhan: not killed (pit unknown)"] += 1
                        continue
                    half = opp_half = "top" if k["y"] > k["x"] else "bot"
                    pit = ATAKHAN_PIT[half]
                else:
                    pit, take = PIT[kind], _take(objs, kind, spawn, nxt)
                hi = min(take[1], spawn + AFTER) if take else spawn + AFTER
                ward_hi = take[1] if take else spawn + AFTER
                a = track.arrival(my_id, pit, spawn - BEFORE, hi, spawn)
                b = track.arrival(opp["player_id"], pit, spawn - BEFORE, hi, spawn)
                if kind == "scuttle" and half and opp_half and half != opp_half:
                    first, lead, b = "split", None, None      # each took a different scuttle: no race
                elif a is None and b is None:
                    first, lead = "neither", None
                elif b is None:
                    first, lead = "only us", None
                elif a is None:
                    first, lead = "only them", None
                elif abs(a - b) <= 2:
                    first, lead = "same time", b - a
                else:
                    first, lead = ("us" if a < b else "them"), b - a
                near = Counter()
                pos = []
                for p in parts:
                    xy = track.at(p["player_id"], spawn)
                    if xy:
                        pos.append({"p": p["player_id"], "r": p["role"], "x": round(xy[0]), "y": round(xy[1])})
                        if math.dist(xy, pit) <= NEAR:
                            near[p["team_id"]] += 1
                cw = Counter()
                for t, pid, x, y in wards:
                    if spawn - 120 <= t <= ward_hi and math.dist((x, y), pit) <= WARD_NEAR:
                        cw[pid] += 1
                taken = "none" if not take else ("us" if take[0] == tid else "them")
                opp_at_kill = None
                both = None
                near_k = Counter()
                steal = None
                if take:
                    xy = track.at(opp["player_id"], take[1])
                    opp_at_kill = int(bool(xy and math.dist(xy, pit) <= ARRIVE))
                    mine_xy = track.at(my_id, take[1])
                    both = int(bool(opp_at_kill and mine_xy and math.dist(mine_xy, pit) <= ARRIVE))
                    jd = {}
                    for p in parts:
                        q = track.at(p["player_id"], take[1])
                        if q:
                            d = math.dist(q, pit)
                            near_k[p["team_id"]] += d <= NEAR
                            if p["role"] == "Jungle":
                                jd[p["team_id"]] = d
                    if kind in STEAL_KINDS:
                        taker = take[0]
                        other = oid if taker == tid else tid
                        smite = role_of.get(take[2]) == "Jungle" and team_of.get(take[2]) == taker
                        outnumbered = near_k[other] >= near_k[taker] + 2 or (near_k[taker] <= 1 and near_k[other] >= 2)
                        if smite and jd.get(other, 1e9) <= ARRIVE and outnumbered:
                            steal = "us" if taker == tid else "them"
                con.execute("INSERT INTO jg_objectives VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    gid, my_id, tid, me["side"], kind, nth, spawn, a, b, first, lead,
                    int(a is not None and a <= spawn), near[tid], near[oid], taken, take[1] if take else None,
                    int(bool(take) and take[2] == my_id), opp_at_kill,
                    cw[my_id], sum(v for p, v in cw.items() if team_of.get(p) == tid),
                    sum(v for p, v in cw.items() if team_of.get(p) == oid), half, opp_half,
                    json.dumps([{**q, "us": team_of[q["p"]] == tid} for q in pos if role_of.get(q["p"])]),
                    near_k[tid] if take else None, near_k[oid] if take else None, steal, both, FEATURE_VERSION))
        n += 1
    con.commit()
    log(f"jungle objectives v{FEATURE_VERSION} built for {n} games; skipped: {dict(skipped)}")
    return skipped


# ------------------------------------------------------------------ report (validation + league + team)

WON = ("us", "only us")
LOST = ("them", "only them")


def report(con, team_name=None):
    from . import profile
    rows = con.execute("SELECT * FROM jg_objectives").fetchall()
    L = ["# Jungle objective setup (A14)\n",
         "> Spawn times, takes and last hits are GRID events. Arrivals, team counts near the pit and Control Ward "
         "placements are derived from positions (A14, A6). 'Won the race' = this jungler reached the objective first "
         "(or was the only jungler to come) between 90 s before it spawned and the take (or 90 s after spawn).\n",
         f"{len({r['game_id'] for r in rows})} games, {len(rows)} jungler-objective rows.\n",
         "## Validation against events the race didn't use\n",
         "| Objective | Team took it when its jungler **won** the race | ...when it **lost** the race | "
         "Jungler last-hit share of own team's takes |\n|---|---|---|---|"]
    out = {"validation": {}}
    for kind in KINDS:
        t = defaultdict(lambda: [0, 0])
        for r in rows:
            if r["objective"] == kind and r["taken_by"] != "none" and r["first"] in WON + LOST:
                grp = "won" if r["first"] in WON else "lost"
                t[grp][0] += r["taken_by"] == "us"
                t[grp][1] += 1
        own = [r for r in rows if r["objective"] == kind and r["taken_by"] == "us"]
        lh = sum(r["last_hit"] for r in own)
        out["validation"][kind] = {g: {"k": k, "n": n} for g, (k, n) in t.items()}
        L.append(f"| {kind} | {t['won'][0] / max(t['won'][1], 1):.0%} (n={t['won'][1]}) | "
                 f"{t['lost'][0] / max(t['lost'][1], 1):.0%} (n={t['lost'][1]}) | {lh / max(len(own), 1):.0%} (n={len(own)}) |")
    L.append("\n## League baseline\n\n| Objective | In position at spawn | Median arrival vs spawn | Team near at spawn | "
             "Own Control Wards near it |\n|---|---:|---:|---:|---:|")
    for kind in KINDS:
        rs = [r for r in rows if r["objective"] == kind]
        arr = [r["my_arrival"] - r["spawn_t"] for r in rs if r["my_arrival"] is not None]
        L.append(f"| {kind} | {sum(r['in_position'] for r in rs) / max(len(rs), 1):.0%} | "
                 f"{statistics.median(arr) if arr else '—'} s | {statistics.mean(r['team_near'] for r in rs):.2f} | "
                 f"{statistics.mean(r['cw_mine'] for r in rs):.2f} |")
    if team_name:
        tid = profile.team_id_for(con, team_name)
        L.append(f"\n## {team_name} junglers\n\n| Player | Rows | In position at spawn | Races won | Team took it |\n|---|---:|---|---|---|")
        names = dict(con.execute("SELECT player_id, player_name FROM participants WHERE team_id=?", (tid,)).fetchall())
        by = defaultdict(list)
        for r in rows:
            if r["team_id"] == tid:
                by[r["player_id"]].append(r)
        for pid, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            races = [r for r in rs if r["first"] in WON + LOST]
            L.append(f"| {names.get(pid, pid)} | {len(rs)} | {profile.pct(profile.rate(sum(r['in_position'] for r in rs), len(rs)))} | "
                     f"{profile.pct(profile.rate(sum(r['first'] in WON for r in races), len(races)))} | "
                     f"{profile.pct(profile.rate(sum(r['taken_by'] == 'us' for r in rs), len(rs)))} |")
    (paths.OUT / "jungle_objectives.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (paths.OUT / "jungle_objectives.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return "\n".join(L)
