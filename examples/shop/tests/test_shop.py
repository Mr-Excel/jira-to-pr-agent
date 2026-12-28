import pytest
from shop.cart import Cart, CartError
from shop.shipping import STANDARD, shipping


def test_subtotal_adds_up():
    cart = Cart()
    cart.add("mug", 1200, 2)
    cart.add("mug", 1200)
    cart.add("pen", 150)
    assert cart.subtotal() == 3750


def test_small_order_pays_shipping():
    assert shipping(1000) == STANDARD


def test_large_order_ships_free():
    assert shipping(8000) == 0


def test_coupon_takes_off_ten_percent():
    cart = Cart()
    cart.add("lamp", 6000)
    cart.coupon = "WELCOME10"
    assert cart.total() == 5400


def test_quantity_must_be_positive():
    with pytest.raises(CartError):
        Cart().add("mug", 1200, 0)


def test_removed_item_is_gone():
    cart = Cart()
    cart.add("mug", 1200)
    cart.remove("mug")
    assert cart.total() == 0
