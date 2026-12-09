from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi import HTTPException

from apps.api.routers import forecasting


def test_rejected_model_cannot_generate_operational_forecasts(monkeypatch):
    monkeypatch.setattr(forecasting, "_load_forecasting_inputs", lambda *args: (None,) * 6)
    monkeypatch.setattr(forecasting, "run_rolling_origin_experiment", lambda **kwargs: {})
    rejected = SimpleNamespace(id="rejected", version="test", status="rejected_validation",
                               is_active=False, metrics_json={}, baseline_comparison_json={})
    monkeypatch.setattr(forecasting, "register_and_log_model", lambda **kwargs: rejected)

    def forbidden_generate(**kwargs):
        pytest.fail("Rejected model generated operational forecasts")

    monkeypatch.setattr(forecasting, "_generate_and_store_forecasts", forbidden_generate)
    result = forecasting.train_and_generate_for_org(None, "ORG")
    assert result["forecasts_generated"] == 0


@pytest.mark.parametrize("store_id,product_id", [("FOREIGN", None), (None, "FOREIGN")])
def test_generation_rejects_foreign_scope_before_loading_artifact(monkeypatch, store_id, product_id):
    monkeypatch.setattr(forecasting, "_load_forecasting_inputs", lambda *args: (
        pd.DataFrame(), {}, set(), [], {"OWN_STORE": (0, "S1")}, [SimpleNamespace(id="OWN_PRODUCT")],
    ))

    def forbidden_load(*args):
        pytest.fail("Foreign tenant scope reached artifact load")

    monkeypatch.setattr(forecasting.LightGBMQuantileForecaster, "load", forbidden_load)
    with pytest.raises(HTTPException) as exc:
        forecasting._generate_and_store_forecasts(
            None, "ORG", SimpleNamespace(artifact_path="unused"), store_id=store_id, product_id=product_id,
        )
    assert exc.value.status_code == 404


@pytest.mark.parametrize("scope", [{"store_id": "FOREIGN"}, {"product_id": "FOREIGN"}])
def test_generation_without_active_model_validates_scope_first(db_session, monkeypatch, scope):
    def forbidden_train(*args, **kwargs):
        pytest.fail("Foreign scope triggered full-organization training")

    monkeypatch.setattr(forecasting, "train_and_generate_for_org", forbidden_train)
    with pytest.raises(HTTPException) as exc:
        forecasting.generate_forecasts(
            forecasting.GenerateForecastsRequest(**scope),
            SimpleNamespace(organization_id="ORG"), db_session,
        )
    assert exc.value.status_code == 404


def test_new_model_generation_retains_requested_scope(monkeypatch):
    monkeypatch.setattr(forecasting, "_load_forecasting_inputs", lambda *args: (
        None, {}, set(), [], {"S1": (0, "S1")}, [SimpleNamespace(id="P1")],
    ))
    monkeypatch.setattr(forecasting, "run_rolling_origin_experiment", lambda **kwargs: {})
    active = SimpleNamespace(id="active", version="test", status="active",
                             is_active=True, metrics_json={}, baseline_comparison_json={})
    monkeypatch.setattr(forecasting, "register_and_log_model", lambda **kwargs: active)
    captured = {}

    def generate(**kwargs):
        captured.update(kwargs)
        return 7

    monkeypatch.setattr(forecasting, "_generate_and_store_forecasts", generate)
    result = forecasting.train_and_generate_for_org(None, "ORG", store_id="S1", product_id="P1")
    assert result["forecasts_generated"] == 7
    assert captured["store_id"] == "S1"
    assert captured["product_id"] == "P1"
