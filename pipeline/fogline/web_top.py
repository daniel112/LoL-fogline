"""Top lane Fog Reads for the web app (docs/top-analyzer.md): Lane matchup, Teleport use, Side-lane time.

For each top laner on an exported roster, writes web/public/data/teams/<team_id>/top-lane/<player_id>.json
(git-ignored): all of the player's pro games as a top laner (any team), split all / blue / red, against the league
(every top laner in usable games). Reads top_lane, top_tp, top_side (toplane.py). Shape: `TopLaneSummary` in
docs/top-analyzer.md ("Web export").

Provenance per number: event (GRID recorded it) or derived + assumption ids (A19 lane presence and forward position,
A20 Teleports, A21 side-lane time, A4 ganks). Reporting rules match the other Fog Reads: k/n with Wilson 95% intervals
and means with 95% intervals against the league; "notable" only when the league value is outside the interval and
n >= MIN_N.
"""
import json
import statistics
from collections import Counter, defaultdict

from . import db, paths
from .profile import MIN_N, tstats, web_assumptions
from .web_matchups import by_enemy
from .web_mid import _mean
from .web_mid_priority import habit
from .web_objectives import _r

EVENT = {"source": "event", "assumptions": ["A1", "A19"]}          # lane metrics need "who laned top" (A19) to pick rows
GANKS = {"source": "derived", "assumptions": ["A4", "A1"]}
FORWARD = {"source": "derived", "assumptions": ["A19", "A1"]}
TP = {"source": "derived", "assumptions": ["A20", "A1"]}
TP_OUTCOME = {"source": "event", "assumptions": ["A20"]}             # what followed is events, the Teleport is derived
SIDE = {"source": "derived", "assumptions": ["A21", "A9", "A1"]}
SIDE_CHECK = {"source": "event", "assumptions": ["A21"]}
DESTS = ("bot lane", "mid lane", "drake", "baron / grubs", "river", "own jungle", "enemy jungle")
OUTCOMES = ("takedown", "trade", "objective", "died", "nothing")
DRAKE_TP_WINDOW = 90          # a map Teleport "for" a drake lands in the 90 s before it's taken
TP_UNTIL = 1500               # Teleports are read up to 25:00 (A20)
MODEL = paths.OUT / "top_matchups.json"
HABITS = {   # top_matchups outcome -> (label, unit, [less, more] axis words, format)
    "gold_diff_10": ("Gold at 10:00", "gold vs his lane opponent", ["ends up further behind in gold", "gets further ahead in gold"], "int"),
    "cs_diff_cp": ("CS at ~6:30", "CS vs his lane opponent", ["ends up further behind in CS", "gets further ahead in CS"], "number"),
    "forward_share": ("Forward in lane", "points of laning time forward", ["plays further back", "plays further forward"], "pct"),
    "tp_away": ("Map Teleports", "Teleports onto the map a game", ["Teleports onto the map less", "Teleports onto the map more"], "number"),
}
EVEN = {"gold_diff_10", "cs_diff_cp"}


def _load(con):
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None

    def rows(table):
        cols = [d[1] for d in con.execute(f"PRAGMA table_info({table})")]
        return [dict(zip(cols, r)) for r in con.execute(f"SELECT * FROM {table}") if r[0] in usable]
    lane, tps, side = rows("top_lane"), rows("top_tp"), rows("top_side")
    meta = {g: (d, dur, b, bn, rn) for g, d, dur, b, bn, rn in con.execute(
        "SELECT game_id, substr(started_at,1,10), duration_s, blue_team_id, blue_team, red_team FROM games")}
    drakes = defaultdict(list)    # game -> [(take time, taking team)] for drakes taken before 25:00 (events)
    for g, t, team in con.execute("SELECT game_id, t, team_id FROM objectives WHERE kind='monster' AND target LIKE '%Drake' AND t <= ?", (TP_UNTIL,)):
        drakes[g].append((t, team))
    con.row_factory = old
    return lane, tps, side, meta, drakes


def _rate(rows, league, pred, among=lambda r: True, base=None):
    sub, lsub = [r for r in rows if among(r)], [r for r in league if among(r)]
    return _r(sum(1 for r in sub if pred(r)), len(sub), sum(1 for r in lsub if pred(r)), len(lsub), base)


def _vals(rows, f):
    return [v for v in (f(r) for r in rows) if v is not None]


def _shares(rows, league, key, labels):
    out = []
    for lab in labels:
        out.append({"label": lab, **_rate(rows, league, lambda r, lab=lab: key(r) == lab)})
    return out


def _lane(rows, league):
    """Lane matchup block for one scope. rows/league: top_lane rows with laned=1."""
    m = lambda f: _mean(_vals(rows, f), _vals(league, f))
    cp = lambda r: r["cp_t"] is not None
    return {
        "games": len(rows),
        "at": [{"minute": mm, "goldDiff": m(lambda r, mm=mm: r[f"gold_diff_{mm}"]),
                "levelDiff": m(lambda r, mm=mm: r[f"lvl_diff_{mm}"]), "provenance": EVENT} for mm in (3, 6, 10)],
        "checkpoint": {
            "coverage": _rate(rows, league, cp),
            "time": tstats(_vals(rows, lambda r: r["cp_t"])),
            "csDiff": m(lambda r: r["cp_cs"] - r["cp_opp_cs"] if cp(r) else None),
            "xpDiff": m(lambda r: r["cp_xp_diff"] if cp(r) else None),
            "damageDiff": m(lambda r: r["cp_dmg"] - r["cp_opp_dmg"] if cp(r) and r["cp_dmg"] is not None and r["cp_opp_dmg"] is not None else None),
            "provenance": EVENT,
        },
        "fights": {
            "soloKills": m(lambda r: r["solo_kills"]), "soloDeaths": m(lambda r: r["solo_deaths"]),
            "kills": m(lambda r: r["kills"]), "deaths": m(lambda r: r["deaths"]),
            "deathsJungler": m(lambda r: r["deaths_jungler"]),
            "diesFirst": _rate(rows, league, lambda r: r["first_lane_death"] == "him",
                               lambda r: r["first_lane_death"] is not None, base=(1, 2)),
            "provenance": EVENT,
        },
        "ganks": {"enemy": m(lambda r: r["enemy_jg_ganks"]), "enemyWithKill": m(lambda r: r["enemy_jg_gank_kills"]),
                  "own": m(lambda r: r["own_jg_ganks"]), "provenance": GANKS},
        "structures": {
            "plates": m(lambda r: r["plates"]), "oppPlates": m(lambda r: r["opp_plates"]),
            "towerLostFirst": _rate(rows, league, lambda r: r["first_tower"] == "them",
                                    lambda r: r["first_tower"] is not None, base=(1, 2)),
            "provenance": EVENT,
        },
        "forward": {"share": m(lambda r: r["forward_share"]), "oppShare": m(lambda r: r["opp_forward_share"]),
                    "provenance": FORWARD},
    }


def _drake_tps(games, tps, drakes):
    """Per drake taken before 25:00 in these games: (his map Teleport landed in the 90 s before it, his team took it).
    Plus, per map Teleport: whether it landed in the 90 s before a drake take."""
    away = defaultdict(list)
    for t in tps:
        if t["dest"] != "top lane":
            away[(t["game_id"], t["player_id"])].append(t["t1"])
    per_drake, per_tp = [], []
    for r in games:
        key = (r["game_id"], r["player_id"])
        takes = drakes.get(r["game_id"], [])
        for t, team in takes:
            per_drake.append((any(t - DRAKE_TP_WINDOW <= x <= t for x in away[key]), team == r["team_id"]))
        for x in away[key]:
            per_tp.append(any(t - DRAKE_TP_WINDOW <= x <= t for t, _ in takes))
    return per_drake, per_tp


def _teleport(games, league_games, tps, league_tps, drakes):
    """games: top_lane rows (any lane state) in scope; tps: their top_tp rows."""
    dk, dtp = _drake_tps(games, tps, drakes)
    ldk, ldtp = _drake_tps(league_games, league_tps, drakes)
    cnt = lambda xs, f=lambda x: x: sum(1 for x in xs if f(x))
    count = Counter((r["game_id"], r["player_id"]) for r in tps)
    lcount = Counter((r["game_id"], r["player_id"]) for r in league_tps)
    per = lambda gs, c: [c[(r["game_id"], r["player_id"])] for r in gs]
    by_key = defaultdict(list)
    for t in tps:
        by_key[(t["game_id"], t["player_id"])].append(t)
    lby = defaultdict(list)
    for t in league_tps:
        lby[(t["game_id"], t["player_id"])].append(t)
    firsts = [min(x["t1"] for x in by_key[(r["game_id"], r["player_id"])]) for r in games if by_key[(r["game_id"], r["player_id"])]]
    lfirsts = [min(x["t1"] for x in lby[(r["game_id"], r["player_id"])]) for r in league_games if lby[(r["game_id"], r["player_id"])]]
    away, laway = [t for t in tps if t["dest"] != "top lane"], [t for t in league_tps if t["dest"] != "top lane"]
    paid = lambda t: t["outcome"] in ("takedown", "trade", "objective")
    pre14 = lambda gs, ts: [sum(1 for t in ts.get((r["game_id"], r["player_id"]), []) if t["t1"] <= 840) for r in gs]
    return {
        "games": len(games),
        "perGame": _mean(per(games, count), per(league_games, lcount)),
        "before14PerGame": _mean(pre14(games, by_key), pre14(league_games, lby)),
        "awayPerGame": _mean([sum(1 for t in by_key[(r["game_id"], r["player_id"])] if t["dest"] != "top lane") for r in games],
                             [sum(1 for t in lby[(r["game_id"], r["player_id"])] if t["dest"] != "top lane") for r in league_games]),
        "first": {**tstats(firsts), "leagueMedian": tstats(lfirsts).get("median")},
        "fromBase": _rate(tps, league_tps, lambda t: t["from_base"]),
        "away": _rate(tps, league_tps, lambda t: t["dest"] != "top lane"),
        "destinations": _shares(away, laway, lambda t: t["dest"], DESTS),
        "outcomes": _shares(away, laway, lambda t: t["outcome"], OUTCOMES),
        "paidOff": _rate(away, laway, paid),
        # Worth it by where he lands: his rate at each destination vs every top laner's Teleports to the same place.
        "paidOffBy": [{"label": lab, **_rate(away, laway, paid, among=lambda t, lab=lab: t["dest"] == lab)} for lab in DESTS],
        "died": _rate(away, laway, lambda t: t["died"]),
        # Drakes taken before 25:00 (events) vs his map Teleports (A20): how often he Teleports in for one, how many of
        # his map Teleports are for a drake, and whether his team takes the drake when he does.
        "drakes": {
            "window": DRAKE_TP_WINDOW,
            "withTp": _r(cnt(dk, lambda x: x[0]), len(dk), cnt(ldk, lambda x: x[0]), len(ldk)),
            "tpsForDrake": _r(cnt(dtp), len(dtp), cnt(ldtp), len(ldtp)),
            "takenWithTp": _r(cnt(dk, lambda x: x[0] and x[1]), cnt(dk, lambda x: x[0]), cnt(ldk, lambda x: x[0] and x[1]), cnt(ldk, lambda x: x[0])),
            "takenWithoutTp": _r(cnt(dk, lambda x: not x[0] and x[1]), cnt(dk, lambda x: not x[0]), cnt(ldk, lambda x: not x[0] and x[1]), cnt(ldk, lambda x: not x[0])),
        },
        "provenance": TP, "outcomeProvenance": TP_OUTCOME,
    }


def _side(rows, league):
    m = lambda k: _mean(_vals(rows, lambda r: r[k]), _vals(league, lambda r: r[k]))
    return {"games": len(rows), "sideLane": m("side_lane_share"), "alone": m("alone_share"), "grouped": m("grouped_share"),
            "enemyHalf": m("enemy_half_share"), "top": m("top_share"), "bot": m("bot_share"),
            "structuresNear": m("structures_near"), "provenance": SIDE, "checkProvenance": SIDE_CHECK}


def _matchups(rows, league):
    """Which enemy top laners give him a hard lane? (web_matchups.by_enemy): gold at 10:00, CS at ~6:30, solo kills
    minus solo deaths before 14:00."""
    metrics = [("goldDiff10", "mean", lambda r: r["gold_diff_10"]),
               ("csDiffCheckpoint", "mean", lambda r: r["cp_cs"] - r["cp_opp_cs"] if r["cp_cs"] is not None and r["cp_opp_cs"] is not None else None),
               ("soloBalance", "mean", lambda r: (r["solo_kills"] or 0) - (r["solo_deaths"] or 0))]
    return {**by_enemy(rows, league, lambda r: r["player_id"], lambda r: r["champion"], lambda r: r["opp_champion"], metrics),
            "provenance": EVENT}


def _pct(r):
    return round(100 * r["k"] / r["n"]) if r["n"] else 0


def _glances(scope):
    lane, tp, side = scope["lane"], scope["teleport"], scope["side"]
    out = {}
    g10 = next(a for a in lane["at"] if a["minute"] == 10)["goldDiff"]
    if g10["value"] is not None:
        head = f"{g10['value']:+.0f} gold vs his lane opponent at 10:00"
        if g10["notable"]:
            head += ", clearly " + ("ahead" if g10["direction"] == "higher" else "behind") + " of an even lane"
        f, gk = lane["fights"], lane["ganks"]
        detail = (f"Before 14:00: {f['soloKills']['value']:.2f} solo kills and {f['soloDeaths']['value']:.2f} solo deaths a game; "
                  f"{f['deathsJungler']['value']:.2f} deaths with the enemy jungler involved (league "
                  f"{f['deathsJungler']['league']:.2f}).") if f["soloKills"]["value"] is not None else None
        counter = None
        if gk["enemy"]["notable"] and gk["enemy"]["direction"] == "higher" or (f["deathsJungler"]["notable"] and f["deathsJungler"]["direction"] == "higher"):
            counter = "Enemy junglers find him often before 14:00: a top-side gank plan is backed by his history."
        elif g10["notable"] and g10["direction"] == "higher":
            counter = "He wins his lane on his own: send help top early or give him a lane he can't bully."
        elif g10["notable"]:
            counter = "He tends to fall behind in lane: pressure top early."
        out["top-lane"] = {"headline": head, "detail": detail, "counter": counter, "provenance": EVENT}
    if tp["games"]:
        pg = tp["perGame"]
        head = f"Teleports {pg['value']:.1f} times a game before 25:00 (league {pg['league']:.1f})"
        dest = sorted(tp["destinations"], key=lambda d: -d["k"])
        lead = dest[0] if dest and dest[0]["k"] else None
        detail = f"{_pct(tp['away'])}% land away from top lane"
        if lead:
            detail += f", most often {lead['label']} ({_pct(lead)}% of those)"
        po = tp["paidOff"]
        if po["n"]:
            detail += f"; {_pct(po)}% of the away ones end in a takedown or objective within 30 s (league {round(100 * (po['league'] or 0))}%)."
        ap, dr = tp["awayPerGame"], tp["drakes"]["withTp"]
        counter = None
        if dr["notable"] and dr["direction"] == "higher":
            counter = (f"He Teleports in for {_pct(dr)}% of drakes (league {round(100 * (dr['league'] or 0))}%): before a drake, "
                       "check whether his Teleport is up, and fight it when it isn't.")
        elif ap["notable"] and ap["direction"] == "higher":
            counter = ("He Teleports onto the map more than most top laners: track his Teleport and expect a fifth player "
                       "in fights away from top lane while it's up.")
        elif ap["notable"]:
            counter = "He rarely Teleports onto the map: fights away from top lane usually happen without him."
        out["top-tp"] = {"headline": head, "detail": detail, "counter": counter, "provenance": TP}
    if side["games"]:
        a = side["alone"]
        head = f"Alone in a side lane {round(100 * a['value'])}% of 14:00–25:00 (league {round(100 * a['league'])}%)"
        g = side["grouped"]
        detail = f"Grouped with two or more teammates {round(100 * g['value'])}% of the time (league {round(100 * g['league'])}%)."
        counter = None
        # docs/top-analyzer.md pattern 3: league-wide, being alone in a side lane doesn't go with more towers near him.
        if a["notable"] and a["direction"] == "higher":
            counter = ("He's often alone in a side lane, but league-wide that doesn't go with more towers lost near him: "
                       "match him with one player and contest objectives with the other four.")
        elif g["notable"] and g["direction"] == "higher":
            counter = ("He groups with his team more than most top laners: expect five around objectives, and push a side "
                       "lane to draw him or his team away.")
        elif a["notable"]:
            counter = "He rarely splits alone: his side lane is often open for your own side-laner."
        out["top-side"] = {"headline": head, "detail": detail, "counter": counter, "provenance": SIDE}
    return out


READS = {
    "top-lane": ("top-lane-matchup", "Lane matchup",
                 "Gold, levels and CS vs his lane opponent, solo kills and deaths, how often junglers come top, plates and the first tower."),
    "top-tp": ("top-teleport", "Teleport use",
               "How often he Teleports, back to lane or onto the map, where it lands, and whether it's worth it."),
    "top-side": ("top-side-lane", "Side-lane time (14:00–25:00)",
                 "After laning: alone in a side lane, grouped with the team, or in the enemy half."),
}


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered top laners. Returns {player_id: [pattern reads]}."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='top_lane'").fetchone():
        print("top lane: no top_lane table, skipped (run `fogline top`)")
        return {}
    lane, tps, side, meta, drakes = _load(con)
    laned = [r for r in lane if r["laned"]]
    model = json.loads(MODEL.read_text()) if MODEL.exists() else None
    if not model:
        print("top lane: no generated/top_matchups.json, habits skipped (run `fogline top-matchups`)")
    reads = {}
    for team_id, team_name, pid, handle in rosters:
        mine = [r for r in lane if r["player_id"] == pid]
        if not mine:
            continue
        my_tps = [t for t in tps if t["player_id"] == pid]
        my_side = [r for r in side if r["player_id"] == pid]
        scopes = {}
        for scope in ("all", "blue", "red"):
            pick = (lambda r: True) if scope == "all" else (lambda r, s=scope: r["side"] == s)
            scopes[scope] = {
                "lane": _lane([r for r in mine if r["laned"] and pick(r)], [r for r in laned if pick(r)]),
                "teleport": _teleport([r for r in mine if pick(r)], [r for r in lane if pick(r)],
                                      [t for t in my_tps if pick(t)], [t for t in tps if pick(t)], drakes),
                "side": _side([r for r in my_side if pick(r)], [r for r in side if pick(r)]),
            }
        tp_by = defaultdict(list)
        for t in my_tps:
            tp_by[t["game_id"]].append(t)
        sd = {r["game_id"]: r for r in my_side}
        games = []
        for r in sorted(mine, key=lambda r: meta.get(r["game_id"], ("",))[0], reverse=True):
            gid, tid = r["game_id"], r["team_id"]
            date, dur, b, bn, rn = meta.get(gid, ("", 0, None, "", ""))
            s = sd.get(gid)
            games.append({
                "id": gid, "date": date, "opponent": ((rn if tid == b else bn) or "").strip(), "side": r["side"],
                "result": "win" if r["won"] else "loss", "champion": r["champion"], "oppChampion": r["opp_champion"],
                "durationSec": dur or 0, "laned": bool(r["laned"]),
                "goldDiff3": r["gold_diff_3"], "goldDiff6": r["gold_diff_6"], "goldDiff10": r["gold_diff_10"],
                "checkpoint": None if r["cp_t"] is None else {"t": r["cp_t"], "cs": r["cp_cs"], "oppCs": r["cp_opp_cs"]},
                "soloKills": r["solo_kills"], "soloDeaths": r["solo_deaths"], "deaths": r["deaths"],
                "deathsJungler": r["deaths_jungler"], "enemyJgGanks": r["enemy_jg_ganks"],
                "plates": r["plates"], "oppPlates": r["opp_plates"], "firstTower": r["first_tower"],
                "teleports": [{"t": t["t1"], "x": round(t["x1"]), "y": round(t["y1"]), "fromX": round(t["x0"]), "fromY": round(t["y0"]),
                               "fromBase": bool(t["from_base"]), "dest": t["dest"], "outcome": t["outcome"]}
                              for t in sorted(tp_by[gid], key=lambda t: t["t1"])],
                "sideLane": None if not s else {"sideLane": s["side_lane_share"], "alone": s["alone_share"],
                                                "grouped": s["grouped_share"], "enemyHalf": s["enemy_half_share"]},
            })
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data as a top laner (any team). Lane numbers only use games "
                         "where both top laners laned top (lane swaps left out). League = every top laner in the data.",
            "scopes": scopes,
            "matchups": _matchups([r for r in mine if r["laned"]], laned),
            "habits": [h for h in ((lambda hb, o: {**hb, "baseline": "even"} if hb and o in EVEN else hb)(
                           habit(model, o, spec, pid, handle, Counter(r["champion"] for r in mine if r["laned"]).most_common()), o)
                           for o, spec in HABITS.items()) if h] if model else [],
            "games": games,
            "notMeasured": ["Wave state (push, freeze, slow push): GRID has no minion data.",
                            "Summoner spells: not in the GRID feed, so Teleports are read from movement (A20)."],
            "assumptions": web_assumptions(("A1", "A4", "A9", "A19", "A20", "A21")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "top-lane"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        gl = _glances(scopes["all"])
        reads[pid] = [{"id": rid, "kind": READS[rid][0], "title": READS[rid][1], "summary": READS[rid][2], "glance": g}
                      for rid, g in gl.items()]
    return reads
