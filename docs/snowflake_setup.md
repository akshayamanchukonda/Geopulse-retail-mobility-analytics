# GeoPulse: Snowflake Spatial Data Engineering Setup Guide

This guide details the step-by-step execution workflow to configure Snowflake, create internal stages, load raw GPS telemetry datasets, convert spatial coordinates into native Snowflake `GEOGRAPHY` objects, and integrate with dbt for analytics transformations.

> [!IMPORTANT]
> In accordance with project safety guidelines, all SQL scripts are pre-configured, modular, and safe to execute (`IF NOT EXISTS`). Do not run paid cloud operations or execute against production without authorized credentials.

---

## 1. Prerequisites

1. Access to a Snowflake account (Trial or Enterprise) with permissions to create databases, schemas, stages, and file formats (e.g. `SYSADMIN` or `ACCOUNTADMIN`).
2. SnowSQL CLI installed, or access to the Snowflake Web UI (Snowsight).
3. Local generated GPS dataset (e.g., `data/sample/sample_gps_pings.csv` or `data/raw/gps_telemetry_standard.csv`).
4. Python 3.11 with `.venv` dependencies installed (`snowflake-connector-python`, `dbt-snowflake`).

---

## 2. SQL Scripts Execution Order

Execute the SQL scripts located in `sql/snowflake/` in numeric sequence:

| Step | Script | Purpose |
| :--- | :--- | :--- |
| **01** | `01_create_database.sql` | Creates database `GEOPULSE_DB` with standard retention. |
| **02** | `02_create_schema.sql` | Creates multi-tier schemas: `RAW`, `STAGING`, and `ANALYTICS`. |
| **03** | `03_create_raw_table.sql` | Creates raw landing table `RAW.GPS_PINGS_RAW` (with `DEVICE_ID`, `LATITUDE`, `LONGITUDE`, `PING_TIMESTAMP`, `LOCATION` as `GEOGRAPHY`) and legacy compatibility view `RAW_GPS_PINGS`. |
| **04** | `04_create_geography_points.sql` | Creates `STAGING.GPS_PINGS_STAGING` with native `GEOGRAPHY` point column, clustering keys, and the `DIM_RETAIL_POI` dimension. |
| **05** | `05_create_file_format.sql` | Creates named file formats `CSV_FORMAT_GEOPULSE` and `PARQUET_FORMAT_GEOPULSE`. |
| **06** | `06_create_stage.sql` | Creates internal stage `GEOPULSE_RAW_STAGE` with directory tables enabled. |
| **07** | `07_load_gps_data.sql` | Contains dry-run validation (`RETURN_ERRORS`), production `COPY INTO` command, and spatial staging `MERGE` (Day 4 scope). |
| **08** | `08_validate_loaded_data.sql` | Runs validation assertions (row counts, null checks, bounds) and spatial queries (`ST_DWITHIN`, `ST_DISTANCE`, and GeoJSON LineString trajectory reconstruction). |
| **ALL**| `day3_setup_all.sql` | Consolidated, safe, idempotent Day 3 DDL script for single-pass execution. |

---

## 3. Database & Schema Topology

* **Database:** `GEOPULSE_DB` (1-day standard Time Travel data retention)
* **Schemas:**
  * `GEOPULSE_DB.RAW`: Raw landing zone for staged telemetry files
  * `GEOPULSE_DB.STAGING`: Cleansed, typed, and spatially enriched layer
  * `GEOPULSE_DB.ANALYTICS`: Dimensional retail models, POI buffers, and foot-traffic marts

### Spatial Coordinate Ordering
> [!CRITICAL]
> Snowflake's `ST_MAKEPOINT` constructor strictly expects arguments in **(Longitude, Latitude)** order: `ST_MAKEPOINT(LONGITUDE, LATITUDE)`. Passing latitude first causes inverted hemisphere coordinates.

---

## 4. Staging and Automated Ingestion Workflow (Day 4)

### Automated Python Ingestion
Execute the complete Day 4 ingestion pipeline via Python:

```bash
python scripts/ingest_and_validate_day4.py
```

The script runs four automated phases:
1. **Phase 1: Local CSV Audit:** Validates 48,879 records in `data/raw/gps_telemetry_standard.csv` (0 nulls, 0 duplicate keys, valid WGS-84 coordinate bounds).
2. **Phase 2: Internal Stage PUT:** Uploads `gps_telemetry_standard.csv.gz` to `@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE`.
3. **Phase 3: Pre-Load Direct COPY Validation:** Creates a session-scoped temporary table `GPS_PINGS_VALIDATION_TMP` and runs direct `COPY INTO ... VALIDATION_MODE = 'RETURN_ERRORS'`.
4. **Phase 4: Production COPY & Staging MERGE:** Executes atomic production `COPY INTO RAW.GPS_PINGS_RAW` and merges deduplicated records into `STAGING.GPS_PINGS_STAGING`.

### Day 4 Technical Resolutions:
* **Snowflake Error `002302`:** Prohibited `VALIDATION_MODE` on transformed COPY queries. Resolved by validating staged files directly into a temporary table before performing transformed COPY.
* **Snowflake Error `001044`:** `ARRAY_AGG(GEOGRAPHY)` rejected raw spatial types. Resolved by constructing standard GeoJSON LineStrings via `TRY_TO_GEOGRAPHY(OBJECT_CONSTRUCT('type', 'LineString', ...))`.

### Live Verification Baseline:
* `RAW.GPS_PINGS_RAW`: **48,879 records** loaded
* `STAGING.GPS_PINGS_STAGING`: **48,879 records** merged
* Unique Devices: **100**
* Load Errors: **0**
* Duplicate Keys: **0**

---

## 5. dbt Transformation & Quality Testing (Day 5)

The `dbt_geopulse` project provides automated analytics modeling on top of Snowflake:

### Model Hierarchy:
1. **`stg_gps_pings` (View):** Sources from `geopulse_raw`, deduplicates records, enforces coordinate bounds, and creates native `ST_MAKEPOINT(longitude, latitude)`.
2. **`int_device_movement` (View):** Window-lag trajectory model computing step distance in meters (`ST_DISTANCE`), elapsed intervals (`DATEDIFF`), kinematic speeds, and flags anomalous speed jumps (> 45 m/s).
3. **`fct_device_mobility` (Table):** Analytics fact table materializing surrogate keys (`MD5(device_id + observed_at)`), retail visit flags (`is_retail_visit`), and POI proximity.
4. **`mart_retail_poi_dwell` (Table):** Business mart aggregating daily foot traffic, visitor counts, and dwell durations by retail POI.

### Custom Singular Data-Quality Tests:
Located in `dbt_geopulse/tests/`:
* `assert_valid_coordinates.sql`: Enforces WGS-84 bounding boxes.
* `assert_no_duplicate_pings.sql`: Enforces uniqueness on `(device_id, observed_at)`.
* `assert_chronological_timestamps.sql`: Ensures timestamps are strictly historical and post-2020.
* `assert_kinematic_speed_bounds.sql`: Flags negative speeds or speeds exceeding 100 m/s.
* `assert_valid_geography_location.sql`: Ensures `location_geo` geography objects are non-null.

### Execution Commands:
```bash
# Validate project DAG and syntax
dbt parse --project-dir dbt_geopulse --profiles-dir dbt_geopulse

# Execute transformations and run all tests
cd dbt_geopulse
dbt run
dbt test
```

---

## 6. Post-Load Spatial Verification Queries

Run the validation suite in `sql/snowflake/08_validate_loaded_data.sql`:
1. **Row Count Verification:** Confirm raw versus staged counts match (48,879 = 48,879).
2. **Quality Assertions:** Confirm `INVALID_LAT_COUNT = 0`, `INVALID_LONG_COUNT = 0`, and `NULL_GEOGRAPHY_COUNT = 0`.
3. **Geofencing Query:** Test `ST_DWITHIN(LOCATION, ST_MAKEPOINT(-73.9892, 40.7508), 35.0)` to verify spatial filtering around Macy's Flagship.
4. **Trajectory Query:** Generate native `GEOGRAPHY` LineString trajectories from chronologically ordered pings using `TRY_TO_GEOGRAPHY(OBJECT_CONSTRUCT('type', 'LineString', ...))`.
