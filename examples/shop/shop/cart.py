"""A shopping cart. All money is in cents."""

from shop.coupons import discount
from shop.shipping import shipping


class CartError(Exception):
    pass


class Cart:
    def __init__(self):
        self.items = {}
        self.coupon = None

    def add(self, sku, price, quantity=1):
        if quantity < 1:
            raise CartError("Add at least one.")
        _, already = self.items.get(sku, (price, 0))
        self.items[sku] = (price, already + quantity)

    def remove(self, sku):
        del self.items[sku]

    def subtotal(self):
        return sum(price * quantity for price, quantity in self.items.values())

    def total(self):
        after = self.subtotal() - discount(self.subtotal(), self.coupon)
        return after + shipping(after)
