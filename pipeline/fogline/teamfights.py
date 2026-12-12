"""Teamfights (docs/teamfights.md): v1 = ult activations (A27), fights (A26) and per-fight advantage inputs (A28).

Tables (every usable game):
  ult_casts      one row per ult activation (derived, A27): GRID's raw R casts with duplicates removed, form swaps
                 dropped, recasts / pet commands merged; `kind` 'ult' or 'spam' (low-cooldown R), `reach` 'normal',
                 'travel' or 'long_range'
  fights         one row per kill group (derived, A26): teamfight or skirmish, window, centre, who was present per
                 side, kills each way, result, gold, what they were fighting for and what was taken after, and the
                 A28 inputs at the start (players present, ults likely up, Control Wards near, Oracle Lens, gold)
  fight_players  one row per player per fight: present and why, died, takedowns, ult used / likely up at the start
  fight_ults     one row per ult activation linked to a fight, in order

Facts come from extract.py (kills, ults, snapshots, levels, items, objectives, checkpoints). GRID records no Q/W/E,
summoner spells, damage or health during fights, and no stealth ward placements; ult cooldowns are estimated.
"""
import bisect
import json
import math
from collections import Counter, defaultdict

from . import db, geo

FEATURE_VERSION = 1

# --- A26: what a fight is
KILL_GAP = 15            # s: a kill joins the group if it comes this soon after the group's last kill ...
KILL_RADIUS = 3000       # ... and this close to the group's running centre (mean victim position)
PRESENCE_RADIUS = 2500   # a player within this of the centre ...
PRE_WINDOW = 10          # ... from this long before the first kill ...
POST_WINDOW = 3          # ... to this long after the last kill is present
MIN_PER_SIDE = 3         # teamfight: at least this many present on each side ...
MIN_KILLS = 2            # ... and at least this many kills; anything else is a skirmish
FOLLOW_UP = 60           # s after the end: what the fight led to
OBJ_NEAR = 4000          # an objective this close to the centre is what they were fighting for

# --- A27: ult activations
DUP_GAP = 1              # casts by one player this close together are one cast (GRID sends many R casts twice)
DROP = {"jayce-r", "nidalee-r", "elise-r"}                          # form swaps: not an ult
SPAM = {"corki-r", "anivia-r", "karma-r", "leblanc-r", "sylas-r"}  # low-cooldown R: kept, never counted as an ult held
MERGE = {
    **{a: 5 for a in ("viktor-r", "aurora-r", "lucian-r", "jhin-r", "jarvan-i-v-r", "draven-r", "ornn-r", "nocturne-r")},
    **{a: 10 for a in ("gwen-r", "monkey-king-r", "akali-r", "twisted-fate-r", "zed-r", "taliyah-r", "naafiri-r")},
    **{a: 20 for a in ("ahri-r", "viego-r", "pyke-r")},
    **{a: 45 for a in ("annie-r", "ivern-r")},
}
TRAVEL = {"twisted-fate-r", "pantheon-r", "shen-r", "taliyah-r", "ryze-r", "galio-r", "nocturne-r", "sion-r"}
LONG_RANGE = {"xerath-r", "caitlyn-r", "ziggs-r", "ashe-r", "senna-r", "ezreal-r", "jinx-r", "gangplank-r", "jhin-r"}
KNOWN_HIGH = {"ezreal-r": "short cooldown, cast for poke from far away", "chogath-r": "likely includes Feast on monsters for stacks"}
CHECK_MAX_PER_GAME = 12  # rule 6: flag a champion with more activations per player-game ...
CHECK_MIN_P5_GAP = 30    # ... or a 5th-percentile gap between activations under this (s)

# --- A28: advantage inputs at the start
ULT_LEVEL = 6
CD_QUANTILE = 0.10       # a champion's ult cooldown = this quantile of its gaps between activations (league-wide)
CD_MIN_GAPS = 30
CD_DEFAULT = 80
WARD_WINDOW = 180        # Control Wards placed in the 3 min before the start ...
WARD_NEAR = 3000         # ... within this of the centre (A6)
HOLD = 6                 # a position is used for "where was he at the start" if seen within this of the start

EPIC = {"baron": "Baron", "riftHerald": "Rift Herald", "elderDragon": "Elder Dragon"}

SCHEMA = """
CREATE TABLE ult_casts (
  game_id TEXT, player_id TEXT, team_id TEXT, champion TEXT, ability TEXT, t0 INT, t1 INT, casts INT,
  x REAL, y REAL, kind TEXT, reach TEXT, feature_version INT);
CREATE INDEX ult_casts_g ON ult_casts (game_id, player_id, t0);
CREATE TABLE fights (
  game_id TEXT, fight_id INT, kind TEXT, t0 INT, t1 INT, first_kill_t INT, last_kill_t INT, x REAL, y REAL,
  zone TEXT, blue_present INT, red_present INT, blue_kills INT, red_kills INT, result TEXT,
  blue_networth INT, red_networth INT, blue_gold_gain INT, red_gold_gain INT,
  blue_ults_up INT, red_ults_up INT, blue_cw INT, red_cw INT, blue_lens INT, red_lens INT,
  blue_vision REAL, red_vision REAL, vision_t INT,
  fighting_for TEXT, objective TEXT, objective_t INT, objective_side TEXT, first_ult_side TEXT,
  feature_version INT, PRIMARY KEY (game_id, fight_id));
CREATE TABLE fight_players (
  game_id TEXT, fight_id INT, player_id TEXT, team_id TEXT, side TEXT, champion TEXT, role TEXT,
  present INT, present_by TEXT, died INT, died_t INT, takedowns INT, ult_used INT, ult_t INT, ult_up INT,
  level INT, networth INT, x REAL, y REAL, PRIMARY KEY (game_id, fight_id, player_id));
CREATE TABLE fight_ults (
  game_id TEXT, fight_id INT, seq INT, player_id TEXT, side TEXT, champion TEXT, ability TEXT, t INT, casts INT,
  x REAL, y REAL, kind TEXT, reach TEXT, PRIMARY KEY (game_id, fight_id, seq));
"""


# ------------------------------------------------------------------ A27: ult activations

def activations(casts, ability):
    """[(t, x, y)] raw R casts of one player (sorted by t) -> [(t0, t1, casts, x, y)] activations, or [] if the R
    isn't an ult. x, y = where the first cast was."""
    if ability in DROP:
        return []
    window = MERGE.get(ability, DUP_GAP)
    out = []
    for t, x, y in casts:
        if out and t - out[-1][1] <= window:
            a = out[-1]
            out[-1] = (a[0], t, a[2] + (t - a[1] > DUP_GAP), a[3], a[4])   # duplicates aren't extra casts
        else:
            out.append((t, t, 1, x, y))
    return out


def ult_kind(ability):
    return "spam" if ability in SPAM else "ult"


def ult_reach(ability):
    return "travel" if ability in TRAVEL else "long_range" if ability in LONG_RANGE else "normal"


def build_ult_casts(con, games, parts):
    con.execute("DELETE FROM ult_casts")
    raw = defaultdict(list)
    marks = ",".join("?" * len(games))
    for r in con.execute(f"SELECT game_id, player_id, ability, t, x, y FROM ults WHERE game_id IN ({marks}) "
                         "ORDER BY game_id, player_id, ability, t", list(games)):
        raw[(r[0], r[1], r[2])].append((r[3], r[4], r[5]))
    rows = []
    for (gid, pid, ability), casts in raw.items():
        p = parts.get((gid, pid))
        if not p:
            continue
        for t0, t1, n, x, y in activations(casts, ability):
            rows.append((gid, pid, p["team_id"], p["champion"], ability, t0, t1, n, x, y, ult_kind(ability),
                         ult_reach(ability), FEATURE_VERSION))
    con.executemany("INSERT INTO ult_casts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def ult_checks(con):
    """Rule 6: champions whose activations still look like recasts. -> (cooldowns {ability: s}, flagged [...])."""
    per = defaultdict(lambda: [0, set(), []])        # ability -> [activations, player-games, gaps]
    last = {}
    for gid, pid, ability, t0, kind in con.execute(
            "SELECT game_id, player_id, ability, t0, kind FROM ult_casts ORDER BY game_id, player_id, ability, t0"):
        a = per[ability]
        a[0] += 1
        a[1].add((gid, pid))
        k = (gid, pid, ability)
        if k in last:
            a[2].append(t0 - last[k])
        last[k] = t0
    cooldowns, flagged = {}, []
    for ability, (n, pg, gaps) in per.items():
        gaps.sort()
        if len(gaps) >= CD_MIN_GAPS:
            cooldowns[ability] = gaps[int(CD_QUANTILE * (len(gaps) - 1))]
        if len(pg) >= 15 and ability not in SPAM and ability not in KNOWN_HIGH:
            per_game = n / len(pg)
            p5 = gaps[int(0.05 * (len(gaps) - 1))] if gaps else None
            if per_game > CHECK_MAX_PER_GAME or (p5 is not None and p5 < CHECK_MIN_P5_GAP):
                flagged.append((ability, round(per_game, 1), p5, len(pg)))
    return cooldowns, sorted(flagged, key=lambda f: -f[1])


def champion_abilities(con):
    """Champion -> its R ability id as GRID names it (e.g. Wukong -> monkey-king-r), from the casts themselves."""
    out = {}
    for champ, ability, n in con.execute(
            "SELECT p.champion, u.ability, COUNT(*) FROM ults u JOIN participants p ON p.game_id = u.game_id "
            "AND p.player_id = u.player_id GROUP BY 1, 2 ORDER BY 3"):
        out[champ] = ability        # most common last wins (Sylas casts other champions' ults too)
    return out


def ult_tracked(ability):
    """True when 'ult likely up' is estimated for this R (A28): a real ult, not a form swap or low-cooldown R."""
    return ability is not None and ability not in DROP and ult_kind(ability) == "ult"


# ------------------------------------------------------------------ A26: kill groups

def group_kills(kills):
    """kills sorted by t, each a dict with t, vx, vy -> [[kill, ...], ...] (A26 rule 1)."""
    groups, cur, centre = [], None, None
    for k in kills:
        if cur and k["t"] - cur[-1]["t"] <= KILL_GAP and math.dist((k["vx"], k["vy"]), centre) < KILL_RADIUS:
            cur.append(k)
        else:
            cur = [k]
            groups.append(cur)
        centre = (sum(c["vx"] for c in cur) / len(cur), sum(c["vy"] for c in cur) / len(cur))
    return groups


def _centre(group):
    return (sum(k["vx"] for k in group) / len(group), sum(k["vy"] for k in group) / len(group))


# ------------------------------------------------------------------ build

class _Game:
    """One game's facts, loaded once."""

    def __init__(self, con, gid, parts):
        self.gid = gid
        self.players = {pid: p for (g, pid), p in parts.items() if g == gid}
        self.side = {pid: p["side"] for pid, p in self.players.items()}
        self.snaps = defaultdict(list)
        for pid, t, x, y, nw, gold, alive in con.execute(
                "SELECT player_id, t, x, y, net_worth, gold_total, alive FROM snapshots WHERE game_id=? ORDER BY t", (gid,)):
            if pid in self.players:
                self.snaps[pid].append((t, x, y, nw, gold, alive))
        self.snap_t = {pid: [s[0] for s in v] for pid, v in self.snaps.items()}
        self.kills = [dict(r) for r in con.execute(
            "SELECT t, killer_type, killer_id, victim_id, assists, vx, vy FROM kills WHERE game_id=? AND vx IS NOT NULL "
            "ORDER BY t", (gid,))]
        self.kills = [k for k in self.kills if k["victim_id"] in self.players]
        self.ults = [dict(r) for r in con.execute(
            "SELECT player_id, champion, ability, t0, t1, casts, x, y, kind, reach FROM ult_casts WHERE game_id=? "
            "ORDER BY t0", (gid,))]
        self.ult_by_player = defaultdict(list)
        for u in self.ults:
            self.ult_by_player[u["player_id"]].append(u["t0"])
        self.levels = defaultdict(list)
        for pid, t, lvl in con.execute("SELECT player_id, t, level FROM levels WHERE game_id=? ORDER BY t", (gid,)):
            self.levels[pid].append((t, lvl))
        self.items = [dict(r) for r in con.execute(
            "SELECT t, player_id, action, item_name, x, y FROM items WHERE game_id=? AND undone=0 AND item_name IN "
            "('Control Ward', 'Oracle Lens') ORDER BY t", (gid,))]
        self.objs = [dict(r) for r in con.execute(
            "SELECT t, kind, target, team_id, x, y FROM objectives WHERE game_id=? ORDER BY t", (gid,))]
        self.spawns = [dict(r) for r in con.execute("SELECT t, npc FROM npc_spawns WHERE game_id=? ORDER BY t", (gid,))]
        self.cps = defaultdict(dict)
        for t, pid, vs in con.execute("SELECT t, player_id, vision_score FROM checkpoints WHERE game_id=?", (gid,)):
            self.cps[t][pid] = vs

    def snap_at(self, pid, t, before_only=True, tol=None):
        ts = self.snap_t.get(pid)
        if not ts:
            return None
        i = bisect.bisect_right(ts, t) - 1
        cands = [i] if before_only else [i, i + 1]
        best = None
        for j in cands:
            if 0 <= j < len(ts) and (tol is None or abs(ts[j] - t) <= tol):
                if best is None or abs(ts[j] - t) < abs(ts[best] - t):
                    best = j
        return self.snaps[pid][best] if best is not None else None

    def level_at(self, pid, t):
        lvl = 1
        for lt, lv in self.levels.get(pid, []):
            if lt > t:
                break
            lvl = lv
        return lvl


def _side_of_team(g, team_id):
    for p in g.players.values():
        if p["team_id"] == team_id:
            return p["side"]
    return None


def _objective_label(target):
    if target in EPIC:
        return EPIC[target]
    if target.endswith("Drake"):
        return f"{target[:-5].capitalize()} Drake"
    if target.startswith("voidGrub"):
        return "Void Grubs"
    if target.endswith("Atakhan"):
        return "Atakhan"
    if target.startswith("riftScuttler"):
        return "Scuttle crab"
    if "-turret-" in target:
        return "Tower"
    if "inhibitor" in target or "barracks" in target:
        return "Inhibitor"
    if target.endswith("nexus"):
        return "Nexus"
    return target


def _is_epic(target):
    return (target in EPIC or target.endswith("Drake") or target.startswith("voidGrub") or target.endswith("Atakhan"))


def _fighting_for(g, t0, t1, c):
    """(fighting_for, objective taken after, its t, taking side). Objectives are events; 'fighting for' is derived."""
    taken = None
    for o in g.objs:
        if t0 - 5 <= o["t"] <= t1 + FOLLOW_UP and o["x"] is not None and math.dist((o["x"], o["y"]), c) < OBJ_NEAR:
            if o["kind"] == "monster" and o["target"].startswith("riftScuttler") and taken:
                continue
            if taken is None or (_is_epic(o["target"]) and not _is_epic(taken["target"])):
                taken = o
    if taken and _is_epic(taken["target"]):
        label = _objective_label(taken["target"])
        return label, label, taken["t"], _side_of_team(g, taken["team_id"])
    # An epic monster alive (spawned, taken later) near the fight: setting up for it.
    for o in g.objs:
        if o["t"] > t0 and o["kind"] == "monster" and _is_epic(o["target"]) and o["x"] is not None \
                and math.dist((o["x"], o["y"]), c) < OBJ_NEAR:
            spawned = [s["t"] for s in g.spawns if s["npc"] == o["target"] and s["t"] <= o["t"]]
            if spawned and spawned[-1] <= t1 + FOLLOW_UP:
                label = _objective_label(o["target"])
                after = (_objective_label(taken["target"]), taken["t"], _side_of_team(g, taken["team_id"])) if taken else (None, None, None)
                return label, *after
            break
    if taken:
        label = _objective_label(taken["target"])
        return label, label, taken["t"], _side_of_team(g, taken["team_id"])
    return None, None, None, None


def fight_rows(g, cooldowns, champ_ability):
    """-> [(fight_row, player_rows, ult_rows)] for one game."""
    out = []
    for fid, group in enumerate(group_kills(g.kills), start=1):
        c = _centre(group)
        fk, lk = group[0]["t"], group[-1]["t"]
        w0, w1 = fk - PRE_WINDOW, lk + POST_WINDOW
        # Ults in the window near the fight, or travel / long-range ults at any distance (A27 rule 5).
        ults = [u for u in g.ults if w0 <= u["t0"] <= w1 and u["player_id"] in g.players
                and (u["reach"] != "normal" or (u["x"] is not None and math.dist((u["x"], u["y"]), c) <= PRESENCE_RADIUS))]
        t0 = min([fk] + [u["t0"] for u in ults if u["t0"] <= fk])
        t1 = w1
        present = {}
        for k in group:
            present.setdefault(k["victim_id"], "died")
            if k["killer_type"] == "player" and k["killer_id"] in g.players:
                present.setdefault(k["killer_id"], "kill")
            for a in json.loads(k["assists"] or "[]"):
                if a in g.players:
                    present.setdefault(a, "assist")
        for u in ults:
            if u["reach"] != "long_range":
                present.setdefault(u["player_id"], "ult")
        for pid in g.players:
            if pid in present:
                continue
            ts = g.snap_t.get(pid, [])
            i = bisect.bisect_left(ts, w0)
            while i < len(ts) and ts[i] <= w1:
                s = g.snaps[pid][i]
                if s[5] and s[1] is not None and math.dist((s[1], s[2]), c) <= PRESENCE_RADIUS:
                    present[pid] = "position"
                    break
                i += 1
        n = Counter(g.side[p] for p in present)
        kills = Counter("red" if g.side[k["victim_id"]] == "blue" else "blue" for k in group)
        kind = "teamfight" if n["blue"] >= MIN_PER_SIDE and n["red"] >= MIN_PER_SIDE and len(group) >= MIN_KILLS else "skirmish"
        result = "blue" if kills["blue"] > kills["red"] else "red" if kills["red"] > kills["blue"] else "trade"

        prow, up, lens, nw, gain = [], Counter(), Counter(), Counter(), Counter()
        deaths = {k["victim_id"]: k["t"] for k in group}
        takedowns = Counter()
        for k in group:
            if k["killer_type"] == "player":
                takedowns[k["killer_id"]] += 1
            for a in json.loads(k["assists"] or "[]"):
                takedowns[a] += 1
        used = {}
        for u in ults:
            used.setdefault(u["player_id"], u)
        for pid, p in g.players.items():
            s0 = g.snap_at(pid, t0)
            s1 = g.snap_at(pid, t1 + 5)
            if s0:
                nw[p["side"]] += s0[3] or 0
            if s0 and s1:
                gain[p["side"]] += (s1[4] or 0) - (s0[4] or 0)
            lvl = g.level_at(pid, t0)
            ult_up = None
            ability = champ_ability.get(p["champion"])
            if pid in present and ability is not None and ability not in DROP and ult_kind(ability) == "ult":
                if lvl < ULT_LEVEL:
                    ult_up = 0
                else:
                    cd = cooldowns.get(ability, CD_DEFAULT)
                    prev = [t for t in g.ult_by_player.get(pid, []) if t < t0]
                    ult_up = int(not prev or t0 - prev[-1] >= cd)
                up[p["side"]] += ult_up
            has_lens = False
            for it in g.items:
                if it["t"] > t0:
                    break
                if it["player_id"] == pid and it["item_name"] == "Oracle Lens":
                    has_lens = it["action"] in ("purchased", "acquired")
            if pid in present and has_lens:
                lens[p["side"]] += 1
            pos = g.snap_at(pid, t0, before_only=False, tol=HOLD)
            u = used.get(pid)
            prow.append((g.gid, fid, pid, p["team_id"], p["side"], p["champion"], p["role"], int(pid in present),
                         present.get(pid), int(pid in deaths), deaths.get(pid), takedowns.get(pid, 0),
                         int(u is not None), u["t0"] if u else None, ult_up, lvl, s0[3] if s0 else None,
                         pos[1] if pos else None, pos[2] if pos else None))
        cw = Counter()
        for it in g.items:
            if it["item_name"] == "Control Ward" and it["action"] == "lost" and t0 - WARD_WINDOW <= it["t"] <= t0 \
                    and it["x"] is not None and not geo.in_base(it["x"], it["y"]) \
                    and math.dist((it["x"], it["y"]), c) <= WARD_NEAR and it["player_id"] in g.side:
                cw[g.side[it["player_id"]]] += 1
        cp_t = max((t for t in g.cps if t <= t0), default=None)
        vis = Counter()
        if cp_t is not None:
            for pid, vs in g.cps[cp_t].items():
                if pid in g.side:
                    vis[g.side[pid]] += vs or 0
        fighting_for, obj, obj_t, obj_side = _fighting_for(g, t0, t1, c)
        first_ult = next((g.side[u["player_id"]] for u in ults if u["kind"] == "ult"), None)
        frow = (g.gid, fid, kind, t0, t1, fk, lk, c[0], c[1], geo.zone(*c), n["blue"], n["red"], kills["blue"],
                kills["red"], result, nw["blue"], nw["red"], gain["blue"], gain["red"], up["blue"], up["red"],
                cw["blue"], cw["red"], lens["blue"], lens["red"],
                round(vis["blue"], 1) if cp_t is not None else None, round(vis["red"], 1) if cp_t is not None else None,
                cp_t, fighting_for, obj, obj_t, obj_side, first_ult, FEATURE_VERSION)
        urow = [(g.gid, fid, i, u["player_id"], g.side[u["player_id"]], u["champion"], u["ability"], u["t0"],
                 u["casts"], u["x"], u["y"], u["kind"], u["reach"]) for i, u in enumerate(ults, start=1)]
        out.append((frow, prow, urow))
    return out


def build(con, log=print):
    games = db.usable_game_ids(con)
    for t in ("ult_casts", "fights", "fight_players", "fight_ults"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.executescript(SCHEMA)
    parts = {(r["game_id"], r["player_id"]): dict(r) for r in con.execute(
        "SELECT game_id, player_id, team_id, side, champion, role FROM participants")}
    n_ults = build_ult_casts(con, games, parts)
    cooldowns, flagged = ult_checks(con)
    champ_ability = champion_abilities(con)
    n_f = Counter()
    for gid in sorted(games):
        g = _Game(con, gid, parts)
        for frow, prows, urows in fight_rows(g, cooldowns, champ_ability):
            con.execute(f"INSERT INTO fights VALUES ({','.join('?' * len(frow))})", frow)
            con.executemany(f"INSERT INTO fight_players VALUES ({','.join('?' * 19)})", prows)
            con.executemany(f"INSERT INTO fight_ults VALUES ({','.join('?' * 13)})", urows)
            n_f[frow[2]] += 1
    con.commit()
    log(f"teamfights v{FEATURE_VERSION}: {len(games)} games, {n_ults} ult activations, "
        f"{n_f['teamfight']} teamfights, {n_f['skirmish']} skirmishes")
    return flagged


# ------------------------------------------------------------------ checks + report

def checks(con, flagged=None):
    """Integrity: every kill on a player sits in exactly one group; fight kills match GRID's final box score.
    Results go to the `checks` table (not critical: a mismatch never removes a game)."""
    games = db.usable_game_ids(con)
    fight_kills = {r[0]: r[1] for r in con.execute("SELECT game_id, SUM(blue_kills + red_kills) FROM fights GROUP BY game_id")}
    kill_rows = {r[0]: r[1] for r in con.execute(
        "SELECT k.game_id, COUNT(*) FROM kills k JOIN participants p ON p.game_id = k.game_id AND p.player_id = k.victim_id "
        "WHERE k.vx IS NOT NULL GROUP BY k.game_id")}
    box = {r[0]: r[1] for r in con.execute("SELECT game_id, SUM(deaths) FROM final_players GROUP BY game_id")}
    res = Counter()
    rows = []
    for gid in games:
        fk, kr, bx = fight_kills.get(gid, 0), kill_rows.get(gid, 0), box.get(gid)
        if fk != kr:
            status, detail = "fail", f"{fk} kills in fights, {kr} kill events"
        elif bx is not None and fk != bx:
            status, detail = "warn", f"{fk} kills in fights, box score says {bx} deaths"
        else:
            status, detail = "ok", f"{fk} kills"
        res[status] += 1
        rows.append((gid, "teamfight_kills", status, detail))
    con.executemany("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)", rows)
    con.commit()
    out = {"games": len(games), "kills_ok": res["ok"], "kills_warn": res["warn"], "kills_fail": res["fail"]}
    if flagged is not None:
        out["ult_flagged"] = flagged
    return out


def _mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def report(con, team_name, flagged=None):
    chk = checks(con, flagged)
    lines = ["# Teamfights (v1)", "",
             f"Integrity: {chk['kills_ok']} games where fight kills match the box score, {chk['kills_warn']} off from "
             f"the box score, {chk['kills_fail']} where a kill isn't in exactly one group.", ""]
    if flagged:
        lines.append("Ult rule check (A27 rule 6): champions that still look like recasts:")
        lines += [f"- {a}: {pg} activations per player-game, 5th-pct gap {p5}s, {n} player-games" for a, pg, p5, n in flagged]
        lines.append("")
    lg = con.execute("SELECT COUNT(*), COUNT(DISTINCT game_id) FROM fights WHERE kind='teamfight'").fetchone()
    lines.append(f"League: {lg[0]} teamfights in {lg[1]} games ({lg[0] / max(lg[1], 1):.2f} per game).")
    tid = next((r[0] for r in con.execute(
        "SELECT blue_team_id FROM games WHERE blue_team=? UNION SELECT red_team_id FROM games WHERE red_team=?",
        (team_name, team_name))), None)
    if tid:
        rows = con.execute(
            "SELECT f.*, p.side AS us FROM fights f JOIN (SELECT DISTINCT game_id, side FROM participants WHERE team_id=?) p "
            "ON p.game_id = f.game_id WHERE f.kind='teamfight'", (tid,)).fetchall()
        won = sum(r["result"] == r["us"] for r in rows)
        lost = sum(r["result"] not in (r["us"], "trade") for r in rows)
        lines.append(f"{team_name}: {len(rows)} teamfights, won {won}, lost {lost}, traded {len(rows) - won - lost}.")
    return "\n".join(lines)
