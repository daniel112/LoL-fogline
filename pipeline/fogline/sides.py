"""Side win rates and candidate explanations for a side gap.

1. team_game: one row per team per game with side, result and candidate factors, each either an
   EVENT (draft order, gold, objectives: recorded by GRID) or DERIVED (jungle behaviour: assumptions A2-A5).
2. For each factor we ask two questions; a factor can only explain a side gap if both are yes:
     a) does it happen more on one side?          (Fisher exact test, factor x side)
     b) does it go with winning?                  (Fisher exact test, factor x result)
   and estimate how much of the gap it accounts for: re-weight one side's games to the other side's factor mix
   (averaged over both directions). This is association, not proof: opponent strength, patch and roster
   changes can produce the same pattern, and testing many factors produces some false positives.
Writes generated/sides/<team>.md/.json (git-ignored).
"""
import json
import math
import re
from collections import defaultdict

from . import db, paths, profile

ROLES = ["Top", "Jungle", "Mid", "Bot", "Support"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS team_game (
  game_id TEXT, team_id TEXT, opp_team_id TEXT, side TEXT, won INT, patch TEXT, game_date TEXT,
  factors TEXT, PRIMARY KEY (game_id, team_id));
"""

LAYERS = {"draft": "1. Draft (decided before the game)", "actions": "2. Early actions (jungle behaviour)",
          "outcomes": "3. Early outcomes (how the game is going by 10–15 min)"}
LAYER_OF = {"jg_ganks_2plus": "actions", "jg_full_clear": "actions", "mid_roams_2plus": "actions",
            "mid_first_drake": "actions", "mid_first_grubs": "actions", "mid_first_herald": "actions",
            "mid_forward": "actions", "duo_trips_3plus": "actions", "mid_joined_gank": "actions", "vision_early": "actions",
            # mid_roam_paid and duo_won_2v2 are outcomes (default)
            "first_pick": "draft", "last_pick_mid": "draft", "last_pick_top": "draft", "last_pick_bot_duo": "draft",
            "cp_Top": "draft", "cp_Jungle": "draft", "cp_Mid": "draft", "cp_Bot": "draft", "cp_Support": "draft",
            "jg_top_start": "actions", "jg_invade": "actions", "jg_gank_first": "actions", "jg_gank_top_pre8": "actions",
            "jg_gank_mid_pre8": "actions", "jg_gank_bot_pre8": "actions"}   # everything else: outcomes
# factor id → (label, source, assumptions)
FACTORS = {
    "first_pick": ("Had first pick", "event", []),
    "last_pick_mid": ("Last pick of the draft was their mid", "event", []),
    "last_pick_top": ("Last pick of the draft was their top", "event", []),
    "last_pick_bot_duo": ("Last pick of the draft was bot/support", "event", []),
    "cp_Top": ("Top counter-picked (picked after enemy top)", "event", ["A1"]),
    "cp_Jungle": ("Jungle counter-picked", "event", ["A1"]),
    "cp_Mid": ("Mid counter-picked", "event", ["A1"]),
    "cp_Bot": ("Bot counter-picked", "event", ["A1"]),
    "cp_Support": ("Support counter-picked", "event", ["A1"]),
    "ahead10_Top": ("Top ahead in gold at 10:00", "event", ["A1"]),
    "ahead10_Jungle": ("Jungle ahead in gold at 10:00", "event", ["A1"]),
    "ahead10_Mid": ("Mid ahead in gold at 10:00", "event", ["A1"]),
    "ahead10_Bot": ("Bot ahead in gold at 10:00", "event", ["A1"]),
    "ahead10_Support": ("Support ahead in gold at 10:00", "event", ["A1"]),
    "team_ahead10": ("Team ahead in gold at 10:00", "event", []),
    "team_ahead15": ("Team ahead in gold at 15:00", "event", []),
    "first_blood": ("Got first blood", "event", []),
    "first_drake": ("Took the game's first drake", "event", []),
    "first_tower": ("Took the game's first tower", "event", []),
    "grubs_majority": ("Took most early void grubs", "event", []),
    "herald": ("Took Rift Herald", "event", []),
    "jg_top_start": ("Jungler started top side", "derived", ["A2", "A3"]),
    "jg_invade": ("Jungler invaded in first clear", "derived", ["A2", "A3"]),
    "jg_gank_first": ("Jungler ganked before finishing first clear", "derived", ["A2", "A3", "A4"]),
    "jg_gank_top_pre8": ("Jungler ganked top before 8:00", "derived", ["A4"]),
    "jg_gank_mid_pre8": ("Jungler ganked mid before 8:00", "derived", ["A4"]),
    "jg_gank_bot_pre8": ("Jungler ganked bot before 8:00", "derived", ["A4"]),
    # newer analyses (mid roams A11, mid priority A12, mid-jungle duo A13, jungle style A2-A4, vision A6)
    "jg_ganks_2plus": ("Jungler ganked 2+ times before 8:00", "derived", ["A4"]),
    "jg_full_clear": ("Jungler full-cleared (5+ camps, no gank)", "derived", ["A2", "A3", "A4"]),
    "mid_roams_2plus": ("Mid roamed 2+ times before 14:00", "derived", ["A11"]),
    "mid_roam_paid": ("A mid roam ended in a takedown", "derived", ["A11"]),
    "mid_first_drake": ("Mid first to the first drake", "derived", ["A12"]),
    "mid_first_grubs": ("Mid first to the void grubs", "derived", ["A12"]),
    "mid_first_herald": ("Mid first to Rift Herald", "derived", ["A12"]),
    "mid_forward": ("Mid stood further forward than the lane opponent", "derived", ["A12"]),
    "duo_trips_3plus": ("Mid and jungler moved together 3+ times", "derived", ["A13"]),
    "mid_joined_gank": ("Mid joined a jungler gank top or bot", "derived", ["A13", "A4"]),
    "duo_won_2v2": ("Won more early 2v2 fights than lost", "derived", ["A13"]),
    "vision_early": ("Placed more than 8 Control Wards before 14:00", "derived", ["A6"]),
}


def _gold_at(con, gid, pid, t):
    r = con.execute("SELECT gold_total FROM snapshots WHERE game_id=? AND player_id=? AND t<=? ORDER BY t DESC LIMIT 1",
                    (gid, pid, t)).fetchone()
    return r["gold_total"] if r else None


def _extra_tables(con):
    """Per-game results of the newer analyses, if they've been built (missing tables = factor not tested)."""
    def safe(sql):
        try:
            return con.execute(sql).fetchall()
        except Exception:
            return []
    wards = {}
    for r in safe("SELECT i.game_id, p.team_id FROM items i JOIN participants p USING (game_id, player_id) "
                  "WHERE i.action='lost' AND i.item_name='Control Ward' AND i.undone=0 AND i.t <= 840 AND i.x IS NOT NULL "
                  "AND NOT ((i.x < 1800 AND i.y < 1800) OR (i.x > 13000 AND i.y > 13000))"):
        wards[(r[0], r[1])] = wards.get((r[0], r[1]), 0) + 1
    pri = {}
    for r in safe("SELECT game_id, player_id, objective, first FROM mid_priority"):
        pri.setdefault((r[0], r[1]), {})[r[2]] = r[3]
    return {"mid_game": {(r["game_id"], r["player_id"]): r for r in safe("SELECT * FROM mid_game")},
            "priority": pri,
            "forward": {(r[0], r[1]): r[2] for r in safe("SELECT game_id, player_id, forward_diff_mean FROM mid_forward")},
            "duo": {(r["game_id"], r["team_id"]): r for r in safe("SELECT * FROM duo_game")},
            "wards": wards}


def build_rows(con):
    con.executescript(SCHEMA)
    con.execute("DELETE FROM team_game")
    ok = db.usable_game_ids(con)
    extra = _extra_tables(con)
    for g in con.execute("SELECT * FROM games").fetchall():
        if g["game_id"] not in ok:
            continue
        gid = g["game_id"]
        parts = con.execute("SELECT * FROM participants WHERE game_id=?", (gid,)).fetchall()
        by_team_role = {(p["team_id"], p["role"]): p for p in parts}
        draft = con.execute("SELECT * FROM draft WHERE game_id=? ORDER BY seq", (gid,)).fetchall()
        picks = [d for d in draft if d["action"] == "pick"]
        pick_seq = {(d["team_id"], d["champion"]): d["seq"] for d in picks}
        objs = con.execute("SELECT * FROM objectives WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        kills = con.execute("SELECT * FROM kills WHERE game_id=? ORDER BY t", (gid,)).fetchall()
        teams = [g["blue_team_id"], g["red_team_id"]]
        for tid in teams:
            opp = teams[1] if tid == teams[0] else teams[0]
            f = {}
            f["first_pick"] = int(bool(picks) and picks[0]["team_id"] == tid)
            mine = [d for d in picks if d["team_id"] == tid]
            last = mine[-1] if mine else None
            last_role = next((p["role"] for p in parts if p["team_id"] == tid and last and p["champion"] == last["champion"]), None)
            f["last_pick_mid"] = int(last_role == "Mid")
            f["last_pick_top"] = int(last_role == "Top")
            f["last_pick_bot_duo"] = int(last_role in ("Bot", "Support"))
            for role in ROLES:
                a, b = by_team_role.get((tid, role)), by_team_role.get((opp, role))
                if a and b:
                    sa, sb = pick_seq.get((tid, a["champion"])), pick_seq.get((opp, b["champion"]))
                    f[f"cp_{role}"] = int(sa is not None and sb is not None and sa > sb)
                    ga, gb = _gold_at(con, gid, a["player_id"], 600), _gold_at(con, gid, b["player_id"], 600)
                    f[f"ahead10_{role}"] = None if ga is None or gb is None else int(ga > gb)
            for t, key in ((600, "team_ahead10"), (900, "team_ahead15")):
                tot = {}
                for team in teams:
                    vals = [_gold_at(con, gid, p["player_id"], t) for p in parts if p["team_id"] == team]
                    tot[team] = None if None in vals else sum(vals)
                f[key] = None if None in tot.values() else int(tot[tid] > tot[opp])
            fb = next((k for k in kills if k["killer_type"] == "player"), None)
            f["first_blood"] = None if not fb else int(any(p["player_id"] == fb["killer_id"] and p["team_id"] == tid for p in parts))
            fd = next((o for o in objs if o["target"].endswith("Drake")), None)
            f["first_drake"] = None if not fd else int(fd["team_id"] == tid)
            ft = next((o for o in objs if o["kind"] == "structure" and "turret" in o["target"]), None)
            f["first_tower"] = None if not ft else int(ft["team_id"] == tid)
            grubs = [o for o in objs if o["target"].startswith("voidGrub") and o["t"] < 900]
            f["grubs_majority"] = None if not grubs else int(sum(o["team_id"] == tid for o in grubs) * 2 > len(grubs))
            f["herald"] = int(any(o["target"] == "riftHerald" and o["team_id"] == tid for o in objs))
            j = con.execute("SELECT * FROM jg_game WHERE game_id=? AND team_id=?", (gid, tid)).fetchone()
            if j and j["path_confidence"] in profile.PATH_OK:
                f["jg_top_start"] = None if not j["start_half"] else int(j["start_half"] == "top")
                f["jg_invade"] = int((j["enemy_camps_first_clear"] or 0) >= 1)
                f["jg_gank_first"] = int("GANK" in (j["first_clear"] or ""))
            if j:
                lanes = [r["lane"] for r in con.execute("SELECT lane FROM jg_ganks WHERE game_id=? AND player_id=? AND t0<480",
                                                         (gid, j["player_id"]))]
                for lane in ("top", "mid", "bot"):
                    f[f"jg_gank_{lane}_pre8"] = int(lane.capitalize() in lanes)
                f["jg_ganks_2plus"] = int((j["ganks_pre_8"] or 0) >= 2)
                if j["path_confidence"] in profile.PATH_OK:
                    f["jg_full_clear"] = int((j["camps_first_clear"] or 0) >= 5 and "GANK" not in (j["first_clear"] or ""))
            mid = by_team_role.get((tid, "Mid"))
            mg = extra["mid_game"].get((gid, mid["player_id"])) if mid else None
            if mg and mg["laning_mid"]:
                f["mid_roams_2plus"] = int(mg["roams"] >= 2)
                f["mid_roam_paid"] = int(mg["roams_with_takedown"] > 0)
                pr = extra["priority"].get((gid, mid["player_id"]), {})
                for kind in ("drake", "grubs", "herald"):
                    first = pr.get(kind)
                    if first in ("us", "only us", "them", "only them"):     # only games with a race
                        f[f"mid_first_{kind}"] = int(first in ("us", "only us"))
                fw = extra["forward"].get((gid, mid["player_id"]))
                if fw is not None:
                    f["mid_forward"] = int(fw > 0)
            dg = extra["duo"].get((gid, tid))
            if dg:
                f["duo_trips_3plus"] = int(dg["trips"] >= 3)
                if dg["side_ganks"]:
                    f["mid_joined_gank"] = int(dg["side_ganks_mid_joined"] > 0)
                if dg["twovtwo_won"] + dg["twovtwo_lost"]:
                    f["duo_won_2v2"] = int(dg["twovtwo_won"] > dg["twovtwo_lost"])
            f["vision_early"] = int(extra["wards"].get((gid, tid), 0) > 8)
            con.execute("INSERT INTO team_game VALUES (?,?,?,?,?,?,?,?)",
                        (gid, tid, opp, "blue" if tid == g["blue_team_id"] else "red", int(g["winner_team_id"] == tid),
                         g["patch"], g["started_at"][:10], json.dumps(f)))
    con.commit()


def fisher_p(a, b, c, d):
    """Two-sided Fisher exact test for [[a, b], [c, d]]."""
    n, r1, c1 = a + b + c + d, a + b, a + c
    def p(x):
        return math.comb(c1, x) * math.comb(n - c1, r1 - x) / math.comb(n, r1)
    obs = p(a)
    lo, hi = max(0, r1 + c1 - n), min(r1, c1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs * (1 + 1e-9)))


# ---------------------------------------------------------------- confidence scores (published rubric: docs/side-advantage.md)

def _band(score):
    return "High" if score >= 70 else "Medium" if score >= 45 else "Low"


def _p_points(p, top):
    return 0 if p is None else top if p < 0.01 else round(top * 0.7) if p < 0.05 else round(top * 0.4) if p < 0.1 else 0


def score_gap(a, league, other_gaps):
    """How sure are we the team really plays better on one side? 0-100."""
    parts = []
    parts.append(("gap significance (Fisher p=%.3f)" % a["gap_p"], _p_points(a["gap_p"], 40), 40))
    nmin = min(a["blue"]["n"], a["red"]["n"])
    parts.append((f"sample size (smaller side n={nmin})", 20 if nmin >= 40 else 12 if nmin >= 25 else 6 if nmin >= 15 else 0, 20))
    pts = 0
    if league and league["n"]:
        lgap = 2 * league["rate"] - 1               # league blue WR − red WR (red wins = 1 − blue wins)
        lo, hi = league["ci"]
        if (lo <= 0.5 <= hi and abs(a["gap"]) >= 0.1) or abs(a["gap"]) >= 2 * abs(lgap):
            pts = 25
        elif abs(a["gap"]) > abs(lgap):
            pts = 10
        parts.append((f"team-specific (league gap {lgap:+.0%} vs team {a['gap']:+.0%})", pts, 25))
    same = [g for g in other_gaps if g is not None and g * a["gap"] > 0]
    parts.append((f"same direction in other eras ({len(same)}/{len([g for g in other_gaps if g is not None])})",
                  15 if other_gaps and len(same) == len(other_gaps) else 7 if same else 0, 15))
    score = sum(p for _, p, _ in parts)
    return {"score": score, "band": _band(score), "breakdown": [{"criterion": c, "points": p, "max": m} for c, p, m in parts]}


MEASURED_ACCURACY = {"A2": True, "A3": False, "A4": False, "A1": True}   # A1/A2 have >=90% measured checks


def score_factor(f):
    """How sure are we this factor is part of the reason for the side gap? 0-100."""
    parts = [(f"happens more on one side (p={f['side_p']:.3f})", _p_points(f["side_p"], 25), 25),
             (f"goes with winning (p={f['win_p']:.3f})", _p_points(f["win_p"], 25), 25)]
    q = max(f.get("side_q") or 1, f.get("win_q") or 1)
    parts.append((f"survives multiple-testing correction (worst q={q:.2f})", 15 if q < 0.1 else 7 if q < 0.25 else 0, 15))
    ts, ls = abs(f["team_skew"]), abs(f["league_skew"]) if f["team_skew"] * f["league_skew"] > 0 else 0
    parts.append((f"team-specific (league skew {f['league_skew']:+.0%} vs team {f['team_skew']:+.0%})",
                  15 if ls <= ts / 4 else 7 if ls <= ts / 2 else 0, 15))
    derived_unmeasured = [x for x in f["assumptions"] if not MEASURED_ACCURACY.get(x, False)]
    src = 10 if f["source"] == "event" and not derived_unmeasured else 5 if not derived_unmeasured else 0
    parts.append((f"data source ({f['source']}{'; relies on ' + ', '.join(derived_unmeasured) if derived_unmeasured else ''})", src, 10))
    nmin = min(f["n_with"], f["n_without"])
    parts.append((f"sample in both groups (smaller n={nmin})", 10 if nmin >= 20 else 5 if nmin >= 10 else 0, 10))
    score = sum(p for _, p, _ in parts)
    return {"score": score, "band": _band(score), "breakdown": [{"criterion": c, "points": p, "max": m} for c, p, m in parts]}


def analyse(rows, opp_rows=()):
    blue = [r for r in rows if r["side"] == "blue"]
    red = [r for r in rows if r["side"] == "red"]
    wb, wr = sum(r["won"] for r in blue), sum(r["won"] for r in red)
    out = {"blue": profile.rate(wb, len(blue)), "red": profile.rate(wr, len(red))}
    gap = (wb / len(blue) if blue else 0) - (wr / len(red) if red else 0)
    out["gap"] = gap
    out["gap_p"] = fisher_p(wb, len(blue) - wb, wr, len(red) - wr) if blue and red else None
    res = []
    for fid, (label, src, ass) in FACTORS.items():
        def cells(rs):
            v = [(r["f"].get(fid), r["won"]) for r in rs if r["f"].get(fid) is not None]
            return v
        vb, vr = cells(blue), cells(red)
        if len(vb) < profile.MIN_N or len(vr) < profile.MIN_N:
            continue
        pb = sum(x for x, _ in vb) / len(vb)
        pr = sum(x for x, _ in vr) / len(vr)
        side_p = fisher_p(sum(x for x, _ in vb), len(vb) - sum(x for x, _ in vb), sum(x for x, _ in vr), len(vr) - sum(x for x, _ in vr))
        allv = vb + vr
        y1 = [w for x, w in allv if x]
        y0 = [w for x, w in allv if not x]
        win_p = fisher_p(sum(y1), len(y1) - sum(y1), sum(y0), len(y0) - sum(y0)) if y1 and y0 else None

        def wr_(v, x):
            s = [w for xx, w in v if xx == x]
            return (sum(s) / len(s), len(s)) if s else (None, 0)
        b1, b0, r1, r0 = wr_(vb, 1), wr_(vb, 0), wr_(vr, 1), wr_(vr, 0)
        share = None
        if gap and all(x[0] is not None and x[1] >= 4 for x in (b1, b0, r1, r0)):
            # re-weight each side to the other side's factor mix; average both directions
            red_adj = pb * r1[0] + (1 - pb) * r0[0]
            blue_adj = pr * b1[0] + (1 - pr) * b0[0]
            red_obs = pr * r1[0] + (1 - pr) * r0[0]
            blue_obs = pb * b1[0] + (1 - pb) * b0[0]
            share = ((red_adj - red_obs) + (blue_obs - blue_adj)) / 2 / gap
        # league baseline = games without this team (both teams' rows): how much of the skew is the map/meta?
        ob = [r["f"].get(fid) for r in opp_rows if r["side"] == "blue" and r["f"].get(fid) is not None]
        orr = [r["f"].get(fid) for r in opp_rows if r["side"] == "red" and r["f"].get(fid) is not None]
        opp_b = sum(ob) / len(ob) if ob else None
        opp_r = sum(orr) / len(orr) if orr else None
        opp_side_p = fisher_p(sum(ob), len(ob) - sum(ob), sum(orr), len(orr) - sum(orr)) if ob and orr else None
        team_skew, league_skew = pb - pr, (opp_b - opp_r) if ob and orr else 0
        # map-wide: the league shows a real skew the same way and it covers at least half of the team's skew
        map_wide = bool(opp_side_p is not None and opp_side_p < 0.1 and team_skew * league_skew > 0
                        and abs(league_skew) >= abs(team_skew) / 2)
        res.append({"id": fid, "label": label, "source": src, "assumptions": ass, "layer": LAYER_OF.get(fid, "outcomes"),
                    "opp_blue_rate": opp_b, "opp_red_rate": opp_r, "opp_side_p": opp_side_p, "map_wide": map_wide,
                    "league_n": len(ob) + len(orr), "team_skew": team_skew, "league_skew": league_skew,
                    "blue_rate": pb, "red_rate": pr, "n_blue": len(vb), "n_red": len(vr), "side_p": side_p,
                    "k_blue": sum(x for x, _ in vb), "k_red": sum(x for x, _ in vr),
                    "k_with": sum(y1), "k_without": sum(y0),
                    "wr_with": sum(y1) / len(y1) if y1 else None, "n_with": len(y1),
                    "wr_without": sum(y0) / len(y0) if y0 else None, "n_without": len(y0), "win_p": win_p,
                    "blue_wr_with": b1, "blue_wr_without": b0, "red_wr_with": r1, "red_wr_without": r0,
                    "gap_share": share})
    # multiple comparisons: Benjamini-Hochberg over the side and win tests separately
    for key in ("side_p", "win_p"):
        ps = sorted((r[key], i) for i, r in enumerate(res) if r[key] is not None)
        m = len(ps)
        q = [None] * len(res)
        prev = 1.0
        for rank, (pv, i) in reversed(list(enumerate(ps, 1))):
            prev = min(prev, pv * m / rank)
            q[i] = prev
        for i, r in enumerate(res):
            r[key.replace("_p", "_q")] = q[i]
    for r in res:
        sides_differ = r["side_p"] is not None and r["side_p"] < 0.1
        wins_differ = r["win_p"] is not None and r["win_p"] < 0.1
        cand = sides_differ and wins_differ and (r["gap_share"] or 0) > 0.1
        if cand and r["map_wide"]:
            r["verdict"] = "map-wide side effect (opponents show it too)"
        elif cand:
            r["verdict"] = "candidate explanation"
        elif sides_differ:
            r["verdict"] = "map-wide side effect, not linked to winning" if r["map_wide"] else "differs by side, not linked to winning"
        else:
            r["verdict"] = "linked to winning, same on both sides" if wins_differ else "no signal"
    for r in res:
        if r["verdict"] == "candidate explanation":
            r["confidence"] = score_factor(r)
    res.sort(key=lambda r: (r["verdict"] != "candidate explanation", -(r["gap_share"] or 0)))
    out["factors"] = res
    return out


def build(con, team_name, team_id=None, rebuild_rows=True, write=True):
    """Side analysis for one team. `team_id` skips the name lookup (names aren't unique); `rebuild_rows=False`
    reuses the team_game table when analysing many teams in a row (web_sides.py)."""
    if rebuild_rows:
        build_rows(con)
    tid = team_id or profile.team_id_for(con, team_name)
    rows = [{**dict(r), "f": json.loads(r["factors"])} for r in
            con.execute("SELECT * FROM team_game WHERE team_id=? ORDER BY game_date", (tid,))]
    eras = {"all": lambda r: True, "2025 (patch 15)": lambda r: r["patch"].startswith("15."),
            "2026 (patch 16)": lambda r: r["patch"].startswith("16.")}
    # league baseline = games WITHOUT this team, from the same events only (the DB may hold other regions too)
    events = {r[0] for r in con.execute("SELECT DISTINCT g.event FROM games g JOIN team_game t USING (game_id) WHERE t.team_id=?", (tid,))}
    league = [{**dict(r), "f": json.loads(r["factors"])} for r in
              con.execute(f"SELECT t.* FROM team_game t JOIN games g USING (game_id) WHERE t.team_id!=? AND t.opp_team_id!=? "
                          f"AND g.event IN ({','.join('?' * len(events))}) ORDER BY t.game_date", (tid, tid, *events))]
    league_side = {}
    for name, f in eras.items():
        lg = [r for r in league if f(r) and r["side"] == "blue"]
        league_side[name] = profile.rate(sum(r["won"] for r in lg), len(lg))
    rep = {"team": team_name, "team_id": tid, "league_events": sorted(e for e in events if e),
           "league_blue_winrate": league_side,
           "eras": {n: analyse([r for r in rows if f(r)], [r for r in league if f(r)]) for n, f in eras.items()},
           "assumptions": profile._assumptions()}
    for name, a in rep["eras"].items():
        if a["blue"]["n"] and a["red"]["n"]:
            # "all" is checked against each era; an era against the other era(s), never against "all"
            others = [b["gap"] for n2, b in rep["eras"].items() if n2 != name and (n2 != "all")]
            a["gap_confidence"] = score_gap(a, league_side.get(name), others)
    if not write:
        return rep, None
    out = paths.OUT / "sides"
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", team_name.lower()).strip("-")
    (out / f"{slug}.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    md = to_markdown(rep)
    (out / f"{slug}.md").write_text(md, encoding="utf-8")
    return rep, md


def _p(x):
    return "—" if x is None else f"{x:.0%}"


def to_markdown(rep):
    L = [f"# Side analysis: {rep['team']}\n",
         "> Win rate by side is **event** data. The factor table asks, for each candidate reason, (a) does it happen more "
         "on one side, and (b) does the team win more when it happens. Only factors with both — and a meaningful share of "
         "the gap — are listed as **candidate explanations**. This shows association in a small sample, not cause: "
         "opponent strength, patch and roster changes can produce the same pattern, and with ~39 factors a few "
         "will look significant by chance (q = false-discovery-adjusted p). Draft order is read from the actual draft: "
         "in 2026 a team can choose side or first pick, so side and pick order are separate factors.\n"]
    for era, a in rep["eras"].items():
        if not a["blue"]["n"]:
            continue
        L.append(f"\n## {era}\n")
        lw = rep["league_blue_winrate"].get(era)
        if lw and lw["n"]:
            L.append(f"League baseline (same events, games without this team): blue side wins {profile.pct(lw)} "
                     f"(95% CI {lw['ci'][0]:.0%}–{lw['ci'][1]:.0%}).\n")
        L.append(f"- **Blue:** {profile.pct(a['blue'])} (95% CI {a['blue']['ci'][0]:.0%}–{a['blue']['ci'][1]:.0%})  "
                 f"\n- **Red:** {profile.pct(a['red'])} (95% CI {a['red']['ci'][0]:.0%}–{a['red']['ci'][1]:.0%})  "
                 f"\n- Gap (blue − red): **{a['gap']:+.0%}**, Fisher p = {a['gap_p']:.2f}"
                 + (" — could plausibly be chance at this sample size" if a["gap_p"] >= 0.05 else " — unlikely to be chance alone"))
        gc = a.get("gap_confidence")
        if gc:
            L.append(f"- **Confidence that this side gap is real and team-specific: {gc['score']}/100 ({gc['band']})** — "
                     + "; ".join(f"{b['criterion']} {b['points']}/{b['max']}" for b in gc["breakdown"]))
        cands = [f for f in a["factors"] if f["verdict"] == "candidate explanation"]
        L.append("\n### Candidate explanations, as a chain\n")
        L.append("Read top to bottom: a draft or early-action difference that leads to an early-outcome difference is a "
                 "possible *why*; early outcomes on their own only show *how* the gap appears.\n")
        if not cands:
            L.append("None of the tested factors both differs by side and goes with winning. The gap may come from "
                     "something not measured here (opponents, draft quality, late-game play) or be noise.")
        for layer, title in LAYERS.items():
            fs = [f for f in cands if f["layer"] == layer]
            L.append(f"**{title}:** " + ("none found" if not fs else ""))
            for f in fs:
                better = "blue" if f["blue_rate"] > f["red_rate"] else "red"
                L.append(f"- **{f['label']}** ({f['source']}{', ' + ', '.join(f['assumptions']) if f['assumptions'] else ''}): "
                         f"{_p(f['blue_rate'])} of blue games vs {_p(f['red_rate'])} of red (p={f['side_p']:.2f}, q={f['side_q']:.2f}; "
                         f"rest of league {_p(f['opp_blue_rate'])} on blue vs {_p(f['opp_red_rate'])} on red). "
                         f"Win rate {_p(f['wr_with'])} with it (n={f['n_with']}) vs {_p(f['wr_without'])} without "
                         f"(n={f['n_without']}, p={f['win_p']:.2f}, q={f['win_q']:.2f}). ≈**{f['gap_share']:.0%}** of the gap "
                         f"(more common on {better} side)."
                         + (" _Outcome: describes how the gap shows up, not why._" if layer == "outcomes" else "")
                         + f"  \n  **Association confidence {f['confidence']['score']}/100 ({f['confidence']['band']})**: "
                         + "; ".join(f"{b['criterion']} {b['points']}/{b['max']}" for b in f["confidence"]["breakdown"]))
            L.append("")
        near = [f for f in a["factors"] if f["layer"] in ("draft", "actions") and f["verdict"].startswith("differs by side")]
        if near:
            L.append("**Draft/early-action differences by side that did *not* clearly go with winning** (worth watching, "
                     "not explanations): " + "; ".join(f"{f['label']} {_p(f['blue_rate'])} blue vs {_p(f['red_rate'])} red "
                                                     f"(WR {_p(f['wr_with'])} with / {_p(f['wr_without'])} without, win p={f['win_p']:.2f})" for f in near))
        mw = [f for f in a["factors"] if f["map_wide"] and f["side_p"] < 0.1]
        if mw:
            L.append("\n**Map-wide side effects** (the rest of the league shows the same skew, so not a team trait): "
                     + "; ".join(f"{f['label']} {_p(f['blue_rate'])} blue / {_p(f['red_rate'])} red (league "
                                 f"{_p(f['opp_blue_rate'])} / {_p(f['opp_red_rate'])})" for f in mw))
        L.append("\n### All factors\n\n| Layer | Factor | Source | Blue | Red | League blue/red | side p | WR with | WR without | win p | gap share | Read |\n"
                 "|---|---|---|---|---|---|---|---|---|---|---|---|")
        for f in a["factors"]:
            L.append(f"| {f['layer']} | {f['label']} | {f['source']} | {_p(f['blue_rate'])} ({f['n_blue']}) | {_p(f['red_rate'])} ({f['n_red']}) | "
                     f"{_p(f['opp_blue_rate'])}/{_p(f['opp_red_rate'])} | {f['side_p']:.2f} | {_p(f['wr_with'])} ({f['n_with']}) | {_p(f['wr_without'])} ({f['n_without']}) | "
                     f"{'—' if f['win_p'] is None else f'{f['win_p']:.2f}'} | {'—' if f['gap_share'] is None else f'{f['gap_share']:+.0%}'} | {f['verdict']} |")
    return "\n".join(L) + "\n"
