import pytest
from shop.coupons import discount


@pytest.mark.parametrize("code", ["WELCOME10", "welcome10", " WELCOME10 ", "Welcome10\n"])
def test_code_works_however_it_is_typed(code):
    assert discount(6000, code) == 600


@pytest.mark.parametrize("code", [None, "", "   ", "NOPE"])
def test_no_valid_code_means_no_discount(code):
    assert discount(6000, code) == 0
