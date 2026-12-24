#!/usr/bin/env python3
"""clv: no-vig odds, closing line value, and your model against the close.

One file, Python 3.9+, standard library only. Works offline. The optional
`fetch` command fills closing moneylines from ParlayAPI with your own key.

    python clv.py novig -110 -110
    python clv.py bet --price +120 --close +105 -125
    python clv.py file example_bets.csv
    python clv.py score example_forecasts.csv
    python clv.py fetch bets.csv --book draftkings -o filled.csv
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import unicodedata
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

__version__ = "0.1.0"
METHODS = ("multiplicative", "power", "shin")
API = "https://parlay-api.com"


# ---------------------------------------------------------------- maths

def to_decimal(price, odds="auto"):
    """Decimal odds from an American or decimal price.

    A leading + or - always means American. Otherwise auto reads anything of
    size 100 or more as American, the rest as decimal. Use odds="decimal" for
    decimal longshots of 100.0 and up.
    """
    text = str(price).strip().replace("\u2212", "-")
    try:
        value = float(text)
    except ValueError:
        raise ValueError("not a price: %r" % price) from None
    if not math.isfinite(value):
        raise ValueError("not a price: %r" % price)
    signed = text.startswith(("+", "-"))
    american = signed or odds == "american" or (odds == "auto" and abs(value) >= 100)
    if american:
        if abs(value) < 100:
            raise ValueError("American prices are +100 or more, or -100 or less: %r" % price)
        return 1 + (value / 100 if value > 0 else 100 / -value)
    if value <= 1:
        raise ValueError("decimal prices are above 1: %r" % price)
    return value


def _bisect(f, low, high):
    """Root of a falling function f between low and high."""
    for _ in range(200):
        mid = (low + high) / 2
        if f(mid) > 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def no_vig(decimals, method="multiplicative"):
    """Fair probabilities for every outcome of one market.

    decimals must list all outcomes (two, or three with a draw).
    """
    if len(decimals) < 2:
        raise ValueError("give the price of every outcome, at least two")
    q = [1 / d for d in decimals]
    total = sum(q)
    if method == "multiplicative":
        return [x / total for x in q]
    if method == "power":
        k = _bisect(lambda k: sum(x ** k for x in q) - 1, 1e-6, 1000.0)
        p = [x ** k for x in q]
    elif method == "shin":
        if total <= 1:          # no margin to explain
            return [x / total for x in q]

        def probs(z):
            return [(math.sqrt(z * z + 4 * (1 - z) * x * x / total) - z) / (2 * (1 - z))
                    for x in q]

        p = probs(_bisect(lambda z: sum(probs(z)) - 1, 0.0, 0.999999))
    else:
        raise ValueError("unknown method: %s" % method)
    scale = sum(p)
    return [x / scale for x in p]


def hold(decimals):
    """Book margin: sum of implied probabilities minus one."""
    return sum(1 / d for d in decimals) - 1


def clv(bet, closing, method="multiplicative"):
    """Compare one bet with the close.

    bet: decimal price taken. closing: decimal closing prices, your side first,
    then every other outcome. With only your side, the no-vig figure is None.
    """
    result = {"price_clv": bet / closing[0] - 1, "fair_prob": None, "novig_clv": None}
    if len(closing) > 1:
        fair = no_vig(closing, method)[0]
        result["fair_prob"] = fair
        result["novig_clv"] = bet * fair - 1
    return result


def summarize(values):
    """Mean, share above zero and a rough 95% interval (None under two values)."""
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": None, "positive_share": None, "interval": None}
    mean = sum(values) / n
    interval = None
    if n > 1:
        sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
        half = 1.96 * sd / math.sqrt(n)
        interval = (mean - half, mean + half)
    return {"n": n, "mean": mean,
            "positive_share": sum(v > 0 for v in values) / n, "interval": interval}


# ---------------------------------------------------------------- CSV

def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [{(k or "").strip().lower(): (v or "").strip()
                 for k, v in row.items() if isinstance(v, (str, type(None)))}
                for row in csv.DictReader(f)]
    if not rows:
        raise ValueError("no rows in %s" % path)
    return rows


def to_stake(text):
    """Stake as a number of zero or more; 1 when the cell is empty."""
    value = float(text or 1)
    if not math.isfinite(value) or value < 0:
        raise ValueError("stake must be zero or more: %r" % text)
    return value


def grade_rows(rows, method="multiplicative", odds="auto"):
    """Returns (graded, skipped). Columns: price, close; optional close_other,
    close_draw, label, team, stake."""
    graded, skipped = [], []
    for number, row in enumerate(rows, start=2):
        label = row.get("label") or row.get("team") or "line %d" % number
        if not row.get("price") or not row.get("close"):
            skipped.append((label, "no price or closing price"))
            continue
        try:
            closing = [to_decimal(row[k], odds)
                       for k in ("close", "close_other", "close_draw") if row.get(k)]
            if row.get("close_draw") and not row.get("close_other"):
                raise ValueError("close_draw needs close_other")
            result = clv(to_decimal(row["price"], odds), closing, method)
            result["stake"] = to_stake(row.get("stake"))
        except ValueError as error:
            skipped.append((label, str(error)))
            continue
        result["label"] = label
        graded.append(result)
    return graded, skipped


def pct(x):
    return "n/a" if x is None else "%+.2f%%" % (100 * x)


def report(graded, skipped, method):
    lines = ["%-28s %10s %10s" % ("bet", "vs price", "no-vig")]
    for g in graded:
        lines.append("%-28s %10s %10s" % (g["label"][:28], pct(g["price_clv"]), pct(g["novig_clv"])))
    for label, why in skipped:
        lines.append("skipped %s: %s" % (label[:28], why))
    fair = [g for g in graded if g["novig_clv"] is not None]
    for title, values in (("vs closing price", [g["price_clv"] for g in graded]),
                          ("no-vig (%s)" % method, [g["novig_clv"] for g in fair])):
        s = summarize(values)
        if not s["n"]:
            continue
        lines.append("")
        lines.append("%s: %d bets, average %s, %.0f%% above zero"
                     % (title, s["n"], pct(s["mean"]), 100 * s["positive_share"]))
        if s["interval"]:
            lines.append("  rough 95%% range of the average: %s to %s" % tuple(map(pct, s["interval"])))
    staked = sum(g["stake"] for g in fair)
    if staked > 0:
        lines.append("stake-weighted no-vig: %s"
                     % pct(sum(g["novig_clv"] * g["stake"] for g in fair) / staked))
    if len(graded) < 100:
        lines.append("Small sample: under 100 bets the average says very little.")
    lines.append("Closing line value measures the price you got. It is not profit.")
    return "\n".join(lines)


# ---------------------------------------------------------------- forecasts

RESULTS = {"1": 1, "win": 1, "won": 1, "0": 0, "loss": 0, "lost": 0}


def score_rows(rows, method="multiplicative", odds="auto"):
    """Score forecasts and the no-vig close on the same games.

    Columns: prob (your probability, between 0 and 1, that the side priced in
    close wins), close, close_other, result (1/0 or win/loss); optional
    close_draw and label. Returns (scored, skipped).
    """
    scored, skipped = [], []
    for number, row in enumerate(rows, start=2):
        label = row.get("label") or "line %d" % number
        try:
            if not row.get("close") or not row.get("close_other"):
                raise ValueError("needs both closing prices")
            y = RESULTS.get(str(row.get("result", "")).lower())
            if y is None:
                raise ValueError("result must be 1, 0, win or loss")
            try:
                prob = float(row.get("prob") or "")
            except ValueError:
                prob = math.nan
            if not 0 < prob < 1:
                raise ValueError("prob must be above 0 and below 1")
            closing = [to_decimal(row[k], odds)
                       for k in ("close", "close_other", "close_draw") if row.get(k)]
            fair = no_vig(closing, method)[0]
        except ValueError as error:
            skipped.append((label, str(error)))
            continue
        scored.append({"label": label, "prob": prob, "fair": fair, "result": y})
    return scored, skipped


def brier(p, y):
    return (p - y) ** 2


def log_loss(p, y):
    return -math.log(p if y else 1 - p)


def score_report(scored, skipped, method):
    lines = ["skipped %s: %s" % (label[:28], why) for label, why in skipped]
    n = len(scored)
    if not n:
        return "\n".join(lines + ["no games to score"])
    lines.append("games: %d" % n)
    lines.append("%-30s %8s %9s" % ("lower is better", "Brier", "log loss"))
    for title, column in (("your model", "prob"), ("no-vig close (%s)" % method, "fair")):
        lines.append("%-30s %8.4f %9.4f"
                     % (title,
                        sum(brier(g[column], g["result"]) for g in scored) / n,
                        sum(log_loss(g[column], g["result"]) for g in scored) / n))
    gap = summarize([brier(g["prob"], g["result"]) - brier(g["fair"], g["result"])
                     for g in scored])
    if gap["interval"]:
        lines.append("Brier, model minus close: %+.4f (rough 95%% range %+.4f to %+.4f)"
                     % ((gap["mean"],) + gap["interval"]))
    if n < 200:
        lines.append("Warning: under 200 games. This cannot tell your model from the close.")
    lines.append("A better score is not a profit: the prices you can bet include a margin.")
    return "\n".join(lines)


# ---------------------------------------------------------------- optional fetch

def fetch_closing(sport, date, key):
    """One ParlayAPI closing-odds call (costs credits). Returns a list of rows."""
    query = urlencode({"dateFrom": date, "dateTo": date, "markets": "h2h", "limit": 5000})
    url = "%s/v1/historical/sports/%s/closing-odds?%s" % (API, quote(sport, safe=""), query)
    request = Request(url, headers={"X-API-Key": key, "User-Agent": "clv/" + __version__})
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
        truncated = response.headers.get("x-archive-truncated", "false")
    if truncated != "false":
        # Rows are missing, so a game or a second price could be among them.
        raise ValueError("the archive cut off the rows for %s on %s; fill these by hand"
                         % (sport, date))
    if not isinstance(data, list):
        raise ValueError("unexpected answer from the API")
    return data


def match_close(row, archive, book):
    """Fill values for one bet, or a string saying why it cannot be filled."""
    team = row["team"].casefold()
    games = {}
    for game in archive:
        if game.get("bookmaker") == book and game.get("game_date") == row["date"]:
            key = game.get("canonical_event_id") or (game.get("commence_time"),
                                                     game.get("home_team"))
            games.setdefault(key, []).append(game)
    found = []
    for rows in games.values():
        # One game can have several rows that spell a team differently, so
        # first find the team by any spelling, then read every row of the game.
        mine_is = set()
        for game in rows:
            for side in ("home", "away"):
                names = (game.get(side + "_team"), game.get(side + "_team_raw"))
                if team in [n.casefold() for n in names if n]:
                    mine_is.add((game.get(side + "_team") or "").casefold())
        prices = set()
        for game in rows:
            for side, other in (("home", "away"), ("away", "home")):
                if (game.get(side + "_team") or "").casefold() in mine_is:
                    mine, theirs = game.get(side + "_odds"), game.get(other + "_odds")
                    if mine is not None and theirs is not None:
                        prices.add((mine, theirs, game.get("draw_odds")))
        if prices:
            found.append(prices)
    if not found:
        return why_not_found(row, archive, book)
    if len(found) > 1:
        return "more than one game matches; fill this one by hand"
    if len(found[0]) > 1:
        return "the archive holds different %s closing prices for this game; fill by hand" % book
    mine, theirs, draw = found[0].pop()
    return {"close": "%+d" % mine, "close_other": "%+d" % theirs,
            "close_draw": "" if draw is None else "%+d" % draw}


def why_not_found(row, archive, book):
    """Say which part of a row matched nothing. Suggests names, never picks one."""
    day = [g for g in archive if g.get("game_date") == row["date"]]
    if not day:
        return ("the archive sent no %s closing moneylines for %s: check the sport key "
                "and the UTC date (a US evening game is usually the next day). A game "
                "not started yet and a sport out of season have none"
                % (row.get("sport"), row["date"]))
    games = [g for g in day if g.get("bookmaker") == book]
    if not games:
        books = sorted({g["bookmaker"] for g in day
                        if g.get("bookmaker") and not g["bookmaker"].endswith("_open")})
        return ("no %s closing moneyline on this UTC date; books with one: %s"
                % (book, ", ".join(books) or "none"))
    why = "no %s closing moneyline for this team on this UTC date" % book
    names = sorted({g.get(side + "_team") or "" for g in games for side in ("home", "away")} - {""})
    # A wrong suggestion would fill another team's close, and similar names are often
    # two teams (Eastern and Western Michigan). So only the same name written another
    # way is suggested. Otherwise list the names and let the reader choose.
    same = [n for n in names if plain(n) == plain(row["team"])]
    if same and row["team"].casefold() not in [n.casefold() for n in same]:
        why += "; did you mean %s?" % " or ".join(same)
    else:
        why += "; teams with one: %s" % ", ".join(names)
    if row.get("sport") == "basketball_ncaab":
        why += " (college teams go by the school name only: Arkansas, not Arkansas Razorbacks)"
    return why


def plain(name):
    """A name without accents, punctuation and case."""
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def fill_rows(rows, key, default_book, fetch=fetch_closing):
    cache, problems = {}, []
    stopped, filled = None, 0
    for row in rows:
        if row.get("close"):
            continue
        label = row.get("label") or row.get("team") or "?"
        book = (row.get("book") or default_book or "").casefold()
        if not (row.get("sport") and row.get("date") and row.get("team") and book):
            problems.append((label, "needs sport, date, team and a book"))
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]):
            problems.append((label, "date must be a real date written YYYY-MM-DD, "
                                    "like 2026-12-23, not %r" % row["date"]))
            continue
        ids = (row["sport"], row["date"])
        if ids not in cache:
            try:
                cache[ids] = stopped or fetch(row["sport"], row["date"], key)
            except ValueError as error:     # keep the other dates, do not pay twice
                cache[ids] = str(error)
            except HTTPError as error:
                cache[ids] = api_error(error)
                # A date the plan cannot read says nothing about the other dates.
                # A bad key, no credits or too many calls would refuse them all.
                # A server error (500 and up) may pass, so go on to the next date.
                if 400 < error.code < 500 and "HISTORICAL_LIMIT" not in cache[ids]:
                    stopped = cache[ids]
            except (URLError, OSError, HTTPException) as error:    # no connection: save what is filled
                cache[ids] = stopped = "no answer from the API: %s" % error
        archive = cache[ids]
        values = archive if isinstance(archive, str) else match_close(row, archive, book)
        if isinstance(values, str):
            problems.append((label, values))
        else:
            row.update(values)
            filled += 1
    if stopped and not filled:
        raise ValueError(stopped)
    return rows, problems


# ---------------------------------------------------------------- command line

def build_parser():
    parser = argparse.ArgumentParser(prog="clv", description="No-vig odds and closing line value.")
    parser.add_argument("--version", action="version", version=__version__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--method", choices=METHODS, default="multiplicative")
    common.add_argument("--odds", choices=("auto", "american", "decimal"), default="auto")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("novig", parents=[common], help="fair probabilities of one market")
    p.add_argument("prices", nargs="+", help="price of every outcome")

    p = sub.add_parser("bet", parents=[common], help="closing line value of one bet")
    p.add_argument("--price", required=True, help="price you took")
    p.add_argument("--close", required=True, nargs="+",
                   help="closing prices: your side first, then the others")

    p = sub.add_parser("file", parents=[common], help="grade a CSV of bets")
    p.add_argument("csv")

    p = sub.add_parser("score", parents=[common],
                       help="your probabilities against the no-vig close")
    p.add_argument("csv", help="columns: prob,close,close_other,result[,close_draw,label]")

    p = sub.add_parser("fetch", help="fill missing closing moneylines from ParlayAPI")
    p.add_argument("csv", help="columns: sport,date,team,price[,book,stake,label]")
    p.add_argument("--book", help="book to use when a row names none")
    p.add_argument("-o", "--output", required=True)
    return parser


def run(args):
    if args.command == "novig":
        decimals = [to_decimal(x, args.odds) for x in args.prices]
        fair = no_vig(decimals, args.method)
        print("hold %.2f%%" % (100 * hold(decimals)))
        for price, p in zip(args.prices, fair):
            print("%8s  fair %.2f%%  fair decimal %.3f" % (price, 100 * p, 1 / p))
    elif args.command == "bet":
        result = clv(to_decimal(args.price, args.odds),
                     [to_decimal(x, args.odds) for x in args.close], args.method)
        print("vs closing price: %s" % pct(result["price_clv"]))
        if result["novig_clv"] is None:
            print("no-vig: give the other side's closing price too")
        else:
            print("no-vig (%s): %s, fair probability %.2f%%"
                  % (args.method, pct(result["novig_clv"]), 100 * result["fair_prob"]))
    elif args.command == "file":
        print(report(*grade_rows(read_rows(args.csv), args.method, args.odds), args.method))
    elif args.command == "score":
        print(score_report(*score_rows(read_rows(args.csv), args.method, args.odds), args.method))
    else:
        key = os.environ.get("PARLAY_API_KEY") or os.environ.get("PARLAYAPI_KEY")
        if not key:
            raise ValueError("set PARLAY_API_KEY (free at https://parlay-api.com/signup)")
        rows, problems = fill_rows(read_rows(args.csv), key, args.book)
        columns = list(dict.fromkeys([c for row in rows for c in row]))
        with open(args.output, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        for label, why in problems:
            print("not filled, %s: %s" % (label, why))
        print("wrote %s" % args.output)


def api_error(error):
    """One line for a refused call, in the API's own words when it sends them."""
    try:
        detail = json.loads(error.read())["detail"]
        return "the API answered %d %s: %s" % (error.code, detail["error"], detail["message"])
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        return ("the API answered %d. 401: check the key. 403: out of credits, or the date "
                "is older than your plan reads. 429: too fast." % error.code)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        run(args)
    except HTTPError as error:
        print("clv: %s" % api_error(error), file=sys.stderr)
        return 1
    except (URLError, OSError, HTTPException, ValueError) as error:
        print("clv: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
