"""Measures real OR-Tools 100-SKU optimization solve time and FastAPI endpoint latencies."""

import json
import platform
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from apps.api.main import app
from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded
from packages.domain.db import Base, SessionLocal, engine
from packages.optimization.formulation import (
    OptimizationItemInput,
    OptimizationRequestConfig,
    solve_purchasing_plan,
)
from packages.optimization.validator import validate_solution


def main() -> None:
    Base.metadata.create_all(bind=engine)
    Path("experiments").mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        ensure_demo_organization_seeded(db, seed=42, history_days=180)

    # 1. Measure 100-SKU OR-Tools solve time across 5 runs
    items = [
        OptimizationItemInput(
            store_id="S1",
            store_code="HCM-Q1",
            product_id=f"P-{i}",
            sku=f"SKU-{i:03d}",
            product_name=f"Benchmark SKU {i}",
            supplier_id=f"SUP-{i % 4}",
            supplier_name=f"Supplier {i % 4}",
            on_hand_qty=i % 14,
            reserved_qty=1,
            incoming_qty=0,
            unit_cost=Decimal(str(8000 + (i % 10) * 1500)),
            selling_price=Decimal(str(14000 + (i % 10) * 2000)),
            lead_time_days=2 + (i % 4),
            min_order_qty=12,
            order_pack_size=6,
            expected_demand_p10=18.0 + (i % 6) * 3.0,
            expected_demand_p50=26.0 + (i % 8) * 4.0,
            expected_demand_p90=36.0 + (i % 8) * 5.0,
        )
        for i in range(100)
    ]
    cfg = OptimizationRequestConfig(
        budget_limit=Decimal("15000000"),
        warehouse_capacity_units=15000,
        mode="deterministic",
    )
    opt_times_ms = []
    all_valid = True
    for _ in range(5):
        t0 = time.perf_counter()
        res = solve_purchasing_plan(items, cfg)
        opt_times_ms.append((time.perf_counter() - t0) * 1000.0)
        val = validate_solution(items, cfg, res["orders"])
        all_valid = all_valid and val["passed"]

    # 2. Measure API endpoint latencies via TestClient
    api_latencies: dict[str, dict[str, float]] = {}
    with TestClient(app) as client:
        auth = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"}).json()
        hdr = {"Authorization": f"Bearer {auth['access_token']}"}
        endpoints = [
            ("GET", "/api/v1/health"),
            ("GET", "/api/v1/products?page_size=50"),
            ("GET", "/api/v1/inventory/intelligence"),
            ("GET", "/api/v1/dashboard/executive"),
            ("GET", "/api/v1/forecasts?horizon_days=14"),
        ]
        for method, path in endpoints:
            samples = []
            for _ in range(5):
                t0 = time.perf_counter()
                resp = client.request(method, path, headers=hdr)
                assert resp.status_code == 200, f"{path} -> {resp.status_code}"
                samples.append((time.perf_counter() - t0) * 1000.0)
            api_latencies[path] = {
                "p50_ms": round(float(np.percentile(samples, 50)), 2),
                "p95_ms": round(float(np.percentile(samples, 95)), 2),
                "max_ms": round(float(np.max(samples)), 2),
            }

    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
        },
        "optimization_100_skus": {
            "runs": 5,
            "p50_ms": round(float(np.percentile(opt_times_ms, 50)), 2),
            "max_ms": round(float(np.max(opt_times_ms)), 2),
            "all_hard_constraints_valid": all_valid,
            "target_under_5000ms_met": float(np.max(opt_times_ms)) < 5000.0,
        },
        "api_latencies_ms": api_latencies,
    }
    out_path = Path("experiments/perf_benchmark_results.json")
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved performance benchmark to {out_path}")
    print("  100-SKU OR-Tools p50:", payload["optimization_100_skus"]["p50_ms"], "ms")


if __name__ == "__main__":
    main()
