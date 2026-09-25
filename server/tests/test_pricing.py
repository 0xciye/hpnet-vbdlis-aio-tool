from types import SimpleNamespace

from server.app.pricing import build_plan_presentation, format_vnd, order_public_plans


def _plan(product, code, amount, days, order):
    return SimpleNamespace(
        product=SimpleNamespace(code=product, name=product), code=code,
        amount=amount, duration_days=days, display_order=order,
        name=f"{product} {code}", perpetual=False,
    )


def test_pricing_is_dynamic_and_standalone_cards_are_adjacent():
    plans = [
        _plan("HPNET-VBDLIS", "MONTH", 2_500_000, 30, 10),
        _plan("HPNET-VBDLIS", "MONTH_2", 4_000_000, 60, 15),
        _plan("HPNET-VBDLIS", "MONTH_3", 8_000_000, 90, 18),
        _plan("HPNET", "MONTH", 1_500_000, 30, 30),
        _plan("VBDLIS", "MONTH", 1_500_000, 30, 31),
    ]
    ordered = order_public_plans(plans)
    assert [plan.product.code for plan in ordered[:2]] == ["HPNET", "VBDLIS"]
    cards = build_plan_presentation(plans)
    assert cards["HPNET-VBDLIS:MONTH_2"]["price_per_month_text"] == "2.000.000"
    assert cards["HPNET-VBDLIS:MONTH_2"]["saving_text"] == "1.000.000"
    assert cards["HPNET-VBDLIS:MONTH_3"]["saving_text"] == ""
    assert cards["HPNET-VBDLIS:MONTH_2"]["best_value"] is True
    assert cards["HPNET-VBDLIS:MONTH"]["bundle_saving_text"] == "500.000"


def test_pricing_falls_back_without_invalid_comparisons():
    plans = [_plan("HPNET-VBDLIS", "MONTH", 0, 30, 10),
             _plan("HPNET-VBDLIS", "MONTH_2", None, 60, 15)]
    cards = build_plan_presentation(plans)
    assert cards["HPNET-VBDLIS:MONTH"]["price_per_month_text"] == ""
    assert cards["HPNET-VBDLIS:MONTH"]["saving_text"] == ""
    assert not any(card["best_value"] for card in cards.values())
    assert format_vnd(25_000_000) == "25.000.000"
