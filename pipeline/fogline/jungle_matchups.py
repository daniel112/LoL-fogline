"""Jungle behaviour: player, own champion, or the enemy jungler? Same model as the mid roam breakdown
(roam_matchups.py), applied to four jungle outcomes per game:

  invade          took at least one enemy camp in the first clear          (A2, A3)   0/1
  top_start       started on the top side of the map                       (A2, A3)   0/1
  early_gank      ganked before finishing the first clear                  (A3, A4)   0/1
  ganks_pre8      ganks before 8:00                                        (A4)       count

outcome = league mean + era + map side + player + own champion + enemy jungler's champion + specific pair
Era and side are estimated directly; the rest are shrunk by sample size. No lane-state term: these choices happen
before 8:00, so gold at 8:00 would be a result, not a cause. Pathing outcomes only use games with dense jungler
positions (PATH_OK). Checks: spread of each kind of effect, held-out prediction, draft order (enemy jungler picked
later). Everything is DERIVED; association, not proof.
"""
import json
import math
import random
import statistics
from collections import defaultdict

from . import db, paths
from .profile import PATH_OK
from .roam_matchups import fit, predict

FACTORS = ["player", "champion", "opponent", "pair"]
FIXED = ["era", "side"]
MIN_EFFECT = {"invade": 0.05, "top_start": 0.05, "early_gank": 0.05, "ganks_pre8": 0.1}   # 5 points / 0.1 ganks
OUTCOMES = {
    "invade": ("Invades in the first clear", ["A2", "A3"], True),
    "top_start": ("Starts top side", ["A2", "A3"], True),
    "early_gank": ("Ganks before finishing the first clear", ["A3", "A4"], True),
    "ganks_pre8": ("Ganks before 8:00", ["A4"], False),
}
SEED = 11


def load(con):
    ok = db.usable_game_ids(con)
    seq = defaultdict(dict)
    for d in con.execute("SELECT game_id, team_id, champion, seq FROM draft WHERE action='pick'"):
        seq[d["game_id"]][(d["team_id"], d["champion"])] = d["seq"]
    jg = {(r["game_id"], r["team_id"]): dict(r) for r in con.execute("SELECT * FROM jg_game") if r["game_id"] in ok}
    rows = []
    for (gid, tid), r in jg.items():
        o = jg.get((gid, r["opp_team_id"]))
        if not o:
            continue
        a, b = seq[gid].get((tid, r["champion"])), seq[gid].get((o["team_id"], o["champion"]))
        rows.append({"game_id": gid, "player": r["player_id"], "player_name": (r["player_name"] or "").strip(),
                     "team_id": tid, "champion": r["champion"], "opponent": o["champion"],
                     "pair": f"{r['champion']} vs {o['champion']}", "era": r["patch"].split(".")[0], "side": r["side"],
                     "path_ok": r["path_confidence"] in PATH_OK, "date": r["game_date"],
                     "opp_picked_later": None if a is None or b is None else int(b > a),
                     "invade": int((r["enemy_camps_first_clear"] or 0) >= 1),
                     "top_start": None if not r["start_half"] else int(r["start_half"] == "top"),
                     "early_gank": int("GANK" in (r["first_clear"] or "")),
                     "ganks_pre8": r["ganks_pre_8"] or 0})
    return rows


def interval(model, f, level, n):
    mu, eff, k, tau, sigma = model
    v = eff[f].get(level, 0.0)
    if f in FIXED:
        sd = sigma / math.sqrt(max(n, 1))
    else:
        t = tau.get(f, 0.0)
        sd = math.sqrt(1 / (n / sigma ** 2 + 1 / t ** 2)) if t > 1e-6 else 0.0
    return v - 1.96 * sd, v + 1.96 * sd


def heldout(rows, folds=5):
    rng = random.Random(SEED)
    games = sorted({r["game_id"] for r in rows})
    rng.shuffle(games)
    fold = {g: i % folds for i, g in enumerate(games)}
    specs = {"era + side": [], "+ player + champion": ["player", "champion"],
             "+ opponent": ["player", "champion", "opponent"], "+ specific pair": FACTORS}
    out = {}
    for name, facs in specs.items():
        se = []
        for k_ in range(folds):
            train = [r for r in rows if fold[r["game_id"]] != k_]
            test = [r for r in rows if fold[r["game_id"]] == k_]
            m = fit(train, facs, FIXED, iters=12)
            se += [(r["y"] - predict(m, r, facs, FIXED)) ** 2 for r in test]
        out[name] = statistics.mean(se)
    return out


def analyse(rows, outcome, outcomes=None, min_effect=None):
    """Generic: `outcomes`/`min_effect` default to the jungle ones; mid_matchups passes its own."""
    outcomes, min_effect = outcomes or OUTCOMES, min_effect or MIN_EFFECT
    MIN = min_effect
    label, assumptions, needs_path = outcomes[outcome][:3]
    data = [{**r, "y": r[outcome]} for r in rows if r[outcome] is not None and (r["path_ok"] or not needs_path)]
    model = fit(data, FACTORS, FIXED)
    mu, eff, k, tau, sigma = model
    n_by = {f: defaultdict(int) for f in FACTORS + FIXED}
    for r in data:
        for f in FACTORS + FIXED:
            n_by[f][r[f]] += 1
    names = {r["player"]: r["player_name"] for r in data}
    tables = {}
    for f in FACTORS + FIXED:
        items = []
        for lvl, v in eff[f].items():
            lo, hi = interval(model, f, lvl, n_by[f][lvl])
            measurable = f in FIXED or tau.get(f, 0) >= MIN[outcome] / 2
            items.append({"level": names.get(lvl, lvl) if f == "player" else lvl, **({"id": lvl} if f == "player" else {}),
                          "games": n_by[f][lvl],
                          "effect": round(v, 3), "ci95": [round(lo, 3), round(hi, 3)],
                          "clear": measurable and (lo > 0 or hi < 0) and abs(v) >= MIN[outcome]})
        tables[f] = sorted(items, key=lambda x: x["effect"])
    # draft order: what's left after era, side, player and champion, by whether the enemy jungler picked later
    by = defaultdict(lambda: {0: [], 1: []})
    for r in data:
        if r["opp_picked_later"] is not None:
            part = r["y"] - mu - sum(eff[g][r[g]] for g in ("era", "side", "player", "champion"))
            by[r["opponent"]][r["opp_picked_later"]].append(part)
    draft = []
    for opp, d in by.items():
        if len(d[0]) >= 25 and len(d[1]) >= 25:
            m0, m1 = statistics.mean(d[0]), statistics.mean(d[1])
            se = math.sqrt(statistics.pvariance(d[0]) / len(d[0]) + statistics.pvariance(d[1]) / len(d[1]))
            draft.append({"opponent": opp, "n_earlier": len(d[0]), "n_later": len(d[1]), "difference": round(m1 - m0, 3),
                          "ci95": [round(m1 - m0 - 1.96 * se, 3), round(m1 - m0 + 1.96 * se, 3)],
                          "clear": abs(m1 - m0) > 1.96 * se and abs(m1 - m0) >= MIN[outcome]})
    return {"label": label, "assumptions": assumptions, "games": len(data), "mean": round(mu, 3), "sigma": round(sigma, 3),
            "spread": {f: round(tau.get(f, 0), 3) for f in FACTORS}, "heldout_mse": {n: round(v, 4) for n, v in heldout(data).items()},
            "effects": tables, "draft_order": sorted(draft, key=lambda x: x["difference"])}


def build(con, team_name=None, log=print):
    rows = load(con)
    rep = {"jungler_games": len(rows), "outcomes": {}}
    for o in OUTCOMES:
        log(f"jungle matchups: {o}")
        rep["outcomes"][o] = analyse(rows, o)
    if team_name:
        from . import profile
        tid = profile.team_id_for(con, team_name)
        mine = {r["player_name"] for r in rows if r["team_id"] == tid}
        rep["team"] = {"name": team_name, "players": {
            p: {o: next((e for e in rep["outcomes"][o]["effects"]["player"] if e["level"] == p), None) for o in OUTCOMES}
            for p in mine}}
    (paths.OUT / "jungle_matchups.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = to_markdown(rep)
    (paths.OUT / "jungle_matchups.md").write_text(md, encoding="utf-8")
    return rep, md


COUNT_OUTCOMES = {"ganks_pre8"}     # shown as numbers; everything else as percentage points


def _fmt(o, v):
    if o in COUNT_OUTCOMES:
        return f"{v:+.0f}" if abs(v) >= 20 else f"{v:+.2f}"
    return f"{v:+.0%}"


def to_markdown(rep, top=5, outcomes=None, title="Jungle behaviour: player, champion or the enemy jungler?",
                opp="enemy jungler", games_key="jungler_games"):
    outcomes = outcomes or OUTCOMES
    L = [f"# {title}\n",
         f"> {rep[games_key]} games. Each behaviour is split into era, map side, player, own champion, "
         f"{opp}'s champion and specific pair (shrunk by sample size, 95% intervals). An effect is clear only if "
         "its interval excludes 0, it's at least 5 points (0.1 ganks), and that kind of effect is measurable at all. "
         "Derived (assumptions per row); association, not proof.\n"]
    L.append(f"## Which parts matter?\n\n| Behaviour | Games | League | Player | Own champion | {opp.capitalize()} | Pair | "
             f"Held-out: + player & champion | + {opp} | + pair |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for o, a in rep["outcomes"].items():
        ho = a["heldout_mse"]
        base = ho["era + side"]
        imp = lambda n: f"{(base - ho[n]) / base:+.1%}"
        mean = f"{a['mean']:.2f}" if o in COUNT_OUTCOMES else f"{a['mean']:.0%}"
        sp = a["spread"]
        L.append(f"| {a['label']} ({', '.join(a['assumptions'])}) | {a['games']} | {mean} | {_fmt(o, sp['player'])} | "
                 f"{_fmt(o, sp['champion'])} | {_fmt(o, sp['opponent'])} | {_fmt(o, sp['pair'])} | {imp('+ player + champion')} | "
                 f"{imp('+ opponent')} | {imp('+ specific pair')} |")
    L.append("\nSpread = how much each kind of effect truly varies (± around the league). Held-out = improvement in "
             f"prediction error on unseen games; if adding the {opp} or the pair doesn't help, the matchup doesn't "
             "change that behaviour measurably.\n")
    for o, a in rep["outcomes"].items():
        L.append(f"## {a['label']}\n")
        ho = a["heldout_mse"]
        adds = {"opponent": ho["+ opponent"] < ho["+ player + champion"] * 0.998,
                "pair": ho["+ specific pair"] < ho["+ opponent"] * 0.998}
        for f, title in (("champion", "Own champion"), ("opponent", f"{opp.capitalize()}'s champion"), ("player", "Player"),
                         ("pair", "Specific pair")):
            clear = [e for e in a["effects"][f] if e["clear"]]
            tested = sum(1 for e in a["effects"][f] if e["games"] >= 10)
            chance = f"{tested} with ≥10 games tested; ~{0.05 * tested:.0f} would look clear by chance"
            weak = f in adds and clear and not adds[f]
            if clear:
                lo, hi = [e for e in clear if e["effect"] < 0][:top], [e for e in clear if e["effect"] > 0][-top:]
                L.append(f"- **{title}** ({len(clear)} clear; {chance}): " + "; ".join(
                    f"{e['level']} {_fmt(o, e['effect'])} ({e['games']}g)" for e in lo + hi)
                    + (" — **weak**: adding this doesn't improve prediction on unseen games" if weak else "")
                    + (" — **at chance level**: treat as noise" if len(clear) <= 0.05 * tested else ""))
            else:
                L.append(f"- **{title}**: none clearly different ({chance})")
        d = [x for x in a["draft_order"] if x["clear"]]
        L.append(f"- **{opp.capitalize()} picked later**: " + ("; ".join(
            f"vs {x['opponent']} {_fmt(o, x['difference'])} ({x['ci95'][0]:+.2f} to {x['ci95'][1]:+.2f})" for x in d)
            if d else f"no clear effect ({len(a['draft_order'])} champions with ≥25 games each way)")
            + (f" — {len(a['draft_order'])} champions tested, ~{0.05 * len(a['draft_order']):.1f} expected by chance: treat a "
               "single hit as unconfirmed" if d else ""))
        L.append("")
    if "team" in rep:
        L.append(f"## {rep['team']['name']}: personal habits (after champion, {opp} and side)\n")
        for p, eff in rep["team"]["players"].items():
            parts = []
            for o, e in eff.items():
                if e:
                    parts.append(f"{outcomes[o][0].lower()} {_fmt(o, e['effect'])} [{_fmt(o, e['ci95'][0])}, "
                                 f"{_fmt(o, e['ci95'][1])}]{' **clear**' if e['clear'] else ''}")
            L.append(f"- **{p}**: " + "; ".join(parts))
    return "\n".join(L) + "\n"
