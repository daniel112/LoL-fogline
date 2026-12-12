"""Find Leaguepedia logo URLs for teams that don't have one yet (no downloads).

Most logos come from draft-vs's list (../draft-vs/team-logos/SOURCES.tsv). This fills the gaps for the
teams in the web export: GRID name → Leaguepedia team page (via TeamRedirects, with aliases for names
Leaguepedia files differently) → the page's logo file → its public URL, recorded in
generated/team-logos/SOURCES.tsv. Run `web-export` afterwards to use them.

Usage: python3.14 -m fogline.cli team-logos
"""
import json

from . import paths
from .player_photos import _cargo, _fetch_json

LOGO_DIR = paths.OUT / "team-logos"
WIDTH = "128"
SPONSOR_WORDS = {"esports", "gaming", "kia", "alienware", "honda", "team"}
# GRID names Leaguepedia files differently (same list as draft-vs's team-logos.ts).
ALIASES = {
    "LEVIATÁN": "Leviatan",
    "LYON": "LYON (2024 American Team)",
    "NONGSHIM RED FORCE": "Nongshim RedForce",
    "RED Kalunga": "RED Canids",
}


def candidate_names(name):
    """Names to try, most specific first: 'Cloud9 Kia' -> ['Cloud9 Kia', 'Cloud9']."""
    out = [name]
    if name in ALIASES:
        out.append(ALIASES[name])
    words = name.split()
    while len(words) > 1 and words[-1].lower() in SPONSOR_WORDS:
        words.pop()
        out.append(" ".join(words))
    return list(dict.fromkeys(out))


def known_logos():
    """team_id -> URL from generated/team-logos/SOURCES.tsv."""
    out = {}
    sources = LOGO_DIR / "SOURCES.tsv"
    if sources.exists():
        for line in sources.read_text(encoding="utf-8").splitlines()[1:]:
            cols = line.split("\t")
            if len(cols) >= 5 and cols[4]:
                out[cols[0]] = cols[4]
    return out


def run(fetch=_fetch_json, teams=None):
    """teams: [(team_id, name)] to look up; default = exported teams without a logo URL."""
    if teams is None:
        data = json.loads((paths.WEB_DATA / "teams.json").read_text(encoding="utf-8"))
        have = known_logos()
        teams = [(t["id"], t["name"]) for t in data if "logoUrl" not in t and t["id"] not in have]
    if not teams:
        return {"looked_up": 0, "found": [], "missing": []}

    names = {n for _, name in teams for n in candidate_names(name)}
    page_of = {r["AllName"].lower(): r["Team"] for r in _cargo(fetch, "TeamRedirects", "AllName,_pageName=Team", "AllName", names)}
    pages = set(page_of.values())
    image_of = {}
    # Match on the page name: Teams.Name is a short display name ("LYON"), the redirect gives the page
    # ("LYON (2024 American Team)").
    for r in _cargo(fetch, "Teams", "_pageName=Page,Image", "_pageName", pages):
        if r.get("Image"):
            image_of.setdefault(r["Page"].lower(), r["Image"])

    chosen = {}
    for tid, name in teams:
        for n in candidate_names(name):
            page = page_of.get(n.lower())
            if page and image_of.get(page.lower()):
                chosen[tid] = (name, page, image_of[page.lower()])
                break

    files = sorted({f for _, _, f in chosen.values()})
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

    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    sources = LOGO_DIR / "SOURCES.tsv"
    new = not sources.exists()
    found = []
    with sources.open("a", encoding="utf-8") as log:
        if new:
            log.write("team_id\tgrid_name\tleaguepedia_page\tfile\turl\n")
        for tid, (name, page, file) in chosen.items():
            url = urls.get(file) or urls.get(file.replace("_", " "))
            if url:
                log.write(f"{tid}\t{name}\t{page}\t{file}\t{url}\n")
                found.append(name)
    return {"looked_up": len(teams), "found": found, "missing": [n for _, n in teams if n not in found]}


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
