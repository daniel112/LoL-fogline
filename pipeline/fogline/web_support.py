"""Support Fog Reads for the web app (docs/support-analyzer.md): Roams, Vision control, Early fights.

For each support on an exported roster, writes web/public/data/teams/<team_id>/support/<player_id>.json (git-ignored):
all of the player's pro games as a support in games where both duos laned bot (any team), split all / blue / red,
against the league (every such support). Reads sup_roams, sup_game (supportlane.py). Shape: `SupportSummary` in
docs/support-analyzer.md ("Web export").

Provenance per number: event (GRID recorded it) or derived + assumption ids (A22 trips, A6 Control Ward placements,
A23 caught alone, A15 who laned bot). Reporting rules match the other Fog Reads: k/n with Wilson 95% intervals and
means with 95% intervals against the league; "notable" only when the league value is outside the interval and
n >= MIN_N.
"""
import json
from collections import defaultdict

from collections import Counter

from . import db, geo, paths
from .profile import MIN_N, rate, tstats, web_assumptions
from .supportlane import RIVER_DESTS
from .web_mid import _mean
from .web_objectives import _r
from .web_wards import ZONES, zone_group
from .web_matchups import by_enemy
from .web_mid_priority import habit

ROAM = {"source": "derived", "assumptions": ["A22", "A15", "A1"]}
ROAM_OUTCOME = {"source": "event", "assumptions": ["A22"]}
CW_EVENT = {"source": "event", "assumptions": ["A1", "A15"]}
CW_PLACED = {"source": "derived", "assumptions": ["A6", "A7", "A1"]}
FIGHTS = {"source": "event", "assumptions": ["A1", "A15"]}
CAUGHT = {"source": "derived", "assumptions": ["A23", "A9", "A1"]}
DESTS = ("mid lane", "top lane", "baron / top river", "own jungle", "enemy jungle")
OUTCOMES = ("takedown", "trade", "objective", "died", "nothing")
FIRST_BLOOD = ("takedown", "team", "victim", "enemy")
# Same windows as the mid roams page (web/src/features/mid/roamConclusions.ts), by when the roam started.
WINDOWS = (("early", "1:30–6:00", 90, 360), ("mid", "6:00–10:00", 360, 600), ("late", "10:00–14:00", 600, 841))


def _load(con):
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None

    def rows(table):
        cols = [d[1] for d in con.execute(f"PRAGMA table_info({table})")]
        return [dict(zip(cols, r)) for r in con.execute(f"SELECT * FROM {table}") if r[0] in usable]
    trips, games = rows("sup_roams"), rows("sup_game")
    meta = {g: (d, dur, b, bn, rn) for g, d, dur, b, bn, rn in con.execute(
        "SELECT game_id, substr(started_at,1,10), duration_s, blue_team_id, blue_team, red_team FROM games")}
    con.row_factory = old
    return trips, games, meta


def _placements(con, games):
    """Every inferred Control Ward placement (A6, same rule as supportlane._cw: leaving the inventory outside base),
    whole game, for each (game, support) in sup_game: {(game_id, player_id): [{t, x, y, zone}]}."""
    side = {(r["game_id"], r["player_id"]): r["side"] for r in games}
    out = defaultdict(list)
    for g, pid, t, x, y in con.execute(
            "SELECT game_id, player_id, t, x, y FROM items WHERE item_name='Control Ward' AND undone=0 "
            "AND action='lost' AND x IS NOT NULL ORDER BY t"):
        s = side.get((g, pid))
        if s and not geo.in_base(x, y):
            out[(g, pid)].append({"t": t, "x": round(x), "y": round(y), "zone": zone_group(x, y, s)})
    return out


def _zones(places, lplaces):
    """Share of placements per map area, with the league's share (like the mid Control Ward page)."""
    zc, lzc = Counter(w["zone"] for w in places), Counter(w["zone"] for w in lplaces)
    out = []
    for z in ZONES:
        r = rate(zc[z], len(places), (lzc[z], len(lplaces)))
        out.append({"label": z, **{k: r[k] for k in ("k", "n", "ci", "reportable", "notable", "direction")},
                    "league": round(lzc[z] / len(lplaces), 3) if lplaces else None})
    return out


def _rate(rows, league, pred, among=lambda r: True, base=None):
    sub, lsub = [r for r in rows if among(r)], [r for r in league if among(r)]
    return _r(sum(1 for r in sub if pred(r)), len(sub), sum(1 for r in lsub if pred(r)), len(lsub), base)


def _vals(rows, f):
    return [v for v in (f(r) for r in rows) if v is not None]


def _m(rows, league, f):
    return _mean(_vals(rows, f), _vals(league, f))


def _shares(rows, league, key, labels):
    return [{"label": lab, **_rate(rows, league, lambda r, lab=lab: key(r) == lab)} for lab in labels]


def _roams(games, league_games, trips, league_trips):
    roams = [t for t in trips if t["dest"] not in RIVER_DESTS]
    lroams = [t for t in league_trips if t["dest"] not in RIVER_DESTS]
    paid = lambda t: t["outcome"] in ("takedown", "trade", "objective")
    return {
        "games": len(games),
        "perGame": _m(games, league_games, lambda r: r["roams"]),
        "before8PerGame": _m(games, league_games, lambda r: r["roams_pre8"]),
        "riverTripsPerGame": _m(games, league_games, lambda r: r["river_trips"]),
        "first": {**tstats(_vals(games, lambda r: r["first_roam_t"])),
                  "leagueMedian": tstats(_vals(league_games, lambda r: r["first_roam_t"])).get("median")},
        "destinations": _shares(roams, lroams, lambda t: t["dest"], DESTS),
        "outcomes": _shares(roams, lroams, lambda t: t["outcome"], OUTCOMES),
        "paidOff": _rate(roams, lroams, paid),
        "died": _rate(roams, lroams, lambda t: t["died"]),
        "withJungler": _rate(roams, lroams, lambda t: t["with_jungler"]),
        "adcAlone": _rate(roams, lroams, lambda t: t["adc_alone"]),
        "enemyHalf": _rate(roams, lroams, lambda t: t["territory"] == "enemy half"),
        "windows": [_window(w, games, league_games, roams, lroams) for w in WINDOWS],
        "provenance": ROAM, "outcomeProvenance": ROAM_OUTCOME,
    }


def _window(w, games, league_games, roams, lroams):
    """Roams starting in one game-time window: per game and how often they paid off, vs the league."""
    wid, label, t0, t1 = w
    inw = lambda t: t0 <= t["t0"] < t1
    per = lambda gs, rs: [c[(r["game_id"], r["player_id"])] for c in [Counter((t["game_id"], t["player_id"]) for t in rs if inw(t))]
                          for r in gs]
    sub, lsub = [t for t in roams if inw(t)], [t for t in lroams if inw(t)]
    paid = lambda t: t["outcome"] in ("takedown", "trade", "objective")
    return {"id": wid, "label": label, "perGame": _mean(per(games, roams), per(league_games, lroams)),
            "paidOff": _rate(sub, lsub, paid), "died": _rate(sub, lsub, lambda t: t["died"])}


MODEL = paths.OUT / "support_matchups.json"
HABITS = {   # support_matchups outcome -> (label, unit, [less, more] axis words, format)
    "roams": ("Roams before 14:00", "roams a game", ["roams less", "roams more"], "number"),
    "cw_placed": ("Control Wards placed before 14:00", "Control Wards a game", ["places fewer Control Wards", "places more Control Wards"], "number"),
    "kill_participation": ("Kill participation before 14:00", "points of team kills", ["is in fewer of his team's kills", "is in more of his team's kills"], "pct"),
    "deaths": ("Deaths before 14:00", "deaths a game", ["dies less", "dies more"], "number"),
    "roam_paid": ("Roams that were worth it", "points of roams", ["gets less out of his roams", "gets more out of his roams"], "pct"),
    "vision_diff": ("Vision score at ~13:00", "vision score vs the enemy support", ["falls behind the enemy support in vision score", "gets ahead of the enemy support in vision score"], "number"),
}
EVEN = {"vision_diff"}
MATCHUP = {"source": "derived", "assumptions": ["A22", "A6", "A15", "A1"]}


def _matchups(games, league, trips):
    """How does he do against each enemy support? (web_matchups.by_enemy, as on the bot and top pages): roams a game,
    roams that paid off, Control Wards placed, kill participation and deaths before 14:00. trips: every support's."""
    paid = defaultdict(lambda: [0, 0])
    for t in trips:
        if t["dest"] not in RIVER_DESTS:
            c = paid[(t["game_id"], t["player_id"])]
            c[1] += 1
            c[0] += t["outcome"] in ("takedown", "trade", "objective")
    metrics = [("roamsPerGame", "mean", lambda r: r["roams"]),
               ("roamsPaid", "ratio", lambda r: tuple(paid[(r["game_id"], r["player_id"])])),
               ("wardsPlacedPerGame", "mean", lambda r: r["cw_placed"]),
               ("killParticipation", "ratio", lambda r: (r["takedowns"], r["team_kills"])),
               ("deathsPerGame", "mean", lambda r: r["deaths"])]
    return {**by_enemy(games, league, lambda r: r["player_id"], lambda r: r["champion"], lambda r: r["opp_champion"],
                       metrics, won=lambda r: 1 if r["won"] else 0),
            "provenance": MATCHUP}


def _vision(games, league):
    cp1 = lambda r: r["cp1_vision"] - r["cp1_opp_vision"] if r["cp1_vision"] is not None and r["cp1_opp_vision"] is not None else None
    cp2 = lambda r: r["cp2_vision"] - r["cp2_opp_vision"] if r["cp2_vision"] is not None and r["cp2_opp_vision"] is not None else None
    return {
        "games": len(games),
        "bought": _m(games, league, lambda r: r["cw_bought"]),
        "firstBuy": {**tstats(_vals(games, lambda r: r["first_cw_t"])),
                     "leagueMedian": tstats(_vals(league, lambda r: r["first_cw_t"])).get("median")},
        "placed": _m(games, league, lambda r: r["cw_placed"]),
        "enemyHalf": _m(games, league, lambda r: r["cw_enemy_half"]),
        "river": _m(games, league, lambda r: r["cw_river"]),
        "drake": [{"drake": n,
                   "his": _m(games, league, lambda r, n=n: r[f"cw_drake{n}"]),
                   "opp": _m(games, league, lambda r, n=n: r[f"opp_cw_drake{n}"]),
                   "any": _rate(games, league, lambda r, n=n: (r[f"cw_drake{n}"] or 0) > 0, lambda r, n=n: r[f"cw_drake{n}"] is not None)}
                  for n in (1, 2)],
        "oracleStart": _rate(games, league, lambda r: r["oracle_t"] is not None and r["oracle_t"] < 90),
        "visionDiff": [{"checkpoint": "~6:30", "diff": _m(games, league, cp1),
                        "time": tstats(_vals(games, lambda r: r["cp1_t"]))},
                       {"checkpoint": "~13:00", "diff": _m(games, league, cp2),
                        "time": tstats(_vals(games, lambda r: r["cp2_t"]))}],
        "provenance": CW_EVENT, "placedProvenance": CW_PLACED,
    }


def _fights(games, league):
    k, n = sum(r["takedowns"] for r in games), sum(r["team_kills"] for r in games)
    lk, ln = sum(r["takedowns"] for r in league), sum(r["team_kills"] for r in league)
    return {
        "games": len(games),
        "killParticipation": _r(k, n, lk, ln),
        "takedowns": _m(games, league, lambda r: r["takedowns"]),
        "deaths": _m(games, league, lambda r: r["deaths"]),
        "caughtAlone": _m(games, league, lambda r: r["caught_deaths"]),
        "firstBlood": _shares(games, league, lambda r: r["first_blood"], FIRST_BLOOD),
        "provenance": FIGHTS, "caughtProvenance": CAUGHT,
    }


def _pct(r):
    return round(100 * r["k"] / r["n"]) if r["n"] else 0


def _glances(scope):
    ro, vi, fi = scope["roams"], scope["vision"], scope["fights"]
    out = {}
    if ro["games"]:
        pg = ro["perGame"]
        head = f"Roams {pg['value']:.1f} times a game before 14:00 (league {pg['league']:.1f})"
        if pg["notable"]:
            head += ", clearly " + ("more" if pg["direction"] == "higher" else "less")
        dest = sorted(ro["destinations"], key=lambda d: -d["k"])
        detail = []
        if dest and dest[0]["k"]:
            detail.append(f"Most often to {dest[0]['label']} ({_pct(dest[0])}% of roams).")
        po = ro["paidOff"]
        if po["n"]:
            detail.append(f"{_pct(po)}% end in a takedown or objective (league {round(100 * (po['league'] or 0))}%); "
                          f"bot laner left alone in lane {_pct(ro['adcAlone'])}% of the time.")
        counter = None
        if pg["notable"] and pg["direction"] == "higher" and ro["adcAlone"]["n"]:
            counter = "He leaves bot lane often: punish the bot laner while he's away, and track him on the map."
        out["sup-roam"] = {"headline": head, "detail": " ".join(detail) or None, "counter": counter, "provenance": ROAM}
    if vi["games"]:
        pl = vi["placed"]
        head = f"Places {pl['value']:.1f} Control Wards a game before 14:00 (league {pl['league']:.1f})"
        d2 = next(d for d in vi["drake"] if d["drake"] == 2)
        cp = vi["visionDiff"][0]["diff"]
        detail = f"Wards the pit in the 2 minutes before the second drake in {_pct(d2['any'])}% of games (league {round(100 * (d2['any']['league'] or 0))}%)."
        if cp["value"] is not None:
            detail += f" Vision score vs the enemy support at ~6:30: {cp['value']:+.1f}."
        counter = None
        dd = d2["any"]
        if dd["notable"] and dd["direction"] == "higher":
            counter = "He wards the drake pit before the second drake more than most: sweep the pit before you set up there."
        elif dd["notable"]:
            counter = "He often has no Control Ward at the pit before the second drake: get your vision down first and contest it."
        elif pl["notable"] and pl["direction"] == "higher":
            counter = "He places more Control Wards than most supports: bring Oracle Lens and clear them before objectives."
        elif pl["notable"]:
            counter = "He places few Control Wards: expect less of your vision denied around objectives, so ward deep before them."
        out["sup-wards"] = {"headline": head, "detail": detail, "counter": counter, "provenance": CW_PLACED}
    if fi["games"]:
        kp = fi["killParticipation"]
        head = f"In {_pct(kp)}% of his team's kills before 14:00 (league {round(100 * (kp['league'] or 0))}%)"
        ca = fi["caughtAlone"]
        detail = (f"{fi['deaths']['value']:.2f} deaths a game before 14:00; caught alone {ca['value']:.2f} "
                  f"(league {ca['league']:.2f}).") if ca["value"] is not None else None
        counter = None
        if ca["notable"] and ca["direction"] == "higher":
            counter = "He gets caught alone more than most: look for picks on him when he wards or roams."
        out["sup-fights"] = {"headline": head, "detail": detail, "counter": counter, "provenance": FIGHTS}
    return out


READS = {
    "sup-roam": ("support-roams", "Roams",
                 "When he leaves bot lane before 14:00, where to, with the jungler or alone, and whether it's worth it."),
    "sup-wards": ("support-vision", "Vision control",
                  "Control Wards bought and placed, warding the drake before it spawns, sweeper, and vision score vs the enemy support."),
    "sup-fights": ("support-fights", "Early fights",
                   "Kill participation, deaths and getting caught alone before 14:00, first blood, and a breakdown by champion and matchup."),
}


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered supports. Returns {player_id: [pattern reads]}."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sup_game'").fetchone():
        print("support: no sup_game table, skipped (run `fogline support`)")
        return {}
    trips, games, meta = _load(con)
    model = json.loads(MODEL.read_text()) if MODEL.exists() else None
    if not model:
        print("support: no generated/support_matchups.json, habits skipped (run `fogline support-matchups`)")
    old, con.row_factory = con.row_factory, None
    placed = _placements(con, games)
    con.row_factory = old
    reads = {}
    for team_id, team_name, pid, handle in rosters:
        mine = [r for r in games if r["player_id"] == pid]
        if not mine:
            continue
        my_trips = [t for t in trips if t["player_id"] == pid]
        scopes = {}
        for scope in ("all", "blue", "red"):
            pick = (lambda r: True) if scope == "all" else (lambda r, s=scope: r["side"] == s)
            g, lg = [r for r in mine if pick(r)], [r for r in games if pick(r)]
            scopes[scope] = {
                "roams": _roams(g, lg, [t for t in my_trips if pick(t)], [t for t in trips if pick(t)]),
                "vision": {**_vision(g, lg),
                           "zones": _zones([w for r in g for w in placed[(r["game_id"], pid)]],
                                           [w for r in lg for w in placed[(r["game_id"], r["player_id"])]])},
                "fights": _fights(g, lg),
            }
        by_game = defaultdict(list)
        for t in my_trips:
            by_game[t["game_id"]].append(t)
        out_games = []
        for r in sorted(mine, key=lambda r: meta.get(r["game_id"], ("",))[0], reverse=True):
            gid, tid = r["game_id"], r["team_id"]
            date, dur, b, bn, rn = meta.get(gid, ("", 0, None, "", ""))
            out_games.append({
                "id": gid, "date": date, "opponent": ((rn if tid == b else bn) or "").strip(), "side": r["side"],
                "result": "win" if r["won"] else "loss", "champion": r["champion"], "adcChampion": r["adc_champion"],
                "oppChampion": r["opp_champion"], "durationSec": dur or 0,
                "roams": [{"t0": t["t0"], "t1": t["t1"], "x": round(t["far_x"]), "y": round(t["far_y"]), "dest": t["dest"],
                           "withJungler": bool(t["with_jungler"]), "adcAlone": bool(t["adc_alone"]), "outcome": t["outcome"]}
                          for t in sorted(by_game[gid], key=lambda t: t["t0"])],
                "controlWards": {"bought": r["cw_bought"], "placed": r["cw_placed"], "firstBuy": r["first_cw_t"],
                                 "drake1": r["cw_drake1"], "drake2": r["cw_drake2"]},
                "oracleStart": r["oracle_t"] is not None and r["oracle_t"] < 90,
                "visionDiff": [None if r["cp1_vision"] is None or r["cp1_opp_vision"] is None else round(r["cp1_vision"] - r["cp1_opp_vision"], 1),
                               None if r["cp2_vision"] is None or r["cp2_opp_vision"] is None else round(r["cp2_vision"] - r["cp2_opp_vision"], 1)],
                "takedowns": r["takedowns"], "teamKills": r["team_kills"], "deaths": r["deaths"],
                "caughtAlone": r["caught_deaths"], "firstBlood": r["first_blood"],
            })
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data as a support (any team), where both duos laned bot "
                         "(lane swaps left out). League = every such support in the data.",
            "scopes": scopes,
            "games": out_games,
            "matchups": _matchups([r for r in mine if r["opp_champion"]], [r for r in games if r["opp_champion"]], trips),
            "habits": [h for h in ((lambda hb, o: {**hb, "baseline": "even"} if hb and o in EVEN else hb)(
                           habit(model, o, spec, pid, handle, Counter(r["champion"] for r in mine).most_common()), o)
                           for o, spec in HABITS.items()) if h] if model else [],
            "placements": [{"gameId": r["game_id"], **w} for r in mine for w in placed[(r["game_id"], pid)]],
            "notMeasured": ["Stealth ward and trinket placements: not in the GRID feed (Control Ward placements are "
                            "inferred, A6).", "Summoner spells and wave state: not in the feed."],
            "assumptions": web_assumptions(("A1", "A6", "A7", "A9", "A15", "A22", "A23")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "support"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        gl = _glances(scopes["all"])
        reads[pid] = [{"id": rid, "kind": READS[rid][0], "title": READS[rid][1], "summary": READS[rid][2], "glance": g}
                      for rid, g in gl.items()]
    return reads
