"""Solo queue crawler tests. Fake fetch + made-up matches only: never call the real Riot API from tests."""
import json
import tempfile
import unittest
from pathlib import Path

from fogline import soloq

KEY = "RGAPI-test-secret-do-not-log"
NAMES = {"1": "Annie", "2": "Olaf", "3": "Galio", "4": "Twisted Fate", "5": "Xin Zhao",
         "6": "Urgot", "7": "LeBlanc", "8": "Vladimir", "9": "Fiddlesticks", "10": "Kayle"}
POS = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]


def fake_match(mid="NA1_1", queue=420, duration=1800, version="16.17.700.1", positions=None):
    positions = positions or POS + POS
    ps = [{"participantId": i + 1, "championId": i + 1, "teamId": 100 if i < 5 else 200,
           "teamPosition": positions[i], "gameEndedInEarlySurrender": False} for i in range(10)]
    return {"metadata": {"matchId": mid},
            "info": {"queueId": queue, "gameVersion": version, "gameDuration": duration, "gameCreation": 1,
                     "participants": ps, "teams": [{"teamId": 100, "win": True}, {"teamId": 200, "win": False}]}}


def fake_timeline(minutes=20):
    frames = []
    for m in range(minutes + 1):
        frames.append({"timestamp": m * 60_000 + (37 if m else 0),
                       "participantFrames": {str(i): {"totalGold": 500 + m * 300 + i, "xp": m * 400,
                                                      "minionsKilled": m * 8, "jungleMinionsKilled": 0}
                                             for i in range(1, 11)}})
    return {"info": {"frames": frames}}


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class SlimTests(unittest.TestCase):
    def test_reads_gold_at_10_and_15_by_role(self):
        rec, why = soloq.slim(fake_match(), fake_timeline(), "DIAMOND", NAMES)
        self.assertIsNone(why)
        self.assertEqual(rec["patch"], "16.17")
        self.assertEqual(rec["teams"]["100"]["Mid"]["champ"], "Galio")
        self.assertEqual(rec["teams"]["100"]["Mid"]["gold10"], 500 + 10 * 300 + 3)    # frame at 10:00, participant 3
        self.assertEqual(rec["teams"]["200"]["Support"]["gold15"], 500 + 15 * 300 + 10)
        self.assertEqual(rec["winner"], "100")

    def test_skips(self):
        self.assertEqual(soloq.slim(fake_match(queue=440), fake_timeline(), "D", NAMES)[1], "not ranked solo")
        self.assertEqual(soloq.slim(fake_match(duration=200), fake_timeline(), "D", NAMES)[1], "remake")
        self.assertEqual(soloq.slim(fake_match(), fake_timeline(minutes=8), "D", NAMES)[1], "timeline shorter than 10 min")
        dup = POS + ["TOP", "TOP", "MIDDLE", "BOTTOM", "UTILITY"]
        self.assertEqual(soloq.slim(fake_match(positions=dup), fake_timeline(), "D", NAMES)[1], "positions missing or duplicated")
        self.assertEqual(soloq.slim(fake_match(), None, "D", NAMES)[1], "no timeline")
        self.assertEqual(soloq.slim(fake_match(duration=598), fake_timeline(), "D", NAMES)[1], "ended before 10 min")

    def test_unknown_champion_keeps_riot_id(self):
        rec, _ = soloq.slim(fake_match(), fake_timeline(), "D", {k: v for k, v in NAMES.items() if k != "1"})
        self.assertEqual(rec["teams"]["100"]["Top"]["champ"], "riot-1")


class LimiterTests(unittest.TestCase):
    def test_never_exceeds_limits(self):
        c = Clock()
        lim = soloq.RateLimiter([(20, 1), (100, 120)], now=c.now, sleep=c.sleep)
        stamps = []
        for _ in range(250):
            lim.take()
            stamps.append(c.t)
        for i in range(len(stamps)):
            self.assertLessEqual(sum(1 for s in stamps if stamps[i] - 1 < s <= stamps[i]), 20)
            self.assertLessEqual(sum(1 for s in stamps if stamps[i] - 120 < s <= stamps[i]), 100)

    def test_parse_header(self):
        self.assertEqual(soloq.parse_rate_limit("20:1,100:120"), [(20, 1), (100, 120)])
        self.assertEqual(soloq.parse_rate_limit(None), [])


class ClientTests(unittest.TestCase):
    def make(self, responses, logs):
        c = Clock()
        calls = []

        def fetch(url, headers):
            calls.append((url, headers))
            return responses.pop(0)
        cl = soloq.RiotClient(KEY, fetch=fetch, limiter=soloq.RateLimiter(now=c.now, sleep=c.sleep), log=logs.append)
        return cl, calls

    def test_key_in_header_never_in_url_or_logs(self):
        logs = []
        cl, calls = self.make([(429, {"Retry-After": "1"}, b""), (200, {}, b"[1]")], logs)
        self.assertEqual(cl.get("na1", "/x?y=1"), [1])
        self.assertTrue(all(KEY not in u and h["X-Riot-Token"] == KEY for u, h in calls))
        self.assertTrue(all(KEY not in line for line in logs))

    def test_404_is_none_and_401_raises_without_key(self):
        logs = []
        cl, _ = self.make([(404, {}, b""), (401, {}, b"")], logs)
        self.assertIsNone(cl.get("na1", "/x"))
        with self.assertRaises(soloq.KeyError_) as e:
            cl.get("na1", "/x")
        self.assertNotIn(KEY, str(e.exception))


class RankTests(unittest.TestCase):
    def test_parse_min_rank(self):
        self.assertEqual(soloq.parse_min_rank("d2"), ("DIAMOND", 2))
        self.assertEqual(soloq.parse_min_rank("Diamond 2"), ("DIAMOND", 2))
        self.assertEqual(soloq.parse_min_rank("diamond"), ("DIAMOND", 4))
        self.assertEqual(soloq.parse_min_rank("gm"), ("GRANDMASTER", 4))
        with self.assertRaises(SystemExit):
            soloq.parse_min_rank("emerald")
        with self.assertRaises(SystemExit):
            soloq.parse_min_rank("d5")

    def test_d2_only_requests_divisions_i_and_ii(self):
        asked = []

        def fetch(url, headers):
            asked.append(url)
            path = url.split(".com", 1)[1].split("?")[0]
            if "/entries/" in path:
                div = path.rsplit("/", 1)[1]
                page = url.split("page=")[1]
                return 200, {}, json.dumps([{"puuid": f"p-{div}"}] if page == "1" else []).encode()
            return 200, {}, json.dumps({"entries": []}).encode()
        c = Clock()
        cl = soloq.RiotClient(KEY, fetch=fetch, limiter=soloq.RateLimiter(now=c.now, sleep=c.sleep), log=lambda s: None)
        players = soloq.list_players(cl, "na1", "DIAMOND", 1, lambda s: None, min_division=2)
        self.assertEqual(sorted(players.values()), ["DIAMOND I", "DIAMOND II"])
        self.assertFalse(any("/DIAMOND/III" in u or "/DIAMOND/IV" in u for u in asked))


class CrawlTests(unittest.TestCase):
    def test_crawl_saves_and_resumes(self):
        responses = {
            "/lol/league/v4/challengerleagues": {"entries": [{"puuid": "p1"}]},
            "/lol/league/v4/grandmasterleagues": {"entries": []},
            "/lol/league/v4/masterleagues": {"entries": []},
            "/lol/league/v4/entries": [],
            "/ids": ["NA1_1", "NA1_2"],
            "/NA1_1/timeline": fake_timeline(), "/NA1_1": fake_match("NA1_1"),
            "/NA1_2/timeline": fake_timeline(), "/NA1_2": fake_match("NA1_2", queue=440),
        }

        def fetch(url, headers):
            path = url.split(".com", 1)[1].split("?")[0]
            for k, v in responses.items():
                if k in path and (k.endswith("timeline") or "timeline" not in path):
                    return 200, {}, json.dumps(v).encode()
            return 404, {}, b""
        c = Clock()
        with tempfile.TemporaryDirectory() as d:
            store = soloq.Store(Path(d))
            cl = soloq.RiotClient(KEY, fetch=fetch, limiter=soloq.RateLimiter(now=c.now, sleep=c.sleep), log=lambda s: None)
            out = soloq.crawl(cl, store, "na1", NAMES, log=lambda s: None, now=lambda: 1_800_000_000)
            self.assertEqual((out["saved"], out["skipped"]), (1, 1))
            again = soloq.Store(Path(d))
            self.assertEqual(again.count, 1)
            self.assertIn("NA1_2", again.seen)       # skipped ids are remembered too


if __name__ == "__main__":
    unittest.main()
