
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
    # (1000 * 0.15 + 500 * 0.60) / 1,000,000 = 0.00045
    assert compute_cost(PRICES, "alpha-small", 1000, 500) == Decimal("0.00045")


def test_large_model_costs_more_for_same_tokens():
    # 200 prompt + 100 completion on alpha-large:
    # (200 * 3.00 + 100 * 15.00) / 1,000,000
    # = (600 + 1500) / 1,000,000 = 0.0021

    large_cost = compute_cost(PRICES, "alpha-large", 200, 100)
    small_cost = compute_cost(PRICES, "alpha-small", 200, 100)

    assert large_cost == Decimal("0.0021")
    assert large_cost > small_cost


def test_zero_tokens_cost_nothing():
    assert compute_cost(PRICES, "alpha-small", 0, 0) == Decimal("0")


def test_result_is_exact_decimal_not_float():
    result = compute_cost(PRICES, "alpha-small", 7, 3)

    # Verify return type
    assert isinstance(result, Decimal)

    # 1 prompt token and 0 completion tokens:
    # (1 * 0.15 + 0 * 0.60) / 1,000,000 = 0.00000015
    small_cost = compute_cost(PRICES, "alpha-small", 1, 0)

    assert small_cost == Decimal("0.00000015")
