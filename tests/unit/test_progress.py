import pytest

from app.core.approval_engine.progress import count, needed


@pytest.mark.parametrize("completion, approvals, expected", [
    ("ALL", [], 0), ("ALL", [{0}, {0}], 1), ("ALL", [{0, 1}], 2), ("ALL", [{0}, {1}], 2),
    ("ANY", [], 0), ("ANY", [{0}, {1}], 1),
    ("MIN_N", [{0, 1, 2}], 1),       # one person is one approval, whatever roles they have
    ("MIN_N", [{0}, {0}], 1),        # two holders of one role fill one place
    ("MIN_N", [{0, 1}, {0}], 2),     # the first moves to place 1, so both count
    ("MIN_N", [{0}, {0, 1}, {1, 2}], 3),
])
def test_count(completion, approvals, expected):
    assert count(completion, approvals) == expected


def test_needed():
    assert needed({"completion": "ALL", "min_approvals": None}, 3) == 3
    assert needed({"completion": "ANY", "min_approvals": None}, 3) == 1
    assert needed({"completion": "MIN_N", "min_approvals": 2}, 3) == 2
