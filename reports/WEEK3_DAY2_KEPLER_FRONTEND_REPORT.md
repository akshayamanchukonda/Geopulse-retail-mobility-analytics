# GeoPulse Retail Mobility Analytics
## Week 3 Day 2 — Kepler.gl React Frontend Integration

**Date:** 2026-11-28  
**Repository:** `Geopulse-retail-mobility-analytics`  
**Branch:** `main`  
**Base Commit:** `9a27d8a`

---

## 1. Objective

Build an interactive geospatial dashboard using **React 18 + Kepler.gl 3.2.0** that visualizes the GeoPulse Herald Square mobility analytics data — GPS device movements, store locations, 500m catchment polygons, hourly visitor activity, and pairwise store cannibalization overlap — served through a lightweight Python API backend that connects to live Snowflake analytics tables or falls back gracefully to verified local CSV/GeoJSON outputs.

> **Important:** This dashboard visualizes mobility-based cannibalization indicators. Shared device presence within catchment zones or geofences indicates potential competitive proximity, **not** proven lost sales or revenue cannibalization.

---

## 2. Architecture

```text
┌────────────────────────────────────────────────────────────────────┐
│  Browser (http://localhost:5173)                                   │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  React 18.3.1 + Redux 4.2.1 + Kepler.gl 3.2.0              │  │
│  │  ┌──────────────┐  ┌───────────────────────────────────────┐│  │
│  │  │ Control Panel │  │ Kepler.gl Map (CARTO Dark Matter)    ││  │
│  │  │ ─ Classification│ │ 5 Layers: GPS, Stores, Catchments, ││  │
│  │  │ ─ Hour filter  │ │            Hourly, Overlap Arcs     ││  │
│  │  │ ─ Category     │ │ ResizeObserver + Error Boundary      ││  │
│  │  │ ─ Store/POI    │ └───────────────────────────────────────┘│  │
│  │  │ ─ Layer toggles│                                          │  │
│  │  └──────────────┘  ┌──────────┐  ┌──────────┐               │  │
│  │  5 KPI Cards       │ Overlap  │  │ Hourly   │               │  │
│  │  Live/Fallback     │ Table    │  │ Activity │               │  │
│  │  Badge             │          │  │ Table    │               │  │
│  │                    └──────────┘  └──────────┘               │  │
│  └──────────────────────────────────────────────────────────────┘  │
│       │ Vite proxy: /api/* → http://127.0.0.1:8000                │
└───────┼───────────────────────────────────────────────────────────┘
        ▼
┌────────────────────────────────────────────────────────────────────┐
│  Python API Backend (http://127.0.0.1:8000)                       │
│  ThreadingHTTPServer · JSON · CORS · Zero external dependencies   │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │  server.py → route_api_request()  (7 endpoints)           │    │
│  │  data_service.py → Single-pass CSV cache + Snowflake live │    │
│  │  snowflake_client.py → Read-only SQL guard (is_read_only) │    │
│  └────────────────────────────────────────────────────────────┘    │
│       │ Live: Snowflake SELECT                                    │
│       │ Fallback: Local CSV/GeoJSON                               │
└───────┼───────────────────────────────────────────────────────────┘
        ▼
┌────────────────────────────────────────────────────────────────────┐
│  Data Sources                                                      │
│  ├── Snowflake (GEOPULSE_DB)                                      │
│  │   ├── STAGING.STG_CATCHMENT_MATCHES (view)                     │
│  │   ├── ANALYTICS.MART_HOURLY_STORE_VISITORS (table)             │
│  │   ├── ANALYTICS.FCT_STORE_CANNIBALIZATION (table, 90 rows)     │
│  │   └── ANALYTICS.FCT_HOURLY_STORE_OVERLAP (table, 437 rows)    │
│  └── Local Fallback (always available)                            │
│      ├── data/processed/gps_catchment_matches.csv (301,965 rows)  │
│      ├── data/reference/retail_locations.csv (10 POIs)            │
│      ├── data/processed/store_catchments_500m.geojson (10 polys)  │
│      └── data/processed/reference_hourly_visitors.csv (50 rows)   │
└────────────────────────────────────────────────────────────────────┘
```

### Technology Stack

| Component | Technology | Version |
|---|---|---|
| Map Engine | Kepler.gl | 3.2.0 (stable) |
| Frontend Framework | React | 18.3.1 |
| State Management | Redux + react-redux | 4.2.1 / 8.1.3 |
| Styling | styled-components + custom dark navy CSS | 6.1.8 |
| Basemap Tiles | OpenFreeMap Dark (`https://tiles.openfreemap.org/styles/dark`) | Free vector tiles (no API key required; OpenFreeMap Liberty secondary style configured) |
| Build Tool | Vite | 5.4.21 |
| Frontend Tests | Vitest + Testing Library | 2.1.8 / 16.1.0 |
| API Server | Python `ThreadingHTTPServer` | stdlib (0 deps) |
| Cloud Database | Snowflake | Live `GEOPULSE_DB` |
| Map Renderer | MapLibre GL | 3.6.2 |

---

## 3. API Endpoints

The backend exposes 7 JSON REST endpoints on `http://127.0.0.1:8000`:

| Endpoint | Method | Parameters | Description |
|---|---|---|---|
| `/api/health` | GET | — | Service health check; Snowflake connectivity diagnostics (never exposes secrets) |
| `/api/stores` | GET | — | 10 Herald Square retail POIs with coordinates, geofence radius, dwell parameters |
| `/api/catchments` | GET | — | 10 × 500m catchment area GeoJSON polygons |
| `/api/gps-movements` | GET | `hour`, `poi_id`, `limit` | GPS telemetry pings (stride-sampled ≤15,000 for map performance) |
| `/api/hourly-visitors` | GET | `hour`, `store_id` | Per-store hourly visitor counts (from `mart_hourly_store_visitors`) |
| `/api/store-overlap` | GET | `classification`, `hour` | Pairwise store cannibalization overlap — period-level from `fct_store_cannibalization` or hourly from `fct_hourly_store_overlap` |
| `/api/summary` | GET | `classification`, `hour` | Aggregated KPI metrics: device count, multi-store %, overlap pair count, hourly slice |

### Data Source Attribution

Every API response includes a `data_source` field:
- `"snowflake"` — Live query against `GEOPULSE_DB` Snowflake tables
- `"local_fallback"` — Verified local CSV/GeoJSON with `fallback_reason` explaining why Snowflake was unavailable
- `"local_reference"` / `"local_processed"` — Static reference data always served locally

### Security & Error Handling Design

- **SQL Injection Guard:** `is_read_only_sql()` regex rejects any `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `MERGE`, `COPY`, `PUT`, `GRANT`, `REVOKE` keywords.
- **Snowflake Type & JSON Serialization Guard:** `normalize_db_value()` (`backend/snowflake_client.py`) and `sanitize_json_value()` (`backend/server.py`) convert `decimal.Decimal`, `datetime.date`, `datetime.datetime`, `bytes`, and non-finite `float` (`NaN`/`Inf`) into strict RFC-compliant JSON (`allow_nan=False`).
- **Safe Terminal Error Logging:** `redact_sensitive_text()` scrubs passwords, tokens, and private keys before logging tracebacks to `stderr` or returning sanitized HTTP 500 error details.
- **No Credentials in Frontend:** `SNOWFLAKE_PASSWORD` is read server-side from environment variable only. `get_snowflake_status()` returns non-secret diagnostics (`connector_installed`, `password_configured`, `database`, `warehouse`) and **never** returns user credentials or passwords.
- **Build Output Scan:** `dist/assets/*.js` grep for `SNOWFLAKE_PASSWORD` or Snowflake account/user identifiers returned **zero matches**.
- **CORS Headers:** `Access-Control-Allow-Origin: *` for local development.

---

## 3.1 Root Cause Diagnosed & Fixes Applied

When running locally against live Snowflake (`SNOWFLAKE_PASSWORD` configured), `/api/gps-movements` previously failed with HTTP 500 `{"error": "Internal API error"}` and caused the React dashboard to show `"Backend Connection Error: Internal API error"`:

1. **Root Cause (`Decimal` JSON Serialization Failure):** `stg_catchment_matches.sql` casts coordinates as `LAT::NUMBER(10, 6)` and `LONG::NUMBER(10, 6)`, and the Week 3 marts use `ROUND(..., 2)`. `snowflake-connector-python` returns these columns as Python `decimal.Decimal` objects (and date columns as `datetime.date`). Calling `json.dumps(payload)` directly in `backend/server.py` raised `TypeError: Object of type Decimal is not JSON serializable`, which `do_GET()` caught silently and turned into `{"error": "Internal API error"}`.
2. **Backend Fixes:**
   - Normalized `Decimal`, `date`, `datetime`, `bytes`, and non-finite floats in both `backend/snowflake_client.py` (`normalize_db_value`) and `backend/server.py` (`sanitize_json_value` with `allow_nan=False`).
   - Cast `LATITUDE::FLOAT` and `LONGITUDE::FLOAT`, added balanced multi-hour sampling on unfiltered `/api/gps-movements`, added `.strip()` + coordinate checks on join IDs, and implemented live Snowflake summary queries (`_fetch_snowflake_summary`) in `backend/data_service.py` so `/api/summary` does not mix local CSV metrics when Snowflake is live.
   - Added `client_session_keep_alive: False` in `snowflake_client.py` (aligned with `dbt_geopulse/profiles.yml`), aligned `get_snowflake_status()` defaults (`GEOPULSE_DB`, `COMPUTE_WH`) without exposing user credentials, and added `redact_sensitive_text()` + safe traceback logging in `server.py`.
3. **Frontend Resilience Fixes:**
   - Updated `frontend/src/api.js` from `Promise.all` to `Promise.allSettled`, preserving working layers/KPIs and surfacing a specific partial error banner (`/<endpoint>: <server error>`) when an individual endpoint fails instead of failing the whole dashboard.
   - Updated `frontend/src/App.jsx`, `frontend/src/components/KeplerMapPanel.jsx`, and `frontend/src/App.css` with cleaner empty-filter messaging and data-source attribution order.

---

## 4. Frontend Dashboard Features

### 4.1 Five Interactive Map Layers (Ordered Top → Bottom via `layerOrder`)

| Z-Order | Layer | Type | Dataset ID | Kepler.gl Config | Visual Channel |
|---|---|---|---|---|---|
| 1 (Top) | **B. Store Locations (10 POIs)** | `point` | `store_locations` | Emerald (#10b981), radius 9, crisp light stroke, opacity 0.98 | — |
| 2 | **E. Store Mobility Overlap** | `arc` | `store_overlap` | Coral-rose (#f43f5e / #fb7185 / #fbbf24), thickness 2.5, range [1.5, 6.5], opacity 0.85 | Size = `shared_count_metric` (linear scale) |
| 3 | **D. Hourly Visitor Activity** | `point` | `hourly_activity` | Amber (#f59e0b), radius 22, range [12, 34], yellow stroke, opacity 0.36 | Size = `geofence_unique_visitors` (sqrt scale) |
| 4 | **A. GPS Device Movement** | `point` | `gps_movements` | Cyan (#22d3ee), radius 3.5, opacity 0.65 | — |
| 5 (Bottom) | **C. 500m Catchment Areas** | `geojson` | `catchment_areas` | Sky blue (#38bdf8) outline rings (`filled: false`, `strokeOpacity: 0.42`, `thickness: 1`) so underlying street labels stay clear | — |

### 4.2 UI & Basemap Redesign (2026-11-29)

- **CARTO API-Key Removal & OpenFreeMap Integration:** Replaced CARTO tile URLs (`basemaps.cartocdn.com`) in `frontend/src/store.js`, `frontend/src/keplerConfig.js`, and `frontend/src/components/KeplerMapPanel.jsx` with **OpenFreeMap Dark** (`https://tiles.openfreemap.org/styles/dark`, secondary `https://tiles.openfreemap.org/styles/liberty`), setting `mapStylesReplaceDefault: true` so Kepler.gl never loads default CARTO or Mapbox styles.
- **MapLibre CSS & Attribution:** Imported `maplibre-gl/dist/maplibre-gl.css` in `frontend/src/main.jsx` and rendered explicit visible map attribution (`OpenFreeMap · OpenMapTiles · © OpenStreetMap`) inside `KeplerMapPanel.jsx`.
- **Dashboard Visual Polish:** Redesigned `frontend/src/App.jsx`, `frontend/src/App.css`, and `frontend/index.html` with a layered dark-navy/slate palette (`#060b16` / `#0d1526`), inline SVG brand & KPI icons, tabular numerals, `Strict Geofence` vs `500m Catchment` segmented controls, filter reset button, shape-coded layer swatches, subtle row-hover tables, inline SVG favicon (eliminating `/favicon.ico` 404), and zero-overflow responsive mobile rules.

### 4.2 Dashboard Controls

- **Population Classification Toggle:** `STRICT_GEOFENCE` (physical boundary entries) vs. `CATCHMENT` (500m proximity buffer)
- **Hour Filter:** Dropdown for hours 09–13 UTC or "All Available Hours"
- **Store Category Filter:** "All Categories" or specific category (Department Store, Electronics, etc.)
- **Store/POI Filter:** Individual store selection from filtered category
- **Layer Visibility Toggles:** Checkbox per layer with color-coded legend dots
- **Refresh Button:** Manual data reload

### 4.3 KPI Cards (5)

1. **Unique Devices (Visitors):** Deduplicated mobile device count
2. **Retail Stores (POIs):** Filtered store count
3. **GPS Observations (Pings):** Total catchment observations + strict geofence hits
4. **Network Multi-Store Overlap:** `network_multi_store_pct` with average stores/device
5. **Hourly Devices:** Dynamic card showing selected hour's unique device count per classification

### 4.4 Data Tables

1. **Top Store-Pair Overlap:** Top 8 pairs by shared devices with directional % and Jaccard %
2. **Hourly Store Activity:** Top 10 rows showing strict visitors, catchment visitors, and ping counts

### 4.5 Analytical Disclaimers (Always Visible)

- **Catchment ≠ Store Visit:** 500m polygons capture corridor proximity, not confirmed building entry.
- **Mobility Overlap ≠ Lost Sales:** Shared devices reflect foot-traffic co-occurrence, not revenue transfer.
- **Synthetic Data:** Simulated mobility trajectories for analytics R&D.

### 4.6 Map Configuration

- **Center:** 40.7503°N, 73.9883°W (Herald Square, Manhattan)
- **Zoom:** 15.2 (block-level)
- **Pitch:** 35° (mild 3D perspective)
- **Basemap:** OpenFreeMap Dark (`https://tiles.openfreemap.org/styles/dark`, free public vector tiles, no API key required; MapLibre GL 3.6.2 renderer)
- **Tooltips:** Configured per dataset with relevant fields (device ID, timestamps, store names, overlap metrics)

---

## 5. Data Flow & Classification Separation

### STRICT_GEOFENCE vs. CATCHMENT Populations

The frontend maintains strict separation between the two visit classifications:

1. **API Level:** `classification` parameter on `/api/store-overlap` and `/api/summary` endpoints filters Snowflake queries or local cache lookups by `visit_classification`.
2. **Backend Cache:** `_load_local_gps_and_overlap_cache()` builds separate `store_devs`, `dev_stores`, and `hr_store_devs` dictionaries keyed by classification.
3. **Frontend State:** `classification` React state drives API refetch; `selectedHour` drives the hourly overlap granularity.
4. **KPI Accuracy:** `hr_cls_devs` dictionary ensures `selected_hour_unique_devices` returns the correct count per classification (e.g., hour 10 → 96 devices for STRICT_GEOFENCE, 100 for CATCHMENT).

### Coordinate Validation

All data passes through `isValidCoordinate()` validation before being sent to Kepler.gl:
- Guards against `null`, `undefined`, empty strings, `NaN`, and `Infinity`
- WGS-84 bounds check: latitude ∈ [−90, 90], longitude ∈ [−180, 180]
- **Bug Fix Applied:** `Number(null) === 0` in JavaScript passes latitude bounds; fixed by adding explicit null/undefined/empty-string guards before `Number()` coercion

---

## 6. Test Results

### 6.1 Frontend Tests (Vitest)

| Test File | Tests | Status |
|---|---|---|
| `frontend/src/test/keplerConfig.test.js` | 3 | **3/3 PASS** |
| `frontend/src/test/App.test.jsx` | 4 | **4/4 PASS** |
| **Total** | **7** | **7/7 PASS** (25.99s) |

**Tests cover:**
- Coordinate validation (valid, invalid, null/undefined edge cases)
- Dataset builder output structure (5 datasets, config version, layer count)
- Empty data handling (zero-length arrays produce no datasets)
- Dashboard rendering with mocked API + KeplerGl component
- Classification filter switching triggers data refetch
- Error banner display when backend is unreachable
- Partial endpoint failure resilience (e.g., `/api/gps-movements` HTTP 500 keeps KPIs, map, and working endpoints visible while naming the failed endpoint)

### 6.2 Production Build

| Metric | Result |
|---|---|
| **Command** | `npm.cmd run build` (Vite 5.4.21) |
| **Exit Code** | **0** |
| **Modules Transformed** | 5,635 |
| **JS Output** | `dist/assets/index-BdgEBjjV.js` — 11,750.81 kB (gzip 3,075.71 kB) |
| **CSS Output** | `dist/assets/index-Bhydzk4W.css` — 4.48 kB (gzip 1.49 kB) |
| **Secret Scan** | **0** matches for `SNOWFLAKE_PASSWORD` / Snowflake account or user strings in `dist/assets/*.js` |

> **Note:** Large JS bundle size is expected due to Kepler.gl + deck.gl + MapLibre GL dependencies. `assert` and `events` module externalization warnings are benign (Kepler.gl internal imports).

### 6.3 Python API Tests

| Test File | Tests | Status |
|---|---|---|
| `tests/test_week3_day2_api.py` | 15 | **15/15 PASS** |

**Tests cover:**
- Health endpoint response structure
- Stores endpoint (10 POIs, valid coordinates)
- Catchments endpoint (10 GeoJSON features)
- GPS movements endpoint (coordinate bounds, sampling, fallback)
- Hourly visitors endpoint (hour/store filtering)
- Store overlap endpoint (`STRICT_GEOFENCE` and `CATCHMENT` classification)
- Summary endpoint with hour filter (correct device counts per classification)
- SQL injection guard (`is_read_only_sql` rejects write queries)
- Coordinate validation edge cases (`NaN`, `None`, booleans, out-of-bounds)
- Snowflake `Decimal` / `date` / `datetime` / `NaN` sanitization and redaction (`redact_sensitive_text`)
- Mocked live-Snowflake HTTP serialization regression check (`test_snowflake_decimal_rows_serialize_cleanly_over_http`) and all analytics live paths (`test_snowflake_live_path_all_analytics_endpoints`)

### 6.4 Full Python Regression Suite

| Scope | Tests | Status |
|---|---|---|
| Week 1 + Week 2 (74 tests) | 74 | **74/74 PASS** |
| Week 3 Day 1 (15 tests) | 15 | **15/15 PASS** |
| Week 3 Day 2 API (15 tests) | 15 | **15/15 PASS** |
| **Total** | **104** | **104/104 PASS** (62.856s) |

### 6.5 Live Server Verification

| Check | Method | Result |
|---|---|---|
| Updated Backend HTTP (`GEOPULSE_API_PORT=8011`) | `python -m backend.server` + `Invoke-RestMethod` | All 7 routes HTTP 200: `/api/health`, `/api/stores` (10), `/api/catchments` (10), `/api/gps-movements?limit=10` (10, `local_fallback`), `/api/hourly-visitors?hour=10` (10), `/api/store-overlap` (`45` strict `84.85%` Jaccard / `45` catchment `100.0%`), `/api/summary` (`100` devices, `96` strict hour 10), bad param `/api/hourly-visitors?hour=bad` → HTTP `400` |
| Snowflake live connection from agent shell | `SNOWFLAKE_PASSWORD` unset in agent shell | **Not directly executed live** in agent shell (verified via mocked `Decimal`/`date` Snowflake connector responses + HTTP round-trip tests; user must restart backend terminal with `$env:SNOWFLAKE_PASSWORD` set) |
| Vite dev HTML + Chrome Headless CDP Visual Inspection (`http://localhost:5173/`) | `chrome.exe --headless=new --use-gl=angle --use-angle=swiftshader` + CDP | Desktop `1440x1080` (`scrollWidth=1425`, zero overflow) & mobile `430x900` (`scrollWidth=430`, zero overflow) screenshots verified: OpenFreeMap Dark tiles/streets/buildings rendered cleanly, all 5 analytical layers visible, interactive `500m Catchment` + Hour `10:00` filter verified (`hourKpi=100`), `CONSOLE_ERRORS: NONE`, `NET_ERRORS: NONE`, zero `CARTO API KEY` text |

---

## 7. Installation & Startup

### Prerequisites

- Python 3.11+ with `.venv` virtual environment (existing project setup)
- Node.js 18+ and npm

### Backend Startup

```bash
cd Geopulse-retail-mobility-analytics
.venv\Scripts\python.exe -m backend.server
# → GeoPulse API listening on http://127.0.0.1:8000
```

### Frontend Installation & Startup

```bash
cd frontend
npm install --legacy-peer-deps    # ~1,185 packages, first time only
npm run dev
# → http://localhost:5173/
```

Open `http://localhost:5173/` in a WebGL-capable browser.

### Optional: Live Snowflake Connection

Set the `SNOWFLAKE_PASSWORD` environment variable before starting the backend:

```powershell
$env:SNOWFLAKE_PASSWORD = "<your-password>"
.venv\Scripts\python.exe -m backend.server
```

The dashboard header badge will switch from **"Local Sample Fallback"** to **"Live Snowflake"** when connected.

### Production Build

```bash
cd frontend
npm run build        # → dist/
npm run preview      # Preview production build locally
```

---

## 8. Known Limitations

1. **Large JS Bundle (~3 MB gzip):** Kepler.gl + deck.gl + MapLibre GL produce a large client-side bundle. Consider code-splitting or lazy loading for production deployment.
2. **No Mapbox Token Required:** Uses free CARTO Dark Matter basemap tiles. No Mapbox API key needed.
3. **GPS Sampling:** 301,965 raw pings are stride-sampled to ≤15,000 records for smooth Kepler.gl rendering. All strict geofence pings are retained; every 50th catchment ping is included.
4. **Single-Day Coverage:** Baseline dataset covers 2026-11-12 (09:00–13:59 UTC). Multi-day trend analysis requires wider date ranges.
5. **Catchment Saturation:** A 500m radius in Herald Square yields 100% overlap across all 45 store pairs in CATCHMENT mode. Use STRICT_GEOFENCE for meaningful differentiation.
6. **Browser Visual Verification:** Verified programmatically and visually via headless Chrome (`--use-gl=angle --use-angle=swiftshader`) with CDP screenshot inspection (`1440x1080` desktop & `430x900` mobile); manual inspection in your interactive desktop Chrome/Edge browser is recommended for interactive WebGL pan/zoom/tooltip hover testing.

---

## 9. Files Created (Day 2)

### Backend (4 files)

| File | Purpose |
|---|---|
| `backend/__init__.py` | Python package initializer |
| `backend/snowflake_client.py` | Read-only Snowflake connector with SQL injection guard |
| `backend/data_service.py` | Data service layer: single-pass CSV cache, Snowflake live query, local fallback |
| `backend/server.py` | `ThreadingHTTPServer` JSON API with CORS, 7 endpoints |

### Frontend (12 files)

| File | Purpose |
|---|---|
| `frontend/package.json` | npm dependencies: Kepler.gl 3.2.0, React 18.3.1, Vite 5, vitest |
| `frontend/package-lock.json` | Deterministic dependency lockfile |
| `frontend/vite.config.js` | Vite config with `/api` proxy to backend, jsdom test env |
| `frontend/index.html` | HTML entry point |
| `frontend/.gitignore` | Ignores `node_modules/`, `dist/`, `.env` |
| `frontend/src/main.jsx` | React root with Redux Provider |
| `frontend/src/store.js` | Redux store with Kepler.gl reducer, CARTO Dark Matter basemap |
| `frontend/src/api.js` | `fetchAllDashboardData()` — parallel fetch of all 6 data endpoints |
| `frontend/src/keplerConfig.js` | Coordinate validation, filter helpers, 5-layer Kepler.gl config builder |
| `frontend/src/App.jsx` | Full dashboard: header, KPI cards, sidebar filters, map panel, data tables |
| `frontend/src/App.css` | Professional dark-theme dashboard CSS (341 lines) |
| `frontend/src/components/KeplerMapPanel.jsx` | Kepler.gl wrapper with ResizeObserver, WebGL error boundary, `addDataToMap` |

### Frontend Tests (3 files)

| File | Purpose |
|---|---|
| `frontend/src/test/setupTests.js` | jest-dom setup for Vitest |
| `frontend/src/test/keplerConfig.test.js` | 3 tests: coordinate validation, dataset builder, empty data |
| `frontend/src/test/App.test.jsx` | 3 tests: dashboard render, filter switching, error banner |

### Python Tests (1 file)

| File | Purpose |
|---|---|
| `tests/test_week3_day2_api.py` | 12 API endpoint and security tests |

### Report (1 file)

| File | Purpose |
|---|---|
| `reports/WEEK3_DAY2_KEPLER_FRONTEND_REPORT.md` | This report |

### Safety Backup

| Directory | Contents |
|---|---|
| `backups/week3_day2_20261128_220403/` | `.env.example`, `.gitignore`, `requirements.txt`, `settings.py`, `initial_git_status.txt`, `initial_head.txt` |
| `backups/week3_day2_fix_20261128_231730/` | Pre-fix snapshots of `backend/`, `frontend/vite.config.js`, `frontend/src/`, `tests/test_week3_day2_api.py`, and `WEEK3_DAY2_KEPLER_FRONTEND_REPORT.md` |
| `backups/week3_day2_basemap_20261128_233812/` | Pre-basemap snapshot of `frontend/src/` and `WEEK3_DAY2_KEPLER_FRONTEND_REPORT.md` |
| `backups/week3_day2_redesign_20261129_222034/` | Pre-redesign snapshot of `frontend/src/`, `frontend/index.html`, and `WEEK3_DAY2_KEPLER_FRONTEND_REPORT.md` |

**Total Day 2 Files:** 21 new files + 1 report + 2 safety backup directories

---

## 10. Week 1, Week 2 & Day 1 Preservation

### Verification

- **Week 1 & Week 2:** 74 existing Python tests pass (unchanged).
- **Week 3 Day 1:** All 14 files verified untouched:
  - 4 SQL models (`int_device_store_visits.sql`, `int_store_pair_overlap.sql`, `fct_store_cannibalization.sql`, `fct_hourly_store_overlap.sql`)
  - 6 custom SQL tests (`assert_*.sql`)
  - 2 modified YAML files (`intermediate_schema.yml`, `mart_schema.yml`)
  - 1 Python test file (`test_week3_cannibalization.py`)
  - 1 report (`WEEK3_DAY1_CANNIBALIZATION_REPORT.md`)
- **Day 1 test regression:** 15/15 tests pass.
- **Raw datasets:** `data/processed/`, `data/reference/`, `data/sample/` unmodified.

### Git Isolation for Independent Commits

Day 1 and Day 2 files have no path overlap. They can be committed independently:

```bash
# Day 1 commit (14 files):
git add dbt_geopulse/models/intermediate/int_device_store_visits.sql \
        dbt_geopulse/models/intermediate/int_store_pair_overlap.sql \
        dbt_geopulse/models/intermediate/intermediate_schema.yml \
        dbt_geopulse/models/marts/fct_store_cannibalization.sql \
        dbt_geopulse/models/marts/fct_hourly_store_overlap.sql \
        dbt_geopulse/models/marts/mart_schema.yml \
        dbt_geopulse/tests/assert_*.sql \
        tests/test_week3_cannibalization.py \
        reports/WEEK3_DAY1_CANNIBALIZATION_REPORT.md

# Day 2 commit (separate):
git add backend/ frontend/ tests/test_week3_day2_api.py \
        reports/WEEK3_DAY2_KEPLER_FRONTEND_REPORT.md
```

---

## 11. Completion Status

**Week 3 Day 2 Verdict:** ✅ **COMPLETE — All deliverables implemented, tested, and verified.**

| Deliverable | Status |
|---|---|
| Python API backend (7 endpoints) | ✅ Complete |
| Snowflake live + local fallback data layer | ✅ Complete |
| SQL injection security guard | ✅ Complete |
| React 18 + Kepler.gl 3.2.0 frontend | ✅ Complete |
| 5 interactive map layers | ✅ Complete |
| STRICT_GEOFENCE / CATCHMENT toggle | ✅ Complete |
| Hour / Category / Store filters | ✅ Complete |
| KPI cards (5) | ✅ Complete |
| Data tables (overlap + hourly) | ✅ Complete |
| Analytical disclaimers | ✅ Complete |
| No credentials in frontend build | ✅ Verified (0 matches) |
| Frontend tests (Vitest 7/7) | ✅ Pass |
| Python API tests (15/15) | ✅ Pass |
| Full regression (104/104) | ✅ Pass |
| Production build (Vite) | ✅ Exit 0 |
| Live server HTTP verification | ✅ 200 OK (all 7 routes on port 8011) |
| Live Snowflake query in agent shell | ⚠️ Requires user restart in authenticated session |
| Browser WebGL visual check | ✅ Verified via headless Chrome CDP screenshots (`CONSOLE_ERRORS: NONE`, `NET_ERRORS: NONE`); manual hover/zoom recommended |
| Week 1/2/Day 1 preserved | ✅ Verified (Day 1 committed separately at `dbd8656`) |
| Final report | ✅ This document |
