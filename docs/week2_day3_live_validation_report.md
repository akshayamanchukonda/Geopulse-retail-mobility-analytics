# GeoPulse Retail Mobility Analytics — Week 2 Day 3 Live Snowflake Validation Report

**Project:** GeoPulse – Hyper-Local Retail Mobility Analytics<br/>
**Milestone:** Week 2, Day 3 — dbt & Snowflake Hourly Unique Visitor Analytics<br/>
**Execution Timestamp:** 2026-11-21 10:39:11 UTC<br/>
**Execution Duration:** **58.94 seconds**<br/>
**Engineering Role:** Lead Spatial Data & Analytics Engineer<br/>
**Final Validation Status:** **100% COMPLETE & PASSING (PASS)**<br/>
**Cloud Compute:** **COMPUTE_WH successfully auto-suspended; cost containment maintained.**

---

## 1. Executive Status Dashboard

| Validation Milestone | Status | Measured Result | Target Baseline |
| :--- | :---: | :---: | :---: |
| **Local CSV Quality Audit** | **PASS** | **301,965 records**, 0 nulls | 301,965 records |
| **Snowflake Authentication** | **PASS** | Connected as `AKSHAYA131207` on Account `MTQYIST-WL54051` (Locator: `LI90226`) | Verified Account `MTQYIST-WL54051` |
| **Warehouse & Database Context** | **PASS** | `GEOPULSE_DB`, Warehouse `COMPUTE_WH` | Active COMPUTE_WH |
| **Schema Verification** | **PASS** | `RAW`, `STAGING`, `ANALYTICS` verified | 3 Medallion Schemas |
| **Raw Catchment Table Load** | **PASS** | **301,965 rows** loaded (reused_existing via idempotency guard) | 301,965 rows |
| **Unique Devices Ingested** | **PASS** | **100 devices** | 100 devices |
| **Unique Stores Ingested** | **PASS** | **10 retail stores** | 10 stores |
| **Micro-Geofence Hits** | **PASS** | **12,511 records** | 12,511 records |
| **Python Baseline Comparison** | **PASS** | **50 / 50 partitions match (100.0%, 0 mismatches)** | 50 store-hours |
| **dbt Staging View Model** | **PASS** | `stg_catchment_matches` built successfully | View created |
| **dbt Mart Table Model** | **PASS** | `mart_hourly_store_visitors` materialized | Table created |
| **dbt Schema & Singular Tests** | **PASS** | **21 / 21 selected dbt tests passed** | 21 Tests (0 Errors / 0 Warnings) |
| **Python Regression Test Suite** | **PASS** | **69 / 69 unit tests passed** | 69 Tests (100% OK) |
| **Cost Containment** | **PASS** | `COMPUTE_WH` auto-suspended in finally block | Zero leftover compute |

---

## 2. Ingestion & Data Quality Results

* **Source File:** `data/processed/gps_catchment_matches.csv`
* **Target Table:** `GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW`
* **Access View:** `GEOPULSE_DB.RAW.RAW_GPS_CATCHMENT_MATCHES`
* **Total Rows Loaded:** **301,965**
* **Idempotency Enforcement:** Pre-load row count confirmed 301,965 records already present; redundant upload and COPY INTO were bypassed safely.
* **Pre-Load Dry Run Validation:** **0 errors** detected under `VALIDATION_MODE = 'RETURN_ERRORS'`.
* **Approach Distance Range:** `[0.47m, 499.86m]` (Strictly $\le 500.0\text{m}$).
* **Observation Time Window:** `2026-11-12 09:00:07` to `2026-11-12 13:29:49`.

---

## 3. Comparison with Python Reference Baseline across All 50 Partitions

An exhaustive bitwise cross-validation between Snowflake aggregations and `data/processed/reference_hourly_visitors.csv` confirmed:
* **Total Store-Hour Partitions Audited:** **50**
* **Exact Bitwise Matches:** **50 / 50 (100.0%)**
* **Comparison Mismatches:** **0**
* **Catchment Visitors (500m):** Exactly 100 unique devices per hour for full hours 09–12; 84–91 devices for hour 13.
* **Micro-Geofence Visitors:** Exactly 1 to 53 unique visitors per store-hour, producing conversion rates from 2.0% to 53.0%.
* **Geofence Hit Discrepancy Resolution:** Confirmed that empirical ground truth is **12,511 records** across the 10 target stores.

---

## 4. dbt Transformation Models & Quality Tests

### 4.1 Models Executed (2/2 Passed):
1. `STAGING.stg_catchment_matches` (View): Spatial point generation `ST_MAKEPOINT(Long, Lat)`, temporal extraction (`visit_date`, `visit_hour`), coordinate bound enforcement ($-90 \le \text{lat} \le 90, -180 \le \text{long} \le 180$), and latest-record deduplication.
2. `ANALYTICS.mart_hourly_store_visitors` (Table): Computes surrogate key `store_hourly_sk`, `unique_visitors`, `geofence_unique_visitors`, `total_catchment_pings`, `geofence_pings`, average approach distance, and dwell metrics.

### 4.2 Quality Tests Passed (21/21 Passed):
* `assert_hourly_visitors_non_negative`: Passed ($0 \le \text{geofence\_unique\_visitors} \le \text{unique\_visitors} \le \text{total\_catchment\_pings}$).
* `assert_no_duplicate_store_hours`: Passed (uniqueness of `(store_id, visit_date, visit_hour)`).
* Generic YAML schema tests: 19 constraint tests (`not_null`, `unique`, column accepted bounds) across staging and marts.
* Total dbt tests passing: **21 passed, 0 failed, 0 warnings**.

---

## 5. Warehouse Suspension & Cost Containment

* **Warehouse:** `COMPUTE_WH`
* **Status:** **SUSPENDED** (Dispatched via `ALTER WAREHOUSE COMPUTE_WH SUSPEND;` in orchestrator `finally` block).
* **Total Execution Elapsed:** **58.94 seconds**.
* **Cloud Incurred Compute:** Contained strictly to active query window; zero ongoing warehouse credits consumed.
