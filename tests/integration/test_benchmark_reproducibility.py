from datetime import date

from sqlalchemy import select

from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded
from packages.domain.models import Product, SalesDaily, Store


def test_demo_explicit_calendar_is_reproducible(db_session):
    # UUIDs and authentication hashes may differ; logical sales must not.
    def snapshot():
        return db_session.execute(
            select(Store.code, Product.sku, SalesDaily.sales_date, SalesDaily.quantity, SalesDaily.unit_price)
            .join(Store, Store.id == SalesDaily.store_id)
            .join(Product, Product.id == SalesDaily.product_id)
            .order_by(Store.code, Product.sku, SalesDaily.sales_date)
        ).all()

    kwargs = dict(seed=42, history_days=35, end_date=date(2026, 12, 8))
    ensure_demo_organization_seeded(db_session, **kwargs)
    first = snapshot()
    ensure_demo_organization_seeded(db_session, reset_existing=True, **kwargs)
    second = snapshot()
    assert first == second
    assert max(row.sales_date for row in second) == kwargs["end_date"]
