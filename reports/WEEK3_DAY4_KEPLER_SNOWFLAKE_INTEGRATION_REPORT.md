# GeoPulse Retail Mobility Analytics — Week 3 Day 4 Report
## Kepler.gl Integration & Snowflake Data Connectivity Audit

## 1. Executive Classification
**Overall Day 4 Status:** **PARTIALLY COMPLETED – implementation works cleanly and all automated, API, filter, build, and headless browser checks pass, while live Snowflake execution is blocked because `SNOWFLAKE_PASSWORD` is unset in this runtime environment.**

No live Snowflake query results are fabricated or inferred; end-to-end runtime data in the verification session ran via the automatic `local_fallback` path, while parameterized read-only Snowflake queries (`TO_DATE`, `Decimal`, `date` normalization) were verified using schema-faithful mocked integration tests.

---

## 2. Implementation Completed (Without Rebuilding Existing Features)

1. **Snowflake Provenance & Non-Secret Diagnostics (`backend/snowflake_client.py`):**
   - Preserved strict read-only SQL validation (`SELECT` / `WITH` prefix check + write-keyword blocklist), regex secret redaction (`redact_sensitive_text`), and `Decimal`/`date` JSON normalization (`normalize_db_value`).
   - Added non-secret metadata fields to `get_snowflake_status()`: `account_configured`, `schema_analytics`, and `retrieval_timestamp_utc`. Zero credentials or passwords are ever exposed.
2. **End-to-End Date Filtering & Retrieval Timestamps (`backend/server.py`, `backend/data_service.py`):**
   - Added strict `_parse_date_param(query, "date")` (`YYYY-MM-DD`, returning HTTP `400` on malformed or injection inputs).
   - Added parameterized Snowflake SQL (`VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')`) and matching local CSV fallback filters (`visit_date`) across `/api/gps-movements`, `/api/hourly-visitors`, `/api/store-overlap`, `/api/store-comparison`, and `/api/summary`.
   - Added `retrieved_at_utc` provenance timestamps across API responses alongside `data_source` (`snowflake` vs `local_fallback`) and `table`/`tables`.
3. **Interactive Date Filter UI Integration (`frontend/src/api.js`, `frontend/src/App.jsx`):**
   - Added `Observation Date (UTC)` (`#date-select`) alongside existing `Observation Hour (UTC)`, `Store Category`, `Store / POI`, and `Strict Geofence` / `500m Catchment` controls without duplicating existing filters.
   - Wired `selectedDate` through `fetchAllDashboardData`, `resetFilters()`, active filter detection, and `.map-meta-chip` context badges so date, hour, and store filters update Kepler.gl map layers, KPI cards, `StoreComparisonChart`, `HourlyVisitorTrendChart`, and both analytics tables simultaneously.
4. **Week 3 Day 4 Tests & Regression Updates (`tests/test_week3_day4_snowflake_filters.py`, `frontend/src/test/App.test.jsx`):**
   - Added unit coverage for date validation (`400`), valid/non-existent date filtering, non-secret diagnostics, read-only SQL parameterization (`TO_DATE(%s, 'YYYY-MM-DD')`), secret redaction, and React `#date-select` filter API calls.

---

## 3. Files Modified & Created

- **Safety Backup Created:** `backups/week3_day4_20261202_204413/`
- **Created:**
  - `tests/test_week3_day4_snowflake_filters.py`
  - `reports/WEEK3_DAY4_KEPLER_SNOWFLAKE_INTEGRATION_REPORT.md`
- **Modified:**
  - `backend/snowflake_client.py`
  - `backend/server.py`
  - `backend/data_service.py`
  - `frontend/src/api.js`
  - `frontend/src/App.jsx`
  - `frontend/src/test/App.test.jsx`
- **Preserved Unmodified:** Week 1 data pipeline (`src/`), Week 2 PySpark & dbt SQL models (`dbt_geopulse/`, `sql/`), all reference/processed datasets (`data/`), `frontend/src/keplerConfig.js`, `frontend/src/components/KeplerMapPanel.jsx`, `StoreComparisonChart.jsx`, and `HourlyVisitorTrendChart.jsx`.

---

## 4. Snowflake Connection Status & Source Tables Inspected

- **Runtime Check (`get_snowflake_status()`):**
  ```json
  {
    "connector_installed": true,
    "password_configured": false,
    "account_configured": true,
    "database": "GEOPULSE_DB",
    "warehouse": "COMPUTE_WH",
    "schema_analytics": "ANALYTICS"
  }
  ```
- **Reason Live Execution Is Blocked:** `.env` does not exist on disk and `SNOWFLAKE_PASSWORD` is unset in the OS/process environment. Suspended Snowflake warehouses were intentionally not altered or resumed without credentials.
- **Snowflake & Local Tables/Sources Used:**
  - **GPS & Multi-Store Telemetry:** `GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES` (fallback: `data/processed/gps_catchment_matches.csv`)
  - **Hourly Visitor Metrics:** `GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS` (fallback: `data/processed/reference_hourly_visitors.csv`)
  - **Store-to-Store Overlap:** `GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION` (period) & `GEOPULSE_DB.ANALYTICS.FCT_HOURLY_STORE_OVERLAP` (hourly; fallback: computed deterministically from `gps_catchment_matches.csv`)
  - **Store Locations & 500m Catchment Polygons:** `data/reference/retail_locations.csv` (10 POIs) and `data/processed/store_catchments_500m.geojson` (10 UTM 18N 500m polygon rings).

---

## 5. Kepler.gl Layers & Interactive Filters Verified

All **5 Kepler.gl layers** in `frontend/src/keplerConfig.js` and `KeplerMapPanel.jsx` remain intact over the OpenFreeMap Dark basemap (`CARTO_NET_HITS=0` in Chrome checks):
1. `layer_gps_movements` (`gps_movements`) — GPS Device Movement points
2. `layer_store_locations` (`store_locations`) — 10 Herald Square POI markers
3. `layer_catchment_areas` (`catchment_areas`) — 500m buffer GeoJSON polygons
4. `layer_hourly_activity` (`hourly_activity`) — Proportional hourly geofence activity halos (`sqrt` scale)
5. `layer_store_overlap` (`store_overlap`) — Store-to-store overlap arcs (`shared_count_metric`)

Interactive filters verified end-to-end:
- **Classification Toggle:** `Strict Geofence` vs `500m Catchment`
- **Observation Date (`#date-select`):** `2026-11-12` (validates `YYYY-MM-DD`, updates APIs + map badge)
- **Observation Hour (`#hour-select`):** `09`–`13 UTC` (updates APIs, `HOUR 10:00 DEVICES: 96`, comparison chart, and trend chart active-hour guide)
- **Store Category (`#category-select`) & Store/POI (`#store-select`):** Reactive filtering across all 5 Kepler layers, charts, and tables.

---

## 6. Verification & Exit Codes Recorded

| Check | Command | Exit Code | Result Summary |
|---|---|---|---|
| **A. Python Suite** | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | `0` (`PYTHON_EXIT=0`) | **114 / 114 tests passed (`OK`)** in `85.745s` (`0` failed, `0` skipped) |
| **B. Frontend Vitest** | `npm.cmd --prefix frontend test` | `0` (`VITEST_EXIT=0`) | **4 / 4 files, 14 / 14 tests passed** in `61.19s` |
| **C. Vite Build** | `npm.cmd --prefix frontend run build` | `0` (`BUILD_EXIT=0`) | Built cleanly in `2m 33s` (`5644` modules transformed) |
| **D. API Endpoints** | `node verify_day4_cdp.mjs` (`/api/*`) | `0` (`CDP_EXIT=0`) | HTTP `200` on all `8` valid endpoints (`ts=true`); HTTP `400` on invalid `?date=2026-99-99` |
| **E. Filter Checks** | `App.test.jsx` + `test_week3_day4_snowflake_filters.py` + Chrome CDP | `0` | Verified Date (`2026-11-12`), Hour (`10`), Category, Store filters update DOM & API calls |
| **F. Browser CDP** | `verify_day4_cdp.mjs` (Headless Chrome SwiftShader) | `0` (`CDP_EXIT=0`) | `DASHBOARD_READY=true`, `CONSOLE_ERRORS=NONE`, `NET_ERRORS=NONE`, `overflow=false` |
| **G. Git Diff & Security** | `git diff --check` + secret scan | `0` (`DIFF_CHECK_EXIT=0`) | Zero whitespace/patch issues; `SRC_SECRET_HITS=0` |

---

## 7. Safe Instructions to Complete Live Snowflake Verification

1. Set Snowflake credentials in a local untracked `.env` file or PowerShell session (never commit credentials):
   ```powershell
   $env:SNOWFLAKE_ACCOUNT = "<your_account>"
   $env:SNOWFLAKE_USER = "<your_user>"
   $env:SNOWFLAKE_PASSWORD = "<your_password>"
   $env:SNOWFLAKE_WAREHOUSE = "COMPUTE_WH"
   $env:SNOWFLAKE_DATABASE = "GEOPULSE_DB"
   ```
2. Start the backend server (`python -m backend.server`) and confirm `GET http://127.0.0.1:8000/api/health` shows `"password_configured": true`.
3. Verify `GET http://127.0.0.1:8000/api/summary?classification=STRICT_GEOFENCE&date=2026-11-12` returns `"data_source": "snowflake"` with a populated `retrieved_at_utc` timestamp, and confirm the UI badge reads **`Live Snowflake`**.

---

## 8. Remaining Limitations
- Live Snowflake runtime queries remain blocked without `SNOWFLAKE_PASSWORD`.
- Store coordinates (`retail_locations.csv`) and 500m polygon rings (`store_catchments_500m.geojson`) are served from verified local geospatial artifacts because raw GeoJSON polygons are not stored as a separate Snowflake table.
- Current telemetry in sample/baseline datasets covers one observation date (`2026-11-12`, hours `09`–`13 UTC`).
