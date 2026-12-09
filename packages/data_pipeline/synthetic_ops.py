import random
from decimal import Decimal
from typing import Any


def generate_synthetic_operational_overlay(
    items: list[dict[str, Any]],
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Generates documented synthetic operational parameters for datasets lacking ERP fields (e.g., M5).

    Every record produced is explicitly marked `is_synthetic=True`.
    Assumptions:
    - Gross margin ranges from 22% to 38% (purchasing_cost = selling_price * (1 - margin)).
    - Lead time ranges from 2 to 6 days depending on category hash.
    - MOQ and pack sizes are standard retail case multiples (6, 12, or 24).
    """
    rng = random.Random(seed)
    enriched: list[dict[str, Any]] = []
    for item in items:
        price = Decimal(str(item.get("selling_price", "10.00")))
        margin = Decimal(str(round(rng.uniform(0.22, 0.38), 3)))
        cost = (price * (Decimal("1.0") - margin)).quantize(Decimal("0.01"))
        pack = rng.choice([6, 12, 24])
        lt = rng.randint(2, 6)
        avg_daily = float(item.get("avg_daily_sales", 5.0))
        init_stock = max(0, int(round(avg_daily * rng.uniform(3.0, 14.0))))

        enriched.append(
            {
                **item,
                "purchasing_cost": cost,
                "lead_time_days": lt,
                "min_order_qty": pack,
                "order_pack_size": pack,
                "initial_on_hand": init_stock,
                "is_synthetic": True,
                "operational_assumption": "synthetic_overlay_seed_" + str(seed),
            }
        )
    return enriched
