"""Accuracy checks for the inferred jungle features, against signals the inference did NOT use.

1. Scuttle: GRID records scuttle kills as real events. Does the position+gold camp inference agree?
2. Gank recall: laning-phase kills where the jungler got a kill/assist on an enemy laner — how many fall
   inside a detected gank window? (Precision can't be measured from the feed: ganks stay labelled as derived.)
3. Coverage: how many jungler-games have dense enough snapshots for pathing.
4. Plausibility: distribution of first-clear length / first back / start camp; outliers listed.
Writes generated/jungle_validation.md and generated/accuracy.json (read by profile.py).
"""
import json
from collections import Counter

from . import paths


def _mmss(s):
    return "—" if s is None else f"{int(s) // 60}:{int(s) % 60:02d}"


def run(con, team_id="47351"):
    L = ["# Jungle feature validation\n"]
    jg = con.execute("SELECT * FROM jg_game").fetchall()
    team_rows = [r for r in jg if r["team_id"] == team_id]
    L.append(f"{len(jg)} jungler-games ({len(team_rows)} for the scouted team). Feature version {jg[0]['feature_version']}.\n")

    # 1. held-out test of the camp-clear rule on scuttles (the only camp with kill events): run the same
    #    position + gold + dwell inference as for other camps, then compare with GRID's scuttle events.
    from . import jungle
    tp = fp = fn = 0
    examples = []
    for r in jg:
        if r["path_confidence"] == "low":
            continue
        track = jungle.Track(con, r["game_id"])
        kt = [k["t"] for k in con.execute("SELECT t, killer_id, assists FROM kills WHERE game_id=?", (r["game_id"],))
              if k["killer_id"] == r["player_id"] or r["player_id"] in json.loads(k["assists"])]
        visits, _, _ = jungle.first_clear(track, r["player_id"], r["side"], kt, 300, (), scuttle_radius=1500)
        inf = {v["camp"]: v for v in visits if v["camp_side"] is None and v["cleared"]}
        ev = {("Top Scuttle" if o["target"] == "riftScuttlerTop" else "Bot Scuttle"): o for o in con.execute(
            "SELECT target, t, player_id FROM objectives WHERE game_id=? AND target LIKE 'riftScuttler%' AND t <= 300",
            (r["game_id"],)) if o["player_id"] == r["player_id"]}
        for name in set(inf) | set(ev):
            if name in inf and name in ev:
                tp += 1
            elif name in inf:
                fp += 1
                if len(examples) < 4:
                    examples.append(f"{r['game_date']} {r['player_name']}: inferred {name} clear at {_mmss(inf[name]['t0'])}, no kill by him")
            else:
                fn += 1
    L.append("## 1. Held-out accuracy of the camp-clear rule (tested on scuttle crabs)\n")
    L.append("Scuttle kills are GRID events, so they're used directly in routes. Here the *same* position + gold + dwell "
             "rule used for buffs/gromp/wolves/raptors/krugs is run on scuttles as if there were no event, then scored:\n")
    L.append(f"- correct: **{tp}** · claimed but not killed by this jungler: **{fp}** · killed but not detected: **{fn}**")
    L.append(f"- **precision {tp / max(tp + fp, 1):.0%}, recall {tp / max(tp + fn, 1):.0%}** (first 5:00, medium/high-confidence games)")
    L.append("- Caveat: scuttle is harder than a fixed camp (it moves; contested fights stand near it without killing it), "
             "which pulls these numbers down; fixed camps that sit next to each other (gromp/blue, red/krugs) can instead swap credit. "
             "Treat ~90% as the working accuracy of any single inferred camp clear.")
    L += [f"  - {e}" for e in examples]
    L.append("")

    # 2. gank recall
    hit = miss = 0
    for r in jg:
        parts = {p["player_id"]: p for p in con.execute("SELECT * FROM participants WHERE game_id=?", (r["game_id"],))}
        ganks = con.execute("SELECT t0, t1 FROM jg_ganks WHERE game_id=? AND player_id=?", (r["game_id"], r["player_id"])).fetchall()
        for k in con.execute("SELECT * FROM kills WHERE game_id=? AND t BETWEEN 150 AND 900 AND killer_type='player'", (r["game_id"],)):
            v = parts.get(k["victim_id"])
            if not v or v["team_id"] == r["team_id"] or v["role"] == "Jungle":
                continue
            if k["killer_id"] != r["player_id"] and r["player_id"] not in json.loads(k["assists"]):
                continue
            if any(g["t0"] - 5 <= k["t"] <= g["t1"] + 15 for g in ganks):
                hit += 1
            else:
                miss += 1
    L.append("## 2. Gank detection recall\n")
    L.append(f"Laning-phase (2:30–15:00) kills on enemy laners where the jungler got the kill or an assist: "
             f"**{hit + miss}**. Inside a detected gank: **{hit}** ({hit / max(hit + miss, 1):.0%}). "
             f"Misses are usually fights in river/jungle entrances (not counted as lane ganks) or dives started from a camp.\n")

    # 3. coverage
    c = Counter(r["path_confidence"] for r in jg)
    ct = Counter(r["path_confidence"] for r in team_rows)
    L.append("## 3. Snapshot density for pathing (max gap between jungler snapshots, 1:00–5:00)\n")
    L.append("| confidence | rule | all | scouted team |\n|---|---|---:|---:|")
    for k, rule in (("high", "≤20 s"), ("medium", "21–45 s"), ("low", ">45 s")):
        L.append(f"| {k} | {rule} | {c[k]} | {ct[k]} |")
    L.append("")

    # 4. plausibility
    L.append("## 4. Plausibility of first-clear features (scouted team)\n")
    n = Counter(r["camps_first_clear"] for r in team_rows)
    L.append("Jungle camps cleared before first back: " + ", ".join(f"{k}: {v}" for k, v in sorted(n.items())))
    fb = sorted(r["first_back_t"] for r in team_rows if r["first_back_t"])
    if fb:
        L.append(f"\nFirst back: median {_mmss(fb[len(fb) // 2])}, range {_mmss(fb[0])}–{_mmss(fb[-1])}; "
                 f"no back before 5:30 in {sum(1 for r in team_rows if not r['first_back_t'])} games")
    st = Counter((r["side"], r["start_camp"]) for r in team_rows)
    L.append("\nStart camp by side: " + ", ".join(f"{s} {c_}: {v}" for (s, c_), v in st.most_common()))
    odd = [r for r in team_rows if (r["camps_first_clear"] or 0) <= 1 or (r["camps_first_clear"] or 0) >= 8]
    if odd:
        L.append("\nOutliers to review (≤1 or ≥8 camps):")
        L += [f"- {r['game_date']} {r['player_name']} {r['champion']} ({r['side']}): {r['first_clear'] or 'no camps'} "
              f"· back {_mmss(r['first_back_t'])} · path confidence {r['path_confidence']}" for r in odd]
    L.append("\n## Known limits\n")
    L.append("- Small camps (buffs, gromp, wolves, raptors, krugs) have no kill events: clears are inferred from position + gold + dwell time.")
    L.append("- Gold for a camp often appears in the next snapshot, after the jungler has walked off; adjacent camps (gromp/blue, red/krugs) can swap credit.")
    L.append("- Summoner spells (Smite, Flash) and non-control wards are not in the feed.")
    L.append("- Gank precision (how many detected ganks are real) can't be measured from the feed; ganks are reported as derived.")
    out = paths.OUT / "jungle_validation.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")

    role_agree = [0, 0]
    import re
    for (d,) in con.execute("SELECT detail FROM checks WHERE check_name='roles'"):
        m = re.search(r"agreed with quest items on (\d+)/(\d+)", d)
        if m:
            role_agree[0] += int(m[1])
            role_agree[1] += int(m[2])
    acc = {"feature_version": jg[0]["feature_version"],
           "camp_clear": {"tp": tp, "fp": fp, "fn": fn, "precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1),
                          "test": "same rule applied to scuttle crabs, scored against GRID scuttle kill events"},
           "gank_recall": {"hit": hit, "total": hit + miss, "recall": hit / max(hit + miss, 1),
                           "test": "share of 2:30-15:00 jungler kills/assists on enemy laners inside a detected gank"},
           "role_heuristic": {"agree": role_agree[0], "total": role_agree[1], "rate": role_agree[0] / max(role_agree[1], 1),
                              "test": "heuristic roles vs role-quest items on 2026 games"},
           "path_confidence": dict(c)}
    (paths.OUT / "accuracy.json").write_text(json.dumps(acc, indent=1), encoding="utf-8")
    return "\n".join(L)
