"""Export what the pipeline has already parsed to the web app's JSON files (web/public/data/, git-ignored).

Writes, in the shapes of web/src/data/types.ts:
  teams.json            TeamSummary[]
  teams/<team_id>.json  TeamScouting: records by year and side, latest roster with roles, champion pools
  champions.json        champion name -> GRID id + icon URL

Analyses that aren't exported yet (side-gap reasons, jungle first clear) are left out; the web app marks
those sections as sample.

Images aren't GRID data, so they aren't copied: the export writes public URLs and the browser loads them.
  team logos      Leaguepedia URLs from TEAM_LOGOS_DIR/SOURCES.tsv (default ../draft-vs/team-logos)
  player photos   Leaguepedia URLs found by `fogline player-photos` (generated/player-photos/SOURCES.tsv)
  champion icons  Riot's Data Dragon CDN
A logo or photo file placed by hand (<id>.png in those folders, without a SOURCES row) overrides the URL
and is copied into web/public/ (git-ignored).

Usage: python3.14 -m fogline.cli web-export
"""
import csv
import json
import os
import shutil
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from . import db, paths, web_bot, web_support, web_top, web_duo, web_jungle, web_mid, web_mid_priority, web_objectives, web_wards
from .player_photos import known_photos
from .team_logos import known_logos
from .profile import ASSUMPTIONS

WEB_PUBLIC = paths.REPO / "web" / "public"
LOGOS_SRC = Path(os.environ.get("TEAM_LOGOS_DIR", paths.REPO.parent / "draft-vs" / "team-logos"))
PHOTOS_SRC = Path(os.environ.get("PLAYER_PHOTOS_DIR", paths.OUT / "player-photos"))
DDRAGON = "https://ddragon.leagueoflegends.com"
DDRAGON_FALLBACK = paths.REPO.parent / "draft-vs" / "generated" / "icons" / "ddragon.json"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
ROLE_KEY = {"Top": "top", "Jungle": "jungle", "Mid": "mid", "Bot": "bot", "Support": "support"}
ROLE_ORDER = list(ROLE_KEY.values())

# Badge colours when a team has no logo: stable per team id, all dark enough for white text.
PALETTE = ["#1F4E8C", "#5B3A8C", "#7A4E12", "#1E6B5A", "#8C2F3A", "#3A5A8C", "#4A5A1E", "#6B2F5A"]


def _tag(name: str) -> str:
    """Short badge text from the team name (GRID has no tags). Display only."""
    words = [w for w in name.replace("-", " ").split() if w[0].isalnum()]
    if len(words) == 1:
        return words[0][:3].upper()
    return "".join(w[0] for w in words[:3]).upper()


def _league(event: str) -> str:
    return event.split(" - ")[0] if event else ""


def _source_urls(tsv: Path, url_col: str) -> dict[str, str]:
    """id -> URL from a SOURCES.tsv whose first column is the id (latest row wins)."""
    out = {}
    if tsv.exists():
        with tsv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                key = next(iter(row.values()))
                if key and row.get(url_col):
                    out[key] = row[url_col]
    return out


def _overrides(src: Path, dest: str, skip: set) -> dict[str, str]:
    """Hand-placed <id>.<ext> images (ids without a SOURCES URL) copied into web/public/<dest>/."""
    found = {}
    if not src.is_dir():
        return found
    out = WEB_PUBLIC / dest
    for f in sorted(src.iterdir()):
        if f.suffix.lower() in IMAGE_EXT and f.stem.isalnum() and f.stem not in skip:
            out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out / f.name)
            found[f.stem] = f"/{dest}/{f.name}"
    return found


def _ddragon():
    """(version, {normalised champion name: Data Dragon id}). Live, else draft-vs's saved copy."""
    norm = lambda n: "".join(ch for ch in n.lower() if ch.isalnum())
    ua = {"User-Agent": "fogline-scout/0.1"}
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{DDRAGON}/api/versions.json", headers=ua), timeout=30) as r:
            version = json.loads(r.read())[0]
        with urllib.request.urlopen(urllib.request.Request(f"{DDRAGON}/cdn/{version}/data/en_US/champion.json", headers=ua), timeout=30) as r:
            data = json.loads(r.read())["data"]
        return version, {norm(c["name"]): c["id"] for c in data.values()}
    except OSError:
        d = json.loads(DDRAGON_FALLBACK.read_text(encoding="utf-8"))
        return d["version"], {norm(d["names"][k]): d["ids"][k] for k in d["ids"]}


def _export_champions():
    """champions.json: every GRID champion with its Data Dragon icon URL (loaded by the browser)."""
    version, ids = _ddragon()
    norm = lambda n: "".join(ch for ch in n.lower() if ch.isalnum())
    champs = []
    with open(paths.meta("characters.csv"), encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["title"] != "lol":
                continue
            entry = {"id": row["character_id"], "name": row["name"]}
            dd = ids.get(norm(row["name"]))
            if dd:
                entry["iconUrl"] = f"{DDRAGON}/cdn/{version}/img/champion/{dd}.png"
            champs.append(entry)
    champs.sort(key=lambda c: c["name"])
    (paths.WEB_DATA / "champions.json").write_text(json.dumps(champs, indent=1), encoding="utf-8")
    missing = [c["name"] for c in champs if "iconUrl" not in c]
    return f"{len(champs) - len(missing)}/{len(champs)} (Data Dragon {version})" + (f", no icon: {missing}" if missing else "")


def _role_explanation(handle, role, apps, team_name, quest_items, patch_of):
    """A plain sentence on how THIS player's role was worked out (A1), for the role tooltip.
    apps = [(game_id, started_at, (pid, name, champion, role, method, confidence))] for this team."""
    label = {"Top": "top", "Jungle": "jungle", "Mid": "mid", "Bot": "bot", "Support": "support"}
    in_role = [a for a in apps if a[2][3] == role]
    n, nr = len(apps), len(in_role)
    pid = apps[-1][2][0]
    by = Counter(a[2][4] for a in in_role)
    years = lambda method: sorted({("2026" if patch_of.get(a[0], "").startswith("16.") else "2025")
                                   for a in in_role if a[2][4] == method})
    r = label.get(role, (role or "?").lower())
    parts = [f"{handle} played {r} in {'all ' + str(n) if nr == n else f'{nr} of {n}'} games for {team_name}."]
    q = by.get("quest_item", 0)
    if q:
        items = Counter(i.replace(" Reward", "") for a in in_role if a[2][4] == "quest_item"
                        for i in quest_items.get((a[0], pid), []) if "Quest" in i)
        if role == "Bot":
            parts.append(f"In {q} of them, {handle} was the only player on the team without a role item, which marks the "
                         "bot laner.")
        elif items:
            item = items.most_common(1)[0][0]
            parts.append(f"In {q} of them ({', '.join(years('quest_item'))}), {handle} carried the {item} item, which "
                         f"only {r} players get.")
    qh = by.get("quest+heuristic", 0)
    if qh:
        parts.append(f"In {qh}, teammates' role items narrowed it down and the rest came from position and farm.")
    h = by.get("heuristic", 0)
    if h:
        parts.append(f"In {h} games from {', '.join(years('heuristic'))}, before role items existed, it was worked out "
                     f"from where {handle} spent the early game and how much {handle} farmed.")
    return {"explanation": " ".join(parts),
            "gamesByMethod": {"roleItem": q, "roleItemsAndPosition": qh, "positionAndFarm": h}}


def _assumptions():
    from .profile import web_assumptions
    return web_assumptions()       # plain summary in `text`, full method in `detail` (profile.PLAIN)


def _brands():
    """team_id -> official logo + brand colour for team banners (team_brand.json, from LoL Esports team data)."""
    f = Path(__file__).with_name("team_brand.json")
    return json.loads(f.read_text(encoding="utf-8"))["teams"] if f.exists() else {}


def build(con):
    # Stale image copies from older exports: images are loaded from their public URLs now.
    for old in ("team-logos", "player-photos", "champions", "map"):
        shutil.rmtree(WEB_PUBLIC / old, ignore_errors=True)
    # draft-vs's logo list, plus fogline's own lookups for teams it missed (`fogline team-logos`).
    logo_urls = {**_source_urls(LOGOS_SRC / "SOURCES.tsv", "url"), **known_logos()}
    logos = {**logo_urls, **_overrides(LOGOS_SRC, "team-logos", set(logo_urls))}
    brands = _brands()
    photo_urls = known_photos()
    photos = {**photo_urls, **_overrides(PHOTOS_SRC, "player-photos", set())}  # a hand-placed file wins
    paths.WEB_DATA.mkdir(parents=True, exist_ok=True)
    icons = _export_champions()

    games = con.execute(
        "SELECT game_id, started_at, event, blue_team_id, red_team_id, blue_team, red_team, winner_team_id "
        "FROM games WHERE meta_valid = 1 AND winner_team_id IS NOT NULL ORDER BY started_at"
    ).fetchall()

    team_games = defaultdict(list)      # team_id -> [(game_id, started_at, side, won, event)]
    names = {}
    for gid, started, event, blue_id, red_id, blue, red, winner in games:
        for tid, name, side in ((blue_id, blue, "blue"), (red_id, red, "red")):
            names[tid] = (name or "").strip()
            team_games[tid].append((gid, started, side, winner == tid, event))

    quest_items = {(r[0], r[1]): json.loads(r[2] or "[]")
                   for r in con.execute("SELECT game_id, player_id, quest_seen FROM participants")}
    patch_of = {r[0]: r[1] or "" for r in con.execute("SELECT game_id, patch FROM games")}
    parts = defaultdict(list)           # (game_id, team_id) -> participants
    for gid, pid, pname, tid, champ, role, method, conf in con.execute(
        "SELECT game_id, player_id, player_name, team_id, champion, role, role_method, role_confidence FROM participants"
    ):
        parts[(gid, tid)].append((pid, pname, champ, role, method, conf))

    # Side-gap reasons (web_sides.py, docs/side-advantage.md): real analysis for every team with enough games.
    from . import web_sides
    side_gaps = web_sides.build(con, {tid: names[tid] for tid in team_games})

    summaries = []
    mid_rosters = []      # (team_id, team_name, player_id, handle) for the mid roam export
    jg_rosters = []       # same, for the jungle first-clear export
    bot_rosters = []      # same, for the bot lane export
    top_rosters = []      # same, for the top lane export
    sup_rosters = []      # same, for the support export
    team_junglers = {}    # team_id -> jungler ids, starters first (each mid's duo page pairs him with one of them)
    out_dir = paths.WEB_DATA / "teams"
    out_dir.mkdir(parents=True, exist_ok=True)
    for tid, tg in team_games.items():
        name = names[tid]
        latest_event = tg[-1][4]

        by_year = defaultdict(lambda: {"blue": [0, 0], "red": [0, 0]})
        for _, started, side, won, _ in tg:
            by_year[started[:4]][side][0 if won else 1] += 1

        def record(label, sides, is_total=False):
            wins = sides["blue"][0] + sides["red"][0]
            losses = sides["blue"][1] + sides["red"][1]
            return {
                "label": label, "isTotal": is_total,
                "overall": {"wins": wins, "losses": losses},
                "bySide": {s: {"wins": sides[s][0], "losses": sides[s][1]} for s in ("blue", "red")},
            }

        total = {"blue": [0, 0], "red": [0, 0]}
        for y in by_year.values():
            for s in ("blue", "red"):
                total[s][0] += y[s][0]
                total[s][1] += y[s][1]
        records = [record(y, by_year[y]) for y in sorted(by_year)] + [record("Total", total, True)]

        # Everyone who played for the team. Starters = the five from its most recent game; the rest are listed
        # below them (subs, players who left), with how many games they played for the team and when.
        won_by_game = {gid: won for gid, _, _, won, _ in tg}
        side_by_game = {gid: side for gid, _, side, _, _ in tg}
        latest_ids = {p[0] for p in parts.get((tg[-1][0], tid), [])}
        appearances = defaultdict(list)      # pid -> [(game_id, started_at, participant row)]
        for gid, started, _, _, _ in tg:
            for p in parts.get((gid, tid), []):
                appearances[p[0]].append((gid, started, p))
        players = []
        for pid, apps in appearances.items():
            last = apps[-1][2]                  # most recent game for this team
            pname = (last[1] or "").strip()
            role = Counter(p[3] for _, _, p in apps if p[3]).most_common(1)[0][0] if any(p[3] for _, _, p in apps) else None
            if pid in latest_ids:
                role = last[3]                  # a starter's role is the one he played in the latest game
            champs = defaultdict(lambda: [0, 0])
            champ_sides = defaultdict(lambda: {"blue": [0, 0], "red": [0, 0]})   # champion -> side -> [games, wins]
            for gid, _, p in apps:
                won = 1 if won_by_game[gid] else 0
                champs[p[2]][0] += 1
                champs[p[2]][1] += won
                champ_sides[p[2]][side_by_game[gid]][0] += 1
                champ_sides[p[2]][side_by_game[gid]][1] += won
            role_key = ROLE_KEY.get(role, "support")
            player = {
                "id": pid, "teamId": tid, "handle": pname, "role": role_key,
                "roleProvenance": {"source": "derived", "assumptions": ["A1"], "method": last[4], "confidence": last[5],
                                   **_role_explanation(pname, role, apps, name, quest_items, patch_of)},
                "starter": pid in latest_ids,
                "gamesForTeam": len(apps),
                "lastGame": apps[-1][1],
                "champions": [{"champion": c, "games": g, "wins": w,
                               "bySide": {s: {"games": champ_sides[c][s][0], "wins": champ_sides[c][s][1]} for s in ("blue", "red")}}
                              for c, (g, w) in sorted(champs.items(), key=lambda kv: -kv[1][0])],
                "patterns": [],
            }
            if role_key == "mid":
                mid_rosters.append((tid, name, pid, player["handle"]))
            if role_key == "jungle":
                jg_rosters.append((tid, name, pid, player["handle"]))
            if role_key == "bot":
                bot_rosters.append((tid, name, pid, player["handle"]))
            if role_key == "top":
                top_rosters.append((tid, name, pid, player["handle"]))
            if role_key == "support":
                sup_rosters.append((tid, name, pid, player["handle"]))
            if pid in photos:
                player["imageUrl"] = photos[pid]
            players.append(player)
        # Starters first in role order, then everyone else by role, most recent game first.
        starters = sorted((p for p in players if p["starter"]), key=lambda p: ROLE_ORDER.index(p["role"]))
        others = sorted((p for p in players if not p["starter"]), key=lambda p: p["lastGame"] or "", reverse=True)
        others.sort(key=lambda p: ROLE_ORDER.index(p["role"]))      # stable: keeps most-recent-first within a role
        players = starters + others
        team_junglers[tid] = [p["id"] for p in players if p["role"] == "jungle"]

        summary = {
            "id": tid, "name": name, "tag": _tag(name), "league": _league(latest_event),
            "color": PALETTE[int(tid) % len(PALETTE)] if tid.isdigit() else PALETTE[0],
            "total": records[-1]["overall"],
            "lastGame": tg[-1][1],   # start time of the latest analysed game (ISO, UTC)
        }
        if tid in logos:
            summary["logoUrl"] = logos[tid]
        if tid in brands:
            b = brands[tid]
            summary["brand"] = {"color": b["color"], "logoUrl": b["logoUrl"], "logo": b["logo"], "colorBasis": b["colorBasis"]}
        blue, red = total["blue"], total["red"]
        scouting = {
            "team": summary,
            "records": records,
            "sideGap": side_gaps.get(tid) or {
                "winRate": {
                    "blue": {"k": blue[0], "n": blue[0] + blue[1], "source": "event", "assumptions": []},
                    "red": {"k": red[0], "n": red[0] + red[1], "source": "event", "assumptions": []},
                },
                "drivers": [],
                "analysed": False,
            },
            "players": players,
            "assumptions": _assumptions(),
            "lastGame": tg[-1][1],
        }
        (out_dir / f"{tid}.json").write_text(json.dumps(scouting, indent=1), encoding="utf-8")
        summaries.append(summary)

    # Fog Reads with real analysis: summary files + the At a glance finding on each player.
    mid_glances = web_mid.build(con, mid_rosters, photos)
    jg_glances = web_jungle.build(con, jg_rosters, photos)
    obj_glances = web_objectives.build(con, jg_rosters, photos)
    ward_glances = web_wards.build(con, mid_rosters, photos)
    pri_glances = web_mid_priority.build(con, mid_rosters, photos)
    duos = web_duo.build(con, mid_rosters, photos, team_junglers)
    bot_reads = web_bot.build(con, bot_rosters, photos)
    top_reads = web_top.build(con, top_rosters, photos)
    sup_reads = web_support.build(con, sup_rosters, photos)
    duo_read = lambda g, mid_id, title: {"id": "mid-obj", "kind": "mid-jungle-duo", "title": title,
                                         "summary": "How often he plays off-lane with his jungler, joins his ganks and wins early 2v2s, where, and how it ends.",
                                         "glance": g, "targetPlayerId": mid_id}
    # The jungler gets the same read, pointing at his mid's page.
    duo_for_jungler = defaultdict(list)      # (team_id, jungler) -> [(glance, mid_id)]: that team's mids paired with him
    for (dtid, mid_id), (_, jid, _, jg_glance) in duos.items():
        if jid:
            duo_for_jungler[(dtid, jid)].append((jg_glance, mid_id))
    reads = {
        **{pid: {"id": "mid-roam", "kind": "mid-roams", "title": "Roams",
                 "summary": "Roams per game vs the league, where he goes, how it ends, how his lane opponent responds, and why (player vs champion).",
                 "glance": g} for pid, g in mid_glances.items()},
        **{pid: {"id": "jg-first-clear", "kind": "jungle-first-clear", "title": "First clear route",
                 "summary": "How he opens (full clear, early gank, invade), key timings, his most common routes, and every game's path.",
                 "glance": g} for pid, g in jg_glances.items()},
    }
    ward_read = lambda g: {"id": "mid-vision", "kind": "control-wards", "title": "Control Ward placements",
                           "summary": "Derived: GRID doesn't record ward placements. How many he buys, when he buys and places them, where, and what he did right before.",
                           "glance": g}
    obj_read = lambda g: {"id": "jg-objectives", "kind": "jungle-objectives", "title": "Objective setup",
                          "summary": "How he sets up for drakes, void grubs and the Rift Herald: is he at the pit when they spawn, does he get there before the enemy jungler, and which team takes them.",
                          "glance": g}
    pri_read = lambda g: {"id": "mid-priority", "kind": "mid-priority", "title": "Lane priority",
                          "summary": "Who stands further forward in mid lane, which mid gets to drakes, void grubs, the Rift Herald and scuttle first, and whether it's him or his champions.",
                          "glance": g}
    for tid in {t for t, _, p, _ in mid_rosters + jg_rosters + bot_rosters + top_rosters + sup_rosters if p in reads or p in ward_glances or p in obj_glances or p in pri_glances or p in bot_reads or p in top_reads or p in sup_reads or (t, p) in duos or (t, p) in duo_for_jungler}:
        f = out_dir / f"{tid}.json"
        team = json.loads(f.read_text(encoding="utf-8"))
        for pl in team["players"]:
            got = ([reads[pl["id"]]] if pl["id"] in reads else []) + ([ward_read(ward_glances[pl["id"]])] if pl["id"] in ward_glances else [])
            if pl["id"] in pri_glances and pl["role"] == "mid":
                got.append(pri_read(pri_glances[pl["id"]]))
            if pl["role"] == "bot":
                got += bot_reads.get(pl["id"], [])
            if pl["role"] == "top":
                got += top_reads.get(pl["id"], [])
            if pl["role"] == "support":
                got += sup_reads.get(pl["id"], [])
            if pl["id"] in obj_glances and pl["role"] == "jungle":
                got.append(obj_read(obj_glances[pl["id"]]))
            if (tid, pl["id"]) in duos:
                got.append(duo_read(duos[(tid, pl["id"])][0], pl["id"], "Mid–jungle 2v2"))
            if (tid, pl["id"]) in duo_for_jungler and pl["role"] == "jungle":
                on_team = {p["id"]: p for p in team["players"]}
                # One link per mid on this team he played with; the current starter first.
                mids = [(g, m) for g, m in duo_for_jungler[(tid, pl["id"])] if m in on_team]
                mids.sort(key=lambda x: (not on_team[x[1]].get("starter"), on_team[x[1]].get("lastGame") or ""), reverse=False)
                for g, mid_id in mids:
                    mid = on_team[mid_id]
                    title = f"Mid–jungle 2v2 (with {mid['handle']}{'' if mid.get('starter') else ', not starting'})"
                    got.append({**duo_read(g, mid_id, title), "id": f"jg-duo-{mid_id}"})
            if got:
                pl["patterns"] = got
        f.write_text(json.dumps(team, indent=1), encoding="utf-8")

    # Teamfights (docs/teamfights.md): data/teams/<id>/teamfights.json per team, data/teamfights/<gameId>.json per game
    # (shared by both teams), and a glance on the team page.
    from . import web_teamfights
    tf_glances = web_teamfights.build(con, [(s["id"], s["name"]) for s in summaries])
    for tid, glance in tf_glances.items():
        f = out_dir / f"{tid}.json"
        if f.exists():
            team = json.loads(f.read_text(encoding="utf-8"))
            team["teamfights"] = glance
            f.write_text(json.dumps(team, indent=1), encoding="utf-8")

    summaries.sort(key=lambda s: (s["league"], s["name"].lower()))
    (paths.WEB_DATA / "teams.json").write_text(json.dumps(summaries, indent=1), encoding="utf-8")
    return {"teams": len(summaries), "logos": sum(1 for s in summaries if "logoUrl" in s), "photos": len(photos),
            "champion_icons": icons, "mid_roam_summaries": len(mid_glances), "jungle_first_clear_summaries": len(jg_glances), "objective_setup_summaries": len(obj_glances), "control_ward_summaries": len(ward_glances), "mid_priority_summaries": len(pri_glances), "duo_summaries": len(duos), "bot_lane_summaries": len(bot_reads), "top_lane_summaries": len(top_reads), "support_summaries": len(sup_reads), "teamfight_summaries": len(tf_glances), "out": str(paths.WEB_DATA)}


if __name__ == "__main__":
    print(build(db.connect()))
