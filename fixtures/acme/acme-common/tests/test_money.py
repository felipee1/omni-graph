from decimal import Decimal

from acme_common.money import apply_percentage, round_cents


def test_round_cents_is_half_up():
    assert round_cents(Decimal("2.675")) == 268


def test_apply_percentage():
    assert apply_percentage(1000, Decimal("10")) == 900
