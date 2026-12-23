#!/usr/bin/env python3
"""Score a language model's forecasts against the close. Offline, fictional data."""
import re

import clv

# (game, home close, away close, home won, what the model replied)
REPLIES = [
    ("Fictional Owls", "-135", "+115", 1, "Home win probability: 0.66"),
    ("Fictional Foxes", "+145", "-170", 0, "Home win probability: 0.30"),
    ("Fictional Herons", "-110", "-110", 0, "Home win probability: 0.64"),
    ("Fictional Badgers", "-190", "+160", 1, "Home win probability: 0.75"),
    ("Fictional Otters", "+175", "-210", 1, "Home win probability: 0.28"),
    ("Fictional Ravens", "+100", "-120", 0, "I cannot say."),
    ("Fictional Lynx", "+120", "-140", 0, "Home win probability: 0.57"),
    ("Fictional Moose", "-150", "+130", 1, "Home win probability: 0.52"),
]


def rows():
    for game, home, away, won, reply in REPLIES:
        found = re.search(r"probability:\s*(0?\.\d+)", reply)
        # An unreadable reply stays in the list, so the report names it as skipped.
        yield {"label": game, "prob": found.group(1) if found else "",
               "close": home, "close_other": away, "result": str(won)}


if __name__ == "__main__":
    print(clv.score_report(*clv.score_rows(list(rows())), "multiplicative"))
