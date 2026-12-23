# closing-line-value

No-vig probabilities and closing line value (CLV) from the command line. One Python file, standard library only, works offline with any sportsbook or exchange prices you have.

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
```

The CSV needs `price` and `close`. Optional: `close_other` (the other side), `close_draw`, `label`, `stake`. See [example_bets.csv](example_bets.csv), which is fictional. Spreads and totals work the same way if the closing line is the same number you bet; if the line moved, price CLV is not comparable.

Prices of size 100 or more are read as American, the rest as decimal. Pass `--odds decimal` if you have decimal prices of 100 or more.

## The maths

- Decimal price `d`, implied probability `q = 1/d`, hold `= sum(q) - 1`.
- `vs closing price = d_bet / d_close - 1`.
- `no-vig = d_bet * p_fair - 1`, where `p_fair` is your side's closing probability with the margin removed.
- `--method multiplicative` (default): `p = q / sum(q)`. `power`: `p = q^k` with `k` chosen so the total is 1. `shin`: Shin's insider-trading model; with two outcomes it equals `q - hold/2`.

Worked example: you take +120 (2.20). It closes +105 / -125, so `q` is 20/41 and 5/9, `p_fair` is 36/77, and 2.20 * 36/77 - 1 = 1/35 = +2.86%.

The methods disagree most on long shots. Pick one and keep it.

## Optional: fill closing moneylines from ParlayAPI

The tool does not need it. If you want closing prices filled in for you, use your own key ([free](https://parlay-api.com/signup): 1,000 credits a month, no card):

```bash
export PARLAYAPI_KEY=your_key
python3 clv.py fetch bets.csv --book draftkings -o filled.csv
python3 clv.py file filled.csv
```

`bets.csv` columns: `sport` (for example `basketball_nba`), `date`, `team`, `price`, and optionally `book`, `stake`, `label`. `date` is the **UTC** date the game starts, so a US evening game is usually the next day. Moneylines only.

Know the limits first:

- One call per sport and date in the file, at the closing-odds cost listed at https://parlay-api.com/v1/meta/credit-costs.
- A plan only reads so far back: Free 48 hours, Starter 7 days, Pro 30 days, Business 90 days, Enterprise 1 year, Scale 10 years. On the free plan, run it within two days of the game.
- Closing game lines per book begin in May 2026, with gaps. Coverage differs by book and sport.
- A row it cannot match is left empty and listed, never guessed.

The maintainer of this tool runs ParlayAPI.

## What CLV is not

Beating the close measures the price you got compared with the last one. It is not profit and it promises nothing about future results. Under about 100 bets the average is mostly noise. Betting is for adults where it is legal (21+ in most US states). Help: 1-800-GAMBLER.

## Tests

```bash
python3 -m unittest
```

MIT licence.
