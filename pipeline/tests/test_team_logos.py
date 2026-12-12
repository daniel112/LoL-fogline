"""team_logos lookup with a fake Leaguepedia (never calls the real API)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fogline import team_logos as tl


class CandidateNames(unittest.TestCase):
    def test_alias_and_sponsor(self):
        self.assertEqual(tl.candidate_names("LYON"), ["LYON", "LYON (2024 American Team)"])
        self.assertEqual(tl.candidate_names("Cloud9 Kia"), ["Cloud9 Kia", "Cloud9"])


class Run(unittest.TestCase):
    def test_matches_on_page_name_not_display_name(self):
        def fake_fetch(params):
            if params.get("tables") == "TeamRedirects":
                return {"cargoquery": [{"title": {"AllName": "LYON (2024 American Team)", "Team": "LYON (2024 American Team)"}}]}
            if params.get("tables") == "Teams":
                # Teams.Name would be "LYON"; the lookup must use the page name.
                self.assertIn('_pageName="LYON (2024 American Team)"', params["where"])
                return {"cargoquery": [{"title": {"Page": "LYON (2024 American Team)", "Image": "LYON logo.png"}}]}
            return {"query": {"pages": {"1": {"title": "File:LYON logo.png", "imageinfo": [{"thumburl": "https://img/lyon.png"}]}}}}

        with tempfile.TemporaryDirectory() as d, mock.patch.object(tl, "LOGO_DIR", Path(d)):
            out = tl.run(fetch=fake_fetch, teams=[("54198", "LYON"), ("1", "Unknown Team")])
            self.assertEqual(out["found"], ["LYON"])
            self.assertEqual(out["missing"], ["Unknown Team"])
            self.assertEqual(tl.known_logos(), {"54198": "https://img/lyon.png"})


if __name__ == "__main__":
    unittest.main()
