"""Stage (and optionally deploy) solo queue data — Riot API only — for Firebase Hosting.

Staged into generated/publish/ (git-ignored), served as /soloq/...:
  soloq/manifest.json                               current files per region (no-cache)
  soloq/stats-{platform}-{version}.json             lane strength, matchups, duos from solo queue only
  soloq/matches-{platform}-{version}.jsonl          slim match records (champions, roles, gold/xp/cs @10, gold @15,
                                                    winner, patch). No player ids: players.json never leaves the machine.
GRID data is never published. The stats are computed from solo queue games alone (no pro scopes), and
assert_only_soloq() refuses to stage/deploy if the folder holds any other file, a stats file that isn't
solo-queue-only, or a match record with fields outside the whitelist or a non-Riot match id.
"""
import json
import math
import re
import shutil
import subprocess
from datetime import datetime, timezone

from . import matchups, paths, soloq

PUBLISH = paths.OUT / "publish"
SOLOQ_OUT = PUBLISH / "soloq"
ALLOWED_FILE = re.compile(r"^(manifest\.json|stats-[a-z0-9]+-\d{14}\.json|matches-[a-z0-9]+-\d{14}\.jsonl)$")
MATCH_KEYS = {"id", "patch", "start", "duration_s", "seed_tier", "winner", "teams", "frame10_ms"}
PLAYER_KEYS = {"champ", "gold10", "xp10", "cs10", "gold15"}
RIOT_MATCH_ID = re.compile(r"^[A-Z0-9]+_\d+$")
SOURCE = "riot-api-ranked-solo-queue"
CI_HALF_WIDTH = 250      # gold: an entry is published only once its 95% interval is at most ±this wide


def min_games(sigma):
    """Games needed for a 95% interval of ±CI_HALF_WIDTH gold, given the per-game spread sigma."""
    return math.ceil((1.96 * sigma / CI_HALF_WIDTH) ** 2)


def apply_thresholds(stats):
    """Readers usually show a number without its interval or shrinkage, so entries with too few games are
    removed, not just flagged. Every kept entry carries its game count; thresholds and hidden counts are listed."""
    out = {**stats, "thresholds": {"ci_half_width_gold": CI_HALF_WIDTH,
                                   "rule": "entry kept only if games >= ceil((1.96 * sigma / ci_half_width)^2)",
                                   "roles": {}}, "hidden": {}}
    roles = {}
    for role, r in stats["roles"].items():
        if not r:
            roles[role] = r
            continue
        n = min_games(r["sigma"])
        champs = [c for c in r["champion_strength"] if c["games"] >= n]
        pairs = [m for m in r["matchups"] if m["games"] >= n]
        roles[role] = {**r, "min_games": n, "champion_strength": champs, "matchups": pairs}
        out["thresholds"]["roles"][role] = n
        out["hidden"][role] = {"champions": len(r["champion_strength"]) - len(champs),
                               "matchups": len(r["matchups"]) - len(pairs)}
    n = min_games(stats["duos"]["sigma"])
    duos = [d for d in stats["duos"]["duos"] if d["games"] >= n]
    out["duos"] = {**stats["duos"], "min_games": n, "duos": duos}
    out["thresholds"]["duos"] = n
    out["hidden"]["duos"] = len(stats["duos"]["duos"]) - len(duos)
    out["roles"] = roles
    return out


def _check_thresholds(d):
    """Every published champion / matchup / duo must meet its threshold."""
    for role, r in (d.get("roles") or {}).items():
        if not r:
            continue
        n = r.get("min_games")
        if n is None or n != min_games(r["sigma"]):
            return f"{role}: missing or wrong min_games"
        if any(c["games"] < n for c in r["champion_strength"]) or any(m["games"] < n for m in r["matchups"]):
            return f"{role}: entry below {n} games"
    du = d.get("duos") or {}
    if du.get("min_games") is None or any(x["games"] < du["min_games"] for x in du.get("duos", [])):
        return "duos: entry below threshold or no min_games"
    return None


def _check_match(rec):
    if set(rec) - MATCH_KEYS:
        raise ValueError(f"match record has unexpected fields {sorted(set(rec) - MATCH_KEYS)}")
    if not RIOT_MATCH_ID.match(str(rec.get("id", ""))):
        raise ValueError(f"not a Riot match id: {rec.get('id')!r}")
    for team in rec["teams"].values():
        for p in team.values():
            if set(p) - PLAYER_KEYS:
                raise ValueError(f"player entry has unexpected fields {sorted(set(p) - PLAYER_KEYS)}")


def assert_only_soloq(root=PUBLISH):
    """Refuse to publish anything that isn't solo queue data in the expected shape."""
    if not root.exists():
        return
    bad = []
    for f in root.rglob("*"):
        rel = f.relative_to(root).as_posix()
        if f.is_dir():
            if rel != "soloq":
                bad.append(rel + "/")
            continue
        if not rel.startswith("soloq/") or not ALLOWED_FILE.match(f.name):
            bad.append(rel)
            continue
        if f.name.startswith("stats-"):
            d = json.loads(f.read_text())
            if d.get("source") != SOURCE or set(d) - {"source", "platform", "generatedAt", "games", "patches", "seed_tiers",
                                                     "measure", "roles", "duos", "notes", "thresholds", "hidden"}:
                bad.append(rel + " (not a solo-queue-only stats file)")
            elif _check_thresholds(d):
                bad.append(f"{rel} ({_check_thresholds(d)})")
        elif f.name.startswith("matches-"):
            for i, line in enumerate(f.read_text().splitlines()):
                try:
                    _check_match(json.loads(line))
                except (ValueError, KeyError) as e:
                    bad.append(f"{rel} line {i + 1}: {e}")
                    break
    if bad:
        raise SystemExit("Refusing to publish: " + "; ".join(bad))


def stage(platform):
    src = soloq.store_dir(platform) / "matches.jsonl"
    if not src.exists():
        raise SystemExit(f"No solo queue matches for {platform}. Run: fogline crawl-soloq --region ...")
    games = soloq.load_games([platform])
    recs = [r for r in (json.loads(l) for l in src.read_text().splitlines() if l)
            if r["duration_s"] >= soloq.MIN_DURATION_FOR_10]
    for r in recs:
        _check_match(r)
    now = datetime.now(timezone.utc)
    version = now.strftime("%Y%m%d%H%M%S")
    patches = sorted({g["patch"] for g in games}, key=lambda p: [int(x) for x in p.split(".")])
    stats = {"source": SOURCE, "platform": platform, "generatedAt": now.isoformat(), "games": len(games),
             "patches": patches, "seed_tiers": sorted({r["seed_tier"] for r in recs}),
             "measure": "gold difference vs lane opponent at 10:00",
             "roles": {r: matchups.analyse_role(games, r) for r in matchups.ROLES},
             "duos": matchups.analyse_duos(games),
             "notes": "Ranked solo queue (420), seeded from Diamond II+ / Master+ players. Not pro play. "
                      "Only champions / matchups / duos with at least min_games games are included (see thresholds); "
                      "fewer games are too noisy to show without an interval. Use estimate_gold10 / gold10 (already "
                      "shrunk), always show the games count. See fogline docs/draft-matchups.md."}
    stats = apply_thresholds(stats)
    SOLOQ_OUT.mkdir(parents=True, exist_ok=True)
    for f in SOLOQ_OUT.iterdir():                       # drop this region's older versions
        if re.match(rf"^(stats|matches)-{platform}-\d{{14}}\.jsonl?$", f.name):
            f.unlink()
    stats_name, matches_name = f"stats-{platform}-{version}.json", f"matches-{platform}-{version}.jsonl"
    (SOLOQ_OUT / stats_name).write_text(json.dumps(stats))
    (SOLOQ_OUT / matches_name).write_text("".join(json.dumps(r) + "\n" for r in recs))
    mpath = SOLOQ_OUT / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {"version": 1, "source": SOURCE, "regions": {}}
    manifest["regions"][platform] = {"stats": stats_name, "matches": matches_name, "generatedAt": stats["generatedAt"],
                                     "games": len(games), "patches": patches, "min_games": stats["thresholds"]}
    mpath.write_text(json.dumps(manifest, indent=2))
    assert_only_soloq()
    return manifest


def deploy(project, site_target="soloq"):
    assert_only_soloq()
    firebase = shutil.which("firebase")
    if not firebase:
        raise SystemExit("firebase CLI not found (npm i -g firebase-tools, then firebase login)")
    args = [firebase, "deploy", "--only", f"hosting:{site_target}", "--project", project, "--message", "fogline soloq"]
    print(" ".join(args[1:]))
    r = subprocess.run(args, cwd=paths.REPO)
    if r.returncode != 0:
        raise SystemExit("firebase deploy failed (see above)")
