"""Mid–jungle 2v2 summaries for the web app (Fog Read on the mid, linked from the jungler).

For each mid on an exported roster, writes web/public/data/teams/<team_id>/duo/<mid_id>.json (git-ignored) in the
shape of web/src/data/types.ts `DuoSummary`, from the mid analyzer's pattern 3 (`fogline mid-jungle`: duo_game,
duo_trips, duo_skirmishes). Method and checks: docs/mid-analyzer.md ("Playing with the jungler").

- Duo trips (mid off-lane within 2,000 units of his own jungler for >= 5 s, 1:30–14:00) are derived (A13, A9).
- Joining a gank uses the jungle analyzer's ganks (A4) plus a distance rule (A13).
- 2v2 skirmish presence is positional (A13); the kills themselves are events. Duo gold at 10:00 is an event.
Being near the jungler isn't proof of a planned play (no ping or voice data).

Reporting rules match the other Fog Reads: means with 95% intervals, k/n with Wilson intervals, the league (every
team's mid + jungler in usable games) as baseline, "notable" only when the interval excludes it and n >= MIN_N.
"""
import json
from collections import Counter, defaultdict

from . import db, paths
from .profile import ASSUMPTIONS, web_assumptions, rate
from .web_mid import _mean

PATHING_DIR = paths.WEB_DATA / "players"
OUTCOMES = ["takedown", "trade", "objective", "died", "nothing"]
AREAS = ["Top river", "Bot river", "Top lane", "Bot lane", "Own jungle", "Enemy jungle"]
DERIVED = {"source": "derived", "assumptions": ["A13", "A9", "A1"]}
GANKS = {"source": "derived", "assumptions": ["A4", "A13", "A1"]}
EVENT = {"source": "event", "assumptions": ["A1"]}


def area_group(a, side=None):
    """Display area. Jungles named by colour ("red jungle") become own/enemy from the player's side."""
    a = (a or "").lower()
    if side and (a.startswith("blue jungle") or a.startswith("red jungle")):
        return "Own jungle" if a.startswith(side) else "Enemy jungle"
    if a.startswith("river"):
        return "Top river" if "top" in a else "Bot river"
    if a.startswith("own jungle"):
        return "Own jungle"
    if a.startswith("enemy jungle"):
        return "Enemy jungle"
    if a in ("top lane", "bot lane", "mid lane"):
        return a.capitalize()
    return "Other"


def _shares(items, key, labels, league):
    n, ln = len(items), len(league)
    c, lc = Counter(key(t) for t in items), Counter(key(t) for t in league)
    out = []
    for label in labels:
        r = rate(c[label], n, (lc[label], ln))
        out.append({"label": label, **{k: r[k] for k in ("k", "n", "ci", "reportable", "notable", "direction")},
                    "league": round(lc[label] / ln, 3) if ln else None})
    return out


def _rate(k, n, base):
    r = rate(k, n, base)
    return {**{x: r[x] for x in ("k", "n", "ci", "reportable", "notable", "direction")}, "league": r["baseline"]["rate"]}


def _scope(games, trips, skirm, lgames, ltrips):
    sg, ssj = sum(g["side_ganks"] for g in games), sum(g["side_ganks_mid_joined"] for g in games)
    lsg, lssj = sum(g["side_ganks"] for g in lgames), sum(g["side_ganks_mid_joined"] for g in lgames)
    tw, tww = sum(g["twovtwo"] for g in games), sum(g["twovtwo_won"] for g in games)
    ltw, ltww = sum(g["twovtwo"] for g in lgames), sum(g["twovtwo_won"] for g in lgames)
    return {
        "games": len(games),
        "tripsPerGame": _mean([g["trips"] for g in games], [g["trips"] for g in lgames]),
        "skirmishesPerGame": _mean([g["duo_skirmishes"] for g in games], [g["duo_skirmishes"] for g in lgames]),
        "skirmishNetKillsPerGame": _mean([g["skirmish_net_kills"] for g in games], [g["skirmish_net_kills"] for g in lgames]),
        "duoGold10": _mean([g["duo_gold10"] for g in games if g["duo_gold10"] is not None],
                           [g["duo_gold10"] for g in lgames if g["duo_gold10"] is not None]),
        "gankJoin": _rate(ssj, sg, (lssj, lsg)),
        "twoVsTwo": {**_rate(tww, tw, (ltww, ltw)), "lost": sum(g["twovtwo_lost"] for g in games)},
        "tripOutcomes": _shares(trips, lambda t: t["outcome"], OUTCOMES, ltrips),
        "tripAreas": _shares(trips, lambda t: area_group(t["area"]), AREAS, ltrips),
        "provenance": {"trips": DERIVED, "ganks": GANKS, "skirmishes": DERIVED, "gold": EVENT},
    }


POSITIONS_FROM, POSITIONS_TO = 90, 840     # the game view's window (1:30–14:00)


def write_positions(con, gid):
    """Every player's snapshot positions (event data) 1:30–14:00, one sample per 2 s, and every death, for the 2v2
    game view, which draws the eight players outside the duo faded behind it and a faded cross where anyone died. One file per game, shared by every duo page."""
    rel = f"games/{gid}/positions.json"
    dest = paths.WEB_DATA / rel
    who = {pid: (champ, side, role) for pid, champ, side, role in
           con.execute("SELECT player_id, champion, side, role FROM participants WHERE game_id=?", (gid,))}
    tracks = defaultdict(list)
    for pid, t, x, y in con.execute("SELECT player_id, t, x, y FROM snapshots WHERE game_id=? AND t BETWEEN ? AND ? "
                                    "AND x IS NOT NULL ORDER BY t", (gid, POSITIONS_FROM - 5, POSITIONS_TO + 5)):
        if pid in who and (not tracks[pid] or t - tracks[pid][-1][0] >= 2):
            tracks[pid].append([round(t), round(x), round(y)])
    # Every death in the window (kill events): where the victim died and how long until he respawned.
    deaths = [{"t": round(t), "id": vid, "champion": who[vid][0], "side": who[vid][1], "x": round(vx), "y": round(vy),
               "respawn": round(rs) if rs is not None else None}
              for t, vid, vx, vy, rs in con.execute("SELECT t, victim_id, vx, vy, respawn_s FROM kills WHERE game_id=? AND t BETWEEN ? AND ? "
                                                    "AND vx IS NOT NULL ORDER BY t", (gid, POSITIONS_FROM, POSITIONS_TO))
              if vid in who]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"gameId": gid, "deaths": deaths, "players": [
        {"id": pid, "champion": c, "side": sd, "role": r, "path": tracks[pid]} for pid, (c, sd, r) in who.items() if tracks[pid]]},
        separators=(",", ":")), encoding="utf-8")
    return rel


def build(con, rosters, photos=None, team_junglers=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered mids.
    Returns {(team_id, mid_id): (mid_glance, jungler_id, jungler_name, jungler_glance)}: the jungler's version is worded from his side."""
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None
    gcols = [d[1] for d in con.execute("PRAGMA table_info(duo_game)")]
    games_all = [dict(zip(gcols, r)) for r in con.execute("SELECT * FROM duo_game") if r[0] in usable]
    tcols = [d[1] for d in con.execute("PRAGMA table_info(duo_trips)")]
    trips_all = [dict(zip(tcols, r)) for r in con.execute("SELECT * FROM duo_trips ORDER BY t0") if r[0] in usable]
    scols = [d[1] for d in con.execute("PRAGMA table_info(duo_skirmishes)")]
    skirm_by_game = defaultdict(list)
    for r in con.execute("SELECT * FROM duo_skirmishes ORDER BY t0"):
        r = dict(zip(scols, r))
        skirm_by_game[r["game_id"]].append(r)
    opp_name = {}
    for gid, b, bn, rid, rn in con.execute("SELECT game_id, blue_team_id, blue_team, red_team_id, red_team FROM games"):
        opp_name[(gid, b)] = (rn or "").strip()
        opp_name[(gid, rid)] = (bn or "").strip()
    con.row_factory = old
    key = lambda x: (x["game_id"], x["team_id"])
    trips_by = defaultdict(list)
    for t in trips_all:
        trips_by[key(t)].append(t)

    out = {}
    positions = {}     # game id -> its positions file, written once however many duo pages show the game
    for team_id, team_name, pid, handle in rosters:
        all_mine = sorted((g for g in games_all if g["mid_id"] == pid), key=lambda g: g["game_date"], reverse=True)
        if not all_mine:
            continue
        # One duo per page: this mid with his jungler on this team (starters first), across every game the two
        # played together; else the jungler he played with most. Other partners only appear in the partners table.
        played_with = Counter(g["jungler_id"] for g in all_mine)
        jid = next((j for j in (team_junglers or {}).get(team_id, []) if played_with[j]), None) or played_with.most_common(1)[0][0]
        mine = [g for g in all_mine if g["jungler_id"] == jid]
        scopes = {}
        for scope in ("all", "blue", "red"):
            gs = mine if scope == "all" else [g for g in mine if g["side"] == scope]
            lg = games_all if scope == "all" else [g for g in games_all if g["side"] == scope]
            lkeys = {key(g) for g in lg}
            scopes[scope] = _scope(gs, [t for g in gs for t in trips_by[key(g)]], None, lg,
                                   [t for t in trips_all if key(t) in lkeys])

        partners = []
        for pj, rows in sorted(((j, [g for g in all_mine if g["jungler_id"] == j]) for j in played_with), key=lambda x: (x[0] != jid, -len(x[1]))):
            tw = sum(g["twovtwo"] for g in rows)
            sg = sum(g["side_ganks"] for g in rows)
            partners.append({"id": pj, "handle": rows[0]["jungler_name"], "games": len(rows),
                             "tripsPerGame": round(sum(g["trips"] for g in rows) / len(rows), 2),
                             "twoVsTwo": {"won": sum(g["twovtwo_won"] for g in rows), "lost": sum(g["twovtwo_lost"] for g in rows), "n": tw},
                             "gankJoin": {"k": sum(g["side_ganks_mid_joined"] for g in rows), "n": sg},
                             **({"imageUrl": photos[pj]} if photos and pj in photos else {})})

        games, trip_rows, skirm_rows = [], [], []
        for g in mine:
            gid, side = g["game_id"], g["side"]
            mid_file = PATHING_DIR / pid / "games" / f"{gid}.json"
            jg_file = PATHING_DIR / g["jungler_id"] / "games" / f"{gid}.json"
            games.append({
                "id": gid, "date": g["game_date"], "opponent": opp_name.get((gid, g["team_id"]), ""), "side": side,
                "result": "win" if g["won"] else "loss", "champion": g["mid_champion"], "jungler": g["jungler_name"],
                "junglerId": g["jungler_id"], "junglerChampion": g["jungler_champion"], "trips": g["trips"],
                "twoVsTwo": {"won": g["twovtwo_won"], "lost": g["twovtwo_lost"]}, "gankJoin": {"k": g["side_ganks_mid_joined"], "n": g["side_ganks"]},
                "duoGold10": g["duo_gold10"],
                "pathingFile": f"players/{pid}/games/{gid}.json" if mid_file.exists() else None,
                "junglerPathingFile": f"players/{g['jungler_id']}/games/{gid}.json" if jg_file.exists() else None,
            })
            for t in trips_by[key(g)]:
                trip_rows.append({"gameId": gid, "t0": t["t0"], "t1": t["t1"], "x": round(t["x"]), "y": round(t["y"]),
                                  "area": area_group(t["area"]), "outcome": t["outcome"], "jungler": g["jungler_name"]})
            us, them = ("blue", "red") if side == "blue" else ("red", "blue")
            for s in skirm_by_game.get(gid, []):
                if not s[f"{us}_duo"]:
                    continue        # only skirmishes his duo was in
                ok, tk = s[f"{us}_kills"], s[f"{them}_kills"]
                skirm_rows.append({"gameId": gid, "t": s["t0"], "x": round(s["x"]), "y": round(s["y"]), "area": area_group(s["area"], side),
                                   "twoVsTwo": bool(s[f"{them}_duo"]), "ourKills": ok, "theirKills": tk,
                                   "result": "won" if ok > tk else "lost" if tk > ok else "even"})
        for gm in games:
            if gm["id"] not in positions:
                positions[gm["id"]] = write_positions(con, gm["id"])
            gm["positionsFile"] = positions[gm["id"]]
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "partner": partners[0] if partners else None,
            "partners": partners,
            "scopeNote": f"Every pro game in the data where he played mid with {mine[0]['jungler_name']} (any team).",
            "scopes": scopes, "games": games, "trips": trip_rows, "skirmishes": skirm_rows,
            "assumptions": web_assumptions(("A1", "A4", "A9", "A13")),
        }
        dest = paths.WEB_DATA / "teams" / team_id / "duo"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

        a = scopes["all"]
        tr, gj, tv = a["tripsPerGame"], a["gankJoin"], a["twoVsTwo"]
        vs = "more than" if tr["direction"] == "higher" else "less than" if tr["direction"] == "lower" else "about as often as"
        partner = partners[0]["handle"] if partners else "his jungler"
        glance = {
            "headline": f"Plays off-lane with {partner} {tr['value']:.1f} times a game ({vs} most duos, league {tr['league']:.1f})",
            "detail": (f"Joins {round(100 * gj['k'] / gj['n'])}% of his jungler's side-lane ganks (league {round(100 * gj['league'])}%). "
                       f"Early 2v2s: {tv['k']}–{tv['lost']}.") if gj["n"] else f"Early 2v2s: {tv['k']}–{tv['lost']}.",
            "counter": None,
            "provenance": DERIVED,
        }
        top_area = max(a["tripAreas"], key=lambda x: x["k"])
        if top_area["k"]:
            glance["counter"] = f"Expect the two of them together in the {top_area['label'].lower()} ({round(100 * top_area['k'] / top_area['n'])}% of their duo trips): be ready to answer with a third player there."
        # The same finding from the jungler's point of view, for the link on his own player panel.
        jg_glance = {
            "headline": f"{handle} plays off-lane with him {tr['value']:.1f} times a game ({vs} most duos, league {tr['league']:.1f})",
            "detail": (f"{handle} joins {round(100 * gj['k'] / gj['n'])}% of his side-lane ganks (league {round(100 * gj['league'])}%). "
                       f"Their early 2v2s: {tv['k']}–{tv['lost']}.") if gj["n"] else f"Their early 2v2s: {tv['k']}–{tv['lost']}.",
            "counter": glance["counter"],
            "provenance": DERIVED,
        }
        out[(team_id, pid)] = (glance, partners[0]["id"] if partners else None, partner, jg_glance)
    return out
