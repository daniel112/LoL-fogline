"""Bot lane: player, own champion, or the enemy bot laner? Same model and checks as jungle_matchups.py /
support_matchups.py (shrunk effects, held-out test, draft order, chance-level labels), on four lane outcomes per game
for the bot laner (ADC), in games where both duos laned bot (A15):

  level2_won       won the level-2 race (games where one side got there first)    event share
  gold_diff_6      his gold minus the enemy bot laner's at 6:00                    event gold
  cs_diff_cp       his CS minus the enemy bot laner's at GRID's ~6:30 checkpoint   event CS
  forward_share    share of 1:30-8:00 in the forward half of the lane              A15   share

outcome = league mean + era + map side + player + own champion + enemy bot laner's champion + specific pair.
Era and side are estimated directly; the rest are shrunk by sample size. The supports aren't in the model, so part of
what shows as "his" effect can be his usual support's. Association, not proof. Feeds the "Is it him or his
champions?" chart on the bot Lane Matchup page (web_bot.py).
"""
import json
from collections import defaultdict

from . import db, paths
from . import jungle_matchups as jm

OUTCOMES = {
    "level2_won": ("Level-2 races won", ["A15"], False),
    "gold_diff_6": ("Gold vs lane opponent at 6:00", ["A15"], False),
    "cs_diff_cp": ("CS vs lane opponent at ~6:30", ["A15"], False),
    "forward_share": ("Time in the forward half of the lane", ["A15"], False),
}
MIN_EFFECT = {"level2_won": 0.05, "gold_diff_6": 100, "cs_diff_cp": 2, "forward_share": 0.05}
jm.COUNT_OUTCOMES.update({"gold_diff_6", "cs_diff_cp"})


def load(con):
    ok = db.usable_game_ids(con)
    seq = defaultdict(dict)
    for d in con.execute("SELECT game_id, team_id, champion, seq FROM draft WHERE action='pick'"):
        seq[d["game_id"]][(d["team_id"], d["champion"])] = d["seq"]
    names = {(g, p): (n or "").strip() for g, p, n in con.execute("SELECT game_id, player_id, player_name FROM participants")}
    dates = {g: d for g, d in con.execute("SELECT game_id, substr(started_at,1,10) FROM games")}
    rows = []
    for r in con.execute("SELECT * FROM bot_lane WHERE laned=1"):
        if r["game_id"] not in ok or not r["adc_champ"] or not r["opp_adc_champ"]:
            continue
        a = seq[r["game_id"]].get((r["team_id"], r["adc_champ"]))
        b = seq[r["game_id"]].get((r["opp_team_id"], r["opp_adc_champ"]))
        rows.append({"game_id": r["game_id"], "player": r["adc_id"], "player_name": names.get((r["game_id"], r["adc_id"]), ""),
                     "team_id": r["team_id"], "champion": r["adc_champ"], "opponent": r["opp_adc_champ"],
                     "pair": f"{r['adc_champ']} vs {r['opp_adc_champ']}", "era": (r["patch"] or "?").split(".")[0],
                     "side": r["side"], "path_ok": True, "date": dates.get(r["game_id"]),
                     "opp_picked_later": None if a is None or b is None else int(b > a),
                     "level2_won": {"us": 1, "them": 0}.get(r["lvl2_first"]),
                     "gold_diff_6": r["adc_gold_diff_6"],
                     "cs_diff_cp": r["cp_cs"] - r["cp_opp_cs"] if r["cp_cs"] is not None and r["cp_opp_cs"] is not None else None,
                     "forward_share": r["forward_share"]})
    return rows


def build(con, team_name=None, log=print):
    rows = load(con)
    rep = {"bot_games": len(rows), "outcomes": {}}
    for o in OUTCOMES:
        log(f"bot matchups: {o}")
        rep["outcomes"][o] = jm.analyse(rows, o, OUTCOMES, MIN_EFFECT)
    if team_name:
        from . import profile
        tid = profile.team_id_for(con, team_name)
        mine = {r["player_name"] for r in rows if r["team_id"] == tid}
        rep["team"] = {"name": team_name, "players": {
            p: {o: next((e for e in rep["outcomes"][o]["effects"]["player"] if e["level"] == p), None) for o in OUTCOMES}
            for p in mine}}
    (paths.OUT / "bot_matchups.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = jm.to_markdown(rep, outcomes=OUTCOMES, title="Bot lane: player, champion or the enemy bot laner?",
                        opp="enemy bot laner", games_key="bot_games")
    (paths.OUT / "bot_matchups.md").write_text(md, encoding="utf-8")
    return rep, md
