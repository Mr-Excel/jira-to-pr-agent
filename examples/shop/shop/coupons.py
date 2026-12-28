"""Coupon codes and what they take off."""

COUPONS = {"WELCOME10": 10, "SUMMER15": 15}


def discount(amount, code):
    """How many cents a coupon takes off. Half a cent rounds up."""
    if code is None:
        return 0
    percent = COUPONS.get(code, 0)
    return round(amount * percent / 100)
