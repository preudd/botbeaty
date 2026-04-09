from decimal import Decimal


def format_money_rub(amount: Decimal) -> str:
    q = amount.quantize(Decimal("0.01"))
    s = format(q, "f")
    if s.endswith(".00"):
        return s[:-3]
    return s
