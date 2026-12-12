"""Web export for teamfights (docs/teamfights.md, v1):
  data/teams/<teamId>/teamfights.json               TeamfightSummary: team rates, games, every fight (no players)
  data/teams/<teamId>/teamfights/<gameId>.json      TeamfightGameDetail: per fight, the players and ults

Reads the fights / fight_players / fight_ults tables from `fogline teamfights`. Every fight is seen from the scouted
team's side ("us" / "them"). Team rates come with 95% intervals and the league's rate over every team's fights.
"""
import json
from collections import Counter, defaultdict

from . import geo, paths, teamfights
from .toplane import teleports
from .profile import wilson

REPLAY_BEFORE, REPLAY_AFTER = 30, 20   # replay window around a fight (s)
TRAVEL_ULT_MATCH = 8   # a long jump within this many seconds of the player's own travel ult is the ult, not a Teleport
GOLD_EDGE = 1000                # net worth gap that counts as an edge in "better position" (A28)
DERIVED = lambda *a: {"source": "derived", "assumptions": list(a)}
EVENT = {"source": "event", "assumptions": []}

CAVEATS = [
    "GRID records only ultimate (R) casts: no Q, W, E or summoner spells (Flash, Teleport), so 'who started it' means "
    "the first ult.",
    "No damage, healing or health during a fight: a fight is only seen when someone dies, and nothing says who was "
    "low.",
    "Stealth ward placements aren't in the feed; Control Ward placements are inferred (A6).",
    "Ult cooldowns are estimated (A28): the feed has no cooldowns, ranks or ability haste.",
    "Positions are sampled about every 3 seconds, so a flank or a late arrival can be missed.",
]


GROUPS = ["Dragon", "Elder Dragon", "Baron", "Atakhan", "Herald / Grubs", "Towers & base", "Scuttle", "No objective"]


def group_of(fighting_for):
    """What a fight was for, in the page's coarse groups (every drake type is one 'Dragon')."""
    f = fighting_for or ""
    if f == "Elder Dragon":
        return "Elder Dragon"
    if f.endswith("Drake"):
        return "Dragon"
    if f in ("Baron", "Atakhan"):
        return f
    if f in ("Rift Herald", "Void Grubs"):
        return "Herald / Grubs"
    if f in ("Tower", "Inhibitor", "Nexus"):
        return "Towers & base"
    if f == "Scuttle crab":
        return "Scuttle"
    return "No objective"


def _mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def _rate(k, n, base=None):
    lo, hi = wilson(k, n)
    out = {"k": k, "n": n, "lo": round(lo, 3), "hi": round(hi, 3)}
    if base is not None:
        out["league"] = round(base, 3)
        out["clear"] = None if n < 8 else ("above" if lo > base else "below" if hi < base else None)
    return out


def _flip(side):
    return "red" if side == "blue" else "blue"


def _edges(f, us):
    them = _flip(us)
    g = lambda col, s: f[f"{s}_{col}"] or 0
    nw_diff = g("networth", us) - g("networth", them)
    raw = {
        "numbers": g("present", us) - g("present", them),
        "ults": g("ults_up", us) - g("ults_up", them),
        "vision": g("cw", us) - g("cw", them),
        "gold": 0 if abs(nw_diff) < GOLD_EDGE else nw_diff,
    }
    edge = {k: ("us" if v > 0 else "them" if v < 0 else "even") for k, v in raw.items()}
    score = sum(v == "us" for v in edge.values()) - sum(v == "them" for v in edge.values())
    better = "us" if score > 0 else "them" if score < 0 else "even"
    return edge, better


def _summary(f, us, team, opp, edge, better):
    them = _flip(us)
    when = _mmss(f["t0"])
    where = f["zone"]
    parts = [f"At {when}, {where}."]
    if f["fighting_for"]:
        parts.append(f"Fighting for {f['fighting_for']}.")
    label = {"numbers": "numbers", "ults": "ults up", "vision": "Control Wards nearby", "gold": "gold"}
    if better == "even":
        parts.append("Neither team had the better position.")
    else:
        who = team if better == "us" else opp
        why = [label[k] for k, v in edge.items() if v == better]
        parts.append(f"{who} had the better position ({', '.join(why)}).")
    ku, kt = f[f"{us}_kills"], f[f"{them}_kills"]
    res = "won" if ku > kt else "lost" if kt > ku else "drew"
    parts.append(f"{team} {res} it {ku}–{kt}"
                 f" ({f[f'{us}_present']}v{f[f'{them}_present']}).")
    if f["objective"]:
        taker = team if f["objective_side"] == us else opp
        parts.append(f"{taker} took {f['objective']} at {_mmss(f['objective_t'])}.")
    return " ".join(parts)


def _team_rows(con, tid):
    return con.execute(
        "SELECT f.*, p.side AS us FROM fights f JOIN (SELECT DISTINCT game_id, team_id, side FROM participants) p "
        "ON p.game_id = f.game_id AND p.team_id = ? ORDER BY f.game_id, f.fight_id", (tid,)).fetchall()


# Fixed Summoner's Rift structure positions (map units; the feed gives the killer's position, not the structure's).
# Lane number 1 = outer, 2 = inner, 3 = inhibitor turret; base 1/2 = the two nexus turrets.
STRUCTURES = {
    "blue-turret-top-1": (981, 10441), "blue-turret-top-2": (1512, 6699), "blue-turret-top-3": (1169, 4287),
    "blue-turret-mid-1": (5846, 6396), "blue-turret-mid-2": (5048, 4812), "blue-turret-mid-3": (3651, 3696),
    "blue-turret-bot-1": (10504, 1029), "blue-turret-bot-2": (6919, 1483), "blue-turret-bot-3": (4281, 1253),
    "blue-turret-base-1": (1748, 2270), "blue-turret-base-2": (2177, 1807),
    "blue-inhibitor-top": (1171, 3571), "blue-inhibitor-mid": (3203, 3208), "blue-inhibitor-bot": (3452, 1236),
    "red-turret-top-1": (4318, 13875), "red-turret-top-2": (7943, 13411), "red-turret-top-3": (10481, 13650),
    "red-turret-mid-1": (8955, 8510), "red-turret-mid-2": (9767, 10113), "red-turret-mid-3": (11134, 11207),
    "red-turret-bot-1": (13866, 4505), "red-turret-bot-2": (13327, 8226), "red-turret-bot-3": (13624, 10572),
    "red-turret-base-1": (12611, 13084), "red-turret-base-2": (13052, 12612),
    "red-inhibitor-top": (11261, 13676), "red-inhibitor-mid": (11598, 11667), "red-inhibitor-bot": (13604, 11316),
}
INHIB_RESPAWN = 300          # an inhibitor comes back 5 minutes after it's destroyed (game rule)
PITS = {"dragon": (9866, 4414), "baron": (5007, 10471)}
SPAWN_AHEAD = 600            # export next spawns up to 10 minutes after the replay, for the countdown


def _pit_of(npc):
    """Which pit a monster spawns in, and its label; None for scuttles."""
    if npc.endswith("Drake") or npc == "elderDragon":
        return "dragon"
    if npc in ("baron", "riftHerald") or npc.startswith("voidGrub"):
        return "baron"
    if npc.endswith("Atakhan"):
        return "atakhan"
    return None


def _structure_label(target):
    side, kind, *rest = target.split("-")
    if kind == "inhibitor":
        return f"{rest[0].capitalize()} inhibitor"
    lane, n = rest
    if lane == "base":
        return "Nexus turret"
    return f"{lane.capitalize()} {({'1': 'outer', '2': 'inner', '3': 'inhibitor'})[n]} turret"


def _monsters(spawns, kills, frm, to):
    """Spawn-to-taken intervals for the epic monsters around a replay: [{name, pit, spawn, taken, by_team, pos}].
    Spawns and kills are events; the three Void Grubs count as one camp (up while any is)."""
    out = []
    for s in spawns:
        pit = _pit_of(s["npc"])
        if not pit or s["npc"] in ("voidGrub2", "voidGrub3") or s["t"] > to + SPAWN_AHEAD:
            continue
        npcs = ("voidGrub1", "voidGrub2", "voidGrub3") if s["npc"] == "voidGrub1" else (s["npc"],)
        took = [k for k in kills if k["target"] in npcs and k["t"] >= s["t"]]
        if s["npc"] == "voidGrub1":
            took = took[:3]
            done = took[-1] if len(took) == 3 else None
        else:
            done = took[0] if took else None
        if done and done["t"] < frm:
            continue
        pos = PITS.get(pit) or ((round(done["x"]), round(done["y"])) if done and done["x"] is not None else None)
        out.append({"name": "Void Grubs" if s["npc"] == "voidGrub1" else teamfights._objective_label(s["npc"]),
                    "pit": pit, "spawn": s["t"], "taken": done["t"] if done else None,
                    "byTeam": str(done["team_id"]) if done else None,
                    "pos": {"x": pos[0], "y": pos[1]} if pos else None})
    return out


# A team's league, from the event name's prefix ("LCS - Split 2 2026" -> LCS). LCS and LTA North are the same league
# (it was LTA North in 2025); cross-conference events count towards each side's home league.
LEAGUE_KEY = {"LCS": "NA", "LTA North": "NA", "LTA South": "SA", "LCK": "LCK", "LEC": "LEC"}


def _prefix(event):
    return (event or "").split(" - ")[0]


def _home_leagues(con):
    """team_id -> league key: the league of most of its games (cross-conference events left out)."""
    seen = defaultdict(Counter)
    for event, blue, red in con.execute("SELECT event, blue_team_id, red_team_id FROM games"):
        k = LEAGUE_KEY.get(_prefix(event))
        if k:
            seen[blue][k] += 1
            seen[red][k] += 1
    return {t: c.most_common(1)[0][0] for t, c in seen.items()}


def _baselines(con):
    """Average-team rates over every teamfight appearance (each fight counted once per side), for every
    (league, year) with "all" for both: a side counts in its team's home league. -> ({(league, year): rates}, labels)."""
    home = _home_leagues(con)
    games = {r["game_id"]: (r["event"], str(r["started_at"])[:4], r["blue_team_id"], r["red_team_id"])
             for r in con.execute("SELECT game_id, event, started_at, blue_team_id, red_team_id FROM games")}
    c = defaultdict(Counter)
    grp = defaultdict(lambda: defaultdict(Counter))
    split = defaultdict(lambda: defaultdict(Counter))   # key -> (group, split) -> n / hit; group "All" = every fight
    sides = defaultdict(set)
    names = defaultdict(Counter)                         # (league, year) -> event prefixes, for the label
    for f in con.execute("SELECT * FROM fights WHERE kind='teamfight'"):
        event, year, blue, red = games[f["game_id"]]
        for us in ("blue", "red"):
            them = _flip(us)
            lg = home.get(blue if us == "blue" else red)
            keys = [(L, Y) for L in ({lg, "all"} - {None}) for Y in (year, "all")]
            for key in keys:
                if LEAGUE_KEY.get(_prefix(event)):
                    names[key][_prefix(event)] += 1
                sides[key].add((f["game_id"], us))
                cc = c[key]
                for sk, res in _split_keys(f, us):
                    for gname in (group_of(f["fighting_for"]), "All"):
                        split[key][(gname, sk)]["n"] += 1
                        split[key][(gname, sk)]["hit"] += res
                g = grp[key][group_of(f["fighting_for"])]
                g["n"] += 1
                g["won"] += f["result"] == us
                cc["n"] += 1
                cc["won"] += f["result"] == us
                if f[f"{us}_present"] == f[f"{them}_present"]:
                    cc["even_n"] += 1
                    cc["even_won"] += f["result"] == us
                if f["first_ult_side"]:
                    cc["fu_n"] += 1
                    cc["fu"] += f["first_ult_side"] == us
                if f["result"] == us:
                    cc["conv_n"] += 1
                    cc["conv"] += f["objective_side"] == us and f["objective"] is not None
    div = lambda a, b: a / b if b else None
    out = {}
    for key, cc in c.items():
        out[key] = {"per_game": cc["n"] / max(len(sides[key]), 1), "won": div(cc["won"], cc["n"]),
                    "even_won": div(cc["even_won"], cc["even_n"]), "first_ult": div(cc["fu"], cc["fu_n"]),
                    "conversion": div(cc["conv"], cc["conv_n"]), "n": cc["n"],
                    "games": len({g for g, _ in sides[key]}),
                    "by_group": {k: round(v["won"] / v["n"], 3) for k, v in grp[key].items() if v["n"]},
                    "splits": _nest({k: round(v["hit"] / v["n"], 3) for k, v in split[key].items() if v["n"]}),
                    "label": " / ".join(p for p, _ in names[key].most_common()) if key[0] != "all" else "all leagues"}
    return out, home


def _baseline_view(b):
    """What the page needs from one baseline."""
    return {"label": b["label"], "games": b["games"], "won": round(b["won"], 3), "evenWon": round(b["even_won"], 3),
            "byGroup": b["by_group"], "splits": b["splits"]}


def _split_keys(f, us):
    """[(split key, hit)] for one fight from one side: win rate by numbers / gold / first ult at the start, and what
    followed a win (they took an objective within 60 s) or a loss (the other team did)."""
    edge, _ = _edges(f, us)
    won = f["result"] == us
    out = [(f"numbers.{edge['numbers']}", won), (f"gold.{edge['gold']}", won), (f"side.{us}", won)]
    if f["first_ult_side"]:
        out.append((f"firstUlt.{'us' if f['first_ult_side'] == us else 'them'}", won))
    took = f["objective"] is not None and f["objective_side"] == us
    gave = f["objective"] is not None and f["objective_side"] == _flip(us)
    if won:
        out.append(("after.won", took))
    elif f["result"] == _flip(us):
        out.append(("after.lost", gave))
    return out


def _nest(flat):
    """{(group, "a.b"): v} -> {group: {a: {b: v}}}."""
    out = defaultdict(lambda: defaultdict(dict))
    for (g, key), v in flat.items():
        a, b = key.split(".")
        out[g][a][b] = v
    return {g: dict(d) for g, d in out.items()}


def _replays(con, gid, fights, players, cooldowns, champ_ability, tid):
    """{fight_id: replay} for one game: every player's positions around the fight, their deaths, and what's needed to
    show 'ult likely up' over time (A28: level 6 time, estimated cooldown, ult uses)."""
    snaps = defaultdict(list)
    for pid, t, x, y, alive in con.execute(
            "SELECT player_id, t, x, y, alive FROM snapshots WHERE game_id=? AND x IS NOT NULL ORDER BY t", (gid,)):
        snaps[pid].append((t, round(x), round(y), alive))
    objs = [dict(r) for r in con.execute(
        "SELECT t, target, team_id, x, y FROM objectives WHERE game_id=? ORDER BY t", (gid,))]
    spawns = [dict(r) for r in con.execute("SELECT t, npc FROM npc_spawns WHERE game_id=? ORDER BY t", (gid,))]
    us_side = (con.execute("SELECT side FROM participants WHERE game_id=? AND team_id=? LIMIT 1", (gid, tid)).fetchone()
               or [None])[0]
    destroyed = {o["target"]: o["t"] for o in reversed(objs) if o["target"] in STRUCTURES}   # first destruction
    inhib_down = defaultdict(list)
    for o in objs:
        if "-inhibitor-" in o["target"]:
            inhib_down[o["target"]].append(o["t"])
    deaths = defaultdict(list)
    for t, victim in con.execute("SELECT t, victim_id FROM kills WHERE game_id=? ORDER BY t", (gid,)):
        deaths[victim].append(t)
    lvl6 = {}
    for pid, t in con.execute("SELECT player_id, MIN(t) FROM levels WHERE game_id=? AND level >= 6 GROUP BY 1", (gid,)):
        lvl6[pid] = t
    uses = defaultdict(list)
    travel = defaultdict(list)
    for pid, t0, reach in con.execute("SELECT player_id, t0, reach FROM ult_casts WHERE game_id=? AND kind='ult' ORDER BY t0", (gid,)):
        uses[pid].append(t0)
        if reach == "travel":
            travel[pid].append(t0)
    # Teleports (A20, toplane.teleports), for every player and all game long (the top-lane analysis stops at 25:00).
    tps = {}
    for pid, s in snaps.items():
        found = teleports([(t, x, y, None, alive) for t, x, y, alive in s], until=10 ** 9)
        tps[pid] = [tp for tp in found if not any(abs(tp[1] - u) <= TRAVEL_ULT_MATCH for u in travel.get(pid, []))]
    out = {}
    for f in fights:
        frm, to = max(0, f["t0"] - REPLAY_BEFORE), f["t1"] + REPLAY_AFTER
        if f["objective_t"] is not None:   # play on until the objective the fight led to is taken (up to 60 s, A26)
            to = max(to, f["objective_t"] + 5)
        ps = {}
        for p in players[(gid, f["fight_id"])]:
            pid = p["player_id"]
            s = snaps.get(pid, [])
            # one sample either side of the window, so positions interpolate right up to its edges
            i0 = max(0, next((i for i, r in enumerate(s) if r[0] >= frm), len(s)) - 1)
            i1 = next((i for i, r in enumerate(s) if r[0] > to), len(s))
            ability = champ_ability.get(p["champion"])
            ult = None
            if teamfights.ult_tracked(ability):
                cd = cooldowns.get(ability, teamfights.CD_DEFAULT)
                ult = {"level6": lvl6.get(pid), "cooldown": cd,
                       "uses": [t for t in uses.get(pid, []) if frm - cd <= t <= to]}
            ps[pid] = {"samples": [list(r) for r in s[i0:i1 + 1]],
                       "teleports": [{"t0": a, "t1": b, "from": {"x": x0, "y": y0}, "to": {"x": x1, "y": y1},
                                      "fromZone": geo.zone(x0, y0)}
                                     for a, b, x0, y0, x1, y1, _ in tps.get(pid, []) if frm - 5 <= b and a <= to],
                       "deaths": [t for t in deaths.get(pid, []) if frm - 60 <= t <= to], "ult": ult}
        objectives = [{"t": o["t"], "name": teamfights._objective_label(o["target"]),
                       "by": "us" if str(o["team_id"]) == str(tid) else "them",
                       "pos": {"x": round(o["x"]), "y": round(o["y"])} if o["x"] is not None else None}
                      for o in objs if frm <= o["t"] <= to]
        # Structures: owner, where, and when they were down (towers stay down; inhibitors come back after 5 min).
        structures = []
        for target, (x, y) in STRUCTURES.items():
            down = ([[t, t + INHIB_RESPAWN] for t in inhib_down[target] if t <= to] if "-inhibitor-" in target
                    else ([[destroyed[target], None]] if target in destroyed and destroyed[target] <= to else []))
            structures.append({"id": target, "name": _structure_label(target), "owner": "us" if target.startswith(us_side or "?") else "them",
                               "kind": "inhibitor" if "-inhibitor-" in target else "turret", "pos": {"x": x, "y": y},
                               "down": down})
        monsters = [{**m, "by": None if m["byTeam"] is None else ("us" if m["byTeam"] == str(tid) else "them")}
                    for m in _monsters(spawns, [o for o in objs], frm, to)]
        for m in monsters:
            m.pop("byTeam")
        out[f["fight_id"]] = {"from": frm, "to": to, "players": ps, "objectives": objectives,
                              "structures": structures, "monsters": monsters}
    return out


def build_team(con, tid, name, baselines, home):
    rows = _team_rows(con, tid)
    gids = sorted({r["game_id"] for r in rows})
    marks = ",".join("?" * len(gids))
    games = {}
    for g in con.execute(f"SELECT game_id, started_at, patch, blue_team_id, red_team_id, blue_team, red_team, "
                         f"winner_team_id, duration_s, game_number FROM games WHERE game_id IN ({marks})", gids):
        us = "blue" if g["blue_team_id"] == tid else "red"
        games[g["game_id"]] = {"id": g["game_id"], "date": g["started_at"], "patch": g["patch"], "side": us,
                               "opponent": g["red_team"] if us == "blue" else g["blue_team"],
                               "won": g["winner_team_id"] == tid, "duration": g["duration_s"],
                               "number": g["game_number"]}
    players = defaultdict(list)
    for p in con.execute(f"SELECT fp.*, pa.player_name FROM fight_players fp JOIN participants pa ON "
                         f"pa.game_id = fp.game_id AND pa.player_id = fp.player_id WHERE fp.game_id IN ({marks})", gids):
        players[(p["game_id"], p["fight_id"])].append(p)
    ults = defaultdict(list)
    for u in con.execute(f"SELECT * FROM fight_ults WHERE game_id IN ({marks}) ORDER BY seq", gids):
        ults[(u["game_id"], u["fight_id"])].append(u)
    cooldowns, _ = teamfights.ult_checks(con)
    champ_ability = teamfights.champion_abilities(con)
    replays = {}
    by_game = defaultdict(list)
    for f in rows:
        by_game[f["game_id"]].append(f)
    for gid, fs in by_game.items():
        for fid, r in _replays(con, gid, fs, players, cooldowns, champ_ability, tid).items():
            replays[(gid, fid)] = r

    fights, c = [], Counter()
    by_numbers = {k: Counter() for k in ("ahead", "even", "behind")}
    by_position = {k: Counter() for k in ("us", "even", "them")}
    for f in rows:
        us, them = f["us"], _flip(f["us"])
        gm = games[f["game_id"]]
        edge, better = _edges(f, us)
        result = "won" if f["result"] == us else "trade" if f["result"] == "trade" else "lost"
        tf = f["kind"] == "teamfight"
        if tf:
            c["n"] += 1
            c["won"] += result == "won"
            c["lost"] += result == "lost"
            nd = f[f"{us}_present"] - f[f"{them}_present"]
            state = "ahead" if nd > 0 else "behind" if nd < 0 else "even"
            by_numbers[state]["n"] += 1
            by_numbers[state][result] += 1
            by_position[better]["n"] += 1
            by_position[better][result] += 1
            if f["first_ult_side"]:
                c["fu_n"] += 1
                c["fu"] += f["first_ult_side"] == us
            if result == "won":
                c["conv_n"] += 1
                c["conv"] += f["objective_side"] == us and f["objective"] is not None
        ps = []
        for p in players[(f["game_id"], f["fight_id"])]:
            ps.append({"id": p["player_id"], "name": p["player_name"], "champion": p["champion"], "role": p["role"],
                       "us": p["side"] == us, "present": bool(p["present"]), "presentBy": p["present_by"],
                       "died": bool(p["died"]), "diedAt": p["died_t"], "takedowns": p["takedowns"],
                       "ultUsed": bool(p["ult_used"]), "ultAt": p["ult_t"],
                       "ultUp": None if p["ult_up"] is None else bool(p["ult_up"]), "level": p["level"],
                       "networth": p["networth"],
                       "pos": {"x": round(p["x"]), "y": round(p["y"])} if p["x"] is not None else None})
        ps.sort(key=lambda p: (not p["us"], ["Top", "Jungle", "Mid", "Bot", "Support"].index(p["role"]) if p["role"] in ("Top", "Jungle", "Mid", "Bot", "Support") else 9))
        side_val = lambda col: {"us": f[f"{us}_{col}"], "them": f[f"{them}_{col}"]}
        fights.append({
            "id": f"{f['game_id']}:{f['fight_id']}", "gameId": f["game_id"], "kind": f["kind"],
            "t0": f["t0"], "t1": f["t1"], "firstKill": f["first_kill_t"], "pos": {"x": round(f["x"]), "y": round(f["y"])},
            "zone": f["zone"], "group": group_of(f["fighting_for"]), "result": result, "kills": side_val("kills"), "present": side_val("present"),
            "fightingFor": f["fighting_for"],
            "objective": ({"name": f["objective"], "t": f["objective_t"], "by": "us" if f["objective_side"] == us else "them"}
                          if f["objective"] else None),
            "firstUlt": None if not f["first_ult_side"] else ("us" if f["first_ult_side"] == us else "them"),
            "advantage": {
                "numbers": side_val("present"), "ultsUp": side_val("ults_up"), "controlWards": side_val("cw"),
                "lens": side_val("lens"), "networth": side_val("networth"),
                "visionScore": side_val("vision") if f["vision_t"] is not None else None, "visionAt": f["vision_t"],
                "goldGain": side_val("gold_gain"), "edge": edge, "better": better,
            },
            "summary": _summary(f, us, name, gm["opponent"], edge, better),
            "detail": {"players": ps, "replay": replays[(f["game_id"], f["fight_id"])], "ults": [{"player": u["player_id"], "champion": u["champion"], "us": u["side"] == us, "t": u["t"],
                      "casts": u["casts"], "kind": u["kind"], "reach": u["reach"],
                      "pos": {"x": round(u["x"]), "y": round(u["y"])} if u["x"] is not None else None}
                     for u in ults[(f["game_id"], f["fight_id"])]]},
        })
    own = home.get(tid)
    league = baselines.get((own, "all")) or baselines[("all", "all")]   # team-page glance: own league, every season
    years = sorted({y for (L, y) in baselines if y != "all"})
    rate_tbl = lambda d: {k: {"n": v["n"], "won": v["won"], "lost": v["lost"], "trade": v["trade"]} for k, v in d.items()}
    even = by_numbers["even"]
    stats = {
        "games": len(games),
        "teamfights": c["n"],
        "perGame": {"value": round(c["n"] / max(len(games), 1), 2), "league": round(league["per_game"], 2),
                    "provenance": DERIVED("A26")},
        "winRate": {**_rate(c["won"], c["n"], league["won"]), "provenance": DERIVED("A26")},
        "evenWinRate": {**_rate(even["won"], even["n"], league["even_won"]), "provenance": DERIVED("A26")},
        "firstUlt": {**_rate(c["fu"], c["fu_n"], league["first_ult"]), "provenance": DERIVED("A26", "A27")},
        "conversion": {**_rate(c["conv"], c["conv_n"], league["conversion"]), "provenance": DERIVED("A26")},
        "byNumbers": rate_tbl(by_numbers),
        "byPosition": rate_tbl(by_position),
        "leagueByGroup": league["by_group"],
        "leagueSplits": league["splits"],
    }
    # Average team to compare with: the team's own league by default, or every league; per season and all seasons.
    baseline = {"own": {y: _baseline_view(baselines[(own, y)]) for y in [*years, "all"] if (own, y) in baselines},
                "all": {y: _baseline_view(baselines[("all", y)]) for y in [*years, "all"] if ("all", y) in baselines}}
    return {"team": {"id": tid, "name": name}, "games": list(games.values()), "stats": stats, "baseline": baseline,
            "fights": fights,
            "caveats": CAVEATS,
            "provenance": {"fight": DERIVED("A26"), "ults": DERIVED("A27"), "advantage": DERIVED("A28", "A6"),
                           "objective": EVENT}}


def _swap(v):
    return {"us": "them", "them": "us"}.get(v, v)


def _to_blue(detail):
    """A red-side team's fight detail, rewritten from blue side's view, so each game is stored once for both teams
    (the web app flips it back for a red-side team: json-source.ts)."""
    for p in detail["players"]:
        p["us"] = not p["us"]
    for u in detail["ults"]:
        u["us"] = not u["us"]
    r = detail["replay"]
    for o in r["objectives"]:
        o["by"] = _swap(o["by"])
    for st in r["structures"]:
        st["owner"] = _swap(st["owner"])
    for m in r["monsters"]:
        m["by"] = _swap(m["by"])
    return detail


def build(con, teams=None):
    """-> {team_id: glance} for the team page. Writes data/teams/<id>/teamfights.json per team and one file per game,
    data/teamfights/<gameId>.json (fight details from blue side's view: "us" = blue), shared by both teams.
    teams = [(team_id, name)]; default every team with teamfights."""
    if not con.execute("SELECT name FROM sqlite_master WHERE name='fights'").fetchone():
        return {}
    if teams is None:
        teams = sorted({(r[0], r[1]) for r in con.execute(
            "SELECT blue_team_id, blue_team FROM games UNION SELECT red_team_id, red_team FROM games")})
    baselines, home = _baselines(con)
    shared = paths.WEB_DATA / "teamfights"
    if shared.exists():
        for old in shared.glob("*.json"):
            old.unlink()
    shared.mkdir(parents=True, exist_ok=True)
    written = set()
    out = {}
    for tid, name in teams:
        data = build_team(con, tid, name, baselines, home)
        if not data["fights"]:
            continue
        d = paths.WEB_DATA / "teams" / tid
        d.mkdir(parents=True, exist_ok=True)
        old = d / "teamfights"                      # per-team game files from before the shared layout
        if old.exists():
            for f in old.glob("*.json"):
                f.unlink()
            old.rmdir()
        side = {g["id"]: g["side"] for g in data["games"]}
        per_game = defaultdict(dict)
        for f in data["fights"]:
            detail = f.pop("detail")
            if f["gameId"] not in written:
                per_game[f["gameId"]][f["id"]] = _to_blue(detail) if side[f["gameId"]] == "red" else detail
        for gid, fights in per_game.items():
            (shared / f"{gid}.json").write_text(json.dumps({"gameId": gid, "perspective": "blue", "fights": fights},
                                                           separators=(",", ":")), encoding="utf-8")
            written.add(gid)
        (d / "teamfights.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        s_ = data["stats"]
        out[tid] = {"teamfights": s_["teamfights"], "games": s_["games"], "perGame": s_["perGame"],
                    "winRate": s_["winRate"], "evenWinRate": s_["evenWinRate"]}
    return out
