"""Side-gap reasons for the web app: `TeamScouting.sideGap` (web/src/data/types.ts `SideGap`) for every exported team.

Runs the side analysis (sides.py, method docs/side-advantage.md) per team over all its usable games ("all" era) and
maps it to the panel's shape:
  * winRate      blue/red win rate in the analysed games (event)
  * drivers      only "candidate explanations" (happen more on the stronger side, go with winning, > 10% of the
                 gap, not a map-wide league effect); draft and early-action drivers first, then early outcomes;
                 at most MAX_DRIVERS
  * points       each driver's gap share x the gap, rounded, and CAPPED so all drivers together never exceed the
                 gap: shares of overlapping patterns (e.g. "team ahead at 10" and "bot ahead at 10") can't simply
                 be added. The split is approximate (assumption S1)
  * confidence   the driver's 0-100 score band (High/Medium/Low -> strong/moderate/weak)
  * extra fields the panel shows: gapConfidence (0-100 score with breakdown), leagueBlueWinRate, note, layer,
                 tier, confidenceScore, tendencies
  * eras         the same SideGap for each season on its own ("2025", "2026"); the top level is all games
Correlation, not cause. Small samples: a team needs MIN_PER_SIDE games on each side to be analysed, and drivers are
only listed when the gap itself has Medium or High confidence (sides.score_gap); a Low-confidence gap may be chance.
"""
from . import sides

MAX_DRIVERS = 3
WEAK_P = 0.25          # weak tier: closest patterns for a likely-real gap, labelled "weak"
MAX_TENDENCIES = 6
MIN_PER_SIDE = 8
BAND = {"High": "strong", "Medium": "moderate", "Low": "weak"}
ERAS = {"2025": "2025 (patch 15)", "2026": "2026 (patch 16)"}   # export key -> sides.py era name
ROLE = {"Top": "top", "Jungle": "jungle", "Mid": "mid", "Bot": "bot", "Support": "support"}


def _texts(fid, strong, weak):
    """(title, short label, plain detail, counter) for one factor, from the stronger side's point of view."""
    S, W = strong, weak
    if fid.startswith("cp_"):
        r = ROLE[fid[3:]]
        return (f"Their {r} gets the counter-pick", f"{r} counter-pick",
                f"On {S} side their {r} usually locks in after the enemy {r}, and they win more of those games.",
                f"Draft so their {r} has to pick first on {S} side, or keep a blind-safe {r} for when they counter.")
    if fid.startswith("last_pick_"):
        r = {"last_pick_mid": "mid", "last_pick_top": "top", "last_pick_bot_duo": "bot lane"}[fid]
        return (f"Last pick goes to their {r}", f"last pick {r}",
                f"On {S} side the final pick of their draft is often their {r}.",
                f"Expect a counter for their {r} with the last pick; ban or answer their best {r} late picks.")
    if fid == "first_pick":
        return ("They have first pick", "first pick", f"On {S} side they more often hold first pick.",
                "When they hold first pick, ban the champions they first-pick most.")
    if fid.startswith("jg_gank_") and fid.endswith("_pre8"):
        lane = fid.split("_")[2]
        return (f"Jungler ganks {lane} before 8:00", f"{lane} ganks pre-8",
                f"On {S} side their jungler shows up in {lane} lane before 8:00 more often, and they win more when he does.",
                f"Ward the {lane}-side river by ~3:00 and keep your {lane} laner safe until their jungler is seen.")
    if fid == "jg_top_start":
        return ("Jungler starts top side", "top-side start", f"On {S} side their jungler more often starts on the top side.",
                "Expect their jungler top side early: contest the bot-side scuttle or path to meet them.")
    if fid == "jg_invade":
        return ("Jungler invades early", "early invade", f"On {S} side their jungler more often takes enemy camps in the first clear.",
                "Ward your jungle entrances by 1:15 and don't start alone on the side they invade.")
    if fid == "jg_gank_first":
        return ("Jungler ganks before finishing the clear", "level 2-3 gank",
                f"On {S} side their jungler more often ganks before finishing the first clear.",
                "Lanes should respect a gank around 2:30-3:30; ward river early.")
    if fid.startswith("ahead10_"):
        r = ROLE[fid[8:]]
        return (f"Their {r} is ahead at 10:00", f"{r} ahead at 10",
                f"On {S} side their {r} is ahead of the lane opponent at 10:00 more often. This shows how the gap appears, not why.",
                f"Give your {r} a safer matchup or early jungle attention when they're on {S} side.")
    if fid in ("team_ahead10", "team_ahead15"):
        m = "10" if fid.endswith("10") else "15"
        return (f"Ahead in gold at {m}:00", f"ahead at {m}",
                f"On {S} side they're ahead in gold at {m}:00 more often. This shows how the gap appears, not why.",
                f"Their {S}-side edge is built in the first {m} minutes: aim for an even early game.")
    if fid == "first_blood":
        return ("They get first blood", "first blood", f"On {S} side they draw first blood more often.",
                "Play the first minutes safe and track their jungler's first move.")
    if fid == "first_drake":
        return ("They take the first drake", "first drake", f"On {S} side they take the game's first drake more often.",
                "Set vision 60-90 s before the first drake spawns, or trade an objective on the other side.")
    if fid == "first_tower":
        return ("They take the first tower", "first tower", f"On {S} side they take the first tower more often.",
                "Protect the first tower: rotate early, or trade a tower on the other side.")
    if fid == "grubs_majority":
        return ("They take most void grubs", "void grubs", f"On {S} side they take most early void grubs more often.",
                "Contest the grubs or trade the first drake for them.")
    if fid == "herald":
        return ("They take Rift Herald", "Rift Herald", f"On {S} side they take Rift Herald more often.",
                "Trade Herald for a drake, or contest it with mid and jungle priority.")
    new = {
        "jg_ganks_2plus": ("Jungler ganks early and often", "2+ early ganks",
                           f"On {S} side their jungler ganks at least twice before 8:00 more often.",
                           "Ward both rivers before 3:00 and keep lanes ready to back off until their jungler is seen."),
        "jg_full_clear": ("Jungler full-clears first", "full clear",
                          f"On {S} side their jungler more often clears five or more camps before doing anything else.",
                          "Lanes can play forward until their first back (~3:30-4:00); contest scuttle on the side the clear ends."),
        "mid_roams_2plus": ("Mid roams a lot", "mid roams",
                            f"On {S} side their mid leaves lane at least twice before 14:00 more often.",
                            "Side lanes: track their mid when the mid wave crashes; your mid can punish with plates."),
        "mid_first_drake": ("Mid first to dragon", "mid first to drake",
                            f"On {S} side their mid reaches the first dragon before yours more often.",
                            "Set up for the first dragon 60-90 s early, or trade an objective on the other side."),
        "mid_first_grubs": ("Mid first to void grubs", "mid first to grubs",
                            f"On {S} side their mid reaches the void grubs before yours more often.",
                            "Move your mid toward the grubs early, or trade dragon for them."),
        "mid_first_herald": ("Mid first to Rift Herald", "mid first to Herald",
                             f"On {S} side their mid reaches Rift Herald before yours more often.",
                             "Contest Herald with mid priority, or trade it for dragon."),
        "mid_forward": ("Mid plays forward in lane", "mid lane pressure",
                        f"On {S} side their mid stands further forward than the lane opponent more often (1:30-8:00).",
                        "Pick a mid who can hold the wave, and expect their mid to move first to the river."),
        "duo_trips_3plus": ("Mid and jungler move together", "mid-jungle duo",
                            f"On {S} side their mid and jungler move off-lane together at least three times before 14:00 more often.",
                            "When their jungler shows in the river, expect their mid nearby; move your duo first."),
        "mid_joined_gank": ("Mid joins side-lane ganks", "mid joins ganks",
                            f"On {S} side their mid joins the jungler's top or bot ganks more often.",
                            "Side lanes: when their jungler shows, expect their mid too; play two-man ganks safe."),
        "duo_won_2v2": ("Wins the early 2v2 fights", "2v2 fights",
                        f"On {S} side their mid and jungler win more early 2v2 fights than they lose. This shows how the gap appears, not why.",
                        "Avoid early river 2v2s on even terms; fight with a lane advantage or a third player."),
        "mid_roam_paid": ("Mid roams are worth it", "roams worth it",
                          f"On {S} side their mid's roams end in a takedown more often. This shows how the gap appears, not why.",
                          "Ping their mid missing early; side lanes play safe when the mid wave is crashed."),
        "vision_early": ("Heavy early vision", "early vision",
                         f"On {S} side they place more Control Wards before 14:00.",
                         "Sweep before objectives and contest their river vision before the first dragon."),
    }
    return new.get(fid, (fid, fid, "", ""))


def clarity(p):
    """How clearly a pattern differs between sides, in plain words (from the Fisher test's p; tendencies need p < 0.1)."""
    return "very clear" if p < 0.01 else "clear" if p < 0.05 else "likely"


def _plain_criterion(c, a, league):
    """sides.score_gap's breakdown labels are for analysts; say the same thing in plain words for the web app."""
    if c.startswith("gap significance"):
        return "How unlikely a gap this size is to be luck"
    if c.startswith("sample size"):
        return f"Enough games on both sides ({min(a['blue']['n'], a['red']['n'])} on the side with fewer)"
    if c.startswith("team-specific"):
        lg = round(100 * (2 * league["rate"] - 1)) if league and league.get("n") else None
        return (f"Bigger than the league's own side gap (league {lg:+d} pts, this team {round(100 * a['gap']):+d} pts)"
                if lg is not None else "Bigger than the league's own side gap")
    if c.startswith("same direction"):
        return "Stronger on the same side in each season"
    return c


def tendencies(a):
    """What the team does differently by side (Fisher p < 0.1), whether or not it goes with winning, excluding
    map-wide effects every team shows. Scouting info, not an explanation of the gap."""
    out = []
    rows = [f for f in a["factors"] if f["side_p"] is not None and f["side_p"] < 0.1 and not f["map_wide"]
            and f["n_blue"] >= MIN_PER_SIDE and f["n_red"] >= MIN_PER_SIDE]
    rows.sort(key=lambda f: f["side_p"])
    for f in rows[:MAX_TENDENCIES]:
        more = "blue" if f["blue_rate"] > f["red_rate"] else "red"
        title, short, _, _ = _texts(f["id"], more, "red" if more == "blue" else "blue")
        prov = {"source": f["source"], "assumptions": list(f["assumptions"])}
        out.append({"id": f["id"], "title": f["label"], "shortLabel": short, "moreOn": more,
                    "frequency": {"blue": {"k": f["k_blue"], "n": f["n_blue"], **prov},
                                  "red": {"k": f["k_red"], "n": f["n_red"], **prov}},
                    "sideP": round(f["side_p"], 3), "sideQ": round(f["side_q"], 3) if f.get("side_q") is not None else None,
                    "clarity": clarity(f["side_p"]),
                    "linkedToWinning": bool(f["win_p"] is not None and f["win_p"] < 0.1),
                    "league": {"blue": f["opp_blue_rate"], "red": f["opp_red_rate"]}, "layer": f["layer"]})
    return out


def side_gap(analysis, league_blue=None):
    """Map one team's "all" era analysis to the SideGap shape."""
    a = analysis
    blue, red = a["blue"], a["red"]
    out = {"winRate": {"blue": {"k": blue["k"], "n": blue["n"], "ci": blue["ci"], "source": "event", "assumptions": []},
                       "red": {"k": red["k"], "n": red["n"], "ci": red["ci"], "source": "event", "assumptions": []}},
           "drivers": [], "analysed": True}
    if league_blue and league_blue.get("n"):
        out["leagueBlueWinRate"] = {"k": league_blue["k"], "n": league_blue["n"], "ci": league_blue["ci"],
                                    "source": "event", "assumptions": []}
    if a.get("gap_confidence"):
        gc = a["gap_confidence"]
        out["gapConfidence"] = {"score": gc["score"], "band": gc["band"],
                                "breakdown": [{**b, "criterion": _plain_criterion(b["criterion"], a, league_blue)}
                                              for b in gc["breakdown"]]}
    if blue["n"] < MIN_PER_SIDE or red["n"] < MIN_PER_SIDE:
        out["analysed"] = False
        out["note"] = f"Too few games to analyse the gap ({blue['n']} blue, {red['n']} red; need {MIN_PER_SIDE} each)."
        return out
    out["tendencies"] = tendencies(a)
    band = (a.get("gap_confidence") or {}).get("band", "Low")
    if band == "Low":
        # Don't explain a gap that may be chance: no drivers, say why.
        out["note"] = (f"With this many games, a gap this size could easily be luck (gap confidence "
                       f"{a['gap_confidence']['score']}/100), so nothing is credited with causing it. The tendencies "
                       "below are still real differences in how they play each side.") if a.get("gap_confidence") else \
                      "With this many games, a gap this size could easily be luck, so nothing is credited with causing it."
        return out
    strong = "blue" if a["gap"] > 0 else "red"
    weak = "red" if strong == "blue" else "blue"
    gap_pts = abs(round(blue["rate"] * 100) - round(red["rate"] * 100))
    same_dir = lambda f: (f["blue_rate"] > f["red_rate"]) == (strong == "blue")
    cands = [f for f in a["factors"] if f["verdict"] == "candidate explanation" and same_dir(f)]
    cands.sort(key=lambda f: (f["layer"] == "outcomes", -(f["gap_share"] or 0)))
    # Weak tier, only for gaps that are likely real: the closest patterns that miss the bar (p < 0.25 instead of 0.1).
    weak = [f for f in a["factors"] if f not in cands and same_dir(f) and not f["map_wide"]
            and (f["gap_share"] or 0) > 0.1 and f["side_p"] is not None and f["side_p"] < WEAK_P
            and f["win_p"] is not None and f["win_p"] < WEAK_P]
    weak.sort(key=lambda f: (f["layer"] == "outcomes", -(f["gap_share"] or 0)))
    for f in weak:
        f["_weak"] = True
    used = 0
    for f in (cands + weak)[:MAX_DRIVERS]:
        pts = min(round((f["gap_share"] or 0) * gap_pts), gap_pts - used)
        if pts <= 0:
            continue
        used += pts
        title, short, detail, counter = _texts(f["id"], strong, weak)
        prov = {"source": f["source"], "assumptions": list(f["assumptions"])}   # the pattern's own basis; S1 is the panel's
        out["drivers"].append({
            "id": f["id"], "title": title, "shortLabel": short, "detail": detail,
            "frequency": {"blue": {"k": f["k_blue"], "n": f["n_blue"], **prov},
                          "red": {"k": f["k_red"], "n": f["n_red"], **prov}},
            "winRateWith": {"k": f["k_with"], "n": f["n_with"], "source": "event", "assumptions": []},
            "winRateWithout": {"k": f["k_without"], "n": f["n_without"], "source": "event", "assumptions": []},
            "points": pts, "confidence": "weak" if f.get("_weak") else BAND[f["confidence"]["band"]], "counter": counter,
            "layer": f["layer"], "confidenceScore": None if f.get("_weak") else f["confidence"]["score"],
            "tier": "weak" if f.get("_weak") else "candidate"})
    if any(d["tier"] == "weak" for d in out["drivers"]):
        out["note"] = ("Patterns marked weak signal are only hints: with this many games they could still be luck. Treat "
                       "them as leads to check in the games, not explanations. Points are rough, and never add up to more "
                       "than the gap.")
    elif not out["drivers"]:
        out["note"] = ("None of the tested draft, jungle or early-game patterns both happens more on the stronger side "
                       "and goes with winning: the gap may come from something not measured here, or be noise.")
    elif any(d["layer"] == "outcomes" for d in out["drivers"]):
        out["note"] = ("Early-outcome drivers (gold leads, first blood, objectives) show how the gap appears, not why. "
                       "Points are rough: some patterns overlap (a gold lead at 10 often comes with first blood), so "
                       "together they never add up to more than the gap.")
    return out


def build(con, teams, log=print):
    """teams: {team_id: name}. Returns {team_id: SideGap}. Builds the factor table once."""
    sides.build_rows(con)
    out = {}
    for tid, name in teams.items():
        try:
            rep, _ = sides.build(con, name, team_id=tid, rebuild_rows=False, write=False)
        except Exception as e:   # one team's failure shouldn't stop the export
            log(f"  side gap: {name} skipped ({type(e).__name__})")
            continue
        a = rep["eras"].get("all")
        if not a or not a["blue"]["n"] or not a["red"]["n"]:
            continue
        out[tid] = side_gap(a, rep["league_blue_winrate"].get("all"))
        # One season at a time: draft and jungle-action drivers often only show up within an era, because the
        # patterns (and the meta behind them) change between seasons. Same rules as "all", per era.
        eras = {}
        for key, era in ERAS.items():
            e = rep["eras"].get(era)
            if e and e["blue"]["n"] and e["red"]["n"]:
                eras[key] = side_gap(e, rep["league_blue_winrate"].get(era))
        if eras:
            out[tid]["eras"] = eras
    return out
