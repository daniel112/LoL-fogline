"""Ranked solo queue crawler (Riot API), Diamond+ only, with lane gold from match timelines.

Same design as draft-vs's crawler (packages/pipeline/src/riot/), ported to the Python standard library,
plus the timeline call that draft-vs doesn't make:
  1. league-v4  Diamond+ players on one platform
  2. match-v5   each player's recent ranked solo match ids (queue 420)
  3. match-v5   the match (champions, positions, winner) + its timeline (gold/xp/cs per minute)
Output is append-only and resumable: generated/soloq/{platform}/matches.jsonl, skipped.txt, players.json.
Two requests per match: with a development key (100 requests / 2 min) expect ~1,500 matches an hour.

Rules (same as draft-vs): RIOT_API_KEY comes from .env and is never printed, logged or put in a URL.
Ranked solo (420), Diamond+ only. Solo queue isn't pro play: matchups.py uses it as a separate scope and
reports how well it agrees with pro data. Riot API data is subject to Riot's API terms; this is not GRID data
but it is still derived match data: keep it in generated/ (git-ignored).
"""
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import paths

QUEUE_ID = 420
QUEUE = "RANKED_SOLO_5x5"
MIN_DURATION_S = 300                  # shorter = remake
MIN_DURATION_FOR_10 = 610             # games must last past 10:00 for a real 10:00 timeline frame
TIERS = ["CHALLENGER", "GRANDMASTER", "MASTER", "DIAMOND"]
DIVISIONS = ["I", "II", "III", "IV"]
POSITION_TO_ROLE = {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}
ROLES = ["Top", "Jungle", "Mid", "Bot", "Support"]
PLATFORMS = {"na1": "americas", "br1": "americas", "la1": "americas", "la2": "americas", "euw1": "europe",
             "eun1": "europe", "tr1": "europe", "ru": "europe", "me1": "europe", "kr": "asia", "jp1": "asia",
             "oc1": "sea", "sg2": "sea", "tw2": "sea", "vn2": "sea"}
ALIASES = {"na": "na1", "br": "br1", "lan": "la1", "las": "la2", "euw": "euw1", "eune": "eun1", "tr": "tr1",
           "me": "me1", "jp": "jp1", "oce": "oc1", "sg": "sg2", "sea": "sg2", "tw": "tw2", "vn": "vn2"}
DEV_KEY_LIMITS = [(20, 1), (100, 120)]


class KeyError_(Exception):
    """Missing / rejected API key (message is safe to show: never contains the key)."""


def resolve_platform(s):
    k = s.strip().lower()
    if k in PLATFORMS:
        return k
    if k in ALIASES:
        return ALIASES[k]
    raise SystemExit(f"Unknown region '{s}'. Use one of: {', '.join(sorted({*PLATFORMS, *ALIASES}))}")


def load_key(env_file=None):
    """RIOT_API_KEY from the environment, else from an .env file (fogline/.env by default)."""
    if os.environ.get("RIOT_API_KEY"):
        return os.environ["RIOT_API_KEY"]
    f = Path(env_file) if env_file else paths.REPO / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            m = re.match(r"\s*RIOT_API_KEY\s*=\s*(.*)\s*$", line)
            if m and m.group(1).strip().strip('"').strip("'"):
                return m.group(1).strip().strip('"').strip("'")
    raise KeyError_(f"RIOT_API_KEY is not set. Put it in {f} (see .env.example) or pass --env-file.")


# ------------------------------------------------------------------ rate limiting + client

def parse_rate_limit(header):
    out = []
    for part in (header or "").split(","):
        try:
            limit, secs = (int(x) for x in part.strip().split(":"))
            if limit > 0 and secs > 0:
                out.append((limit, secs))
        except ValueError:
            pass
    return out


class RateLimiter:
    """Sliding windows over several limits at once; stays 10% under each limit."""

    def __init__(self, windows=DEV_KEY_LIMITS, now=time.monotonic, sleep=time.sleep, safety=0.9):
        self.windows, self.now, self.sleep, self.safety = list(windows), now, sleep, safety
        self.stamps = []

    def set_windows(self, w):
        if w:
            self.windows = w

    def wait_time(self):
        t, wait = self.now(), 0.0
        for limit, secs in self.windows:
            cap = max(1, int(limit * self.safety))
            inside = [s for s in self.stamps if s > t - secs]
            if len(inside) >= cap:
                wait = max(wait, inside[-cap] + secs - t + 0.005)
        return wait

    def take(self):
        w = self.wait_time()
        while w > 0:
            self.sleep(w)
            w = self.wait_time()
        t = self.now()
        self.stamps.append(t)
        longest = max(s for _, s in self.windows)
        self.stamps = [s for s in self.stamps if s > t - longest]


USER_AGENT = "fogline-scout/0.1"   # Cloudflare in front of the Riot API rejects Python's default UA (error 1010)


def _urllib_fetch(url, headers):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


class RiotClient:
    def __init__(self, api_key, fetch=_urllib_fetch, limiter=None, log=print):
        if not api_key:
            raise KeyError_("RIOT_API_KEY is empty.")
        self._key, self.fetch, self.log = api_key, fetch, log
        self.limiter = limiter or RateLimiter()
        self.requests = 0

    def get(self, host, path, attempt=0):
        """GET https://{host}.api.riotgames.com{path} → parsed JSON, or None on 404."""
        self.limiter.take()
        self.requests += 1
        try:
            status, headers, body = self.fetch(f"https://{host}.api.riotgames.com{path}", {"X-Riot-Token": self._key})
        except OSError as e:
            if attempt >= 4:
                raise
            self.log(f"  network error on {path.split('?')[0]}, retrying ({type(e).__name__})")
            self.limiter.sleep(2 * 2 ** attempt)
            return self.get(host, path, attempt + 1)
        h = {k.lower(): v for k, v in headers.items()}
        self.limiter.set_windows(parse_rate_limit(h.get("x-app-rate-limit")))
        if status == 200:
            return json.loads(body)
        if status == 404:
            return None
        if status == 403 and b"error code: 1010" in (body or b""):
            raise RuntimeError("Blocked by Cloudflare (error 1010) before reaching Riot: the client's User-Agent was "
                               "rejected. This is not a key problem.")
        if status in (401, 403):
            raise KeyError_(f"Riot API rejected the key ({status}). Development keys expire every 24 hours: "
                            "regenerate it at developer.riotgames.com and update RIOT_API_KEY in .env.")
        if (status == 429 or status >= 500) and attempt < 5:
            try:
                wait = float(h.get("retry-after", "0")) or 2 ** attempt
            except ValueError:
                wait = 2 ** attempt
            self.log(f"  {status} ({h.get('x-rate-limit-type', 'server')}) on {path.split('?')[0]}, waiting {wait:.0f}s")
            self.limiter.sleep(wait)
            return self.get(host, path, attempt + 1)
        raise RuntimeError(f"Riot API {status} on {path.split('?')[0]}")


# ------------------------------------------------------------------ champions (Data Dragon, public, no key)

def load_ddragon(cache, fetch_json=None):
    """Riot championId → display name (matches GRID names: 'Wukong', "K'Sante", 'Renata Glasc'). Cached."""
    def default(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as r:
            return json.loads(r.read())
    fetch_json = fetch_json or default
    try:
        version = fetch_json("https://ddragon.leagueoflegends.com/api/versions.json")[0]
        data = fetch_json(f"https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion.json")["data"]
        names = {v["key"]: v["name"] for v in data.values()}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"version": version, "names": names}))
        return names
    except (OSError, ValueError, KeyError):
        if cache.exists():
            return json.loads(cache.read_text())["names"]
        raise


# ------------------------------------------------------------------ match + timeline → slim record

def patch_of(version):
    m = re.match(r"^(\d+)\.(\d+)", version or "")
    return f"{int(m[1])}.{int(m[2])}" if m else None


def _frame_at(frames, ms, tolerance=15_000):
    """Timeline frame nearest `ms`. Riot frames land a few ms after each minute (e.g. 600037), so
    'last frame <= 10:00' would pick the 9:00 frame. None if no frame is within `tolerance`."""
    best = min(frames, key=lambda f: abs(f["timestamp"] - ms), default=None)
    return best if best and abs(best["timestamp"] - ms) <= tolerance else None


def slim(match, timeline, seed_tier, names):
    """Returns (record, None) or (None, skip_reason). Facts only: champions, roles, gold/xp/cs at 10 and 15."""
    i = match["info"]
    if i.get("queueId") != QUEUE_ID:
        return None, "not ranked solo"
    patch = patch_of(i.get("gameVersion"))
    if not patch:
        return None, "no patch"
    ps = i.get("participants", [])
    if i.get("gameDuration", 0) < MIN_DURATION_S or any(p.get("gameEndedInEarlySurrender") for p in ps):
        return None, "remake"
    if len(ps) != 10:
        return None, "not 10 players"
    if i["gameDuration"] < MIN_DURATION_FOR_10:
        return None, "ended before 10 min"
    if not timeline:
        return None, "no timeline"
    frames = timeline["info"]["frames"]
    f10, f15 = _frame_at(frames, 600_000), _frame_at(frames, 900_000)
    if not f10:
        return None, "timeline shorter than 10 min"
    teams = {}
    for p in ps:
        role = POSITION_TO_ROLE.get(p.get("teamPosition"))
        tid = str(p["teamId"])
        if not role or role in teams.get(tid, {}):
            return None, "positions missing or duplicated"
        pid = str(p["participantId"])
        pf10 = f10["participantFrames"].get(pid)
        pf15 = f15["participantFrames"].get(pid) if f15 else None
        if not pf10:
            return None, "participant missing from timeline"
        teams.setdefault(tid, {})[role] = {
            "champ": names.get(str(p["championId"]), f"riot-{p['championId']}"),
            "gold10": pf10["totalGold"], "xp10": pf10.get("xp"),
            "cs10": pf10.get("minionsKilled", 0) + pf10.get("jungleMinionsKilled", 0),
            "gold15": pf15["totalGold"] if pf15 else None}
    if set(teams) != {"100", "200"} or any(len(v) != 5 for v in teams.values()):
        return None, "positions missing or duplicated"
    win = next((str(t["teamId"]) for t in i.get("teams", []) if t.get("win")), None)
    if win not in ("100", "200"):
        return None, "no winner"
    return {"id": match["metadata"]["matchId"], "patch": patch, "start": i.get("gameStartTimestamp") or i.get("gameCreation"),
            "duration_s": i["gameDuration"], "seed_tier": seed_tier, "winner": win, "teams": teams,
            "frame10_ms": f10["timestamp"]}, None


# ------------------------------------------------------------------ store + crawl

class Store:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.matches, self.skipped, self.players_file = self.dir / "matches.jsonl", self.dir / "skipped.txt", self.dir / "players.json"
        self.seen, self.count = set(), 0
        if self.matches.exists():
            for line in self.matches.read_text().splitlines():
                if line:
                    self.seen.add(json.loads(line)["id"])
                    self.count += 1
        if self.skipped.exists():
            for line in self.skipped.read_text().splitlines():
                if line:
                    self.seen.add(line.split("\t")[0])
        self.players = json.loads(self.players_file.read_text()) if self.players_file.exists() else {}

    def save(self, rec):
        with self.matches.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        self.seen.add(rec["id"])
        self.count += 1

    def skip(self, mid, reason):
        with self.skipped.open("a") as f:
            f.write(f"{mid}\t{reason}\n")
        self.seen.add(mid)

    def save_players(self):
        self.players_file.write_text(json.dumps(self.players))


def parse_min_rank(s):
    """'diamond' | 'd2' | 'diamond 2' | 'master' | 'gm' | 'challenger' → (tier, lowest Diamond division 1-4).
    Never below Diamond IV."""
    k = re.sub(r"[^a-z0-9]", "", s.lower())
    m = re.fullmatch(r"(?:d|diamond)([1-4])?", k)
    if m:
        return "DIAMOND", int(m.group(1) or 4)
    tier = {"m": "MASTER", "master": "MASTER", "gm": "GRANDMASTER", "grandmaster": "GRANDMASTER",
            "c": "CHALLENGER", "chall": "CHALLENGER", "challenger": "CHALLENGER"}.get(k)
    if not tier:
        raise SystemExit("--min-tier must be diamond, d1-d4, master, grandmaster or challenger (never below Diamond IV)")
    return tier, 4


def list_players(client, platform, min_tier, diamond_pages, log, min_division=4):
    players = {}
    for tier in TIERS[:TIERS.index(min_tier) + 1]:
        if tier == "DIAMOND":
            for div in DIVISIONS[:min_division]:            # I .. lowest allowed division
                for page in range(1, diamond_pages + 1):
                    entries = client.get(platform, f"/lol/league/v4/entries/{QUEUE}/DIAMOND/{div}?page={page}") or []
                    if not entries:
                        break
                    for e in entries:
                        if e.get("puuid"):
                            players.setdefault(e["puuid"], f"DIAMOND {div}")
        else:
            lst = client.get(platform, f"/lol/league/v4/{tier.lower()}leagues/by-queue/{QUEUE}") or {}
            for e in lst.get("entries", []):
                if e.get("puuid"):
                    players.setdefault(e["puuid"], tier)
        log(f"  {tier.lower()}{' I-' + DIVISIONS[min_division - 1] if tier == 'DIAMOND' else ''}: "
            f"{sum(1 for t in players.values() if t.startswith(tier))} players")
    return players


def crawl(client, store, platform, names, min_tier="DIAMOND", max_matches=500, per_player=20, days=14,
          diamond_pages=1, seed=None, log=print, now=time.time, min_division=4):
    if min_tier not in TIERS:
        raise SystemExit("--min-tier must be diamond, master, grandmaster or challenger")
    regional = PLATFORMS[platform]
    started = now()
    window_start = started - days * 86400
    floor = f"diamond {DIVISIONS[min_division - 1]}" if min_tier == "DIAMOND" else min_tier.lower()
    log(f"players ({platform}, {floor}+):")
    found = list_players(client, platform, min_tier, diamond_pages, log, min_division)
    for p, tier in found.items():
        store.players.setdefault(p, {})["tier"] = tier
    store.save_players()
    rng = random.Random(seed)
    fresh = [p for p in found if not store.players[p].get("last")]
    rng.shuffle(fresh)
    revisit = sorted((p for p in found if store.players[p].get("last")), key=lambda p: store.players[p]["last"])
    saved = skipped = visited = 0
    log(f"crawling up to {max_matches} new matches from {len(fresh) + len(revisit)} players ({len(fresh)} new)")

    def progress():
        mins = (now() - started) / 60
        rate = saved / mins if mins > 0 else 0
        log(f"  {saved}/{max_matches} saved, {skipped} skipped, {visited} players, {client.requests} requests, "
            f"{rate:.0f}/min")

    for puuid in fresh + revisit:
        if saved >= max_matches:
            break
        p = store.players[puuid]
        since = int(max(window_start, p.get("last", 0) - 3600))
        crawled_at = now()
        ids = client.get(regional, f"/lol/match/v5/matches/by-puuid/{puuid}/ids?queue={QUEUE_ID}&type=ranked"
                                   f"&start=0&count={per_player}&startTime={since}") or []
        visited += 1
        for mid in ids:
            if saved >= max_matches:
                break
            if mid in store.seen:
                continue
            m = client.get(regional, f"/lol/match/v5/matches/{mid}")
            if not m:
                store.skip(mid, "not found")
                skipped += 1
                continue
            if m["info"].get("queueId") != QUEUE_ID or m["info"].get("gameDuration", 0) < MIN_DURATION_S:
                store.skip(mid, "not ranked solo or remake")   # save the timeline request
                skipped += 1
                continue
            tl = client.get(regional, f"/lol/match/v5/matches/{mid}/timeline")
            rec, why = slim(m, tl, p["tier"], names)
            if rec:
                store.save(rec)
                saved += 1
                if saved % 25 == 0:
                    progress()
            else:
                store.skip(mid, why)
                skipped += 1
        p["last"] = crawled_at
        store.save_players()
    progress()
    return {"saved": saved, "skipped": skipped, "players": visited, "requests": client.requests, "total": store.count}


def store_dir(platform):
    return paths.OUT / "soloq" / platform


def load_games(platforms=None):
    """Solo queue matches in the same shape matchups.py uses for pro games (gold = gold at 10:00)."""
    base = paths.OUT / "soloq"
    games = []
    if not base.exists():
        return games
    for d in sorted(base.iterdir()):
        if not d.is_dir() or (platforms and d.name not in platforms) or not (d / "matches.jsonl").exists():
            continue
        for line in (d / "matches.jsonl").read_text().splitlines():
            if not line:
                continue
            m = json.loads(line)
            if m["duration_s"] < MIN_DURATION_FOR_10:   # saved before this rule existed: its "10:00" frame was the last frame
                continue
            games.append({"game_id": m["id"], "patch": m["patch"], "winner": m["winner"], "platform": d.name,
                          "teams": {tid: {r: {"champ": v["champ"], "gold": v["gold10"], "seq": None} for r, v in t.items()}
                                    for tid, t in m["teams"].items()}})
    return games
