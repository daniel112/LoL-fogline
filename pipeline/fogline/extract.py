"""Extract facts from GRID LoL feeds into SQLite. Facts only: no heuristics live here.

One streaming pass per series. Each event is routed to its game (partial states carry only the
current game; full states carry every game, so those go to the game in progress). Undo events
(`player-!purchased-item`, rolled-back games) are applied, not ignored.
"""
import csv
import json
from collections import Counter
from compression import zstd

from . import db, paths

NPC_KILL = ("player-killed-ATierNPC", "player-killed-BTierNPC", "player-killed-STierNPC")
STRUCTURE = ("player-destroyed-tower", "player-destroyed-fortifier", "player-destroyed-base",
             "team-destroyed-tower", "team-destroyed-fortifier", "team-destroyed-base")
ITEM_ACTIONS = {"player-purchased-item": "purchased", "player-sold-item": "sold", "player-lost-item": "lost",
                "player-acquired-item": "acquired", "player-pickedUp-item": "pickedUp"}


def team_series(team_name, with_league=False, everything=False):
    """Series ids + meta rows for every LoL game involving `team_name` (exact match on team name).
    with_league: also every other game in the same events, used only as a league baseline."""
    with open(paths.DATA / "lol" / "series.csv", encoding="utf-8") as f:
        series = {r["series_id"]: r for r in csv.DictReader(f)}
    with open(paths.meta("games.csv"), encoding="utf-8") as f:
        allrows = [r for r in csv.DictReader(f) if r["title"] == "lol"]
    rows = [r for r in allrows if team_name in (r["team1_name"], r["team2_name"])]
    if everything:
        rows = allrows
    elif with_league:
        events = {series.get(r["series_id"], {}).get("event") for r in rows}
        rows = [r for r in allrows if series.get(r["series_id"], {}).get("event") in events]
    out = {}
    for r in rows:
        out.setdefault(r["series_id"], {"series": series.get(r["series_id"], {}), "games": []})["games"].append(r)
    return out


def _pos(state):
    p = ((state or {}).get("game") or {}).get("position") or {}
    return p.get("x"), p.get("y")


class GameAcc:
    """Accumulates facts for one game."""

    def __init__(self, gid):
        self.gid = gid
        self.clock = None
        self.first_clock = None
        self.n_events = 0
        self.n_pauses = 0
        self.players = {}          # pid -> merged snapshot dict
        self.team_of = {}
        self.snap = {}             # (pid, t) -> row
        self.kills, self.objs, self.items, self.ults = [], [], [], []
        self.spawns = []
        self.levels = []               # (t, pid, level)
        self.plates = []               # (t, lane, pid, team_id, x, y)
        self.checkpoints = {}          # (t, pid) -> stats row from a mid-game full-state resend
        self.item_names = {}
        self.started = self.ended = False
        self.rolled_back = False
        self.post_end = 0
        self.clock_glitches = 0
        self.quests = {}               # pid -> role-quest item names ever held        # events dropped for an impossible forward clock jump              # events ignored after the game ended
        self.null_pos = Counter()      # pid -> events where GRID sent position: null


def extract_series(con, series_id, meta_games):
    known = {g["game_id"]: g for g in meta_games}
    acc = {gid: GameAcc(gid) for gid in known}
    current = None
    first_seq = None
    last_full = None
    path = paths.feed(series_id)
    with zstd.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            if first_seq is None:
                first_seq = env["sequenceNumber"]
            for e in env["events"]:
                t = e["type"]
                st = e.get("seriesState") or {}
                if e.get("includesFullState") and st:
                    last_full = st
                if t == "series-started-game":
                    current = e["target"]["id"]
                if t == "series-!started-game" and e["target"]["id"] in acc:
                    acc[e["target"]["id"]].rolled_back = True
                games = [g for g in (st.get("games") or []) if g.get("id") in acc]
                if len(games) == 1:
                    g = games[0]
                else:
                    g = next((x for x in games if x["id"] == current), None)
                if g is None:
                    continue
                a = acc[g["id"]]
                _apply(a, e, g, t)
    return acc, last_full, first_seq


def _apply(a, e, g, t):
    """Route one event into its game. Nothing is recorded after series-ended-game: GRID keeps sending
    states for a finished game later in the series, with bogus clocks (e.g. 498297s) and stale values."""
    if a.ended:
        a.post_end += 1
        return
    _apply_inner(a, e, g, t)
    if t == "series-ended-game":
        a.ended = True


def _apply_inner(a, e, g, t):
    a.n_events += 1
    if t == "series-started-game":
        a.started = True
    elif t == "series-paused-game":
        a.n_pauses += 1
    if t.startswith("grid-"):
        return   # feed bookkeeping (e.g. grid-invalidated-series) can carry a bad state: never take state from it
    c = (g.get("clock") or {}).get("currentSeconds")
    if c is not None and a.clock is not None and a.started and c > a.clock + 120:
        a.clock_glitches += 1     # stray event with an impossible clock (seen: 498297s, occurredAt hours early)
        return
    if c is not None:
        a.clock = c
        if a.started and a.first_clock is None:
            a.first_clock = c
    prev_gold = {pid: p.get("totalMoneyEarned") for pid, p in a.players.items()}
    if e.get("includesFullState") and a.started and a.clock is not None and a.clock > 0:
        _checkpoint(a, g)
    for team in g.get("teams") or []:
        for p in team.get("players") or []:
            snap = a.players.setdefault(p["id"], {"alive": True})
            a.team_of[p["id"]] = team["id"]
            for k in ("money", "netWorth", "totalMoneyEarned", "alive", "position", "name"):
                if k in p:
                    snap[k] = p[k]
            for it in (p.get("inventory") or {}).get("items", []):
                if it.get("name"):
                    a.item_names[it["id"]] = it["name"]
                    if "Quest" in it["name"]:
                        a.quests.setdefault(p["id"], set()).add(it["name"])
            if a.started and "position" in p and not p["position"]:
                a.null_pos[p["id"]] += 1
            elif a.started and "position" in p and a.clock is not None:
                a.snap[(p["id"], a.clock)] = (p["position"]["x"], p["position"]["y"], snap.get("totalMoneyEarned"),
                                              snap.get("netWorth"), int(bool(snap.get("alive", True))))
    if not a.started:
        return
    act, tgt = e.get("actor") or {}, e.get("target") or {}
    ast, tst = act.get("state") or {}, tgt.get("state") or {}
    clock = a.clock
    if t == "player-killed-player":
        assists = []
        for gd in (e.get("seriesStateDelta") or {}).get("games", []):
            for team in gd.get("teams", []):
                for p in team.get("players", []):
                    if "killAssistsGiven" in p and p["id"] != act["id"]:
                        assists.append(p["id"])
        kx, ky = _pos(ast)
        vx, vy = _pos(tst)
        ad = ((act.get("stateDelta") or {}).get("game") or {})
        vd = ((tgt.get("stateDelta") or {}).get("game") or {})
        a.kills.append((clock, "player", act["id"], tgt["id"], json.dumps(assists), kx, ky, vx, vy,
                        int(bool(ad.get("firstKill"))), prev_gold.get(act["id"]),
                        (ast.get("game") or {}).get("totalMoneyEarned"),
                        (vd.get("respawnClock") or {}).get("currentSeconds")))
    elif t == "team-killed-player":     # execution (tower/minions/monster): a death without a player killer
        vx, vy = _pos(tst)
        vd = ((tgt.get("stateDelta") or {}).get("game") or {})
        a.kills.append((clock, "team", act["id"], tgt["id"], "[]", None, None, vx, vy, 0, None, None,
                        (vd.get("respawnClock") or {}).get("currentSeconds")))
    elif t in NPC_KILL:
        x, y = _pos(ast)
        a.objs.append((clock, "monster", tgt["id"], act["id"], a.team_of.get(act["id"]), x, y))
    elif t in STRUCTURE:
        x, y = _pos(ast)
        pid = act["id"] if act.get("type") == "player" else None
        tid = a.team_of.get(pid) if pid else act["id"]
        a.objs.append((clock, "structure", tgt["id"], pid, tid, x, y))
    elif t in ITEM_ACTIONS:
        x, y = _pos(ast)
        iid = tgt.get("id")
        name = tst.get("name") or a.item_names.get(iid)
        a.items.append([clock, act["id"], ITEM_ACTIONS[t], iid, name, x, y, 0])
    elif t == "player-!purchased-item":
        iid = tgt.get("id")
        for row in reversed(a.items):     # undo the most recent matching purchase
            if row[1] == act["id"] and row[2] == "purchased" and row[3] == iid and not row[7]:
                row[7] = 1
                break
    elif t.startswith("game-respawned-") and t.endswith("TierNPC"):
        a.spawns.append((clock, tgt.get("id"), t.removeprefix("game-respawned-")))
    elif t.startswith("player-completed-destroyTurretPlate"):     # e.g. ...PlateBot: the plate's lane, last hit by actor
        x, y = _pos(ast)
        a.plates.append((clock, t.removeprefix("player-completed-destroyTurretPlate").lower(), act["id"],
                         a.team_of.get(act["id"]), x, y))
    elif t == "player-completed-increaseLevel":
        lv = next((o.get("completionCount") for o in (ast.get("game") or {}).get("objectives", [])
                   if o.get("type") == "increaseLevel"), None)
        if lv is not None:
            a.levels.append((clock, act["id"], lv + 1))
    elif t == "player-used-ability":
        x, y = _pos(ast)
        a.ults.append((clock, act["id"], tgt.get("id"), x, y))


def _checkpoint(a, g):
    """GRID resends the full state a few times per game (around 6:30, 13:00, ...). Those resends carry exact
    per-player counters the event stream doesn't: minions killed, XP, damage, vision score. Facts, stored as-is."""
    for team in g.get("teams") or []:
        for p in team.get("players") or []:
            if not (p.get("character") or {}).get("name"):
                continue
            units = {u["unitName"]: u["count"] for u in p.get("unitKills", [])}
            lvl = next((o["completionCount"] for o in p.get("objectives", []) if o["type"] == "increaseLevel"), 0) + 1
            a.checkpoints[(a.clock, p["id"])] = (
                units.get("minion", 0), units.get("neutralMinion", 0), p.get("experiencePoints"), lvl,
                p.get("totalMoneyEarned"), p.get("kills", 0), p.get("deaths", 0), p.get("killAssistsGiven", 0),
                p.get("damageDealt"), p.get("damageTaken"), p.get("visionScore"), p.get("currentHealth"),
                p.get("maxHealth"))


def write_series(con, series_id, meta, acc, last_full, first_seq):
    sr = meta["series"]
    fgames = {g["id"]: g for g in (last_full or {}).get("games", [])}
    for mg in meta["games"]:
        gid = mg["game_id"]
        a = acc[gid]
        db.clear_game(con, gid)
        fg = fgames.get(gid, {})
        sides = {t["id"]: t.get("side") for t in fg.get("teams", [])}
        names = {t["id"]: t.get("name") for t in fg.get("teams", [])}
        blue = next((tid for tid, s in sides.items() if s == "blue"), None)
        red = next((tid for tid, s in sides.items() if s == "red"), None)
        winner = next((t["id"] for t in fg.get("teams", []) if t.get("won")), None)
        con.execute("INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            gid, series_id, int(mg["game_number"]), sr.get("event"), sr.get("stage"), mg["patch"], mg["started_at"],
            (fg.get("clock") or {}).get("currentSeconds"), blue, red, names.get(blue), names.get(red), winner,
            int(mg["session_valid"] == "True"), first_seq, a.first_clock, a.n_events, a.n_pauses,
            db.EXTRACTOR_VERSION))
        ghosts = []
        for d in fg.get("draftActions", []):
            con.execute("INSERT OR REPLACE INTO draft VALUES (?,?,?,?,?)",
                        (gid, d["sequenceNumber"], d["drafter"]["id"], d["type"], d["draftable"]["name"]))
        for team in fg.get("teams", []):
            obj = {o["type"]: o["completionCount"] for o in team.get("objectives", [])}
            con.execute("INSERT INTO final_teams VALUES (?,?,?,?,?,?,?)",
                        (gid, team["id"], team.get("side"), int(bool(team.get("won"))), team.get("kills", 0),
                         team.get("deaths", 0), json.dumps(obj)))
            for p in team.get("players", []):
                if not (p.get("character") or {}).get("name"):
                    ghosts.append(p.get("name"))   # roster entry that never played (no champion, no gold)
                    continue
                units = {u["unitName"]: u["count"] for u in p.get("unitKills", [])}
                lvl = next((o["completionCount"] for o in p.get("objectives", []) if o["type"] == "increaseLevel"), 0) + 1
                items = [i["name"] for i in (p.get("inventory") or {}).get("items", [])]
                con.execute("INSERT INTO final_players VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    gid, p["id"], team["id"], p.get("kills", 0), p.get("deaths", 0), p.get("killAssistsGiven", 0),
                    units.get("minion", 0), units.get("neutralMinion", 0), units.get("ward", 0),
                    p.get("totalMoneyEarned", 0), p.get("damageDealt", 0), p.get("visionScore", 0), lvl,
                    json.dumps(items)))
                con.execute("INSERT INTO participants (game_id, player_id, player_name, team_id, side, champion, quest_seen) "
                            "VALUES (?,?,?,?,?,?,?)", (gid, p["id"], p.get("name"), team["id"], team.get("side"),
                                                       (p.get("character") or {}).get("name"),
                                                       json.dumps(sorted(a.quests.get(p["id"], [])))))
        con.executemany("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?)",
                        [(gid, pid, t, *v) for (pid, t), v in a.snap.items()])
        con.executemany("INSERT INTO kills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [(gid, *k) for k in a.kills])
        con.executemany("INSERT INTO objectives VALUES (?,?,?,?,?,?,?,?)", [(gid, *o) for o in a.objs])
        con.executemany("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?)", [(gid, *i) for i in a.items])
        con.executemany("INSERT INTO ults VALUES (?,?,?,?,?,?)", [(gid, *u) for u in a.ults])
        con.executemany("INSERT INTO npc_spawns VALUES (?,?,?,?)", [(gid, *sp) for sp in a.spawns])
        con.executemany("INSERT INTO levels VALUES (?,?,?,?)", [(gid, *lv) for lv in a.levels])
        con.executemany("INSERT INTO plates VALUES (?,?,?,?,?,?,?)", [(gid, *pl) for pl in a.plates])
        con.executemany("INSERT INTO checkpoints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(gid, t, pid, *v) for (t, pid), v in a.checkpoints.items()])
        con.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)",
                    (gid, "feed_game_lifecycle", "pass" if a.started and a.ended and not a.rolled_back else "fail",
                     f"started={a.started} ended={a.ended} rolled_back={a.rolled_back} in_final_state={gid in fgames}; "
                     f"{a.post_end} events after game end ignored; {a.clock_glitches} events with impossible clock dropped"))
        con.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)",
                    (gid, "ghost_players", "warn" if ghosts else "pass",
                     f"excluded roster entries with no champion: {ghosts}" if ghosts else "none"))
        names_by_id = {p["id"]: p.get("name") for t in fg.get("teams", []) for p in t.get("players", [])}
        con.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)",
                    (gid, "null_positions", "warn" if a.null_pos else "pass",
                     ", ".join(f"{names_by_id.get(k, k)}: {v}" for k, v in a.null_pos.items()) or "none"))


def extract_team(team_name, log=print, with_league=False, everything=False):
    con = db.connect()
    series = team_series(team_name, with_league, everything)
    for i, (sid, meta) in enumerate(sorted(series.items()), 1):
        acc, last_full, first_seq = extract_series(con, sid, meta["games"])
        write_series(con, sid, meta, acc, last_full, first_seq)
        con.commit()
        log(f"[{i}/{len(series)}] {sid} {meta['series'].get('teams', '')}: {len(meta['games'])} game(s)")
    db.apply_player_aliases(con, log)        # test accounts -> real players (db.PLAYER_ALIASES)
    return con
