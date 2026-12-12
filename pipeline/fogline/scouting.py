"""Opponent scouting: everything fogline knows about the teams the scouted team plays, in one run.

For each opponent the scouted team (default Cloud9 Kia) faced in its most recent era (patch 16 = 2026):
  * current roster = the opponent's latest game
  * side report (sides.py)                       generated/sides/<team>.md
  * jungle profile of the CURRENT jungler, across all of that player's games (any team)
                                                 generated/profiles/jungle-<player>.md
  * mid profiles of the team's mids (all their games)   generated/profiles/mid-<player>.md
and writes generated/scouting/README.md (+ .json): per opponent, sample sizes, record (all / latest era / vs us),
side gap with its confidence, and the headline recommendations with their strength and assumptions.

Every number keeps the source rules of the underlying reports (event vs derived, intervals, "notable" only when the
interval excludes the baseline). Highlights are copied from the reports, never re-worded into stronger claims.
"""
import json
import re
from collections import Counter

from . import db, mid_profile, paths, profile, sides

LATEST_ERA = "16."


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def opponents(con, tid):
    ok = db.usable_game_ids(con)
    out = {}
    for g in con.execute("SELECT * FROM games WHERE (blue_team_id=? OR red_team_id=?) AND patch LIKE ? ORDER BY started_at",
                         (tid, tid, LATEST_ERA + "%")):
        if g["game_id"] not in ok:
            continue
        o = g["red_team_id"] if g["blue_team_id"] == tid else g["blue_team_id"]
        e = out.setdefault(o, {"games_vs_us": 0, "wins_vs_us": 0})
        e["games_vs_us"] += 1
        e["wins_vs_us"] += g["winner_team_id"] == o
        e["last_vs_us"] = g["started_at"][:10]
    return out


def team_record(con, tid, ok, era=None):
    rows = [g for g in con.execute("SELECT * FROM games WHERE (blue_team_id=? OR red_team_id=?)" +
                                   (" AND patch LIKE ?" if era else "") + " ORDER BY started_at",
                                   (tid, tid, era + "%") if era else (tid, tid)) if g["game_id"] in ok]
    return rows


def roster(con, tid, last_gid):
    return {r["role"]: r for r in con.execute("SELECT * FROM participants WHERE game_id=? AND team_id=?", (last_gid, tid))}


def build(con, own_team="Cloud9 Kia", log=print):
    own = profile.team_id_for(con, own_team)
    ok = db.usable_game_ids(con)
    opp = opponents(con, own)
    sides.build_rows(con)
    out_dir = paths.OUT / "scouting"
    out_dir.mkdir(parents=True, exist_ok=True)
    teams = []
    for tid, vs in sorted(opp.items(), key=lambda kv: kv[1]["last_vs_us"], reverse=True):
        games = team_record(con, tid, ok)
        recent = team_record(con, tid, ok, LATEST_ERA)
        if not games:
            continue
        last = games[-1]
        name = (last["blue_team"] if last["blue_team_id"] == tid else last["red_team"]).strip()
        names = sorted({(g["blue_team"] if g["blue_team_id"] == tid else g["red_team"]).strip() for g in games})
        ros = roster(con, tid, last["game_id"])
        log(f"scouting {name} ({len(games)} games)")
        entry = {"team_id": tid, "name": name, "other_names": [n for n in names if n != name],
                 "games": len(games), "wins": sum(g["winner_team_id"] == tid for g in games),
                 "recent_games": len(recent), "recent_wins": sum(g["winner_team_id"] == tid for g in recent),
                 "vs_us": vs, "last_game": last["started_at"][:10],
                 "roster": {r: (p["player_name"] or "").strip() for r, p in ros.items()}}
        # side report
        rep, _ = sides.build(con, name, team_id=tid, rebuild_rows=False)
        a = rep["eras"]["all"]
        gc = a.get("gap_confidence") or {}
        cands = [f["label"] for f in a["factors"] if f["verdict"] == "candidate explanation"]
        entry["side"] = {"blue": a["blue"], "red": a["red"], "gap": a["gap"], "confidence": gc.get("score"),
                         "band": gc.get("band"), "drivers": cands[:3], "file": f"sides/{_slug(name)}.md"}
        # current jungler (all of their games)
        jg = ros.get("Jungle")
        if jg:
            prof, _ = profile.build(con, name, team_id=tid, player_id=jg["player_id"])
            era = prof["eras"].get("all") or {}
            entry["jungler"] = {"player": (jg["player_name"] or "").strip(), "games": era.get("games", 0),
                                "recommendations": era.get("recommendations", []),
                                "file": f"profiles/jungle-{_slug((jg['player_name'] or '').strip())}.md"}
        # mids (all of their games); highlight the current one
        mid_profile.build(con, name, log=lambda s: None, team_id=tid)
        mid = ros.get("Mid")
        if mid:
            handle = (mid["player_name"] or "").strip()
            f = paths.OUT / "profiles" / f"mid-{_slug(handle)}.json"
            if f.exists():
                mp = json.loads(f.read_text())
                era = mp["eras"].get("all") or {}
                entry["mid"] = {"player": handle, "games": era.get("games", 0),
                                "recommendations": era.get("recommendations", []), "file": f"profiles/mid-{_slug(handle)}.md"}
        # per-game web maps: `pathing-export --all-teams` (a BUILD_STEPS stage) exports every team
        teams.append(entry)
    (out_dir / "README.json").write_text(json.dumps({"own_team": own_team, "opponents": teams}, indent=1, default=str),
                                         encoding="utf-8")
    md = to_markdown(own_team, teams)
    (out_dir / "README.md").write_text(md, encoding="utf-8")
    return teams, md


def _pct(r):
    return f"{r['k']}/{r['n']} ({r['k'] / r['n']:.0%})" if r and r.get("n") else "—"


def to_markdown(own, teams):
    L = [f"# Opponent scouting — {own}'s 2026 opponents\n",
         "> One section per opponent, most recent first. Every line is copied from the underlying report (linked), with "
         "its strength and assumptions: **event** = recorded by GRID, **derived** = inferred (assumption ids in "
         "`profile.ASSUMPTIONS`). Jungle and mid profiles cover the **current** player's games on every team they "
         "played for. Recommendations only appear when a difference is notable (95% interval excludes the baseline). "
         "Side gaps are association, not cause.\n",
         f"| Team | Games (2026) | Record | Their record vs {own} (2026) | Side gap (confidence) | Current jungler | Current mid |",
         "|---|---:|---|---|---|---|---|"]
    for t in teams:
        s = t["side"]
        gap = f"{abs(s['gap']):.0%} {'blue' if s['gap'] > 0 else 'red'} ({s['band'] or '—'})"
        L.append(f"| {t['name']} | {t['games']} ({t['recent_games']}) | {t['wins']}–{t['games'] - t['wins']} | "
                 f"{t['vs_us']['wins_vs_us']}–{t['vs_us']['games_vs_us'] - t['vs_us']['wins_vs_us']} | {gap} | "
                 f"{t.get('jungler', {}).get('player', '—')} | {t.get('mid', {}).get('player', '—')} |")
    for t in teams:
        L.append(f"\n## {t['name']}\n")
        if t["other_names"]:
            L.append(f"_Also recorded as: {', '.join(t['other_names'])}._  ")
        L.append(f"Latest game {t['last_game']} · roster: " + ", ".join(f"{r} {p}" for r, p in t["roster"].items())
                 + f" · {t['games']} usable games ({t['recent_games']} in 2026), record {t['wins']}–{t['games'] - t['wins']}, "
                 f"their record vs {own} in 2026 {t['vs_us']['wins_vs_us']}–{t['vs_us']['games_vs_us'] - t['vs_us']['wins_vs_us']}.\n")
        s = t["side"]
        verdict = {"High": "likely real", "Medium": "probably real", "Low": "could be chance"}.get(s["band"], "—")
        L.append(f"- **Side gap** (event): blue {_pct(s['blue'])}, red {_pct(s['red'])} — confidence {s['confidence']}/100 "
                 f"({s['band']}, {verdict})" + (f"; patterns behind it: {', '.join(s['drivers'])}" if s["drivers"] and s["band"] != "Low" else "")
                 + f". [Report]({s['file']})")
        for role in ("jungler", "mid"):
            x = t.get(role)
            if not x:
                continue
            L.append(f"- **{role.capitalize()} {x['player']}** ({x['games']} games, all teams) — [profile]({x['file']})")
            if not x["recommendations"]:
                L.append("  - nothing notable vs the baseline")
            for r in x["recommendations"]:
                basis = "event" if r.get("source") == "event" else "derived: " + ", ".join(r.get("assumptions", []))
                L.append(f"  - **{r['title']}** _({r['strength']}; {basis})_ — {r['advice']}  \n    Evidence: {r['evidence']}")
    L.append("\nPer-game maps (paths, roams, wards) for these teams are in the web app after `fogline web-export`.")
    return "\n".join(L) + "\n"
