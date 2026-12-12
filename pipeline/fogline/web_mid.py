"""Mid roam summaries for the web app (Fog Read: "Roams": when, where, and whether they're worth it).

For each mid on an exported roster, writes web/public/data/teams/<team_id>/mid-roams/<player_id>.json
(git-ignored) in the shape of web/src/data/types.ts `MidRoamSummary`, from the mid analyzer's tables
(`fogline mid`: mid_game, mid_roams) and its matchup model (`fogline mid-matchups`:
generated/mid_roam_matchups.json). Method: docs/mid-analyzer.md, docs/mid-roams.md. Everything here is
derived under A11 (+ A1); kills, objectives and gold inside it are events.

Reporting rules match the profiles: k/n with 95% intervals, the league (all laned mids in usable games)
as baseline, "notable" only when the interval excludes it and n >= MIN_N.
"""
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from . import db, paths
from .profile import ASSUMPTIONS, web_assumptions, MIN_N, rate, tstats

MODEL_PATH = paths.OUT / "mid_roam_matchups.json"
PATHING_DIR = paths.WEB_DATA / "players"
PROV = {"source": "derived", "assumptions": ["A11", "A1"]}

DESTINATION_GROUPS = {  # destination label -> display group
    "Top lane": "Top lane", "Bot lane": "Bot lane", "Dragon pit": "Dragon pit", "Baron pit": "Baron pit",
}
OUTCOMES = ["takedown", "trade", "team kill", "objective", "died", "no kill or objective"]
RESPONSES = ["followed to same side", "stayed mid", "roamed elsewhere", "recalled", "dead"]


def _group(dest):
    if dest in DESTINATION_GROUPS:
        return DESTINATION_GROUPS[dest]
    if "river" in dest.lower():
        return "River"
    if "jungle" in dest.lower():
        return "Jungle"
    return "Other"


def _mean(vals, league_vals):
    """Mean per game with a 95% interval (normal approx.), vs the league mean."""
    n = len(vals)
    if not n:
        return {"value": None, "n": 0, "ci": None, "league": None, "notable": False, "direction": None}
    m = sum(vals) / n
    sd = statistics.pstdev(vals) if n > 1 else 0.0
    h = 1.96 * sd / math.sqrt(n) if n > 1 else None
    league = sum(league_vals) / len(league_vals) if league_vals else None
    ci = [round(m - h, 2), round(m + h, 2)] if h is not None else None
    notable = bool(ci and n >= MIN_N and league is not None and (league < ci[0] or league > ci[1]))
    return {"value": round(m, 2), "n": n, "ci": ci, "league": None if league is None else round(league, 2),
            "notable": notable, "direction": (None if not notable else ("higher" if m > league else "lower"))}


def _shares(items, key, labels, league_items):
    """Share of trips per label, with intervals vs the league share."""
    n, ln = len(items), len(league_items)
    c, lc = Counter(key(t) for t in items), Counter(key(t) for t in league_items)
    out = []
    for label in labels:
        r = rate(c[label], n, (lc[label], ln))
        out.append({"label": label, **{k: r[k] for k in ("k", "n", "ci", "reportable", "notable", "direction")},
                    "league": round(lc[label] / ln, 3) if ln else None})
    return out


def _scope(games, trips, league_games, league_trips):
    roams = [t for t in trips if t["kind"] == "roam"]
    league_roams = [t for t in league_trips if t["kind"] == "roam"]
    dests = ["Top lane", "Bot lane", "Dragon pit", "Baron pit", "River", "Jungle"]
    gold = [t["gold_delta"] for t in roams if t["gold_delta"] is not None]
    league_gold = [t["gold_delta"] for t in league_roams if t["gold_delta"] is not None]
    return {
        "games": len(games),
        "roamsPerGame": _mean([g["roams"] for g in games], [g["roams"] for g in league_games]),
        "roamsBefore8PerGame": _mean([g["roams_pre8"] for g in games], [g["roams_pre8"] for g in league_games]),
        "rotationsPerGame": _mean([g["rotations"] for g in games], [g["rotations"] for g in league_games]),
        "firstRoam": {**tstats([g["first_roam_t"] for g in games]),
                      "leagueMedian": tstats([g["first_roam_t"] for g in league_games]).get("median")},
        "roams": len(roams),
        "destinations": _shares(roams, lambda t: _group(t["destination"]), dests, league_roams),
        "outcomes": _shares(roams, lambda t: t["outcome"], OUTCOMES, league_roams),
        "laneOpponent": _shares(roams, lambda t: t["opponent"], RESPONSES, league_roams),
        "fastMoveStarts": rate(sum(1 for t in roams if t["start"] != "walked"), len(roams),
                               (sum(1 for t in league_roams if t["start"] != "walked"), len(league_roams))),
        "goldPerRoam": {**tstats(gold), "leagueMedian": tstats(league_gold).get("median")},
        "provenance": PROV,
    }


def _model(player_name, champions):
    """Player and champion effects from the matchup model (docs/mid-analyzer.md), if it has been run."""
    if not MODEL_PATH.exists():
        return None
    m = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    eff = m["effects"]
    player = next((e for e in eff["player"] if e["level"] == player_name), None)
    champs = {e["level"]: e for e in eff["champion"]}
    return {
        "leagueAverage": m["league_mean_roams"],
        "spread": m["spread"],
        "player": player,
        "champions": [{**champs[c], "playerGames": n} for c, n in champions if c in champs],
        "laneState": eff["lane"],
        "opponentMeasurable": False if m["spread"].get("opponent", 0) < 0.05 else True,
        "provenance": {"source": "derived", "assumptions": ["A11", "A1"]},
    }


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered mids. Returns {player_id: glance}."""
    usable = db.usable_game_ids(con)
    old_factory, con.row_factory = con.row_factory, None
    cols = [d[1] for d in con.execute("PRAGMA table_info(mid_game)")]
    all_games = [dict(zip(cols, r)) for r in con.execute("SELECT * FROM mid_game WHERE laning_mid = 1")]
    all_games = [g for g in all_games if g["game_id"] in usable]
    tcols = [d[1] for d in con.execute("PRAGMA table_info(mid_roams)")]
    all_trips = [dict(zip(tcols, r)) for r in con.execute("SELECT * FROM mid_roams")]
    laned = {(g["game_id"], g["player_id"]) for g in all_games}
    all_trips = [t for t in all_trips if (t["game_id"], t["player_id"]) in laned]
    teams_in_game = {gid: {b: (bn or "").strip(), r: (rn or "").strip()}
                     for gid, b, bn, r, rn in con.execute("SELECT game_id, blue_team_id, blue_team, red_team_id, red_team FROM games")}
    model_games = {}
    # Per-game verdicts: one file per team (roam_matchups.py writes generated/roam_breakdown/<teamId>.json for each
    # team it's run for: the scouted team and, via scout-opponents, its opponents). The shared model file only keeps
    # the last team run, so it's a fallback.
    team_files = sorted((paths.OUT / "roam_breakdown").glob("*.json")) if (paths.OUT / "roam_breakdown").is_dir() else []
    sources = [json.loads(f.read_text(encoding="utf-8")) for f in team_files]
    if not sources and MODEL_PATH.exists():
        sources = [json.loads(MODEL_PATH.read_text(encoding="utf-8")).get("team", {})]
    for team in sources:
        for g in team.get("games", []):
            model_games[(g["game_id"], g["player"])] = g

    glances = {}
    for team_id, team_name, pid, handle in rosters:
        games = sorted((g for g in all_games if g["player_id"] == pid), key=lambda g: g["game_date"], reverse=True)
        if not games:
            continue
        trips = [t for t in all_trips if t["player_id"] == pid]
        scopes = {}
        for scope in ("all", "blue", "red"):
            gs = games if scope == "all" else [g for g in games if g["side"] == scope]
            ids = {g["game_id"] for g in gs}
            lg = all_games if scope == "all" else [g for g in all_games if g["side"] == scope]
            lids = {(g["game_id"], g["player_id"]) for g in lg}
            scopes[scope] = _scope(gs, [t for t in trips if t["game_id"] in ids], lg,
                                   [t for t in all_trips if (t["game_id"], t["player_id"]) in lids])
        champ_counts = Counter(g["champion"] for g in games).most_common()
        folder = PATHING_DIR / pid
        game_rows = []
        for g in games:
            other_team = next((name for tid, name in teams_in_game.get(g["game_id"], {}).items() if tid != g["team_id"]), None)
            has_path = (folder / "games" / f"{g['game_id']}.json").exists()
            mg = model_games.get((g["game_id"], handle))
            game_rows.append({
                "id": g["game_id"], "date": g["game_date"], "opponent": other_team, "side": g["side"],
                "result": "win" if g["won"] else "loss", "champion": g["champion"],
                "opponentChampion": g["opponent_champion"], "pickedAfterOpponent": None if g["picked_after_opponent"] is None else bool(g["picked_after_opponent"]),
                "goldDiff10": g["gold_diff10"], "roams": g["roams"], "roamsBefore8": g["roams_pre8"],
                "rotations": g["rotations"], "firstRoam": g["first_roam_t"],
                "pathingFile": f"players/{pid}/games/{g['game_id']}.json" if has_path else None,
                "expectedRoams": mg["expected"] if mg else None, "verdict": mg["verdict"] if mg else None,
            })
        trip_rows = [{"gameId": t["game_id"], "t0": t["t0"], "t1": t["t1"], "kind": t["kind"], "destination": t["destination"],
                      "x": t["far_x"], "y": t["far_y"], "outcome": t["outcome"], "goldDelta": t["gold_delta"],
                      "laneOpponent": t["opponent"], "start": t["start"]} for t in trips]
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data where they laned mid (any team).",
            "scopes": scopes,
            "model": _model(handle, champ_counts),
            "games": game_rows,
            "trips": trip_rows,
            "hasPathing": folder.exists(),
            "assumptions": web_assumptions(("A1", "A7", "A11")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "mid-roams"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        glances[pid] = _glance(summary)
    con.row_factory = old_factory
    return glances


def _glance(s):
    """The At a glance card: key finding + what to do, written from the numbers."""
    a = s["scopes"]["all"]
    rpg = a["roamsPerGame"]
    top_dest = max(a["destinations"], key=lambda d: d["k"])
    takedown = next(o for o in a["outcomes"] if o["label"] == "takedown")
    died = next(o for o in a["outcomes"] if o["label"] == "died")
    first = a["firstRoam"].get("median")
    vs = "above" if rpg["direction"] == "higher" else "below" if rpg["direction"] == "lower" else "about"
    headline = f"Roams {rpg['value']:.2f} times a game ({vs} the league's {rpg['league']:.2f})"
    pct = lambda r: f"{round(100 * r['k'] / r['n'])}%" if r["n"] else "—"
    detail = (f"Mostly to {top_dest['label'].lower()} ({pct(top_dest)} of roams); {pct(takedown)} end in a takedown, "
              f"{pct(died)} in his death. Over {a['games']} games.")
    counter = None
    if first is not None and top_dest["k"]:
        mm = f"{int(first) // 60}:{int(first) % 60:02d}"
        counter = f"Expect his first roam around {mm}, usually toward {top_dest['label'].lower()}: ping early when he leaves mid."
    return {"headline": headline, "detail": detail, "counter": counter, "provenance": PROV}
