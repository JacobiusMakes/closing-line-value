import contextlib
import io
import os
import tempfile
import unittest

import clv


class Maths(unittest.TestCase):
    def test_to_decimal(self):
        self.assertEqual(clv.to_decimal("+150"), 2.5)
        self.assertEqual(clv.to_decimal(-200), 1.5)
        self.assertEqual(clv.to_decimal("1.91"), 1.91)
        self.assertEqual(clv.to_decimal(101, "decimal"), 101)
        for bad in ("0.9", "1", "nan", "-1.5"):
            with self.assertRaises(ValueError):
                clv.to_decimal(bad)

    def test_standard_juice(self):
        d = [clv.to_decimal(-110)] * 2
        self.assertAlmostEqual(clv.hold(d), 1 / 21)          # 4.7619%
        for method in clv.METHODS:
            for p in clv.no_vig(d, method):
                self.assertAlmostEqual(p, 0.5, places=9)

    def test_uneven_market_by_hand(self):
        d = [clv.to_decimal(150), clv.to_decimal(-180)]      # 0.4 and 9/14
        p = clv.no_vig(d)
        self.assertAlmostEqual(p[0], 28 / 73)                # 0.4 / (73/70)
        # With two outcomes Shin equals the additive method: q - (S - 1) / 2
        self.assertAlmostEqual(clv.no_vig(d, "shin")[0], 0.4 - 3 / 140, places=9)
        k = clv.no_vig(d, "power")
        self.assertAlmostEqual(sum(k), 1)
        self.assertLess(k[0], p[0])                          # longshot gets less

    def test_three_way(self):
        d = [2.0, 3.5, 3.8]
        for method in clv.METHODS:
            p = clv.no_vig(d, method)
            self.assertAlmostEqual(sum(p), 1)
            self.assertTrue(p[0] > p[1] > p[2])

    def test_clv_by_hand(self):
        r = clv.clv(2.2, [clv.to_decimal(105), clv.to_decimal(-125)])
        self.assertAlmostEqual(r["price_clv"], 2.2 / 2.05 - 1)   # +7.32%
        self.assertAlmostEqual(r["fair_prob"], 36 / 77)
        self.assertAlmostEqual(r["novig_clv"], 1 / 35)           # +2.86%
        self.assertIsNone(clv.clv(2.2, [2.05])["novig_clv"])

    def test_summary(self):
        s = clv.summarize([0.02, -0.02, 0.06])
        self.assertAlmostEqual(s["mean"], 0.02)
        self.assertAlmostEqual(s["interval"][1], 0.02 + 1.96 * 0.04 / 3 ** 0.5)
        self.assertIsNone(clv.summarize([0.1])["interval"])


class Files(unittest.TestCase):
    def test_example_file(self):
        here = os.path.dirname(os.path.abspath(__file__))
        graded, skipped = clv.grade_rows(clv.read_rows(os.path.join(here, "example_bets.csv")))
        self.assertEqual((len(graded), len(skipped)), (4, 1))
        self.assertAlmostEqual(graded[0]["novig_clv"], 1 / 35)

    def test_bad_row_is_skipped_not_fatal(self):
        graded, skipped = clv.grade_rows([{"price": "abc", "close": "-110"},
                                          {"price": "-110", "close": "-110", "close_draw": "+200"}])
        self.assertEqual((len(graded), len(skipped)), (0, 2))

    def test_command_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(clv.main(["bet", "--price", "+120", "--close", "+105", "-125"]), 0)
        self.assertIn("+2.86%", out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(clv.main(["novig", "-110"]), 1)


ARCHIVE = [
    {"bookmaker": "draftkings", "game_date": "2026-12-21", "canonical_event_id": "a",
     "home_team": "Alpha", "away_team": "Beta", "home_team_raw": "Alpha City",
     "home_odds": 105, "away_odds": -125, "draw_odds": None},
    {"bookmaker": "draftkings_open", "game_date": "2026-12-21", "canonical_event_id": "a",
     "home_team": "Alpha", "away_team": "Beta", "home_odds": 140, "away_odds": -160},
]


class Fill(unittest.TestCase):
    def rows(self, **extra):
        row = {"sport": "x", "date": "2026-12-21", "team": "alpha city", "price": "+120"}
        row.update(extra)
        return [row]

    def test_fills_close_not_open_and_calls_once(self):
        calls = []

        def fake(sport, date, key):
            calls.append((sport, date))
            return ARCHIVE

        rows, problems = clv.fill_rows(self.rows() + self.rows(team="Beta"), "k", "draftkings", fake)
        self.assertEqual(problems, [])
        self.assertEqual(rows[0]["close"], "+105")
        self.assertEqual(rows[0]["close_other"], "-125")
        self.assertEqual(rows[1]["close"], "-125")
        self.assertEqual(calls, [("x", "2026-12-21")])

    def test_reports_what_it_cannot_fill(self):
        _, problems = clv.fill_rows(self.rows(team="Gamma"), "k", "draftkings", lambda *a: ARCHIVE)
        self.assertEqual(len(problems), 1)
        two = ARCHIVE + [dict(ARCHIVE[0], canonical_event_id="b")]
        _, problems = clv.fill_rows(self.rows(), "k", "draftkings", lambda *a: two)
        self.assertIn("more than one", problems[0][1])


if __name__ == "__main__":
    unittest.main()
