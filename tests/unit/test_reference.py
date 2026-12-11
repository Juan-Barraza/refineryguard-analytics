from decimal import Decimal

import pytest

from app.reference import RefResult, reference


@pytest.mark.parametrize(
    "material_class,new,installed,consumed,lead,years,stock,open_qty,expected",
    [
        ("A", False, 5, 2, 100, 1, 1, 0, RefResult(Decimal("1"), 1, 1, 0)),
        ("B", False, 25, 24, 30, 2, 0, 1, RefResult(Decimal("8"), 1, 16, 15)),
        ("B", True, 36, 0, 150, 2, 0, 0, RefResult(Decimal("3.6"), 2, 8, 8)),
        ("A", False, 30, 0, 60, 1, 6, 0, RefResult(Decimal("6"), 1, 6, 0)),
        ("C", False, 60, 3, 30, 2, 0, 0, RefResult(Decimal("1"), 1, 2, 2)),
        ("C", False, 15, 0, 30, 1, 0, 0, RefResult(Decimal("3"), 1, 3, 3)),
        ("C", False, 0, 0, 30, 1, 0, 0, RefResult(Decimal("0"), 1, 1, 1)),
        ("D", False, 2, 0, 30, 1, 0, 0, None),
        ("E", False, 2, 0, 30, 1, 0, 0, None),
    ],
)
def test_reference(material_class, new, installed, consumed, lead, years, stock, open_qty, expected):
    assert reference(material_class, new, installed, consumed, lead, years, stock, open_qty) == expected


def test_reference_rejects_unknown_policy_horizon():
    with pytest.raises(ValueError, match="years"):
        reference("A", False, 1, 0, 30, 3, 0, 0)
