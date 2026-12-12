"""Jungle objective setup for the web app (jungle Fog Read: "Objective setup").

For each jungler on an exported roster, writes web/public/data/teams/<team_id>/objective-setup/<player_id>.json
(git-ignored) in the shape of web/src/data/types.ts `ObjectiveSetupSummary`. Reads jg_objectives (jungle_objectives.py).

Events: spawn times, who took the objective, who landed the last hit. Derived (A14, A6, A9): arrival times, "in position
at spawn", players near the pit at spawn, Control Wards placed near it. Reporting rules match the other Fog Reads: k/n
with Wilson 95% intervals and means with 95% intervals against the league (every jungler in usable games); "notable"
only when the league value is outside the interval and n >= MIN_N.
"""
import json
from collections import defaultdict

from . import db, paths
from .profile import MIN_N, rate, tstats, web_assumptions
from .web_mid import _mean

KINDS = ["scuttle", "drake", "grubs", "herald", "drake_late", "baron", "atakhan"]
EARLY = ("drake", "grubs", "herald")          # the headline numbers ("early objectives")
LATE = ("drake_late", "baron", "atakhan")     # 20:00 on: their own headline block and table rows
LABEL = {"scuttle": "Scuttle crabs", "drake": "Drakes", "grubs": "Void grubs", "herald": "Rift Herald",
         "drake_late": "Drakes after 20:00", "baron": "Baron", "atakhan": "Atakhan (2025 games only)"}
WON, LOST = ("us", "only us"), ("them", "only them")
EVENT = {"source": "event", "assumptions": ["A1"]}
DERIVED = {"source": "derived", "assumptions": ["A14", "A9", "A1"]}
WARDS = {"source": "derived", "assumptions": ["A14", "A6", "A1"]}
POSITION_DIR = "players"


def _r(k, n, lk, ln, base=None):
    r = rate(k, n, base or (lk, ln))
    return {"k": k, "n": n, "ci": r["ci"], "reportable": r["reportable"], "notable": r.get("notable", False),
            "direction": r.get("direction"), "league": round(lk / ln, 3) if ln else None}


def _count(rows, pred, among=lambda r: True):
    sub = [r for r in rows if among(r)]
    return sum(1 for r in sub if pred(r)), len(sub)


def _block(rows, league):
    """Every headline number for a set of jungler-objective rows, against the league's rows."""
    def cmp(pred, among=lambda r: True, base=None):
        k, n = _count(rows, pred, among)
        lk, ln = _count(league, pred, among)
        return _r(k, n, lk, ln, base)
    raced = lambda r: r["first"] in WON + LOST
    arr = lambda rs: [r["my_arrival"] - r["spawn_t"] for r in rs if r["my_arrival"] is not None]
    taken_any = lambda r: r["taken_by"] != "none"
    return {
        "spawns": len(rows),
        "inPosition": cmp(lambda r: r["in_position"]),
        "arrival": {**tstats(arr(rows)), "leagueMedian": tstats(arr(league)).get("median")},
        "racesWon": cmp(lambda r: r["first"] in WON, raced, base=(1, 2)),
        "taken": cmp(lambda r: r["taken_by"] == "us", taken_any),
        "takenWhenFirst": cmp(lambda r: r["taken_by"] == "us", lambda r: r["first"] in WON and taken_any(r)),
        "takenWhenSecond": cmp(lambda r: r["taken_by"] == "us", lambda r: r["first"] in LOST and taken_any(r)),
        "lastHit": cmp(lambda r: r["last_hit"], lambda r: r["taken_by"] == "us"),
        "contested": cmp(lambda r: r["opp_jg_at_kill"], lambda r: r["taken_by"] == "us"),
        "teamNear": _mean([r["team_near"] for r in rows], [r["team_near"] for r in league]),
        "oppNear": _mean([r["opp_near"] for r in rows], [r["opp_near"] for r in league]),
        "wardsMine": _mean([r["cw_mine"] for r in rows], [r["cw_mine"] for r in league]),
        "wardsTeam": _mean([r["cw_team"] for r in rows], [r["cw_team"] for r in league]),
    }


CONTEST_KINDS = ("drake", "grubs", "herald", "drake_late", "baron", "atakhan")
CONTEST = {"source": "derived", "assumptions": ["A25", "A14", "A1"]}


def _per_game(rows, f):
    """One value per (jungler, game): the mean of f over that game's objectives. Objectives in one game aren't
    independent (same teams, same lead), so intervals are over games, not objectives."""
    by = defaultdict(list)
    for r in rows:
        v = f(r)
        if v is not None:
            by[(r["player_id"], r["game_id"])].append(v)
    return [sum(v) / len(v) for v in by.values()]


def _contest(rows, league):
    """"Contest or trade?" (A25). Built only on the objective habits that repeat across a jungler's games (split-half
    check, docs/jungle-analyzer.md): how many more players his team has near the pit when the objective dies, and his
    team's Control Wards near it. Races, "at the pit by spawn" and who took it don't repeat once wins and losses are
    separated, and Smite fights (both junglers there) are luck in this data, so none of those decide it.
    The numbers edge goes with winning, so it's compared within wins and within losses (vs the league's wins / losses):
    a strong team that only groups when ahead doesn't count as one that always brings numbers."""
    rs = [r for r in rows if r["objective"] in CONTEST_KINDS and r["team_near_kill"] is not None]
    ls = [r for r in league if r["objective"] in CONTEST_KINDS and r["team_near_kill"] is not None]
    edge = lambda r: r["team_near_kill"] - r["opp_near_kill"]
    out = {"objectives": len(rs), "games": len({r["game_id"] for r in rs})}
    out["edge"] = _mean(_per_game(rs, edge), _per_game(ls, edge))
    for key, won in (("edgeWins", True), ("edgeLosses", False)):
        out[key] = _mean(_per_game([r for r in rs if r["won"] == won], edge), _per_game([r for r in ls if r["won"] == won], edge))
    out["outnumbered"] = _r(*_count(rs, lambda r: edge(r) < 0), *_count(ls, lambda r: edge(r) < 0))
    cw_rs = [r for r in rows if r["objective"] in CONTEST_KINDS]
    cw_ls = [r for r in league if r["objective"] in CONTEST_KINDS]
    out["wards"] = _mean(_per_game(cw_rs, lambda r: r["cw_team"]), _per_game(cw_ls, lambda r: r["cw_team"]))
    # How decisive numbers are, league-wide: when both teams had someone near the pit, share of takes won with more /
    # even / fewer players there.
    def bucket(pred):
        k, n = _count(ls, lambda r: r["taken_by"] == "us", lambda r: r["taken_by"] != "none" and r["team_near_kill"] > 0
                      and r["opp_near_kill"] > 0 and pred(edge(r)))
        return {"k": k, "n": n}
    out["leagueTakeBy"] = {"more": bucket(lambda e: e > 0), "even": bucket(lambda e: e == 0), "fewer": bucket(lambda e: e < 0)}
    # ...and at even numbers, with more Control Wards near the pit than the other team.
    k, n = _count(ls, lambda r: r["taken_by"] == "us", lambda r: r["taken_by"] != "none" and r["team_near_kill"] > 0
                  and r["opp_near_kill"] > 0 and edge(r) == 0 and r["cw_team"] > r["cw_opp"])
    out["leagueTakeBy"]["evenMoreWards"] = {"k": k, "n": n}
    # Verdict: numbers first (they decide most objective fights), then Control Wards as a lean when numbers are normal.
    w, l, cw = out["edgeWins"], out["edgeLosses"], out["wards"]
    up = lambda x: x["notable"] and x["direction"] == "higher"
    down = lambda x: x["notable"] and x["direction"] == "lower"
    if (up(w) or up(l)) and not (down(w) or down(l)):
        out["verdict"], out["basis"] = "trade", "numbers"
    elif (down(w) or down(l)) and not (up(w) or up(l)):
        out["verdict"], out["basis"] = "contest", "numbers"
    elif up(cw):
        out["verdict"], out["basis"] = "lean trade", "wards"
    elif down(cw):
        out["verdict"], out["basis"] = "lean contest", "wards"
    else:
        out["verdict"], out["basis"] = "neutral", None
    out["provenance"] = CONTEST
    return out


def _scope(rows, league):
    # Headline numbers cover drakes before 20:00, grubs and Herald. Scuttle has its own row: junglers usually go to
    # different scuttles (no race), and nearly half are at their scuttle when it spawns, which would swamp the rest.
    # Late objectives (drakes from 20:00, Baron, Atakhan) get their own block: the whole team groups for them, so they
    # say more about the team's setup than the early ones do.
    of = lambda rs, kinds: [r for r in rs if r["objective"] in kinds]
    out = {"games": len({r["game_id"] for r in rows}), **_block(of(rows, EARLY), of(league, EARLY)),
           "late": _block(of(rows, LATE), of(league, LATE)), "byObjective": [], "contest": _contest(rows, league)}
    for kind in KINDS:
        rs, ls = [r for r in rows if r["objective"] == kind], [r for r in league if r["objective"] == kind]
        out["byObjective"].append({"objective": kind, "label": LABEL[kind], "phase": "late" if kind in LATE else "early",
                                   **_block(rs, ls)})
    # Which first scuttle he goes to: top / bot among games he reached one, vs the league.
    sc, lsc = [r for r in rows if r["objective"] == "scuttle" and r["half"]], [r for r in league if r["objective"] == "scuttle" and r["half"]]
    out["scuttleSide"] = [{"label": f"{h.capitalize()} scuttle", **_r(sum(r["half"] == h for r in sc), len(sc),
                                                                       sum(r["half"] == h for r in lsc), len(lsc))}
                          for h in ("top", "bot")]
    out["provenance"] = {"spawn": EVENT, "taken": EVENT, "arrival": DERIVED, "wards": WARDS}
    return out


def _load(con):
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None
    cols = [d[1] for d in con.execute("PRAGMA table_info(jg_objectives)")]
    rows = [dict(zip(cols, r)) for r in con.execute("SELECT * FROM jg_objectives ORDER BY spawn_t")]
    rows = [r for r in rows if r["game_id"] in usable]
    meta = {g: (d, dur, b, bn, rn, w) for g, d, dur, b, bn, rn, w in con.execute(
        "SELECT game_id, substr(started_at,1,10), duration_s, blue_team_id, blue_team, red_team, winner_team_id FROM games")}
    champ = {(g, p): c for g, p, c in con.execute("SELECT game_id, player_id, champion FROM participants")}
    con.row_factory = old
    for r in rows:
        r["won"] = meta.get(r["game_id"], (None,) * 6)[5] == r["team_id"]
    return rows, meta, champ


def _mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def _glance(a):
    """At a glance (roster card): the Contest or trade read (A25), the only objective read built on habits that repeat
    game to game. "At the pit by spawn", races and takes don't repeat once wins and losses are separated, so they
    no longer lead here (docs/jungle-analyzer.md)."""
    c = a.get("contest")
    if not c or not c["objectives"]:
        return None
    w, l, cw = c["edgeWins"], c["edgeLosses"], c["wards"]
    f = lambda v: "—" if v is None else f"{v:+.2f}"
    numbers = (f"When an objective dies, his team has {f(w['value'])} players more than the enemy near it in wins "
               f"(league {f(w['league'])}) and {f(l['value'])} in losses (league {f(l['league'])}).")
    wards = (f"His team's Control Wards near the pit: {cw['value']:.2f} per objective (league {cw['league']:.2f})."
             if cw["value"] is not None and cw["league"] is not None else "")
    v = c["verdict"]
    head = {"trade": "Brings more players to objectives than most teams, win or lose",
            "contest": "Often arrives at objectives short-handed",
            "lean contest": "Usual numbers at objectives, but light vision there",
            "lean trade": "Usual numbers at objectives, but heavy vision there",
            "neutral": "No objective habit to play around"}[v]
    counter = {"trade": "Don't contest even fights at their objectives: trade across the map.",
               "contest": "Contest their objectives: group first, then fight at the pit.",
               "lean contest": "Set up early and deny vision, then contest.",
               "lean trade": "Sweep before contesting, or trade across the map.",
               "neutral": None}[v]
    return {"headline": head, "detail": " ".join(x for x in (numbers, wards) if x), "counter": counter, "provenance": CONTEST}


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered junglers. Returns {player_id: glance}."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jg_objectives'").fetchone():
        print("objective setup: no jg_objectives table, skipped (run `fogline jungle-objectives`)")
        return {}
    rows_all, meta, champ = _load(con)
    glances = {}
    for team_id, team_name, pid, handle in rosters:
        mine = [r for r in rows_all if r["player_id"] == pid]
        if not mine:
            continue
        scopes = {}
        for scope in ("all", "blue", "red"):
            rs = mine if scope == "all" else [r for r in mine if r["side"] == scope]
            ls = rows_all if scope == "all" else [r for r in rows_all if r["side"] == scope]
            scopes[scope] = _scope(rs, ls)
        by_game = defaultdict(list)
        for r in mine:
            by_game[r["game_id"]].append(r)
        games = []
        for gid, rs in by_game.items():
            date, dur, b, bn, rn, winner = meta.get(gid, ("", 0, None, "", "", None))
            tid = rs[0]["team_id"]
            games.append({
                "id": gid, "date": date, "opponent": ((rn if tid == b else bn) or "").strip(), "side": rs[0]["side"],
                "result": "win" if winner == tid else "loss", "champion": champ.get((gid, pid)), "durationSec": dur or 0,
                "objectives": [{
                    "objective": r["objective"], "nth": r["nth"], "spawnT": r["spawn_t"], "myArrival": r["my_arrival"],
                    "oppArrival": r["opp_arrival"], "first": r["first"], "inPosition": bool(r["in_position"]),
                    "teamNear": r["team_near"], "oppNear": r["opp_near"], "takenBy": r["taken_by"], "killT": r["kill_t"],
                    "lastHit": bool(r["last_hit"]), "oppJunglerAtKill": None if r["opp_jg_at_kill"] is None else bool(r["opp_jg_at_kill"]),
                    "wardsMine": r["cw_mine"], "wardsTeam": r["cw_team"], "wardsOpp": r["cw_opp"],
                    **({"half": r["half"], "oppHalf": r["opp_half"]} if r["objective"] in ("scuttle", "atakhan") else {}),
                    "positions": [{"role": q["r"].lower(), "ally": q["us"], "me": q["p"] == pid, "x": q["x"], "y": q["y"]}
                                  for q in json.loads(r["positions"] or "[]")],
                } for r in rs],
            })
        games.sort(key=lambda g: g["date"], reverse=True)
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data where he played jungle (any team). Early objectives "
                         "= every drake spawning before 20:00, the first void grubs and the Rift Herald; the first scuttle "
                         "crabs are shown on their own. Late objectives = drakes spawning from 20:00 (Elder left out), "
                         "every Baron spawn and Atakhan (2025 games only: Atakhan was removed in 2026).",
            "scopes": scopes, "games": games,
            "assumptions": web_assumptions(("A1", "A6", "A9", "A14", "A25")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "objective-setup"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        g = _glance(scopes["all"])
        if g:
            glances[pid] = g
    return glances
