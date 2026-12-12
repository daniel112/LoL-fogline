"""Jungler-focused report for one LoL GRID game: scrubbable pathing heatmap, control wards,
gank timers, objective contests/steals, and a per-jungler behaviour summary.

Usage:  python3 lol_jungle_report.py <seriesId> [gameNumber] [out.html]
Needs Python 3.14+. Output embeds derived data: keep it local, don't commit or share it.
"""
import bisect
import json
import math
import sys
from collections import Counter
from pathlib import Path

import lol_game_deepdive as dd

import os
ROOT = Path(__file__).resolve().parents[2] / "generated"  # output (git-ignored)
DATA = Path(os.environ.get("STL_DATA_DIR", Path(__file__).resolve().parents[3] / "stl-hackathon-2026-grid-starter"))
FOUNTAIN = {"blue": (394, 461), "red": (14340, 14391)}
LANE_PHASE = (150, 900)      # gank detection window: 2:30–15:00
GANK_RADIUS = 1800           # jungler within this of an enemy laner who is in lane
OBJ_RADIUS = 2000            # "near the objective" for contest/steal checks
EPIC = ("Drake", "Dragon", "baron", "riftHerald", "voidGrub", "voraciousAtakhan")
NICE_OBJ = {"riftHerald": "Rift Herald", "baron": "Baron", "voraciousAtakhan": "Atakhan",
            "elderDragon": "Elder Dragon", "riftScuttlerTop": "Top Scuttle", "riftScuttlerBot": "Bot Scuttle"}


def nice_obj(what):
    if what in NICE_OBJ:
        return NICE_OBJ[what]
    if what.startswith("voidGrub"):
        return "Void Grub"
    if what.endswith("Drake"):
        return what.removesuffix("Drake").capitalize() + " Drake"
    return what


class Tracker:
    """Position / alive lookup for any player at any game second."""

    def __init__(self, samples, kills):
        self.s = {pid: ([r[0] for r in rows], rows) for pid, rows in samples.items()}
        self.dead = {}
        for k in kills:
            self.dead.setdefault(k["victim"], []).append((k["t"], k["t"] + (k["respawn"] or 10)))

    def pos(self, pid, t):
        ts, rows = self.s.get(pid, ([], []))
        if not ts:
            return None
        i = bisect.bisect_right(ts, t)
        if i == 0:
            return rows[0][1], rows[0][2]
        if i == len(ts):
            return rows[-1][1], rows[-1][2]
        a, b = rows[i - 1], rows[i]
        if b[0] - a[0] > 20:           # long gap: don't invent a path
            return a[1], a[2]
        f = (t - a[0]) / max(b[0] - a[0], 1)
        return a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f

    def alive(self, pid, t):
        return not any(t0 <= t < t1 for t0, t1 in self.dead.get(pid, []))


def lane_of(z):
    return "Top" if z.startswith("Top") else "Mid" if z.startswith("Mid") else "Bot" if z.startswith("Bot") else None


def on_lane(x, y):
    """True if (x, y) is on a lane (incl. its side brushes): within ~1600u of the side-lane path, ~1100u of mid."""
    top = min(abs(x - 1300) if y > 1800 else 1e9, abs(y - 13500) if x < 13000 else 1e9)
    bot = min(abs(y - 1300) if x > 1800 else 1e9, abs(x - 13500) if y < 13000 else 1e9)
    mid = abs(x - y) / math.sqrt(2)
    return top < 1600 or bot < 1600 or mid < 1100


def find_ganks(jid, team_ids, enemy_ids, roles, tr, kills, samples):
    """A gank = jungler (alive, out of his jungle) within GANK_RADIUS of an enemy non-jungler who is in a lane,
    during the laning phase. Consecutive hits within 25s on the same lane are one gank."""
    enemy_laners = [p for p in enemy_ids if roles[p][0] != "Jungle"]
    hits = []
    for t, x, y, *_ in samples[jid]:
        if not (LANE_PHASE[0] <= t <= LANE_PHASE[1]) or not tr.alive(jid, t):
            continue
        if any(t0 <= t < t1 + 5 for t0, t1 in tr.dead.get(jid, [])):
            continue  # position isn't updated while dead / just respawned
        jz = dd.zone(x, y)
        if "base" in jz or dd.camp_at(x, y, 900):
            continue
        for e in enemy_laners:
            ep = tr.pos(e, t)
            if not ep or not tr.alive(e, t):
                continue
            lane = lane_of(dd.zone(*ep))
            if lane and math.dist((x, y), ep) < GANK_RADIUS:
                hits.append((t, lane, x, y, on_lane(x, y)))
                break
    ganks = []
    for t, lane, x, y, in_lane in hits:
        if ganks and ganks[-1]["lane"] == lane and t - ganks[-1]["t1"] <= 25:
            ganks[-1]["t1"] = t
            ganks[-1]["in_lane"] |= in_lane
        else:
            ganks.append({"t0": t, "t1": t, "lane": lane, "x": x, "y": y, "in_lane": in_lane})
    ganks = [g for g in ganks if g["in_lane"]]  # must actually step into the lane, not just pass by in river
    for g in ganks:
        win = [k for k in kills if g["t0"] - 5 <= k["t"] <= g["t1"] + 15]
        got = [k for k in win if k["killer"] in team_ids and k["victim"] in enemy_ids]
        lost = [k for k in win if k["victim"] == jid]
        if got and lost:
            g["outcome"], g["cls"] = f"trade ({len(got)} for jungler death)", "trade"
        elif got:
            g["outcome"], g["cls"] = f"kill ×{len(got)}" + (" (jg involved)" if any(
                k["killer"] == jid or jid in k["assists"] for k in got) else ""), "kill"
        elif lost:
            g["outcome"], g["cls"] = "jungler died", "died"
        else:
            g["outcome"], g["cls"] = "no kill (pressure / burned flash?)", "none"
    return ganks


def objective_contests(objectives, team_of, side_of, junglers, tr):
    """For each epic monster: who secured it, how many of each team were near, and whether it looks stolen."""
    out = []
    for o in objectives:
        if not o["type"].startswith("player-killed-") or not any(k in o["what"] for k in EPIC) or o["x"] is None:
            continue
        sec_team = team_of.get(o["pid"])
        if sec_team is None:
            continue
        near = Counter()
        jd = {}
        for pid, team in team_of.items():
            p = tr.pos(pid, o["t"])
            if p and tr.alive(pid, o["t"]):
                d = math.dist(p, (o["x"], o["y"]))
                if d < OBJ_RADIUS:
                    near[team] += 1
                if pid in junglers.values():
                    jd[team] = d
        other = next(t for t in side_of if t != sec_team)
        mine, theirs = near[sec_team], near[other]
        if theirs == 0:
            label = "uncontested"
        elif theirs > mine or (jd.get(other, 1e9) < 800 <= jd.get(sec_team, 1e9)):
            label = "POSSIBLE STEAL"
        else:
            label = "contested"
        out.append({**o, "name": nice_obj(o["what"]), "team": sec_team, "near_us": mine, "near_them": theirs,
                    "jg_dist_us": round(jd.get(sec_team, -1)), "jg_dist_them": round(jd.get(other, -1)),
                    "label": label, "by_jungler": o["pid"] == junglers[sec_team]})
    return out


def control_wards(lost_items, jid, side):
    """Control Ward 'lost' outside the fountain = placed (location ≈ jungler position, ward lands within ~600u)."""
    out = []
    for li in lost_items:
        if li["pid"] != jid or li["item"] != "Control Ward" or li["x"] is None:
            continue
        if min(math.dist((li["x"], li["y"]), f) for f in FOUNTAIN.values()) < 1800:
            continue  # used/sold in base — not a placement
        out.append({"t": li["t"], "x": li["x"], "y": li["y"], "zone": dd.zone(li["x"], li["y"], side)})
    return out


def first_back(samples, jid):
    for t, x, y, *_ in samples[jid]:
        if t > 90 and "base" in dd.zone(x, y):
            return t
    return None


def categorize(j, enemy):
    labels, why = [], []
    cleared = [s for s in j["route"] if s["cleared"]]
    enemy_camps = [s for s in cleared if s["side"] not in (None, j["side"])]
    fb = j["first_back"] or 9999
    first_gank = j["ganks"][0]["t0"] if j["ganks"] else None
    jungle_camps = [s for s in cleared if s["side"] is not None]
    own_camps = len(jungle_camps) - len(enemy_camps)
    if len(enemy_camps) >= 2:
        labels.append("Invader")
        why.append(f"{len(jungle_camps)} camps before first back ({dd.mmss(fb)}), {len(enemy_camps)} of them the enemy's: "
                   f"{', '.join(s['name'] for s in enemy_camps)}")
    elif len(jungle_camps) >= 5 and (first_gank is None or first_gank > fb):
        labels.append("Full-clear")
        why.append(f"{own_camps} own camps cleared before first back at {dd.mmss(fb)}, no gank before it")
    if first_gank is not None and first_gank < fb:
        labels.append("Ganker")
        why.append(f"first gank {dd.mmss(first_gank)} came before the first back")
    elif len(j["ganks"]) > len(enemy["ganks"]):
        labels.append("Ganker")
        why.append(f"{len(j['ganks'])} ganks vs enemy jungler's {len(enemy['ganks'])}")
    if not labels:
        labels.append("Farm / tempo")
        why.append("no strong invade or gank signal")
    return labels, why


def build(series_id, game_number):
    d = dd.read_game(series_id, game_number)
    g = d["game"]
    roles = dd.infer_roles(g, d["samples"])
    tr = Tracker(d["samples"], d["kills"])
    team_of, side_of, names, champs = {}, {}, {}, {}
    for team in g["teams"]:
        side_of[team["id"]] = team["side"]
        for p in team["players"]:
            team_of[p["id"]] = team["id"]
            names[p["id"]] = p["name"]
            champs[p["id"]] = p["character"]["name"]
    junglers = {team_of[pid]: pid for pid, (r, _) in roles.items() if r == "Jungle"}
    J = {}
    for tid, jid in junglers.items():
        side = side_of[tid]
        rows, visits, summary = dd.jungle_path(jid, side, d["samples"])
        team_ids = {p for p, t in team_of.items() if t == tid}
        enemy_ids = set(team_of) - team_ids
        J[tid] = {"pid": jid, "name": names[jid], "champ": champs[jid], "side": side, "team": tid,
                  "team_name": next(t["name"] for t in g["teams"] if t["id"] == tid),
                  "route": visits, "path_summary": summary, "first_back": first_back(d["samples"], jid),
                  "ganks": find_ganks(jid, team_ids, enemy_ids, roles, tr, d["kills"], d["samples"]),
                  "wards": control_wards(d["lost_items"], jid, side),
                  "samples": [[t, round(x), round(y)] for t, x, y, *_ in d["samples"][jid]],
                  "deaths": tr.dead.get(jid, []),
                  "kills": sum(1 for k in d["kills"] if k["killer"] == jid),
                  "assists": sum(1 for k in d["kills"] if jid in k["assists"]),
                  "gold": next(p for t in g["teams"] for p in t["players"] if p["id"] == jid).get("totalMoneyEarned", 0)}
    objs = objective_contests(d["objectives"], team_of, side_of, junglers, tr)
    tids = list(J)
    for tid in tids:
        other = J[tids[1] if tid == tids[0] else tids[0]]
        J[tid]["labels"], J[tid]["why"] = categorize(J[tid], other)
        J[tid]["objs"] = [o for o in objs if o["team"] == tid]
    # jungle gold diff over time (blue minus red), sampled every 15s
    tb, tr_ = next(t for t in tids if side_of[t] == "blue"), next(t for t in tids if side_of[t] == "red")
    gold_series = []
    for pid in (J[tb]["pid"], J[tr_]["pid"]):
        rows = d["samples"][pid]
        ts = [r[0] for r in rows]
        gold_series.append((ts, rows))
    dur = g.get("clock", {}).get("currentSeconds", 0)
    gdiff = []
    for t in range(0, dur + 1, 15):
        vals = []
        for ts, rows in gold_series:
            i = max(bisect.bisect_right(ts, t) - 1, 0)
            vals.append(rows[i][3])
        gdiff.append([t, vals[0] - vals[1]])
    return d, J, objs, dur, gdiff, (tb, tr_)


# ---------------------------------------------------------------- HTML

def render(series_id, d, J, objs, dur, gdiff, order, out_path):
    g = d["game"]
    esc, mmss = dd.esc, dd.mmss
    tb, trd = order
    teams = [J[tb], J[trd]]
    base_svg = dd.map_svg([], "basemap")
    payload = {
        "dur": dur,
        "jg": [{"name": j["name"], "champ": j["champ"], "side": j["side"], "samples": j["samples"],
                "deaths": j["deaths"], "wards": j["wards"],
                "ganks": [{k: gk[k] for k in ("t0", "t1", "lane", "x", "y", "outcome", "cls")} for gk in j["ganks"]]}
               for j in teams],
        "objs": [{"t": o["t"], "x": o["x"], "y": o["y"], "name": o["name"], "label": o["label"],
                  "side": J[o["team"]]["side"], "by": d["players"].get(o["pid"], {}).get("name", "?")} for o in objs],
        "gdiff": gdiff,
    }
    W = dd.MAP_PX

    def row(label, f):
        return f"<tr><th>{label}</th>" + "".join(f"<td>{f(j)}</td>" for j in teams) + "</tr>"

    def route_txt(j):
        cl = [s for s in j["route"] if s["cleared"]]
        steps = " → ".join(esc(s["label"]) for s in cl) or "—"
        return f"{steps}<div class='muted small'>first back {mmss(j['first_back']) if j['first_back'] else '—'}</div>"

    def wards_txt(j):
        if not j["wards"]:
            return "0"
        c = Counter(w["zone"] for w in j["wards"]).most_common(3)
        return (f"<b>{len(j['wards'])}</b> control wards<div class=small>most common: "
                + ", ".join(f"{esc(z)} ×{n}" for z, n in c) + "</div>")

    def gank_txt(j):
        if not j["ganks"]:
            return "0"
        by = Counter(gk["lane"] for gk in j["ganks"])
        succ = sum(1 for gk in j["ganks"] if gk["cls"] in ("kill", "trade"))
        return (f"<b>{len(j['ganks'])}</b> ganks before 15:00 ({succ} with a kill)<div class=small>"
                + ", ".join(f"{l} ×{n}" for l, n in by.items()) + f" · first at {mmss(j['ganks'][0]['t0'])}</div>")

    def obj_txt(j):
        mine = j["objs"]
        by_j = sum(1 for o in mine if o["by_jungler"])
        st = [o for o in mine if o["label"] == "POSSIBLE STEAL"]
        return (f"{len(mine)} epic monsters secured, <b>{by_j}</b> last-hit by the jungler"
                + (f"<div class=small><b>possible steals:</b> {', '.join(o['name'] + ' ' + mmss(o['t']) for o in st)}</div>" if st else ""))

    def labels_txt(j):
        return " ".join(f"<span class='lab'>{esc(lbl)}</span>" for lbl in j["labels"]) + \
            "<ul class=small>" + "".join(f"<li>{esc(w)}</li>" for w in j["why"]) + "</ul>"

    summary = ["<table class=summary><tr><th></th>" + "".join(
        f"<th class='{j['side']}'>{esc(j['name'])} — {esc(j['champ'])}<div class='small muted'>{esc(j['team_name'])}, {j['side']} side</div></th>"
        for j in teams) + "</tr>",
        row("Category", labels_txt),
        row("Initial pathing (clears to first back)", route_txt),
        row("Read", lambda j: f"<span class=small>{esc(j['path_summary'])}</span>"),
        row("Ganks (2:30–15:00)", gank_txt),
        row("Control wards placed", wards_txt),
        row("Objectives", obj_txt),
        row("Smite", lambda j: "<span class=muted small>Not in the feed — summoner spells are never recorded. "
                               "“Last-hit by jungler” on epic monsters (above) is the closest proxy for smite on objectives; "
                               "smite onto players can't be derived.</span>"),
        row("K / A · gold", lambda j: f"{j['kills']} / {j['assists']} · {j['gold']:,}"),
        "</table>"]

    gank_rows = []
    for j in teams:
        for gk in j["ganks"]:
            gank_rows.append(f"<tr><td class=n>{mmss(gk['t0'])}</td><td class=n>{mmss(gk['t1'])}</td>"
                             f"<td class='{j['side']}'>{esc(j['name'])}</td><td>{esc(gk['lane'])}</td>"
                             f"<td class='o-{gk['cls']}'>{esc(gk['outcome'])}</td>"
                             f"<td><button class=jump data-t='{gk['t0']}'>▶ scrub here</button></td></tr>")
    gank_rows.sort(key=lambda s: s)  # keep per-jungler order; table is short
    obj_rows = "".join(
        f"<tr><td class=n>{mmss(o['t'])}</td><td>{esc(o['name'])}</td><td class='{J[o['team']]['side']}'>"
        f"{esc(d['players'].get(o['pid'], {}).get('name', '?'))}{' (jg)' if o['by_jungler'] else ''}</td>"
        f"<td class=n>{o['near_us']} v {o['near_them']}</td><td class=n>{o['jg_dist_us'] if o['jg_dist_us'] >= 0 else 'dead'} / {o['jg_dist_them'] if o['jg_dist_them'] >= 0 else 'dead'}</td>"
        f"<td class='st-{o['label'].split()[-1].lower()}'>{esc(o['label'])}</td>"
        f"<td><button class=jump data-t='{o['t']}'>▶</button></td></tr>" for o in objs)
    ward_rows = "".join(
        f"<tr><td class=n>{mmss(w['t'])}</td><td class='{j['side']}'>{esc(j['name'])}</td><td>{esc(w['zone'])}</td>"
        f"<td class=n>{w['x']:.0f}, {w['y']:.0f}</td></tr>"
        for j in teams for w in j["wards"])

    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jungle Report {esc(series_id)}</title>
<style>
:root{{--bg:#fafafa;--fg:#1d1d1f;--card:#fff;--line:#ddd;--head:#f0f0f3;--muted:#6b6b70;--blue:#1f5fbf;--red:#c0392b}}
body{{font-family:system-ui,sans-serif;margin:24px auto;max-width:1200px;padding:0 16px;color:var(--fg);background:var(--bg)}}
h1{{margin-bottom:4px}} h2{{margin-top:32px;border-bottom:2px solid var(--line);padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:12px 0;background:var(--card);font-size:14px}}
th,td{{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}} th{{background:var(--head)}}
td.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.blue{{color:var(--blue);font-weight:600}} .red{{color:var(--red);font-weight:600}}
.muted{{color:var(--muted)}} .small{{font-size:12.5px}} .wrap{{overflow-x:auto}}
table.summary th:first-child{{width:180px}} table.summary td{{width:42%}}
.lab{{display:inline-block;padding:2px 9px;border-radius:12px;background:#222;color:#fff;font-size:13px;font-weight:600;margin:0 4px 4px 0}}
ul.small{{margin:4px 0 0 18px;padding:0}}
.o-kill{{color:#2b7a43;font-weight:600}} .o-trade{{color:#9a6b00;font-weight:600}} .o-died{{color:#c0392b;font-weight:600}} .o-none{{color:var(--muted)}}
.st-steal{{background:#fdecea;font-weight:700;color:#c0392b}} .st-contested{{background:#fff7e0}} .st-uncontested{{color:var(--muted)}}
.layout{{display:grid;grid-template-columns:minmax(300px,{W}px) 1fr;gap:20px;align-items:start}}
@media (max-width:860px){{.layout{{grid-template-columns:1fr}}}}
.mapwrap{{position:relative;width:100%;max-width:{W}px}}
.mapwrap svg,.mapwrap canvas{{width:100%;height:auto;display:block}}
.mapwrap canvas{{position:absolute;inset:0}}
svg.map{{border:1px solid var(--line);border-radius:6px}} svg .lbl{{font-size:8px;fill:#555}}
.controls{{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:12px 14px}}
.controls fieldset{{border:none;padding:0;margin:0 0 10px}} .controls legend{{font-weight:700;font-size:13px;margin-bottom:4px}}
.controls label{{display:inline-block;margin:2px 12px 2px 0;font-size:14px}}
.scrub{{display:flex;gap:10px;align-items:center;margin:10px 0}}
.scrub input[type=range]{{flex:1}}
#clock{{font:700 22px ui-monospace,monospace;min-width:70px}}
button{{font:inherit;padding:4px 10px;border:1px solid var(--line);border-radius:5px;background:var(--card);cursor:pointer}}
button.jump{{padding:1px 7px;font-size:12px}}
#status div{{font-size:14px;margin:3px 0}}
#gd{{width:100%;height:70px;display:block;margin-top:6px}}
.note{{background:#fff7e0;border:1px solid #ecd28b;border-radius:6px;padding:10px 14px;font-size:13.5px}}
</style></head><body>
<h1>Jungle report — {esc(" vs ".join(t["name"] for t in g["teams"]))}</h1>
<div class=muted>Series {esc(series_id)} · game {esc(g.get('sequenceNumber', 1))} · patch {esc(g.get('titleVersion', {}).get('name', '?'))} · {mmss(dur)}</div>

<h2>Jungler summary</h2>
{''.join(summary)}

<h2>Live map</h2>
<div class=layout>
 <div>
  <div class=mapwrap>{base_svg}<canvas id=cv width="{W * 2}" height="{W * 2}"></canvas></div>
  <div class=scrub><button id=play>▶ Play</button><input id=t type=range min=0 max={dur} value=0 step=1><span id=clock>0:00</span></div>
  <canvas id=gd width=1040 height=140></canvas>
  <div class="small muted">Jungler gold difference (blue − red). Line above the middle = blue jungler ahead.</div>
 </div>
 <div class=controls>
  <fieldset><legend>Junglers</legend>
   {''.join(f"<label><input type=checkbox class=jgsel data-i={i} checked> <span class='{j['side']}'>{esc(j['name'])} ({esc(j['champ'])})</span></label>" for i, j in enumerate(teams))}
  </fieldset>
  <fieldset><legend>Layers</legend>
   <label><input type=checkbox id=L_heat checked> Pathing heatmap</label>
   <label><input type=checkbox id=L_trail checked> Live trail</label>
   <label><input type=checkbox id=L_ward> Control wards</label>
   <label><input type=checkbox id=L_gank> Ganks</label>
   <label><input type=checkbox id=L_obj> Objectives / steals</label>
  </fieldset>
  <fieldset><legend>Heatmap window</legend>
   <label><input type=radio name=hw value=all checked> 0:00 → now</label>
   <label><input type=radio name=hw value=120> last 2 min</label>
   <label><input type=radio name=hw value=60> last 60 s</label>
  </fieldset>
  <fieldset><legend>Speed</legend>
   <label><input type=radio name=sp value=10> 10×</label><label><input type=radio name=sp value=30 checked> 30×</label><label><input type=radio name=sp value=90> 90×</label>
  </fieldset>
  <div id=status></div>
  <p class="small muted">Positions come from the snapshot attached to every GRID event (no fixed tick), linearly interpolated between snapshots; gaps over 20 s are held, not interpolated. A ✕ marks a dead jungler. Wards, ganks and objectives appear once the scrubber passes their time.</p>
 </div>
</div>

<h2>Gank timers</h2>
<p class="small muted">Gank = jungler alive (and not just respawned), away from camps and base, steps into a lane within {GANK_RADIUS} units of an enemy laner who is standing in a lane, between {mmss(LANE_PHASE[0])} and {mmss(LANE_PHASE[1])}. Hits on the same lane within 25 s are merged. Outcome looks at kills from 5 s before to 12 s after. This is a heuristic: lane-adjacent farming or crossing a lane can register.</p>
<div class=wrap><table class=small><tr><th>Start</th><th>End</th><th>Jungler</th><th>Lane</th><th>Outcome</th><th></th></tr>{''.join(gank_rows) or '<tr><td colspan=6>None detected</td></tr>'}</table></div>

<h2>Objectives — contested or stolen?</h2>
<p class="small muted">At the moment each epic monster dies: players alive within {OBJ_RADIUS} units of the killer, per team (securing v other), and each jungler's distance. <b>Possible steal</b> = the other team had more players there, or their jungler was within 800 units of it while the securing team's jungler wasn't. GRID has no smite events, so this can't confirm a smite steal.</p>
<div class=wrap><table class=small><tr><th>Clock</th><th>Objective</th><th>Secured by</th><th>Near (us v them)</th><th>Jg distance (us / them)</th><th>Read</th><th></th></tr>{obj_rows}</table></div>

<h2>Control wards</h2>
<div class=note>Only <b>Control Wards</b> are visible: the feed fires <code>player-lost-item</code> when one is used, with the jungler's position (the ward lands within ~600 units). Stealth/trinket wards, ward lifetimes and ward deaths are not in the feed. Control Wards “lost” in the fountain are sells/swaps and are excluded.</div>
<div class=wrap><table class=small><tr><th>Clock</th><th>Jungler</th><th>Zone</th><th>x, y</th></tr>{ward_rows or '<tr><td colspan=4>None</td></tr>'}</table></div>

<p class=muted>Match data provided by GRID. Hackathon use only — keep this file local.</p>

<script>
const D = {json.dumps(payload, separators=(",", ":"))};
const W = {W}, S = 2;  // canvas is 2x for sharpness
const cv = document.getElementById('cv'), cx = cv.getContext('2d');
const T = document.getElementById('t'), clock = document.getElementById('clock');
const COL = {{blue:[31,95,191], red:[192,57,43]}};
const px = (x,y) => [x/14800*W*S, (W - y/14800*W)*S];
const mmss = s => {{s=Math.max(0,Math.round(s)); return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');}};
const on = id => document.getElementById(id).checked;
const sel = () => [...document.querySelectorAll('.jgsel')].filter(c=>c.checked).map(c=>+c.dataset.i);
function pos(j, t) {{
  const s = j.samples; if (!s.length) return null;
  let lo = 0, hi = s.length - 1;
  if (t <= s[0][0]) return [s[0][1], s[0][2]];
  if (t >= s[hi][0]) return [s[hi][1], s[hi][2]];
  while (hi - lo > 1) {{ const m = (lo+hi)>>1; if (s[m][0] <= t) lo = m; else hi = m; }}
  const a = s[lo], b = s[hi];
  if (b[0] - a[0] > 20) return [a[1], a[2]];
  const f = (t - a[0]) / Math.max(b[0] - a[0], 1);
  return [a[1] + (b[1]-a[1])*f, a[2] + (b[2]-a[2])*f];
}}
const dead = (j,t) => j.deaths.some(([a,b]) => t >= a && t < b);
function heat(j, t) {{
  const win = document.querySelector('input[name=hw]:checked').value;
  const t0 = win === 'all' ? 0 : t - +win, N = 48, cell = W*S/N, grid = new Float32Array(N*N);
  for (let s = Math.max(0, Math.floor(t0)); s <= t; s += 2) {{   // every 2 game-seconds, interpolated
    if (dead(j, s)) continue;
    const p = pos(j, s); if (!p) continue;
    const [X, Y] = px(p[0], p[1]); const gx = Math.floor(X/cell), gy = Math.floor(Y/cell);
    for (let dx=-1; dx<=1; dx++) for (let dy=-1; dy<=1; dy++) {{
      const x = gx+dx, y = gy+dy; if (x<0||y<0||x>=N||y>=N) continue;
      grid[y*N+x] += (dx||dy) ? 0.35 : 1;
    }}
  }}
  let mx = 0; for (const v of grid) mx = Math.max(mx, v);
  if (!mx) return;
  const [r,g,b] = COL[j.side];
  for (let i = 0; i < N*N; i++) if (grid[i] > 0) {{
    cx.fillStyle = `rgba(${{r}},${{g}},${{b}},${{0.08 + 0.62*Math.sqrt(grid[i]/mx)}})`;
    cx.fillRect((i%N)*cell, Math.floor(i/N)*cell, cell+0.5, cell+0.5);
  }}
}}
function trail(j, t) {{
  const [r,g,b] = COL[j.side];
  cx.lineWidth = 3*S/2; cx.lineCap = 'round';
  let prev = null;
  for (let s = Math.max(0, t-45); s <= t; s += 1) {{
    const p = pos(j, s); if (!p) continue; const q = px(p[0], p[1]);
    if (prev && !dead(j, s) && Math.hypot(q[0]-prev[0], q[1]-prev[1]) < 60*S) {{
      cx.strokeStyle = `rgba(${{r}},${{g}},${{b}},${{0.15 + 0.85*(1-(t-s)/45)}})`;
      cx.beginPath(); cx.moveTo(prev[0], prev[1]); cx.lineTo(q[0], q[1]); cx.stroke();
    }}
    prev = q;
  }}
}}
function dot(j, t) {{
  const p = pos(j, t); if (!p) return; const [X, Y] = px(p[0], p[1]); const [r,g,b] = COL[j.side];
  cx.fillStyle = `rgb(${{r}},${{g}},${{b}})`; cx.strokeStyle = '#fff'; cx.lineWidth = 2*S;
  cx.beginPath(); cx.arc(X, Y, 8*S, 0, 7); cx.fill(); cx.stroke();
  cx.fillStyle = '#fff'; cx.font = `bold ${{9*S}}px system-ui`; cx.textAlign = 'center'; cx.textBaseline = 'middle';
  cx.fillText(dead(j,t) ? '✕' : j.champ[0], X, Y+0.5);
  cx.fillStyle = `rgb(${{r}},${{g}},${{b}})`; cx.font = `bold ${{10*S}}px system-ui`; cx.textAlign = 'left';
  cx.fillText(j.name, X + 11*S, Y - 9*S);
}}
function marker(x, y, side, shape, label) {{
  const [X, Y] = px(x, y); const [r,g,b] = COL[side];
  cx.fillStyle = `rgba(${{r}},${{g}},${{b}},0.9)`; cx.strokeStyle = '#fff'; cx.lineWidth = 1.5*S;
  cx.beginPath();
  if (shape === 'ward') {{ cx.moveTo(X, Y-7*S); cx.lineTo(X+6*S, Y); cx.lineTo(X, Y+7*S); cx.lineTo(X-6*S, Y); cx.closePath(); }}
  else if (shape === 'gank') {{ cx.moveTo(X, Y-8*S); cx.lineTo(X+7*S, Y+6*S); cx.lineTo(X-7*S, Y+6*S); cx.closePath(); }}
  else {{ cx.rect(X-6*S, Y-6*S, 12*S, 12*S); }}
  cx.fill(); cx.stroke();
  if (label) {{ cx.font = `${{9*S}}px system-ui`; cx.textAlign = 'left'; cx.textBaseline = 'middle'; cx.fillStyle = '#222';
    cx.fillText(label, X + 9*S, Y); }}
}}
function gold(t) {{
  const c = document.getElementById('gd'), g = c.getContext('2d'), w = c.width, h = c.height;
  g.clearRect(0,0,w,h);
  const mx = Math.max(500, ...D.gdiff.map(d => Math.abs(d[1])));
  const X = s => s / D.dur * w, Y = v => h/2 - v/mx*(h/2-8);
  g.strokeStyle = '#ccc'; g.beginPath(); g.moveTo(0, h/2); g.lineTo(w, h/2); g.stroke();
  g.lineWidth = 2.5; g.beginPath();
  D.gdiff.forEach(([s, v], i) => i ? g.lineTo(X(s), Y(v)) : g.moveTo(X(s), Y(v)));
  g.strokeStyle = '#555'; g.stroke();
  g.strokeStyle = '#000'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(X(t), 0); g.lineTo(X(t), h); g.stroke();
  let cur = 0; for (const [s, v] of D.gdiff) if (s <= t) cur = v;
  g.font = 'bold 22px system-ui'; g.fillStyle = cur >= 0 ? 'rgb(31,95,191)' : 'rgb(192,57,43)';
  g.fillText((cur >= 0 ? 'Blue jg +' : 'Red jg +') + Math.abs(cur) + 'g', 8, 24);
}}
function draw() {{
  const t = +T.value; clock.textContent = mmss(t);
  cx.clearRect(0, 0, cv.width, cv.height);
  const js = sel().map(i => D.jg[i]);
  if (on('L_heat')) js.forEach(j => heat(j, t));
  if (on('L_ward')) js.forEach(j => j.wards.filter(w => w.t <= t).forEach(w => marker(w.x, w.y, j.side, 'ward', mmss(w.t))));
  if (on('L_gank')) js.forEach(j => j.ganks.filter(k => k.t0 <= t).forEach(k => marker(k.x, k.y, j.side, 'gank', mmss(k.t0) + ' ' + k.lane)));
  if (on('L_obj')) D.objs.filter(o => o.t <= t).forEach(o => marker(o.x, o.y, o.side, 'obj',
      o.name + ' ' + mmss(o.t) + (o.label === 'POSSIBLE STEAL' ? ' ⚠ STEAL?' : '')));
  if (on('L_trail')) js.forEach(j => trail(j, t));
  js.forEach(j => dot(j, t));
  document.getElementById('status').innerHTML = D.jg.map(j => {{
    const p = pos(j, t), dd = dead(j, t);
    const g = j.ganks.find(k => t >= k.t0 && t <= k.t1 + 5);
    return `<div><span class=${{j.side}}>${{j.name}}</span>: ${{dd ? '<b>dead</b>' : 'alive'}} · ${{p ? Math.round(p[0]) + ', ' + Math.round(p[1]) : '—'}}${{g ? ' · <b>ganking ' + g.lane + '</b>' : ''}}</div>`;
  }}).join('');
  gold(t);
}}
let timer = null;
document.getElementById('play').onclick = e => {{
  if (timer) {{ clearInterval(timer); timer = null; e.target.textContent = '▶ Play'; return; }}
  if (+T.value >= D.dur) T.value = 0;
  e.target.textContent = '❚❚ Pause';
  timer = setInterval(() => {{
    const sp = +document.querySelector('input[name=sp]:checked').value;
    T.value = Math.min(D.dur, +T.value + sp / 10); draw();
    if (+T.value >= D.dur) document.getElementById('play').click();
  }}, 100);
}};
T.oninput = draw;
document.querySelectorAll('input').forEach(i => i.addEventListener('change', draw));
document.querySelectorAll('button.jump').forEach(b => b.onclick = () => {{
  T.value = b.dataset.t; draw(); document.querySelector('.layout').scrollIntoView({{behavior: 'smooth'}});
}});
T.value = 180; draw();
</script>
</body></html>"""
    out_path.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    sid = sys.argv[1] if len(sys.argv) > 1 else "2877354"
    gn = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / f"lol_{sid}_g{gn}_jungle.html"
    d, J, objs, dur, gdiff, order = build(sid, gn)
    render(sid, d, J, objs, dur, gdiff, order, dest)
    print(f"wrote {dest}")
    for j in J.values():
        print(j["name"], j["labels"], "| ganks:", [(dd.mmss(g["t0"]), g["lane"], g["outcome"]) for g in j["ganks"]],
              "| wards:", len(j["wards"]))
    for o in objs:
        print(dd.mmss(o["t"]), o["name"], o["label"], o["near_us"], "v", o["near_them"], o["jg_dist_us"], o["jg_dist_them"])
