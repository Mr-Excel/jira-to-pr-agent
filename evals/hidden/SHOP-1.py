from shop.shipping import STANDARD, shipping


def test_exact_limit_is_free():
    assert shipping(5000) == 0


def test_one_cent_less_pays():
    assert shipping(4999) == STANDARD


def test_empty_order_pays_nothing():
    assert shipping(0) == 0
