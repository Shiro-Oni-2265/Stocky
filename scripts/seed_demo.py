"""Seeds the Stocky local database with deterministic demo data, CSV templates, initial ML model, and insights."""

from decimal import Decimal

from apps.api.routers.forecasting import train_and_generate_for_org
from apps.api.routers.optimization import OptimizationRunRequest, execute_optimization_for_org
from packages.anomaly_detection.service import run_anomaly_detection_for_org
from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded
from packages.data_pipeline.templates import export_all_templates
from packages.domain.db import Base, SessionLocal, engine


def main(reset: bool = False) -> None:
    Base.metadata.create_all(bind=engine)
    templates = export_all_templates()
    print(f"Exported {len(templates)} CSV templates to datasets/templates/")

    with SessionLocal() as db:
        seed_res = ensure_demo_organization_seeded(db, seed=42, history_days=180, reset_existing=reset)
        org_id = seed_res["organization_id"]
        print("Demo seed:", seed_res)

        ml_res = train_and_generate_for_org(db, org_id, horizon_days=28, random_seed=42)
        print(
            f"ML Model: {ml_res['version']} active={ml_res['is_active']} "
            f"MAE={ml_res['metrics'].get('mae')} forecasts={ml_res['forecasts_generated']}"
        )

        anomalies = run_anomaly_detection_for_org(db, org_id, detector="robust_mad_zscore")
        print(f"Anomalies detected: {len(anomalies)}")

        opt_res = execute_optimization_for_org(
            db,
            org_id,
            OptimizationRunRequest(
                budget_limit=Decimal("5000000"),
                horizon_days=14,
                service_level_target=0.95,
                mode="deterministic",
            ),
            persist=True,
        )
        print(
            f"Optimization: status={opt_res['status']} valid={opt_res['validation']['passed']} "
            f"cost={opt_res['total_allocated_cost']} items_ordered={opt_res['validation']['items_ordered']}"
        )


if __name__ == "__main__":
    main()
