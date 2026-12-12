"""player_photos matching and flow, with a fake Leaguepedia (never calls the real API)."""
import unittest
from unittest import mock

from fogline import player_photos as pp


class PickPage(unittest.TestCase):
    def test_single_candidate(self):
        c = [{"page": "Blaber", "team": "Cloud9", "role": "Jungle", "image": "a.png"}]
        self.assertEqual(pp.pick_page(c, "Cloud9 Kia", "jungle")["page"], "Blaber")

    def test_team_match_beats_role(self):
        c = [{"page": "Loki (A)", "team": "Cloud9", "role": "Mid", "image": "a.png"},
             {"page": "Loki (B)", "team": "Other Team", "role": "Mid", "image": "b.png"}]
        self.assertEqual(pp.pick_page(c, "Cloud9 Kia", "mid")["page"], "Loki (A)")

    def test_role_breaks_tie(self):
        c = [{"page": "X (1)", "team": "", "role": "Top", "image": "a.png"},
             {"page": "X (2)", "team": "", "role": "Support", "image": "b.png"}]
        self.assertEqual(pp.pick_page(c, "Some Team", "support")["page"], "X (2)")

    def test_ambiguous_is_skipped(self):
        c = [{"page": "X (1)", "team": "", "role": "Mid", "image": "a.png"},
             {"page": "X (2)", "team": "", "role": "Mid", "image": "b.png"}]
        self.assertIsNone(pp.pick_page(c, "Some Team", "mid"))


class SortKey(unittest.TestCase):
    def test_newest_wins(self):
        files = ["C9 Blaber 2019 Split 1.png", "C9 Blaber 2026 Split 1.png", "C9 Blaber 2026 Split 2.png", "C9 Blaber 2025 Worlds.png"]
        self.assertEqual(max(files, key=pp.photo_sort_key), "C9 Blaber 2026 Split 2.png")


class Run(unittest.TestCase):
    def test_downloads_matched_and_reports_the_rest(self):
        def fake_fetch(params):
            if params.get("tables") == "PlayerRedirects":
                return {"cargoquery": [{"title": {"AllName": "Blaber", "OverviewPage": "Blaber"}},
                                       {"title": {"AllName": "Ghost", "OverviewPage": "Ghost (1)"}},
                                       {"title": {"AllName": "Ghost", "OverviewPage": "Ghost (2)"}}]}
            if params.get("tables") == "Players" and params.get("fields") == "ID,OverviewPage":
                return {"cargoquery": [{"title": {"ID": "Nobody", "OverviewPage": "Nobody (Real Person)"}}]}
            if params.get("tables") == "Players":
                return {"cargoquery": [{"title": {"OverviewPage": "Blaber", "Team": "Cloud9", "Role": "Jungle", "Image": "Blaber 2026.png"}},
                                       {"title": {"OverviewPage": "Ghost (1)", "Team": "", "Role": "Bot", "Image": "g1.png"}},
                                       {"title": {"OverviewPage": "Ghost (2)", "Team": "", "Role": "Bot", "Image": "g2.png"}}]}
            if params.get("tables") == "PlayerImages":
                return {"cargoquery": [{"title": {"FileName": "C9 Blaber 2024 Split 1.png", "Link": "Blaber", "IsProfileImage": "1"}},
                                       {"title": {"FileName": "Blaber 2026.png", "Link": "Blaber", "IsProfileImage": "1"}}]}
            return {"query": {"pages": {"1": {"title": "File:Blaber 2026.png", "imageinfo": [{"thumburl": "https://img/blaber.png"}]}}}}

        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pp, "PHOTO_DIR", Path(d)):
            def no_download(url):
                raise AssertionError("photos must not be downloaded by default")

            out = pp.run(fetch=fake_fetch, fetch_bytes=no_download,
                         players=[("1", "Blaber", "Cloud9 Kia", "jungle"), ("2", "Ghost", "Team X", "bot"), ("3", "Nobody", "Team X", "mid")])
            self.assertEqual(out["found"], 1)
            self.assertEqual(pp.known_photos(), {"1": "https://img/blaber.png"})
            self.assertFalse((Path(d) / "1.png").exists())
            self.assertEqual(len(out["ambiguous"]), 1)
            # "Nobody" is found by in-game ID; its page has no photo, so it's reported, not downloaded.
            self.assertEqual(len(out["unmatched"]), 1)
            self.assertIn("no photo", out["unmatched"][0])


if __name__ == "__main__":
    unittest.main()
