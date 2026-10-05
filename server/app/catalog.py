"""Price list catalog shared by the public pricing page and the admin editor."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .models import PaymentPlan, Product


# Standalone products are sold as one-month licenses only; the combined
# product is the only catalog entry with tiered terms.
SELLABLE_PLAN_CODES = {
    "HPNET": frozenset({"MONTH"}),
    "VBDLIS": frozenset({"MONTH"}),
    "HPNET-VBDLIS": frozenset({"MONTH", "MONTH_2", "MONTH_3"}),
}


def is_sellable_plan(product_code: str, plan_code: str) -> bool:
    return plan_code in SELLABLE_PLAN_CODES.get(product_code.upper(), frozenset())


def public_plans(session: Session) -> list[PaymentPlan]:
    plans = session.scalars(select(PaymentPlan).join(Product).where(
        PaymentPlan.active.is_(True), PaymentPlan.amount >= 1_000,
        Product.active.is_(True)).options(selectinload(PaymentPlan.product))
        .order_by(PaymentPlan.display_order, PaymentPlan.amount))
    return [plan for plan in plans if is_sellable_plan(plan.product.code, plan.code)]


def ensure_standard_plans(session: Session) -> None:
    """Backfill the two standard term plans from the configured monthly price."""
    monthly_plans = list(session.scalars(select(PaymentPlan).join(Product).where(
        PaymentPlan.code == "MONTH", PaymentPlan.active.is_(True),
        Product.code == "HPNET-VBDLIS")))
    for monthly in monthly_plans:
        for code, name, days, amount, display_order in (
            ("MONTH_2", "Gói 2 tháng", 60, 3_500_000, 15),
            ("MONTH_3", "Gói 3 tháng", 90, 5_000_000, 18),
        ):
            exists = session.scalar(select(PaymentPlan.id).where(
                PaymentPlan.product_id == monthly.product_id,
                PaymentPlan.code == code))
            if not exists:
                session.add(PaymentPlan(
                    product_id=monthly.product_id, code=code, name=name,
                    amount=amount, duration_days=days,
                    perpetual=False, active=True, display_order=display_order,
                ))
