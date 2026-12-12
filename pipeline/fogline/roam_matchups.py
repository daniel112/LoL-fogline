"""Why does a mid roam (or not)? Split each mid's roam count into player, own champion, lane opponent's champion,
specific pair and lane state, using every pro game (assumption A11 for roams; A1 for roles).

Model (additive, per laned-mid game, roams 1:30-14:00):
    roams = league mean + era + lane state (gold lead at 8:00: behind / even / ahead)
            + player + champion + opponent champion + pair (champion vs opponent)
Era and lane state have plenty of games and are estimated directly. Player, champion, opponent and pair effects
are shrunk toward 0 by sample size (empirical Bayes: how much each kind of effect varies beyond noise, re-estimated
while fitting). Fitted by backfitting. 95% intervals: the standard empirical-Bayes interval for each shrunk effect
(sd = 1/sqrt(n/sigma^2 + 1/tau^2)), and sigma/sqrt(n) for era and lane state. They ignore the uncertainty in the
other effects, so they are a little narrow. (A bootstrap was tried first and gave unstable intervals when a kind of
effect has no measurable spread.)

Checks before anything is reported:
  * spread: does each kind of effect vary more than noise? (0 = not measurable)
  * held-out test: does adding opponent/pair effects predict roams on unseen games better than player + champion?
  * lane state as the in-between step: how much of each opponent effect disappears once lane state is included
  * draft order: is an opponent's effect different when that opponent picked AFTER our mid (likely counter-pick)?
Everything here is DERIVED (A11). Association, not proof: team plans (e.g. a jungler playing the other side) and
patch changes aren't controlled.
"""
import bisect
import json
import math
import random
import statistics
from collections import defaultdict

from . import db, paths

FACTORS = ["player", "champion", "opponent", "pair"]
FIXED = ["era", "lane"]
ITER = 25
MIN_EFFECT = 0.1          # roams/game: smaller effects are never called the reason for anything
LANE_BINS = ((-10 ** 9, -300, "behind"), (-300, 300, "even"), (300, 10 ** 9, "ahead"))
SEED = 7


def _gold_at(con, gid, pid, t=480, stale=30):
    r = con.execute("SELECT t, gold_total FROM snapshots WHERE game_id=? AND player_id=? AND t<=? ORDER BY t DESC LIMIT 1",
                    (gid, pid, t)).fetchone()
    return r["gold_total"] if r and r["t"] >= t - stale else None


def load(con):
    ok = db.usable_game_ids(con)
    rows = []
    for g in con.execute("SELECT * FROM mid_game WHERE laning_mid=1"):
        if g["game_id"] not in ok:
            continue
        a, b = _gold_at(con, g["game_id"], g["player_id"]), _gold_at(con, g["game_id"], g["opponent_id"])
        if a is None or b is None:
            continue
        d = a - b
        lane = next(name for lo, hi, name in LANE_BINS if lo <= d < hi)
        rows.append({"game_id": g["game_id"], "y": g["roams"], "player": g["player_id"], "player_name": g["player_name"],
                     "champion": g["champion"], "opponent": g["opponent_champion"],
                     "pair": f"{g['champion']} vs {g['opponent_champion']}", "era": g["patch"].split(".")[0],
                     "lane": lane, "gold8": d, "opp_picked_later": None if g["picked_after_opponent"] is None
                     else int(not g["picked_after_opponent"]), "team_id": g["team_id"], "date": g["game_date"]})
    return rows


def fit(rows, factors=FACTORS, fixed=FIXED, iters=ITER):
    """Backfitting with per-factor shrinkage. Returns (mu, effects{factor:{level:value}}, k{factor}, tau{factor}, sigma)."""
    mu = statistics.mean(r["y"] for r in rows)
    eff = {f: defaultdict(float) for f in factors + fixed}
    k = {f: 0.0 for f in fixed}
    tau = {}
    sigma = statistics.pstdev([r["y"] for r in rows]) or 1.0
    for _ in range(iters):
        for f in fixed + factors:
            groups = defaultdict(list)
            for r in rows:
                part = r["y"] - mu - sum(eff[g][r[g]] for g in fixed + factors if g != f)
                groups[r[f]].append(part)
            if f in factors:
                big = [(statistics.mean(v), len(v)) for v in groups.values() if len(v) >= 5]
                if len(big) > 2:
                    t2 = statistics.pvariance([m for m, _ in big]) - statistics.mean([sigma ** 2 / n for _, n in big])
                    t2 = max(t2, 1e-4)
                else:
                    t2 = 1e-4
                tau[f] = math.sqrt(t2)
                k[f] = sigma ** 2 / t2
            eff[f] = defaultdict(float, {lvl: sum(v) / (len(v) + k[f]) for lvl, v in groups.items()})
            if f in fixed:   # centre fixed effects so mu stays the mean
                m = statistics.mean(eff[f][r[f]] for r in rows)
                eff[f] = defaultdict(float, {lvl: e - m for lvl, e in eff[f].items()})
        resid = [r["y"] - mu - sum(eff[g][r[g]] for g in fixed + factors) for r in rows]
        sigma = statistics.pstdev(resid) or sigma
    return mu, eff, k, tau, sigma


def predict(model, r, factors=FACTORS, fixed=FIXED):
    mu, eff, *_ = model
    return mu + sum(eff[g].get(r[g], 0.0) for g in fixed + factors)


def heldout(rows, folds=5):
    """Mean squared error on unseen games: base (era+lane), + player+champion, + opponent, + pair."""
    rng = random.Random(SEED)
    games = sorted({r["game_id"] for r in rows})
    rng.shuffle(games)
    fold_of = {g: i % folds for i, g in enumerate(games)}
    specs = {"era + lane state": [], "+ player + champion": ["player", "champion"],
             "+ lane opponent": ["player", "champion", "opponent"],
             "+ specific pair": ["player", "champion", "opponent", "pair"]}
    out = {}
    for name, facs in specs.items():
        se = []
        for k_ in range(folds):
            train = [r for r in rows if fold_of[r["game_id"]] != k_]
            test = [r for r in rows if fold_of[r["game_id"]] == k_]
            m = fit(train, facs, FIXED, iters=12)
            se += [(r["y"] - predict(m, r, facs)) ** 2 for r in test]
        out[name] = statistics.mean(se)
    return out


def interval(model, f, level, n):
    """95% interval for one effect level (see module docstring)."""
    mu, eff, k, tau, sigma = model
    v = eff[f].get(level, 0.0)
    if f in FIXED:
        sd = sigma / math.sqrt(max(n, 1))
    else:
        t = tau.get(f, 0.0)
        sd = math.sqrt(1 / (n / sigma ** 2 + 1 / t ** 2)) if t > 1e-6 else 0.0
    return v - 1.96 * sd, v + 1.96 * sd


def is_clear(model, f, v, lo, hi):
    """Clearly different from average: the interval excludes 0, the effect is big enough to matter, and this kind
    of effect has a measurable spread at all."""
    if f in FACTORS and model[3].get(f, 0.0) < 0.05:
        return False
    return (lo > 0 or hi < 0) and abs(v) >= MIN_EFFECT


def draft_check(rows, model, min_games=25):
    """Opponent effect by pick order: partial residual (everything except opponent & pair) by whether that opponent
    picked after our mid. Returns per opponent champion with enough games on both sides."""
    mu, eff, *_ = model
    out = []
    by = defaultdict(lambda: {0: [], 1: []})
    for r in rows:
        if r["opp_picked_later"] is None:
            continue
        part = r["y"] - mu - sum(eff[g][r[g]] for g in ("era", "lane", "player", "champion"))
        by[r["opponent"]][r["opp_picked_later"]].append(part)
    for opp, d in by.items():
        if len(d[0]) >= min_games and len(d[1]) >= min_games:
            m0, m1 = statistics.mean(d[0]), statistics.mean(d[1])
            se = math.sqrt(statistics.pvariance(d[0]) / len(d[0]) + statistics.pvariance(d[1]) / len(d[1]))
            out.append({"opponent": opp, "picked_earlier": round(m0, 2), "n_earlier": len(d[0]),
                        "picked_later": round(m1, 2), "n_later": len(d[1]), "difference": round(m1 - m0, 2),
                        "ci95": [round(m1 - m0 - 1.96 * se, 2), round(m1 - m0 + 1.96 * se, 2)],
                        "clear": abs(m1 - m0) > 1.96 * se})
    return sorted(out, key=lambda x: x["difference"])


def breakdown(model, n_by, r):
    """One game: observed vs expected, split into parts with intervals, and a plain verdict."""
    mu, eff, *_ = model
    base = mu + eff["era"][r["era"]]
    parts = []
    for f, label in (("lane", "lane state at 8:00"), ("player", "player"), ("champion", "champion"),
                     ("opponent", "lane opponent's champion"), ("pair", "this specific pair")):
        v = eff[f].get(r[f], 0.0)
        lo, hi = interval(model, f, r[f], n_by[f][r[f]])
        parts.append({"part": label, "level": r["player_name"] if f == "player" else r[f], "effect": round(v, 2),
                      "ci95": [round(lo, 2), round(hi, 2)], "games": n_by[f][r[f]],
                      "clear": is_clear(model, f, v, lo, hi)})
    expected = base + sum(p["effect"] for p in parts)
    clear = [p for p in parts if p["clear"]]
    if not clear:
        verdict = "no habit stands out: player, champion, matchup and lane state are all close to average"
    else:
        top = max(clear, key=lambda p: abs(p["effect"]))
        verdict = f"mostly the {top['part']} ({'+' if top['effect'] > 0 else ''}{top['effect']} roams/game)"
    resid = r["y"] - expected
    note = (f"this game was {resid:+.1f} roams from expected: game-specific, not a habit" if abs(resid) >= 1 else None)
    return {"observed": r["y"], "league_average": round(base, 2), "expected": round(expected, 2),
            "parts": parts, "verdict": verdict, "game_specific": note}


def write_breakdowns(con, team_ids, log=print):
    """Per-game roam breakdowns for many teams from one model fit (generated/roam_breakdown/<teamId>.json, read by
    pathing-export). Same content as `build(..., team_id=...)` writes per team, without rewriting mid_roam_matchups.*."""
    rows = load(con)
    model = fit(rows)
    n_by = {f: defaultdict(int) for f in FACTORS + FIXED}
    for r in rows:
        for f in FACTORS + FIXED:
            n_by[f][r[f]] += 1
    per = paths.OUT / "roam_breakdown"
    per.mkdir(parents=True, exist_ok=True)
    wanted = set(team_ids)
    by_team = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["date"], reverse=True):
        if r["team_id"] in wanted:
            by_team[r["team_id"]].append(r)
    for tid in team_ids:
        games = [{"game_id": r["game_id"], "date": r["date"], "player": r["player_name"], "champion": r["champion"],
                  "opponent": r["opponent"], "opp_picked_later": r["opp_picked_later"], "gold8": r["gold8"],
                  **breakdown(model, n_by, r)} for r in by_team.get(tid, [])]
        (per / f"{tid}.json").write_text(json.dumps({"games": games}), encoding="utf-8")
    log(f"roam breakdowns for {len(team_ids)} teams ({sum(len(v) for v in by_team.values())} mid games)")


def build(con, team_name=None, log=print, team_id=None):
    rows = load(con)
    log(f"{len(rows)} laned-mid games with lane state at 8:00")
    model = fit(rows)
    mu, eff, k, tau, sigma = model
    log("held-out test (5-fold)...")
    ho = heldout(rows)
    # mediation: opponent effects without lane state
    no_lane = fit(rows, FACTORS, ["era"])
    n_by = {f: defaultdict(int) for f in FACTORS + FIXED}
    for r in rows:
        for f in FACTORS + FIXED:
            n_by[f][r[f]] += 1
    tables = {}
    for f in FACTORS + FIXED:
        items = []
        for lvl, v in eff[f].items():
            lo, hi = interval(model, f, lvl, n_by[f][lvl])
            name = next((r["player_name"] for r in rows if r["player"] == lvl), lvl) if f == "player" else lvl
            item = {"level": name, "games": n_by[f][lvl], "effect": round(v, 2), "ci95": [round(lo, 2), round(hi, 2)],
                    "clear": is_clear(model, f, v, lo, hi)}
            if f == "opponent":
                item["effect_without_lane_state"] = round(no_lane[1]["opponent"].get(lvl, 0.0), 2)
            items.append(item)
        tables[f] = sorted(items, key=lambda x: x["effect"])
    rep = {"games": len(rows), "league_mean_roams": round(mu, 2), "sigma": round(sigma, 2),
           "spread": {f: round(tau.get(f, 0), 2) for f in FACTORS}, "shrinkage_k": {f: round(k[f], 1) for f in FACTORS},
           "heldout_mse": {n: round(v, 4) for n, v in ho.items()}, "effects": tables,
           "draft_order": draft_check(rows, model), "assumptions": ["A11", "A1"]}
    if team_name:
        from . import profile
        tid = team_id or profile.team_id_for(con, team_name)
        team_rows = sorted((r for r in rows if r["team_id"] == tid), key=lambda r: r["date"], reverse=True)
        rep["team"] = {"name": team_name, "games": [{"game_id": r["game_id"], "date": r["date"], "player": r["player_name"],
                                                    "champion": r["champion"], "opponent": r["opponent"],
                                                    "opp_picked_later": r["opp_picked_later"], "gold8": r["gold8"],
                                                    **breakdown(model, n_by, r)} for r in team_rows]}
    if "team" in rep:     # per-team copy: pathing-export reads the file of the team it exports
        per = paths.OUT / "roam_breakdown"
        per.mkdir(parents=True, exist_ok=True)
        (per / f"{tid}.json").write_text(json.dumps(rep["team"]), encoding="utf-8")
    out = paths.OUT / "mid_roam_matchups.json"
    out.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = to_markdown(rep)
    (paths.OUT / "mid_roam_matchups.md").write_text(md, encoding="utf-8")
    return rep, md


def _spread_word(x):
    return "not measurable" if x < 0.05 else "small" if x < 0.15 else "moderate" if x < 0.3 else "large"


def to_markdown(rep, top=8):
    L = ["# Mid roams: player, champion or matchup?\n",
         f"> {rep['games']} pro games where the mid laned mid. Roams 1:30–14:00 (derived, A11). League average "
         f"**{rep['league_mean_roams']} roams per game** (single games vary by ±{rep['sigma']}). Each part is shrunk "
         "toward 0 by its sample size; 95% intervals (empirical Bayes, slightly narrow). An effect only counts as clear "
         f"when its interval excludes 0 **and** it's at least ±{MIN_EFFECT} roams/game. Association, not proof: team plans and patch "
         "changes aren't controlled.\n",
         "## 1. Which parts matter at all?\n",
         "Spread = how much each kind of effect truly varies, after removing noise.\n",
         "| Part | Spread (roams/game) | Reading |\n|---|---:|---|"]
    names = {"player": "Player", "champion": "Own champion", "opponent": "Lane opponent's champion", "pair": "Specific pair"}
    for f, n in names.items():
        L.append(f"| {n} | {rep['spread'][f]} | {_spread_word(rep['spread'][f])} |")
    ho = rep["heldout_mse"]
    base = ho["era + lane state"]
    L.append("\n**Held-out test** (5-fold, error on games the model didn't see; lower is better):\n")
    L.append("| Model | Error | Improvement over era + lane state |\n|---|---:|---:|")
    for n, v in ho.items():
        L.append(f"| {n} | {v:.4f} | {(base - v) / base:+.1%} |")
    L.append("\nIf adding the lane opponent or the pair doesn't lower the error, the matchup adds no predictive "
             "information beyond who is playing what.\n")
    L.append("## 2. Lane state (gold lead over the lane opponent at 8:00)\n")
    L.append("| Lane state | Games | Effect on roams | 95% CI |\n|---|---:|---:|---|")
    for e in sorted(rep["effects"]["lane"], key=lambda e: ["behind", "even", "ahead"].index(e["level"])):
        L.append(f"| {e['level']} | {e['games']} | {e['effect']:+} | {e['ci95'][0]:+} to {e['ci95'][1]:+} |")

    def table(f, title, extra=None):
        L.append(f"\n## {title}\n")
        items = [e for e in rep["effects"][f] if e["games"] >= 20]
        clear = [e for e in items if e["clear"]]
        L.append(f"{len(clear)} of {len(items)} with ≥20 games are clearly different from average.\n")
        hdr = "| | Games | Effect | 95% CI |" + (f" {extra[0]} |" if extra else "")
        L.append(hdr + "\n|---|---:|---:|---|" + ("---:|" if extra else ""))
        show = clear[:top] + [e for e in clear[::-1][:top] if e not in clear[:top]] if clear else items[:3] + items[-3:]
        for e in sorted(show, key=lambda e: e["effect"]):
            L.append(f"| {e['level']} | {e['games']} | {e['effect']:+} | {e['ci95'][0]:+} to {e['ci95'][1]:+} |"
                     + (f" {extra[1](e)} |" if extra else ""))

    table("player", "3. Players: who roams more or less than their champions would suggest")
    table("champion", "4. Champions (after removing player tendencies)")
    table("opponent", "5. Lane opponent's champion: does facing it change roaming?",
          ("Without lane state", lambda e: f"{e['effect_without_lane_state']:+}"))
    L.append("\n_\"Without lane state\" is the same effect when the gold lead at 8:00 isn't in the model: if it's "
             "bigger there, part of the opponent's effect works through winning or losing lane._")
    pairs = [e for e in rep["effects"]["pair"] if e["clear"]]
    L.append(f"\n## 6. Specific pairs\n\n{len(pairs)} pairs are clearly different from what player, champion and "
             "opponent predict." + ("" if pairs else " Specific pairs can't be separated at this sample size."))
    for e in pairs[:top]:
        L.append(f"- {e['level']}: {e['effect']:+} ({e['ci95'][0]:+} to {e['ci95'][1]:+}, {e['games']} games)")
    d = rep["draft_order"]
    L.append("\n## 7. Draft order: is an opponent's effect stronger when it was picked after our mid?\n")
    L.append("Roams left after player, champion and lane state, split by whether the opponent picked later "
             "(likely counter-pick). Opponents with ≥25 games each way.\n")
    L.append("| Opponent | Picked earlier (n) | Picked later (n) | Difference | 95% CI | Clear |\n|---|---|---|---:|---|---|")
    for x in d:
        L.append(f"| {x['opponent']} | {x['picked_earlier']:+} ({x['n_earlier']}) | {x['picked_later']:+} ({x['n_later']}) | "
                 f"{x['difference']:+} | {x['ci95'][0]:+} to {x['ci95'][1]:+} | {'yes' if x['clear'] else 'no'} |")
    if "team" in rep:
        L.append(f"\n## 8. {rep['team']['name']}: latest games, broken down\n")
        for g in rep["team"]["games"][:6]:
            L.append(f"- **{g['date']} {g['player']} ({g['champion']} vs {g['opponent']}"
                     f"{', opponent picked later' if g['opp_picked_later'] else ''}):** {g['observed']} roams, expected "
                     f"{g['expected']} (league {g['league_average']}). {g['verdict'][0].upper() + g['verdict'][1:]}."
                     + (f" Note: {g['game_specific']}." if g["game_specific"] else "") + " Parts: "
                     + "; ".join(f"{p['part']} {p['effect']:+} [{p['ci95'][0]:+}, {p['ci95'][1]:+}]" for p in g["parts"]))
    return "\n".join(L) + "\n"
