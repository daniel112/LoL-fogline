"""Mid lane priority for the web app (mid Fog Read: "Lane priority").

For each mid on an exported roster, writes web/public/data/teams/<team_id>/mid-priority/<player_id>.json (git-ignored)
in the shape of web/src/data/types.ts `MidPrioritySummary`. Reads mid_game / mid_priority / mid_forward (`fogline mid`,
`fogline mid-priority`), the "is it him or his champions" split from `fogline mid-matchups-more`
(generated/mid_matchups.json) and the mid scouting profile's recommendations (mid_profile.py).

Events: gold at 10:00, objective spawns and who took them. Derived (A12): how far forward he stands vs his lane
opponent (1:30-8:00) and which mid reached each early objective first. Reporting rules match the other Fog Reads: k/n
with Wilson 95% intervals and means with 95% intervals against the league (every other laned mid); "notable" only when
the league value (or 50% for races between the two mids) is outside the interval and n >= MIN_N.
"""
import json
from collections import defaultdict

from . import mid_profile, paths
from .profile import rate, web_assumptions
from .web_mid import _mean

KINDS = ["drake", "grubs", "herald", "scuttle"]
LABEL = {"drake": "Drakes", "grubs": "Void grubs", "herald": "Rift Herald", "scuttle": "Scuttle crabs"}
IN_TEXT = {"drake": "drakes", "grubs": "void grubs", "herald": "the Rift Herald", "scuttle": "scuttle"}
WON, LOST = mid_profile.WON, mid_profile.LOST
EVENT = {"source": "event", "assumptions": ["A1"]}
DERIVED = {"source": "derived", "assumptions": ["A12", "A1"]}
MODEL = paths.OUT / "mid_matchups.json"
ROAM_MODEL = paths.OUT / "mid_roam_matchups.json"
HABITS = {   # mid_matchups outcome -> (label, unit, [less, more] axis words, format)
    "forward": ("Forward position in lane", "units", ["stands further back", "stands further forward"], "number"),
    "objectives": ("Early objectives he comes to (of 3)", "objectives a game", ["comes to fewer early objectives", "comes to more early objectives"], "number"),
    "duo_trips": ("Trips with his jungler per game", "trips a game", ["moves with his jungler less", "moves with his jungler more"], "number"),
}


def _r(k, n, lk, ln, base=None):
    r = rate(k, n, base or (lk, ln))
    return {"k": k, "n": n, "ci": r["ci"], "reportable": r["reportable"], "notable": r.get("notable", False),
            "direction": r.get("direction"), "league": round(lk / ln, 3) if ln else None}


def _objective(kind, mine, league):
    """Presence, races and takes for one objective kind, from mid_priority rows."""
    def cmp(pred, among=lambda p: True, base=None, label=""):
        sub, lsub = [p for p in mine if among(p)], [p for p in league if among(p)]
        return {"label": label, **_r(sum(1 for p in sub if pred(p)), len(sub), sum(1 for p in lsub if pred(p)), len(lsub), base)}
    raced = lambda p: p["first"] in WON + LOST
    taken = lambda p: p["taken_by"] != "none"
    return {
        "objective": kind, "label": LABEL[kind],
        "came": cmp(lambda p: p["my_arrival"] is not None, label="Came"),
        "racesWon": cmp(lambda p: p["first"] in WON, raced, base=(1, 2), label="First of the two mids"),
        "takenWhenFirst": cmp(lambda p: p["taken_by"] == "us", lambda p: p["first"] in WON and taken(p), label="Taken when he was first"),
        "takenWhenSecond": cmp(lambda p: p["taken_by"] == "us", lambda p: p["first"] in LOST and taken(p), label="Taken when the enemy mid was first"),
    }


def _scope(rows, league):
    fwd = lambda rs: [r["forward"]["forward_diff_mean"] for r in rs if r["forward"]]
    ahead = lambda rs: [100 * r["forward"]["ahead_share"] for r in rs if r["forward"] and r["forward"]["ahead_share"] is not None]
    pri = lambda rs, kind: [p for r in rs for p in r["priority"] if p["objective"] == kind]
    by = [_objective(k, pri(rows, k), pri(league, k)) for k in KINDS]
    # Headline races: drakes, grubs and Herald together (scuttle is often uncontested by mids and has its own row).
    epic = lambda rs: [p for k in ("drake", "grubs", "herald") for p in pri(rs, k)]
    both = _objective("drake", epic(rows), epic(league))
    return {
        "games": len(rows),
        "forward": _mean(fwd(rows), fwd(league)),
        "aheadShare": _mean(ahead(rows), ahead(league)),
        "goldDiff10": _mean([r["gold_diff10"] for r in rows if r["gold_diff10"] is not None],
                            [r["gold_diff10"] for r in league if r["gold_diff10"] is not None]),
        "came": {**both["came"], "label": "Early objectives he came to"},
        "racesWon": {**both["racesWon"], "label": "Races won (drakes, grubs, Herald)"},
        "byObjective": by,
        "provenance": {"forward": DERIVED, "races": DERIVED, "gold": EVENT, "taken": EVENT},
    }


def habit(model, outcome, spec, pid, handle, champions):
    """'Is it him or his champions?' for one outcome of a matchup model (jungle_matchups.analyse output): his own
    effect after champion, opponent and side are taken out, and the effect of each of his champions for any player."""
    o = model["outcomes"].get(outcome)
    if not o:
        return None
    eff = o["effects"]
    player = next((e for e in eff["player"] if e.get("id") == pid), None) or \
        next((e for e in eff["player"] if e["level"] == handle and "id" not in e), None)
    champs = {e["level"]: e for e in eff["champion"]}
    label, unit, axis, fmt = spec
    clean = lambda e: {k: e[k] for k in ("level", "games", "effect", "ci95", "clear")}
    return {
        "outcome": outcome, "label": label, "unit": unit, "axis": axis, "format": fmt, "leagueAverage": o["mean"],
        "player": clean(player) if player else None,
        "champions": [{**clean(champs[c]), "playerGames": n} for c, n in champions if c in champs][:5],
        "provenance": {"source": "derived", "assumptions": o["assumptions"] + ["A1"]},
    }


def _glance(s, recs):
    f, rw = s["forward"], s["racesWon"]
    if f["value"] is None:
        return None
    units = f"{abs(round(f['value'])):,} units"
    if f["notable"]:
        head = (f"Plays further forward than his lane opponents ({units} up the lane on average, 1:30–8:00)" if f["direction"] == "higher"
                else f"Gives up lane space: stands {units} further back than his lane opponents (1:30–8:00)")
    else:
        head = "Holds about even lane position with his opponents (1:30–8:00)"
    detail = []
    if rw["n"]:
        p = round(100 * rw["k"] / rw["n"])
        how = {"higher": ", clearly more than an even 50%", "lower": ", clearly less than an even 50%"}.get(rw["direction"], "")
        detail.append(f"First of the two mids to early objectives in {p}% of races ({rw['k']}/{rw['n']}){how}.")
        if rw["notable"] and not f["notable"]:
            head, detail[0] = detail[0].rstrip("."), f"{head}."
    counter = recs[0]["advice"] if recs else None
    return {"headline": head, "detail": " ".join(detail) or None, "counter": counter, "provenance": DERIVED}


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered mids. Returns {player_id: glance}."""
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"mid_priority", "mid_forward", "mid_game"} <= have:
        print("mid priority: tables missing, skipped (run `fogline mid` and `fogline mid-priority`)")
        return {}
    rows_all = mid_profile._rows(con, lambda p: True)
    model = json.loads(MODEL.read_text()) if MODEL.exists() else None
    roam_eff = {}
    if ROAM_MODEL.exists():
        for e in json.loads(ROAM_MODEL.read_text())["effects"]["player"]:
            roam_eff[e["level"]] = e
    more_by_id = defaultdict(dict)
    if model:
        for o, a in model["outcomes"].items():
            for e in a["effects"]["player"]:
                more_by_id[e.get("id") or e["level"]][o] = e
    teams_in_game = {gid: {b: (bn or "").strip(), r: (rn or "").strip()}
                     for gid, b, bn, r, rn in con.execute("SELECT game_id, blue_team_id, blue_team, red_team_id, red_team FROM games")}
    glances = {}
    for team_id, team_name, pid, handle in rosters:
        mine = [r for r in rows_all if r["player_id"] == pid]
        if not mine:
            continue
        league = [r for r in rows_all if r["player_id"] != pid]
        scopes = {}
        for scope in ("all", "blue", "red"):
            rs = mine if scope == "all" else [r for r in mine if r["side"] == scope]
            ls = league if scope == "all" else [r for r in league if r["side"] == scope]
            scopes[scope] = _scope(rs, ls)
        # The mid scouting profile's recommendations (roams, priority, duo), same text as generated/profiles/mid-*.md.
        sec = mid_profile.section(mine, league)
        recs = mid_profile.recommendations(sec, roam_eff.get(handle), more_by_id.get(pid) or more_by_id.get(handle))
        champions = [(c[0], c[1]) for c in sec["champions"]]
        habits = [h for h in (habit(model, o, spec, pid, handle, champions) for o, spec in HABITS.items()) if h] if model else []
        games = []
        for r in sorted(mine, key=lambda r: r["game_date"] or "", reverse=True):
            tid = r["team_id"]
            opp = next((n for t, n in teams_in_game.get(r["game_id"], {}).items() if t != tid), "")
            fw = r["forward"]
            games.append({
                "id": r["game_id"], "date": (r["game_date"] or "")[:10], "opponent": opp, "side": r["side"],
                "result": "win" if r["won"] else "loss", "champion": r["champion"], "opponentChampion": r["opponent_champion"],
                "forward": None if not fw else round(fw["forward_diff_mean"]),
                "aheadShare": None if not fw or fw["ahead_share"] is None else round(fw["ahead_share"], 3),
                "goldDiff10": r["gold_diff10"],
                "objectives": [{"objective": p["objective"], "spawnT": p["spawn_t"], "myArrival": p["my_arrival"],
                                "oppArrival": p["opp_arrival"], "first": p["first"], "takenBy": p["taken_by"]}
                               for p in sorted(r["priority"], key=lambda p: p["spawn_t"] or 0)],
            })
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data where he laned mid (any team). League = every other "
                         "laned mid.",
            "scopes": scopes, "habits": habits, "recommendations": recs, "games": games,
            "assumptions": web_assumptions(("A1", "A11", "A12", "A13")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "mid-priority"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        g = _glance(scopes["all"], [x for x in recs if "A12" in x["assumptions"]])
        if g:
            glances[pid] = g
    return glances
