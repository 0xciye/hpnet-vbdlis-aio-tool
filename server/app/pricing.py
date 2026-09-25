"""Shared, data-driven presentation helpers for public plan cards."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


FULL_PRODUCT = "HPNET-VBDLIS"
FULL_PLAN_CODES = ("MONTH", "MONTH_2", "MONTH_3")


def format_vnd(value: Any) -> str:
    """Format a valid amount with Vietnamese thousands separators."""
    try:
        amount = int(value)
    except (TypeError, ValueError, OverflowError):
        return ""
    return f"{amount:,}".replace(",", ".")


def duration_months(plan: Any) -> int | None:
    """Return the plan duration in months, using the backend duration."""
    try:
        days = int(plan.duration_days)
    except (TypeError, ValueError, AttributeError):
        return None
    if days <= 0:
        return None
    return max(1, int(round(days / 30)))


def _valid_price(plan: Any) -> int | None:
    try:
        value = int(plan.amount)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None
    return value if value > 0 else None


def monthly_price(plan: Any) -> int | None:
    price = _valid_price(plan)
    months = duration_months(plan)
    if price is None or months is None:
        return None
    # Display whole thousands, matching the Vietnamese price style while
    # avoiding misleading decimal values for 60/90-day plans.
    return int(price / months / 1000 + 0.5) * 1000


def order_public_plans(plans: Iterable[Any]) -> list[Any]:
    """Keep the two standalone Personal cards adjacent in every pricing grid."""
    def key(plan: Any) -> tuple[int, int, int]:
        product = getattr(getattr(plan, "product", None), "code", "")
        rank = {"HPNET": 0, "VBDLIS": 0, FULL_PRODUCT: 1}.get(product, 2)
        return (rank, int(getattr(plan, "display_order", 0) or 0),
                int(getattr(plan, "amount", 0) or 0))
    return sorted(plans, key=key)


def build_plan_presentation(plans: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Build all card copy and comparisons from the current database plans."""
    plans = list(plans)
    by_key = {
        f"{getattr(getattr(plan, 'product', None), 'code', '')}:{plan.code}": plan
        for plan in plans
    }
    result: dict[str, dict[str, Any]] = {}
    full_plan_data: list[tuple[str, int]] = []

    labels = {
        (FULL_PRODUCT, "MONTH"): ("Personal", "Gói 1 tháng", [
            "Đầy đủ chức năng", "Phù hợp nhu cầu sử dụng ngắn hạn",
            "Không hỗ trợ ngoài giờ hành chính",
        ], "HPNet + VBDLIS"),
        (FULL_PRODUCT, "MONTH_2"): ("Professional", "Gói 2 tháng", [
            "Đầy đủ chức năng", "Thời hạn sử dụng 2 tháng",
            "Hỗ trợ kỹ thuật và hướng dẫn sử dụng",
        ], "HPNet + VBDLIS"),
        (FULL_PRODUCT, "MONTH_3"): ("Office", "Gói 3 tháng", [
            "Đầy đủ chức năng", "Ưu tiên hỗ trợ",
            "Hỗ trợ cài đặt và sử dụng",
            "Hỗ trợ xử lý lỗi dữ liệu và template mẫu",
        ], "HPNet + VBDLIS"),
        ("HPNET", "MONTH"): ("HPNet Personal", "HPNet - 1 tháng", [
            "Chỉ sử dụng các phần mềm HPNet",
            "Không bao gồm công cụ VBDLIS",
            "Hỗ trợ kỹ thuật cần mua gói hỗ trợ riêng",
        ], "HPNet"),
        ("VBDLIS", "MONTH"): ("VBDLIS Personal", "VBDLIS - 1 tháng", [
            "Chỉ sử dụng công cụ chuẩn bị dữ liệu VBDLIS",
            "Không bao gồm phần mềm HPNet",
            "Hỗ trợ kỹ thuật cần mua gói hỗ trợ riêng",
        ], "Chuẩn bị dữ liệu VBDLIS"),
    }

    for plan in plans:
        product_code = getattr(getattr(plan, "product", None), "code", "")
        key = f"{product_code}:{plan.code}"
        header, title, features, footer = labels.get(
            (product_code, plan.code),
            (getattr(plan, "name", "Gói sử dụng"), getattr(plan, "name", "Gói sử dụng"), [],
             getattr(getattr(plan, "product", None), "name", "")),
        )
        amount = _valid_price(plan)
        months = duration_months(plan)
        per_month = monthly_price(plan)
        item: dict[str, Any] = {
            "header": header, "title": title, "features": features,
            "footer": footer, "duration_months": months,
            "price_per_month": per_month,
            "price_per_month_text": format_vnd(per_month) if per_month else "",
            "saving_amount": None, "saving_text": "",
            "bundle_saving": None, "bundle_saving_text": "",
            "best_value": False,
        }
        if product_code == FULL_PRODUCT and plan.code in FULL_PLAN_CODES and amount and months:
            full_plan_data.append((key, per_month or 0))
        result[key] = item

    valid_full = [(key, value) for key, value in full_plan_data if value > 0]
    if valid_full:
        best_key, _ = min(valid_full, key=lambda item: item[1])
        result[best_key]["best_value"] = True

    base_plan = by_key.get(f"{FULL_PRODUCT}:MONTH")
    base_price = _valid_price(base_plan) if base_plan else None
    standalone_prices = [
        _valid_price(by_key[key])
        for key in ("HPNET:MONTH", "VBDLIS:MONTH")
        if key in by_key
    ]
    for plan in plans:
        product_code = getattr(getattr(plan, "product", None), "code", "")
        key = f"{product_code}:{plan.code}"
        amount = _valid_price(plan)
        months = duration_months(plan)
        if product_code == FULL_PRODUCT and amount and months and base_price:
            saving = base_price * months - amount
            if saving > 0:
                result[key]["saving_amount"] = saving
                result[key]["saving_text"] = format_vnd(saving)
        if key == f"{FULL_PRODUCT}:MONTH" and amount and len(standalone_prices) == 2:
            bundle_saving = sum(standalone_prices) - amount
            if bundle_saving > 0:
                result[key]["bundle_saving"] = bundle_saving
                result[key]["bundle_saving_text"] = format_vnd(bundle_saving)
    return result
