# Benchmark evidence status after remediation

The current measured ML results and complete protocol are in [MODEL_EVALUATION.md](MODEL_EVALUATION.md), backed by `experiments/ml_remediation_results.json`. The fixed input fingerprint and software versions are recorded in the artifact.

The original `experiments/ml_benchmark_results.json`, `simulation_benchmark_results.json`, `perf_benchmark_results.json` and `anomaly_benchmark_results.json` are retained unchanged for traceability. They are historical artifacts, not fresh verification of this implementation.

Future realized price/promotion training features invalidated the earlier ML claims. Simulation corrections changed opening-stock validation, expiry, backorder counting, replay forecast eligibility and common random shocks. Old simulation savings are withdrawn pending a new correctly configured benchmark. Only the optimizer policy enforces budget/capacity; unconstrained ROP comparisons do not measure gains under equal resource constraints.

The unchanged 100-SKU performance regression is exercised with the corrected solver, but it is not a replacement for a fresh latency distribution benchmark. Anomaly results are synthetic injected-pattern checks and do not establish theft/fraud detection performance.

See [REMEDIATION_REPORT.md](REMEDIATION_REPORT.md) and `remediation-evidence/` for actual correctness verification. No independent recruitment score or real-world savings are claimed.
