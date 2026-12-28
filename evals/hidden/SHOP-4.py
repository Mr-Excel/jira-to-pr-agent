import pytest
from shop.cart import Cart, CartError


def test_five_is_fine():
    cart = Cart()
    cart.add("mug", 1000, 5)
    assert cart.subtotal() == 5000


def test_six_at_once_is_refused():
    cart = Cart()
    with pytest.raises(CartError):
        cart.add("mug", 1000, 6)
    assert cart.subtotal() == 0


def test_six_in_two_steps_is_refused_and_the_cart_stays_the_same():
    cart = Cart()
    cart.add("mug", 1000, 4)
    with pytest.raises(CartError):
        cart.add("mug", 900, 2)
    assert cart.subtotal() == 4000


def test_the_limit_is_for_each_item():
    cart = Cart()
    cart.add("mug", 1000, 5)
    cart.add("pen", 100, 5)
    assert cart.subtotal() == 5500
