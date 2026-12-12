"""Deep-dive one League of Legends GRID game: roles, early jungle pathing, kill detail,
and what the feed does / doesn't contain.

Usage:  python3 lol_game_deepdive.py <seriesId> [gameNumber] [out.html]
Needs Python 3.14+ (built-in zstd). Output contains derived data: don't commit it.
"""
import html
import json
import math
import sys
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import os
ROOT = Path(__file__).resolve().parents[2] / "generated"  # output (git-ignored)
DATA = Path(os.environ.get("STL_DATA_DIR", Path(__file__).resolve().parents[3] / "stl-hackathon-2026-grid-starter"))
EARLY = 300  # seconds of jungle pathing to study

# Summoner's Rift landmarks (game units, origin bottom-left = blue fountain).
CAMPS = {
    # blue-side jungle
    ("blue", "Blue Buff"): (3821, 8101), ("blue", "Gromp"): (2288, 8448),
    ("blue", "Wolves"): (3783, 6495), ("blue", "Raptors"): (6957, 5395),
    ("blue", "Red Buff"): (7772, 4030), ("blue", "Krugs"): (8394, 2641),
    # red-side jungle
    ("red", "Blue Buff"): (11032, 6982), ("red", "Gromp"): (12703, 6443),
    ("red", "Wolves"): (11008, 8387), ("red", "Raptors"): (7852, 9474),
    ("red", "Red Buff"): (7101, 10900), ("red", "Krugs"): (6317, 12216),
}
PITS = {"Top Scuttle": (4400, 9600), "Bot Scuttle": (10500, 5170),
        "Dragon pit": (9866, 4414), "Baron pit": (5007, 10471)}
# Which camps are "top side" for each jungle (the half of the jungle nearer top lane)
TOPSIDE = {"blue": {"Blue Buff", "Gromp", "Wolves"}, "red": {"Red Buff", "Krugs", "Raptors"}}
QUEST_ROLE = {"Top Lane Quest": "Top", "Jungle Quest": "Jungle", "Mid Lane Quest": "Mid",
              "Support Quest": "Support", "Bot Lane Quest": "Bot"}
SUPPORT_ITEMS = {"World Atlas", "Runic Compass", "Bounty of Worlds", "Celestial Opposition",
                 "Dream Maker", "Zaz'Zak's Realmspike", "Solstice Sleigh", "Bloodsong"}
ROLE_ORDER = ["Top", "Jungle", "Mid", "Bot", "Support"]


def esc(v):
    return html.escape(str(v))


def mmss(sec):
    sec = int(sec or 0)
    sign = "-" if sec < 0 else ""
    sec = abs(sec)
    return f"{sign}{sec // 60}:{sec % 60:02d}"


def zone(x, y, own_side=None):
    """Human-readable map zone for a position."""
    if x < 1800 and y < 1800:
        return "Blue base"
    if x > 13000 and y > 13000:
        return "Red base"
    best, bd = None, 1e9
    for (side, name), (cx, cy) in CAMPS.items():
        d = math.dist((x, y), (cx, cy))
        if d < bd:
            bd, best = d, (side, name)
    for name, (cx, cy) in PITS.items():
        d = math.dist((x, y), (cx, cy))
        if d < bd:
            bd, best = d, (None, name)
    if bd < 900:
        side, name = best
        if side is None:
            return name
        if own_side:
            return f"{'own' if side == own_side else 'ENEMY'} {name}"
        return f"{side} {name}"
    if x < 2600 or y > 12200:
        return "Top lane"
    if y < 2600 or x > 12200:
        return "Bot lane"
    if abs(x - y) < 1300:
        return "Mid lane"
    if abs((x + y) - 14800) < 1600:
        return "River (top)" if x < y else "River (bot)"
    if x + y < 14800:
        return "Blue jungle (top half)" if y > x else "Blue jungle (bot half)"
    return "Red jungle (top half)" if y > x else "Red jungle (bot half)"


def camp_at(x, y, radius=1000, scuttle_radius=600):
    """Nearest camp/scuttle to (x, y) if within range, else None."""
    best, bd = None, 1e9
    for (side, name), c in CAMPS.items():
        d = math.dist((x, y), c)
        if d < radius and d < bd:
            best, bd = (side, name), d
    for name, c in PITS.items():
        d = math.dist((x, y), c)
        if "Scuttle" in name and d < scuttle_radius and d < bd:
            best, bd = (None, name), d
    return best


def read_game(series_id, game_number=1):
    path = DATA / "lol" / f"events_{series_id}_grid.jsonl.zst"
    full = None
    import csv
    with open(DATA / "meta" / "games.csv", encoding="utf-8") as fh:
        game_id = next(r["game_id"] for r in csv.DictReader(fh)
                       if r["title"] == "lol" and r["series_id"] == str(series_id) and r["game_number"] == str(game_number))
    clock = None
    players = {}            # pid -> latest merged snapshot
    samples = defaultdict(list)  # pid -> [(t, x, y, gold, alive)]
    kills, ults, objectives, multikills, lost_items = [], [], [], [], []
    item_names = {}  # inventory item id -> name (lost-item events only carry the id)
    type_counts = Counter()
    level = Counter()

    with zstd.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            for e in env["events"]:
                t = e["type"]
                st = e.get("seriesState") or {}
                if e.get("includesFullState") and st:
                    full = st
                games = st.get("games") or []
                g = next((x for x in games if x.get("id") == game_id), None)
                if g is None:
                    continue
                type_counts[t] += 1
                if (g.get("clock") or {}).get("currentSeconds") is not None:
                    clock = g["clock"]["currentSeconds"]
                prev_gold = {pid: p.get("totalMoneyEarned") for pid, p in players.items()}
                for team in g.get("teams") or []:
                    for p in team.get("players") or []:
                        snap = players.setdefault(p["id"], {"teamId": team["id"]})
                        snap.update({k: v for k, v in p.items()})
                        for it in (p.get("inventory") or {}).get("items", []):
                            if it.get("name"):
                                item_names[it["id"]] = it["name"]
                        if "position" in p and clock is not None:
                            s = samples[p["id"]]
                            row = (clock, p["position"]["x"], p["position"]["y"],
                                   snap.get("totalMoneyEarned", 0), snap.get("alive", True))
                            if s and s[-1][0] == clock:
                                s[-1] = row
                            else:
                                s.append(row)

                a, tg = e.get("actor", {}), e.get("target", {})
                astate = a.get("state", {}) or {}
                tstate = tg.get("state", {}) or {}
                if t == "player-completed-increaseLevel":
                    level[a["id"]] += 1
                if t == "player-used-ability":
                    pos = (astate.get("game") or {}).get("position") or {}
                    ults.append({"t": clock, "pid": a["id"], "ability": tg["id"],
                                 "x": pos.get("x"), "y": pos.get("y")})
                elif t == "player-killed-player":
                    assisters = []
                    for team in (e.get("seriesStateDelta") or {}).get("games", [{}])[0].get("teams", []):
                        for p in team.get("players", []):
                            if p.get("killAssistsGiven") and p["id"] != a["id"]:
                                assisters.append(p["id"])
                    kg, vg = astate.get("game", {}), tstate.get("game", {})
                    vdelta = (tg.get("stateDelta") or {}).get("game", {})
                    bounty = None
                    if prev_gold.get(a["id"]) is not None and kg.get("totalMoneyEarned") is not None:
                        bounty = kg["totalMoneyEarned"] - prev_gold[a["id"]]
                    kills.append({
                        "t": clock, "killer": a["id"], "victim": tg["id"], "assists": assisters,
                        "kpos": kg.get("position"), "vpos": vg.get("position"),
                        "overkill": vdelta.get("currentHealth"), "respawn": (vdelta.get("respawnClock") or {}).get("currentSeconds"),
                        "first": bool(((a.get("stateDelta") or {}).get("game") or {}).get("firstKill")),
                        "bounty": bounty, "killer_gold": kg.get("netWorth"), "victim_gold": vg.get("netWorth"),
                    })
                elif t == "player-multikilled-player":
                    mk = ((a.get("stateDelta") or {}).get("game") or {}).get("multikills") or [{}]
                    multikills.append({"t": clock, "pid": a["id"], "n": mk[-1].get("numberOfKills")})
                elif (t.startswith("player-killed-") and t != "player-killed-player") or t in (
                        "player-destroyed-tower", "player-destroyed-fortifier", "player-destroyed-base"):
                    pos = (astate.get("game") or {}).get("position") or {}
                    objectives.append({"t": clock, "pid": a["id"], "what": tg.get("id"), "type": t,
                                       "x": pos.get("x"), "y": pos.get("y")})
                elif t == "player-lost-item":
                    pos = (astate.get("game") or {}).get("position") or {}
                    lost_items.append({"t": clock, "pid": a["id"], "item_id": tg.get("id"),
                                       "x": pos.get("x"), "y": pos.get("y")})

    if full is None:
        raise SystemExit("no full state in feed")
    fg = next(x for x in full["games"] if x["id"] == game_id)
    return {"series": full, "game": fg, "players": players, "samples": samples, "kills": kills,
            "ults": ults, "objectives": objectives, "multikills": multikills,
            "type_counts": type_counts, "level": level,
            "lost_items": [dict(li, item=item_names.get(li["item_id"])) for li in lost_items]}


def infer_roles(game, samples):
    """roles[] is empty in GRID LoL feeds, so infer from role-quest items, then fall back to heuristics."""
    out = {}
    for team in game["teams"]:
        left = {}
        for p in team["players"]:
            items = [i["name"] for i in p.get("inventory", {}).get("items", [])]
            quest = next((QUEST_ROLE[i] for i in items if i in QUEST_ROLE), None)
            supp = next((i for i in items if i in SUPPORT_ITEMS), None)
            units = {u["unitName"]: u["count"] for u in p.get("unitKills", [])}
            if quest:
                out[p["id"]] = (quest, f"holds “{next(i for i in items if i in QUEST_ROLE)}” item")
            elif supp:
                out[p["id"]] = ("Support", f"support item “{supp}”")
            else:
                left[p["id"]] = (p, units)
        used = {r for pid, (r, _) in out.items() if pid in {p["id"] for p in team["players"]}}
        # jungle = most neutral-monster CS among the rest
        if "Jungle" not in used and left:
            jid = max(left, key=lambda pid: left[pid][1].get("neutralMinion", 0))
            out[jid] = ("Jungle", f"most jungle CS ({left[jid][1].get('neutralMinion', 0)})")
            left.pop(jid); used.add("Jungle")
        # Support: support item, else lowest total CS
        if "Support" not in used and left:
            sid = min(left, key=lambda pid: sum(left[pid][1].values()))
            out[sid] = ("Support", "lowest CS on team, no role-quest item")
            left.pop(sid); used.add("Support")
        sup = next((pid for pid, (r, _) in out.items() if r == "Support" and pid in {p["id"] for p in team["players"]}), None)

        def early(pid, t0=90, t1=480):
            return {t: (x, y) for t, x, y, *_ in samples.get(pid, []) if t0 <= t <= t1}
        # Bot = whoever spends the early game next to the support (robust to lane swaps)
        if "Bot" not in used and left and sup:
            sp = early(sup)

            def duo_dist(pid):
                e = early(pid)
                ds = [math.dist(e[t], sp[t]) for t in e if t in sp]
                return sum(ds) / len(ds) if ds else 1e9
            bid = min(left, key=duo_dist)
            out[bid] = ("Bot", f"no role-quest item; stays ~{duo_dist(bid):.0f} units from the support in the first 8 min")
            left.pop(bid); used.add("Bot")
        # Mid = closest to the mid-lane diagonal; Top = whoever is left
        if "Mid" not in used and left:
            def mid_off(pid):
                e = early(pid).values()
                return sum(abs(x - y) for x, y in e) / max(len(e), 1)
            mid = min(left, key=mid_off)
            out[mid] = ("Mid", f"no role-quest item; avg {mid_off(mid):.0f} units off the mid diagonal early")
            left.pop(mid); used.add("Mid")
        for pid in left:
            r = next((r for r in ROLE_ORDER if r not in used), "?")
            out[pid] = (r, "no role-quest item; remaining slot")
            used.add(r)
    return out


def jungle_path(pid, side, samples):
    """Return (rows, summary) for one jungler's first EARLY seconds."""
    rows = []
    prev = None
    for t, x, y, gold, alive in samples.get(pid, []):
        if t < 0 or t > EARLY:
            continue
        extra = None
        if prev is not None:
            dt = t - prev[0]
            passive = 2.04 * dt if t > 65 else 0
            extra = round(gold - prev[3] - passive)
        rows.append({"t": t, "x": x, "y": y, "zone": zone(x, y, side), "gold": gold,
                     "extra": extra, "alive": alive, "camp": camp_at(x, y)})
        prev = (t, x, y, gold)
    # camp visit sequence, from 0:40 (leash) until first recall.
    # Camp deaths are not events: their gold only shows up in the NEXT snapshot, often after the
    # jungler has walked off. So gold gained in a gap is credited to the last camp visited,
    # and a visit only counts as a clear if it earned >= CLEAR_GOLD; otherwise it is "passing through".
    CLEAR_GOLD = 40
    visits, last = [], None
    for r in rows:
        if r["zone"] in ("Blue base", "Red base") and r["t"] > 90:
            break  # first back
        if r["t"] < 40:
            continue
        if last is not None and r["extra"]:
            last["gold"] += max(r["extra"], 0)
        c = camp_at(r["x"], r["y"], 1050)
        if not c:
            continue
        cside, name = c
        label = name if cside is None else (name if cside == side else f"ENEMY {name}")
        half = ("top" if "Top" in name else "bot") if cside is None else ("top" if name in TOPSIDE[cside] else "bot")
        if last is None or last["label"] != label:
            last = {"label": label, "t0": r["t"], "t1": r["t"], "side": cside, "name": name, "half": half, "gold": 0}
            visits.append(last)
        else:
            last["t1"] = r["t"]
    # a camp can't be cleared again before it respawns (buffs 5:00, small camps 2:15); gold on such a
    # revisit is really the tail of the previous clear, so hand it back.
    last_clear = {}
    prev_cleared = None
    for v in visits:
        respawn = 300 if "Buff" in v["name"] else 135
        lc = last_clear.get(v["label"])
        if lc is not None and v["t0"] - lc < respawn and "Scuttle" not in v["name"]:
            v["cleared"] = False
            v["note"] = "revisit — camp not respawned yet"
            if prev_cleared is not None:
                prev_cleared["gold"] += v["gold"]
            continue
        v["cleared"] = v["gold"] >= CLEAR_GOLD
        if v["cleared"]:
            last_clear[v["label"]] = v["t1"]
            prev_cleared = v
    # route = cleared camps only, merging repeats split by a pass-through
    seq = []
    for v in visits:
        if not v["cleared"]:
            continue
        if seq and seq[-1]["label"] == v["label"]:
            seq[-1]["t1"] = v["t1"]
            seq[-1]["gold"] += v["gold"]
        else:
            seq.append(dict(v))
    seq_all = visits
    if not seq:
        return rows, visits, "No camp clears detected"
    start = seq[0]
    own = "own" if start["side"] == side else ("ENEMY" if start["side"] else "neutral")
    summary = (f"Starts at {own} {start['name']} ({start['half']} side of the map) at {mmss(start['t0'])}. "
               f"Route to first back: " + " → ".join(s["label"] for s in seq) + ". ")
    halves = []
    for s_ in seq:
        if not halves or halves[-1] != s_["half"]:
            halves.append(s_["half"])
    summary += "Map direction: " + " → ".join(halves) + "."
    inv = [s_ for s_ in seq if s_["side"] not in (None, side)]
    if inv:
        summary += f" Invades enemy {', '.join(dict.fromkeys(s_['name'] for s_ in inv))} (first at {mmss(inv[0]['t0'])})."
    return rows, seq_all, summary


# ---------- rendering ----------

MAP_PX = 520


def to_svg(x, y):
    return x / 14800 * MAP_PX, MAP_PX - y / 14800 * MAP_PX


def map_svg(layers, idattr):
    s = [f'<svg id="{idattr}" viewBox="0 0 {MAP_PX} {MAP_PX}" class="map" role="img" aria-label="Summoner\'s Rift positions">',
         f'<rect width="{MAP_PX}" height="{MAP_PX}" fill="#eef1ea"/>']
    # lanes, river
    lane = "#d9d3c4"
    for pts in [[(1300, 1800), (1300, 13500), (13000, 13500)], [(1800, 1300), (13500, 1300), (13500, 13000)],
                [(1500, 1500), (13300, 13300)]]:
        s.append('<polyline fill="none" stroke="%s" stroke-width="22" stroke-linecap="round" points="%s"/>'
                 % (lane, " ".join("%.0f,%.0f" % to_svg(*p) for p in pts)))
    s.append('<polyline fill="none" stroke="#cfe3f0" stroke-width="30" points="%s"/>'
             % " ".join("%.0f,%.0f" % to_svg(*p) for p in [(2300, 12500), (12500, 2300)]))
    for (bx, by), col in [((600, 600), "#1f5fbf"), ((14200, 14200), "#c0392b")]:
        X, Y = to_svg(bx, by)
        s.append(f'<circle cx="{X:.0f}" cy="{Y:.0f}" r="22" fill="{col}" opacity=".25"/>')
    for (side, name), (cx, cy) in CAMPS.items():
        X, Y = to_svg(cx, cy)
        col = "#1f5fbf" if side == "blue" else "#c0392b"
        s.append(f'<circle cx="{X:.0f}" cy="{Y:.0f}" r="5" fill="#fff" stroke="{col}" stroke-width="1.5"/>'
                 f'<text x="{X + 7:.0f}" y="{Y + 3:.0f}" class="lbl">{esc(name)}</text>')
    for name, (cx, cy) in PITS.items():
        X, Y = to_svg(cx, cy)
        s.append(f'<rect x="{X - 5:.0f}" y="{Y - 5:.0f}" width="10" height="10" fill="#fff" stroke="#7a6a2a"/>'
                 f'<text x="{X + 7:.0f}" y="{Y + 3:.0f}" class="lbl">{esc(name)}</text>')
    s.extend(layers)
    s.append("</svg>")
    return "\n".join(s)


def path_layer(rows, color, cls):
    # split the line where the player teleported (recall/death): >1200 units/s
    segs, prev = [[]], None
    for r in (r for r in rows if r["t"] >= 15):
        if prev and math.dist((r["x"], r["y"]), (prev["x"], prev["y"])) > 1200 * max(r["t"] - prev["t"], 1):
            segs.append([])
        segs[-1].append(to_svg(r["x"], r["y"]))
        prev = r
    out = [f'<g class="{cls}">'] + [
        f'<polyline fill="none" stroke="{color}" stroke-width="2.5" stroke-opacity=".8" points="%s"/>'
        % " ".join("%.1f,%.1f" % p for p in seg) for seg in segs if len(seg) > 1]
    last_label = -99
    for r in rows:
        if r["t"] < 15:
            continue
        X, Y = to_svg(r["x"], r["y"])
        out.append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="3" fill="{color}"><title>{mmss(r["t"])} {esc(r["zone"])}</title></circle>')
        if r["t"] - last_label >= 30:
            out.append(f'<text x="{X + 5:.0f}" y="{Y - 5:.0f}" class="tl" fill="{color}">{mmss(r["t"])}</text>')
            last_label = r["t"]
    out.append("</g>")
    return "\n".join(out)


def render(series_id, d, out_path):
    g, full = d["game"], d["series"]
    pmeta, team_of, side_of = {}, {}, {}
    for team in g["teams"]:
        side_of[team["id"]] = team["side"]
        for p in team["players"]:
            pmeta[p["id"]] = p
            team_of[p["id"]] = team
    roles = infer_roles(g, d["samples"])

    def who(pid, short=False):
        p = pmeta.get(pid, {})
        r = roles.get(pid, ("?", ""))[0]
        side = team_of[pid]["side"] if pid in team_of else ""
        champ = p.get("character", {}).get("name", "?")
        txt = f"{p.get('name', pid)} ({champ}{'' if short else ', ' + r})"
        return f"<span class='{side}'>{esc(txt)}</span>"

    teams = g["teams"]
    winner = next((t for t in teams if t.get("won")), None)
    dur = g.get("clock", {}).get("currentSeconds", 0)
    out = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Game Deep Dive {esc(series_id)}</title>
<style>
:root{{--bg:#fafafa;--fg:#1d1d1f;--card:#fff;--line:#ddd;--head:#f0f0f3;--muted:#6b6b70;--blue:#1f5fbf;--red:#c0392b;--ok:#e7f6ea;--okb:#9bd3a7;--no:#fdecea;--nob:#f0b2ab;--part:#fff7e0;--partb:#ecd28b}}
body{{font-family:system-ui,sans-serif;margin:24px auto;max-width:1150px;padding:0 16px;color:var(--fg);background:var(--bg)}}
h1{{margin-bottom:4px}} h2{{margin-top:36px;border-bottom:2px solid var(--line);padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:12px 0;background:var(--card);font-size:14px}}
th,td{{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}} th{{background:var(--head);white-space:nowrap}}
td.n{{text-align:right;font-variant-numeric:tabular-nums}}
.blue{{color:var(--blue);font-weight:600}} .red{{color:var(--red);font-weight:600}}
.muted{{color:var(--muted)}} .wrap{{overflow-x:auto}} .small{{font-size:12.5px}}
.win{{background:var(--ok)}}
.answer{{background:var(--card);border:1px solid var(--line);border-left:5px solid #555;border-radius:6px;padding:12px 16px;margin:12px 0}}
.answer b.q{{display:block;margin-bottom:4px}}
.yes{{background:var(--ok);border-color:var(--okb)}} .no{{background:var(--no);border-color:var(--nob)}} .part{{background:var(--part);border-color:var(--partb)}}
.tag{{display:inline-block;padding:1px 7px;border-radius:10px;font-size:12px;font-weight:600;border:1px solid}}
.grid2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
svg.map{{width:100%;max-width:{MAP_PX}px;height:auto;border:1px solid var(--line);border-radius:6px;background:#eef1ea}}
svg .lbl{{font-size:8px;fill:#555}} svg .tl{{font-size:9px;font-weight:700}}
.legend span{{margin-right:14px}} label{{margin-right:14px;font-size:14px}}
code{{background:var(--head);padding:1px 4px;border-radius:3px}}
</style></head><body>
<h1>{esc(" vs ".join(t["name"] for t in teams))} — game deep dive</h1>
<div class="muted">Series {esc(series_id)} · {esc(full.get("format"))} · Patch {esc(g.get("titleVersion", {}).get("name", "?"))} · duration {mmss(dur)} ·
winner <b>{esc(winner["name"] if winner else "—")}</b> · source: <code>lol/events_{esc(series_id)}_grid.jsonl.zst</code></div>
"""]

    # ---------- Answers up-front ----------
    tc = d["type_counts"]
    ult_names = Counter(u["ability"].rsplit("-", 1)[-1] for u in d["ults"])
    jung = {team["id"]: next((pid for pid, (r, _) in roles.items() if r == "Jungle" and team_of[pid]["id"] == team["id"]), None)
            for team in teams}
    paths = {}
    for team in teams:
        pid = jung[team["id"]]
        if pid:
            paths[pid] = jungle_path(pid, team["side"], d["samples"])
    avg_gap = {}
    for pid in jung.values():
        ts = [r["t"] for r in paths[pid][0] if r["t"] >= 60]
        if len(ts) > 1:
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            avg_gap[pid] = (sum(gaps) / len(gaps), max(gaps), len(ts))
    gap_txt = "; ".join(f"{esc(pmeta[pid]['name'])}: {n} samples 1:00–5:00, avg gap {a:.1f}s, max gap {m}s"
                        for pid, (a, m, n) in avg_gap.items())

    out.append("<h2>Answers</h2>")
    out.append(f"""<div class="answer part"><b class="q">1. Do we know who is playing what role (pro name + champion)?</b>
<b>Name + champion: yes, directly.</b> Every player has <code>name</code> and <code>character.name</code> (also in <code>meta/rosters.csv</code>).
<b>Role: not directly</b> — the <code>roles</code> field exists but is empty (<code>[]</code> or <code>null</code>) in every LoL feed we checked.
It has to be inferred. On 2026 patches (16.x) it's reliable: each player carries a role-quest item
(<i>Top Lane Quest, Jungle Quest, Mid Lane Quest, Support Quest</i>); the bot laner is the one without one.
On 2025 feeds (no quest items) fall back to support item + most jungle CS + early lane position. See <a href="#roles">Roles</a>.</div>""")
    out.append(f"""<div class="answer part"><b class="q">2. How granular is event tracking — can we reconstruct a jungler's first 5 minutes?</b>
<b>Mostly yes, but indirectly.</b> There is no dedicated movement/heartbeat event. However, <i>every</i> event's <code>seriesState</code> snapshots
the current <code>position</code> and gold of all 10 players, and early game is busy (item buys, level-ups, consumables), so positions arrive every few seconds.
In this game: {gap_txt}. That's enough to read the clear order (camp by camp), side of start, invades and scuttle contests — see <a href="#jungle">Jungle pathing</a>.
<b>Not available:</b> individual small-camp kills (gromp, wolves, raptors, krugs, buffs are not events — only scuttles, drakes, grubs, herald, baron, Atakhan are),
wards placed, or a fixed-rate tick. Camp clears are inferred from position + gold jumps.</div>""")
    out.append(f"""<div class="answer part"><b class="q">3. For each kill: do we have assists, damage, summoner spells?</b>
<span class="tag" style="border-color:#3a9a55;color:#2b7a43">Assists: YES</span> — per kill, from <code>seriesStateDelta</code> (players whose <code>killAssistsGiven</code> went up) and the killer's <code>killAssistsReceivedFromPlayer</code>.<br>
<span class="tag" style="border-color:#3a9a55;color:#2b7a43">Also per kill</span> — killer &amp; victim positions, victim overkill (negative <code>currentHealth</code>), death timer, first-blood flag, killer gold before/after (≈ bounty), multikill events.<br>
<span class="tag" style="border-color:#c0392b;color:#c0392b">Damage per kill: NO</span> — no damage events and <code>damageDealtSources/Targets</code> are empty. Only end-of-game totals (<code>damageDealt</code>, <code>damageTaken</code>, <code>damagePercentage</code>).<br>
<span class="tag" style="border-color:#c0392b;color:#c0392b">Summoner spells: NO</span> — <code>abilities</code> lists only Q/W/E/R, and <code>player-used-ability</code> only fires for <b>ultimates (R)</b>: {", ".join(f"{k.upper()}×{v}" for k, v in ult_names.items())}.
We can say which ults were cast near a kill (shown below), but not Flash/Ignite/Smite or basic abilities.</div>""")

    # ---------- Roles ----------
    out.append("<h2 id='roles'>Roles &amp; box score</h2><div class=wrap><table><tr><th>Team</th><th>Role (inferred)</th><th>Player</th><th>Champion</th><th>How role was inferred</th>"
               "<th>Level</th><th>K/D/A</th><th>CS (lane+jg)</th><th>Gold</th><th>Damage dealt</th><th>Dmg %</th><th>Ults cast</th></tr>")
    ult_by = Counter(u["pid"] for u in d["ults"])
    for team in teams:
        for p in sorted(team["players"], key=lambda p: ROLE_ORDER.index(roles.get(p["id"], ("?",))[0]) if roles.get(p["id"], ("?",))[0] in ROLE_ORDER else 9):
            r, why = roles.get(p["id"], ("?", ""))
            units = {u["unitName"]: u["count"] for u in p.get("unitKills", [])}
            lvl = next((o["completionCount"] for o in p.get("objectives", []) if o["type"] == "increaseLevel"), 0) + 1
            out.append(f"<tr><td class='{team['side']}'>{esc(team['name'])}</td><td><b>{esc(r)}</b></td><td>{esc(p['name'])}</td>"
                       f"<td>{esc(p['character']['name'])}</td><td class='small muted'>{esc(why)}</td><td class=n>{lvl}</td>"
                       f"<td class=n>{p.get('kills', 0)}/{p.get('deaths', 0)}/{p.get('killAssistsGiven', 0)}</td>"
                       f"<td class=n>{units.get('minion', 0)}+{units.get('neutralMinion', 0)}</td>"
                       f"<td class=n>{p.get('totalMoneyEarned', 0):,}</td><td class=n>{p.get('damageDealt', 0):,}</td>"
                       f"<td class=n>{p.get('damagePercentage', 0):.1f}</td><td class=n>{ult_by[p['id']]}</td></tr>")
    out.append("</table></div>")

    # ---------- Jungle ----------
    out.append(f"<h2 id='jungle'>Jungle pathing — first {EARLY // 60} minutes</h2>"
               "<p class='muted small'>Positions come from the <code>seriesState</code> snapshot attached to every event. "
               "GRID has no event when a small camp dies, so clears are inferred: gold gained between snapshots (minus ~2.04 g/s passive income) "
               "is credited to the last camp the jungler stood at, because the gold usually appears in the next snapshot after they've walked off. "
               "A visit with ≥40 credited gold counts as a clear; less is “passing through”. Camp = nearest camp within 1050 units (scuttle 600). Map is drawn bottom-left = blue base.</p>")
    colors = {"blue": "#1f5fbf", "red": "#c0392b"}
    layers = []
    for team in teams:
        pid = jung[team["id"]]
        if pid:
            layers.append(path_layer(paths[pid][0], colors[team["side"]], f"jp-{team['side']}"))
    out.append("<div class=grid2><div>")
    out.append("<div class=legend>" + "".join(
        f"<label><input type=checkbox checked onchange=\"document.querySelectorAll('.jp-{t['side']}').forEach(e=>e.style.display=this.checked?'':'none')\"> "
        f"<span class='{t['side']}'>{esc(pmeta[jung[t['id']]]['name'])} ({esc(pmeta[jung[t['id']]]['character']['name'])})</span></label>"
        for t in teams if jung[t["id"]]) + "</div>")
    out.append(map_svg(layers, "jmap"))
    out.append("</div><div>")
    for team in teams:
        pid = jung[team["id"]]
        if not pid:
            continue
        rows, seq, summary = paths[pid]
        out.append(f"<h3 class='{team['side']}'>{esc(pmeta[pid]['name'])} — {esc(pmeta[pid]['character']['name'])} ({esc(team['side'])} side)</h3>"
                   f"<div class='answer'><b>Read:</b> {esc(summary)}</div>"
                   "<table class=small><tr><th>Camp / area</th><th>Near it from</th><th>To</th><th>Gold credited</th><th>Read as</th></tr>")
        for s in seq:
            st = "<b>cleared</b>" if s["cleared"] else f"<span class=muted>{esc(s.get('note', 'passing through'))}</span>"
            out.append(f"<tr{'' if s['cleared'] else ' class=muted'}><td>{esc(s['label'])}</td><td class=n>{mmss(s['t0'])}</td><td class=n>{mmss(s['t1'])}</td><td class=n>{s['gold']:+d}</td><td>{st}</td></tr>")
        out.append("</table>")
    out.append("</div></div>")
    for team in teams:
        pid = jung[team["id"]]
        if not pid:
            continue
        rows = paths[pid][0]
        out.append(f"<details><summary><b class='{team['side']}'>{esc(pmeta[pid]['name'])}</b> — every position sample (0:00–{mmss(EARLY)}, {len(rows)} rows)</summary>"
                   "<div class=wrap><table class=small><tr><th>Clock</th><th>x</th><th>y</th><th>Zone</th><th>Total gold</th><th>Extra gold vs prev</th></tr>")
        for r in rows:
            out.append(f"<tr><td class=n>{mmss(r['t'])}</td><td class=n>{r['x']:.0f}</td><td class=n>{r['y']:.0f}</td><td>{esc(r['zone'])}</td>"
                       f"<td class=n>{r['gold']}</td><td class=n>{'' if r['extra'] is None else r['extra']}</td></tr>")
        out.append("</table></div></details>")

    # ---------- Kills ----------
    out.append("<h2 id='kills'>Every kill — what's attached</h2>"
               "<p class='muted small'>Ultimates column: R casts by the killer, victim or assisters in the 10 s before the kill (the only abilities GRID tracks). "
               "Bounty ≈ killer's gold earned since the previous event (includes a little passive/CS gold).</p>"
               "<div class=wrap><table class=small><tr><th>Clock</th><th>Killer</th><th>Victim</th><th>Assists</th><th>Where</th>"
               "<th>Bounty≈</th><th>Overkill</th><th>Death timer</th><th>Ults cast (−10s)</th><th>Flags</th></tr>")
    mk_at = defaultdict(list)
    for m in d["multikills"]:
        mk_at[(m["t"], m["pid"])].append(m["n"])
    kill_dots = []
    for k in d["kills"]:
        involved = {k["killer"], k["victim"], *k["assists"]}
        uc = [u for u in d["ults"] if u["pid"] in involved and k["t"] - 10 <= u["t"] <= k["t"]]
        ult_txt = ", ".join(f"{pmeta[u['pid']]['name']}: {u['ability']} @{mmss(u['t'])}" for u in uc) or "—"
        flags = []
        if k["first"]:
            flags.append("First blood")
        for n in mk_at.get((k["t"], k["killer"]), []):
            flags.append(f"Multikill ×{n}")
        vp = k["vpos"] or {}
        where = zone(vp.get("x", 0), vp.get("y", 0)) if vp else "?"
        out.append(f"<tr><td class=n>{mmss(k['t'])}</td><td>{who(k['killer'])}</td><td>{who(k['victim'])}</td>"
                   f"<td>{', '.join(who(a, True) for a in k['assists']) or '<span class=muted>solo</span>'}</td>"
                   f"<td>{esc(where)}</td><td class=n>{'' if k['bounty'] is None else k['bounty']}</td>"
                   f"<td class=n>{'' if k['overkill'] is None else k['overkill']}</td><td class=n>{'' if k['respawn'] is None else str(k['respawn']) + 's'}</td>"
                   f"<td>{esc(ult_txt)}</td><td>{esc(', '.join(flags))}</td></tr>")
        if vp:
            X, Y = to_svg(vp["x"], vp["y"])
            col = colors[side_of[team_of[k["killer"]]["id"]]]
            kill_dots.append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="6" fill="{col}" fill-opacity=".75" stroke="#fff">'
                             f'<title>{mmss(k["t"])} {esc(pmeta[k["killer"]]["name"])} → {esc(pmeta[k["victim"]]["name"])}</title></circle>'
                             f'<text x="{X + 7:.0f}" y="{Y + 3:.0f}" class="tl" fill="{col}">{mmss(k["t"])}</text>')
    out.append("</table></div>")
    out.append("<div class=grid2><div><h3>Kill map</h3><p class='muted small'>Dot = victim position, colour = killer's team.</p>"
               + map_svg(kill_dots, "kmap") + "</div><div><h3>Objectives</h3><table class=small><tr><th>Clock</th><th>Player</th><th>Objective</th></tr>")
    for o in d["objectives"]:
        if o["pid"] not in pmeta:
            continue
        out.append(f"<tr><td class=n>{mmss(o['t'])}</td><td>{who(o['pid'], True)}</td><td>{esc(o['what'])}</td></tr>")
    out.append("</table></div></div>")

    # ---------- Data availability matrix ----------
    out.append("<h2>What the LoL feed does and doesn't contain</h2><table><tr><th>Data</th><th>Available?</th><th>Where / notes</th></tr>")
    matrix = [
        ("Player name, champion", "yes", "<code>players[].name</code>, <code>character.name</code>; also <code>meta/rosters.csv</code>"),
        ("Role / lane", "infer", "<code>roles</code> is empty. Infer from role-quest items (2026) or CS + early position (2025)"),
        ("Draft order (picks/bans)", "yes", "<code>draftActions</code>, <code>team-picked/banned-character</code>"),
        ("Player positions over time", "partial", "Snapshot on every event (not fixed-rate). Early game: every few seconds; mid/late game gaps can be longer"),
        ("Gold / net worth over time", "yes", "<code>totalMoneyEarned</code>, <code>netWorth</code> on every event snapshot"),
        ("Level-ups", "yes", "<code>player-completed-increaseLevel</code>"),
        ("Item purchases / sells / undos", "yes", "<code>player-purchased-item</code>, <code>player-sold-item</code>, <code>player-!purchased-item</code>"),
        ("Kills, deaths, assists (per kill)", "yes", "<code>player-killed-player</code> + <code>seriesStateDelta</code> assisters"),
        ("Damage per kill / damage events", "no", "Only end-of-game totals per player/team"),
        ("Summoner spells (Flash, Smite…)", "no", "Not in <code>abilities</code>, no events"),
        ("Basic abilities (Q/W/E)", "no", "Only ultimates (<code>*-r</code>) fire <code>player-used-ability</code>"),
        ("Ultimate casts", "yes", f"{len(d['ults'])} casts this game, with caster position"),
        ("Epic monsters (drakes, grubs, herald, baron, Atakhan)", "yes", "<code>player-killed-ATierNPC/STierNPC</code>, <code>player-completed-slay*</code>"),
        ("Scuttle crabs", "yes", "<code>player-killed-BTierNPC</code> (riftScuttlerTop/Bot)"),
        ("Small camps (buffs, gromp, wolves, raptors, krugs)", "no", "No events; infer from position + gold jumps"),
        ("Wards placed", "no", "Only ward <i>kills</i> count (<code>unitKills: ward</code>) and vision score totals"),
        ("Towers, plates, inhibitors, nexus", "yes", "<code>player-destroyed-tower</code>, <code>*-destroyTurretPlate*</code>, <code>destroyFortifier</code>"),
        ("Buffs (Baron, etc.)", "partial", "<code>player-acquired-statusEffect</code> e.g. Hand of Baron"),
    ]
    cls = {"yes": ("yes", "Yes"), "no": ("no", "No"), "partial": ("part", "Partial"), "infer": ("part", "Inferred")}
    for name, k, note in matrix:
        c, lab = cls[k]
        out.append(f"<tr><td>{esc(name)}</td><td class='{c}'><b>{lab}</b></td><td class=small>{note}</td></tr>")
    out.append("</table>")
    out.append("<h3>Event types in this game</h3><div class=wrap><table class=small><tr><th>Count</th><th>Type</th></tr>"
               + "".join(f"<tr><td class=n>{v}</td><td><code>{esc(k)}</code></td></tr>" for k, v in tc.most_common())
               + "</table></div>")
    out.append("<p class=muted>Match data provided by GRID. Hackathon use only — do not commit or share this file.</p></body></html>")
    out_path.write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    sid = sys.argv[1] if len(sys.argv) > 1 else "2877354"
    gn = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / f"lol_{sid}_g{gn}_deepdive.html"
    data = read_game(sid, gn)
    render(sid, data, dest)
    print(f"wrote {dest}")
