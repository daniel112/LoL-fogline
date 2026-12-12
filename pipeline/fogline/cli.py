"""fogline CLI. Analyses to build out:

  jungle   first 5–10 min pathing per jungler (start side, clear order, first gank/scuttle)
  vision   ward placements by time and zone, tied to the next objective spawn or gank
  picks    champion pools and pick/ban tendencies per team
  wincons  what a team's wins have in common (early drakes, herald/grubs, side-lane pressure)
"""
import argparse
import sys

from . import paths


# `fogline all`: every stage in dependency order. Add new stages here when you add a command.
#   validate        roles + integrity checks (everything else filters on db.usable_game_ids)
#   jungle          jg_* tables (mid-jungle reads jg_ganks)
#   profile        team jungle report (needs jungle)
#   sides          side gaps (needs jungle, mid, mid-priority, mid-jungle: it tests their patterns too)
#   matchups        lane strength / counters (+ solo queue scope if crawled)
#   mid             mid_roams / mid_game (mid-matchups, mid-priority, mid-jungle read them)
#   mid-matchups    roam breakdown (pathing-export attaches it per game)
#   mid-priority, mid-jungle
#   jungle-objectives  jg_objectives: jungler objective setup (A14; web-export reads it)
#   bot             bot_lane / bot_backs / bot_drakes: bot duo lane matchup, first back, drake setup (A15-A18)
#   bot-matchups    generated/bot_matchups.json: player vs champion vs enemy bot laner (needs bot; web-export reads it)
#   top-matchups    generated/top_matchups.json: player vs champion vs enemy top laner (needs top; web-export reads it)
#   support-matchups  generated/support_matchups.json: player vs champion vs enemy support (needs support; web-export reads it)
#   pathing-export  per-player web files for every team (--all-teams; self-checks; web-export links to them)
#   web-export      team summaries, jungle first clear, mid roams for the web app
BUILD_STEPS = ["validate", "jungle", "jungle-matchups", "profile", "matchups", "mid", "mid-matchups", "mid-priority",
               "jungle-objectives", "bot", "bot-matchups", "top", "top-matchups", "support", "support-matchups", "teamfights", "mid-jungle", "sides", "mid-matchups-more", "mid-profile", "pathing-export", "scout-opponents", "web-export"]


def _has_games():
    """True if generated/fogline.sqlite exists and holds extracted games (doesn't create the file)."""
    import sqlite3
    from . import db
    if not db.DB_PATH.exists():
        return False
    try:
        with sqlite3.connect(db.DB_PATH) as con:
            return con.execute("SELECT COUNT(*) FROM games").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def build_all(team, extract_first=False):
    """Run every stage; one status line each, full output in generated/build.log. Stops at the first failure."""
    import contextlib
    import re
    import time
    import traceback
    if not (paths.DATA / "lol" / "series.csv").exists():
        print(f"GRID data not found at {paths.DATA}. Clone it next to fogline or set STL_DATA_DIR in .env "
              "(README: Getting started on a new machine).")
        return 1
    if not extract_first and not _has_games():
        print("The database is empty (fresh clone?). Run `fogline all --extract` for the first build.")
        return 1
    steps = (["extract"] if extract_first else []) + BUILD_STEPS
    log_path = paths.OUT / "build.log"
    paths.OUT.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        for step in steps:
            t0 = time.time()
            argv = [step, "--team", team] + (["--all"] if step == "extract" else []) + \
                (["--all-teams"] if step == "pathing-export" else [])
            log.write(f"\n===== fogline {' '.join(argv)}\n")
            log.flush()
            try:
                with contextlib.redirect_stdout(log):
                    code = main(argv)
            except Exception:
                log.write(traceback.format_exc())
                code = 1
            log.flush()
            if code == 0 and step == "pathing-export":
                text = log_path.read_text(encoding="utf-8")
                m = re.findall(r"verified (\d+) player-games: (\d+) with problems", text)
                if not m or m[-1][1] != "0":
                    log.write("pathing-export self-check reported problems\n")
                    code = 1
            print(f"{'ok  ' if code == 0 else 'FAIL'} {step:15} {time.time() - t0:6.1f}s", flush=True)
            if code != 0:
                print(f"stopped at '{step}': see {log_path}", file=sys.stderr)
                return code
    print(f"all {len(steps)} stages done in {time.time() - started:.0f}s; full output in {log_path}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fogline")
    ap.add_argument("command", choices=["all", "check", "extract", "validate", "jungle", "profile", "sides", "matchups", "crawl-soloq", "publish-soloq", "vision", "picks", "wincons", "web-export", "player-photos", "team-logos", "pathing-export", "mid", "mid-matchups", "mid-priority", "jungle-objectives", "bot", "bot-matchups", "top", "top-matchups", "support", "support-matchups", "mid-jungle", "mid-profile", "jungle-matchups", "mid-matchups-more", "scout-opponents", "teamfights"])
    ap.add_argument("--team", default="Cloud9 Kia", help="team name exactly as in meta/games.csv")
    ap.add_argument("--with-league", action="store_true",
                    help="extract: also the other games in the team's events (league baseline)")
    ap.add_argument("--all", action="store_true", help="extract: every LoL game in the data set")
    ap.add_argument("--all-teams", action="store_true", help="pathing-export: every team, each player with all his games")
    ap.add_argument("--force", action="store_true", help="pathing-export: rewrite every player, even unchanged ones")
    ap.add_argument("--region", default="na", help="crawl-soloq: na, euw, kr, ... (default na)")
    ap.add_argument("--min-tier", default="diamond", help="crawl-soloq: diamond (=d4) | d3 | d2 | d1 | master | grandmaster | challenger (never below Diamond IV)")
    ap.add_argument("--max-matches", type=int, default=500, help="crawl-soloq: stop after n new matches (default 500)")
    ap.add_argument("--per-player", type=int, default=20, help="crawl-soloq: match ids per player, 1-100")
    ap.add_argument("--days", type=int, default=14, help="crawl-soloq: only games from the last n days")
    ap.add_argument("--diamond-pages", type=int, default=1, help="crawl-soloq: pages (~205 players) per Diamond division")
    ap.add_argument("--deploy", action="store_true", help="publish-soloq: also deploy to Firebase Hosting (default: stage only)")
    ap.add_argument("--project", default="c9-hackathon", help="publish-soloq: Firebase project (default c9-hackathon)")
    ap.add_argument("--env-file", help="crawl-soloq: .env holding RIOT_API_KEY (default fogline/.env)")
    ap.add_argument("--extract", action="store_true", help="all: re-extract every game first (~3 min)")
    args = ap.parse_args(argv)

    if args.command == "all":
        return build_all(args.team, extract_first=args.extract)
    if args.command == "check":
        ok = (paths.DATA / "lol" / "series.csv").exists()
        print(f"data dir: {paths.DATA} ({'found' if ok else 'MISSING, set STL_DATA_DIR'})")
        return 0 if ok else 1
    if args.command == "extract":
        from . import extract
        extract.extract_team(args.team, with_league=args.with_league, everything=args.all)
        return 0
    if args.command == "validate":
        from . import db, validate
        text, _ = validate.run(db.connect())
        print(text)
        return 0
    if args.command == "jungle":
        from . import db, jungle
        from . import jungle_checks
        con = db.connect()
        jungle.build(con)
        print(jungle_checks.run(con))
        return 0
    if args.command == "crawl-soloq":
        from . import soloq
        tier, min_div = soloq.parse_min_rank(args.min_tier)
        platform = soloq.resolve_platform(args.region)
        try:
            client = soloq.RiotClient(soloq.load_key(args.env_file))
            names = soloq.load_ddragon(paths.OUT / "soloq" / "ddragon-champions.json")
            store = soloq.Store(soloq.store_dir(platform))
            print(f"soloq crawl -> {store.dir} ({store.count} matches already saved)")
            out = soloq.crawl(client, store, platform, names, tier, args.max_matches, max(1, min(args.per_player, 100)),
                              args.days, args.diamond_pages, min_division=min_div)
        except soloq.KeyError_ as e:
            print(f"\n{e}\n", file=sys.stderr)
            return 1
        print(f"done: {out['saved']} new matches ({out['skipped']} skipped), {out['players']} players, "
              f"{out['requests']} requests; {out['total']} saved for {platform}. Next: fogline matchups")
        return 0
    if args.command == "publish-soloq":
        from . import publish, soloq
        platform = soloq.resolve_platform(args.region)
        m = publish.stage(platform)
        e = m["regions"][platform]
        print(f"staged {e['stats']} + {e['matches']}: {e['games']} games, patches {', '.join(e['patches'])} -> {publish.SOLOQ_OUT}")
        if args.deploy:
            publish.deploy(args.project)
        else:
            print("not deployed (pass --deploy)")
        return 0
    if args.command == "matchups":
        from . import db, matchups
        _, md = matchups.build(db.connect())
        print(md)
        return 0
    if args.command == "sides":
        from . import db, sides
        _, md = sides.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "profile":
        from . import db, profile
        _, md = profile.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "team-logos":
        import json
        from . import team_logos
        print(json.dumps(team_logos.run(), indent=1))
        return 0
    if args.command == "player-photos":
        import json
        from . import player_photos
        print(json.dumps(player_photos.run(), indent=1))
        return 0
    if args.command == "scout-opponents":
        from . import db, scouting
        _, md = scouting.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "mid-matchups-more":
        from . import db, mid_matchups
        _, md = mid_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "top-matchups":
        from . import db, top_matchups
        _, md = top_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "bot-matchups":
        from . import db, bot_matchups
        _, md = bot_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "support-matchups":
        from . import db, support_matchups
        _, md = support_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "jungle-matchups":
        from . import db, jungle_matchups
        _, md = jungle_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "mid-profile":
        from . import db, mid_profile
        mid_profile.build(db.connect(), args.team)
        return 0
    if args.command == "mid-jungle":
        from . import db, mid_jungle
        con = db.connect()
        mid_jungle.build(con)
        print(mid_jungle.report(con, args.team))
        return 0
    if args.command == "jungle-objectives":
        from . import db, jungle_objectives
        con = db.connect()
        jungle_objectives.build(con)
        print(jungle_objectives.report(con, args.team))
        return 0
    if args.command == "bot":
        from . import db, botlane
        con = db.connect()
        botlane.build(con)
        print(botlane.report(con, args.team))
        return 0
    if args.command == "support":
        from . import db, supportlane
        con = db.connect()
        supportlane.build(con)
        print(supportlane.report(con, args.team))
        return 0
    if args.command == "teamfights":
        from . import db, teamfights
        con = db.connect()
        flagged = teamfights.build(con)
        print(teamfights.report(con, args.team, flagged))
        return 0
    if args.command == "top":
        from . import db, toplane
        con = db.connect()
        toplane.build(con)
        print(toplane.report(con, args.team))
        return 0
    if args.command == "mid-priority":
        from . import db, mid_priority
        con = db.connect()
        mid_priority.build(con)
        print(mid_priority.report(con, args.team))
        return 0
    if args.command == "mid-matchups":
        from . import db, roam_matchups
        _, md = roam_matchups.build(db.connect(), args.team)
        print(md)
        return 0
    if args.command == "mid":
        from . import db, midlane
        from . import midlane_checks
        con = db.connect()
        midlane.build(con)
        print(midlane_checks.run(con))
        return 0
    if args.command == "pathing-export":
        from . import db, pathing
        if args.all_teams:
            pathing.build_all(db.connect(), force=args.force)
        else:
            pathing.build(db.connect(), args.team, force=args.force)
        return 0
    if args.command == "web-export":
        from . import db, web_export
        print(web_export.build(db.connect()))
        return 0
    print(f"'{args.command}' is not built yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
