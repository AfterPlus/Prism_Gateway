"""Cost maths. Pure function, no containers needed.
cost = (prompt_tokens * input_per_1m + completion_tokens * output_per_1m) / 1,000,000, all as Decimal."""
from decimal import Decimal

from app.registry import compute_cost

# per-1M-token prices, same shape the gateway loads from the database: {model: (input, output)}
PRICES = {
    "alpha-small": (Decimal("0.15"), Decimal("0.60")),
    "alpha-large": (Decimal("3.00"), Decimal("15.00")),
}


def test_cost_matches_hand_calculation():
    # 1000 prompt + 500 completion on alpha-small:
    #   (1000 * 0.15 + 500 * 0.60) / 1,000,000 = (150 + 300) / 1,000,000 = 0.00045
    assert compute_cost(PRICES, "alpha-small", 1000, 500) == Decimal("0.00045")


def test_large_model_costs_more_for_same_tokens():
    # TODO: work out 200 prompt + 100 completion on alpha-large by hand, then assert it equals that Decimal
    # TODO: assert it is greater than the same tokens on alpha-small
    ...


def test_zero_tokens_cost_nothing():
    # TODO: assert compute_cost(PRICES, "alpha-small", 0, 0) == 0
    ...


def test_result_is_exact_decimal_not_float():
    # TODO: assert isinstance(compute_cost(PRICES, "alpha-small", 7, 3), Decimal)
    
    # TODO: pick tokens where float maths would be off (e.g. 1 prompt token on alpha-small = 0.00000015)
    #       and assert the Decimal comes out exactly equal to Decimal("0.00000015")
    ...
    