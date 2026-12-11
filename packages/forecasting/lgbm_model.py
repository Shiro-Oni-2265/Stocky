from dataclasses import dataclass, field
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from packages.forecasting.conformal import apply_cqr_offsets, compute_cqr_offsets
from packages.forecasting.fallbacks import apply_forecast_fallbacks, enforce_quantile_coherence
from packages.forecasting.features import FEATURE_COLUMNS


@dataclass
class LightGBMQuantileForecaster:
    random_seed: int = 42
    n_estimators: int = 220
    learning_rate: float = 0.05
    num_leaves: int = 31
    min_child_samples: int = 15
    subsample: float = 0.85
    colsample_bytree: float = 0.85
    use_conformal_calibration: bool = True
    feature_cols: list[str] = field(default_factory=lambda: list(FEATURE_COLUMNS))
    models: dict[str, lgb.LGBMRegressor] = field(default_factory=dict)
    feature_medians: dict[str, float] = field(default_factory=dict)
    category_medians: dict[int, float] = field(default_factory=dict)
    global_median: float = 4.0
    conformal_offsets: dict[str, float] = field(default_factory=dict)

    def fit(self, train_df: pd.DataFrame, val_df: pd.DataFrame | None = None) -> dict[str, Any]:
        if train_df.empty:
            raise ValueError("Cannot train LightGBMQuantileForecaster on an empty training frame.")

        X_train = train_df[self.feature_cols].astype(float).copy()
        y_train = np.maximum(0.0, train_df["y"].to_numpy(dtype=float))

        self.feature_medians = {c: float(X_train[c].median()) for c in self.feature_cols}
        X_train = X_train.fillna(self.feature_medians)

        if "category_code_idx" in train_df.columns:
            self.category_medians = {
                int(k): float(v)
                for k, v in train_df.groupby("category_code_idx")["y"].median().to_dict().items()
            }
        self.global_median = float(np.median(y_train)) if len(y_train) > 0 else 4.0

        eval_set = None
        X_val = None
        y_val = None
        if val_df is not None and not val_df.empty:
            X_val = val_df[self.feature_cols].astype(float).fillna(self.feature_medians)
            y_val = np.maximum(0.0, val_df["y"].to_numpy(dtype=float))
            eval_set = [(X_val, y_val)]

        self.models = {}
        for label, alpha in (("p10", 0.10), ("p50", 0.50), ("p90", 0.90)):
            model = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                n_estimators=self.n_estimators,
                learning_rate=self.learning_rate,
                num_leaves=self.num_leaves,
                min_child_samples=self.min_child_samples,
                subsample=self.subsample,
                colsample_bytree=self.colsample_bytree,
                random_state=self.random_seed,
                n_jobs=2,
                verbose=-1,
            )
            if eval_set is not None:
                model.fit(
                    X_train,
                    y_train,
                    eval_set=eval_set,
                    callbacks=[lgb.early_stopping(stopping_rounds=25, verbose=False)],
                )
            else:
                model.fit(X_train, y_train)
            self.models[label] = model

        self.conformal_offsets = {}
        if self.use_conformal_calibration and X_val is not None and y_val is not None and len(val_df) >= 10:
            raw_v10 = self.models["p10"].predict(X_val)
            raw_v90 = self.models["p90"].predict(X_val)
            val_horizons = val_df["horizon"].to_numpy(dtype=int) if "horizon" in val_df.columns else np.ones(len(val_df), dtype=int)
            self.conformal_offsets = compute_cqr_offsets(y_val, raw_v10, raw_v90, val_horizons, alpha=0.20)

        return {
            "train_rows": len(X_train),
            "val_rows": len(val_df) if val_df is not None else 0,
            "feature_count": len(self.feature_cols),
            "cqr_offsets": dict(self.conformal_offsets),
        }

    def predict(self, inference_df: pd.DataFrame, apply_fallbacks: bool = True) -> pd.DataFrame:
        if inference_df.empty:
            return pd.DataFrame(columns=["store_id", "product_id", "origin_date", "target_date", "horizon_day", "p10", "p50", "p90", "is_fallback", "fallback_reason"])

        X = inference_df[self.feature_cols].astype(float).fillna(self.feature_medians)
        raw_p10 = self.models["p10"].predict(X)
        raw_p50 = self.models["p50"].predict(X)
        raw_p90 = self.models["p90"].predict(X)

        if self.use_conformal_calibration and self.conformal_offsets:
            horizons = inference_df["horizon"].to_numpy(dtype=int) if "horizon" in inference_df.columns else np.ones(len(inference_df), dtype=int)
            raw_p10, raw_p50, raw_p90 = apply_cqr_offsets(
                raw_p10, raw_p50, raw_p90, horizons, self.conformal_offsets
            )

        if apply_fallbacks:
            p10, p50, p90, is_fb, reasons = apply_forecast_fallbacks(
                inference_df,
                raw_p10,
                raw_p50,
                raw_p90,
                category_medians=self.category_medians,
                global_median=self.global_median,
            )
        else:
            p10, p50, p90 = enforce_quantile_coherence(raw_p10, raw_p50, raw_p90)
            is_fb = [False] * len(p50)
            reasons = [None] * len(p50)

        out = pd.DataFrame(
            {
                "store_id": inference_df["store_id"].values,
                "product_id": inference_df["product_id"].values,
                "origin_date": inference_df["origin_date"].values,
                "target_date": inference_df["target_date"].values,
                "horizon_day": inference_df["horizon"].astype(int).values,
                "p10": np.round(p10, 3),
                "p50": np.round(p50, 3),
                "p90": np.round(p90, 3),
                "is_fallback": is_fb,
                "fallback_reason": reasons,
            }
        )
        return out

    def feature_importance(self, sample_X: pd.DataFrame | None = None) -> list[dict[str, Any]]:
        """Computes gain-based importance and optional SHAP values (explicitly non-causal)."""
        p50_model = self.models.get("p50")
        if p50_model is None:
            return []

        gains = p50_model.booster_.feature_importance(importance_type="gain")
        total_gain = float(np.sum(gains)) or 1.0

        shap_means: np.ndarray | None = None
        if sample_X is not None and not sample_X.empty:
            try:
                import shap

                X_s = sample_X[self.feature_cols].astype(float).fillna(self.feature_medians).head(300)
                explainer = shap.TreeExplainer(p50_model)
                sv = explainer.shap_values(X_s)
                shap_means = np.mean(np.abs(sv), axis=0)
            except Exception:
                shap_means = None

        items = []
        for idx, name in enumerate(self.feature_cols):
            entry = {
                "feature": name,
                "gain_importance": round(float(gains[idx] / total_gain), 5),
                "mean_abs_shap": round(float(shap_means[idx]), 5) if shap_means is not None else None,
            }
            items.append(entry)
        items.sort(key=lambda r: r["gain_importance"], reverse=True)
        return items

    def save(self, path: str) -> None:
        joblib.dump(self, path)

    @classmethod
    def load(cls, path: str) -> "LightGBMQuantileForecaster":
        obj = joblib.load(path)
        if not isinstance(obj, cls):
            raise TypeError(f"Expected LightGBMQuantileForecaster artifact, got {type(obj)}")
        return obj


def train_hist_gb_benchmark(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    random_seed: int = 42,
) -> pd.DataFrame:
    """Optional secondary ML benchmark (scikit-learn HistGradientBoosting quantile) for honest comparison."""
    X_train = train_df[FEATURE_COLUMNS].astype(float).fillna(0.0)
    y_train = np.maximum(0.0, train_df["y"].to_numpy(dtype=float))
    X_test = test_df[FEATURE_COLUMNS].astype(float).fillna(0.0)

    preds: dict[str, np.ndarray] = {}
    for label, q in (("p10", 0.10), ("p50", 0.50), ("p90", 0.90)):
        est = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=q,
            max_iter=160,
            learning_rate=0.06,
            random_state=random_seed,
        )
        est.fit(X_train, y_train)
        preds[label] = est.predict(X_test)

    p10, p50, p90 = enforce_quantile_coherence(preds["p10"], preds["p50"], preds["p90"])
    return pd.DataFrame(
        {
            "store_id": test_df["store_id"].values,
            "product_id": test_df["product_id"].values,
            "origin_date": test_df["origin_date"].values,
            "target_date": test_df["target_date"].values,
            "horizon_day": test_df["horizon"].astype(int).values,
            "p10": np.round(p10, 3),
            "p50": np.round(p50, 3),
            "p90": np.round(p90, 3),
        }
    )
