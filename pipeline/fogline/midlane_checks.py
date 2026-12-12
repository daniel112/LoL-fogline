"""Accuracy checks for mid roams (A11) against signals the detection didn't use.

1. Recall on kill events: laning-phase kills/assists by a mid whose VICTIM died far from the mid lane (a GRID kill
   position) — how many fall inside a detected roam or rotation? (Precision has no independent check.)
2. Face validity: champion roam rates across all pro games. Champions built to roam (global or long-range
   ultimates: Twisted Fate, Galio, Taliyah, Ryze...) should rank high; lane-bound control mages low.
3. Fast-move starts by champion (Teleport / global ultimates should dominate).
Writes generated/mid_validation.md and merges mid numbers into generated/accuracy.json.
"""
import json
import statistics
from collections import defaultdict

from . import paths
from .midlane import AWAY, WINDOW, mid_dist


def run(con):
    L = ["# Mid roam validation (A11)\n"]
    games = con.execute("SELECT * FROM mid_game").fetchall()
    laning = [g for g in games if g["laning_mid"]]
    L.append(f"{len(games)} mid player-games; {len(laning)} laned mid (the rest — lane swaps — are excluded).\n")

    # 1. recall on far-away takedowns
    hit = miss = 0
    examples = []
    for g in laning:
        trips = con.execute("SELECT t0, t1, kind FROM mid_roams WHERE game_id=? AND player_id=?",
                            (g["game_id"], g["player_id"])).fetchall()
        for k in con.execute("SELECT * FROM kills WHERE game_id=? AND killer_type='player' AND t BETWEEN ? AND ?",
                             (g["game_id"], *WINDOW)):
            if k["vx"] is None or mid_dist(k["vx"], k["vy"]) <= AWAY + 1000:
                continue
            if k["killer_id"] != g["player_id"] and g["player_id"] not in json.loads(k["assists"]):
                continue
            if any(t["t0"] - 5 <= k["t"] <= t["t1"] + 15 for t in trips):
                hit += 1
            else:
                miss += 1
                if len(examples) < 3:
                    examples.append(f"{g['game_date']} {g['player_name']} ({g['champion']}) takedown at "
                                    f"{k['t'] // 60}:{k['t'] % 60:02d}, {round(mid_dist(k['vx'], k['vy']))} units from mid")
    recall = hit / max(hit + miss, 1)
    L.append("## 1. Recall on kill events\n")
    L.append(f"Mid takedowns between 1:30 and 14:00 where the victim died more than {AWAY + 1000} units from the mid "
             f"lane (GRID kill position): **{hit + miss}**. Inside a detected roam or rotation: **{hit}** "
             f"(**{recall:.0%}**). Misses are mostly fights at the edge of the area or long-range kills from mid.")
    L += [f"- miss: {e}" for e in examples]

    # 2. champion face validity
    by = defaultdict(list)
    for g in laning:
        by[g["champion"]].append(g)
    rows = []
    for c, gs in by.items():
        if len(gs) >= 40:
            rows.append((c, len(gs), statistics.mean(g["roams"] for g in gs), statistics.mean(g["roams_pre8"] for g in gs),
                         sum(g["roams_with_takedown"] for g in gs) / max(sum(g["roams"] for g in gs), 1)))
    rows.sort(key=lambda r: -r[2])
    L.append("\n## 2. Face validity: roams per game by champion (≥40 games, all pro games)\n")
    L.append("| Champion | Games | Roams/game | Before 8:00 | Roams with a takedown |\n|---|---:|---:|---:|---:|")
    for c, n, r, r8, tk in rows:
        L.append(f"| {c} | {n} | {r:.2f} | {r8:.2f} | {tk:.0%} |")

    # 3. fast-move starts
    fast = defaultdict(lambda: [0, 0])
    for r in con.execute("SELECT g.champion, r.start FROM mid_roams r JOIN mid_game g USING (game_id, player_id)"):
        fast[r["champion"]][1] += 1
        fast[r["champion"]][0] += r["start"].startswith("fast")
    top = sorted(((c, f / t, t) for c, (f, t) in fast.items() if t >= 60), key=lambda x: -x[1])[:8]
    L.append("\n## 3. Trips that start with a fast move (Teleport, global ultimates), top champions\n")
    L.append(", ".join(f"{c} {p:.0%} ({t} trips)" for c, p, t in top))
    L.append("\n## Known limits\n- No wave or minion data: a roam on a pushed wave and one that loses a wave look the same; "
             "the lane gold change over the roam (vs the lane opponent) is the only cost measure.\n"
             "- Precision (how many detected roams are 'real' roams) can't be measured from the feed.\n"
             "- Thresholds are set from the measured distance distribution (median mid position ~400 units from the "
             "mid line; side lanes 6,000+).")
    (paths.OUT / "mid_validation.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    acc_path = paths.OUT / "accuracy.json"
    acc = json.loads(acc_path.read_text()) if acc_path.exists() else {}
    acc["mid_roam_recall"] = {"hit": hit, "total": hit + miss, "recall": recall,
                              "test": "share of 1:30-14:00 mid takedowns far from mid lane inside a detected roam/rotation"}
    acc_path.write_text(json.dumps(acc, indent=1), encoding="utf-8")
    return "\n".join(L)
