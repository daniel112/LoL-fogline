"""Find pro player photos on Leaguepedia (lol.fandom.com, public MediaWiki/Cargo API, no key).

Photos aren't GRID data, so nothing is downloaded: this works out which Leaguepedia photo belongs to
each player and records its public URL in generated/player-photos/SOURCES.tsv (player id, page, file,
URL). The web app loads the image straight from that URL. `download=True` also saves the files.

Players come from the latest rosters that `web-export` wrote (web/public/data/teams/*.json), so run
that first, then `web-export` again to put the URLs into the app's data.

Matching is conservative: a GRID name maps to Leaguepedia pages through PlayerRedirects and in-game
IDs; when several players share the name, the one whose team or role matches is used, and anything
still ambiguous is skipped rather than guessed. Players already in SOURCES.tsv are skipped, and an
image file you put in generated/player-photos/<player_id>.png overrides the URL.

Usage: python3.14 -m fogline.cli player-photos
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import paths

API = "https://lol.fandom.com/api.php"
USER_AGENT = "fogline-scout/0.1 (player photo fetch)"
PHOTO_DIR = paths.OUT / "player-photos"
WIDTH = "256"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
SPONSOR_WORDS = {"esports", "gaming", "kia", "alienware", "honda", "team"}
ROLE_NAMES = {"top": "Top", "jungle": "Jungle", "mid": "Mid", "bot": "Bot", "support": "Support"}


def _fetch_json(params, pause=1.5):
    """GET the API with retries on Leaguepedia's rate limit. Paced: it's a community wiki."""
    url = f"{API}?{urllib.parse.urlencode({**params, 'format': 'json'})}"
    for attempt in range(5):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))
        time.sleep(pause)
        err = body.get("error") or {}
        if "ratelimit" not in f"{err.get('code', '')} {err.get('info', '')}".lower().replace(" ", ""):
            return body
        wait = 15 * (attempt + 1)
        print(f"  Leaguepedia rate limit, waiting {wait}s…", file=sys.stderr)
        time.sleep(wait)
    return body


def _fetch_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    time.sleep(0.2)
    return data


def _quote(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _cargo(fetch, tables, fields, key, values, chunk=20):
    rows = []
    values = sorted(set(v for v in values if v))
    for i in range(0, len(values), chunk):
        part = values[i:i + chunk]
        res = fetch({"action": "cargoquery", "tables": tables, "fields": fields,
                     "where": " OR ".join(f"{key}={_quote(v)}" for v in part), "limit": "500"})
        if res.get("error"):
            raise RuntimeError(f"Leaguepedia: {res['error'].get('info', 'error')}")
        rows += [r["title"] for r in res.get("cargoquery", [])]
    return rows


def team_words(name):
    """Lower-case team name variants: 'Cloud9 Kia' -> {'cloud9 kia', 'cloud9'}."""
    out = {name.lower()}
    words = name.split()
    while len(words) > 1 and words[-1].lower() in SPONSOR_WORDS:
        words.pop()
        out.add(" ".join(words).lower())
    return out


def pick_page(candidates, team_name, role):
    """Choose one Leaguepedia player among same-named candidates, or None if it can't be told apart.

    candidates: [{"page", "team", "role", "image"}]. A team match wins; then a role match; a single
    candidate is used as is.
    """
    if len(candidates) == 1:
        return candidates[0]
    names = team_words(team_name)
    by_team = [c for c in candidates if c["team"] and any(n in c["team"].lower() or c["team"].lower() in n for n in names)]
    if len(by_team) == 1:
        return by_team[0]
    pool = by_team or candidates
    by_role = [c for c in pool if c["role"] and c["role"].lower() == ROLE_NAMES.get(role, "").lower()]
    if len(by_role) == 1:
        return by_role[0]
    return None


def photo_sort_key(file_name, is_profile=None):
    """Newest photo first: by the year in the file name, then later splits/events, profile images preferred."""
    import re
    years = re.findall(r"20\d\d", file_name)
    year = int(years[-1]) if years else 0
    stage = 0
    low = file_name.lower()
    for i, word in enumerate(("split 1", "spring", "msi", "split 2", "summer", "split 3", "worlds")):
        if word in low:
            stage = i + 1
    return (year, stage, str(is_profile) == "1", file_name)


def roster_players():
    """(player_id, name, team_name, role) from the web export's team files."""
    out = []
    for f in sorted((paths.WEB_DATA / "teams").glob("*.json")):
        t = json.loads(f.read_text(encoding="utf-8"))
        for p in t["players"]:
            out.append((p["id"], p["handle"].strip(), t["team"]["name"], p["role"]))
    return out


def known_photos():
    """player_id -> URL from SOURCES.tsv (latest row wins)."""
    out = {}
    sources = PHOTO_DIR / "SOURCES.tsv"
    if sources.exists():
        for line in sources.read_text(encoding="utf-8").splitlines()[1:]:
            cols = line.split("\t")
            if len(cols) >= 6 and cols[5]:
                out[cols[0]] = cols[5]
    return out


def run(fetch=_fetch_json, fetch_bytes=_fetch_bytes, players=None, download=False):
    players = players if players is not None else roster_players()
    if not players:
        raise RuntimeError("No rosters found. Run `fogline web-export` first.")
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    have = set(known_photos()) | {f.stem for f in PHOTO_DIR.iterdir() if f.suffix.lower() in IMAGE_EXT}
    todo = [p for p in players if p[0] not in have]

    redirects = _cargo(fetch, "PlayerRedirects", "AllName,OverviewPage", "AllName", [p[1] for p in todo])
    pages_by_name = {}
    for r in redirects:
        pages_by_name.setdefault(r["AllName"].lower(), set()).add(r["OverviewPage"])
    # Shared names ("Viper", "Thanatos") have no plain redirect, only per-person pages: find those by in-game ID.
    for r in _cargo(fetch, "Players", "ID,OverviewPage", "ID", [p[1] for p in todo]):
        pages_by_name.setdefault(r["ID"].lower(), set()).add(r["OverviewPage"])
    all_pages = {pg for s in pages_by_name.values() for pg in s}
    info = {r["OverviewPage"]: r for r in _cargo(fetch, "Players", "OverviewPage,Team,Role,Image", "OverviewPage", all_pages)}

    chosen, unmatched, ambiguous = {}, [], []
    for pid, name, team, role in todo:
        cands = [{"page": pg, "team": info.get(pg, {}).get("Team") or "", "role": info.get(pg, {}).get("Role") or "",
                  "image": info.get(pg, {}).get("Image") or ""} for pg in sorted(pages_by_name.get(name.lower(), ()))]
        if not cands:
            unmatched.append(f"{name} ({team})")
            continue
        c = pick_page(cands, team, role)
        if c is None:
            ambiguous.append(f"{name} ({team}): {', '.join(x['page'] for x in cands)}")
        else:
            chosen[pid] = (name, team, c)

    # Photos live in PlayerImages (one row per season photo); use the newest, else Players.Image.
    newest = {}
    for r in _cargo(fetch, "PlayerImages", "FileName,Link,IsProfileImage", "Link", [c["page"] for _, _, c in chosen.values()]):
        key = photo_sort_key(r["FileName"], r.get("IsProfileImage"))
        if r["Link"] not in newest or key > newest[r["Link"]][0]:
            newest[r["Link"]] = (key, r["FileName"])
    for pid, (name, team, c) in list(chosen.items()):
        c["image"] = newest.get(c["page"], (None, c["image"]))[1]
        if not c["image"]:
            unmatched.append(f"{name} ({team}): no photo on {c['page']}")
            del chosen[pid]

    # Thumbnail URLs, 50 files per request.
    files = sorted({c["image"] for _, _, c in chosen.values()})
    urls = {}
    for i in range(0, len(files), 50):
        res = fetch({"action": "query", "prop": "imageinfo", "iiprop": "url", "iiurlwidth": WIDTH,
                     "titles": "|".join(f"File:{f}" for f in files[i:i + 50])})
        norm = {n["to"]: n["from"] for n in res.get("query", {}).get("normalized", [])}
        for page in res.get("query", {}).get("pages", {}).values():
            ii = (page.get("imageinfo") or [{}])[0]
            title = norm.get(page.get("title", ""), page.get("title", ""))
            if ii.get("thumburl") or ii.get("url"):
                urls[title.removeprefix("File:")] = ii.get("thumburl") or ii.get("url")

    sources = PHOTO_DIR / "SOURCES.tsv"
    new_sources = not sources.exists()
    found, failed = [], []
    with sources.open("a", encoding="utf-8") as log:
        if new_sources:
            log.write("player_id\tgrid_name\tteam\tleaguepedia_page\tfile\turl\n")
        for pid, (name, team, c) in chosen.items():
            url = urls.get(c["image"]) or urls.get(c["image"].replace("_", " "))
            if not url:
                failed.append(f"{name}: no URL for {c['image']}")
                continue
            if download:
                ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
                ext = ext if ext in IMAGE_EXT else ".png"
                try:
                    (PHOTO_DIR / f"{pid}{ext}").write_bytes(fetch_bytes(url))
                except Exception as e:  # keep going; report at the end
                    failed.append(f"{name}: {e}")
                    continue
            log.write(f"{pid}\t{name}\t{team}\t{c['page']}\t{c['image']}\t{url}\n")
            found.append(name)

    return {"players": len(players), "kept": len(players) - len(todo), "found": len(found),
            "unmatched": unmatched, "ambiguous": ambiguous, "failed": failed, "dir": str(PHOTO_DIR)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
