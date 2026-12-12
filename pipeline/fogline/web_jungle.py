"""Jungler first-clear summaries for the web app (Fog Read: "First clear route").

For each jungler on an exported roster, writes web/public/data/teams/<team_id>/jungle-first-clear/<player_id>.json
(git-ignored) in the shape of web/src/data/types.ts `JungleFirstClear`, from the jungle analyzer's tables
(`fogline jungle`: jg_game, jg_camp_visits, jg_ganks). Method: docs/jungle-analyzer.md. Camp clears, first clear
and ganks are derived (A2, A3, A4; recalls A5); scuttle kills, objectives, results and gold are events.

Rules match the profiles: only games with dense enough jungler positions (path_confidence high/medium) and that
passed the integrity checks; k/n with 95% intervals; the league (every jungler in those games) as baseline;
"clearly" only when the interval excludes it and n >= MIN_N. Opening types are exclusive, checked in order:
invade (>= 1 enemy camp) > early gank (gank before the clear was done) > full clear (>= 5 camps) > partial clear.
"""
import json
import statistics
from collections import Counter, defaultdict

from . import db, geo, paths
from .profile import ASSUMPTIONS, web_assumptions, MIN_N, PATH_OK, rate, wilson

PATHING_DIR = paths.WEB_DATA / "players"
CAMP_ID = {"Blue Buff": "blue-buff", "Gromp": "gromp", "Wolves": "wolves", "Raptors": "raptors", "Red Buff": "red-buff",
           "Krugs": "krugs", "Top Scuttle": "scuttle-top", "Bot Scuttle": "scuttle-bot"}
CAMP_LABEL = {v: k.replace(" Buff", " buff").replace(" Scuttle", " scuttle") for k, v in CAMP_ID.items()}
CAMP_LABEL.update({"scuttle-top": "Top scuttle", "scuttle-bot": "Bot scuttle"})
OPENINGS = ["full-clear", "level-3-gank", "invade", "other"]
DER = lambda *a: {"source": "derived", "assumptions": list(a)}
EVENT = {"source": "event", "assumptions": []}


def mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def opening(r):
    route = r["first_clear"] or ""
    if (r["enemy_camps_first_clear"] or 0) >= 1:
        return "invade"
    if "GANK" in route:
        return "level-3-gank"
    if (r["camps_first_clear"] or 0) >= 5:
        return "full-clear"
    return "other"


def clear_items(route):
    """Every item of the stored first clear: camps, [back m:ss] markers and the closing GANK, if any. The clear
    runs until his first gank, his second rotation or 5:30 (jungle.first_clear); backs don't end it."""
    return [i.strip() for i in (route or "").split(" > ") if i.strip()]


def route_text(route):
    """The whole first clear as one readable line: 'Raptors → Krugs → Base (1:57) → … → Gank mid 3:36'."""
    out = []
    for item in clear_items(route):
        if item.startswith("[back"):
            out.append(f"Base ({item[6:-1]})")
        elif item.startswith("GANK"):
            _, lane, t = item.split(" ")
            out.append(f"Gank {lane.lower()} {t}")
        else:
            out.append(item)
    return " → ".join(out)


def route_stops(route):
    """The whole first clear as RouteStops in real positions (own/enemy relative to him): camps, a trip to base for
    each back, and the gank that ends it."""
    stops = []
    for item in clear_items(route):
        if item.startswith("[back"):
            if stops and stops[-1].get("kind") != "back":
                stops.append({"kind": "back", "owner": "own"})
            continue
        if item.startswith("GANK"):
            stops.append({"kind": "gank", "lane": item.split(" ")[1].lower(), "owner": "own"})
            break
        enemy = item.startswith("enemy ")
        name = item[6:] if enemy else item
        cid = CAMP_ID.get(name)
        if not cid:
            continue
        stops.append({"camp": cid, "owner": "neutral" if cid.startswith("scuttle") else ("enemy" if enemy else "own")})
    while stops and stops[-1].get("kind") == "back":
        stops.pop()
    return stops


def _stop_label(st, lower=False):
    if st.get("kind") == "back":
        return "base"
    if st.get("kind") == "gank":
        return f"{st['lane']} gank"
    name = CAMP_LABEL[st["camp"]]
    return name.lower() if lower else name


def _median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def _summary(rows, league, visits, ganks):
    n = len(rows)
    if not n:
        return {"games": 0, "openings": [], "timings": [], "insights": [], "counters": []}
    ln = len(league)
    op = Counter(opening(r) for r in rows)
    lop = Counter(opening(r) for r in league)
    openings = []
    for o in OPENINGS:
        games_o = [r for r in rows if opening(r) == o]
        share = rate(op[o], n, (lop[o], ln))
        wins = sum(1 for r in games_o if r["won"])
        openings.append({
            "type": o,
            "share": {**{k: share[k] for k in ("k", "n", "ci", "reportable")}, "notable": share.get("notable"), "direction": share.get("direction"),
                      "baseline": share["baseline"]["rate"], **DER("A2", "A3", *(["A4"] if o == "level-3-gank" else []))},
            "winRate": {"k": wins, "n": len(games_o), "ci": list(wilson(wins, len(games_o))), "reportable": len(games_o) >= MIN_N, **EVENT},
        })

    # Timings
    start = Counter(r["start_camp"] for r in rows if r["start_camp"])
    top_start = sum(1 for r in rows if r["start_half"] == "top")
    first_camp = [min((v["t1"] for v in visits.get((r["game_id"], r["player_id"]), []) if v["cleared"]), default=None) for r in rows]
    full_done = []
    for r in rows:
        if opening(r) != "full-clear":
            continue
        vs = [v for v in visits.get((r["game_id"], r["player_id"]), []) if v["cleared"] and (r["first_back_t"] is None or v["t1"] <= r["first_back_t"])]
        if vs:
            full_done.append(max(v["t1"] for v in vs))
    pre8 = [g for r in rows for g in ganks.get((r["game_id"], r["player_id"]), []) if g["t0"] < 480]
    lanes = Counter(g["lane"] for g in pre8)
    lane_txt = " · ".join(f"{l} {round(100 * lanes[l] / len(pre8))}%" for l in ("Top", "Mid", "Bot")) if pre8 else "no ganks before 8:00"
    scut = Counter(r["first_scuttle"] for r in rows if r["first_scuttle"])
    scut_n = sum(scut.values())
    top_sc = scut.get("riftScuttlerTop", 0)
    scut_side = ("Top" if top_sc >= scut_n - top_sc else "Bot") if scut_n else None
    scut_pct = round(100 * max(top_sc, scut_n - top_sc) / scut_n) if scut_n else None
    sc_name, sc_count = start.most_common(1)[0] if start else ("—", 0)
    timings = [
        {"id": "start", "label": "Start", "detail": f"Top-side start in {top_start} of {n} games", "value": f"{sc_name.replace(' Buff', ' buff')} {round(100 * sc_count / n)}%", **DER("A2", "A3", "A7")},
        {"id": "first-camp", "label": "First camp done", "detail": "Median", "value": mmss(_median(first_camp)), **DER("A2")},
        {"id": "full-clear", "label": "Full clear done", "detail": f"Median, {len(full_done)} full-clear games", "value": mmss(_median(full_done)), **DER("A2", "A3")},
        {"id": "first-gank", "label": "First gank", "detail": f"Median · before 8:00: {lane_txt}", "value": mmss(_median([r["first_gank_t"] for r in rows])), **DER("A4", "A1")},
        {"id": "first-scuttle", "label": "First scuttle", "detail": "Side and median time", "value": f"{scut_side} {scut_pct}% · {mmss(_median([r['first_scuttle_t'] for r in rows]))}" if scut_n else "—", **EVENT},
        {"id": "first-back", "label": "First back", "detail": "Median", "value": mmss(_median([r["first_back_t"] for r in rows])), **DER("A5")},
    ]

    # Insights: plain sentences with their numbers; "clearly" only when notable vs the league.
    insights, counters = [], []
    top = max(openings, key=lambda o: o["share"]["k"])
    names = {"full-clear": "full-clears", "level-3-gank": "ganks before finishing his first clear", "invade": "invades", "other": "does a partial clear"}
    s = top["share"]
    insights.append({"text": f"Most often he {names[top['type']]} ({s['k']} of {n} games, {round(100 * s['k'] / n)}%; league {round(100 * s['baseline'])}%)"
                             + (", clearly " + ("more" if s["direction"] == "higher" else "less") + " than most junglers." if s["notable"] else "."),
                     "provenance": DER("A2", "A3", "A4")})
    for o in openings:
        sh = o["share"]
        if o is not top and sh["notable"]:
            insights.append({"text": f"He {names[o['type']]} {'more' if sh['direction'] == 'higher' else 'less'} than most junglers: {sh['k']} of {n} games ({round(100 * sh['k'] / n)}%) vs the league's {round(100 * sh['baseline'])}%.",
                             "provenance": DER("A2", "A3", "A4")})
    fin = Counter((r["first_clear_halves"] or "").split(" > ")[-1] for r in rows if r["first_clear_halves"])
    if fin:
        half, k = fin.most_common(1)[0]
        if k / n >= 0.6:
            insights.append({"text": f"His first clear ends {half} side in {k} of {n} games: that's where he shows up next.", "provenance": DER("A2", "A3")})
            counters.append(f"Expect him {half} side as his clear ends (first back ~{mmss(_median([r['first_back_t'] for r in rows]))}); set vision on the {half}-side river before then.")
    if scut_n and scut_pct >= 65:
        insights.append({"text": f"He takes {scut_side.lower()} scuttle first in {scut_pct}% of games (median {mmss(_median([r['first_scuttle_t'] for r in rows]))}).", "provenance": EVENT})
        counters.append(f"Contest {scut_side.lower()} scuttle around {mmss(_median([r['first_scuttle_t'] for r in rows]))} when your lanes have priority there.")
    if pre8 and len(pre8) >= MIN_N:
        lane, k = lanes.most_common(1)[0]
        if k / len(pre8) >= 0.45:
            insights.append({"text": f"{round(100 * k / len(pre8))}% of his ganks before 8:00 go {lane.lower()} ({k} of {len(pre8)}).", "provenance": DER("A4", "A1")})
            counters.append(f"Give {lane.lower()} lane a ward on his side of the river before {mmss(_median([r['first_gank_t'] for r in rows]))}, his median first gank.")
    if not counters:
        counters.append("His openings vary: track his start camp at 1:30 instead of assuming a route.")
    return {"games": n, "openings": openings, "timings": timings, "insights": insights, "counters": counters}


def _key(st):
    """A stop as a short id: 'krugs', 'enemy:wolves', 'back', 'gank:mid'."""
    if st.get("kind") == "back":
        return "back"
    if st.get("kind") == "gank":
        return f"gank:{st['lane']}"
    return ("enemy:" if st["owner"] == "enemy" else "") + st["camp"]


def _clear_map(rows):
    """One side's first clears as shares that add up: where he starts, where the clear ends, and for each start camp
    with 10%+ of games the common path to the end of the clear (the step most of the games still on it take
    next, until as many end as go on)."""
    paths = []
    for r in rows:
        stops = route_stops(r["first_clear"])
        if any("camp" in st for st in stops):
            paths.append((r, stops))
    n = len(paths)
    if not n:
        return None
    share = lambda k: {"k": k, "n": n, **DER("A2", "A3")}
    first_camp = lambda stops: next(st for st in stops if "camp" in st)
    starts = Counter(_key(first_camp(st)) for _, st in paths)
    ends = Counter(_key(st[-1]) for _, st in paths)
    resets = sum(1 for _, st in paths if any(x.get("kind") == "back" for x in st))
    groups = []
    for start, k in [(a, c) for a, c in starts.most_common(4) if c >= max(3, 0.1 * n)]:
        g = [(r, st) for r, st in paths if _key(first_camp(st)) == start]
        trimmed = [st[st.index(first_camp(st)):] for _, st in g]   # a back before the first camp isn't drawn
        # The common path, to the end of the clear: at each step take what most of the games still on it do next,
        # ending it there if at least as many of them end as take any one next step. After a back the camp order
        # often differs in every game, so the path can go on with a single game; steps_k says how many games
        # are still on it at each step (ties go to the step most of the group takes from there, then by name).
        keys = [[_key(x) for x in st] for st in trimmed]
        pairs = Counter((a, b) for ks in keys for a, b in zip(ks, ks[1:]))
        path, follow, steps_k = [start], keys, [len(keys)]
        while True:
            nxt = Counter(ks[len(path)] for ks in follow if len(ks) > len(path))
            ending = sum(1 for ks in follow if len(ks) == len(path))
            if not nxt or ending >= max(nxt.values()):
                break
            best = max(nxt.values())
            step = max((x for x, c in nxt.items() if c == best), key=lambda x: (pairs[(path[-1], x)], x))
            path.append(step)
            follow = [ks for ks in follow if len(ks) >= len(path) and ks[len(path) - 1] == step]
            steps_k.append(len(follow))
        whole = sum(1 for ks in follow if ks == path)
        stops_by_key = {_key(x): x for st in trimmed for x in st}
        gk = [r["first_gank_t"] for r, st in g if st[-1].get("kind") == "gank" and r["first_gank_t"] is not None]
        groups.append({
            "start": start, "title": f"Starts at {_stop_label(stops_by_key[start], lower=True)}", "share": share(k),
            "nodes": [{"id": key, **st} for key, st in stops_by_key.items()],
            "common": {"path": path, "k": len(follow), "exact": whole, "stepsK": steps_k},
            "ends": [{"id": e, "k": c} for e, c in Counter(_key(st[-1]) for st in trimmed).most_common()],
            "resets": sum(1 for st in trimmed if any(x.get("kind") == "back" for x in st)),
            "firstBack": mmss(_median([r["first_back_t"] for r, _ in g])),
            "firstGank": mmss(_median(gk)) if gk else None,
            **DER("A2", "A3"),
        })
    return {
        "games": n, "starts": [{"id": a, "k": c} for a, c in starts.most_common()],
        "ends": [{"id": a, "k": c} for a, c in ends.most_common()], "resets": share(resets),
        "groups": groups, **DER("A2", "A3"),
    }


# jungle_matchups outcome -> (label, unit, [less, more] axis words, format): "is it him or his champions?"
HABITS = {
    "early_gank": ("Ganks before finishing his first clear", "points of games", ["ganks before finishing his clear less often", "ganks before finishing his clear more often"], "pct"),
    "ganks_pre8": ("Ganks before 8:00", "ganks a game", ["ganks less before 8:00", "ganks more before 8:00"], "number"),
    "invade": ("Invades in the first clear", "points of games", ["invades less", "invades more"], "pct"),
    "top_start": ("Starts top side", "points of games", ["starts bot side more often", "starts top side more often"], "pct"),
}
MATCHUPS = paths.OUT / "jungle_matchups.json"


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered junglers. Returns {player_id: glance}."""
    from .web_mid_priority import habit
    model = json.loads(MATCHUPS.read_text()) if MATCHUPS.exists() else None
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None
    cols = [d[1] for d in con.execute("PRAGMA table_info(jg_game)")]
    rows_all = [dict(zip(cols, r)) for r in con.execute("SELECT * FROM jg_game")]
    rows_all = [r for r in rows_all if r["game_id"] in usable and r["path_confidence"] in PATH_OK]
    vcols = [d[1] for d in con.execute("PRAGMA table_info(jg_camp_visits)")]
    visits = defaultdict(list)
    for v in con.execute("SELECT * FROM jg_camp_visits ORDER BY seq"):
        v = dict(zip(vcols, v))
        visits[(v["game_id"], v["player_id"])].append(v)
    gcols = [d[1] for d in con.execute("PRAGMA table_info(jg_ganks)")]
    ganks = defaultdict(list)
    for g in con.execute("SELECT * FROM jg_ganks ORDER BY t0"):
        g = dict(zip(gcols, g))
        ganks[(g["game_id"], g["player_id"])].append(g)
    teams_in_game = {gid: {b: (bn or "").strip(), r: (rn or "").strip()}
                     for gid, b, bn, r, rn in con.execute("SELECT game_id, blue_team_id, blue_team, red_team_id, red_team FROM games")}
    duration = dict(con.execute("SELECT game_id, duration_s FROM games"))
    enemy_jg = {(r["game_id"], r["team_id"]): r["champion"] for r in rows_all}
    con.row_factory = old

    glances = {}
    for team_id, team_name, pid, handle in rosters:
        rows = sorted((r for r in rows_all if r["player_id"] == pid), key=lambda r: r["game_date"], reverse=True)
        if not rows:
            continue
        scopes = {}
        for scope in ("all", "blue", "red"):
            rs = rows if scope == "all" else [r for r in rows if r["side"] == scope]
            lg = rows_all if scope == "all" else [r for r in rows_all if r["side"] == scope]
            scopes[scope] = _summary(rs, lg, visits, ganks)

        # First clear routes, one side at a time (drawn on that side's camps and scuttles).
        for scope in ("blue", "red"):
            scopes[scope]["clearMap"] = _clear_map([r for r in rows if r["side"] == scope])

        folder = PATHING_DIR / pid
        games = []
        for r in rows:
            gid = r["game_id"]
            vs = [v for v in visits.get((gid, pid), []) if v["cleared"]]   # the stored visits end where the clear ends
            fc = []
            for v in vs:
                enemy = not v["own"]
                if v["camp"] in geo.SCUTTLES:
                    x, y = geo.SCUTTLES[v["camp"]]
                    cid = CAMP_ID[v["camp"]]
                else:
                    x, y = geo.CAMPS[(v["camp_side"], v["camp"])]
                    cid = CAMP_ID[v["camp"]]
                fc.append({"t": v["t1"], "x": x, "y": y, "camp": cid, "enemy": enemy})
            opp_tid = next((t for t in teams_in_game.get(gid, {}) if t != r["team_id"]), None)
            has_path = (folder / "games" / f"{gid}.json").exists()
            games.append({
                "id": gid, "date": r["game_date"], "opponent": teams_in_game.get(gid, {}).get(opp_tid), "side": r["side"],
                "result": "win" if r["won"] else "loss", "champion": r["champion"],
                "enemyChampion": enemy_jg.get((gid, opp_tid)), "durationSec": duration.get(gid) or 0,
                "opening": opening(r), "route": route_text(r["first_clear"]),
                "clearEnd": max([f["t"] for f in fc] + ([r["first_gank_t"]] if "GANK" in (r["first_clear"] or "") and r["first_gank_t"] else []), default=None),
                "firstBack": r["first_back_t"], "path": [], "firstClear": fc,
                "ganks": [{"t": g["t0"], "x": g["x"], "y": g["y"], "lane": (g["lane"] or "").lower() or "mid",
                           "withKill": g["outcome"] in ("kill", "trade"), "outcome": g["outcome"]}
                          for g in ganks.get((gid, pid), []) if g["t0"] <= 900],
                "wards": [], "objectives": [],
                "pathingFile": f"players/{pid}/games/{gid}.json" if has_path else None,
            })

        out = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data where he played jungle and his positions are dense enough to trace the clear (any team).",
            "scopes": scopes, "games": games, "sample": False,
            "habits": [h for h in (habit(model, o, spec, pid, handle, Counter(r["champion"] for r in rows).most_common())
                                   for o, spec in HABITS.items()) if h] if model else [],
            "assumptions": web_assumptions(("A1", "A2", "A3", "A4", "A5", "A6", "A7")),
        }
        dest = paths.WEB_DATA / "teams" / team_id / "jungle-first-clear"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{pid}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")

        a = scopes["all"]
        top = max(a["openings"], key=lambda o: o["share"]["k"])
        labels = {"full-clear": "Full-clears", "level-3-gank": "Ganks before finishing his clear", "invade": "Invades", "other": "Does a partial clear"}
        glances[pid] = {
            "headline": f"{labels[top['type']]} in {round(100 * top['share']['k'] / a['games'])}% of games",
            "detail": " ".join(i["text"] for i in a["insights"][1:3]) or a["insights"][0]["text"],
            "counter": a["counters"][0] if a["counters"] else None,
            "provenance": DER("A2", "A3", "A4"),
        }
    return glances
