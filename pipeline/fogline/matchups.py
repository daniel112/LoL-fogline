"""Lane matchups, counter-pick effect and bot-lane duo synergy, judged on lane gold at 10:00.

Why gold at 10:00 and not win rate: telling a 60% matchup from a 50% one needs ~200 games of that exact pair;
a 300-gold lane edge needs ~15-20 (lane gold diff at 10:00 has an SD of ~380-470). It measures the laning phase
only, not who wins the game.

Model (per role, per scope):
  * champion lane strength  s_c = average gold diff at 10:00 of champion c in that role, vs anyone,
    shrunk toward 0 by its sample size.
  * expected matchup A vs B = s_A - s_B (additive: no special interaction).
  * matchup effect = observed mean - expected, shrunk toward 0 (empirical Bayes: the shrinkage strength comes
    from how much matchup effects actually vary beyond noise). Estimate = expected + shrunk effect.
  * interval: approximate 95% posterior interval. Confidence label from games played + whether the interval
    excludes 0.
Duo synergy: same idea on the bot-lane pair (bot + support gold vs enemy bot + support).
Sources: gold and draft order are GRID events; roles are inferred (A1, 99% measured agreement).
Not controlled: player skill (good players pick what they're good at), patch changes inside a scope, and
selection (teams counter-pick when they expect to win lane).
"""
import json
import math
import statistics
from collections import defaultdict

from . import db, paths, profile

ROLES = ["Top", "Jungle", "Mid", "Bot", "Support"]
T = 600            # 10:00
MAX_STALE = 30     # snapshot must be within 30 s of 10:00
SCOPES = {"all": lambda p: True, "2026 (patch 16)": lambda p: p.startswith("16.")}


def lane_rows(con):
    """One row per usable game: champions, roles, gold at 10:00, draft order, result."""
    ok = db.usable_game_ids(con)
    gold = {}
    for r in con.execute(f"""SELECT s.game_id, s.player_id, s.gold_total, s.t FROM snapshots s
                            JOIN (SELECT game_id, player_id, MAX(t) mt FROM snapshots WHERE t <= {T} GROUP BY 1, 2) m
                            ON s.game_id = m.game_id AND s.player_id = m.player_id AND s.t = m.mt"""):
        if r["t"] >= T - MAX_STALE:
            gold[(r["game_id"], r["player_id"])] = r["gold_total"]
    games = []
    for g in con.execute("SELECT game_id, patch, winner_team_id, blue_team_id, red_team_id FROM games"):
        if g["game_id"] not in ok:
            continue
        parts = con.execute("SELECT player_id, team_id, role, champion FROM participants WHERE game_id=?", (g["game_id"],)).fetchall()
        seq = {(d["team_id"], d["champion"]): d["seq"] for d in
               con.execute("SELECT team_id, champion, seq FROM draft WHERE game_id=? AND action='pick'", (g["game_id"],))}
        teams = {}
        for p in parts:
            teams.setdefault(p["team_id"], {})[p["role"]] = {
                "champ": p["champion"], "gold": gold.get((g["game_id"], p["player_id"])), "seq": seq.get((p["team_id"], p["champion"]))}
        if len(teams) != 2 or any(len(v) != 5 for v in teams.values()):
            continue
        games.append({"game_id": g["game_id"], "patch": g["patch"], "winner": g["winner_team_id"], "teams": teams})
    return games


def _shrink_mean(vals, k):
    n = len(vals)
    return (sum(vals) / (n + k)) if n else 0.0


def analyse_role(games, role):
    obs = []   # (champA, champB, diff from A's view, A picked after B, A won)
    for g in games:
        (ta, a), (tb, b) = g["teams"].items()
        x, y = a[role], b[role]
        if x["gold"] is None or y["gold"] is None:
            continue
        d = x["gold"] - y["gold"]
        cp = None if x["seq"] is None or y["seq"] is None else x["seq"] > y["seq"]
        obs.append((x["champ"], y["champ"], d, cp, g["winner"] == ta))
    if not obs:
        return None
    diffs = [o[2] for o in obs]
    sigma = statistics.pstdev(diffs) or 1.0
    # champion strength: every game counts for both champions (A: +d, B: -d)
    per_champ = defaultdict(list)
    for a, b, d, *_ in obs:
        per_champ[a].append(d)
        per_champ[b].append(-d)
    # shrinkage for champion strength: k = sigma^2 / tau_c^2 (method of moments)
    means = [(statistics.mean(v), len(v)) for v in per_champ.values() if len(v) >= 5]
    tau2_c = max(statistics.pvariance([m for m, _ in means]) - statistics.mean([sigma ** 2 / n for _, n in means]), 1.0) if len(means) > 2 else 1.0
    k_c = sigma ** 2 / tau2_c
    strength = {c: _shrink_mean(v, k_c) for c, v in per_champ.items()}
    strength_sd = {c: sigma / math.sqrt(len(v) + k_c) for c, v in per_champ.items()}
    # matchup residuals, oriented alphabetically
    pair = defaultdict(list)
    for a, b, d, cp, won in obs:
        key, sign = ((a, b), 1) if a <= b else ((b, a), -1)
        pair[key].append((sign * d, cp if sign == 1 else (None if cp is None else not cp), won if sign == 1 else not won))
    resid_means = []
    for (a, b), v in pair.items():
        if len(v) >= 5 and a != b:
            exp = strength[a] - strength[b]
            resid_means.append((statistics.mean(x[0] for x in v) - exp, len(v)))
    if len(resid_means) > 2:
        tau2_m = max(statistics.pvariance([m for m, _ in resid_means]) - statistics.mean([sigma ** 2 / n for _, n in resid_means]), 1.0)
    else:
        tau2_m = 1.0
    k_m = sigma ** 2 / tau2_m
    rows = []
    for (a, b), v in pair.items():
        if a == b:
            continue
        n = len(v)
        exp = strength[a] - strength[b]
        obs_mean = statistics.mean(x[0] for x in v)
        effect = n / (n + k_m) * (obs_mean - exp)
        est = exp + effect
        eff_sd = math.sqrt(1 / (n / sigma ** 2 + 1 / tau2_m))          # uncertainty of the matchup-specific part
        tot_sd = math.sqrt(eff_sd ** 2 + strength_sd[a] ** 2 + strength_sd[b] ** 2)   # + uncertainty of both strengths
        lo, hi = est - 1.96 * tot_sd, est + 1.96 * tot_sd
        elo, ehi = effect - 1.96 * eff_sd, effect + 1.96 * eff_sd
        wins = sum(1 for x in v if x[2])
        conf = ("High" if n >= 20 and (lo > 0 or hi < 0) else
                "Medium" if n >= 10 and (lo > 0 or hi < 0) else "Low")
        counter = n >= 10 and (elo > 0 or ehi < 0)
        if est < 0:   # orient so the favoured champion is first
            a2, b2, est, exp, effect, lo, hi, obs_mean, wins = b, a, -est, -exp, -effect, -hi, -lo, -obs_mean, n - wins
            elo, ehi = -ehi, -elo
        else:
            a2, b2 = a, b
        rows.append({"favoured": a2, "against": b2, "games": n, "estimate_gold10": round(est), "ci95": [round(lo), round(hi)],
                     "observed_mean": round(obs_mean), "expected_from_strength": round(exp), "matchup_specific": round(effect),
                     "matchup_specific_ci95": [round(elo), round(ehi)], "specific_counter": counter,
                     "wins_favoured": wins, "confidence": conf})
    rows.sort(key=lambda r: (-{"High": 2, "Medium": 1, "Low": 0}[r["confidence"]], -r["estimate_gold10"]))
    # counter-pick effect: picking after your lane opponent (draft order is a fact)
    cp_d = [d for _, _, d, cp, _ in obs if cp is True] + [-d for _, _, d, cp, _ in obs if cp is False]
    cp_w = [w for *_, cp, w in obs if cp is True] + [not w for *_, cp, w in obs if cp is False]
    cp_mean = statistics.mean(cp_d) if cp_d else None
    cp_se = sigma / math.sqrt(len(cp_d)) if cp_d else None
    champs = sorted(({"champion": c, "games": len(v), "gold10": round(strength[c]),
                      "ci95": [round(strength[c] - 1.96 * strength_sd[c]), round(strength[c] + 1.96 * strength_sd[c])]}
                     for c, v in per_champ.items()), key=lambda x: -x["gold10"])
    return {"games": len(obs), "sigma": round(sigma), "k_champion": round(k_c, 1), "k_matchup": round(k_m, 1),
            "champion_spread_gold10": round(math.sqrt(tau2_c)), "matchup_spread_gold10": round(math.sqrt(tau2_m)),
            "champions_used_for_spread": len(means), "pairs_used_for_spread": len(resid_means),
            "counter_pick": {"games": len(cp_d), "gold10_mean": None if cp_mean is None else round(cp_mean),
                             "ci95": None if cp_mean is None else [round(cp_mean - 1.96 * cp_se), round(cp_mean + 1.96 * cp_se)],
                             "win": profile.rate(sum(cp_w), len(cp_w))},
            "champion_strength": champs, "matchups": rows}


def analyse_duos(games):
    obs = []   # (bot, sup, enemy bot, enemy sup, duo gold diff, won)
    for g in games:
        (ta, a), (tb, b) = g["teams"].items()
        vals = [a["Bot"]["gold"], a["Support"]["gold"], b["Bot"]["gold"], b["Support"]["gold"]]
        if None in vals:
            continue
        d = vals[0] + vals[1] - vals[2] - vals[3]
        obs.append(((a["Bot"]["champ"], a["Support"]["champ"]), d, g["winner"] == ta))
        obs.append(((b["Bot"]["champ"], b["Support"]["champ"]), -d, g["winner"] == tb))
    sigma = statistics.pstdev([o[1] for o in obs]) or 1.0
    by_bot, by_sup, by_duo = defaultdict(list), defaultdict(list), defaultdict(list)
    for (bot, sup), d, w in obs:
        by_bot[bot].append(d)
        by_sup[sup].append(d)
        by_duo[(bot, sup)].append((d, w))

    def k_for(groups):
        ms = [(statistics.mean(v), len(v)) for v in groups.values() if len(v) >= 5]
        if len(ms) < 3:
            return 50.0
        t2 = max(statistics.pvariance([m for m, _ in ms]) - statistics.mean([sigma ** 2 / n for _, n in ms]), 1.0)
        return sigma ** 2 / t2
    kb, ks = k_for(by_bot), k_for(by_sup)
    sb = {c: _shrink_mean(v, kb) for c, v in by_bot.items()}
    ss = {c: _shrink_mean(v, ks) for c, v in by_sup.items()}
    resid = [(statistics.mean(x[0] for x in v) - sb[b] - ss[s], len(v)) for (b, s), v in by_duo.items() if len(v) >= 5]
    t2 = max(statistics.pvariance([m for m, _ in resid]) - statistics.mean([sigma ** 2 / n for _, n in resid]), 1.0) if len(resid) > 2 else 1.0
    k = sigma ** 2 / t2
    rows = []
    for (b, s), v in by_duo.items():
        n = len(v)
        exp = sb[b] + ss[s]
        obs_mean = statistics.mean(x[0] for x in v)
        syn = n / (n + k) * (obs_mean - exp)
        sd = math.sqrt(1 / (n / sigma ** 2 + 1 / t2)) if t2 > 1 else sigma / math.sqrt(n)
        lo, hi = syn - 1.96 * sd, syn + 1.96 * sd
        conf = "High" if n >= 20 and (lo > 0 or hi < 0) else "Medium" if n >= 10 and (lo > 0 or hi < 0) else "Low"
        rows.append({"bot": b, "support": s, "games": n, "duo_gold10_mean": round(obs_mean), "expected_from_champions": round(exp),
                     "synergy_gold10": round(syn), "synergy_ci95": [round(lo), round(hi)],
                     "win": profile.rate(sum(1 for x in v if x[1]), n), "confidence": conf})
    rows.sort(key=lambda r: (-{"High": 2, "Medium": 1, "Low": 0}[r["confidence"]], -r["synergy_gold10"]))
    return {"duo_games": len(obs), "sigma": round(sigma), "k_synergy": round(k, 1), "synergy_spread_gold10": round(math.sqrt(t2)),
            "duos": rows}


def agreement(pro, sq, min_games=20):
    """Do champions that win lane in solo queue also win lane in pro? Pearson r of lane strength per role."""
    out = {}
    for role in ROLES:
        a, b = pro["roles"].get(role), sq["roles"].get(role)
        if not a or not b:
            continue
        pa = {c["champion"]: c["gold10"] for c in a["champion_strength"] if c["games"] >= min_games}
        pb = {c["champion"]: c["gold10"] for c in b["champion_strength"] if c["games"] >= min_games}
        common = sorted(set(pa) & set(pb))
        if len(common) < 5:
            out[role] = {"champions": len(common), "r": None}
            continue
        x, y = [pa[c] for c in common], [pb[c] for c in common]
        if len(set(x)) < 2 or len(set(y)) < 2:
            # all strengths shrunk to the same value: one source shows no measurable champion differences in this role
            out[role] = {"champions": len(common), "r": None, "note": "no measurable champion differences in one source"}
            continue
        r = statistics.correlation(x, y)
        n = len(common)
        ci = None
        if n > 3 and abs(r) < 1:      # Fisher z interval: with ~10 champions it is wide
            z, se = math.atanh(r), 1 / math.sqrt(n - 3)
            ci = [round(math.tanh(z - 1.96 * se), 2), round(math.tanh(z + 1.96 * se), 2)]
        out[role] = {"champions": n, "r": round(r, 2), "ci95": ci,
                     "clearly_positive": bool(ci and ci[0] > 0)}
    return out


def build(con):
    from . import soloq
    games = lane_rows(con)
    rep = {"generated_from_games": len(games), "measure": "gold difference vs lane opponent at 10:00",
           "sources": "gold and draft order: GRID events; roles: derived (A1)", "scopes": {}}
    for name, f in SCOPES.items():
        gs = [g for g in games if f(g["patch"])]
        patches = sorted({g["patch"] for g in gs}, key=lambda p: [int(x) for x in p.split(".")])
        rep["scopes"][name] = {"games": len(gs), "patches": [patches[0], patches[-1]] if patches else None,
                               "roles": {r: analyse_role(gs, r) for r in ROLES}, "duos": analyse_duos(gs)}
    sq = soloq.load_games()
    if sq:
        patches = sorted({g["patch"] for g in sq}, key=lambda p: [int(x) for x in p.split(".")])
        name = f"solo queue Diamond+ ({', '.join(sorted({g['platform'] for g in sq}))})"
        rep["scopes"][name] = {"games": len(sq), "patches": [patches[0], patches[-1]], "source": "Riot API (solo queue)",
                               "roles": {r: analyse_role(sq, r) for r in ROLES}, "duos": analyse_duos(sq)}
        rep["soloq_vs_pro"] = {"pro_scope": "2026 (patch 16)",
                               "by_role": agreement(rep["scopes"]["2026 (patch 16)"], rep["scopes"][name])}
    out = paths.OUT / "drafts"
    out.mkdir(parents=True, exist_ok=True)
    (out / "matchups.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    md = to_markdown(rep)
    (out / "matchups.md").write_text(md, encoding="utf-8")
    return rep, md


def _spread_word(x):
    return "not measurable (indistinguishable from noise)" if x < 20 else "small" if x < 60 else "moderate" if x < 120 else "large"


def to_markdown(rep, top=6):
    L = ["# Lane matchups, counter-picks and bot-lane duos\n",
         f"> Measured on **lane gold difference at 10:00** (laning phase only, not the game result), from "
         f"{rep['generated_from_games']} usable pro games. Gold and draft order are GRID events; roles are inferred (A1). "
         "Two different questions are kept apart: **lane strength** (does this champion win lane against most opponents?) "
         "and **specific counters** (does A beat B by more than their general strengths predict?). Estimates are shrunk "
         "toward what the data supports, so few-game results can't look extreme. Not controlled: player skill and pick "
         "selection (teams pick what they expect to win with), and patch changes inside a scope. Winning lane is not "
         "winning the game: compare the gold columns with the win columns.\n"]
    if rep.get("soloq_vs_pro"):
        L.append("\n## Does solo queue transfer to pro?\n\nCorrelation of champion lane strength (gold @10) between solo queue and "
                 f"pro {rep['soloq_vs_pro']['pro_scope']}, champions with ≥20 games in both. r near 1 = solo queue ranks "
                 "champions the same way; near 0 = it doesn't carry over. Use solo-queue counters for pro drafts only "
                 "where r is clearly positive (95% interval above 0).\n\n| Role | Champions compared | r | 95% CI | Clearly positive |\n|---|---:|---:|---|---|")
        for role, a in rep["soloq_vs_pro"]["by_role"].items():
            if a["r"] is None:
                L.append(f"| {role} | {a['champions']} | {a.get('note') or 'too few'} | | |")
            else:
                ci = a.get("ci95")
                L.append(f"| {role} | {a['champions']} | {a['r']} | {'' if not ci else f'{ci[0]} to {ci[1]}'} | "
                         f"{'yes' if a.get('clearly_positive') else 'no'} |")
    for name, sc in rep["scopes"].items():
        L.append(f"\n## {name} — {sc['games']} games, patches {sc['patches'][0]}–{sc['patches'][1]}\n")
        if sc.get("source"):
            L.append(f"_Source: {sc['source']}. Not pro play: no draft order, different skill and coordination._\n")
        L.append("### How much does the pick matter for lane gold?\n\n"
                 "Spread = standard deviation of the *true* effects after removing noise (single games vary by ±σ).\n\n"
                 "| Role | σ single game | Champion lane strength spread | Matchup-specific spread (counters) |\n|---|---:|---|---|")
        flaky = []
        for role, r in sc["roles"].items():
            if r:
                L.append(f"| {role} | ±{r['sigma']} | {r['champion_spread_gold10']} g — {_spread_word(r['champion_spread_gold10'])} "
                         f"(from {r['champions_used_for_spread']} champions) | {r['matchup_spread_gold10']} g — "
                         f"{_spread_word(r['matchup_spread_gold10'])} (from {r['pairs_used_for_spread']} pairs with ≥5 games) |")
                if r["pairs_used_for_spread"] < 30 and r["matchup_spread_gold10"] >= 20:
                    flaky.append(role)
        d = sc["duos"]
        if flaky:
            flaky_note = ("\n_Spread estimates from fewer than 30 pairs are unstable — treat the matchup spread for "
                          + ", ".join(flaky) + " as a rough indication only._")
        else:
            flaky_note = ""
        L.append(f"| Bot-lane duo synergy | ±{d['sigma']} | — | {d['synergy_spread_gold10']} g — {_spread_word(d['synergy_spread_gold10'])} |")
        if flaky_note:
            L.append(flaky_note)
        L.append("\n### Does counter-picking pay off? (picked after the lane opponent — draft order is a fact)\n\n"
                 "| Role | Games | Gold @10 for the later picker | 95% CI | Win rate |\n|---|---:|---:|---|---|")
        for role, r in sc["roles"].items():
            if r:
                cp = r["counter_pick"]
                if not cp["games"]:
                    L.append(f"| {role} | — | no pick order in this source | | |")
                    continue
                L.append(f"| {role} | {cp['games']} | {cp['gold10_mean']:+} | {cp['ci95'][0]:+} to {cp['ci95'][1]:+} | {profile.pct(cp['win'])} |")
        L.append("\n### Lane strength: champions that win (or lose) lane against most opponents\n\n"
                 "Only champions with ≥20 games whose 95% interval excludes 0.\n")
        for role, r in sc["roles"].items():
            if not r:
                continue
            strong = [c for c in r["champion_strength"] if c["games"] >= 20 and (c["ci95"][0] > 0 or c["ci95"][1] < 0)]
            if not strong:
                L.append(f"- **{role}:** none clear")
                continue
            ups = [c for c in strong if c["gold10"] > 0][:top]
            downs = [c for c in strong if c["gold10"] < 0][-top:]
            L.append(f"- **{role}:** wins lane — " + (", ".join(f"{c['champion']} {c['gold10']:+} ({c['games']}g)" for c in ups) or "none")
                     + "; loses lane — " + (", ".join(f"{c['champion']} {c['gold10']:+} ({c['games']}g)" for c in downs) or "none"))
        L.append("\n### Specific counters (beyond general lane strength)\n\n"
                 "A pair qualifies only with ≥10 games and a matchup-specific 95% interval that excludes 0.\n")
        any_c = False
        for role, r in sc["roles"].items():
            if not r:
                continue
            cs = sorted([m for m in r["matchups"] if m["specific_counter"]], key=lambda m: -abs(m["matchup_specific"]))
            if not cs:
                continue
            any_c = True
            L.append(f"**{role}**\n\n| Favoured | Against | Games | Total gold @10 | of which matchup-specific | specific 95% CI | Favoured won |\n|---|---|---:|---:|---:|---|---|")
            for m in cs[:top]:
                L.append(f"| {m['favoured']} | {m['against']} | {m['games']} | +{m['estimate_gold10']} | {m['matchup_specific']:+} | "
                         f"{m['matchup_specific_ci95'][0]:+} to {m['matchup_specific_ci95'][1]:+} | {m['wins_favoured']}/{m['games']} |")
            L.append("")
        if not any_c:
            L.append("None. In this scope the data can't separate specific counters from general lane strength.")
        found = [x for x in d["duos"] if x["confidence"] != "Low"]
        L.append(f"\n### Bot-lane duos: synergy beyond the two champions ({len(found)} of {len(d['duos'])} duos clear)\n")
        if not found:
            L.append("No duo shows synergy beyond what the two champions do separately. Most played duos, for reference:\n")
            found = sorted(d["duos"], key=lambda x: -x["games"])[:top]
        L.append("| Bot | Support | Games | Duo gold @10 | Expected from champions | Synergy | 95% CI | Win rate |\n|---|---|---:|---:|---:|---:|---|---|")
        for x in found[:top]:
            L.append(f"| {x['bot']} | {x['support']} | {x['games']} | {x['duo_gold10_mean']:+} | {x['expected_from_champions']:+} | "
                     f"{x['synergy_gold10']:+} | {x['synergy_ci95'][0]:+} to {x['synergy_ci95'][1]:+} | {profile.pct(x['win'])} |")
        L.append("\nEvery pair's estimate (with interval and confidence) is in `matchups.json` for lookups.")
    return "\n".join(L) + "\n"
