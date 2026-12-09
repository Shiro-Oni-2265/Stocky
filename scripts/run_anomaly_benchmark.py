"""Runs reproducible controlled synthetic anomaly injection benchmark across detectors."""

import json
from datetime import UTC, datetime
from pathlib import Path

from packages.anomaly_detection.benchmark import run_synthetic_anomaly_benchmark


def main() -> None:
    Path("experiments").mkdir(parents=True, exist_ok=True)
    res = run_synthetic_anomaly_benchmark(seed=42)
    res["generated_at_utc"] = datetime.now(UTC).isoformat()
    out_path = Path("experiments/anomaly_benchmark_results.json")
    out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"Saved anomaly benchmark to {out_path}; selected={res['selected_default_strategy']}")


if __name__ == "__main__":
    main()
