"""Support play: player, own champion, or the enemy support? Same model and checks as jungle_matchups.py /
mid_matchups.py (shrunk effects, held-out test, draft order, chance-level labels), on four support outcomes per game,
all before 14:00, in games where both duos laned bot (A15):

  roams                 roams out of bot lane (drake / bot river trips left out)       A22   count
  cw_placed             Control Wards placed                                            A6    count
  kill_participation    his takedowns / his team's kills (games with a team kill)       event share
  deaths                his deaths                                                      event count
  roam_paid             share of his roams that paid off (takedown, trade, objective)   A22   share
  vision_diff           his vision score minus the enemy support's at GRID's ~13:00     event score
                        stat checkpoint

outcome = league mean + era + map side + player + own champion + enemy support's champion + specific pair.
Era and side are estimated directly; the rest are shrunk by sample size. Association, not proof. Feeds the
"Is it him or his champions?" chart on the support Early fights page (web_support.py).
"""
import json
from collections import defaultdict

from . import db, paths
from . import jungle_matchups as jm

OUTCOMES = {
    "roams": ("Roams before 14:00", ["A22", "A15"], False),
    "cw_placed": ("Control Wards placed before 14:00", ["A6", "A15"], False),
    "kill_participation": ("Kill participation before 14:00", ["A15"], False),
    "deaths": ("Deaths before 14:00", ["A15"], False),
    "roam_paid": ("Roams that were worth it", ["A22", "A15"], False),
    "vision_diff": ("Vision score vs the enemy support at ~13:00", ["A15"], False),
}
MIN_EFFECT = {"roams": 0.2, "cw_placed": 0.2, "kill_participation": 0.05, "deaths": 0.1, "roam_paid": 0.05, "vision_diff": 2}
jm.COUNT_OUTCOMES.update({"roams", "cw_placed", "deaths", "vision_diff"})


def load(con):
    ok = db.usable_game_ids(con)
    seq = defaultdict(dict)
    for d in con.execute("SELECT game_id, team_id, champion, seq FROM draft WHERE action='pick'"):
        seq[d["game_id"]][(d["team_id"], d["champion"])] = d["seq"]
    from .supportlane import RIVER_DESTS
    trips = defaultdict(lambda: [0, 0])    # (game, player) -> [roams, paid off]; river / drake trips aren't roams
    for t in con.execute("SELECT game_id, player_id, dest, outcome FROM sup_roams"):
        if t["dest"] not in RIVER_DESTS:
            c = trips[(t["game_id"], t["player_id"])]
            c[0] += 1
            c[1] += t["outcome"] in ("takedown", "trade", "objective")
    rows = []
    for r in con.execute("SELECT * FROM sup_game"):
        if r["game_id"] not in ok or not r["champion"] or not r["opp_champion"]:
            continue
        opp_team = next((t for (t, c) in seq[r["game_id"]] if t != r["team_id"] and c == r["opp_champion"]), None)
        a = seq[r["game_id"]].get((r["team_id"], r["champion"]))
        b = seq[r["game_id"]].get((opp_team, r["opp_champion"]))
        rows.append({"game_id": r["game_id"], "player": r["player_id"], "player_name": (r["player_name"] or "").strip(),
                     "team_id": r["team_id"], "champion": r["champion"], "opponent": r["opp_champion"],
                     "pair": f"{r['champion']} vs {r['opp_champion']}", "era": (r["patch"] or "?").split(".")[0],
                     "side": r["side"], "path_ok": True, "date": r["game_date"],
                     "opp_picked_later": None if a is None or b is None else int(b > a),
                     "roams": r["roams"], "cw_placed": r["cw_placed"],
                     "kill_participation": r["takedowns"] / r["team_kills"] if r["team_kills"] else None,
                     "deaths": r["deaths"],
                     "roam_paid": (lambda c: c[1] / c[0] if c[0] else None)(trips[(r["game_id"], r["player_id"])]),
                     "vision_diff": r["cp2_vision"] - r["cp2_opp_vision"] if r["cp2_vision"] is not None and r["cp2_opp_vision"] is not None else None})
    return rows


def build(con, team_name=None, log=print):
    rows = load(con)
    rep = {"support_games": len(rows), "outcomes": {}}
    for o in OUTCOMES:
        log(f"support matchups: {o}")
        rep["outcomes"][o] = jm.analyse(rows, o, OUTCOMES, MIN_EFFECT)
    if team_name:
        from . import profile
        tid = profile.team_id_for(con, team_name)
        mine = {r["player_name"] for r in rows if r["team_id"] == tid}
        rep["team"] = {"name": team_name, "players": {
            p: {o: next((e for e in rep["outcomes"][o]["effects"]["player"] if e["level"] == p), None) for o in OUTCOMES}
            for p in mine}}
    (paths.OUT / "support_matchups.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = jm.to_markdown(rep, outcomes=OUTCOMES, title="Support play: player, champion or the enemy support?",
                        opp="enemy support", games_key="support_games")
    (paths.OUT / "support_matchups.md").write_text(md, encoding="utf-8")
    return rep, md
