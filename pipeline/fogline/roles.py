"""Role inference. GRID's `roles` field is empty for LoL, so roles are inferred and every row records how.

Methods, best first:
  quest_item  (high)    2026+ patches: Top/Jungle/Mid/Support Quest items; bot laner = the one without one.
  heuristic   (medium)  jungle = most jungle CS, support = support item / lowest CS,
                        bot = closest to the support in the first 8 min (robust to lane swaps),
                        mid = closest to the mid diagonal, top = the rest.
The heuristic is also run on quest-item games so its accuracy can be measured (see validate.py).
"""
import json
import math
from collections import defaultdict

_Q = {"Top Lane Quest": "Top", "Jungle Quest": "Jungle", "Mid Lane Quest": "Mid",
      "Support Quest": "Support", "Bot Lane Quest": "Bot"}
QUEST_ROLE = {**_Q, **{k + " Reward": v for k, v in _Q.items()}}   # the item is renamed once the quest completes
SUPPORT_ITEMS = {"World Atlas", "Runic Compass", "Bounty of Worlds", "Celestial Opposition", "Dream Maker",
                 "Zaz'Zak's Realmspike", "Solstice Sleigh", "Bloodsong"}
ROLES = ["Top", "Jungle", "Mid", "Bot", "Support"]


def _early(con, gid, pid, t0=90, t1=480):
    return {r["t"]: (r["x"], r["y"]) for r in con.execute(
        "SELECT t, x, y FROM snapshots WHERE game_id=? AND player_id=? AND t BETWEEN ? AND ?", (gid, pid, t0, t1))}


def quest_role(item):
    """Role named by a role-quest item, incl. variants like 'Unleashed Teleport (Top Lane Quest Reward)'."""
    return next((r for k, r in _Q.items() if k in item), None)


def by_quest(players):
    """Roles from quest items. Returns (roles, complete): complete=True when all 5 are pinned down by items
    (4 quest roles + exactly one player without = Bot). Conflicting items (two players same role) → ({}, False)."""
    out = {}
    for p in players:
        rs = {quest_role(i) for i in p["items"]} - {None}
        if len(rs) == 1:
            out[p["player_id"]] = rs.pop()
    if len(set(out.values())) != len(out):
        return {}, False
    missing = [p["player_id"] for p in players if p["player_id"] not in out]
    if len(out) == 4 and len(missing) == 1 and "Bot" not in out.values():
        out[missing[0]] = "Bot"
        return out, True
    return out, len(out) == 5


def by_heuristic(con, gid, players):
    out, note = {}, {}
    left = {p["player_id"]: p for p in players}
    jid = max(left, key=lambda pid: left[pid]["cs_jungle"])
    out[jid] = "Jungle"
    note[jid] = f"most jungle CS ({left[jid]['cs_jungle']})"
    del left[jid]
    sup = next((pid for pid, p in left.items() if any(i in SUPPORT_ITEMS for i in p["items"])), None)
    if sup:
        note[sup] = "support item"
    else:
        sup = min(left, key=lambda pid: left[pid]["cs_lane"] + left[pid]["cs_jungle"])
        note[sup] = "lowest CS"
    out[sup] = "Support"
    del left[sup]
    sp = _early(con, gid, sup)

    def duo(pid):
        e = _early(con, gid, pid)
        ds = [math.dist(e[t], sp[t]) for t in e if t in sp]
        return sum(ds) / len(ds) if ds else 1e9
    bot = min(left, key=duo)
    out[bot], note[bot] = "Bot", f"stays ~{duo(bot):.0f}u from support early"
    del left[bot]

    def mid_off(pid):
        e = list(_early(con, gid, pid).values())
        return sum(abs(x - y) for x, y in e) / max(len(e), 1)
    mid = min(left, key=mid_off)
    out[mid], note[mid] = "Mid", f"avg {mid_off(mid):.0f}u off mid diagonal early"
    del left[mid]
    for pid in left:
        out[pid], note[pid] = "Top", "remaining player"
    return out, note


def infer_game(con, gid):
    """Writes role columns into participants. Returns {team_id: (quest_roles|None, heuristic_roles)}."""
    rows = con.execute("SELECT f.player_id, f.team_id, f.cs_lane, f.cs_jungle, f.items, p.quest_seen "
                       "FROM final_players f JOIN participants p USING (game_id, player_id) WHERE f.game_id=?",
                       (gid,)).fetchall()
    teams = defaultdict(list)
    for r in rows:
        # final inventory + every quest item seen during the game (quest items get sold/consumed late game)
        items = json.loads(r["items"]) + json.loads(r["quest_seen"] or "[]")
        teams[r["team_id"]].append({**dict(r), "items": items})
    result = {}
    for tid, players in teams.items():
        q, complete = by_quest(players)
        h, note = by_heuristic(con, gid, players)
        result[tid] = (q if complete else None, h)
        # partial quest info: keep quest roles, give the rest the heuristic's pick among the roles left
        fill = {}
        if q and not complete:
            left_roles = [r for r in ROLES if r not in q.values()]
            for p in players:
                if p["player_id"] not in q:
                    fill[p["player_id"]] = h[p["player_id"]] if h[p["player_id"]] in left_roles else None
            if None in fill.values() or len(set(fill.values())) != len(fill):
                q, fill = {}, {}   # heuristic and quest disagree: fall back fully to heuristic
        for p in players:
            pid = p["player_id"]
            if pid in q:
                role, method, conf = q[pid], "quest_item", "high"
                n = "role-quest item" if not (complete and pid not in {x["player_id"] for x in players if {quest_role(i) for i in x["items"]} - {None}}) else "only player without a role-quest item"
                if h[pid] != q[pid]:
                    n += f" (heuristic said {h[pid]})"
            elif pid in fill:
                role, method, conf, n = fill[pid], "quest+heuristic", "medium", f"teammates' quest items + {note[pid]}"
            else:
                role, method, n = h[pid], "heuristic", note[pid]
                conf = "medium"
            con.execute("UPDATE participants SET role=?, role_method=?, role_confidence=?, role_note=? "
                        "WHERE game_id=? AND player_id=?", (role, method, conf, n, gid, pid))
    return result
