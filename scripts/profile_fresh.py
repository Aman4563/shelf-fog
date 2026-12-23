#!/usr/bin/env python3
"""Print the profile of the fresh-food sales that docs/data-profile.md explains.

Usage: uv run shelffog fetch fresh-lt && uv run shelffog fetch fresh-50k
       uv run python scripts/profile_fresh.py

Every figure covers days up to 15 January 2025. The later days are never read into it.
"""

import hashlib
import resource
import sys
from collections.abc import Collection
from datetime import date
from pathlib import Path

import numpy as np
import numpy.typing as npt

from shelffog.data import (
    CAP,
    LT_CHOICE_LAST,
    LT_LAST,
    LT_SCALE,
    OPEN,
    USUAL_DAYS,
    Basis,
    Daily,
    HourLines,
    choose_rows,
    load_lt,
    qualifying,
    read_hours,
)

# The days that FreshRetailNet-50K covers.
SHARED = (date(2024, 3, 28), date(2024, 6, 25))
# A day with fewer selling hours says too little to recognise it by.
SELLING_HOURS = 6
MIN_DAYS = 10
MIN_SHARE = 0.9

Key = tuple[int, int]


def _prints(lines: HourLines) -> tuple[npt.NDArray[np.uint64], npt.NDArray[np.int64]]:
    """A 64-bit fingerprint of each telling line: its date, its 24 sales and its 24 marks."""
    telling = np.flatnonzero((lines.hourly > 0).sum(axis=1) >= SELLING_HOURS)
    weights = np.random.default_rng(1).integers(1, 2**63, 49, dtype=np.uint64) | np.uint64(1)
    prints = lines.day[telling].astype(np.uint64) * weights[48]
    for hour in range(24):
        prints += lines.hourly[telling, hour].astype(np.uint64) * weights[hour]
        prints += lines.empty[telling, hour].astype(np.uint64) * weights[24 + hour]
    return prints, telling


def matched_rows(lines: HourLines, other: HourLines) -> tuple[set[Key], set[Key]]:
    """The rows of ``lines`` that ``other`` holds too, and the rows that could be compared.

    Codes may differ between two data sets, so a row is recognised by its values alone: at least
    90% of its telling days must be found, all of them in one and the same row of ``other``.
    """
    mine, telling = _prints(lines)
    theirs, their_lines = _prints(other)
    # A print that occurs twice in the other set can't point at one row.
    theirs, first, count = np.unique(theirs, return_index=True, return_counts=True)
    theirs, their_lines = theirs[count == 1], their_lines[first[count == 1]]
    at = np.minimum(np.searchsorted(theirs, mine), max(len(theirs) - 1, 0))
    found = theirs[at] == mine if len(theirs) else np.zeros(len(mine), dtype=np.bool_)

    days: dict[Key, int] = {}
    votes: dict[Key, dict[Key, int]] = {}
    for line, hit, place in zip(telling, found, at, strict=True):
        key = (int(lines.store[line]), int(lines.product[line]))
        days[key] = days.get(key, 0) + 1
        if hit:
            their_line = their_lines[place]
            partner = (int(other.store[their_line]), int(other.product[their_line]))
            mine_votes = votes.setdefault(key, {})
            mine_votes[partner] = mine_votes.get(partner, 0) + 1
    compared = {key for key, total in days.items() if total >= MIN_DAYS}
    same = {
        key for key in compared if max(votes.get(key, {0: 0}).values()) >= MIN_SHARE * days[key]
    }
    return same, compared


def _share(part: int, whole: int) -> str:
    return f"{part:,} of {whole:,} ({100 * part / whole:.1f}%)" if whole else "none"


def _bases(daily: Daily, picked: npt.NDArray[np.bool_]) -> list[str]:
    """How each recorded day of the picked cells got its demand."""
    basis = daily.basis[picked]
    recorded = int((basis != Basis.NO_RECORD).sum())
    names = {
        Basis.SOLD: "Known: the sales as recorded",
        Basis.FROM_HOURS: "Our estimate from the hours with stock",
        Basis.FROM_MEAN: "Our estimate from the usual day",
        Basis.AT_LEAST: "Sales only, nothing earlier to learn from",
    }
    return [
        f"| {name} | {_share(int((basis == value).sum()), recorded)} |"
        for value, name in names.items()
    ]


def _overlap(name: str, keys: Collection[Key], same: set[Key], compared: set[Key]) -> str:
    able = compared.intersection(keys)
    return f"| {name} | {len(able):,} of {len(keys):,} | {_share(len(same & able), len(able))} |"


def profile(daily: Daily, same: set[Key], compared: set[Key]) -> str:
    recorded = daily.empty_hours >= 0
    days = np.array(daily.days)
    keys = [(row.store, row.product) for row in daily.rows]
    chosen = {(row.store, row.product) for row in choose_rows(daily)}
    is_chosen = np.array([key in chosen for key in keys], dtype=np.bool_)
    passed = qualifying(daily)
    spans = np.array([np.ptp(np.flatnonzero(line)) + 1 for line in recorded])
    selling = daily.sold[recorded & (daily.sold > 0)]
    empties = daily.empty_hours[recorded]
    drawn = hashlib.sha256("\n".join(f"{s}-{p}" for s, p in sorted(chosen)).encode()).hexdigest()

    out = [
        "| What | Figure |",
        "| --- | --- |",
        f"| Days | {daily.days[0]} to {daily.days[-1]} ({len(daily.days)}) |",
        f"| Rows: a product in a store | {len(keys):,} |",
        f"| Stores | {len({store for store, _ in keys}):,} |",
        f"| Products | {len({product for _, product in keys}):,} |",
        f"| Recorded days, over all rows | {recorded.sum():,} |",
        f"| Missing days between a row's first and last | "
        f"{_share(int(spans.sum() - recorded.sum()), int(spans.sum()))} |",
        f"| Known days: no empty hour from 06:00 to 22:00 | "
        f"{_share(int(daily.known.sum()), int(recorded.sum()))} |",
        f"| Days empty for all 16 hours | {_share(int((empties == 16).sum()), len(empties))} |",
        f"| Recorded days without a sale | "
        f"{_share(int((daily.sold[recorded] == 0).sum()), len(empties))} |",
        *(
            f"| Daily sales above zero that are whole {name} | "
            f"{_share(int((selling % (LT_SCALE // parts) == 0).sum()), len(selling))} |"
            for parts, name in ((10, "tenths"), (100, "hundredths"), (1000, "thousandths"))
        ),
        "",
        f"| Rows left after each rule, on days to {LT_CHOICE_LAST} | Rows |",
        "| --- | --- |",
        f"| At least one recorded day | {passed['recorded'].sum():,} |",
        f"| At least 180 recorded days | {passed['180 days'].sum():,} |",
        f"| At least 80% of them known | {passed['80% known'].sum():,} |",
        f"| Drawn, seed 7 | {len(chosen):,} |",
        "",
        f"SHA-256 of the drawn row names: `{drawn}`",
        "",
    ]
    if chosen:
        later = days > LT_CHOICE_LAST
        zero = recorded & (daily.sold == 0)
        for name, when in (("the choice", ~later), ("validation", later)):
            picked = is_chosen[:, None] & when[None, :]
            out += [
                f"| Drawn rows, days used for {name} | Recorded days |",
                "| --- | --- |",
                *_bases(daily, picked),
                f"| Without a sale | "
                f"{_share(int((zero & picked).sum()), int((recorded & picked).sum()))} |",
                "",
            ]
    out += [
        f"| Held by FreshRetailNet-50K too, {SHARED[0]} to {SHARED[1]} | Could be compared "
        "| Found |",
        "| --- | --- | --- |",
        _overlap("All rows", keys, same, compared),
        _overlap(
            "Rows that pass the rules",
            [key for key, good in zip(keys, passed["80% known"], strict=True) if good],
            same,
            compared,
        ),
        _overlap("Drawn rows", chosen, same, compared),
    ]
    return "\n".join(out)


def marks(lines: HourLines) -> str:
    """What the hourly marks look like where the daily figures can't show it."""
    known = ~lines.empty[:, OPEN].any(axis=1)
    night = lines.hourly.sum() - lines.hourly[:, OPEN].sum()
    return "\n".join(
        [
            f"| Hourly marks, {SHARED[0]} to {SHARED[1]} | Figure |",
            "| --- | --- |",
            f"| Known days with an empty hour at night | "
            f"{_share(int(lines.empty[known].any(axis=1).sum()), int(known.sum()))} |",
            f"| Sales made at night, 22:00 to 06:00 | "
            f"{100 * night / max(int(lines.hourly.sum()), 1):.1f}% |",
            f"| Hours marked empty that still have sales | "
            f"{_share(int((lines.hourly[lines.empty] > 0).sum()), int(lines.empty.sum()))} |",
        ]
    )


def main() -> int:
    cache = Path(".cache")
    daily = load_lt(cache)
    lines = read_hours(cache, "fresh-lt", *SHARED)
    same, compared = matched_rows(lines, read_hours(cache, "fresh-50k", *SHARED))
    print(profile(daily, same, compared))
    print()
    print(marks(lines))
    print(f"\nEstimates use the last {USUAL_DAYS} known days, at most {CAP} times their mean.")
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / (1e6 if sys.platform == "darwin" else 1e3)
    print(f"Last day read: {LT_LAST}. Peak memory: {peak_mb:,.0f} MB", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
