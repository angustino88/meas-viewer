"""How well tickets about the same problem are put together, without an AI. Run it in `backend`:

    PYTHONPATH=. python tests/ticket_groups_quality.py

Right: of all pairs that are together, how many are about the same problem. Found: of all pairs
about the same problem, how many are together. One half of the problems is only for looking, so
that nobody chooses the limit by it.
"""

import json
import random
from itertools import combinations
from pathlib import Path

from app.knowledge import ticket_groups

ROUNDS = 40  # each with other tickets and another order, because a few of them change a lot


def measure(problems, singles, limit):
    ticket_groups.ALIKE = limit
    right = made = there = 0
    for n in range(ROUNDS):
        rng = random.Random(n)
        some = rng.sample(problems, len(problems) * 3 // 4)
        all_ = [(i, x) for i, xs in enumerate(some) for x in xs]
        all_ += [(-i, x) for i, x in enumerate(singles, 1)]
        rng.shuffle(all_)
        of, tickets = {}, []
        for i, (problem, x) in enumerate(all_):
            title, text = x.split("|")
            of[i] = problem
            tickets.append(ticket_groups.Ticket(f"X-{i}", title, i, i, {}, f"Bug\n\n{text}"))
        for group in ticket_groups.together(tickets):
            pairs = [of[a.first] == of[b.first] for a, b in combinations(group, 2)]
            made, right = made + len(pairs), right + sum(pairs)
        there += sum(len(xs) * (len(xs) - 1) // 2 for xs in some)
    return right / max(made, 1), right / there


if __name__ == "__main__":
    found = json.loads(Path(__file__).with_suffix("").with_name("ticket_groups.json").read_text())
    now, problems, singles = ticket_groups.ALIKE, found["problems"], found["single"]
    halves = {"tune": (problems[::2], singles[::2]), "test": (problems[1::2], singles[1::2]),
              "all": (problems, singles)}  # fmt: skip
    for limit in sorted({0.1, 0.12, 0.14, 0.16, 0.18, 0.2, 0.25, 0.3, now}):
        told = [f"{name}: right {r:4.0%}, found {f:4.0%}" for name, x in halves.items()
                for r, f in [measure(*x, limit)]]  # fmt: skip
        print(f"{limit:.2f}{' *' if limit == now else '  '}", " | ".join(told))
