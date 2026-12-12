"""Shared "which enemy laners give him a hard lane?" export for the lane pages (bot, top).

One row per enemy laner's champion: his raw numbers in those games, his picks into it (and the same numbers per
pick), and every other player in the role against the same champion (`vsLeague`, his own games left out), so a bad
row reads as "hard for him" only when it's clearly worse than for others. No shrinkage; the role's matchup model is
the adjusted view. Which direction is "better" is the page's call (MatchupMetric.better).

metrics: [(key, kind, fn)] with kind "rate" (fn -> True / False / None = not counted), "mean" (fn -> number / None)
or "ratio" (fn -> (k, n) per game, summed: e.g. roams that paid off out of roams).
"""
import statistics
from collections import defaultdict

from .profile import MIN_N
from .web_mid import _mean
from .web_objectives import _r


def _raw(rs, metrics, won):
    stats = {}
    for key, kind, fn in metrics:
        vals = [v for v in (fn(r) for r in rs) if v is not None]
        if kind == "ratio":
            stats[key] = {"k": sum(v[0] for v in vals), "n": sum(v[1] for v in vals)}
        else:
            stats[key] = ({"k": sum(1 for v in vals if v), "n": len(vals)} if kind == "rate"
                          else (round(statistics.mean(vals), 2) if vals else None))
    return {"games": len(rs), "reportable": len(rs) >= MIN_N, "wins": sum(won(r) for r in rs), "stats": stats}


def _vs(rs, lg, metrics):
    out = {}
    for key, kind, fn in metrics:
        mine, theirs = [v for v in (fn(r) for r in rs) if v is not None], [v for v in (fn(r) for r in lg) if v is not None]
        if kind == "ratio":
            out[key] = _r(sum(v[0] for v in mine), sum(v[1] for v in mine), sum(v[0] for v in theirs), sum(v[1] for v in theirs))
        else:
            out[key] = (_r(sum(1 for v in mine if v), len(mine), sum(1 for v in theirs if v), len(theirs)) if kind == "rate"
                        else _mean(mine, theirs))
    return out


def by_enemy(rows, league, player, own, opp, metrics, won=lambda r: r["won"]):
    """rows: his laned games; league: every laned game in the role. player/own/opp: functions giving the player id,
    his champion and the enemy laner's champion for a row."""
    pid = player(rows[0]) if rows else None
    others = defaultdict(list)
    for r in league:
        if player(r) != pid:
            others[opp(r)].append(r)
    by = defaultdict(list)
    for r in rows:
        by[opp(r)].append(r)
    items = []
    for champ, rs in by.items():
        picks = defaultdict(list)
        for r in rs:
            picks[own(r)].append(r)
        ordered = sorted(picks.items(), key=lambda x: -len(x[1]))
        lg = others.get(champ, [])
        items.append({"label": champ, **_raw(rs, metrics, won),
                      "picks": [{"champion": c, "games": len(p)} for c, p in ordered],
                      "byPick": [{"champion": c, **_raw(p, metrics, won)} for c, p in ordered],
                      "vsLeague": {"games": len(lg), "stats": _vs(rs, lg, metrics)}})
    return {"vsChampion": sorted(items, key=lambda x: -x["games"]), "minGames": MIN_N}
