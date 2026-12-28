import pytest
from shop.coupons import discount


@pytest.mark.parametrize(
    ("amount", "code", "expected"),
    [
        (1005, "WELCOME10", 101),
        (1015, "WELCOME10", 102),
        (1004, "WELCOME10", 100),
        (6000, "WELCOME10", 600),
        (10, "SUMMER15", 2),
        (30, "SUMMER15", 5),
        (1, "WELCOME10", 0),
        (100000000000000005, "WELCOME10", 10000000000000001),
    ],
)
def test_half_a_cent_rounds_up(amount, code, expected):
    assert discount(amount, code) == expected


def test_result_is_a_whole_number_of_cents():
    assert isinstance(discount(1005, "WELCOME10"), int)
