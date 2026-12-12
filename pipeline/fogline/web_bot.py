"""Bot lane Fog Reads for the web app (docs/bot-analyzer.md): Lane Matchup, First back timing, Dragon-side setups.

For each bot laner on an exported roster, writes web/public/data/teams/<team_id>/bot-lane/<player_id>.json
(git-ignored): all of the player's pro games as a bot laner (any team), split all / blue / red, against the league
(every laned bot duo in usable games). Reads bot_lane, bot_backs, bot_drakes (botlane.py). Shape: `BotLaneSummary`
in docs/bot-analyzer.md ("Web export").

Provenance per number: event (GRID recorded it) or derived + assumption ids (A15 lane presence and forward position,
A16 CS from gold, A17 first back, A18 duo at the drake). Reporting rules match the other Fog Reads: k/n with Wilson
95% intervals and means with 95% intervals against the league; "notable" only when the league value is outside the
interval and n >= MIN_N.
"""
import json
import statistics
from collections import Counter, defaultdict

from . import db, paths
from .botlane import CS_BUCKET, DRAKES, level2_links
from .profile import MIN_N, tstats, web_assumptions
from .web_mid import _mean
from .web_matchups import by_enemy
from .web_mid_priority import habit
from .web_objectives import _r

EVENT = {"source": "event", "assumptions": ["A1", "A15"]}          # lane metrics need "who laned bot" (A15) to pick rows
CS_EST = {"source": "derived", "assumptions": ["A16", "A15", "A1"]}
FORWARD = {"source": "derived", "assumptions": ["A15", "A1"]}
BACK = {"source": "derived", "assumptions": ["A17", "A1"]}
DRAKE = {"source": "derived", "assumptions": ["A18", "A9", "A1"]}
DRAKE_EVENT = {"source": "event", "assumptions": ["A1"]}
ITEMS_SHOWN = 6
MODEL = paths.OUT / "bot_matchups.json"
HABITS = {   # bot_matchups outcome -> (label, unit, [less, more] axis words, format)
    "level2_won": ("Level-2 races won", "points of level-2 races", ["wins fewer level-2 races", "wins more level-2 races"], "pct"),
    "gold_diff_6": ("Gold at 6:00", "gold vs his lane opponent", ["ends up further behind in gold", "gets further ahead in gold"], "int"),
    "cs_diff_cp": ("CS at ~6:30", "CS vs his lane opponent", ["ends up further behind in CS", "gets further ahead in CS"], "number"),
    "forward_share": ("Forward in lane", "points of laning time forward", ["plays further back", "plays further forward"], "pct"),
}
EVEN = {"gold_diff_6", "cs_diff_cp"}   # differences vs the lane opponent: compared with an even lane (0)


def _load(con):
    usable = db.usable_game_ids(con)
    old, con.row_factory = con.row_factory, None

    def rows(table):
        cols = [d[1] for d in con.execute(f"PRAGMA table_info({table})")]
        return [dict(zip(cols, r)) for r in con.execute(f"SELECT * FROM {table}") if r[0] in usable]
    lane, backs, drakes = rows("bot_lane"), rows("bot_backs"), rows("bot_drakes")
    meta = {g: (d, dur, b, bn, rn, w) for g, d, dur, b, bn, rn, w in con.execute(
        "SELECT game_id, substr(started_at,1,10), duration_s, blue_team_id, blue_team, red_team, winner_team_id FROM games")}
    names = {(g, p): (n or "").strip() for g, p, n in con.execute("SELECT game_id, player_id, player_name FROM participants")}
    con.row_factory = old
    return lane, backs, drakes, meta, names


def _rate(rows, league, pred, among=lambda r: True, base=None):
    sub, lsub = [r for r in rows if among(r)], [r for r in league if among(r)]
    return _r(sum(1 for r in sub if pred(r)), len(sub), sum(1 for r in lsub if pred(r)), len(lsub), base)


def _vals(rows, f):
    return [v for v in (f(r) for r in rows) if v is not None]


def _lane(rows, league):
    """Lane Matchup block for one scope. rows/league: bot_lane rows with laned=1."""
    m = lambda f: _mean(_vals(rows, f), _vals(league, f))
    decided = lambda r: r["lvl2_first"] in ("us", "them")
    cp = lambda r: r["cp_t"] is not None
    return {
        "games": len(rows),
        "level2": {
            "won": _rate(rows, league, lambda r: r["lvl2_first"] == "us", decided, base=(1, 2)),
            "sameTime": _rate(rows, league, lambda r: r["lvl2_first"] == "same time", lambda r: r["lvl2_first"] is not None),
            "time": {**tstats(_vals(rows, lambda r: r["lvl2_t"])), "leagueMedian": tstats(_vals(league, lambda r: r["lvl2_t"])).get("median")},
            "leadSeconds": m(lambda r: r["lvl2_lead_s"]),
            "provenance": EVENT,
        },
        "at": [{
            "minute": mm,
            "botGoldDiff": m(lambda r, mm=mm: r[f"adc_gold_diff_{mm}"]),
            "duoGoldDiff": m(lambda r, mm=mm: r[f"duo_gold_diff_{mm}"]),
            "botLevelDiff": m(lambda r, mm=mm: r[f"adc_lvl_diff_{mm}"]),
            "supportLevelDiff": m(lambda r, mm=mm: r[f"sup_lvl_diff_{mm}"]),
            "provenance": EVENT,
        } for mm in (3, 6)],
        "csLead3": {
            "bucketSize": CS_BUCKET,
            **{b: _rate(rows, league, lambda r, b=b: r["cs3_bucket"] == b, lambda r: r["cs3_bucket"] is not None)
               for b in ("ahead", "even", "behind")},
            "provenance": CS_EST,
        },
        "checkpoint": {
            "coverage": _rate(rows, league, cp),
            "time": tstats(_vals(rows, lambda r: r["cp_t"])),
            "csDiff": m(lambda r: r["cp_cs"] - r["cp_opp_cs"] if cp(r) else None),
            "duoXpDiff": m(lambda r: r["cp_duo_xp_diff"]),
            "botDamageDiff": m(lambda r: r["cp_adc_dmg"] - r["cp_opp_adc_dmg"] if cp(r) and r["cp_adc_dmg"] is not None and r["cp_opp_adc_dmg"] is not None else None),
            "botDamageTakenDiff": m(lambda r: r["cp_adc_taken"] - r["cp_opp_adc_taken"] if cp(r) and r["cp_adc_taken"] is not None and r["cp_opp_adc_taken"] is not None else None),
            "supportVisionDiff": m(lambda r: r["cp_sup_vision"] - r["cp_opp_sup_vision"] if cp(r) and r["cp_sup_vision"] is not None and r["cp_opp_sup_vision"] is not None else None),
            "provenance": EVENT,
        },
        "early": {
            "firstBotKill": _rate(rows, league, lambda r: r["first_bot_kill"] == "us", lambda r: r["first_bot_kill"] is not None, base=(1, 2)),
            "kills3": m(lambda r: r["kills_3"]), "deaths3": m(lambda r: r["deaths_3"]),
            "kills6": m(lambda r: r["kills_6"]), "deaths6": m(lambda r: r["deaths_6"]),
            "plates14": m(lambda r: r["plates_14"]), "oppPlates14": m(lambda r: r["opp_plates_14"]),
            "provenance": EVENT,
        },
        "forward": {"share": m(lambda r: r["forward_share"]), "oppShare": m(lambda r: r["opp_forward_share"]),
                    "provenance": FORWARD},
    }


def _backs(rows, league, opp_of):
    """First back block. rows/league: bot_backs rows (one role)."""
    item_counts = Counter(i for r in rows for i in set(json.loads(r["items"] or "[]")))
    clean = lambda r: not r["after_death"]
    vs_opp = lambda r: r["opp_t"] is not None and not r["after_death"] and not r["opp_after_death"]
    return {
        "games": len(rows),
        "time": {**tstats([r["t"] for r in rows if clean(r)]), "leagueMedian": tstats([r["t"] for r in league if clean(r)]).get("median")},
        "goldEarned": _mean(_vals([r for r in rows if clean(r)], lambda r: r["gold_earned"]),
                            _vals([r for r in league if clean(r)], lambda r: r["gold_earned"])),
        "afterDeath": _rate(rows, league, lambda r: r["after_death"]),
        "together": _rate(rows, league, lambda r: r["together"]),
        "beforeOpponent": _rate(rows, league, lambda r: r["t"] < r["opp_t"], vs_opp, base=(1, 2)),
        "items": [{"item": i, "games": n, "share": round(n / len(rows), 3)} for i, n in item_counts.most_common(ITEMS_SHOWN)],
        "provenance": BACK,
        "itemsProvenance": {"source": "event", "assumptions": ["A17"]},
    }


def _drakes(rows, league):
    out = []
    WON, LOST = ("us", "only us"), ("them", "only them")
    taken = lambda r: r["taken_by"] != "none"
    for nth in range(1, DRAKES + 1):
        rs, ls = [r for r in rows if r["nth"] == nth], [r for r in league if r["nth"] == nth]
        out.append({
            "drake": nth,
            "spawns": len(rs),
            "duoArrived": _rate(rs, ls, lambda r: r["duo_arrival"] is not None),
            "inPosition": _rate(rs, ls, lambda r: r["in_position"]),
            "racesWon": _rate(rs, ls, lambda r: r["first"] in WON, lambda r: r["first"] in WON + LOST, base=(1, 2)),
            "duoAtTake": _rate(rs, ls, lambda r: r["duo_at_take"], lambda r: r["duo_at_take"] is not None),
            "taken": _rate(rs, ls, lambda r: r["taken_by"] == "us", taken),
            "takenWhenFirst": _rate(rs, ls, lambda r: r["taken_by"] == "us", lambda r: r["first"] in WON and taken(r)),
            "takenWhenSecond": _rate(rs, ls, lambda r: r["taken_by"] == "us", lambda r: r["first"] in LOST and taken(r)),
            "botDistance60": {**tstats(_vals(rs, lambda r: r["adc_dist_60"])), "leagueMedian": tstats(_vals(ls, lambda r: r["adc_dist_60"])).get("median")},
            "botDistanceAtSpawn": {**tstats(_vals(rs, lambda r: r["adc_dist_0"])), "leagueMedian": tstats(_vals(ls, lambda r: r["adc_dist_0"])).get("median")},
            "provenance": DRAKE, "takenProvenance": DRAKE_EVENT,
        })
    return out


def _matchups(rows, league):
    """Which enemy bot laners give him a hard lane? (web_matchups.by_enemy): level 2, gold at 6:00, CS at ~6:30."""
    metrics = [("level2Won", "rate", lambda r: {"us": True, "them": False}.get(r["lvl2_first"])),
               ("goldDiff6", "mean", lambda r: r["adc_gold_diff_6"]),
               ("csDiffCheckpoint", "mean", lambda r: r["cp_cs"] - r["cp_opp_cs"] if r["cp_cs"] is not None and r["cp_opp_cs"] is not None else None)]
    return {**by_enemy(rows, league, lambda r: r["adc_id"], lambda r: r["adc_champ"], lambda r: r["opp_adc_champ"], metrics),
            "provenance": EVENT}


def _glances(scope):
    lane, back, dr = scope["lane"], scope["firstBack"], scope["drakes"]
    out = {}
    l2 = lane["level2"]["won"]
    if l2["n"]:
        pct = round(100 * l2["k"] / l2["n"])
        head = f"Wins the level-2 race in {pct}% of lanes ({l2['k']}/{l2['n']})"
        if l2["notable"]:
            head += ", clearly " + ("more" if l2["direction"] == "higher" else "less") + " than an even 50%"
        g6 = lane["at"][1]["botGoldDiff"]
        cs = lane["checkpoint"]["csDiff"]
        detail = []
        if g6["value"] is not None:
            detail.append(f"Gold vs the enemy bot laner at 6:00: {g6['value']:+.0f} on average (league 0).")
        if cs["value"] is not None:
            detail.append(f"Exact CS vs lane opponent at the ~6:30 checkpoint: {cs['value']:+.1f}.")
        counter = None
        # Grounded in the league-wide level-2 links (docs/bot-analyzer.md): the race winner is ahead in gold and CS
        # at 6:00 and takes more bot plates, but doesn't get more early kills.
        if l2["notable"] and l2["direction"] == "higher":
            counter = ("Expect them to win the first wave. League-wide that brings a gold, CS and plate edge, not more "
                       "early kills: give up level 2 safely and protect the plates.")
        elif l2["notable"]:
            counter = ("They often lose the first wave. League-wide, winning level 2 brings a gold, CS and plate edge, "
                       "not more early kills: take the wave and the plates rather than force a fight.")
        out["bot-lane"] = {"headline": head, "detail": " ".join(detail) or None, "counter": counter, "provenance": EVENT}
    t = back["time"]
    if t.get("n"):
        lm = back["time"].get("leagueMedian")
        head = f"First back around {int(t['median']) // 60}:{int(t['median']) % 60:02d}" + (
            f" (league {int(lm) // 60}:{int(lm) % 60:02d})" if lm else "")
        tg = back["together"]
        detail = f"Backs together with the support in {round(100 * tg['k'] / tg['n'])}% of games (league {round(100 * (tg['league'] or 0))}%)." if tg["n"] else None
        items = ", ".join(i["item"] for i in back["items"][:3])
        if items:
            detail = (detail + " " if detail else "") + f"Most common first buys: {items}."
        bo = back["beforeOpponent"]
        counter = None
        if tg["notable"] and tg["direction"] == "higher":
            counter = ("They usually reset with the support: when one of them backs, expect the other to follow, and "
                       "the lane to be empty for a moment. A window to take plates or a drake setup.")
        elif tg["notable"]:
            counter = ("They often reset apart: when only one of them is in lane, the other is likely in base. Punish "
                       "the one left alone.")
        elif bo["notable"]:
            counter = ("They usually back before their lane opponent: expect the bot lane to empty first." if bo["direction"] == "higher"
                       else "They usually stay in lane longer than their lane opponent: don't count on them leaving first.")
        out["bot-back"] = {"headline": head, "detail": detail, "counter": counter, "provenance": BACK}
    d2 = next((d for d in dr if d["drake"] == 2), None)
    if d2 and d2["spawns"]:
        at = d2["duoAtTake"]
        head = (f"Bot duo there for the second drake's take in {round(100 * at['k'] / at['n'])}% of games "
                f"(league {round(100 * (at['league'] or 0))}%)") if at["n"] else "Second-drake setups"
        rw = d2["racesWon"]
        detail = f"Gets to the pit before the enemy duo in {round(100 * rw['k'] / rw['n'])}% of races ({rw['k']}/{rw['n']})." if rw["n"] else None
        counter = None
        if at["notable"] and at["direction"] == "lower":
            counter = "Their bot duo is often missing when the second drake is taken: contest it while they're away."
        elif rw["notable"] and rw["direction"] == "higher":
            counter = "They tend to reach the pit before the enemy duo: ward and move to drake earlier than usual."
        elif at["notable"]:
            counter = "Their bot duo is usually at the second drake: don't plan a fight there without your own duo."
        elif rw["notable"]:
            counter = "They often reach the pit late: move first and set up vision before they arrive."
        out["bot-drake"] = {"headline": head, "detail": detail, "counter": counter, "provenance": DRAKE}
    return out


READS = {
    "bot-lane": ("bot-lane-matchup", "Lane Matchup",
                 "Level-2 race, gold, levels and estimated CS at 3:00 and 6:00, exact CS at ~6:30, early kills and plates, by matchup."),
    "bot-back": ("bot-first-back", "First back timing", "When they reset (vs the league and their lane opponent), with the support or alone, and what they buy."),
    "bot-drake": ("bot-dragon-setup", "Dragon-side setups",
                  "Where the bot duo is in the minute before the first two drakes, whether it gets to the pit first, and which team takes them."),
}


def build(con, rosters, photos=None):
    """rosters: [(team_id, team_name, player_id, handle)] for rostered bot laners. Returns {player_id: [pattern reads]}."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bot_lane'").fetchone():
        print("bot lane: no bot_lane table, skipped (run `fogline bot`)")
        return {}
    lane, backs, drakes, meta, names = _load(con)
    laned = [r for r in lane if r["laned"]]
    links = level2_links(lane)
    model = json.loads(MODEL.read_text()) if MODEL.exists() else None
    if not model:
        print("bot lane: no generated/bot_matchups.json, habits skipped (run `fogline bot-matchups`)")
    reads = {}
    for team_id, team_name, pid, handle in rosters:
        mine = [r for r in lane if r["adc_id"] == pid]
        if not mine:
            continue
        team_games = {(r["game_id"], r["team_id"]) for r in mine}
        my_backs = [r for r in backs if r["player_id"] == pid]
        sup_backs = [r for r in backs if r["role"] == "Support" and (r["game_id"], r["team_id"]) in team_games]
        my_drakes = [r for r in drakes if (r["game_id"], r["team_id"]) in team_games]
        scopes = {}
        for scope in ("all", "blue", "red"):
            pick = (lambda r: True) if scope == "all" else (lambda r, s=scope: r["side"] == s)
            scopes[scope] = {
                "lane": _lane([r for r in mine if r["laned"] and pick(r)], [r for r in laned if pick(r)]),
                "firstBack": _backs([r for r in my_backs if pick(r)], [r for r in backs if r["role"] == "Bot" and pick(r)], None),
                "supportFirstBack": _backs([r for r in sup_backs if pick(r)], [r for r in backs if r["role"] == "Support" and pick(r)], None),
                "drakes": _drakes([r for r in my_drakes if pick(r)], [r for r in drakes if pick(r)]),
            }
        bk = {(r["game_id"], r["player_id"]): r for r in backs}
        games = []
        for r in sorted(mine, key=lambda r: meta.get(r["game_id"], ("",))[0], reverse=True):
            gid, tid = r["game_id"], r["team_id"]
            date, dur, b, bn, rn, winner = meta.get(gid, ("", 0, None, "", "", None))
            fb, sb = bk.get((gid, pid)), bk.get((gid, r["sup_id"]))
            games.append({
                "id": gid, "date": date, "opponent": ((rn if tid == b else bn) or "").strip(), "side": r["side"],
                "result": "win" if r["won"] else "loss", "champion": r["adc_champ"], "support": names.get((gid, r["sup_id"])),
                "supportChampion": r["sup_champ"], "oppChampion": r["opp_adc_champ"], "oppSupportChampion": r["opp_sup_champ"],
                "durationSec": dur or 0, "laned": bool(r["laned"]),
                "level2": None if not r["laned"] else {"first": r["lvl2_first"], "t": r["lvl2_t"], "oppT": r["opp_lvl2_t"]},
                "botGoldDiff3": r["adc_gold_diff_3"], "botGoldDiff6": r["adc_gold_diff_6"],
                "duoGoldDiff3": r["duo_gold_diff_3"], "duoGoldDiff6": r["duo_gold_diff_6"],
                "csLead3": r["cs3_bucket"],
                "checkpoint": None if r["cp_t"] is None else {"t": r["cp_t"], "cs": r["cp_cs"], "oppCs": r["cp_opp_cs"],
                                                              "duoXpDiff": r["cp_duo_xp_diff"]},
                "kills6": r["kills_6"], "deaths6": r["deaths_6"], "firstBotKill": r["first_bot_kill"],
                "plates14": r["plates_14"], "oppPlates14": r["opp_plates_14"],
                "firstBack": None if not fb else {"t": fb["t"], "afterDeath": bool(fb["after_death"]), "items": json.loads(fb["items"] or "[]"),
                                                  "oppT": fb["opp_t"], "together": bool(fb["together"])},
                "supportFirstBack": None if not sb else {"t": sb["t"], "afterDeath": bool(sb["after_death"]), "items": json.loads(sb["items"] or "[]")},
                "drakes": [{"drake": d["nth"], "spawnT": d["spawn_t"], "duoArrival": d["duo_arrival"], "oppDuoArrival": d["opp_duo_arrival"],
                            "first": d["first"], "inPosition": bool(d["in_position"]), "botDistance60": d["adc_dist_60"],
                            "botDistanceAtSpawn": d["adc_dist_0"], "duoAtTake": None if d["duo_at_take"] is None else bool(d["duo_at_take"]),
                            "takenBy": d["taken_by"]} for d in my_drakes if d["game_id"] == gid],
            })
        summary = {
            "player": {"id": pid, "handle": handle, "teamId": team_id, "teamName": team_name,
                       **({"imageUrl": photos[pid]} if photos and pid in photos else {})},
            "scopeNote": "All of this player's pro games in the data as a bot laner (any team). Lane numbers only use games "
                         "where both bot laners laned bot (lane swaps left out). League = every such bot duo in the data.",
            "scopes": scopes,
            "matchups": _matchups([r for r in mine if r["laned"]], laned),
            "level2Links": {"rows": links, "note": "League-wide, one comparison per game (race winner vs loser, exact "
                            "McNemar test). Association, not cause. Gold and CS leads partly are the race itself."},
            "habits": [h for h in ((lambda hb, o: {**hb, "baseline": "even"} if hb and o in EVEN else hb)(
                           habit(model, o, spec, pid, handle, Counter(r["adc_champ"] for r in mine if r["laned"]).most_common()), o)
                           for o, spec in HABITS.items()) if h] if model else [],
            "games": games,
            "notMeasured": ["Wave state (push, freeze, slow push): GRID has no minion data, and a freeze rule built from "
                            "positions and gold almost never fired in pro games.",
                            "Summoner spells (Flash): not in the GRID feed."],
            "assumptions": web_assumptions(("A1", "A9", "A15", "A16", "A17", "A18")),
        }
        out = paths.WEB_DATA / "teams" / team_id / "bot-lane"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{pid}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        gl = _glances(scopes["all"])
        reads[pid] = [{"id": rid, "kind": READS[rid][0], "title": READS[rid][1], "summary": READS[rid][2], "glance": g}
                      for rid, g in gl.items()]
    return reads
