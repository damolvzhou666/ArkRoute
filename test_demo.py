import unittest
from recovery_lab.demo import simulate


class DemoTests(unittest.TestCase):
    def test_recovery_sequence(self):
        rows = list(simulate())
        self.assertEqual([len(r["candidates"]) for r in rows], [0, 0, 0, 1, 1, 2])
        self.assertEqual(rows[-1]["remaining_dp"], 17)
