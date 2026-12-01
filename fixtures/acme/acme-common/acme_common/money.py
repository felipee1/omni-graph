from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def round_cents(amount: Decimal) -> int:
    """Round a decimal amount in major units half-up and return integer cents."""
    return int((Decimal(amount) / CENT).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_major(cents: int) -> Decimal:
    """Convert integer cents back to a decimal amount in major units."""
    return (Decimal(cents) * CENT).quantize(CENT)


def apply_percentage(cents: int, percent: Decimal) -> int:
    """Return the cents amount after removing a percentage, rounded with round_cents."""
    return round_cents(to_major(cents) * (Decimal(100) - percent) / Decimal(100))


def format_money(cents: int, currency: str) -> str:
    """Human-readable amount such as '12.50 EUR'."""
    return f"{to_major(cents)} {currency}"
