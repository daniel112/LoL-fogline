"""Top lane: player, own champion, or the enemy top laner? Same model and checks as jungle_matchups.py /
bot_matchups.py (shrunk effects, held-out test, draft order, chance-level labels), on four outcomes per game for the
top laner, in games where both top laners laned top (A19):

  gold_diff_10     his gold minus the enemy top laner's at 10:00                    event gold
  cs_diff_cp       his CS minus the enemy top laner's at GRID's ~6:30 checkpoint     event CS
  forward_share    share of 1:30-10:00 in the forward half of the lane               A19   share
  tp_away          Teleports landing away from top lane, before 25:00                A20   count

outcome = league mean + era + map side + player + own champion + enemy top laner's champion + specific pair.
Era and side are estimated directly; the rest are shrunk by sample size. Association, not proof. Feeds the
"Is it him or his champions?" chart on the top Lane matchup page (web_top.py).
"""
import json
from collections import Counter, defaultdict

from . import db, paths
from . import jungle_matchups as jm

OUTCOMES = {
    "gold_diff_10": ("Gold vs lane opponent at 10:00", ["A19"], False),
    "cs_diff_cp": ("CS vs lane opponent at ~6:30", ["A19"], False),
    "forward_share": ("Time in the forward half of the lane", ["A19"], False),
    "tp_away": ("Teleports onto the map before 25:00", ["A20", "A19"], False),
}
MIN_EFFECT = {"gold_diff_10": 150, "cs_diff_cp": 2, "forward_share": 0.05, "tp_away": 0.2}
jm.COUNT_OUTCOMES.update({"gold_diff_10", "cs_diff_cp", "tp_away"})


def load(con):
    ok = db.usable_game_ids(con)
    seq = defaultdict(dict)
    for d in con.execute("SELECT game_id, team_id, champion, seq FROM draft WHERE action='pick'"):
        seq[d["game_id"]][(d["team_id"], d["champion"])] = d["seq"]
    names = {(g, p): (n or "").strip() for g, p, n in con.execute("SELECT game_id, player_id, player_name FROM participants")}
    away = Counter((t["game_id"], t["player_id"]) for t in con.execute("SELECT game_id, player_id, dest FROM top_tp")
                   if t["dest"] != "top lane")
    rows = []
    for r in con.execute("SELECT * FROM top_lane WHERE laned=1"):
        if r["game_id"] not in ok or not r["champion"] or not r["opp_champion"]:
            continue
        opp_team = next((t for (t, c) in seq[r["game_id"]] if t != r["team_id"] and c == r["opp_champion"]), None)
        a = seq[r["game_id"]].get((r["team_id"], r["champion"]))
        b = seq[r["game_id"]].get((opp_team, r["opp_champion"]))
        rows.append({"game_id": r["game_id"], "player": r["player_id"], "player_name": names.get((r["game_id"], r["player_id"]), ""),
                     "team_id": r["team_id"], "champion": r["champion"], "opponent": r["opp_champion"],
                     "pair": f"{r['champion']} vs {r['opp_champion']}", "era": (r["patch"] or "?").split(".")[0],
                     "side": r["side"], "path_ok": True, "date": r["game_date"],
                     "opp_picked_later": None if a is None or b is None else int(b > a),
                     "gold_diff_10": r["gold_diff_10"],
                     "cs_diff_cp": r["cp_cs"] - r["cp_opp_cs"] if r["cp_cs"] is not None and r["cp_opp_cs"] is not None else None,
                     "forward_share": r["forward_share"],
                     "tp_away": away[(r["game_id"], r["player_id"])]})
    return rows


def build(con, team_name=None, log=print):
    rows = load(con)
    rep = {"top_games": len(rows), "outcomes": {}}
    for o in OUTCOMES:
        log(f"top matchups: {o}")
        rep["outcomes"][o] = jm.analyse(rows, o, OUTCOMES, MIN_EFFECT)
    if team_name:
        from . import profile
        tid = profile.team_id_for(con, team_name)
        mine = {r["player_name"] for r in rows if r["team_id"] == tid}
        rep["team"] = {"name": team_name, "players": {
            p: {o: next((e for e in rep["outcomes"][o]["effects"]["player"] if e["level"] == p), None) for o in OUTCOMES}
            for p in mine}}
    (paths.OUT / "top_matchups.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = jm.to_markdown(rep, outcomes=OUTCOMES, title="Top lane: player, champion or the enemy top laner?",
                        opp="enemy top laner", games_key="top_games")
    (paths.OUT / "top_matchups.md").write_text(md, encoding="utf-8")
    return rep, md
