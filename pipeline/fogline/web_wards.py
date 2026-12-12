"""Control Ward summaries for the web app (mid Fog Read: "Control Ward placements").

For each mid on an exported roster, writes web/public/data/teams/<team_id>/control-wards/<player_id>.json
(git-ignored) in the shape of web/src/data/types.ts `ControlWardSummary`.

What GRID records and what's inferred:
- Purchases are events (an item "purchased" event with its game time).
- Placements are NOT in the feed. As everywhere in fogline (A6, same rule as pathing.py / jungle.py), a Control Ward
  leaving the inventory more than 1,800 units from either fountain is counted as placed at the player's position
  (wards land within ~600 units). It can't be told apart from a ward that was sold or swapped there, and there's no
  independent check. Stealth wards, trinkets, sweepers and ward lifetimes aren't in the feed at all.

Reporting rules match the other Fog Reads: per-game means with 95% intervals and k/n shares with Wilson intervals,
against the league (every mid in usable games), "notable" only when the interval excludes it and n >= MIN_N.
"""
import json
import math
from collections import Counter, defaultdict

from . import db, geo, paths
from .profile import ASSUMPTIONS, web_assumptions, rate, tstats
from .web_mid import _mean

PATHING_DIR = paths.WEB_DATA / "players"
FOUNTAIN_RADIUS = 1800
BUCKET = 300                     # 5-minute timing buckets
BUCKETS = 8                      # 0:00–40:00; later times go in the last bucket
ZONES = ["Mid lane", "Top lane", "Bot lane", "Top river", "Bot river", "Own jungle", "Enemy jungle", "Objective pits"]
PLACED = {"source": "derived", "assumptions": ["A6", "A7", "A1"]}
BOUGHT = {"source": "event", "assumptions": ["A1"]}


def zone_group(x, y, side):
    z = geo.zone(x, y, side)
    if z in ("Mid lane", "Top lane", "Bot lane"):
        return z
    if z in ("River (top)", "Top Scuttle"):
        return "Top river"
    if z in ("River (bot)", "Bot Scuttle"):
        return "Bot river"
    if z in ("Baron pit", "Dragon pit"):
        return "Objective pits"
    if z.startswith("own "):
        return "Own jungle"
    if z.startswith("enemy "):
        return "Enemy jungle"
    if "jungle" in z:
        jungle_side = "blue" if z.startswith("Blue") else "red"
        return "Own jungle" if jungle_side == side else "Enemy jungle"
    return "Other"


def bucket(t):
    return min(BUCKETS - 1, int(t // BUCKET))


def _timing(times, league_times):
    """Share of purchases/placements per 5-minute bucket, with the league's share."""
    n, ln = len(times), len(league_times)
    c, lc = Counter(bucket(t) for t in times), Counter(bucket(t) for t in league_times)
    return [{"from": b * BUCKET, "to": (b + 1) * BUCKET if b < BUCKETS - 1 else None, "k": c[b], "n": n,
             "league": round(lc[b] / ln, 3) if ln else None} for b in range(BUCKETS)]


def _scope(games, league):
    buys = [t for g in games for t in g["buys"]]
    lbuys = [t for g in league for t in g["buys"]]
    places = [w for g in games for w in g["placed"]]
    lplaces = [w for g in league for w in g["placed"]]
    zc, lzc = Counter(w["zone"] for w in places), Counter(w["zone"] for w in lplaces)
    zones = []
    for z in ZONES:
        r = rate(zc[z], len(places), (lzc[z], len(lplaces)))
        zones.append({"label": z, **{k: r[k] for k in ("k", "n", "ci", "reportable", "notable", "direction")},
                      "league": round(lzc[z] / len(lplaces), 3) if lplaces else None})
    first_buy = lambda gs: [min(g["buys"]) for g in gs if g["buys"]]
    first_place = lambda gs: [min(w["t"] for w in g["placed"]) for g in gs if g["placed"]]
    return {
        "games": len(games),
        "boughtPerGame": _mean([len(g["buys"]) for g in games], [len(g["buys"]) for g in league]),
        "placedPerGame": _mean([len(g["placed"]) for g in games], [len(g["placed"]) for g in league]),
        "firstBuy": {**tstats(first_buy(games)), "leagueMedian": tstats(first_buy(league)).get("median")},
        "firstPlacement": {**tstats(first_place(games)), "leagueMedian": tstats(first_place(league)).get("median")},
        "buyTiming": _timing(buys, lbuys),
        "placeTiming": _timing([w["t"] for w in places], [w["t"] for w in lplaces]),
        "zones": zones,
        "provenance": {"bought": BOUGHT, "placed": PLACED},
    }


def _load(con):
    """Every usable game where someone played mid: purchases and inferred placements per (game, player)."""
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None
    mids = {(g, p): {"game_id": g, "player_id": p, "team_id": t, "side": s, "champion": c, "won": None, "buys": [], "placed": []}
            for g, p, t, s, c in con.execute("SELECT game_id, player_id, team_id, side, champion FROM participants WHERE role='Mid'")
            if g in usable}
    winner = dict(con.execute("SELECT game_id, winner_team_id FROM games"))
    for (g, p), m in mids.items():
        m["won"] = winner.get(g) == m["team_id"]
    for g, p, t, action, x, y in con.execute(
            "SELECT game_id, player_id, t, action, x, y FROM items WHERE item_name='Control Ward' AND undone=0 AND action IN ('purchased','lost') ORDER BY t"):
        m = mids.get((g, p))
        if not m:
            continue
        if action == "purchased":
            m["buys"].append(t)
        elif x is not None and min(math.dist((x, y), f) for f in geo.FOUNTAIN.values()) > FOUNTAIN_RADIUS:
            m["placed"].append({"t": t, "x": round(x), "y": round(y), "zone": zone_group(x, y, m["side"])})
    meta = {g: (d, dur, b, bn, r, rn) for g, d, dur, b, bn, r, rn in
            con.execute("SELECT game_id, substr(started_at,1,10), duration_s, blue_team_id, blue_team, red_team_id, red_team FROM games")}
    con.row_factory = old
    return list(mids.values()), meta


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered mids. Returns {player_id: glance}."""
    games_all, meta = _load(con)
    glances = {}
    for team_id, team_name, pid, handle in rosters:
        mine = sorted((g for g in games_all if g["player_id"] == pid), key=lambda g: meta.get(g["game_id"], ("",))[0], reverse=True)
        if not mine:
            continue
        scopes = {}
        for scope in ("all", "blue", "red"):
            gs = mine if scope == "all" else [g for g in mine if g["side"] == scope]
            lg = games_all if scope == "all" else [g for g in games_all if g["side"] == scope]
            scopes[scope] = _scope(gs, lg)
        folder = PATHING_DIR / pid
        game_rows, placements = [], []
        for g in mine:
            date, dur, b, bn, r, rn = meta.get(g["game_id"], ("", 0, None, "", None, ""))
            opp = (rn if g["team_id"] == b else bn) or ""
            has_path = (folder / "games" / f"{g['game_id']}.json").exists()
            game_rows.append({"id": g["game_id"], "date": date, "opponent": opp.strip(), "side": g["side"],
                              "result": "win" if g["won"] else "loss", "champion": g["champion"], "durationSec": dur or 0,
                              "bought": g["buys"], "placed": g["placed"],
                              "pathingFile": f"players/{pid}/games/{g['game_id']}.json" if has_path else None})
            placements += [{"gameId": g["game_id"], **w} for w in g["placed"]]
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data where he played mid (any team).",
            "scopes": scopes, "games": game_rows, "placements": placements,
            "assumptions": web_assumptions(("A1", "A6", "A7")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "control-wards"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

        a = scopes["all"]
        placed = a["placedPerGame"]
        top = max(a["zones"], key=lambda z: z["k"])
        vs = "above" if placed["direction"] == "higher" else "below" if placed["direction"] == "lower" else "about"
        glances[pid] = {
            "headline": f"Places {placed['value']:.1f} Control Wards a game ({vs} the league's {placed['league']:.1f})",
            "detail": (f"Most in the {top['label'].lower()} ({round(100 * top['k'] / top['n'])}% of placements). "
                       f"Buys {a['boughtPerGame']['value']:.1f} a game; first placement around "
                       f"{int(a['firstPlacement']['median']) // 60}:{int(a['firstPlacement']['median']) % 60:02d}.") if top["n"] and a["firstPlacement"].get("median") else None,
            "counter": f"Sweep the {top['label'].lower()} for his Control Ward before contesting there." if top["n"] else None,
            "provenance": PLACED,
        }
    return glances
