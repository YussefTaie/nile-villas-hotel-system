"""Convert foreign units to USD without rounding the supplied rate."""
from decimal import Decimal, ROUND_HALF_UP


def converted_usd(amount: Decimal, rate: Decimal) -> Decimal:
    return (amount / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
