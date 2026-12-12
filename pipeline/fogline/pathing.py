"""Per-player pathing export for the web app (any role, any champion).

For every player of a team (default Cloud9 Kia) writes, under web/public/data/players/<playerId>/ (git-ignored):
  index.json            the player's games + pre-computed heatmaps (by role, side, champion, game phase)
  games/<gameId>.json   one game: full path, lane opponent's path, deaths, kills/assists, recalls,
                        control wards, epic objectives with presence
Shapes are documented in docs/data-contract-pathing.md. Paths are compact [t, x, y] tuples (game seconds,
GRID map units) to keep files small: a season of full paths is tens of MB as objects.

Provenance (also written into every file under "provenance"):
  path, deaths, kills/assists, objectives (time/place/taker)  event
  recalls                                                     derived A5
  control wards                                               derived A6
  presence at objectives                                      derived A10
  heatmaps                                                    derived A9
  role                                                        derived A1
Only games passing every critical integrity check are exported (db.usable_game_ids).

Incremental: a player whose inputs haven't changed since the last export is skipped. His fingerprint
(generated/pathing_fingerprints.json) covers this module's and geo.py's code, db.EXTRACTOR_VERSION, the assumption
texts, his team, his game list and, for each of his games, the game row, every row the export reads from the
per-game tables (INPUT_TABLES) and the mid roam breakdown. Snapshot and item rows aren't hashed (too large): they
are facts that only change with EXTRACTOR_VERSION or a new game. `pathing-export --force` rewrites everyone.
"""
import bisect
import hashlib
import json
import math
import re
import shutil
from collections import defaultdict

from . import db, geo, paths, profile

OUT = paths.WEB_DATA / "players"
GRID = 48                         # heatmap cells per side (≈310 game units each)
MAP = 14870
HOLD = 20                         # A9: hold a position for at most this many seconds
PHASES = {"laning": (0, 840), "mid": (840, 1500), "late": (1500, 10 ** 6)}   # 0-14:00, 14-25:00, 25:00+
EPIC = ("Drake", "Dragon", "baron", "riftHerald", "voidGrub", "Atakhan")
PRESENCE_RADIUS = 2000            # A10
MIN_CHAMP_GAMES = 3               # champion-filtered heatmaps only for champions with this many games
FINGERPRINTS = paths.OUT / "pathing_fingerprints.json"
# Per-game tables export_game reads (besides snapshots/items, which are facts fixed by EXTRACTOR_VERSION).
INPUT_TABLES = ("participants", "draft", "objectives", "kills", "mid_game", "mid_roams", "mid_priority", "mid_forward",
                "duo_game", "duo_trips", "duo_skirmishes")
ROLE_KEY = {"Top": "top", "Jungle": "jungle", "Mid": "mid", "Bot": "bot", "Support": "support"}

PROVENANCE = {
    "path": {"source": "event", "assumptions": []},
    "laneOpponent": {"source": "event", "assumptions": ["A1"]},
    "deaths": {"source": "event", "assumptions": []},
    "takedowns": {"source": "event", "assumptions": []},
    "recalls": {"source": "derived", "assumptions": ["A5"]},
    "controlWards": {"source": "derived", "assumptions": ["A6"]},
    "objectives": {"source": "event", "assumptions": []},
    "objectivePresence": {"source": "derived", "assumptions": ["A10"]},
    "heatmaps": {"source": "derived", "assumptions": ["A9"]},
    "role": {"source": "derived", "assumptions": ["A1"]},
    "laneDraft": {"source": "event", "assumptions": ["A1"]},
    "laneGoldDiff10": {"source": "event", "assumptions": ["A1"]},
    "roams": {"source": "derived", "assumptions": ["A11", "A1"]},
    "roamBreakdown": {"source": "derived", "assumptions": ["A11", "A1"]},
    "priority": {"source": "derived", "assumptions": ["A12", "A1"]},
    "duo": {"source": "derived", "assumptions": ["A13", "A4", "A9", "A1"]},
}


def _objective_kind(target):
    if target.endswith("Drake") or target == "elderDragon":
        return "dragon"
    if target.startswith("voidGrub"):
        return "grubs"
    if target == "riftHerald":
        return "herald"
    if target == "baron":
        return "baron"
    if "Atakhan" in target or target.endswith("atakhan"):
        return "atakhan"
    return None


class GameTrack:
    """All snapshots + death windows for one game."""

    def __init__(self, con, gid):
        self.rows = defaultdict(list)
        for r in con.execute("SELECT player_id, t, x, y FROM snapshots WHERE game_id=? AND t >= 0 ORDER BY t", (gid,)):
            self.rows[r["player_id"]].append((r["t"], r["x"], r["y"]))
        self.ts = {p: [r[0] for r in v] for p, v in self.rows.items()}
        self.dead = defaultdict(list)
        for k in con.execute("SELECT t, victim_id, respawn_s FROM kills WHERE game_id=?", (gid,)):
            self.dead[k["victim_id"]].append((k["t"], k["t"] + (k["respawn_s"] or 10)))

    def dead_at(self, pid, t, pad=0):
        return any(a <= t < b + pad for a, b in self.dead.get(pid, []))

    def held(self, pid, t):
        """A9: last known position if seen within HOLD seconds and alive, else None."""
        ts = self.ts.get(pid)
        if not ts:
            return None
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or t - ts[i] > HOLD or self.dead_at(pid, t):
            return None
        return self.rows[pid][i][1:]


def _cell(x, y):
    return min(GRID - 1, max(0, int(x / MAP * GRID))), min(GRID - 1, max(0, int(y / MAP * GRID)))


def occupancy(track, pid, duration):
    """Seconds spent per heatmap cell, per phase (A9). Returns {phase: Counter{(ix, iy): seconds}}."""
    out = {ph: defaultdict(int) for ph in PHASES}
    for t in range(0, int(duration) + 1):
        p = track.held(pid, t)
        if p is None:
            continue
        c = _cell(*p)
        for ph, (a, b) in PHASES.items():
            if a <= t < b:
                out[ph][c] += 1
    return out


def recalls(track, pid, duration):
    """A5: entering base after 1:30 without a death in the previous 5 s."""
    out, inside = [], True
    for t, x, y in track.rows.get(pid, []):
        b = geo.in_base(x, y)
        if b and not inside and t > 90 and not track.dead_at(pid, t, pad=5):
            out.append(t)
        inside = b
    return [t for t in out if t <= duration]


def export_game(con, gid, pid, track, parts, game, champ_of):
    me = parts[pid]
    opp_team = next(p["team_id"] for p in parts.values() if p["team_id"] != me["team_id"])
    opp = next((p for p in parts.values() if p["team_id"] == opp_team and p["role"] == me["role"]), None)
    dur = game["duration_s"] or 0

    def path(p):
        return [[t, round(x), round(y)] for t, x, y in track.rows.get(p, []) if t <= dur]

    deaths, takedowns = [], []
    for k in con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)):
        if k["victim_id"] == pid:
            deaths.append({"t": k["t"], "x": round(k["vx"]) if k["vx"] is not None else None,
                           "y": round(k["vy"]) if k["vy"] is not None else None,
                           "respawnSec": k["respawn_s"],
                           "killer": champ_of.get(k["killer_id"]) if k["killer_type"] == "player" else "execution",
                           "assisters": [champ_of.get(a) for a in json.loads(k["assists"])]})
        elif k["killer_id"] == pid or pid in json.loads(k["assists"]):
            # kill: GRID's own killer position on the event; assist: the player's last known position (A9)
            pos = (k["kx"], k["ky"]) if k["killer_id"] == pid else track.held(pid, k["t"])
            takedowns.append({"t": k["t"], "type": "kill" if k["killer_id"] == pid else "assist",
                              "victim": champ_of.get(k["victim_id"]),
                              "x": round(pos[0]) if pos and pos[0] is not None else None,
                              "y": round(pos[1]) if pos and pos[1] is not None else None})
    wards = [{"t": w["t"], "x": round(w["x"]), "y": round(w["y"])}
             for w in con.execute("SELECT t, x, y FROM items WHERE game_id=? AND player_id=? AND action='lost' "
                                  "AND item_name='Control Ward' AND undone=0 ORDER BY t", (gid, pid))
             if w["x"] is not None and min(math.dist((w["x"], w["y"]), f) for f in geo.FOUNTAIN.values()) > 1800]
    objectives = []
    for o in con.execute("SELECT * FROM objectives WHERE game_id=? AND kind='monster' ORDER BY t", (gid,)):
        kind = _objective_kind(o["target"])
        if not kind or o["x"] is None:
            continue
        here = track.held(pid, o["t"])
        dist = math.dist(here, (o["x"], o["y"])) if here else None
        objectives.append({"t": o["t"], "kind": kind, "target": o["target"], "x": round(o["x"]), "y": round(o["y"]),
                           "takenByTeam": o["team_id"] == me["team_id"],
                           "present": dist is not None and dist <= PRESENCE_RADIUS,
                           "distance": None if dist is None else round(dist)})
    won = game["winner_team_id"] == me["team_id"]
    return {
        "id": gid, "playerId": pid, "date": game["started_at"][:10], "patch": game["patch"],
        "opponent": game["red_team"] if me["side"] == "blue" else game["blue_team"],
        "side": me["side"], "result": "win" if won else "loss", "champion": me["champion"],
        "role": ROLE_KEY.get(me["role"]), "durationSec": dur,
        "path": path(pid),
        "laneOpponent": {"champion": opp["champion"], "player": opp["player_name"], "path": path(opp["player_id"])} if opp else None,
        "deaths": deaths, "takedowns": takedowns, "recalls": recalls(track, pid, dur),
        "controlWards": wards, "objectives": objectives,
        "laneDraft": lane_draft(con, gid, me, opp),
        "roams": mid_roams(con, gid, pid) if me["role"] == "Mid" else None,
        "priority": mid_priority_for(con, gid, pid) if me["role"] == "Mid" else None,
        "duo": duo_for(con, gid, me["team_id"]) if me["role"] in ("Mid", "Jungle") else None,
        "roamBreakdown": ROAM_BREAKDOWN.get((gid, (me["player_name"] or "").strip())) if me["role"] == "Mid" else None,
        "laneGoldDiff10": gold_diff_at(con, gid, pid, opp["player_id"] if opp else None),
        "provenance": PROVENANCE,
    }


def lane_draft(con, gid, me, opp):
    """Draft order for this lane (event: GRID draft actions; roles: A1). Records ORDER only: a later pick may be a
    counter, a flex or a comfort pick; the feed can't say which."""
    picks = con.execute("SELECT seq, team_id, champion FROM draft WHERE game_id=? AND action='pick' ORDER BY seq", (gid,)).fetchall()
    bans = con.execute("SELECT seq, team_id, champion FROM draft WHERE game_id=? AND action='ban' ORDER BY seq", (gid,)).fetchall()
    seq = {(r["team_id"], r["champion"]): r["seq"] for r in picks}
    mine = seq.get((me["team_id"], me["champion"]))
    theirs = seq.get((opp["team_id"], opp["champion"])) if opp else None
    order = [r["seq"] for r in picks]
    return {
        "myChampion": me["champion"], "opponentChampion": opp["champion"] if opp else None,
        "myPick": None if mine is None else order.index(mine) + 1,            # 1..10 among the game's picks
        "opponentPick": None if theirs is None else order.index(theirs) + 1,
        "pickedAfterOpponent": None if mine is None or theirs is None else mine > theirs,
        "teamHadFirstPick": bool(picks) and picks[0]["team_id"] == me["team_id"],
        "picks": [{"n": i + 1, "team": "us" if r["team_id"] == me["team_id"] else "them", "champion": r["champion"]}
                  for i, r in enumerate(picks)],
        "bans": [{"team": "us" if r["team_id"] == me["team_id"] else "them", "champion": r["champion"]} for r in bans],
    }


def mid_roams(con, gid, pid):
    """Roams and lane rotations (A11) from the mid_roams table; None if `fogline mid` hasn't been run."""
    try:
        g = con.execute("SELECT laning_mid FROM mid_game WHERE game_id=? AND player_id=?", (gid, pid)).fetchone()
    except Exception:
        return None
    if not g:
        return None
    rows = con.execute("SELECT * FROM mid_roams WHERE game_id=? AND player_id=? ORDER BY t0", (gid, pid)).fetchall()
    return {"lanedMid": bool(g["laning_mid"]),
            "trips": [{"t0": r["t0"], "t1": r["t1"], "kind": r["kind"], "destination": r["destination"],
                       "x": round(r["far_x"]), "y": round(r["far_y"]), "start": r["start"], "outcome": r["outcome"],
                       "objective": r["objective"], "goldDelta": r["gold_delta"], "laneOpponent": r["opponent"]}
                      for r in rows]}


def mid_priority_for(con, gid, pid):
    """Objective races and forward position (A12) from `fogline mid-priority`; None if not computed for this game."""
    try:
        races = con.execute("SELECT * FROM mid_priority WHERE game_id=? AND player_id=? ORDER BY spawn_t", (gid, pid)).fetchall()
        fw = con.execute("SELECT * FROM mid_forward WHERE game_id=? AND player_id=?", (gid, pid)).fetchone()
    except Exception:
        return None
    if not races and not fw:
        return None
    return {"objectives": [{"objective": r["objective"], "spawnT": r["spawn_t"], "myArrival": r["my_arrival"],
                            "opponentArrival": r["opp_arrival"], "first": r["first"], "leadSec": r["lead_s"],
                            "takenBy": r["taken_by"], "scuttleSide": r["my_side_of_map"]} for r in races],
            "forward": None if not fw else {"meanUnits": fw["forward_mean"], "vsOpponentUnits": fw["forward_diff_mean"],
                                            "aheadShare": fw["ahead_share"], "samples": fw["samples"]}}


def duo_for(con, gid, team_id):
    """Mid-jungle duo play for this team in this game (A13), from `fogline mid-jungle`; None if not computed."""
    try:
        g = con.execute("SELECT * FROM duo_game WHERE game_id=? AND team_id=?", (gid, team_id)).fetchone()
    except Exception:
        return None
    if not g:
        return None
    trips = con.execute("SELECT * FROM duo_trips WHERE game_id=? AND team_id=? ORDER BY t0", (gid, team_id)).fetchall()
    blue = con.execute("SELECT blue_team_id FROM games WHERE game_id=?", (gid,)).fetchone()[0] == team_id
    sk = con.execute("SELECT * FROM duo_skirmishes WHERE game_id=? ORDER BY t0", (gid,)).fetchall()
    return {
        "mid": g["mid_name"], "jungler": g["jungler_name"],
        "trips": [{"t0": t["t0"], "t1": t["t1"], "area": t["area"], "x": round(t["x"]), "y": round(t["y"]),
                   "outcome": t["outcome"]} for t in trips],
        "sideGanks": g["side_ganks"], "sideGanksMidJoined": g["side_ganks_mid_joined"],
        "skirmishes": [{"t0": k["t0"], "t1": k["t1"], "x": round(k["x"]), "y": round(k["y"]), "area": k["area"],
                        "ourDuoThere": bool(k["blue_duo"] if blue else k["red_duo"]),
                        "theirDuoThere": bool(k["red_duo"] if blue else k["blue_duo"]),
                        "ourKills": k["blue_kills"] if blue else k["red_kills"],
                        "theirKills": k["red_kills"] if blue else k["blue_kills"]}
                       for k in sk if (k["blue_duo"] if blue else k["red_duo"])],
        "duoGoldDiff10": g["duo_gold10"],
    }


def gold_diff_at(con, gid, pid, opp_pid, t=600, stale=30):
    """Lane gold difference at t (event: GRID gold totals). None if either snapshot is more than `stale` s old."""
    def g(p):
        r = con.execute("SELECT t, gold_total FROM snapshots WHERE game_id=? AND player_id=? AND t<=? ORDER BY t DESC LIMIT 1",
                        (gid, p, t)).fetchone()
        return r["gold_total"] if r and r["t"] >= t - stale and r["gold_total"] is not None else None
    a, b = g(pid), (g(opp_pid) if opp_pid else None)
    return None if a is None or b is None else a - b


def _sparse(counter):
    return [[ix, iy, s] for (ix, iy), s in sorted(counter.items())]


ROAM_BREAKDOWN = {}


def _load_roam_breakdown(team_ids):
    """Per-game roam breakdowns from `fogline mid-matchups` (generated/roam_breakdown/<teamId>.json), for every team given."""
    ROAM_BREAKDOWN.clear()
    for team_id in team_ids:
        f = paths.OUT / "roam_breakdown" / f"{team_id}.json"
        if not f.exists():
            continue
        team = json.loads(f.read_text())
        for g in team["games"]:
            ROAM_BREAKDOWN[(g["game_id"], g["player"])] = {k: g[k] for k in
                                                         ("observed", "expected", "league_average", "parts", "verdict", "game_specific")}


def all_teams(con):
    """Every team with usable games: [(team id, latest name)], most games first."""
    ok = db.usable_game_ids(con)
    names, counts = {}, defaultdict(int)
    for g in con.execute("SELECT game_id, blue_team_id, blue_team, red_team_id, red_team FROM games ORDER BY started_at"):
        if g["game_id"] not in ok:
            continue
        for tid, name in ((g["blue_team_id"], g["blue_team"]), (g["red_team_id"], g["red_team"])):
            names[tid] = (name or "").strip()
            counts[tid] += 1
    return sorted(names.items(), key=lambda kv: -counts[kv[0]])


def build_all(con, log=print, verify_after=True, workers=None, force=False):
    """Per-game maps for every team (roam breakdowns first, from one model fit), across `workers` processes."""
    from . import roam_matchups
    teams = all_teams(con)
    roam_matchups.write_breakdowns(con, [t for t, _ in teams], log)
    return build_teams(con, teams, log, verify_after, workers or workers_default(), force)


def build(con, team_name, log=print, team_id=None, verify_after=True, force=False):
    """One team's players. A player who also played for other teams keeps only this team's games here;
    use build_all (pathing-export --all-teams) to export everyone with all their games."""
    tid = team_id or profile.team_id_for(con, team_name)
    return build_teams(con, [(tid, team_name)], log, verify_after, force=force)


def _export_player(con, pid, gids, games, team_of, team_name, assumptions):
    """Write one player's index and game files. Returns a log line."""
    pdir = OUT / pid
    if pdir.exists():
        shutil.rmtree(pdir)          # derived output, fully regenerated
    (pdir / "games").mkdir(parents=True)
    heat = defaultdict(lambda: defaultdict(int))      # key → cell → seconds
    alive_secs = defaultdict(int)
    champ_games = defaultdict(int)
    entries, handle = [], None
    for gid in gids:
        g = games[gid]
        parts = {p["player_id"]: p for p in con.execute("SELECT * FROM participants WHERE game_id=?", (gid,))}
        me = parts[pid]
        handle = (me["player_name"] or "").strip() or handle
        champ_of = {p: v["champion"] for p, v in parts.items()}
        track = GameTrack(con, gid)
        doc = export_game(con, gid, pid, track, parts, g, champ_of)
        (pdir / "games" / f"{gid}.json").write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
        champ_games[(me["role"], me["champion"])] += 1
        occ = occupancy(track, pid, g["duration_s"] or 0)
        role = ROLE_KEY.get(me["role"], "unknown")
        after = doc["laneDraft"]["pickedAfterOpponent"]
        pick = "unknown" if after is None else ("last" if after else "first")
        for ph, cells in occ.items():
            for side in ("all", me["side"]):
                for champ in ("*", me["champion"]):
                    for lp in (("all", pick) if champ == "*" else ("all",)):
                        for phase in (ph, "all"):
                            key = f"{role}|{side}|{champ}|{phase}|{lp}"
                            for c, s in cells.items():
                                heat[key][c] += s
                            alive_secs[key] += sum(cells.values())
        entries.append({"id": gid, "date": doc["date"], "patch": doc["patch"], "opponent": doc["opponent"],
                        "side": doc["side"], "result": doc["result"], "champion": doc["champion"], "role": doc["role"],
                        "roleMethod": me["role_method"], "durationSec": doc["durationSec"],
                        "deaths": len(doc["deaths"]), "recalls": len(doc["recalls"]),
                        "controlWards": len(doc["controlWards"]),
                        "laneOpponentChampion": doc["laneDraft"]["opponentChampion"],
                        "lanePick": pick, "laneGoldDiff10": doc["laneGoldDiff10"],
                        "roams": None if not doc["roams"] else sum(1 for r in doc["roams"]["trips"] if r["kind"] == "roam"),
                        "rotations": None if not doc["roams"] else sum(1 for r in doc["roams"]["trips"] if r["kind"] == "rotation"),
                        "file": f"games/{gid}.json"})
    keep_champs = {c for (r, c), n in champ_games.items() if n >= MIN_CHAMP_GAMES}
    role_games = defaultdict(int)
    for (r, _), n in champ_games.items():
        role_games[r] += n
    heatmaps = []
    for key, cells in sorted(heat.items()):
        role, side, champ, phase, lp = key.split("|")
        if champ != "*" and champ not in keep_champs:
            continue
        n_games = sum(1 for e in entries if e["role"] == role and (side == "all" or e["side"] == side)
                      and (champ == "*" or e["champion"] == champ) and (lp == "all" or e["lanePick"] == lp))
        heatmaps.append({"role": role, "side": side, "champion": None if champ == "*" else champ, "phase": phase,
                         "lanePick": lp, "games": n_games, "seconds": alive_secs[key], "cells": _sparse(cells)})
    index = {
        "player": {"id": pid, "handle": handle, "teamId": team_of[pid], "teamName": team_name[team_of[pid]]},
        "roles": {ROLE_KEY.get(r, r): n for r, n in sorted(role_games.items(), key=lambda kv: -kv[1])},
        "champions": sorted(({"role": ROLE_KEY.get(r), "champion": c, "games": n} for (r, c), n in champ_games.items()),
                            key=lambda x: -x["games"]),
        "heatmapGrid": {"cells": GRID, "mapUnits": MAP, "origin": "bottom-left (blue base)",
                        "phases": {k: [a, None if b >= 10 ** 6 else b] for k, (a, b) in PHASES.items()},
                        "minGamesForChampion": MIN_CHAMP_GAMES,
                        "lanePick": "first = picked before the lane opponent, last = picked after (likely counter-pick), "
                                    "all = both; split only for all-champion heatmaps"},
        "heatmaps": heatmaps,
        "games": sorted(entries, key=lambda e: e["date"], reverse=True),
        "provenance": PROVENANCE, "assumptions": assumptions,
    }
    (pdir / "index.json").write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")
    size = sum(f.stat().st_size for f in pdir.rglob("*.json"))
    return f"{handle:12} {len(gids):4} games  {len(heatmaps):4} heatmaps  {size / 1e6:5.1f} MB"


_W = {}


def _worker_init(team_ids, team_of, team_name, games, assumptions):
    """Per worker process: a read-only database connection and the shared inputs (sent once, not per player)."""
    import sqlite3
    con = sqlite3.connect(f"file:{db.DB_PATH}?mode=ro", uri=True, timeout=600)   # wait out another stage's write lock
    con.row_factory = sqlite3.Row
    _load_roam_breakdown(team_ids)
    _W.update(con=con, team_of=team_of, team_name=team_name, games=games, assumptions=assumptions)


def _worker_export(item):
    pid, gids = item
    w = _W
    return pid, _export_player(w["con"], pid, gids, w["games"], w["team_of"], w["team_name"], w["assumptions"])


def _worker_verify(pid):
    lines = []
    n = verify(_W["con"], [pid], lines.append, summary=False)
    return n, lines


def workers_default():
    import os
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def _game_digests(con, gids):
    """{game id: sha256 of every row the export reads for that game}, one scan per table."""
    want = set(gids)
    h = {g: hashlib.sha256() for g in want}
    for t in INPUT_TABLES:
        cur = con.execute(f"SELECT * FROM {t} ORDER BY game_id, rowid")
        cols = [c[0] for c in cur.description]
        for r in cur:
            g = r["game_id"]
            if g in want:
                h[g].update(t.encode())
                h[g].update(json.dumps(dict(zip(cols, r)), default=str, sort_keys=True).encode())
    return {g: x.hexdigest() for g, x in h.items()}


def _code_version():
    from pathlib import Path
    here = Path(__file__).parent
    src = b"".join((here / f).read_bytes() for f in ("pathing.py", "geo.py"))
    return hashlib.sha256(src + str(db.EXTRACTOR_VERSION).encode()).hexdigest()


def _fingerprint(pid, gids, games, digests, breakdowns, team_of, team_name, assumptions, code):
    h = hashlib.sha256(code.encode())
    h.update(json.dumps([pid, team_of[pid], team_name[team_of[pid]], assumptions], sort_keys=True, default=str).encode())
    for gid in gids:
        h.update(json.dumps([gid, dict(games[gid]), digests.get(gid), breakdowns.get(gid)],
                            sort_keys=True, default=str).encode())
    return h.hexdigest()


def build_teams(con, teams, log=print, verify_after=True, workers=1, force=False):
    """Per-player web files for every player of `teams` ([(team id, name)]). Each player is written once with all his
    games for any of these teams; his index names the team of his latest game."""
    team_name = dict(teams)
    _load_roam_breakdown(list(team_name))
    ok = db.usable_game_ids(con)
    games, by_player, team_of = {}, defaultdict(list), {}
    team_games = defaultdict(lambda: defaultdict(int))  # team -> player -> games for that team
    marks = ",".join("?" * len(team_name))
    for g in con.execute(f"SELECT * FROM games WHERE blue_team_id IN ({marks}) OR red_team_id IN ({marks}) ORDER BY started_at",
                         (*team_name, *team_name)):
        if g["game_id"] in ok:
            games[g["game_id"]] = g
    for gid in games:
        for p in con.execute(f"SELECT player_id, team_id FROM participants WHERE game_id=? AND team_id IN ({marks})",
                             (gid, *team_name)):
            by_player[p["player_id"]].append(gid)
            team_of[p["player_id"]] = p["team_id"]        # games are in date order: ends on his latest team
            team_games[p["team_id"]][p["player_id"]] += 1
    assumptions = profile.web_assumptions(("A1", "A5", "A6", "A9", "A10", "A11", "A12", "A13"))
    # Skip players whose inputs are unchanged since the last export (see the module docstring).
    code = _code_version()
    digests = _game_digests(con, games)
    breakdowns = defaultdict(dict)
    for (gid, name), v in ROAM_BREAKDOWN.items():
        breakdowns[gid][name] = v
    old = json.loads(FINGERPRINTS.read_text()) if FINGERPRINTS.exists() and not force else {}
    prints = {pid: _fingerprint(pid, gids, games, digests, breakdowns, team_of, team_name, assumptions, code)
              for pid, gids in by_player.items()}
    unchanged = [pid for pid in by_player if old.get(pid) == prints[pid] and (OUT / pid / "index.json").exists()]
    todo = {pid: gids for pid, gids in by_player.items() if pid not in set(unchanged)}
    log(f"pathing-export: {len(todo)} players to write, {len(unchanged)} unchanged (skipped)"
        + (" [--force]" if force else ""))
    written = []
    if workers > 1 and len(todo) > 1:
        import multiprocessing as mp
        # Largest players first so the slowest jobs don't start last.
        items = sorted(todo.items(), key=lambda kv: -len(kv[1]))
        args = (list(team_name), team_of, team_name, {g: dict(r) for g, r in games.items()}, assumptions)
        with mp.get_context("spawn").Pool(workers, initializer=_worker_init, initargs=args) as pool:
            for pid, line in pool.imap_unordered(_worker_export, items):
                log(line)
                written.append(pid)
            if verify_after:
                problems = 0
                for n, lines in pool.imap_unordered(_worker_verify, written, chunksize=4):
                    problems += n
                    for line in lines:
                        log(line)
                log(f"verified {sum(len(by_player[p]) for p in written)} player-games: {problems} with problems")
                verify_after = False
    else:
        for pid, gids in todo.items():
            log(_export_player(con, pid, gids, games, team_of, team_name, assumptions))
            written.append(pid)
    # Record fingerprints only for players actually on disk now; keep other teams' entries (single-team runs).
    saved = {} if force else dict(old)
    saved.update({pid: prints[pid] for pid in written + unchanged})
    FINGERPRINTS.parent.mkdir(parents=True, exist_ok=True)
    FINGERPRINTS.write_text(json.dumps(saved, sort_keys=True), encoding="utf-8")
    (OUT / "teams").mkdir(parents=True, exist_ok=True)
    handles = {p: json.loads((OUT / p / "index.json").read_text())["player"]["handle"] for p in written + unchanged}
    for tid, name in teams:
        (OUT / "teams" / f"{tid}.json").write_text(json.dumps(
            {"team": {"id": tid, "name": name},
             "players": [{"id": p, "handle": handles[p], "games": n} for p, n in team_games[tid].items()]},
            separators=(",", ":")), encoding="utf-8")
    if verify_after:
        verify(con, written, log)
    return written


def verify(con, pids, log=print, summary=True):
    """Cross-check every exported game file against independent sources. Returns the number of problems."""
    problems = checked = 0
    for pid in pids:
        idx = json.loads((OUT / pid / "index.json").read_text())
        for e in idx["games"]:
            g = json.loads((OUT / pid / e["file"]).read_text())
            fp = con.execute("SELECT kills, deaths, assists FROM final_players WHERE game_id=? AND player_id=?",
                             (g["id"], pid)).fetchone()
            n_snap = con.execute("SELECT COUNT(*) FROM snapshots WHERE game_id=? AND player_id=? AND t >= 0 AND t <= ?",
                                 (g["id"], pid, g["durationSec"])).fetchone()[0]
            kills = sum(1 for t in g["takedowns"] if t["type"] == "kill")
            assists = sum(1 for t in g["takedowns"] if t["type"] == "assist")
            dead = sum(min(d["t"] + (d["respawnSec"] or 10), g["durationSec"]) - d["t"] for d in g["deaths"])
            issues = []
            if (kills, len(g["deaths"]), assists) != (fp["kills"], fp["deaths"], fp["assists"]):
                issues.append(f"K/D/A file {kills}/{len(g['deaths'])}/{assists} vs GRID final {fp['kills']}/{fp['deaths']}/{fp['assists']}")
            if len(g["path"]) != n_snap:
                issues.append(f"path {len(g['path'])} samples vs {n_snap} snapshots")
            if any(b[0] < a[0] for a, b in zip(g["path"], g["path"][1:])):
                issues.append("path not time-ordered")
            if any(not (-200 <= x <= 15200 and -200 <= y <= 15200) for _, x, y in g["path"]):
                issues.append("path point outside the map")
            if g["laneOpponent"] is None:
                issues.append("no lane opponent")
            ld = g["laneDraft"]
            picks = [r["champion"] for r in con.execute(
                "SELECT champion FROM draft WHERE game_id=? AND action='pick' ORDER BY seq", (g["id"],))]
            if len(picks) != 10 or picks[ld["myPick"] - 1] != g["champion"] or \
                    picks[ld["opponentPick"] - 1] != g["laneOpponent"]["champion"] or \
                    ld["pickedAfterOpponent"] != (ld["myPick"] > ld["opponentPick"]):
                issues.append(f"lane draft mismatch {ld['myPick']}/{ld['opponentPick']}")
            checked += 1
            if issues:
                problems += 1
                log(f"  {idx['player']['handle']} {g['id'][:8]} {g['date']}: " + "; ".join(issues))
        # heatmaps split by pick order must add up to the unsplit one
        hm = {(h["role"], h["side"], h["phase"], h["lanePick"]): h for h in idx["heatmaps"] if h["champion"] is None}
        for (role, side, phase, lp), h in hm.items():
            if lp != "all":
                continue
            parts_ = [hm.get((role, side, phase, x)) for x in ("first", "last", "unknown")]
            # A split with no time in this phase (e.g. a game that ended seconds into "late") has no heatmap entry;
            # its games still count toward the unsplit one.
            games_ = sum(p["games"] if p else sum(1 for e in idx["games"] if e["role"] == role and e["lanePick"] == x
                                                  and (side == "all" or e["side"] == side))
                         for p, x in zip(parts_, ("first", "last", "unknown")))
            if sum(p["seconds"] for p in parts_ if p) != h["seconds"] or games_ != h["games"]:
                problems += 1
                log(f"  {idx['player']['handle']} pick-split heatmaps don't add up for {role}/{side}/{phase}")
        # heatmap time can't exceed time alive in those games
        for h in idx["heatmaps"]:
            if h["phase"] == "all" and h["side"] == "all" and h["champion"] is None and h["lanePick"] == "all":
                games = [e for e in idx["games"] if e["role"] == h["role"]]
                total = sum(e["durationSec"] + 1 for e in games)
                if h["seconds"] > total or sum(c[2] for c in h["cells"]) != h["seconds"]:
                    problems += 1
                    log(f"  {idx['player']['handle']} heatmap {h['role']}: {h['seconds']}s vs {total}s of games")
                else:
                    log(f"  {idx['player']['handle']:10} {h['role']:7} heatmap covers {h['seconds'] / total:.0%} of game time "
                        f"({h['games']} games; the rest is dead time or >20 s without a position)")
    if summary:
        log(f"verified {checked} player-games: {problems} with problems")
    return problems
