# Is your model better than the closing line?

`closing-line-value` answers that from a CSV, and also does no-vig probabilities and closing line value (CLV). One Python file, standard library only, works offline with any sportsbook or exchange prices you have.

For closing moneylines to feed it, [ParlayAPI](https://parlay-api.com/?utm_source=github&utm_medium=repository&utm_campaign=clv) (I run it) has a free tier for personal evaluation and non-commercial research, with closing prices from the last 48 hours.

```bash
git clone https://github.com/JacobiusMakes/closing-line-value && cd closing-line-value
python3 clv.py score example_forecasts.csv
```

```
games: 8
lower is better                   Brier  log loss
your model                       0.2310    0.6538
no-vig close (multiplicative)    0.2377    0.6691
Brier, model minus close: -0.0067 (rough 95% range -0.0304 to +0.0170)
Warning: under 200 games. This cannot tell your model from the close.
A better score is not a profit: the prices you can bet include a margin.
```

Those games and probabilities are fictional. They show the output, not a result.

## Score your forecasts

The CSV needs `prob` (your probability that the side priced in `close` wins), `close`, `close_other` (both closing prices) and `result` (1/0 or win/loss). Optional: `close_draw`, `label`. In a three-way market `result` is 0 if your side did not win, including a draw. Leave pushes and voided games out.

Both columns are scored on exactly the same games. Brier is the mean of `(p - result)^2`; log loss is the mean of `-ln(p given to what happened)`. Lower is better for both. Under 200 games the tool warns you, and more than 200 does not by itself make a gap real: read the range.

Write your forecast down before the game starts, and do not show the closing price to the model.

### Scoring a language model

[llm_example.py](llm_example.py) is about 30 lines: it reads a model's replies, turns them into rows and scores them against the close. Its replies are fictional and it calls no model and no network. Replace `REPLIES` with what your model said.

```bash
python3 llm_example.py
```

## Closing line value

One bet, without cloning:

```bash
curl -O https://raw.githubusercontent.com/JacobiusMakes/closing-line-value/main/clv.py
python3 clv.py bet --price +120 --close +105 -125
```

```
vs closing price: +7.32%
no-vig (multiplicative): +2.86%, fair probability 46.75%
```

## Commands

```bash
python3 clv.py novig -110 -110                  # fair probabilities and hold
python3 clv.py novig 2.0 3.5 3.8 --method shin  # three-way market, decimal prices
python3 clv.py bet --price 3.40 --close 3.10 2.30 3.30
python3 clv.py file my_bets.csv                 # grade a whole log
python3 clv.py score my_forecasts.csv           # your model against the close
```

For `file`, the CSV needs `price` and `close`. Optional: `close_other` (the other side), `close_draw`, `label`, `stake` (zero or more). See [example_bets.csv](example_bets.csv), which is fictional. Spreads and totals work the same way if the closing line is the same number you bet; if the line moved, price CLV is not comparable.

A price with a leading + or - is read as American. Without a sign, size 100 or more is American and the rest is decimal. Pass `--odds decimal` if you have decimal prices of 100 or more.

## The maths

- Decimal price `d`, implied probability `q = 1/d`, hold `= sum(q) - 1`.
- `vs closing price = d_bet / d_close - 1`.
- `no-vig = d_bet * p_fair - 1`, where `p_fair` is your side's closing probability with the margin removed.
- `--method multiplicative` (default): `p = q / sum(q)`. `power`: `p = q^k` with `k` chosen so the total is 1. `shin`: Shin's insider-trading model; with two outcomes it equals `q - hold/2`.

Worked example: you take +120 (2.20). It closes +105 / -125, so `q` is 20/41 and 5/9, `p_fair` is 36/77, and 2.20 * 36/77 - 1 = 1/35 = +2.86%.

The methods disagree most on long shots. Pick one and keep it.

## Optional: fill closing moneylines from ParlayAPI

The tool does not need it. If you want closing prices filled in for you, use your own key ([free](https://parlay-api.com/signup): 1,000 credits a month, no card):

Write your bets in `bets.csv`, with the date of a game from the last two days in place of `YYYY-MM-DD`:

```
sport,date,team,price
basketball_nba,YYYY-MM-DD,Boston Celtics,+120
```

```bash
export PARLAY_API_KEY=your_key
python3 clv.py fetch bets.csv --book draftkings -o filled.csv
python3 clv.py file filled.csv
```

`bets.csv` columns: `sport`, `date`, `team`, `price`, and optionally `book`, `stake`, `label`. `sport` is a key such as `basketball_nba`, `basketball_ncaab`, `americanfootball_nfl`, `icehockey_nhl` or `soccer_epl`. `date` is the **UTC** date the game starts, written YYYY-MM-DD, so a US evening game is usually the next day. `team` is the full name (`Boston Celtics`, not `Celtics`). College basketball is the other way round: the school name only (`Arkansas`, not `Arkansas Razorbacks`). Moneylines only.

Know the limits first:

- One call per sport and date in the file, at the closing-odds cost listed at https://parlay-api.com/v1/meta/credit-costs.
- A plan only reads so far back: Free 48 hours, Starter 7 days, Pro 30 days, Business 90 days, Enterprise 1 year, Scale 10 years. **The free plan reads only 48 hours back**, so run `fetch` within two days of the game.
- `fetch` fills `close`, `close_other` and `close_draw` for one team per row. You add `prob` and `result` yourself.
- The free plan is for personal evaluation and non-commercial research; see the [terms](https://parlay-api.com/terms).
- Closing game lines per book begin in May 2026, with gaps. Coverage differs by book and sport.
- A row it cannot match is left empty and listed with the reason, never guessed. For an unknown team name the reason lists the teams that do have a price that date; `did you mean` appears only for the same name written another way (accents or punctuation). That includes a game for which the archive holds two different closing prices from the book, and a date with too many rows for one call.
- A date older than your plan reads is listed and the other dates are still filled. When the credits run out or the key is refused, it stops calling and prints what the API said; rows already filled are saved. A lost connection stops it the same way. After a server error it lists that date and goes on to the next.

The maintainer of this tool runs ParlayAPI.

## What CLV is not

Beating the close measures the price you got compared with the last one. It is not profit and it promises nothing about future results. Under about 100 bets the average is mostly noise. Betting is for adults where it is legal (21+ in most US states). Help: 1-800-MY-RESET.

## Tests

```bash
python3 -m unittest
```

MIT licence.
