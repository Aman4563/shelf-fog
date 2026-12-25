"""SIMULATED changes of demand. The sales that are changed here are made up too."""

from dataclasses import replace

import numpy as np
import pytest
from support.studies import made_up

from eval.changes import KINDS, MORNINGS, Change
from eval.periods import VALIDATE

STUDY = made_up(size=40, weeks=VALIDATE.periods)


def big(units: int) -> Change:
    return Change("thinned", units)


@pytest.mark.parametrize(("kind", "wanted"), [("thinned", 700), ("raised", 1300)])
def test_a_thousand_units_are_thinned_to_seven_hundred_or_raised_by_three(
    kind: str, wanted: int
) -> None:
    thousand = replace(STUDY, sold=np.full(STUDY.sold.shape, 1000))
    for draw in range(5):
        change = Change(kind, draw)
        sold = change.applied(thousand).sold
        assert (sold[:, : change.week] == 1000).all()
        after = sold[:, change.week :]
        # One line of 1,000 units has a standard deviation of 14.5.
        assert (np.abs(after[0] - wanted) <= 50).all()
        assert after.mean() == pytest.approx(wanted, abs=2)
        assert after.std() == pytest.approx(np.sqrt(1000 * 0.7 * 0.3), rel=0.1)


def test_nobody_wants_part_of_a_unit_and_a_thinned_week_never_has_more() -> None:
    for draw in range(3):
        fewer, more = (Change(kind, draw).applied(STUDY) for kind in ("thinned", "raised"))
        assert fewer.sold.dtype == more.sold.dtype == np.int64
        assert (fewer.sold <= STUDY.sold).all() and (more.sold >= STUDY.sold).all()
        assert (more.sold <= 2 * STUDY.sold).all()
        # A week without a record stays one, and nobody bought anything then.
        assert (more.sold[STUDY.no_record] == 0).all()


def test_the_week_is_drawn_and_leaves_half_a_year_to_see_what_follows() -> None:
    weeks = [Change("thinned", draw).week for draw in range(400)]
    assert min(weeks) == 53 and max(weeks) == 78
    assert np.bincount(weeks)[53:].min() > 0
    first = VALIDATE.scored.start
    assert first == 53 and VALIDATE.periods - max(weeks) >= 26
    assert (min(MORNINGS), max(MORNINGS)) == (53, 78)
    # Both kinds of a draw begin in the same week.
    assert weeks == [Change("raised", draw).week for draw in range(400)]


def test_a_draw_is_the_same_every_time_and_different_from_the_next() -> None:
    for kind in KINDS:
        one, same, other = (Change(kind, draw).applied(STUDY) for draw in (3, 3, 4))
        assert np.array_equal(one.sold, same.sold) and one.digest == same.digest
        assert not np.array_equal(one.sold, other.sold)
    assert Change("thinned", 3).applied(STUDY).digest != Change("raised", 3).applied(STUDY).digest


def test_a_changed_study_is_called_simulated() -> None:
    for kind in KINDS:
        study = Change(kind, 7).applied(STUDY)
        assert study.name == f"vn2, SIMULATED: {kind}, draw 7"
        assert "SIMULATED" in Change(kind, 7).key and kind in Change(kind, 7).key
        assert study.digest != STUDY.digest
        # Nothing else is changed.
        assert study.rows == STUDY.rows and study.start == STUDY.start
        assert np.array_equal(study.not_observed, STUDY.not_observed)


def test_only_two_kinds_are_known() -> None:
    with pytest.raises(ValueError, match="doubled"):
        Change("doubled", 1)


def test_sales_that_begin_before_the_replay() -> None:
    """The week counts from the first played one, whatever came before it."""
    past = np.full((40, 10), 5)
    longer = replace(
        STUDY,
        start=STUDY.start - 10 * (VALIDATE.score_from - VALIDATE.play_from) // 53,
        sold=np.hstack([past, STUDY.sold]),
        not_observed=np.hstack([past < 0, STUDY.not_observed]),
        no_record=np.hstack([past < 0, STUDY.no_record]),
    )
    change = Change("raised", 0)
    changed = change.applied(longer).sold != longer.sold
    assert changed.any(axis=0).argmax() in range(10 + change.week, 10 + change.week + 2)
