"""Render one League of Legends GRID series feed as a simple HTML report.

Usage:  python3 lol_series_report.py <seriesId> [out.html]
Needs Python 3.14+ (built-in zstd). Output contains derived data: don't commit it.
"""
import html
import json
import sys
from compression import zstd
from pathlib import Path

import os
ROOT = Path(__file__).resolve().parents[2] / "generated"  # output (git-ignored)
DATA = Path(os.environ.get("STL_DATA_DIR", Path(__file__).resolve().parents[3] / "stl-hackathon-2026-grid-starter"))
KEY_EVENTS = {
    "player-killed-player": "Kill",
    "player-destroyed-tower": "Tower",
    "team-destroyed-tower": "Tower",
    "player-destroyed-fortifier": "Inhibitor",
    "player-destroyed-base": "Nexus",
    "player-completed-slayBaron": "Baron",
    "player-completed-slayRiftHerald": "Rift Herald",
    "player-completed-slayVoraciousAtakhan": "Atakhan",
    "player-completed-slayVoidGrub": "Void Grub",
}


def esc(v):
    return html.escape(str(v))


def mmss(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def read_feed(series_id):
    path = DATA / "lol" / f"events_{series_id}_grid.jsonl.zst"
    last_state, timeline = None, []
    with zstd.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            for e in env["events"]:
                st = e.get("seriesState")
                if st:
                    last_state = st
                t = e["type"]
                label = KEY_EVENTS.get(t)
                if label is None and t.startswith("player-completed-slay") and t.endswith("Drake"):
                    label = t.removeprefix("player-completed-slay").replace("Drake", " Drake")
                if label is None or not st:
                    continue
                game = next((g for g in st["games"] if g.get("started") and not g.get("finished")),
                            st["games"][-1] if st["games"] else None)
                clock = game["clock"]["currentSeconds"] if game else 0
                actor = e["actor"]["state"]
                target = e["target"].get("state", {})
                team = actor.get("teamId") or actor.get("id")
                if t == "player-killed-player":
                    desc = f"{actor.get('name')} killed {target.get('name')}"
                elif e["actor"]["type"] == "player":
                    desc = f"{actor.get('name')} — {label}"
                else:
                    desc = f"{actor.get('name')} — {label}"
                timeline.append({"game": game["id"] if game else None, "clock": clock,
                                 "label": label, "desc": desc, "team": team})
    return last_state, timeline


def team_names(game):
    return {t["id"]: t["name"] for t in game["teams"]}


def render(series_id, state, timeline):
    teams = state["teams"]
    winner = next((t for t in teams if t.get("won")), None)
    out = [f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Series {esc(series_id)}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px auto;max-width:1100px;padding:0 16px;color:#1d1d1f;background:#fafafa}}
h1{{margin-bottom:4px}} h2{{margin-top:32px;border-bottom:2px solid #ddd;padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:12px 0;background:#fff;font-size:14px}}
th,td{{border:1px solid #ddd;padding:6px 8px;text-align:left}} th{{background:#f0f0f3}}
td.n{{text-align:right;font-variant-numeric:tabular-nums}}
.blue{{color:#1f5fbf;font-weight:600}} .red{{color:#c0392b;font-weight:600}}
td.items{{min-width:320px}} th{{white-space:nowrap}}
.win{{background:#e7f6ea}} .muted{{color:#777}} .wrap{{overflow-x:auto}}
.banner{{font-size:20px;padding:12px 16px;background:#e7f6ea;border:1px solid #9bd3a7;border-radius:6px}}
</style></head><body>
<h1>{esc(" vs ".join(t["name"] for t in teams))}</h1>
<div class="muted">Series {esc(series_id)} · {esc(state.get("format"))} · started {esc(state.get("startedAt"))} (UTC)</div>

<h2>1. Team vs Team</h2>
<table><tr><th>Team</th><th>Series score</th><th>Kills</th><th>Deaths</th><th>Structures destroyed</th><th>Result</th></tr>"""]
    for t in teams:
        out.append(f"<tr class='{'win' if t.get('won') else ''}'><td>{esc(t['name'])}</td>"
                   f"<td class=n>{t.get('score', 0)}</td><td class=n>{t.get('kills', 0)}</td>"
                   f"<td class=n>{t.get('deaths', 0)}</td><td class=n>{t.get('structuresDestroyed', 0)}</td>"
                   f"<td>{'Winner' if t.get('won') else 'Loss'}</td></tr>")
    out.append("</table>")

    for gi, g in enumerate(state["games"], 1):
        names = team_names(g)
        side = {t["id"]: t.get("side", "") for t in g["teams"]}
        gtitle = f"Game {gi}" if len(state["games"]) > 1 else "Game"
        out.append(f"<h2>2. Draft — {gtitle}</h2>"
                   f"<div class=muted>Patch {esc(g.get('titleVersion', {}).get('name', '?'))} · {esc(g['map']['name'])}</div>"
                   "<table><tr><th>#</th><th>Team</th><th>Side</th><th>Action</th><th>Champion</th></tr>")
        for d in g.get("draftActions", []):
            tid = d["drafter"]["id"]
            out.append(f"<tr><td class=n>{d['sequenceNumber']}</td><td class='{side.get(tid)}'>{esc(names.get(tid, tid))}</td>"
                       f"<td>{esc(side.get(tid))}</td><td>{'Pick' if d['type'] == 'pick' else 'Ban'}</td>"
                       f"<td>{esc(d['draftable']['name'])}</td></tr>")
        out.append("</table>")

        # Game state: team totals
        dur = g.get("clock", {}).get("currentSeconds", 0)
        out.append(f"<h2>3. Game state — {gtitle} (final, {mmss(dur)})</h2>"
                   "<h3>Team totals</h3><div class=wrap><table><tr><th>Team</th><th>Side</th><th>Kills</th><th>Deaths</th>"
                   "<th>Gold earned</th><th>Net worth</th><th>Towers</th><th>Dragons</th><th>Barons</th>"
                   "<th>Heralds</th><th>Void Grubs</th><th>Inhibitors</th></tr>")
        for t in g["teams"]:
            obj = {o["type"]: o["completionCount"] for o in t.get("objectives", [])}
            drakes = sum(v for k, v in obj.items() if k.startswith("slay") and k.endswith("Drake"))
            out.append(
                f"<tr class='{'win' if t.get('won') else ''}'><td class='{t.get('side')}'>{esc(t['name'])}</td><td>{esc(t.get('side'))}</td>"
                f"<td class=n>{t.get('kills', 0)}</td><td class=n>{t.get('deaths', 0)}</td>"
                f"<td class=n>{t.get('totalMoneyEarned', 0):,}</td><td class=n>{t.get('netWorth', 0):,}</td>"
                f"<td class=n>{obj.get('destroyTower', 0)}</td><td class=n>{drakes}</td>"
                f"<td class=n>{obj.get('slayBaron', 0)}</td><td class=n>{obj.get('slayRiftHerald', 0)}</td>"
                f"<td class=n>{obj.get('slayVoidGrub', 0)}</td><td class=n>{obj.get('destroyFortifier', 0)}</td></tr>")
        out.append("</table></div>")

        # Player box score
        out.append("<h3>Players</h3><div class=wrap><table><tr><th>Team</th><th>Player</th><th>Champion</th>"
                   "<th>Level</th><th>K</th><th>D</th><th>A</th><th>KDA</th><th>CS</th><th>Gold earned</th>"
                   "<th>Damage dealt</th><th>Damage taken</th><th>Vision</th><th>Final items</th></tr>")
        for t in g["teams"]:
            for p in t["players"]:
                obj = {o["type"]: o["completionCount"] for o in p.get("objectives", [])}
                units = {u["unitName"]: u["count"] for u in p.get("unitKills", [])}
                cs = units.get("minion", 0) + units.get("neutralMinion", 0)
                d = p.get("deaths", 0)
                k, a = p.get("kills", 0), p.get("killAssistsGiven", 0)
                kda = (k + a) / d if d else float(k + a)
                items = ", ".join(i["name"] for i in p.get("inventory", {}).get("items", []))
                out.append(
                    f"<tr><td class='{t.get('side')}'>{esc(t['name'])}</td><td>{esc(p['name'])}</td>"
                    f"<td>{esc(p.get('character', {}).get('name', ''))}</td><td class=n>{obj.get('increaseLevel', 0) + 1}</td>"
                    f"<td class=n>{k}</td><td class=n>{d}</td><td class=n>{a}</td><td class=n>{kda:.1f}</td>"
                    f"<td class=n>{cs}</td><td class=n>{p.get('totalMoneyEarned', 0):,}</td>"
                    f"<td class=n>{p.get('damageDealt', 0):,}</td><td class=n>{p.get('damageTaken', 0):,}</td>"
                    f"<td class=n>{p.get('visionScore', 0):.0f}</td><td class=items>{esc(items)}</td></tr>")
        out.append("</table></div>")

        # Key events timeline
        out.append("<h3>Key events</h3><table><tr><th>Game time</th><th>Team</th><th>Event</th><th>Detail</th></tr>")
        for ev in (x for x in timeline if x["game"] == g["id"]):
            tid = ev["team"]
            out.append(f"<tr><td class=n>{mmss(ev['clock'])}</td><td class='{side.get(tid, '')}'>{esc(names.get(tid, ''))}</td>"
                       f"<td>{esc(ev['label'])}</td><td>{esc(ev['desc'])}</td></tr>")
        out.append("</table>")

    out.append("<h2>4. Who wins</h2>")
    if winner:
        loser = next(t for t in teams if t is not winner)
        out.append(f"<div class=banner><b>{esc(winner['name'])}</b> win the series "
                   f"{winner.get('score', 0)}–{loser.get('score', 0)} over {esc(loser['name'])}.</div>")
    else:
        out.append("<div class=banner>No series winner recorded in the feed.</div>")
    out.append("<table><tr><th>Game</th><th>Winner</th><th>Duration</th><th>Final kills</th></tr>")
    for gi, g in enumerate(state["games"], 1):
        w = next((t["name"] for t in g["teams"] if t.get("won")), "—")
        kills = " – ".join(f"{t['name']} {t.get('kills', 0)}" for t in g["teams"])
        out.append(f"<tr><td>{gi}</td><td>{esc(w)}</td><td>{mmss(g.get('clock', {}).get('currentSeconds'))}</td><td>{esc(kills)}</td></tr>")
    out.append("</table><p class=muted>Match data provided by GRID. Hackathon use only.</p></body></html>")
    return "\n".join(out)


if __name__ == "__main__":
    sid = sys.argv[1] if len(sys.argv) > 1 else "2748702"
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / f"lol_{sid}.html"
    state, timeline = read_feed(sid)
    dest.write_text(render(sid, state, timeline), encoding="utf-8")
    print(f"wrote {dest}")
