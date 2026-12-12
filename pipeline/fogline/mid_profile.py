"""Mid laner scouting profile: roams (A11), priority (A12) and duo play with the jungler (A13) in one page, with
league baselines and evidence-backed recommendations. Method: docs/mid-analyzer.md.

Per player (all their usable games, any team) and era (all / 2025 / 2026):
  * rates: k/n with a Wilson 95% interval vs the league (every other laned mid in the same era); "notable" only
    when the interval excludes the league rate and n >= MIN_N
  * per-game averages: mean with a 95% interval vs the league mean, same rule
  * recommendations fire only on notable differences and list their evidence and assumptions
Writes generated/profiles/mid-<handle>.md/.json (git-ignored). Needs `fogline mid`, `mid-matchups`, `mid-priority`,
`mid-jungle` to have run.
"""
import json
import math
import re
import statistics
from collections import Counter, defaultdict

from . import db, paths
from .profile import MIN_N, pct, rate

ERAS = {"all": lambda p: True, "2025 (patch 15)": lambda p: p.startswith("15."), "2026 (patch 16)": lambda p: p.startswith("16.")}
WON = ("us", "only us")
LOST = ("them", "only them")


def mean_vs(values, league):
    """Per-game mean with a 95% interval, compared with the league mean."""
    values = [v for v in values if v is not None]
    n = len(values)
    if not n:
        return {"n": 0, "mean": None}
    m = statistics.mean(values)
    se = statistics.pstdev(values) / math.sqrt(n) if n > 1 else 0
    lo, hi = m - 1.96 * se, m + 1.96 * se
    notable = n >= MIN_N and se > 0 and (league < lo or league > hi)
    return {"n": n, "mean": round(m, 2), "ci95": [round(lo, 2), round(hi, 2)], "league": round(league, 2),
            "notable": notable, "direction": None if not notable else ("higher" if m > league else "lower")}


def _rows(con, era_filter):
    ok = db.usable_game_ids(con)
    mids = [dict(r) for r in con.execute("SELECT * FROM mid_game WHERE laning_mid=1") if r["game_id"] in ok and era_filter(r["patch"])]
    gids = {r["game_id"] for r in mids}
    pri = defaultdict(list)
    for r in con.execute("SELECT * FROM mid_priority"):
        if r["game_id"] in gids:
            pri[(r["game_id"], r["player_id"])].append(dict(r))
    fwd = {(r["game_id"], r["player_id"]): dict(r) for r in con.execute("SELECT * FROM mid_forward") if r["game_id"] in gids}
    duo = {(r["game_id"], r["mid_id"]): dict(r) for r in con.execute("SELECT * FROM duo_game") if r["game_id"] in gids}
    roams = defaultdict(list)
    for r in con.execute("SELECT * FROM mid_roams WHERE kind='roam'"):
        if r["game_id"] in gids:
            roams[(r["game_id"], r["player_id"])].append(dict(r))
    for m in mids:
        k = (m["game_id"], m["player_id"])
        m["priority"], m["forward"], m["duo"], m["roam_list"] = pri.get(k, []), fwd.get(k), duo.get(k), roams.get(k, [])
    return mids


def section(rows, league_rows):
    """All metrics for one player's games vs the league's."""
    out = {"games": len(rows), "win": rate(sum(r["won"] for r in rows), len(rows))}
    lr = lambda f: statistics.mean(f(r) for r in league_rows) if league_rows else 0
    # roams (A11)
    out["roams_per_game"] = mean_vs([r["roams"] for r in rows], lr(lambda r: r["roams"]))
    out["roams_pre8"] = mean_vs([r["roams_pre8"] for r in rows], lr(lambda r: r["roams_pre8"]))
    out["rotations_per_game"] = mean_vs([r["rotations"] for r in rows], lr(lambda r: r["rotations"]))
    mine = [x for r in rows for x in r["roam_list"]]
    league = [x for r in league_rows for x in r["roam_list"]]
    kd = lambda xs, f: (sum(1 for x in xs if f(x)), len(xs))
    out["roam_takedown"] = rate(*kd(mine, lambda x: x["outcome"] in ("takedown", "trade")),
                                kd(league, lambda x: x["outcome"] in ("takedown", "trade")))
    out["roam_death"] = rate(*kd(mine, lambda x: x["died"]), kd(league, lambda x: x["died"]))
    dest = Counter("top" if x["half"] == "top" else "bot" for x in mine if "lane" in x["destination"] or "pit" in x["destination"]
                   or "river" in x["destination"])
    out["roam_top_share"] = rate(dest["top"], dest["top"] + dest["bot"],
                                 (sum(1 for x in league if x["half"] == "top"), len(league)))
    out["first_roam"] = statistics.median([r["first_roam_t"] for r in rows if r["first_roam_t"]]) if any(r["first_roam_t"] for r in rows) else None
    out["roam_gold_delta"] = mean_vs([x["gold_delta"] for x in mine], statistics.mean(
        [x["gold_delta"] for x in league if x["gold_delta"] is not None]) if league else 0)
    # priority (A12): races won vs 50%, presence vs league
    for kind in ("drake", "grubs", "herald", "scuttle"):
        races = [p for r in rows for p in r["priority"] if p["objective"] == kind and p["first"] in WON + LOST]
        k = sum(1 for p in races if p["first"] in WON)
        out[f"race_{kind}"] = rate(k, len(races), (1, 2))                 # baseline 50%: one mid vs the other
        came = [p for r in rows for p in r["priority"] if p["objective"] == kind]
        lcame = [p for r in league_rows for p in r["priority"] if p["objective"] == kind]
        out[f"came_{kind}"] = rate(sum(1 for p in came if p["my_arrival"] is not None), len(came),
                                   (sum(1 for p in lcame if p["my_arrival"] is not None), len(lcame)))
    out["forward_vs_opponent"] = mean_vs([r["forward"]["forward_diff_mean"] for r in rows if r["forward"]], 0.0)
    # duo (A13)
    d = [r["duo"] for r in rows if r["duo"]]
    ld = [r["duo"] for r in league_rows if r["duo"]]
    out["duo_trips"] = mean_vs([x["trips"] for x in d], statistics.mean(x["trips"] for x in ld) if ld else 0)
    out["joined_side_ganks"] = rate(sum(x["side_ganks_mid_joined"] for x in d), sum(x["side_ganks"] for x in d),
                                    (sum(x["side_ganks_mid_joined"] for x in ld), sum(x["side_ganks"] for x in ld)))
    w, l_ = sum(x["twovtwo_won"] for x in d), sum(x["twovtwo_lost"] for x in d)
    out["twovtwo"] = rate(w, w + l_, (1, 2))
    # lane (event)
    out["gold_diff10"] = mean_vs([r["gold_diff10"] for r in rows], 0.0)
    champs = defaultdict(list)
    for r in rows:
        champs[r["champion"]].append(r)
    out["champions"] = sorted(([c, len(v), sum(x["won"] for x in v), round(statistics.mean(x["roams"] for x in v), 2)]
                               for c, v in champs.items()), key=lambda x: -x[1])[:8]
    return out


def _habit_note(eff, unit):
    """After-champion player effect (mid_matchups.json): says whether a tendency is the player or their picks."""
    if not eff:
        return ""
    if eff["clear"]:
        return (f" After accounting for champion, lane opponent and side, it's still a personal habit "
                f"({eff['effect']:+.2f} {unit}, 95% CI {eff['ci95'][0]:+.2f} to {eff['ci95'][1]:+.2f}).") if unit != "units" else \
               (f" After accounting for champion, lane opponent and side, it's still a personal habit "
                f"({eff['effect']:+.0f} units, 95% CI {eff['ci95'][0]:+.0f} to {eff['ci95'][1]:+.0f}).")
    fmt = (lambda v: f"{v:+.0f}") if unit == "units" else (lambda v: f"{v:+.2f}")
    return (f" Mostly explained by their champion picks and lane opponents: the player's own effect after accounting for "
            f"those is {fmt(eff['effect'])} {unit} (95% CI {fmt(eff['ci95'][0])} to {fmt(eff['ci95'][1])}), not clearly "
            "different from average.")


def recommendations(s, player_effect=None, habit=None):
    habit = habit or {}
    recs = []

    def add(title, advice, evidence, strong, assumptions):
        recs.append({"title": title, "advice": advice, "evidence": evidence,
                     "strength": "strong" if strong else "moderate", "source": "derived", "assumptions": assumptions})
    r = s["roams_per_game"]
    if r.get("notable"):
        hi = r["direction"] == "higher"
        top = s["roam_top_share"]
        side = None if not top["reportable"] or top["rate"] is None else ("top" if top["rate"] >= 0.6 else "bot" if top["rate"] <= 0.4 else None)
        add("Roams more than most mids" if hi else "Stays in lane more than most mids",
            ("Expect their mid to leave lane " + (f"mostly toward {side} side " if side else "") +
             f"(first roam typically ~{_mmss(s['first_roam'])}). Side lanes: track mid when the wave crashes; your mid "
             "can punish with plates or follow.") if hi else
            "Their mid rarely leaves lane: your jungler can path away from mid, and your mid can roam with less risk of "
            "being matched.",
            f"{r['mean']} roams/game (95% CI {r['ci95'][0]}–{r['ci95'][1]}) vs league {r['league']}, {r['n']} games"
            + (f"; {side} side in {(top['k'] if side == 'top' else top['n'] - top['k'])}/{top['n']} roams "
               f"({(top['rate'] if side == 'top' else 1 - top['rate']):.0%})" if side else ""), r["n"] >= 30, ["A11"])
    if player_effect and player_effect.get("clear"):
        add("Roaming is a personal habit, not just champion picks",
            "This holds across champions: expect the same tendency on whatever they pick.",
            f"Player effect {player_effect['effect']:+} roams/game after removing champion, opponent and lane state "
            f"(95% CI {player_effect['ci95'][0]}–{player_effect['ci95'][1]}, {player_effect['games']} games)", True, ["A11"])
    for kind, label in (("drake", "dragon"), ("grubs", "void grubs"), ("herald", "Rift Herald")):
        x = s[f"race_{kind}"]
        if x.get("notable"):
            first = x["direction"] == "higher"
            add(f"{'Wins' if first else 'Loses'} the race to {label}",
                (f"Their mid gets to {label} first: set up 60–90 s before it spawns or trade the opposite objective."
                 if first else f"Their mid is usually late to {label}: contest it with your mid early."),
                f"First to {label} in {pct(x)} of races (baseline 50%, 95% CI {x['ci'][0]:.0%}–{x['ci'][1]:.0%})",
                x["n"] >= 30, ["A12"])
    f = s["forward_vs_opponent"]
    if f.get("notable"):
        fw = f["direction"] == "higher"
        add("Plays forward in lane" if fw else "Gives up lane space",
            ("Expect early lane pressure; their mid usually has priority to move first." if fw else
             "Their mid stands further back than lane opponents: your mid can take priority and move first to river."),
            f"{f['mean']:+.0f} units vs lane opponents along the mid lane, 1:30–8:00 (95% CI {f['ci95'][0]:+.0f} to "
            f"{f['ci95'][1]:+.0f}, {f['n']} games); further forward goes with lane gold (r = 0.37)."
            + _habit_note(habit.get("forward"), "units"), f["n"] >= 30 and bool(habit.get("forward", {}) and habit["forward"]["clear"]),
            ["A12"])
    d = s["duo_trips"]
    if d.get("notable"):
        more = d["direction"] == "higher"
        add("Plays with the jungler a lot" if more else "Rarely plays with the jungler",
            ("Track mid and jungler together: when their jungler shows in the river, expect the mid nearby." if more
             else "Their mid and jungler rarely move together: 2v2 river fights favour you if your duo moves first."),
            f"{d['mean']} duo trips/game vs league {d['league']} (95% CI {d['ci95'][0]}–{d['ci95'][1]}); 2v2 skirmishes "
            f"won {pct(s['twovtwo'])}." + _habit_note(habit.get("duo_trips"), "trips/game"),
            d["n"] >= 30 and bool(habit.get("duo_trips", {}) and habit["duo_trips"]["clear"]), ["A13"])
    j = s["joined_side_ganks"]
    if j.get("notable"):
        add("Follows the jungler's side-lane ganks" if j["direction"] == "higher" else "Doesn't follow side-lane ganks",
            "Side lanes: when their jungler ganks, expect the mid as well." if j["direction"] == "higher" else
            "Their jungler's top/bot ganks usually come without the mid.",
            f"Joined {pct(j)} of their jungler's top/bot ganks vs league {j['baseline']['rate']:.0%}", j["n"] >= 30,
            ["A13", "A4"])
    return recs


def _mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def build(con, team_name, log=print, team_id=None):
    from . import profile
    tid = team_id or profile.team_id_for(con, team_name)
    effects, more = {}, defaultdict(dict)
    f = paths.OUT / "mid_roam_matchups.json"
    if f.exists():
        effects = {e["level"]: e for e in json.loads(f.read_text())["effects"]["player"]}
    f2 = paths.OUT / "mid_matchups.json"       # after-champion player effects for forward position and duo trips
    if f2.exists():
        for o, a in json.loads(f2.read_text())["outcomes"].items():
            for e in a["effects"]["player"]:
                more[(e["level"] or "").strip()][o] = e
    ids = {r["player_id"]: (r["player_name"] or "").strip() for r in
           con.execute("SELECT DISTINCT player_id, player_name FROM mid_game WHERE team_id=? AND laning_mid=1", (tid,))}
    out_dir = paths.OUT / "profiles"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    rows_by_era = {e: _rows(con, flt) for e, flt in ERAS.items()}
    for pid, handle in ids.items():
        prof = {"player": {"id": pid, "handle": handle, "team": team_name}, "baseline": "every other laned mid in the same era",
                "teams_covered": sorted({r["team_id"] for r in rows_by_era["all"] if r["player_id"] == pid}), "eras": {}}
        for era, rows in rows_by_era.items():
            mine = [r for r in rows if r["player_id"] == pid]
            if len(mine) < MIN_N:
                continue
            league = [r for r in rows if r["player_id"] != pid]
            s = section(mine, league)
            s["recommendations"] = recommendations(s, effects.get(handle) if era == "all" else None,
                                                   more.get(handle) if era == "all" else None)
            prof["eras"][era] = s
        if not prof["eras"]:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", handle.lower()).strip("-")
        (out_dir / f"mid-{slug}.json").write_text(json.dumps(prof, indent=1, default=str), encoding="utf-8")
        (out_dir / f"mid-{slug}.md").write_text(to_markdown(prof), encoding="utf-8")
        written.append(handle)
        log(f"mid profile: {handle} ({', '.join(f'{e} {v['games']}g' for e, v in prof['eras'].items())})")
    return written


def to_markdown(p):
    L = [f"# Mid scouting profile: {p['player']['handle']}\n",
         f"> Baseline = {p['baseline']}. Roams (A11), priority (A12) and duo play (A13) are **derived** from positions; "
         "gold, kills, objectives and spawn times are **event** data. **Notable** = the 95% interval excludes the baseline "
         f"(n ≥ {MIN_N}). Covers all of the player's games, any team. Method: docs/mid-analyzer.md.\n"]
    for era, s in p["eras"].items():
        L.append(f"\n## {era} — {s['games']} games · win {pct(s['win'])}\n")
        if s["recommendations"]:
            L.append("### Recommendations\n")
            for r in s["recommendations"]:
                L.append(f"- **{r['title']}** _({r['strength']}; derived: {', '.join(r['assumptions'])})_ — {r['advice']}  \n  Evidence: {r['evidence']}")
        else:
            L.append("_No notable differences from the league in this era._")

        def mrow(label, x, src):
            if not x.get("n"):
                return f"| {label} | {src} | — | | | |"
            note = f"**notable {x['direction']}**" if x.get("notable") else ""
            fmt = (lambda v: f"{v:+.0f}") if "units" in label else (lambda v: f"{v:.2f}") if "gold" not in label else (lambda v: f"{v:+.0f}")
            return f"| {label} | {src} | {fmt(x['mean'])} | {fmt(x['ci95'][0])} to {fmt(x['ci95'][1])} | {fmt(x['league'])} | {note} |"

        def rrow(label, x, src):
            b = x.get("baseline")
            note = f"**notable {x['direction']}**" if x.get("notable") else ("" if x["reportable"] else "_small n_")
            return (f"| {label} | {src} | {pct(x)} | {x['ci'][0]:.0%} to {x['ci'][1]:.0%} | "
                    f"{'' if not b else f'{b['rate']:.0%}'} | {note} |")
        L.append("\n### Tendencies vs league\n\n| Metric | Source | Player | 95% CI | League | |\n|---|---|---|---|---|---|")
        L.append(mrow("Roams per game", s["roams_per_game"], "derived A11"))
        L.append(mrow("Roams before 8:00", s["roams_pre8"], "derived A11"))
        L.append(rrow("Roams ending in a takedown", s["roam_takedown"], "derived A11"))
        L.append(rrow("Roams ending in a death", s["roam_death"], "derived A11"))
        L.append(rrow("Roams going top side", s["roam_top_share"], "derived A11"))
        L.append(mrow("Lane rotations per game", s["rotations_per_game"], "derived A11"))
        for kind, label in (("drake", "dragon"), ("grubs", "void grubs"), ("herald", "Rift Herald"), ("scuttle", "scuttles")):
            L.append(rrow(f"Came to first {label}", s[f"came_{kind}"], "derived A12"))
            L.append(rrow(f"Won the race to {label} (vs 50%)", s[f"race_{kind}"], "derived A12"))
        L.append(mrow("Forward vs lane opponent (units)", s["forward_vs_opponent"], "derived A12"))
        L.append(mrow("Duo trips with jungler per game", s["duo_trips"], "derived A13"))
        L.append(rrow("Joined jungler's top/bot ganks", s["joined_side_ganks"], "derived A13"))
        L.append(rrow("2v2 skirmishes won (vs 50%)", s["twovtwo"], "derived A13"))
        L.append(mrow("Lane gold diff at 10:00", s["gold_diff10"], "event"))
        L.append(f"\nFirst roam typically at {_mmss(s['first_roam'])}. Champions (games, wins, roams/game): "
                 + ", ".join(f"{c} {g}/{w} ({r})" for c, g, w, r in s["champions"]))
    return "\n".join(L) + "\n"
