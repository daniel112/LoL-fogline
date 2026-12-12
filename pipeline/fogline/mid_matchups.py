"""Mid priority (A12) and duo play (A13): player, own champion, or the lane opponent? Same model and checks as
roam_matchups.py / jungle_matchups.py (shrunk effects, held-out test, draft order, chance-level labels):

  forward        forward position vs the lane opponent, 1:30-8:00 (units)                    A12
  objectives     how many of the first drake / void grubs / herald the mid came to (0-3)     A12
  duo_trips      duo trips with their own jungler per game                                   A13

outcome = league mean + era + map side + player + own champion + lane opponent's champion + specific pair.
Note: `forward` is measured against the lane opponent, so champion and opponent effects mirror each other there.
"""
import json
from collections import defaultdict

from . import db, paths
from . import jungle_matchups as jm

OUTCOMES = {
    "forward": ("Forward position vs lane opponent (units)", ["A12"], False),
    "objectives": ("Early objectives the mid came to (of 3)", ["A12"], False),
    "duo_trips": ("Duo trips with the jungler per game", ["A13"], False),
}
MIN_EFFECT = {"forward": 50, "objectives": 0.1, "duo_trips": 0.1}
jm.COUNT_OUTCOMES.update(OUTCOMES)


def load(con):
    ok = db.usable_game_ids(con)
    fwd = {(r["game_id"], r["player_id"]): r["forward_diff_mean"] for r in con.execute("SELECT * FROM mid_forward")}
    came, has_priority = defaultdict(int), set()
    for r in con.execute("SELECT game_id, player_id, objective, my_arrival FROM mid_priority WHERE objective IN ('drake','grubs','herald')"):
        came[(r["game_id"], r["player_id"])] += r["my_arrival"] is not None
        has_priority.add((r["game_id"], r["player_id"]))
    duo = {(r["game_id"], r["mid_id"]): r["trips"] for r in con.execute("SELECT game_id, mid_id, trips FROM duo_game")}
    rows = []
    for m in con.execute("SELECT * FROM mid_game WHERE laning_mid=1"):
        if m["game_id"] not in ok:
            continue
        k = (m["game_id"], m["player_id"])
        rows.append({"game_id": m["game_id"], "player": m["player_id"], "player_name": m["player_name"],
                     "team_id": m["team_id"], "champion": m["champion"], "opponent": m["opponent_champion"],
                     "pair": f"{m['champion']} vs {m['opponent_champion']}", "era": m["patch"].split(".")[0],
                     "side": m["side"], "path_ok": True, "date": m["game_date"],
                     "opp_picked_later": None if m["picked_after_opponent"] is None else int(not m["picked_after_opponent"]),
                     "forward": fwd.get(k), "objectives": came[k] if k in has_priority else None,
                     "duo_trips": duo.get(k)})
    return rows


def build(con, team_name=None, log=print):
    rows = load(con)
    rep = {"mid_games": len(rows), "outcomes": {}}
    for o in OUTCOMES:
        log(f"mid matchups: {o}")
        rep["outcomes"][o] = jm.analyse(rows, o, OUTCOMES, MIN_EFFECT)
    if team_name:
        from . import profile
        tid = profile.team_id_for(con, team_name)
        mine = {r["player_name"] for r in rows if r["team_id"] == tid}
        rep["team"] = {"name": team_name, "players": {
            p: {o: next((e for e in rep["outcomes"][o]["effects"]["player"] if e["level"] == p), None) for o in OUTCOMES}
            for p in mine}}
    (paths.OUT / "mid_matchups.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = jm.to_markdown(rep, outcomes=OUTCOMES, title="Mid priority and duo play: player, champion or the lane opponent?",
                        opp="lane opponent", games_key="mid_games")
    (paths.OUT / "mid_matchups.md").write_text(md, encoding="utf-8")
    return rep, md
