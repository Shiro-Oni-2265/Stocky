<div align="center">

<img src="https://img.shields.io/badge/Stocky-AI%20Inventory%20Intelligence-059669?style=for-the-badge&logo=elasticstack&logoColor=white" alt="Stocky Banner" />

# Stocky — Hệ thống Trí tuệ Tồn kho & Quyết định Mua hàng AI

**Dự báo nhu cầu. Tối ưu tồn kho. Quyết định thông minh.**

**Ngôn ngữ:** [🇬🇧 English](README.md) | **Tiếng Việt**

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square&logo=fastapi&logoColor=white)](apps/api/main.py)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![LightGBM](https://img.shields.io/badge/ML-LightGBM%20Quantile-059669?style=flat-square)](packages/forecasting/lgbm_model.py)
[![OR-Tools](https://img.shields.io/badge/Optimization-Google%20OR--Tools%20MILP-4285F4?style=flat-square)](packages/optimization/formulation.py)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](docker-compose.yml)
[![Redis & Celery](https://img.shields.io/badge/Workers-Celery%20%2B%20Redis%207-DC382D?style=flat-square&logo=redis&logoColor=white)](workers/celery_app.py)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?style=flat-square&logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald?style=flat-square)](LICENSE)

[Kiến trúc hệ thống](#architecture) • [Ảnh giao diện](#screenshots) • [Cài đặt & Chạy nhanh](#quick-start) • [Kết quả đánh giá](#evaluation) • [Bảng bằng chứng](#evidence) • [Tài liệu kỹ thuật](#docs)

</div>

---

**Stocky** là nền tảng Trí tuệ Tồn kho & Hỗ trợ Quyết định Mua hàng toàn diện dành cho chuỗi cửa hàng tiện lợi, siêu thị mini, cửa hàng thực phẩm và doanh nghiệp bán lẻ SME. Hệ thống kết hợp **AI Dự báo xác suất không rò rỉ dữ liệu**, **Tối ưu toán học Google OR-Tools MILP**, **Mô phỏng Digital Twin theo ngày**, và **AI Copilot gọi công cụ có kiểm duyệt của con người (HITL)** trên kiến trúc đa khách hàng (multi-tenant) phân quyền RBAC chặt chẽ.

## Ba câu hỏi nghiệp vụ cốt lõi được giải quyết
1. **Khách hàng sẽ mua gì trong tương lai?** — Dự báo nhu cầu đa chân trời (`7 ngày`, `14 ngày`, `28 ngày`) theo từng `SKU-cửa hàng` bằng **LightGBM Quantile (`P10`, `P50`, `P90`)**, có cơ chế dự phòng rõ ràng cho sản phẩm mới (*cold-start*), nhu cầu gián đoạn (*intermittent*) và dữ liệu ngoại lai (*OOD*).
2. **Vấn đề tồn kho nào sắp xảy ra?** — Cảnh báo sớm **Nguy cơ thiếu hàng**, **Tồn kho dư thừa / hàng chết**, **Rủi ro hết hạn theo lô FEFO**, và **Phát hiện bất thường** bằng 4 thuật toán (`IQR`, `Robust MAD Z-Score`, `Isolation Forest`, `Forecast Residuals`).
3. **Doanh nghiệp cần hành động cụ thể gì?** — Lập kế hoạch nhập hàng tối ưu bằng **Google OR-Tools MILP** (có bộ kiểm định độc lập bằng `Decimal`), phân tích kịch bản **What-If**, mô phỏng đối chiếu 5 chính sách và quy trình **Đơn đặt hàng (PO)** nguyên tử từ Nháp → Phê duyệt → Nhận hàng.

---

## Tính năng nổi bật (10 Module tích hợp)

| Phân hệ | Chức năng chính |
|---|---|
| **Kỹ thuật Dữ liệu** | Nhập file `.csv` / `.xlsx`, kiểm định schema từng dòng bằng Pydantic, chống trùng lặp SHA-256 (*idempotent*), tải file mẫu CSV, sinh dữ liệu Demo (`seed=42`) và hỗ trợ bộ dữ liệu M5 |
| **Dự báo Nhu cầu (ML)** | Đặc trưng lag/rolling/lịch/khuyến mãi nhân quả (strict `<= origin_date`), 3 baseline (`Last-Value`, `Seasonal Naive 7d`, `Moving Avg 14d`), `LightGBM Quantile`, đối chứng `HistGB`, giải thích SHAP, quản lý MLflow và giám sát drift PSI/KS |
| **Trí tuệ Tồn kho & Bất thường** | Số ngày phủ tồn kho (*Days of cover* xử lý riêng nhu cầu bằng 0), tồn kho an toàn, điểm đặt hàng lại (ROP), phân loại `ABC-XYZ`, tính hao hụt FEFO theo lô, quy trình điều tra bất thường |
| **Tối ưu Mua hàng (MILP)** | Tối ưu tất định (`P50`) & ngẫu nhiên (`P10/P50/P90`) ràng buộc ngân sách, sức chứa kho, MOQ, bội số pack size, hạn sử dụng + bộ kiểm định độc lập không bao giờ nới lỏng ràng buộc cứng |
| **Digital Twin & Kịch bản** | Mô phỏng rời rạc từng ngày áp dụng FEFO so sánh 5 chính sách (`fixed_threshold`, `historical_avg`, `seasonal_naive_rop`, `stocky_ml_rop`, `stocky_ml_opt`) + lưu và đối chiếu kịch bản What-If |
| **Quy trình Mua hàng (PO)** | Tự động gom đề xuất tối ưu thành PO nháp theo nhà cung cấp, phân quyền phê duyệt (`org_admin`/`store_manager`), nhận hàng từng phần/toàn phần có `idempotency_key` chống ghi trùng tồn kho |
| **Stocky AI Copilot** | 13 công cụ nghiệp vụ có kiểm tra Pydantic/RBAC/Tenant, cách ly prompt-injection (`<untrusted_data>`), HITL bắt buộc duyệt trước khi tạo PO nháp, hỗ trợ Ollama / OpenAI / chế độ offline không cần API key |
| **Giao diện & Tích hợp ERP** | 16 trang Next.js 15 (**mặc định Tiếng Việt**, hỗ trợ Tiếng Anh, `VND`/`USD`, múi giờ `Asia/Ho_Chi_Minh`, Light/Dark mode), 8 báo cáo JSON/CSV, thông báo chống spam cooldown, adapter Odoo XML-RPC + `MockOdooAdapter` |

---

<a id="screenshots"></a>
## Ảnh chụp giao diện thực tế

> Ảnh chụp trực tiếp từ kịch bản kiểm thử trình duyệt Playwright trên hệ thống đang chạy ([e2e_workflow_and_screenshots.mjs](tests/e2e/e2e_workflow_and_screenshots.mjs)).

<table>
  <tr>
    <td width="50%"><strong>Đăng nhập & Truy cập Demo nhanh</strong><br><img src="docs/screenshots/01_login.png" alt="Đăng nhập" /></td>
    <td width="50%"><strong>Dashboard Điều hành (KPI thật từ DB)</strong><br><img src="docs/screenshots/02_dashboard.png" alt="Dashboard điều hành" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Trí tuệ Tồn kho (ABC-XYZ & FEFO)</strong><br><img src="docs/screenshots/03_inventory.png" alt="Tồn kho" /></td>
    <td width="50%"><strong>Dự báo Nhu cầu (P10–P90)</strong><br><img src="docs/screenshots/04_forecasting.png" alt="Dự báo nhu cầu" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Trung tâm Phát hiện Bất thường</strong><br><img src="docs/screenshots/05_anomalies.png" alt="Bất thường" /></td>
    <td width="50%"><strong>Tối ưu Mua hàng (OR-Tools MILP)</strong><br><img src="docs/screenshots/06_purchasing_optimization.png" alt="Tối ưu mua hàng" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Quản lý Đơn đặt hàng (Duyệt & Nhập kho)</strong><br><img src="docs/screenshots/07_purchase_orders.png" alt="Đơn đặt hàng" /></td>
    <td width="50%"><strong>Mô phỏng Digital Twin (5 Chính sách)</strong><br><img src="docs/screenshots/08_simulator.png" alt="Mô phỏng Digital Twin" /></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><strong>Stocky AI Copilot (Gọi công cụ thật + Duyệt HITL)</strong><br><img src="docs/screenshots/09_copilot.png" alt="AI Copilot" width="75%" /></td>
  </tr>
</table>

---

<a id="architecture"></a>
## Kiến trúc hệ thống

```mermaid
flowchart LR
    DS["CSV / XLSX / Demo / M5 / Odoo ERP"] --> ING["Ingestion & Kiểm định Pydantic"]
    ING --> DB[("PostgreSQL 16 / SQLite + Alembic")]
    DB --> FE["Pipeline Đặc trưng Không Rò Rỉ"]
    FE --> FC["LightGBM Quantile (P10/P50/P90) + Baselines"]
    FE --> AD["Phát hiện Bất thường (MAD / IQR / IsoForest / Residual)"]
    DB --> INV["Trí tuệ Tồn kho (KPI / ABC-XYZ / FEFO)"]
    FC --> INV
    INV --> OPT["OR-Tools MILP + Bộ kiểm định Decimal độc lập"]
    FC --> OPT
    OPT --> SIM["Mô phỏng Digital Twin (5 Chính sách)"]
    OPT --> PO["Quy trình PO (Nháp -> Duyệt -> Nhận hàng)"]
    PO --> DB
    DB --> API["FastAPI REST (/api/v1) + RBAC + Tenant Isolation"]
    API --> COP["Stocky AI Copilot (13 Tools + HITL + Fallback Offline)"]
    API --> WEB["Next.js 15 Enterprise UI (16 Trang, VI/EN, Light/Dark)"]
```

---

## Công nghệ sử dụng & Lý do lựa chọn
- **Backend & API:** Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Argon2 (`argon2-cffi`), PyJWT, Prometheus metrics — *kiểm định schema chặt chẽ, tính toán tiền tệ chính xác bằng `Numeric(14, 2)` / `Decimal` và đảm bảo giao dịch ACID.*
- **Database & Workers:** PostgreSQL 16 (Docker/Production) + SQLite WAL (`PRAGMA foreign_keys=ON` cho dev/CI), Redis 7 + Celery 5.4 (kèm fallback thread cục bộ).
- **ML & MLOps:** LightGBM (`objective="quantile"`), scikit-learn, SHAP, MLflow, SciPy, NumPy/Pandas — *huấn luyện/suy luận nhanh trên CPU, cung cấp khoảng tin cậy P10–P90 và lưu vết thí nghiệm.*
- **Tối ưu & Mô phỏng:** Google OR-Tools (`CBC` MILP) + bộ mô phỏng FEFO theo từng ngày.
- **AI Copilot:** Adapter độc lập nhà cung cấp (`Ollama`, `OpenAI-compatible`, và `DeterministicFallbackProvider` chạy không cần API key) kết nối 13 công cụ kiểm soát RBAC/Tenant.
- **Frontend:** Next.js 15 App Router, React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, Lucide Icons.

---

<a id="quick-start"></a>
## Cài đặt & Chạy nhanh

### Cách 1: Docker Compose (Đã build & kiểm chứng chạy đầy đủ 5 container)
Khởi động **PostgreSQL 16**, **Redis 7**, **FastAPI**, **Celery Worker** và **Next.js 15**:
```powershell
Copy-Item .env.example .env
docker compose up --build -d

# Nạp dữ liệu demo (36 SKU, 180 ngày), huấn luyện LightGBM và chạy tối ưu OR-Tools ban đầu
docker compose exec api python scripts/seed_demo.py

# Tùy chọn: bật giao diện MLflow tại http://localhost:5000
docker compose --profile mlflow up -d
```
- **Giao diện Web:** `http://localhost:3000/login` (bấm **Truy cập nhanh Demo (Quản trị viên)** hoặc đăng nhập `admin@stocky.demo` / `StockyDemo123!`)
- **Swagger API Docs:** `http://localhost:8010/api/v1/docs` (cổng host mặc định `5435` cho PostgreSQL và `8010` cho API để tránh xung đột; có thể đổi qua `POSTGRES_HOST_PORT` và `API_HOST_PORT`).

### Cách 2: Chạy Local trực tiếp (Windows PowerShell 5.1)
```powershell
C:\Users\Giang\AppData\Local\Programs\Python\Python311\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install --no-deps -e ".[dev]"
Copy-Item .env.example .env
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe scripts/seed_demo.py

# Terminal 1: FastAPI backend
.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --port 8000

# Terminal 2: Next.js frontend
cd apps/web; npm install; npm run dev
```

---

## Chiến lược Dữ liệu & Hướng dẫn M5
- **Demo Profile (Không cần tài khoản Kaggle):** Sinh dữ liệu bán lẻ tổng hợp tất định (`seed=42`) gồm 2 cửa hàng, 5 danh mục, 4 nhà cung cấp, 36 SKU (bán đều, mùa vụ cuối tuần, khuyến mãi, gián đoạn, mới lên kệ, hàng chậm luân chuyển, hàng tươi sống FEFO) và 180 ngày lịch sử (`is_synthetic=True`).
- **Benchmark Profile (M5 chính thức):** Giữ nguyên dữ liệu bán hàng/giá/lịch gốc khi đặt các file M5 vào `datasets/m5/` (xem [`datasets/README.md`](datasets/README.md)) và gắn nhãn rõ ràng phần dữ liệu vận hành tổng hợp qua [`packages/data_pipeline/synthetic_ops.py`](packages/data_pipeline/synthetic_ops.py).

---

<a id="evaluation"></a>
## Kết quả đánh giá đo thực tế

Báo cáo ML sau tinh chỉnh Optuna & Split-CQR (2026-12-11): [`experiments/ml_remediation_results.json`](experiments/ml_remediation_results.json) (dữ liệu tổng hợp cố định đến `2026-12-08`, `seed=42`, `--tune` 8 trial). Chi tiết phương pháp, baseline, nghiên cứu loại bỏ đặc trưng (*ablation*) và giới hạn xem tại [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md).

| Chân trời dự báo | LightGBM + CQR MAE | Seasonal Naive MAE | Độ phủ khoảng tin cậy 80% | WRMSSE |
|---|---:|---:|---:|---:|
| **7 ngày** | **3.6222** | 4.3907 | 0.7879 | 1.0471 |
| **14 ngày** | **3.0314** | 4.4075 | **0.8479** | **0.6529** |
| **28 ngày** | **3.0007** | 4.3314 | 0.7871 | **0.6495** |

- **Kiểm chứng pipeline chuẩn schema M5 ([`experiments/m5_benchmark_results.json`](experiments/m5_benchmark_results.json)):** `m5_official_files_present: false` (`is_synthetic: true`, chạy trên dữ liệu tổng hợp chuẩn schema M5 do chưa tải file CSV Kaggle gốc) — `WRMSSE: 0.8384`, `MAE: 2.2308`, `Coverage 80%: 0.8036`.
- **Mô phỏng đối xứng có ràng buộc ([`experiments/simulation_benchmark_results.json`](experiments/simulation_benchmark_results.json)):** Trên 3 seed ở mức ngân sách `45M VND` (ràng buộc ngân sách/kho đối xứng cho mọi chính sách), `stocky_ml_rop` đạt `stockout_rate: 0.0438`, `fill_rate: 0.9522`, `gross_profit: 142,504,037.57`; `stocky_ml_opt` đạt `stockout_rate: 0.0578`, `fill_rate: 0.8427`, `gross_profit: 142,015,492.69` (kèm kịch bản ngân sách chặt `5M VND`).
- **Kiểm thử tự động (2026-12-11):** `pytest -q` (**165 passed, 0 failed, 0 skipped**, bao gồm kiểm thử khóa dòng đồng thời trực tiếp trên Docker PostgreSQL 16 `:5435`), `ruff check .` (0 lỗi), Vitest `npm test` (6 passed), `tsc` & ESLint (0 lỗi), Next.js `npm run build` (19 route), Playwright E2E `E2E_PASS` (9 ảnh chụp mới tại `docs/screenshots/`).

> **Lưu ý minh bạch:** Việc promote mô hình chỉ dựa trên tập validation (không dùng tập test). Các số liệu tổng hợp này không chứng minh hiệu quả thực tế ngoài cửa hàng thật và cửa sổ kiểm tra cuốn chiếu 28 ngày có sự giao nhau. Các số liệu mô phỏng và độ trễ trước đó trong `experiments/` thuộc lần chạy trước khi hiệu chỉnh; xem chi tiết tại [`docs/REMEDIATION_REPORT.md`](docs/REMEDIATION_REPORT.md).

---

## Bảo mật & Giới hạn đã biết
- **Kiểm soát bảo mật:** Băm mật khẩu Argon2id, xác thực JWT Bearer, 4 vai trò RBAC (`org_admin`, `store_manager`, `inventory_staff`, `analyst`), cô lập dữ liệu theo `organization_id` ở mọi API/job/tool, khóa `demo-login` khi `APP_ENV=production`, rate limiting, audit log, phòng chống prompt-injection và duyệt HITL cho AI Copilot.
- **Giới hạn hiện tại:**
  - Dữ liệu demo và benchmark dùng tập dữ liệu tổng hợp (`seed=42`), không phải dữ liệu POS thực tế của doanh nghiệp.
  - Stack 5 container Docker Compose (`postgres`, `redis`, `api`, `worker`, `web`) đã được build, migrate lên PostgreSQL 16, nạp dữ liệu và kiểm tra chạy khỏe ở local; chưa triển khai lên cloud thực tế.
  - Tích hợp Odoo XML-RPC (`OdooXMLRPCAdapter`) đã kiểm thử hợp đồng qua `MockOdooAdapter` (chưa kết nối tới máy chủ Odoo live).

---

<a id="evidence"></a>
## Bảng bằng chứng năng lực (Capability-to-Evidence Matrix)

| Năng lực công bố | Mã nguồn triển khai | Kiểm thử / Benchmark chứng minh |
|---|---|---|
| Dự báo LightGBM Quantile không rò rỉ dữ liệu | `packages/forecasting/features.py`, `lgbm_model.py`, `fallbacks.py` | `tests/ml/test_forecasting.py`, `experiments/ml_remediation_results.json` |
| Backtest cuốn chiếu, Ablation, SHAP & MLflow | `packages/forecasting/backtest.py`, `registry.py` | `scripts/run_ml_benchmark.py`, `docs/MODEL_EVALUATION.md` |
| Phát hiện bất thường 4 phương pháp & Benchmark | `packages/anomaly_detection/detectors.py`, `benchmark.py` | `tests/unit/test_inventory_and_anomalies.py`, `experiments/anomaly_benchmark_results.json` |
| Chỉ số tồn kho, ABC-XYZ & Hạn dùng FEFO | `packages/inventory/analytics.py` | `tests/unit/test_inventory_and_anomalies.py` |
| Tối ưu OR-Tools MILP + Bộ kiểm định Decimal | `packages/optimization/formulation.py`, `validator.py` | `tests/optimization/test_optimizer.py`, `experiments/perf_benchmark_results.json` |
| Mô phỏng Digital Twin 5 Chính sách | `packages/simulation/simulator.py`, `policies.py`, `comparator.py` | `tests/simulation/test_simulator.py`, `experiments/simulation_benchmark_results.json` |
| Quy trình PO nguyên tử & Chống nhận trùng | `packages/inventory/purchasing.py`, `apps/api/routers/purchase_orders.py` | `tests/integration/test_purchase_orders.py` |
| AI Copilot 13 Công cụ + HITL + Chống Injection | `packages/ai_agent/tools.py`, `providers.py`, `orchestrator.py` | `tests/agent/test_copilot.py` |
| Cô lập Multi-Tenant, RBAC & Nhập CSV/XLSX | `packages/domain/security.py`, `packages/data_pipeline/importer.py` | `tests/integration/test_auth_and_health.py`, `test_domain_and_isolation.py` |
| Giao diện Enterprise 16 Trang (VI/EN, Light/Dark) | `apps/web/src/app/*` | `tests/e2e/e2e_workflow_and_screenshots.mjs`, `docs/screenshots/*.png` |

---

<a id="docs"></a>
## Danh mục Tài liệu Kỹ thuật

- **Kiến trúc & ADR:** [`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) • [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) • [`docs/PRODUCT_REQUIREMENTS.md`](docs/PRODUCT_REQUIREMENTS.md) • [`docs/adr/`](docs/adr/ADR-001-modular-monolith.md)
- **ML & Dữ liệu:** [`docs/ML_METHODOLOGY.md`](docs/ML_METHODOLOGY.md) • [`docs/FEATURE_ENGINEERING.md`](docs/FEATURE_ENGINEERING.md) • [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) • [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md) • [`docs/DATA_PIPELINE.md`](docs/DATA_PIPELINE.md) • [`docs/DATASET_PROVENANCE.md`](docs/DATASET_PROVENANCE.md)
- **Tối ưu, Mô phỏng & Copilot:** [`docs/OPTIMIZATION_FORMULATION.md`](docs/OPTIMIZATION_FORMULATION.md) • [`docs/SIMULATION_ASSUMPTIONS.md`](docs/SIMULATION_ASSUMPTIONS.md) • [`docs/AI_AGENT_DESIGN.md`](docs/AI_AGENT_DESIGN.md)
- **Vận hành & Phỏng vấn:** [`docs/API_GUIDE.md`](docs/API_GUIDE.md) • [`docs/SECURITY.md`](docs/SECURITY.md) • [`docs/TESTING.md`](docs/TESTING.md) • [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) • [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) • [`docs/TECHNICAL_INTERVIEW_GUIDE.md`](docs/TECHNICAL_INTERVIEW_GUIDE.md)

---

## Giấy phép
MIT License — xem [`LICENSE`](LICENSE).
