# GeoPulse Retail Mobility Analytics
## Week 3 Day 1 — Advanced Retail Store Cannibalization Analytics

**Date:** 2026-11-28  
**Repository:** `Geopulse-retail-mobility-analytics`  
**Branch:** `main`  
**Base Commit:** `9a27d8a`

---

## 1. Objective

Implement store-level cannibalization analytics to quantify how many unique mobile devices visit multiple retail store locations within the GeoPulse Herald Square corridor. This provides a mobility-based cannibalization indicator showing which store pairs share visitors, multi-store visit frequency per device, and how overlap varies by hour of day.

> **Important:** Visitor overlap is a *mobility-based cannibalization indicator*, not a direct measurement of lost sales. Shared device presence within catchment zones or geofences indicates potential competitive proximity, not proven sales attribution.

---

## 2. Existing Data Sources

### Primary Source: `stg_catchment_matches`
- **Source table:** `RAW.RAW_GPS_CATCHMENT_MATCHES`
- **Local baseline dataset:** `data/processed/gps_catchment_matches.csv` (301,965 rows, 100 unique devices, 10 retail POIs, single day `2026-11-12` hours `09`–`13`)
- **Key columns:** `device_id`, `observed_at`, `visit_date`, `visit_hour`, `matched_poi_id`, `matched_poi_name`, `matched_poi_category`, `distance_to_store_meters`, `is_inside_store_geofence`

### Store Catalog

| Store ID | Name | Category | Geofence Radius (m) |
|---|---|---|---|
| `POI_MACYS_01` | Macy's Herald Square Flagship | Department Store | 55 |
| `POI_APPLE_02` | Apple Store Retail | Electronics | 30 |
| `POI_ZARA_03` | Zara Herald Square | Fashion Apparel | 35 |
| `POI_TARGET_04` | Target Herald Square | General Merchandise | 40 |
| `POI_SEPHORA_05` | Sephora 34th Street | Beauty & Cosmetics | 25 |
| `POI_STARBUCKS_06` | Starbucks Reserve & Cafe | Food & Beverage | 20 |
| `POI_NIKE_07` | Nike NYC House of Innovation | Sportswear & Footwear | 35 |
| `POI_SHAKE_SHACK_08` | Shake Shack Herald Center | Fast Casual Dining | 25 |
| `POI_SUBWAY_HUB_09` | 34th St – Herald Square Transit Station | Public Transit Hub | 50 |
| `POI_PARKING_GARAGE_10` | Herald Center Parking Garage | Parking Facility | 35 |

---

## 3. Model Architecture

```text
stg_catchment_matches (existing, STAGING view)
   ├── int_device_store_visits (new, STAGING view)
   │      └── int_store_pair_overlap (new, STAGING view)
   │             └── fct_store_cannibalization (new, ANALYTICS table)
   └── fct_hourly_store_overlap (new, ANALYTICS table)
```

### Model Dependency Graph

| Model | Layer | Schema | Materialization | Upstream `ref()` |
|---|---|---|---|---|
| `int_device_store_visits` | intermediate | `STAGING` | `view` | `stg_catchment_matches` |
| `int_store_pair_overlap` | intermediate | `STAGING` | `view` | `int_device_store_visits` |
| `fct_store_cannibalization` | marts | `ANALYTICS` | `table` | `int_store_pair_overlap`, `int_device_store_visits` |
| `fct_hourly_store_overlap` | marts | `ANALYTICS` | `table` | `stg_catchment_matches` |

*Note:* `mart_hourly_store_visitors` remains untouched for single-store hourly counts (`ANALYTICS`); `fct_hourly_store_overlap` adds pairwise store overlap at hourly grain without modifying or duplicating existing marts.

---

## 4. Business Definitions, Formulas & SQL Implementation Details

### Visit Classifications

| Classification | Definition | SQL Filter |
|---|---|---|
| `CATCHMENT` | Device appeared within the 500m store catchment buffer | Valid non-null, non-empty `device_id` & `matched_poi_id` in `stg_catchment_matches` |
| `STRICT_GEOFENCE` | Device physically entered the store's micro-geofence boundary | Same as above AND `is_inside_store_geofence = TRUE` |

### Formulas & Safe Arithmetic

| Metric | Formula |
|---|---|
| **Store A Overlap %** | `CASE WHEN store_a_unique_visitors > 0 THEN ROUND(shared_unique_devices * 100.0 / store_a_unique_visitors, 2) ELSE 0.0 END` |
| **Store B Overlap %** | `CASE WHEN store_b_unique_visitors > 0 THEN ROUND(shared_unique_devices * 100.0 / store_b_unique_visitors, 2) ELSE 0.0 END` |
| **Jaccard Overlap %** | `CASE WHEN (A + B - shared) > 0 THEN ROUND(shared * 100.0 / (A + B - shared), 2) ELSE 0.0 END` |
| **Network Multi-Store %** | `CASE WHEN network_unique_devices > 0 THEN ROUND(network_multi_store_devices * 100.0 / network_unique_devices, 2) ELSE 0.0 END` |

### Deduplication Grains & Canonical Ordering

| Model | Primary Key (`*_sk`) / Grain | Safeguard |
|---|---|---|
| `int_device_store_visits` | `(device_id, matched_poi_id, visit_date, visit_classification)` | `GROUP BY` collapses repeated pings; `MAX(matched_poi_name)` prevents attribute drift |
| `int_store_pair_overlap` | `(store_a_id, store_b_id, visit_classification)` | Self-join predicate `a.matched_poi_id < b.matched_poi_id` eliminates `A-B` / `B-A` duplicates and self-pairs |
| `fct_store_cannibalization` | `(store_a_id, store_b_id, visit_classification)` | Joins pair metrics with network multi-store denominator (`network_unique_devices`, `network_multi_store_devices`, `network_avg_stores_per_device`, `network_max_stores_per_device`) |
| `fct_hourly_store_overlap` | `(store_a_id, store_b_id, visit_date, visit_hour, visit_classification)` | `visit_hour BETWEEN 0 AND 23`; `GROUP BY` deduplicates hourly visits before `a.matched_poi_id < b.matched_poi_id` |

---

## 5. Offline Data Verification Results (`data/processed/gps_catchment_matches.csv`)

### 5.1 Population & Multi-Store Frequency Comparison

| Metric | `CATCHMENT` | `STRICT_GEOFENCE` |
|---|---|---|
| Total GPS ping rows | 301,965 | 12,511 |
| Unique devices | 100 | 100 |
| Unique stores | 10 | 10 |
| Deduplicated device-store-date visits | 1,000 | 752 |
| Multi-store devices (`>= 2` stores) | 100 (100.00%) | 100 (100.00%) |
| Canonical store pairs | 45 | 45 |
| Stores visited per device (Mean / Min / Max) | 10.00 / 10 / 10 | 7.52 / 3 / 10 |

**`STRICT_GEOFENCE` Multi-Store Visit Frequency Distribution:**
- 3 stores: 1 device | 4 stores: 3 devices | 5 stores: 6 devices | 6 stores: 16 devices
- 7 stores: 17 devices | 8 stores: 27 devices | 9 stores: 24 devices | 10 stores: 6 devices

**Key Finding:** In `CATCHMENT` mode, the 500m buffer covers the entire dense Herald Square cluster, yielding 100.00% overlap across all 45 store pairs. In `STRICT_GEOFENCE` mode, there are 12,511 pings collapsing to **752 distinct device-store-date visits** — sufficient and well-differentiated for retail cannibalization analysis.

### 5.2 Store-Pair Overlap — `STRICT_GEOFENCE` (Top 10 of 45 Pairs by Shared Devices)

| Store A | Store B | A Visitors | B Visitors | Shared | A Overlap % | B Overlap % | Jaccard % |
|---|---|---|---|---|---|---|---|
| `POI_MACYS_01` (Macy's) | `POI_SUBWAY_HUB_09` (34th St Transit) | 89 | 94 | 84 | 94.38% | 89.36% | 84.85% |
| `POI_SUBWAY_HUB_09` (34th St Transit) | `POI_ZARA_03` (Zara) | 94 | 84 | 79 | 84.04% | 94.05% | 79.80% |
| `POI_APPLE_02` (Apple Store) | `POI_SUBWAY_HUB_09` (34th St Transit) | 76 | 94 | 76 | 100.00% | 80.85% | 80.85% |
| `POI_PARKING_GARAGE_10` (Parking Garage) | `POI_SUBWAY_HUB_09` (34th St Transit) | 79 | 94 | 76 | 96.20% | 80.85% | 78.35% |
| `POI_MACYS_01` (Macy's) | `POI_ZARA_03` (Zara) | 89 | 84 | 75 | 84.27% | 89.29% | 76.53% |
| `POI_MACYS_01` (Macy's) | `POI_PARKING_GARAGE_10` (Parking Garage) | 89 | 79 | 71 | 79.78% | 89.87% | 73.20% |
| `POI_NIKE_07` (Nike) | `POI_SUBWAY_HUB_09` (34th St Transit) | 73 | 94 | 68 | 93.15% | 72.34% | 68.69% |
| `POI_APPLE_02` (Apple Store) | `POI_MACYS_01` (Macy's) | 76 | 89 | 67 | 88.16% | 75.28% | 68.37% |
| `POI_SHAKE_SHACK_08` (Shake Shack) | `POI_SUBWAY_HUB_09` (34th St Transit) | 71 | 94 | 67 | 94.37% | 71.28% | 68.37% |
| `POI_PARKING_GARAGE_10` (Parking Garage) | `POI_ZARA_03` (Zara) | 79 | 84 | 66 | 83.54% | 78.57% | 68.04% |

- **Retail-to-Retail Peak:** `POI_MACYS_01` ↔ `POI_ZARA_03` leads pure retail pairs with 75 shared devices (76.53% Jaccard overlap).
- **`CATCHMENT` Comparison:** All 45 pairs show A=100, B=100, Shared=100 (100.00% overlap).

### 5.3 Hourly Store-Pair Overlap Summary (`2026-11-12`)

| Hour | `CATCHMENT` Active Devices | `CATCHMENT` Active Pairs | `STRICT_GEOFENCE` Active Devices | `STRICT_GEOFENCE` Active Pairs | Top `STRICT_GEOFENCE` Pair (Shared / A% / B%) |
|---|---|---|---|---|---|
| `09` | 100 | 45 | 94 | 44 | `POI_APPLE_02` ↔ `POI_SUBWAY_HUB_09` (34 / 100.00% / 66.67%) |
| `10` | 100 | 45 | 96 | 45 | `POI_APPLE_02` ↔ `POI_SUBWAY_HUB_09` (31 / 100.00% / 64.58%) |
| `11` | 100 | 45 | 92 | 45 | `POI_APPLE_02` ↔ `POI_SUBWAY_HUB_09` (34 / 100.00% / 64.15%) |
| `12` | 100 | 45 | 90 | 44 | `POI_MACYS_01` ↔ `POI_ZARA_03` (24 / 52.17% / 82.76%) |
| `13` | 93 | 45 | 44 | 34 | `POI_APPLE_02` ↔ `POI_SUBWAY_HUB_09` (8 / 100.00% / 47.06%) |

### 5.4 Manual Sample Device Verification (Ping Deduplication Check)

| Device | Raw `CATCHMENT` Pings | Deduplicated `CATCHMENT` Visits | Raw `STRICT_GEOFENCE` Pings | Deduplicated `STRICT_GEOFENCE` Visits |
|---|---|---|---|---|
| `DEV_000001` | 3,565 | 10 | 174 | 7 |
| `DEV_000002` | 3,203 | 10 | 188 | 8 |
| `DEV_000050` | 2,588 | 10 | 24 | 9 |

For example, `DEV_000001` emitted 174 raw strict geofence pings (including 65 pings at `POI_SUBWAY_HUB_09` and 43 at `POI_TARGET_04`), which correctly collapse to **7 distinct store visits** (one per unique store on `2026-11-12`).

---

## 6. Data Quality Checks Implemented

### Custom Singular SQL Tests (6 new tests)

| Test | Target Model | Assertion |
|---|---|---|
| `assert_no_duplicate_device_store_visits` | `int_device_store_visits` | Strict uniqueness of `(device_id, matched_poi_id, visit_date, visit_classification)` |
| `assert_no_self_overlap_pairs` | `int_store_pair_overlap` | `store_a_id != store_b_id` |
| `assert_no_duplicate_store_pairs` | `fct_store_cannibalization` | Unique `(store_a_id, store_b_id, visit_classification)` |
| `assert_overlap_pct_valid_range` | `fct_store_cannibalization` | All directional & Jaccard percentages in `[0.0, 100.0]` |
| `assert_cannibalization_counts_valid` | `fct_store_cannibalization` | Non-negative counts, `shared <= min(A, B)`, `network_multi_store <= network_unique` |
| `assert_valid_hourly_overlap` | `fct_hourly_store_overlap` | `visit_hour` in `0..23`, non-negative counts, `shared <= min(A, B)`, `%` in `0..100`, `store_a_id < store_b_id` |

### Schema Tests (`intermediate_schema.yml` & `mart_schema.yml`)
- `unique` and `not_null` on surrogate keys (`device_store_visit_sk`, `store_pair_sk`, `hourly_overlap_sk`).
- `not_null` on identifiers, visitor counts, and overlap percentages.
- `accepted_values` (using dbt 1.13 nested `arguments:` syntax) restricting `visit_classification` to `['CATCHMENT', 'STRICT_GEOFENCE']`.

---

## 7. Independent Snowflake Verification Queries

Run the following read-only checks once connected to `GEOPULSE_DB`:

```sql
-- 1. Network totals & multi-store frequency by classification
SELECT visit_classification,
       COUNT(DISTINCT device_id) AS unique_devices,
       COUNT(DISTINCT matched_poi_id) AS unique_stores,
       COUNT(*) AS dedup_device_store_date_visits
FROM GEOPULSE_DB.STAGING.INT_DEVICE_STORE_VISITS
GROUP BY visit_classification;

-- 2. Store pair count & highest-overlap strict pairs
SELECT visit_classification, COUNT(*) AS store_pair_count
FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION
GROUP BY visit_classification;

SELECT store_a_id, store_b_id, store_a_unique_visitors, store_b_unique_visitors,
       shared_unique_devices, store_a_overlap_pct, store_b_overlap_pct, jaccard_overlap_pct,
       network_multi_store_pct
FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION
WHERE visit_classification = 'STRICT_GEOFENCE'
ORDER BY shared_unique_devices DESC, jaccard_overlap_pct DESC
LIMIT 10;

-- 3. Hourly overlap summary
SELECT visit_date, visit_hour, visit_classification,
       COUNT(*) AS active_pairs,
       MAX(hourly_shared_devices) AS max_pair_shared_devices
FROM GEOPULSE_DB.ANALYTICS.FCT_HOURLY_STORE_OVERLAP
GROUP BY visit_date, visit_hour, visit_classification
ORDER BY visit_classification, visit_date, visit_hour;
```

---

## 8. Commands Executed & Validation Status

### Offline Validation Results
| Scope | Command | Outcome |
|---|---|---|
| **Offline dbt DAG & Jinja parse** | `..\.venv\Scripts\dbt.exe parse --profiles-dir . --no-partial-parse` | **PASS (Exit Code 0)** — Found `10 models, 126 data tests, 4 sources, 678 macros`; 0 deprecation warnings |
| **Offline dbt DAG lineage check** | `..\.venv\Scripts\dbt.exe ls --profiles-dir . --select +fct_store_cannibalization +fct_hourly_store_overlap` | **PASS (Exit Code 0)** — Selected `RAW_GPS_CATCHMENT_MATCHES` source, `stg_catchment_matches`, all 4 Week 3 Day 1 models, all 6 custom SQL tests, and all schema tests |
| **Full Python unit suite** | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | **PASS (89/89 tests in 58.043s)** — Includes `15/15` in `tests/test_week3_cannibalization.py` |
| **Offline CSV verification** | Python script on `data/processed/gps_catchment_matches.csv` | **PASS** — Verified 301,965 catchment / 12,511 strict pings, 45 store pairs, hourly overlap, 3 sample devices |

### Live Snowflake Validation Results (`dbt build` Artifact Verification)
> **Note:** Executed live on Snowflake (`GEOPULSE_DB`, `COMPUTE_WH`) via `dbt build` at `2026-11-28T16:21:36Z` (`21:51:36 IST`). Evidence below is verified directly from `dbt_geopulse/target/run_results.json` and `dbt_geopulse/target/manifest.json` (`invocation_id: da354867-d24a-4abf-9a91-2f8054a84b43`).

| Scope | Command / Model | Live Snowflake Outcome |
|---|---|---|
| **Connectivity (`dbt debug`)** | `dbt debug` | **PASS** (per user execution output) |
| **Compilation (`dbt compile`)** | `dbt compile` | **PASS** (per user execution output) |
| **Build Total (`dbt build`)** | `dbt build` | **PASS = 74 \| WARN = 0 \| ERROR = 0 \| SKIP = 0** (`elapsed_time: 65.24s`) |
| `stg_catchment_matches` (`STAGING` view) | `GEOPULSE_DB.STAGING.stg_catchment_matches` | **SUCCESS** (`0.55s`, query `01c8b774-000e-3a60-0003-1f2a000e30da`) |
| `int_device_store_visits` (`STAGING` view) | `GEOPULSE_DB.STAGING.int_device_store_visits` | **SUCCESS** (`0.46s`, query `01c8b775-000e-3a60-0003-1f2a000e30ee`) |
| `int_store_pair_overlap` (`STAGING` view) | `GEOPULSE_DB.STAGING.int_store_pair_overlap` | **SUCCESS** (`0.91s`, query `01c8b775-000e-3b00-0003-1f2a000e2132`) |
| `fct_store_cannibalization` (`ANALYTICS` table) | `GEOPULSE_DB.ANALYTICS.fct_store_cannibalization` | **SUCCESS — 90 rows inserted** (`1.77s`, query `01c8b775-000e-3b00-0003-1f2a000e214e`) |
| `fct_hourly_store_overlap` (`ANALYTICS` table) | `GEOPULSE_DB.ANALYTICS.fct_hourly_store_overlap` | **SUCCESS — 437 rows inserted** (`1.49s`, query `01c8b775-000e-3a60-0003-1f2a000e30f2`) |
| **Live Snowflake Data Tests** | 69 tests (6 custom singular + 63 schema/source tests) | **69/69 PASS (`failures=0`)** |

#### Live Snowflake Custom Singular Test Results (`failures = 0` on all 6)
- `assert_no_duplicate_device_store_visits`: **PASS** (`failures=0`, `1.00s`)
- `assert_no_self_overlap_pairs`: **PASS** (`failures=0`, `1.20s`)
- `assert_no_duplicate_store_pairs`: **PASS** (`failures=0`, `0.30s`)
- `assert_overlap_pct_valid_range`: **PASS** (`failures=0`, `0.28s`)
- `assert_cannibalization_counts_valid`: **PASS** (`failures=0`, `0.31s`)
- `assert_valid_hourly_overlap`: **PASS** (`failures=0`, `0.44s`)

### Live Ad-Hoc Read-Only `SELECT` Query Status
- **NOT EXECUTED FROM AGENT SHELL:** `SNOWFLAKE_PASSWORD` was scoped only to the user's interactive PowerShell session and is unset in this subshell (`Process/User/Machine = False`). Therefore, ad-hoc read-only `SELECT` inspection queries (checking live classification splits, min/max dates, and sample rows directly in Snowflake) were **not** executed by the agent.
- Note that the live materialized counts recorded in `run_results.json` (**90** rows in `ANALYTICS.fct_store_cannibalization` and **437** rows in `ANALYTICS.fct_hourly_store_overlap`, with **0** test failures across 69 SQL tests including `accepted_values`, `visit_hour` bounds, and canonical ordering) match the offline `gps_catchment_matches.csv` expected totals (`45 + 45 = 90` and `225 + 212 = 437`). Run the Section 7 read-only queries in your authenticated Snowflake session if you wish to visually spot-check live table rows.

---

## 9. Completion Status & Remaining Limitations

**Week 3 Day 1 Verdict:** **LIVE DBT BUILD COMPLETE (74/74 PASS); AD-HOC READ-ONLY SNOWFLAKE `SELECT` QUERIES PENDING SESSION AUTHENTICATION**

1. **Ad-hoc Snowflake `SELECT` spot-check pending in agent shell:** `dbt build` succeeded live (`74/74 PASS`, `90` and `437` rows materialized), while direct `SELECT` verification queries from the agent shell remain unexecuted due to session-scoped `SNOWFLAKE_PASSWORD`.
2. **Catchment saturation:** A 500m radius in Herald Square yields 100% overlap across all store pairs; `STRICT_GEOFENCE` is required to distinguish store-level cross-visitation.
3. **Single-day coverage:** Baseline dataset covers `2026-11-12` (`09:00`–`13:59` UTC); multi-day retention/cannibalization trends require wider date ranges.

---

## 10. Files Created, Modified & Backed Up

- **New SQL Models (4):**
  - `dbt_geopulse/models/intermediate/int_device_store_visits.sql`
  - `dbt_geopulse/models/intermediate/int_store_pair_overlap.sql`
  - `dbt_geopulse/models/marts/fct_store_cannibalization.sql`
  - `dbt_geopulse/models/marts/fct_hourly_store_overlap.sql`
- **New dbt Custom Tests (6):**
  - `dbt_geopulse/tests/assert_no_duplicate_device_store_visits.sql`
  - `dbt_geopulse/tests/assert_no_self_overlap_pairs.sql`
  - `dbt_geopulse/tests/assert_no_duplicate_store_pairs.sql`
  - `dbt_geopulse/tests/assert_overlap_pct_valid_range.sql`
  - `dbt_geopulse/tests/assert_cannibalization_counts_valid.sql`
  - `dbt_geopulse/tests/assert_valid_hourly_overlap.sql`
- **New Python Tests & Documentation (2):**
  - `tests/test_week3_cannibalization.py`
  - `reports/WEEK3_DAY1_CANNIBALIZATION_REPORT.md`
- **Modified Files (2):**
  - `dbt_geopulse/models/intermediate/intermediate_schema.yml`
  - `dbt_geopulse/models/marts/mart_schema.yml`
- **Safety Backup Location:**
  - `backups/week3_day1_20261128_211609/` (`intermediate_schema.yml`, `mart_schema.yml`, `dbt_project.yml`, `profiles.yml`, `sources.yml`)
