from decimal import Decimal

from app.services.currency_conversion import converted_usd
from app.services.rate_providers import parse_rate


def test_conversion_preserves_rate_precision():
    rate = parse_rate("53.91675")
    assert rate == Decimal("53.91675")
    assert converted_usd(Decimal("539.17"), rate) == Decimal("10.00")


def test_converted_amount_rounds_half_up():
    assert converted_usd(Decimal("2.01"), Decimal("2")) == Decimal("1.01")
