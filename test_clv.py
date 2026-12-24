import contextlib
import http.client
import io
import os
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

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


    def test_two_different_closes_are_not_guessed(self):
        # The second row spells the other team differently, as the archive does.
        second = dict(ARCHIVE[0], home_odds=130, away_odds=-150, away_team_raw="B. State")
        for team in ("Alpha", "Beta", "B. State"):
            rows, problems = clv.fill_rows(self.rows(team=team), "k", "draftkings",
                                           lambda *a: ARCHIVE + [second])
            self.assertNotIn("close", rows[0])
            self.assertIn("different draftkings closing prices", problems[0][1])
        # The same price twice is not a conflict.
        same = dict(ARCHIVE[0], away_team_raw="B. State")
        rows, problems = clv.fill_rows(self.rows(team="B. State"), "k", "draftkings",
                                       lambda *a: ARCHIVE + [same])
        self.assertEqual((problems, rows[0]["close"]), ([], "-125"))


class Friction(unittest.TestCase):
    def fill(self, rows, archive, book="draftkings"):
        return clv.fill_rows(rows, "k", book, lambda *a: archive)[1]

    def row(self, **extra):
        row = {"sport": "x", "date": "2026-12-21", "team": "Alpha", "price": "+120"}
        row.update(extra)
        return row

    def test_says_which_part_matched_nothing(self):
        self.assertIn("sent no x closing moneylines", self.fill([self.row()], [])[0][1])
        self.assertIn("books with one: ", self.fill([self.row()], ARCHIVE, "nobook")[0][1])
        game = dict(ARCHIVE[0], home_team="Boston Celtics", home_team_raw="Boston Celtics")
        rows = [self.row(team="Celtics")]
        why = self.fill(rows, [game])[0][1]
        self.assertIn("teams with one: Beta, Boston Celtics", why)
        self.assertNotIn("close", rows[0])

    def playing(self, *names):
        return [dict(ARCHIVE[0], canonical_event_id=name, home_team=name, home_team_raw=name,
                     away_team="Zulu", away_team_raw="Zulu") for name in names]

    def test_another_team_is_never_suggested(self):
        pairs = [("Los Angeles Lakers", "Los Angeles Clippers"),
                 ("New York Rangers", "New York Islanders"),
                 ("Manchester United", "Manchester City"),
                 ("Boston Celtics", "Boston Bruins"), ("Kansas", "Arkansas Razorbacks"),
                 ("Eastern Michigan", "Western Michigan"),
                 ("Northern Illinois", "Southern Illinois"),
                 ("Western Washington", "Eastern Washington"),
                 ("Washington", "Washington State"), ("Oregon", "Oregon State"),
                 ("Michigan", "Central Michigan"), ("Tennessee", "Tennessee Tech"),
                 ("Milan", "Inter Milan"), ("City", "Manchester City"),
                 ("Sox", "Chicago White Sox"), ("Miami", "Miami (OH)")]
        for asked, playing in pairs:
            why = self.fill([self.row(team=asked)], self.playing(playing))[0][1]
            self.assertNotIn("did you mean", why, asked)
            self.assertIn(playing, why, asked)      # listed with the others, not picked

    def test_the_same_name_written_differently_is_suggested(self):
        for asked, playing in [("Montreal Canadiens", "Montr\u00e9al Canadiens"),
                               ("St Louis Blues", "St. Louis Blues"),
                               ("Miami OH", "Miami (OH)")]:
            rows = [self.row(team=asked)]
            why = self.fill(rows, self.playing(playing))[0][1]
            self.assertIn("did you mean %s?" % playing, why, asked)
            self.assertNotIn("close", rows[0])

    def test_college_basketball_message_says_school_names(self):
        rows = [self.row(sport="basketball_ncaab", team="Arkansas Razorbacks")]
        self.assertIn("school name only", self.fill(rows, self.playing("Arkansas"))[0][1])
        rows = [self.row(team="Arkansas Razorbacks")]
        self.assertNotIn("school name only", self.fill(rows, self.playing("Arkansas"))[0][1])

    def test_body_cut_off_keeps_rows(self):
        def cut(sport, date, key):
            if date == "2026-12-21":
                return ARCHIVE
            raise http.client.IncompleteRead(b"[")

        rows = [self.row(), self.row(date="2026-12-22")]
        rows, problems = clv.fill_rows(rows, "k", "draftkings", cut)
        self.assertEqual((rows[0]["close"], len(problems)), ("+105", 1))

    def test_book_in_capitals_is_matched(self):
        rows = [self.row()]
        self.assertEqual(self.fill(rows, ARCHIVE, "DraftKings"), [])
        self.assertEqual(rows[0]["close"], "+105")

    def test_server_error_goes_on_and_lost_connection_keeps_rows(self):
        calls = []
        rows = [self.row(date="2026-12-22"), self.row()]
        rows, problems = clv.fill_rows(rows, "k", "draftkings",
                                       self.refusing(503, "DOWN", calls))
        self.assertEqual((rows[1]["close"], len(problems), len(calls)), ("+105", 1, 2))

        def cut(sport, date, key):
            calls.append(date)
            if date == "2026-12-21":
                return ARCHIVE
            raise URLError("timed out")

        del calls[:]
        rows = [self.row(), self.row(date="2026-12-22"), self.row(date="2026-12-23")]
        rows, problems = clv.fill_rows(rows, "k", "draftkings", cut)
        self.assertEqual((rows[0]["close"], len(problems), len(calls)), ("+105", 2, 2))

    def test_date_format_is_checked_before_a_call(self):
        calls = []
        _, problems = clv.fill_rows([self.row(date="12/21/2026")], "k", "draftkings",
                                    lambda *a: calls.append(a))
        self.assertIn("YYYY-MM-DD", problems[0][1])
        self.assertEqual(calls, [])

    def refusing(self, code, error, calls):
        def fetch(sport, date, key):
            calls.append(date)
            if date == "2026-12-21":
                return ARCHIVE
            body = '{"detail": {"error": "%s", "message": "m"}}' % error
            raise HTTPError("u", code, "no", {}, io.BytesIO(body.encode()))
        return fetch

    def test_one_old_date_does_not_lose_the_others(self):
        calls = []
        rows = [self.row(date="2026-12-01"), self.row(), self.row(date="2026-12-02")]
        rows, problems = clv.fill_rows(rows, "k", "draftkings",
                                       self.refusing(403, "HISTORICAL_LIMIT", calls))
        self.assertEqual((rows[1]["close"], len(problems), len(calls)), ("+105", 2, 3))

    def test_no_credits_stops_calling_and_keeps_what_was_filled(self):
        calls = []
        rows = [self.row(), self.row(date="2026-12-22"), self.row(date="2026-12-23")]
        fetch = self.refusing(403, "OUT_OF_USAGE_CREDITS", calls)
        rows, problems = clv.fill_rows(rows, "k", "draftkings", fetch)
        self.assertEqual((rows[0]["close"], len(problems), len(calls)), ("+105", 2, 2))
        with self.assertRaisesRegex(ValueError, "OUT_OF_USAGE_CREDITS"):
            clv.fill_rows([self.row(date="2026-12-22")], "k", "draftkings", fetch)

    def test_bad_price_is_named(self):
        with self.assertRaisesRegex(ValueError, "not a price: 'abc'"):
            clv.to_decimal("abc")


class Response(io.BytesIO):
    def __init__(self, truncated):
        super().__init__(b"[]")
        self.headers = {"x-archive-truncated": truncated}


class Api(unittest.TestCase):
    def test_cut_off_answer_is_not_used(self):
        with mock.patch.object(clv, "urlopen", lambda *a, **k: Response("false")):
            self.assertEqual(clv.fetch_closing("x", "2026-12-21", "k"), [])
        calls = []

        def cut(*a, **k):
            calls.append(1)
            return Response("game_lines")

        rows = [{"sport": "x", "date": "2026-12-21", "team": t} for t in ("Alpha", "Beta")]
        with mock.patch.object(clv, "urlopen", cut):
            _, problems = clv.fill_rows(rows, "k", "draftkings")
        self.assertEqual((len(problems), len(calls)), (2, 1))
        self.assertIn("cut off", problems[0][1])

    def error_text(self, body):
        def refuse(args):
            raise HTTPError("u", 403, "Forbidden", {}, io.BytesIO(body))

        err = io.StringIO()
        with mock.patch.object(clv, "run", refuse), contextlib.redirect_stderr(err):
            self.assertEqual(clv.main(["novig", "-110", "-110"]), 1)
        return err.getvalue()

    def test_refusal_uses_the_api_words(self):
        text = self.error_text(b'{"detail": {"error": "OUT_OF_USAGE_CREDITS", '
                               b'"message": "No credits left."}}')
        self.assertIn("403 OUT_OF_USAGE_CREDITS: No credits left.", text)
        self.assertNotIn("older than", text)
        self.assertIn("403: out of credits, or the date", self.error_text(b"<html>"))


class Signs(unittest.TestCase):
    def test_a_sign_means_american_even_with_decimal(self):
        self.assertEqual(clv.to_decimal("-125", "decimal"), 1.8)
        self.assertEqual(clv.to_decimal("+105", "decimal"), 2.05)
        self.assertEqual(clv.to_decimal("105", "decimal"), 105)


class Stakes(unittest.TestCase):
    def test_bad_stakes_are_skipped(self):
        rows = [{"price": "-110", "close": "-110", "close_other": "-110", "stake": s}
                for s in ("nan", "-5", "inf", "0", "")]
        graded, skipped = clv.grade_rows(rows)
        self.assertEqual([g["stake"] for g in graded], [0.0, 1.0])
        self.assertEqual(len(skipped), 3)


class Score(unittest.TestCase):
    def game(self, **change):
        row = {"prob": "0.6", "close": "-110", "close_other": "-110", "result": "win"}
        row.update(change)
        return row

    def test_by_hand(self):
        scored, skipped = clv.score_rows([self.game(), self.game(result="0")])
        self.assertEqual(skipped, [])
        out = clv.score_report(scored, skipped, "multiplicative")
        # model: (0.16 + 0.36) / 2 = 0.26; close at 0.5 each: 0.25
        self.assertRegex(out, r"your model +0\.2600 +0\.7136")
        self.assertRegex(out, r"no-vig close \(multiplicative\) +0\.2500 +0\.6931")
        self.assertIn("games: 2", out)
        self.assertIn("under 200 games", out)

    def test_bad_rows_are_skipped(self):
        bad = [self.game(prob=p) for p in ("0", "1", "nan", "60", "", "x")]
        bad += [self.game(result="push"), self.game(close_other="")]
        scored, skipped = clv.score_rows(bad)
        self.assertEqual((len(scored), len(skipped)), (0, 8))
        self.assertIn("no games to score", clv.score_report(scored, skipped, "shin"))

    def test_no_warning_at_200(self):
        scored, skipped = clv.score_rows([self.game()] * 200)
        self.assertNotIn("under 200", clv.score_report(scored, skipped, "power"))

    def test_examples_run_offline(self):
        out = io.StringIO()
        here = os.path.dirname(os.path.abspath(__file__))
        with contextlib.redirect_stdout(out):
            self.assertEqual(clv.main(["score", os.path.join(here, "example_forecasts.csv")]), 0)
        self.assertIn("games: 8", out.getvalue())
        import llm_example
        scored, skipped = clv.score_rows(list(llm_example.rows()))
        self.assertEqual((len(scored), len(skipped)), (7, 1))


class Key(unittest.TestCase):
    def test_fetch_reads_both_names_current_first(self):
        used = []

        def fake(rows, key, book):
            used.append(key)
            return rows, []

        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "in.csv")
            with open(source, "w") as f:
                f.write("sport,date,team,price\nx,2026-12-21,Alpha,+120\n")
            args = ["fetch", source, "-o", os.path.join(folder, "out.csv")]
            both = {"PARLAY_API_KEY": "current", "PARLAYAPI_KEY": "legacy"}
            for env in (both, {"PARLAYAPI_KEY": "legacy"}):
                with mock.patch.object(clv, "fill_rows", fake), \
                        mock.patch.dict(os.environ, env, clear=True), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(clv.main(args), 0)
        self.assertEqual(used, ["current", "legacy"])


if __name__ == "__main__":
    unittest.main()
