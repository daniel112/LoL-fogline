"""Integrity checks. Each check compares what we derived from events against an independent source
(GRID's final box score, meta/*.csv) or a physical constraint. Results go to the `checks` table and a
Markdown report in generated/.

status: pass | warn (usable, read with care) | fail (don't use this game for that analysis)
"""
import csv
import json
import math
import statistics
from collections import Counter, defaultdict

from . import db, paths, roles

JG_GAP_WARN, JG_GAP_FAIL = 20, 45     # max seconds between jungler snapshots in 1:00–5:00


def _put(con, gid, name, status, detail):
    con.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)", (gid, name, status, detail))


def check_game(con, gid, rosters):
    q = lambda sql, *a: con.execute(sql, (gid, *a)).fetchall()
    g = q("SELECT * FROM games WHERE game_id=?")[0]
    fp = {r["player_id"]: r for r in q("SELECT * FROM final_players WHERE game_id=?")}
    parts = {r["player_id"]: r for r in q("SELECT * FROM participants WHERE game_id=?")}
    team_of = {pid: r["team_id"] for pid, r in fp.items()}

    # 1. meta agreement: winner, sides, roster/champions vs meta/*.csv
    problems = []
    meta_g = next((r for r in csv.DictReader(open(paths.meta("games.csv"), encoding="utf-8"))
                   if r["title"] == "lol" and r["game_id"] == gid), None)
    if not meta_g:
        problems.append("game not in meta/games.csv")
    else:
        if meta_g["winner_team_id"] != (g["winner_team_id"] or ""):
            problems.append(f"winner meta={meta_g['winner_team_id']} feed={g['winner_team_id']}")
        for k in ("1", "2"):
            side = g["blue_team_id"] if meta_g[f"team{k}_side"] == "blue" else g["red_team_id"]
            if side != meta_g[f"team{k}_id"]:
                problems.append(f"side mismatch for {meta_g[f'team{k}_name']}")
    mr = {r["player_id"]: r for r in rosters.get(gid, []) if r["character_name"]}  # skip ghost roster rows
    for pid, p in parts.items():
        if pid not in mr:
            problems.append(f"{p['player_name']} not in rosters.csv")
        elif mr[pid]["character_name"] != p["champion"]:
            problems.append(f"{p['player_name']} champion feed={p['champion']} roster={mr[pid]['character_name']}")
    if len(parts) != 10:
        problems.append(f"{len(parts)} players (expected 10)")
    per_team = Counter(p["team_id"] for p in parts.values())
    if any(n != 5 for n in per_team.values()) or len(per_team) != 2:
        problems.append(f"players per team {dict(per_team)} (expected 5 and 5)")
    _put(con, gid, "meta_agreement", "fail" if problems else "pass", "; ".join(problems) or "winner, sides, 10 players and champions match meta")

    # 2. game coverage: did the feed start at the start of the game?
    fc = g["first_clock"]
    first_pos = {pid: con.execute("SELECT MIN(t) m FROM snapshots WHERE game_id=? AND player_id=?",
                                  (gid, pid)).fetchone()["m"] for pid in fp}
    late = {parts[p]["player_name"]: t for p, t in first_pos.items() if t is None or t > 15}
    st = "pass" if fc is not None and fc <= 5 and not late else "fail"
    _put(con, gid, "early_game_coverage", st, f"first clock {fc}s; players first seen after 0:15: {late or 'none'}")

    # 3. kills/deaths/assists: event-derived vs GRID final box score
    k_ev, d_ev, a_ev = Counter(), Counter(), Counter()
    for r in q("SELECT * FROM kills WHERE game_id=?"):
        d_ev[r["victim_id"]] += 1
        if r["killer_type"] == "player":
            k_ev[r["killer_id"]] += 1
            for a in json.loads(r["assists"]):
                a_ev[a] += 1
    diffs = [f"{parts[p]['player_name']}: K {k_ev[p]}/{r['kills']} D {d_ev[p]}/{r['deaths']} A {a_ev[p]}/{r['assists']}"
             for p, r in fp.items() if (k_ev[p], d_ev[p], a_ev[p]) != (r["kills"], r["deaths"], r["assists"])]
    _put(con, gid, "kda_reconcile", "fail" if diffs else "pass",
         "events/final: " + "; ".join(diffs) if diffs else f"{sum(k_ev.values())} kills, assists match per player")

    # 4. objectives: event counts vs final team objective counters
    diffs = []
    obj = q("SELECT team_id, kind, target FROM objectives WHERE game_id=?")
    for t in q("SELECT * FROM final_teams WHERE game_id=?"):
        fo = json.loads(t["objectives"])
        mine = [o for o in obj if o["team_id"] == t["team_id"]]
        ev = {
            "drakes+elder": sum(1 for o in mine if o["kind"] == "monster" and ("Drake" in o["target"] or o["target"] == "elderDragon")),
            "baron": sum(1 for o in mine if o["target"] == "baron"),
            "towers": sum(1 for o in mine if o["kind"] == "structure" and "turret" in o["target"]),
            "grubs": sum(1 for o in mine if o["target"].startswith("voidGrub")),
            "herald": sum(1 for o in mine if o["target"] == "riftHerald"),
        }
        # early-2025 feeds have no combined slayDragon counter, only per-type ones (slayHextechDrake, ...)
        per_type = sum(v for k, v in fo.items() if k.startswith("slay") and k.endswith("Drake")) + fo.get("slayElderDragon", 0)
        fin = {"drakes+elder": per_type, "baron": fo.get("slayBaron", 0),
               "towers": fo.get("destroyTower", 0), "grubs": fo.get("slayVoidGrub", 0), "herald": fo.get("slayRiftHerald", 0)}
        diffs += [f"{t['side']} {k}: events {ev[k]} vs final {fin[k]}" for k in ev if ev[k] != fin[k]]
    _put(con, gid, "objectives_reconcile", "warn" if diffs else "pass", "; ".join(diffs) or "drakes, baron, towers, grubs, herald match")

    # 5. draft
    dr = q("SELECT * FROM draft WHERE game_id=?")
    picks = [d["champion"] for d in dr if d["action"] == "pick"]
    bans = [d for d in dr if d["action"] == "ban"]
    ok = sorted(picks) == sorted(p["champion"] for p in parts.values())
    _put(con, gid, "draft", "pass" if ok and len(picks) == 10 else "fail",
         f"{len(picks)} picks, {len(bans)} bans; picks {'match' if ok else 'DO NOT match'} champions played")

    # 6. roles: one of each per team; heuristic accuracy where quest items give ground truth
    res = roles.infer_game(con, gid)
    parts = {r["player_id"]: r for r in q("SELECT * FROM participants WHERE game_id=?")}
    bad, agree = [], []
    for tid, (qr, hr) in res.items():
        got = sorted(r["role"] for r in parts.values() if r["team_id"] == tid)
        if got != sorted(roles.ROLES):
            bad.append(f"team {tid} roles {got}")
        if qr:
            agree.append(sum(qr[p] == hr[p] for p in qr))
    method = Counter(r["role_method"] for r in parts.values())
    detail = f"methods {dict(method)}" + (f"; heuristic agreed with quest items on {sum(agree)}/{5 * len(agree)}" if agree else "")
    _put(con, gid, "roles", "fail" if bad else ("pass" if method.get("quest_item") == 10 else "warn"),   # warn = some roles inferred
         ("; ".join(bad) + "; " if bad else "") + detail)

    # 7. jungler snapshot density in 1:00–5:00 (decides how much pathing detail is trustworthy)
    out = []
    worst = "pass"
    for pid, p in parts.items():
        if p["role"] != "Jungle":
            continue
        ts = [r["t"] for r in con.execute("SELECT t FROM snapshots WHERE game_id=? AND player_id=? AND t BETWEEN 60 AND 300 ORDER BY t", (gid, pid))]
        gaps = [b - a for a, b in zip(ts, ts[1:])] or [999]
        mx = max(gaps)
        s = "fail" if mx > JG_GAP_FAIL else "warn" if mx > JG_GAP_WARN else "pass"
        worst = max(worst, s, key=["pass", "warn", "fail"].index)
        out.append(f"{p['player_name']}: {len(ts)} snapshots, median gap {statistics.median(gaps):.0f}s, max {mx}s")
    _put(con, gid, "jungle_sampling", worst, "; ".join(out))

    # 8. physical sanity: gold never decreases, positions in bounds, no teleports while alive (except recall/death)
    viol, info = Counter(), Counter()
    for pid in fp:
        prev = None
        for r in con.execute("SELECT t, x, y, gold_total, alive FROM snapshots WHERE game_id=? AND player_id=? ORDER BY t", (gid, pid)):
            if not (-200 <= r["x"] <= 15200 and -200 <= r["y"] <= 15200):
                viol["out_of_bounds"] += 1
            if prev:
                if r["gold_total"] is not None and prev["gold_total"] is not None and r["gold_total"] < prev["gold_total"]:
                    drop = prev["gold_total"] - r["gold_total"]
                    if drop > 50 and r["t"] < (g["duration_s"] or 0) - 15:
                        viol["gold_decreased_gt50"] += 1
                    else:
                        info["gold_jitter"] += 1   # <=50g dips or end-of-game recalculation
                dt = max(r["t"] - prev["t"], 1)
                speed = math.dist((r["x"], r["y"]), (prev["x"], prev["y"])) / dt
                to_base = min(math.dist((r["x"], r["y"]), f) for f in ((394, 461), (14340, 14391))) < 1500
                if speed > 1500 and not to_base and prev["alive"] and r["alive"]:
                    info["fast_moves"] += 1    # Teleport, dashes, global ults: real, but never interpolate across
            if r["t"] > (g["duration_s"] or 0) + 5:
                viol["snapshot_after_game_end"] += 1
            prev = r
    _put(con, gid, "physical_sanity", "warn" if viol else "pass",
         (", ".join(f"{k}: {v}" for k, v in viol.items()) or "gold monotonic, positions in bounds, nothing after game end")
         + f" (info: {info['fast_moves']} moves >1500u/s e.g. Teleport/dashes; {info['gold_jitter']} small gold dips)")


def run(con, log=print):
    rosters = defaultdict(list)
    with open(paths.meta("rosters.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["title"] == "lol":
                rosters[r["game_id"]].append(db.alias_roster_row(r))
    db.apply_player_aliases(con, log)        # test accounts -> real players (db.PLAYER_ALIASES)
    gids = [r["game_id"] for r in con.execute("SELECT game_id FROM games ORDER BY started_at")]
    for gid in gids:
        check_game(con, gid, rosters)
    con.commit()
    return report(con)


def report(con):
    rows = con.execute("SELECT c.*, g.series_id, g.game_number, g.blue_team, g.red_team, g.started_at, g.event "
                       "FROM checks c JOIN games g USING (game_id) ORDER BY g.started_at, c.check_name").fetchall()
    by_check = defaultdict(Counter)
    for r in rows:
        by_check[r["check_name"]][r["status"]] += 1
    n = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    lines = [f"# fogline data validation\n", f"{n} games · extractor v{db.EXTRACTOR_VERSION}\n",
             "| Check | pass | warn | fail |", "|---|---:|---:|---:|"]
    for c, cnt in sorted(by_check.items()):
        lines.append(f"| {c} | {cnt['pass']} | {cnt['warn']} | {cnt['fail']} |")
    lines.append("\n## Non-passing checks\n")
    for r in rows:
        if r["status"] != "pass":
            lines.append(f"- **{r['status'].upper()}** `{r['check_name']}` · {r['started_at'][:10]} {r['blue_team']} vs "
                         f"{r['red_team']} (series {r['series_id']} g{r['game_number']}): {r['detail']}")
    text = "\n".join(lines) + "\n"
    out = paths.OUT / "validation.md"
    out.write_text(text, encoding="utf-8")
    return text, by_check
