"""Unit tests for the teamfight rules (A26 kill groups, A27 ult activations). No GRID data needed."""
import unittest

from fogline import teamfights as tf


def kill(t, x, y):
    return {"t": t, "vx": x, "vy": y}


class UltActivations(unittest.TestCase):
    def test_duplicates_merge(self):
        # GRID often sends one cast twice in the same second.
        self.assertEqual(len(tf.activations([(100, 0, 0), (100, 0, 0), (101, 0, 0), (300, 0, 0)], "leona-r")), 2)

    def test_form_swaps_dropped(self):
        for a in ("jayce-r", "nidalee-r", "elise-r"):
            self.assertEqual(tf.activations([(10, 0, 0), (20, 0, 0)], a), [])

    def test_recast_window(self):
        # Ahri's three dashes inside 20 s are one use; a dash 100 s later is a new one.
        acts = tf.activations([(100, 0, 0), (105, 0, 0), (112, 0, 0), (212, 0, 0)], "ahri-r")
        self.assertEqual([(a[0], a[2]) for a in acts], [(100, 3), (212, 1)])

    def test_kinds_and_reach(self):
        self.assertEqual(tf.ult_kind("karma-r"), "spam")
        self.assertEqual(tf.ult_kind("rell-r"), "ult")
        self.assertEqual(tf.ult_reach("twisted-fate-r"), "travel")
        self.assertEqual(tf.ult_reach("ashe-r"), "long_range")
        self.assertEqual(tf.ult_reach("rell-r"), "normal")


class KillGroups(unittest.TestCase):
    def test_close_kills_group(self):
        groups = tf.group_kills([kill(100, 5000, 5000), kill(110, 5500, 5200), kill(124, 5200, 5100)])
        self.assertEqual([len(g) for g in groups], [3])

    def test_gap_splits(self):
        groups = tf.group_kills([kill(100, 5000, 5000), kill(116, 5000, 5000)])
        self.assertEqual([len(g) for g in groups], [1, 1])

    def test_distance_splits(self):
        groups = tf.group_kills([kill(100, 2000, 2000), kill(105, 9000, 9000)])
        self.assertEqual([len(g) for g in groups], [1, 1])


if __name__ == "__main__":
    unittest.main()
