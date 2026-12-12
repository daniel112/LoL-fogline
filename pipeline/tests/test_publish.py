"""Publish guard tests: only solo queue data in the expected shape may be staged."""
import json
import tempfile
import unittest
from pathlib import Path

from fogline import publish

REC = {"id": "NA1_123", "patch": "16.22", "start": 1, "duration_s": 1800, "seed_tier": "MASTER", "winner": "100",
       "frame10_ms": 600230, "teams": {"100": {"Mid": {"champ": "Ahri", "gold10": 4000, "xp10": 5000, "cs10": 90, "gold15": 7000}}}}
RAW = {"source": publish.SOURCE, "platform": "na1", "generatedAt": "x", "games": 1, "patches": ["16.22"],
       "seed_tiers": ["MASTER"], "measure": "m", "notes": "",
       "roles": {"Top": {"sigma": 900, "matchups": [{"favoured": "A", "against": "B", "games": 4}, {"favoured": "A", "against": "C", "games": 80}],
                         "champion_strength": [{"champion": "A", "games": 200}, {"champion": "D", "games": 3}]}},
       "duos": {"sigma": 1300, "duos": [{"bot": "X", "support": "Y", "games": 5}]}}
STATS = publish.apply_thresholds(RAW)


class ThresholdTests(unittest.TestCase):
    def test_hides_small_samples_and_counts_them(self):
        n = publish.min_games(900)                      # ceil((1.96*900/250)^2) = 50
        self.assertEqual(n, 50)
        top = STATS["roles"]["Top"]
        self.assertEqual([m["games"] for m in top["matchups"]], [80])
        self.assertEqual([c["champion"] for c in top["champion_strength"]], ["A"])
        self.assertEqual(STATS["hidden"]["Top"], {"champions": 1, "matchups": 1})
        self.assertEqual(STATS["duos"]["duos"], [])
        self.assertEqual(STATS["thresholds"]["roles"]["Top"], 50)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        (self.root / "soloq").mkdir()

    def tearDown(self):
        self.d.cleanup()

    def write(self, name, content):
        (self.root / "soloq" / name).write_text(content)

    def test_valid_folder_passes(self):
        self.write("manifest.json", "{}")
        self.write("stats-na1-20261123000000.json", json.dumps(STATS))
        self.write("matches-na1-20261123000000.jsonl", json.dumps(REC) + "\n")
        publish.assert_only_soloq(self.root)

    def test_rejects_other_files(self):
        self.write("matchups.json", "{}")                    # e.g. the mixed pro+soloq report
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)
        (self.root / "soloq" / "matchups.json").unlink()
        (self.root / "profiles").mkdir()
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)

    def test_rejects_unthresholded_stats(self):
        self.write("stats-na1-20261123000000.json", json.dumps({**RAW}))     # no min_games: small samples present
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)

    def test_rejects_stats_with_pro_scopes(self):
        self.write("stats-na1-20261123000000.json", json.dumps({**STATS, "scopes": {"2026 (patch 16)": {}}}))
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)

    def test_rejects_player_ids_and_grid_ids(self):
        self.write("matches-na1-20261123000000.jsonl", json.dumps({**REC, "puuid": "abc"}) + "\n")
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)
        self.write("matches-na1-20261123000000.jsonl", json.dumps({**REC, "id": "2999600a-f1a5-48dd-b9b4-2ede9d2e0f52"}) + "\n")
        with self.assertRaises(SystemExit):
            publish.assert_only_soloq(self.root)


if __name__ == "__main__":
    unittest.main()
