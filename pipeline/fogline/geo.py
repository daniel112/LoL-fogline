"""Summoner's Rift geometry in GRID game units (origin = blue fountain corner, map ~14800 square).

Camp coordinates are approximate camp centres; everything that uses them is an inference and
callers should treat matches as "near X", not "killed X".
"""
import math

MAP_SIZE = 14800
FOUNTAIN = {"blue": (394, 461), "red": (14340, 14391)}

CAMPS = {
    ("blue", "Blue Buff"): (3821, 8101), ("blue", "Gromp"): (2288, 8448),
    ("blue", "Wolves"): (3783, 6495), ("blue", "Raptors"): (6957, 5395),
    ("blue", "Red Buff"): (7772, 4030), ("blue", "Krugs"): (8394, 2641),
    ("red", "Blue Buff"): (11032, 6982), ("red", "Gromp"): (12703, 6443),
    ("red", "Wolves"): (11008, 8387), ("red", "Raptors"): (7852, 9474),
    ("red", "Red Buff"): (7101, 10900), ("red", "Krugs"): (6317, 12216),
}
SCUTTLES = {"Top Scuttle": (4400, 9600), "Bot Scuttle": (10500, 5170)}
PITS = {"Dragon pit": (9866, 4414), "Baron pit": (5007, 10471)}
# camps in the half of each jungle nearer top lane
TOPSIDE = {"blue": {"Blue Buff", "Gromp", "Wolves"}, "red": {"Red Buff", "Krugs", "Raptors"}}
# camp respawn after first clear (seconds), used to reject impossible double clears
RESPAWN = {"Blue Buff": 300, "Red Buff": 300}
SMALL_CAMP_RESPAWN = 135


def camp_half(side, name):
    if side is None:
        return "top" if "Top" in name else "bot"
    return "top" if name in TOPSIDE[side] else "bot"


def nearest_camp(x, y, radius=1050, scuttle_radius=600):
    """(side, name, distance) of the nearest camp/scuttle within range, else None."""
    best = None
    for (side, name), c in CAMPS.items():
        d = math.dist((x, y), c)
        if d < radius and (best is None or d < best[2]):
            best = (side, name, d)
    for name, c in SCUTTLES.items():
        d = math.dist((x, y), c)
        if d < scuttle_radius and (best is None or d < best[2]):
            best = (None, name, d)
    return best


def in_base(x, y):
    return (x < 1800 and y < 1800) or (x > 13000 and y > 13000)


def lane_distance(x, y):
    """Distance to each lane's centre path."""
    top = min(abs(x - 1300) if y > 1800 else 1e9, abs(y - 13500) if x < 13000 else 1e9)
    bot = min(abs(y - 1300) if x > 1800 else 1e9, abs(x - 13500) if y < 13000 else 1e9)
    mid = abs(x - y) / math.sqrt(2)
    return {"Top": top, "Mid": mid, "Bot": bot}


def lane_at(x, y):
    """Lane the point is on (incl. side brushes), or None. Side lanes ~1600 wide, mid ~1100."""
    if in_base(x, y):
        return None
    d = lane_distance(x, y)
    lane = min(d, key=d.get)
    return lane if d[lane] < (1100 if lane == "Mid" else 1600) else None


def zone(x, y, own_side=None):
    """Human-readable area name."""
    if x < 1800 and y < 1800:
        return "Blue base"
    if x > 13000 and y > 13000:
        return "Red base"
    c = nearest_camp(x, y, 900, 700)
    if c:
        side, name, _ = c
        if side is None:
            return name
        if own_side:
            return f"{'own' if side == own_side else 'enemy'} {name}"
        return f"{side} {name}"
    for name, p in PITS.items():
        if math.dist((x, y), p) < 900:
            return name
    lane = lane_at(x, y)
    if lane:
        return f"{lane} lane"
    if abs((x + y) - MAP_SIZE) < 1600:
        return "River (top)" if x < y else "River (bot)"
    half = "top half" if y > x else "bot half"
    return f"{'Blue' if x + y < MAP_SIZE else 'Red'} jungle ({half})"
