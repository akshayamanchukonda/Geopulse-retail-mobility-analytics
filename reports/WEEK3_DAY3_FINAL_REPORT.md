# GeoPulse Retail Mobility Analytics — Week 3 Day 3 Final Report

## 1. Objectives
Complete all remaining Week 3 Day 3 dashboard and backend API deliverables on branch `main` while preserving all previously delivered work from Week 1, Week 2, Week 3 Day 1 (`dbd8656`), Week 3 Day 2 (`64a00b6`), and the Store Comparison Chart (`5d3c21b`):

1. Add **Hourly Visitor Trend Visualization** in React (`HourlyVisitorTrendChart.jsx`) supporting individual store inspection, multi-store comparison, corridor average view, missing-hour gap handling, tooltips, legends, loading/error/empty states, and filter integration without duplicating existing tables or charts.
2. Implement the dedicated **`GET /api/store-comparison`** backend endpoint (`backend/server.py`, `backend/data_service.py`) returning validated store-level unique visitor counts (`STRICT_GEOFENCE` and `CATCHMENT`), hourly breakdown metrics, reliable average dwell time, and consistent HTTP `200`/`400` error handling.
3. Maintain strict read-only Snowflake SQL safeguards, environment-variable credential handling, automatic local CSV/GeoJSON fallback, comprehensive Python + Vitest tests, browser CDP visual verification, and zero secret exposure.

---

## 2. Features Implemented (Week 3 Day 3)

### 2.1 Hourly Visitor Trend Visualization (`frontend/src/components/HourlyVisitorTrendChart.jsx`)
- **Multi-Mode Analytics without Duplication:**
  - **Compare Stores (`comparison`)**: Plots the top stores (up to 5 active stores) using crisp, color-coded polylines across observation hours (`09:00` – `13:00` UTC) alongside a dashed **Corridor Avg / Store** reference curve (explicitly computed as mean per active store to prevent misinterpreting store-summed traffic as distinct network devices).
  - **Corridor Avg (`overall`)**: Displays Corridor Avg Strict Visitors per active store (`#10b981`) vs Corridor Avg 500m Catchment Visitors per active store (`#38bdf8`).
  - **Individual Store Focus (`single_store`)**: Triggered either via the main sidebar `Store / POI` dropdown (`selectedPoi`) or the inline `Trend Store Focus` selector (`All Visible Stores` vs specific store). Renders both **Strict Geofence Visitors** and **500m Catchment Visitors** curves side-by-side for that store, with store-specific dwell time and geofence/catchment ping totals in the inspection card.
- **Filter Synchronization & Missing-Hour Resilience:**
  - When `selectedHour` is active (`e.g. 10:00 UTC`), `fetchAllDashboardData` retains full multi-hour trend data via `/api/hourly-visitors` and highlights the selected hour column directly on the SVG chart with an amber vertical reference line and `Active Filter Hour` badge.
  - Gaps across discontinuous hours (`buildHourlyTrendSeries`) emit explicit `null` points so SVG polyline segments break cleanly rather than interpolating fake visits, accompanied by a `Missing hour gap` badge.
- **Interactive Tooltips & States:** Accessible keyboard/mouse inspection bands (`Inspect hour HH:00 UTC`), color legend swatches, plus explicit `loading`, `error`, and `empty` states (`trend-loading`, `trend-error`, `trend-empty`).
- **Zero Extra Third-Party Dependencies:** Implemented cleanly using React, hooks, and semantic responsive SVG matching the dark slate UI (`#060b16` / `#0d1526`).

### 2.2 Dedicated Store Comparison API (`GET /api/store-comparison`)
- **Backend Route (`backend/server.py`) & Data Service (`backend/data_service.py`):**
  - Supports validated optional query parameters:
    - `hour`: integer `0`–`23` (invalid integers or out-of-range values return HTTP `400`).
    - `category`: store category filter (e.g., `Electronics`).
    - `store_id`: POI filter (e.g., `POI_APPLE_02`).
    - `sort_by`: validated against `{strict_unique_visitors, catchment_unique_visitors, avg_dwell_time_sec, geofence_capture_pct, total_catchment_pings, store_name}` (invalid values return HTTP `400`).
    - `order`: `asc` or `desc` (invalid values return HTTP `400`).
  - **Consistent JSON Contract:** Returns `data_source`, `filters`, `count`, `summary` (`total_catchment_pings`, `total_geofence_pings`, `avg_geofence_capture_pct`, `peak_strict_store_id`, `peak_catchment_store_id`), and `stores[]` with both `strict_unique_visitors` and `catchment_unique_visitors`, exact count flags (`has_exact_strict_count`, `has_exact_catchment_count`), dwell reliability (`has_reliable_dwell`), ping-weighted `avg_dwell_time_sec`, `max_dwell_time_sec`, `geofence_capture_pct`, and `hourly_breakdown[]`.
- **Frontend Comparison Chart Integration (`frontend/src/api.js`, `frontend/src/components/StoreComparisonChart.jsx`):**
  - `fetchAllDashboardData` queries `/api/store-comparison` alongside the existing 6 endpoints (`summary`, `stores`, `catchments`, `gps-movements`, `hourly-visitors`, `store-overlap`) and feeds `StoreComparisonChart` via `storeComparisonRows` while retaining client-side derivation fallback if `/api/store-comparison` is mocked or partially unavailable.

---

## 3. API Endpoints Verified

| Endpoint | Purpose | Validated Behavior |
|---|---|---|
| `GET /api/health` | Service & Snowflake status check | HTTP `200` (`status: ok`) |
| `GET /api/stores` | Retail anchor POI metadata | HTTP `200`, `count: 10` |
| `GET /api/catchments` | 500m corridor buffer GeoJSON | HTTP `200`, `count: 10` |
| `GET /api/gps-movements` | Stratified GPS telemetry sample | HTTP `200` |
| `GET /api/hourly-visitors` | Store-hour visitor & dwell metrics | HTTP `200`, `count: 50` |
| `GET /api/store-overlap` | Store cannibalization / mobility overlap | HTTP `200`, `count: 45` (`STRICT_GEOFENCE`) |
| `GET /api/summary` | Corridor KPI aggregates & windows | HTTP `200` |
| `GET /api/store-comparison` *(New)* | Unified strict + catchment + dwell store comparison | HTTP `200` (`count: 10`), filtered `hour=10&sort_by=avg_dwell_time_sec` -> `200` (`count: 10`), invalid `hour=99` -> `400` |

---

## 4. Data Sources & Safety Separation
- **Live Snowflake Read-Only SQL Path:** Queries `GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS` and `GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION` (plus existing `FCT_HOURLY_STORE_OVERLAP` and `STG_CATCHMENT_MATCHES`) guarded by `query_snowflake_readonly()`.
- **Local Verification Mode Note:** Because `SNOWFLAKE_PASSWORD` is unset in the verification shell, runtime HTTP and browser checks executed using the automatic `local_fallback` pipeline (`data/processed/reference_hourly_visitors.csv`, `data/processed/gps_catchment_matches.csv`, `data/reference/retail_locations.csv`, `data/processed/store_catchments_500m.geojson`), while Snowflake `Decimal`/date handling and fallback transitions were tested explicitly via mocked `query_snowflake_readonly` unit tests (`test_snowflake_decimal_path_and_graceful_fallback`).

---

## 5. Architecture & Workflow
```
React Frontend (Vite + Kepler.gl Dark Basemap)
  ├── Control Sidebar (Strict Geofence / 500m Catchment, Hour, Category, POI, Layers)
  ├── KeplerMapPanel (5 Geospatial Layers via OpenFreeMap Dark)
  ├── StoreComparisonChart (Consumes /api/store-comparison with safe local fallback)
  ├── HourlyVisitorTrendChart (Compare Stores, Corridor Avg, Single Store Strict vs Catchment)
  └── Store-Pair Overlap & Hourly Store Activity Tables
        ▲
        │ HTTP JSON (GET only) via Vite /api proxy
        ▼
Python ThreadingHTTPServer (backend/server.py + backend/data_service.py)
  ├── Primary: Snowflake Read-Only Analytics Tables (SELECT/WITH guard)
  └── Fallback: Verified Local CSV & GeoJSON Corridor Outputs
```

---

## 6. Visual & Browser Verification (Headless Chrome CDP)
Executed against live Vite (`http://127.0.0.1:5173`) + live Python backend (`http://127.0.0.1:8000`) using headless Google Chrome with SwiftShader WebGL:
- **Desktop Top & Map Viewport (`1440x900`)**: Kepler.gl 5-layer OpenFreeMap Dark corridor map, 5 KPI cards, and sidebar rendered cleanly (`DASHBOARD_READY=true`, `CARTO_NET_HITS=0`, `CONSOLE_ERRORS=NONE`, `NET_ERRORS=NONE`).
- **Desktop Charts (`StoreComparisonChart` + `HourlyVisitorTrendChart`)**: Ranked comparison bars and 5-hour multi-store trend curves rendered cleanly (`overflowDesktop: false`).
- **Interactive Hour + Store Focus Filter (`Hour 10` + `Apple Store Retail`)**: Sidebar hour `10` selection highlighted the `10:00` amber dashed guide while preserving the full `09:00`–`13:00` Strict Geofence (`31 visitors`) vs 500m Catchment (`100 visitors`) curves and displaying store-specific dwell (`602.0s`) and pings (`8,157 / 381`).
- **Mobile Viewport (`390x844`)**: Verified zero horizontal overflow (`MOBILE_OVERFLOW=false`).

Visual verification captures saved in session scratch directory:
- `day3_desktop_top.png`
- `day3_desktop_charts.png`
- `day3_filtered_trend.png`
- `day3_mobile.png`

---

## 7. Test & Build Results

| Verification Suite | Command | Scope & Result |
|---|---|---|
| Full Python Unittest Suite | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | **110 / 110 passed (`OK`)** in `98.811s` (includes 6 new Day 3 tests in `tests/test_week3_day3_api.py`, zero skipped/failed) |
| Frontend Vitest Suite | `npm.cmd --prefix frontend test` | **4 / 4 files, 14 / 14 tests passed** in `35.47s` (`StoreComparisonChart.test.jsx` 3, `HourlyVisitorTrendChart.test.jsx` 4, `keplerConfig.test.js` 3, `App.test.jsx` 4) |
| Vite Production Build | `npm.cmd --prefix frontend run build` | Exited **0** in `2m 13s` (`dist/index.html`, `dist/assets/index-DveQQwta.css`, `dist/assets/index-CFg5AcmT.js`) |
| Whitespace & Diff Audit | `git diff --check` | Exited **0** cleanly |

---

## 8. Security Validation
- Source scan across `backend` and `frontend\src`: `SRC_SCAN_HITS=1`, solely the negative assertion `not.toContain('cartocdn.com')` in `frontend\src\test\keplerConfig.test.js:120`. Zero hardcoded credentials, passwords, or `.env` leaks.
- Production bundle scan (`frontend\dist` `.js`, `.css`, `.html`): `DIST_SECRET_HITS=0` (zero `SNOWFLAKE_PASSWORD`, `snowflakecomputing`, or AWS keys). Two `cartocdn.com` strings in the bundled vendor chunk originate from upstream `@kepler.gl` library defaults; live Chrome CDP network monitoring confirmed `CARTO_NET_HITS=0`.
- All Snowflake queries remain read-only (`SELECT`/`WITH` validation in `backend/snowflake_client.py`) and failed connections redact secrets safely.

---

## 9. Files Created & Modified (Safety Backup Preserved)
- **Safety Backup Created:** `backups/week3_day3_20261202_192223/`
- **Created:**
  - `frontend/src/components/HourlyVisitorTrendChart.jsx`
  - `frontend/src/test/HourlyVisitorTrendChart.test.jsx`
  - `tests/test_week3_day3_api.py`
  - `reports/WEEK3_DAY3_FINAL_REPORT.md`
- **Modified:**
  - `backend/data_service.py`
  - `backend/server.py`
  - `frontend/src/api.js`
  - `frontend/src/App.jsx`
  - `frontend/src/App.css`
  - `frontend/src/components/StoreComparisonChart.jsx`
  - `frontend/src/test/App.test.jsx`
- **Preserved Unmodified:** Week 1 data pipeline (`src/`), Week 2 PySpark/dbt/SQL models (`dbt_geopulse/`, `sql/`, `data/`), Week 3 Day 1 & Day 2 reports, `keplerConfig.js`, `KeplerMapPanel.jsx`, and `store.js`.

---

## 10. Known Limitations & Final Status
- **Live Snowflake Runtime:** `SNOWFLAKE_PASSWORD` is unset in this environment; live Snowflake query execution was verified through schema-faithful mocked `Decimal`/date integration tests and local CSV fallback (`local_fallback`), while keeping suspended cloud warehouses untouched.
- **Observation Window Depth:** Underlying corridor datasets span `5` continuous hours (`09:00`–`13:59 UTC`) on `2026-11-12` (`10` stores, `100` synthetic devices); multi-day / missing-hour gap rendering was additionally verified via unit tests.
- **Week 3 Day 3 Completion Status:** **Completed & Verified** cleanly across backend API, React UI, test suites, production build, Chrome CDP visual inspection, and security scans (left uncommitted locally per user instructions).
