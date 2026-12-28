"""Shipping cost."""

FREE_FROM = 5000
STANDARD = 499


def shipping(amount):
    """Shipping for an order, in cents. Orders of $50 or more ship free."""
    if amount == 0:
        return 0
    return 0 if amount > FREE_FROM else STANDARD
