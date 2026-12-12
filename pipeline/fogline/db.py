"""SQLite store for extracted facts (stdlib only). Lives in generated/ (git-ignored): never commit it."""
import sqlite3

from . import paths

DB_PATH = paths.OUT / "fogline.sqlite"
EXTRACTOR_VERSION = 6

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
  game_id TEXT PRIMARY KEY, series_id TEXT, game_number INT, event TEXT, stage TEXT, patch TEXT,
  started_at TEXT, duration_s INT, blue_team_id TEXT, red_team_id TEXT, blue_team TEXT, red_team TEXT,
  winner_team_id TEXT, meta_valid INT, feed_first_seq INT, first_clock INT, n_events INT, n_pauses INT,
  extractor_version INT);
CREATE TABLE IF NOT EXISTS participants (
  game_id TEXT, player_id TEXT, player_name TEXT, team_id TEXT, side TEXT, champion TEXT,
  role TEXT, role_method TEXT, role_confidence TEXT, role_note TEXT,
  quest_seen TEXT,                          -- role-quest items held at any point (JSON list)
  PRIMARY KEY (game_id, player_id));
CREATE TABLE IF NOT EXISTS draft (
  game_id TEXT, seq INT, team_id TEXT, action TEXT, champion TEXT, PRIMARY KEY (game_id, seq));
CREATE TABLE IF NOT EXISTS snapshots (       -- one row per player per game-second that had an event
  game_id TEXT, player_id TEXT, t INT, x REAL, y REAL, gold_total INT, net_worth INT, alive INT,
  PRIMARY KEY (game_id, player_id, t));
CREATE TABLE IF NOT EXISTS kills (
  game_id TEXT, t INT, killer_type TEXT, killer_id TEXT, victim_id TEXT, assists TEXT,
  kx REAL, ky REAL, vx REAL, vy REAL, first_blood INT, killer_gold_before INT, killer_gold_after INT,
  respawn_s INT);
CREATE TABLE IF NOT EXISTS objectives (
  game_id TEXT, t INT, kind TEXT, target TEXT, player_id TEXT, team_id TEXT, x REAL, y REAL);
CREATE TABLE IF NOT EXISTS items (
  game_id TEXT, t INT, player_id TEXT, action TEXT, item_id TEXT, item_name TEXT, x REAL, y REAL, undone INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS npc_spawns (       -- GRID game-respawned-*TierNPC: when a monster (re)spawned
  game_id TEXT, t INT, npc TEXT, tier TEXT);
CREATE TABLE IF NOT EXISTS levels (           -- player-completed-increaseLevel: when a player reached each level
  game_id TEXT, t INT, player_id TEXT, level INT);
CREATE TABLE IF NOT EXISTS plates (           -- player-completed-destroyTurretPlate<Lane>: plate last-hit by player_id
  game_id TEXT, t INT, lane TEXT, player_id TEXT, team_id TEXT, x REAL, y REAL);
CREATE TABLE IF NOT EXISTS checkpoints (      -- GRID full-state resends mid-game (~6:30, ~13:00, ...): exact stats then
  game_id TEXT, t INT, player_id TEXT, minions INT, neutral INT, xp INT, level INT, gold_total INT, kills INT,
  deaths INT, assists INT, damage_dealt INT, damage_taken INT, vision_score REAL, health INT, max_health INT,
  PRIMARY KEY (game_id, t, player_id));
CREATE TABLE IF NOT EXISTS ults (
  game_id TEXT, t INT, player_id TEXT, ability TEXT, x REAL, y REAL);
CREATE TABLE IF NOT EXISTS final_players (   -- GRID's own end-of-game box score (ground truth for checks)
  game_id TEXT, player_id TEXT, team_id TEXT, kills INT, deaths INT, assists INT, cs_lane INT, cs_jungle INT,
  wards_killed INT, gold_total INT, damage_dealt INT, vision_score REAL, level INT, items TEXT,
  PRIMARY KEY (game_id, player_id));
CREATE TABLE IF NOT EXISTS final_teams (
  game_id TEXT, team_id TEXT, side TEXT, won INT, kills INT, deaths INT, objectives TEXT,
  PRIMARY KEY (game_id, team_id));
CREATE TABLE IF NOT EXISTS checks (
  game_id TEXT, check_name TEXT, status TEXT, detail TEXT, PRIMARY KEY (game_id, check_name));
CREATE INDEX IF NOT EXISTS snap_gp ON snapshots (game_id, player_id, t);
"""


# Placeholder / test accounts in GRID's data, mapped to the real player (fixes the data, not a heuristic).
# (team_id, test player_id) -> (real player_id, real name). Every player-id column (and kill assists) is rewritten,
# so all analyses and the roster treat those games as the real player's.
#   G2 Esports, 2026-06-07 (5 games): top laner listed as "LECTest1" -> BrokenBlade, G2's top laner in every other game.
PLAYER_ALIASES = {("47380", "123346"): ("22523", "BrokenBlade")}
ALIAS_COLUMNS = ("player_id", "killer_id", "victim_id", "opp_id")


def apply_player_aliases(con, log=print):
    """Rewrite PLAYER_ALIASES ids in every table. Idempotent: safe to run after every extract and before validate."""
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    changed = 0
    for (team_id, old), (new, name) in PLAYER_ALIASES.items():
        games = [r[0] for r in con.execute("SELECT game_id FROM participants WHERE player_id=? AND team_id=?", (old, team_id))]
        if not games:
            continue
        marks = ",".join("?" * len(games))
        for t in tables:
            cols = [c[1] for c in con.execute(f"PRAGMA table_info({t})")]
            if "game_id" not in cols:
                continue
            for c in cols:
                if c in ALIAS_COLUMNS:
                    changed += con.execute(f"UPDATE {t} SET {c}=? WHERE {c}=? AND game_id IN ({marks})", (new, old, *games)).rowcount
            if "assists" in cols:
                con.execute(f"UPDATE {t} SET assists=replace(assists, ?, ?) WHERE game_id IN ({marks})",
                            (f'"{old}"', f'"{new}"', *games))
            if "player_name" in cols:
                con.execute(f"UPDATE {t} SET player_name=? WHERE player_id=? AND game_id IN ({marks})", (name, new, *games))
    con.commit()
    if changed:
        log(f"player aliases: rewrote {changed} rows ({len(PLAYER_ALIASES)} test accounts)")
    return changed


def alias_roster_row(r):
    """The same aliases for a GRID rosters.csv row (dict), so validation matches the rewritten tables."""
    hit = PLAYER_ALIASES.get((r.get("team_id"), r.get("player_id")))
    if hit:
        r["player_id"], r["player_name"] = hit
    return r


def connect(path=DB_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=600)   # another stage may hold the write lock for a while
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


GAME_TABLES = ["games", "participants", "draft", "snapshots", "kills", "objectives", "items", "ults", "npc_spawns", "levels", "plates", "checkpoints",
               "final_players", "final_teams", "checks"]


def clear_game(con, game_id):
    for t in GAME_TABLES:
        con.execute(f"DELETE FROM {t} WHERE game_id = ?", (game_id,))


CRITICAL_CHECKS = ("feed_game_lifecycle", "meta_agreement", "kda_reconcile", "draft", "early_game_coverage", "roles")


def usable_game_ids(con):
    """Games that passed every critical integrity check. Analyses must only use these."""
    bad = {r[0] for r in con.execute(
        f"SELECT game_id FROM checks WHERE status='fail' AND check_name IN ({','.join('?' * len(CRITICAL_CHECKS))})",
        CRITICAL_CHECKS)}
    return {r[0] for r in con.execute("SELECT game_id FROM games")} - bad
