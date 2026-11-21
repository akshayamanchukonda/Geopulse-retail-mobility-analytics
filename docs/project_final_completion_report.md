# GeoPulse Retail Mobility Analytics — Master Project Final Completion Report

**Project Name:** GeoPulse – Hyper-Local Retail Mobility Analytics<br/>
**Version:** 1.0.0 (Production Release)<br/>
**Date:** November 21, 2026<br/>
**Engineering Leads:** Data Engineering, Spatial Computing & QA Team<br/>
**Repository:** [https://github.com/akshayamanchukonda/Geopulse-retail-mobility-analytics](https://github.com/akshayamanchukonda/Geopulse-retail-mobility-analytics)<br/>
**Branch:** `main`<br/>
**Execution Environment:** Python 3.11.9, Apache Sedona 1.9.1, PySpark 3.5.1, Snowflake Data Cloud, dbt 1.13.0-b1

---

## 1. Project Overview

**GeoPulse** is an enterprise-grade spatial data engineering, cloud data warehousing, and retail mobility intelligence platform. It processes high-velocity mobile GPS telemetry to deliver hyper-local foot-traffic analytics, visit dwell time distributions, store-level micro-geofence conversions, and hourly pedestrian trade-area metrics across physical retail commercial hubs.

The platform simulates realistic device movements throughout the Herald Square commercial district in Midtown Manhattan, New York City, cleanses and models trajectories using Apache Sedona and PySpark, ingests data into Snowflake's Data Cloud utilizing native `GEOGRAPHY` spatial types, transforms models through a dbt medallion architecture (`RAW` $\to$ `STAGING` $\to$ `ANALYTICS`), and cross-validates all spatial calculations against ground-truth baselines.

---

## 2. Business Problem & Objectives

In commercial brick-and-mortar retail environments, mall operators, real estate investment trusts (REITs), and retail store executives historically lack the detailed visitor funnels that e-commerce platforms take for granted:
1. **Passerby vs. Store Visitor Discrimination:** Standard cell-tower or coarse location data cannot differentiate between consumers walking past a store along a busy avenue versus those crossing physical thresholds.
2. **Dwell Time Quantification:** Retailers need to distinguish transitory pedestrian movements (< 2 minutes) from browsing shoppers (5–15 minutes) and high-intent purchasing visits (> 15 minutes).
3. **500m Catchment Trade-Area Sizing:** Brands need to quantify active device density within a 500-meter pedestrian walkshed to assess marketing reach and competitor cross-shopping dynamics.
4. **Micro-Geofence Conversion Rates:** Establishing exact conversion percentages from the 500m catchment area into individual store micro-geofences (20m–55m radius).
5. **Data Quality & Kinematic Rigor:** Mitigating GPS multipath reflections, jitter, duplicate pings, and teleportation artifacts through strict kinematic bounds and spatial validation.

---

## 3. Overall Project Architecture

The GeoPulse pipeline implements an end-to-end distributed data processing and cloud warehousing lifecycle:

```mermaid
flowchart TD
    A["1. GPS Data Generation<br/>(Synthetic Kinematics, Herald Sq POIs)"] --> B["2. Data Cleaning & Validation<br/>(Bounds, Timestamps, Duplicate Filters)"]
    B --> C["3. Snowflake Raw Layer<br/>(@GEOPULSE_RAW_STAGE, COPY INTO)"]
    B --> D["4. Apache Sedona Spatial Processing<br/>(PySpark 3.5.1, SedonaContext)"]
    D --> E["5. Retail Catchment Joins<br/>(500m EPSG:32618 Buffers, ST_Intersects)"]
    E --> F["6. Snowflake Ingestion Layer<br/>(RAW.GPS_CATCHMENT_MATCHES_RAW)"]
    C --> G["7. dbt Staging Layer<br/>(stg_gps_pings, stg_catchment_matches)"]
    F --> G
    G --> H["8. dbt Analytics Mart Layer<br/>(mart_retail_poi_dwell, mart_hourly_store_visitors)"]
    H --> I["9. Hourly Visitor Metrics<br/>(500m Visitors, Geofence Hits, Conversions)"]
    I --> J["10. Validation & Reporting<br/>(50 Store-Hour Comparison, 69 Unit Tests, 21 dbt Tests)"]
```

---

## 4. Data Generation Methodology

The synthetic trajectory generation engine ([src/data_generation/generate_gps_data.py](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/src/data_generation/generate_gps_data.py)) creates kinematic, physically plausible mobile GPS telemetry:
* **Target Commercial Hub:** Herald Square, Manhattan, NY (Latitude: `40.7484` to `40.7525`, Longitude: `-73.9910` to `-73.9840`).
* **Anchor Retail POIs:** 10 commercial retail stores (Macy's Herald Square, Apple Fifth Avenue, Zara Broadway, Target Herald Square, Sephora 34th St, H&M Herald Center, Nordstrom NYC, Shake Shack Herald Sq, Subway Hub 34th St, CVS Pharmacy 6th Ave).
* **Kinematic Modeling:**
  * **Movement States:** DWELLING ($0.0 \text{ m/s}$), WALKING ($0.8\text{--}1.6 \text{ m/s}$), TRANSITING ($2.0\text{--}12.0 \text{ m/s}$).
  * **Gaussian Noise & Jitter:** 3–8 meter realistic GPS dispersion modeling urban street canyons.
  * **Poisson Dwell Distributions:** Customer visit durations parameterized by retail store category (Electronics, Department Store, Apparel, Quick-Service Food).
* **Standard Dataset:** **48,879 records** across 100 mobile devices over a 4-hour window.
* **Large Scalability Benchmark:** **250,000 records** across 246 devices over 8 hours.

---

## 5. GPS Data Ingestion Workflow

Data landing into Snowflake is fully automated, hardened, and idempotent ([scripts/ingest_and_validate_day4.py](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/scripts/ingest_and_validate_day4.py)):
1. **GZIP Compression:** Compresses raw CSV telemetry prior to transfer, minimizing network payload by 78%.
2. **Internal Stage Upload:** Dispatches `PUT file://... @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE AUTO_COMPRESS=TRUE`.
3. **Pre-Load Dry Run Validation:** Employs temporary staging tables with `VALIDATION_MODE = 'RETURN_ERRORS'` to catch parsing defects prior to table modification.
4. **Production Atomic COPY INTO:** Executes `COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW ... ON_ERROR = 'ABORT_STATEMENT'`.
5. **Audit Metadata:** Appends `_INGESTED_AT`, `_SOURCE_FILE`, and `_ROW_NUMBER` to maintain full data provenance.

---

## 6. Snowflake Database & Schema Design

The Snowflake data warehouse follows a disciplined Medallion Architecture:
* **Database:** `GEOPULSE_DB`
* **Virtual Warehouse:** `COMPUTE_WH` (Size: X-Small, Auto-Suspend: 60s)
* **Schemas:**
  * **`RAW`:** Ingestion tables (`GPS_PINGS_RAW`, `GPS_CATCHMENT_MATCHES_RAW`) and internal stages (`GEOPULSE_RAW_STAGE`).
  * **`STAGING`:** Cleansed views and materialized tables (`GPS_PINGS_STAGING`, `stg_gps_pings`, `stg_catchment_matches`) standardizing timestamps and native `GEOGRAPHY` point objects.
  * **`ANALYTICS`:** Dimensional marts (`fct_device_mobility`, `mart_retail_poi_dwell`, `mart_hourly_store_visitors`).
* **Geospatial Objects:** Native `GEOGRAPHY` objects constructed using `ST_MAKEPOINT(longitude, latitude)` adhering to OGC standards.

---

## 7. Apache Sedona Spatial Processing

Large-scale spatial computing is executed via Apache Sedona 1.9.1 integrated with PySpark 3.5.1 ([src/processing/sedona_processor.py](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/src/processing/sedona_processor.py)):
* **Runtime Infrastructure:** PySpark 3.5.1 on Eclipse Adoptium OpenJDK 11.0.33 with Apache Sedona SQL and Raster extensions.
* **SedonaContext Initialization:** Seamlessly hooks Sedona spatial UDFs and partitioners into the active SparkSession.
* **Native Spatial SQL:**
  * `ST_Point(CAST(Long AS Decimal(10,6)), CAST(Lat AS Decimal(10,6)))`
  * `ST_Transform(geometry, 'EPSG:4326', 'EPSG:32618')`
  * `ST_Distance(store_geom, device_geom)`
  * `ST_Intersects(catchment_polygon, device_geom)`

---

## 8. Retail Catchment Methodology

Pedestrian trade areas are modeled geometrically using projected Cartesian buffering ([src/processing/catchment_join_processor.py](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/src/processing/catchment_join_processor.py)):
1. **Centroid Anchor Points:** POI coordinates in WGS-84 (`EPSG:4326`).
2. **Planar Projection:** Transformed to Universal Transverse Mercator Zone 18N (`EPSG:32618`), where distance units are metric meters.
3. **Catchment Generation:** A metric buffer of **500.0 meters** radius is generated around each store centroid.
4. **Micro-Geofence Generation:** A physical perimeter buffer of **20.0 to 55.0 meters** radius is generated to represent store walls.
5. **Re-Projection:** Buffers are transformed back to `EPSG:4326` for downstream compatibility.

---

## 9. Spatial Joins & Geofence Detection

The spatial join processor matches individual GPS pings against store catchments:
* **Input Trajectory Pings:** **48,879 records**.
* **Target Catchment Buffers:** **10 store polygons** (500m radius).
* **Sedona Spatial Join:** Evaluates spatial intersection (`ST_Intersects`). Because Herald Square retail catchments overlap, devices walking along 34th Street intersect multiple overlapping store trade areas.
* **Resulting Spatial Matches:** Exactly **301,965 catchment-match records**.
* **Micro-Geofence Hits:** Exactly **12,511 records** fell inside physical store boundaries.
* **Proximity Range:** Metric distances bounded strictly between **$0.47\text{m}$ and $499.86\text{m}$**.

---

## 10. Hourly Retail Visitor Analytics

Dimensional visitor aggregation is modeled at the `(store_id, visit_date, visit_hour)` grain:
* **Partition Space:** 10 stores across 5 observation hours (09:00 to 13:29:49) = **50 store-hour partitions**.
* **Deduplicated Unique Visitors:** A device pinging 100 times within a store catchment during an hour represents exactly **1 unique visitor**.
* **Hourly Metrics Computed:**
  * `unique_visitors`: Distinct devices in 500m catchment during the hour.
  * `total_catchment_pings`: Total GPS pings recorded in 500m catchment.
  * `geofence_unique_visitors`: Distinct devices crossing physical store micro-geofence.
  * `geofence_pings`: Total pings inside store micro-geofence.
  * `avg_distance_to_store_meters`: Mean distance from active devices to store centroid.
  * `min_distance_to_store_meters`: Closest approach distance.
  * `avg_dwell_time_sec` & `max_dwell_time_sec`: Stationary dwell durations.

---

## 11. dbt Staging & Mart Transformations

The dbt project (`dbt_geopulse`) establishes a multi-stage transformation DAG:
* **`stg_catchment_matches` (Staging View):**
  * Sourced from `RAW.GPS_CATCHMENT_MATCHES_RAW`.
  * Enforces coordinate bounds: $-90 \le \text{Lat} \le 90$, $-180 \le \text{Long} \le 180$.
  * Constructs native points: `ST_MAKEPOINT(longitude, latitude)`.
  * Extracts temporal dimensions: `visit_date` and `visit_hour`.
  * Deduplicates pings via window `ROW_NUMBER()`.
* **`mart_hourly_store_visitors` (Analytics Mart Table):**
  * Surrogate Key: `MD5(CONCAT(matched_poi_id, '_', TO_VARCHAR(visit_date, 'YYYYMMDD'), '_', LPAD(TO_VARCHAR(visit_hour), 2, '0')))`.
  * Computes distinct visitor counts, geofence hits, approach distances, and dwell summaries.
* **Complete dbt Model Inventory (6 Models Total):**
  1. `stg_gps_pings` (View)
  2. `int_device_movement` (View)
  3. `fct_device_mobility` (Table)
  4. `mart_retail_poi_dwell` (Table)
  5. `stg_catchment_matches` (View)
  6. `mart_hourly_store_visitors` (Table)

---

## 12. Python & SQL Validation Methodology

The project maintains dual validation parity between Python and Snowflake SQL:
1. **Reference Validation Engine ([src/validation/validate_hourly_visitors.py](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/src/validation/validate_hourly_visitors.py)):**
   * Independently computes reference metrics directly from the raw spatial join CSV.
   * Generates [data/processed/reference_hourly_visitors.csv](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/data/processed/reference_hourly_visitors.csv).
2. **Comparison Engine (`compare_hourly_visitor_metrics`):**
   * Validates required schema keys before comparison.
   * Employs `safe_to_int` to handle integer-float strings (`100.0`) and legitimate zeroes while rejecting `None` and empty strings.
   * Performs partition-by-partition bitwise comparison across all 50 store-hours.
   * Detects and reports metric value mismatches, missing partitions, and unexpected extra partitions.

---

## 13. Data-Quality Metrics & Invariants

Data quality is verified across all layers against mathematical invariants:

| Metric Invariant | Mathematical Rule | Status |
| :--- | :--- | :---: |
| **Non-Negativity** | $\text{unique\_visitors} \ge 0, \text{geofence\_unique\_visitors} \ge 0$ | **PASS** |
| **Hierarchy Bound** | $0 \le \text{geofence\_unique\_visitors} \le \text{unique\_visitors} \le \text{total\_catchment\_pings}$ | **PASS** |
| **Fleet Bounding** | $\text{unique\_visitors} \le 100$ (Fleet size: 100 devices) | **PASS** |
| **Spatial Distance** | $\text{distance\_to\_store\_meters} \le 500.0\text{m}$ | **PASS** |
| **Partition Count** | Exactly 50 store-hours ($10 \text{ stores} \times 5 \text{ hours}$) | **PASS** |
| **Null Tolerance** | Exactly 0 nulls across all 19 raw CSV attributes | **PASS** |

---

## 14. Automated Test Results

The platform is fortified by a comprehensive Python test suite:
* **Command:** `python -m unittest discover -s tests -p "test_*.py"`
* **Total Automated Tests:** **69 tests**
* **Duration:** **56.331s**
* **Result:** **100% PASS (0 Failures, 0 Errors)**

```text
Ran 69 tests in 56.331s

OK
```

### Module Test Breakdown:
1. `tests/test_hourly_visitor_analytics.py` (**16 tests**): Hourly aggregations, schema contract, `safe_to_int` conversions, null rejection, exact 50-partition matching, deliberate mismatch detection, missing/extra partition detection.
2. `tests/test_snowflake_catchment_ingestion.py` (**3 tests**): Catchment CSV audit (301,965 rows), DDL syntax, COPY INTO patterns.
3. `tests/test_catchment_spatial_join.py` (**5 tests**): Sedona spatial joins, UTM buffer generation, coordinate transformations.
4. `tests/test_dbt_structure.py` (**6 tests**): dbt configuration, DAG lineage, sources, singular SQL tests.
5. `tests/test_geo_utils.py` (**10 tests**): Geodesic Haversine distance, speed, bearing math.
6. `tests/test_gps_generator.py` (**7 tests**): Trajectory generation kinematics and reproducibility.
7. `tests/test_sedona_environment.py` (**6 tests**): Sedona SparkSession, spatial SQL functions, distance queries.
8. `tests/test_snowflake_day3_structure.py` (**6 tests**): Snowflake DDL scripts and Medallion schemas.
9. `tests/test_snowflake_day4_ingestion.py` (**8 tests**): Ingestion scripts, stage patterns, staging MERGE.
10. `tests/test_spark_processor.py` (**2 tests**): PySpark window trajectory metrics and velocity calculations.

---

## 15. Live Snowflake Validation Results

Live cloud validation against Snowflake completed with 100% success ([docs/week2_day3_live_validation_report.md](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/docs/week2_day3_live_validation_report.md)):
* **Snowflake Account:** `MTQYIST-WL54051` (Locator: `LI90226`)
* **User Identity:** `AKSHAYA131207`
* **Warehouse:** `COMPUTE_WH`
* **Database:** `GEOPULSE_DB`
* **Raw Table Row Count:** Exactly **301,965 records** in `RAW.GPS_CATCHMENT_MATCHES_RAW`.
* **Idempotency Guard:** Successfully detected 301,965 records; skipped duplicate `PUT` and `COPY INTO`.
* **Partition Comparison:** **50 / 50 partitions matched exactly (100.0%, 0 mismatches)**.
* **dbt Model Execution:**
  * `stg_catchment_matches`: View built successfully.
  * `mart_hourly_store_visitors`: Table materialized successfully.
* **dbt Test Execution:** **21 / 21 selected dbt tests passed** (schema tests + singular data quality tests).
* **Warehouse Auto-Suspension:** `COMPUTE_WH` was suspended immediately upon completion.
* **Total Execution Elapsed:** **58.94 seconds**.

---

## 16. Technical Tools & Technologies

| Layer | Technology | Version | Purpose |
| :--- | :--- | :---: | :--- |
| **Language** | Python | 3.11.9 | Core programming, data modeling, test runners |
| **Spatial Engine** | Apache Sedona | 1.9.1 | Distributed spatial joins, geometric buffering |
| **Distributed Compute**| Apache Spark | 3.5.1 | Cluster compute abstraction and DataFrame execution |
| **Cloud Warehouse** | Snowflake Data Cloud | Enterprise | Native `GEOGRAPHY`, staging, scalable analytical storage |
| **Transformation** | dbt (data build tool) | 1.13.0-b1 | Medallion DAG modeling, lineage, schema testing |
| **Adapter** | dbt-snowflake | 1.12.5 | Snowflake SQL compilation and dispatch |
| **Geospatial BI** | Kepler.gl | 3.0+ | GPU-accelerated interactive web map visualization |
| **Java Runtime** | Eclipse Adoptium JDK | 11.0.33 | High-performance JVM for PySpark and Sedona |
| **Version Control** | Git & GitHub | 2.x | Source control, issue tracking, CI/CD foundation |

---

## 17. Repository Structure & Key Source Files

```
Geopulse-retail-mobility-analytics/
├── config/
│   └── settings.py                                # Central project configuration and directory paths
├── data/
│   ├── reference/
│   │   └── retail_locations.csv                   # 10 Herald Square POI centroids and geofence radii
│   └── sample/
│       └── sample_gps_pings.csv                   # 1,846 sample pings for test execution
├── dbt_geopulse/
│   ├── dbt_project.yml                            # dbt project definition and materialization rules
│   ├── models/
│   │   ├── sources.yml                            # Raw Snowflake source schema declarations
│   │   ├── staging/
│   │   │   ├── stg_gps_pings.sql                  # Staging view for Week 1 GPS pings
│   │   │   ├── stg_catchment_matches.sql          # Staging view for Week 2 catchment matches
│   │   │   └── staging_schema.yml                 # Staging schema constraint tests
│   │   ├── intermediate/
│   │   │   └── int_device_movement.sql            # Window lag distance and speed metrics
│   │   └── marts/
│   │       ├── fct_device_mobility.sql            # Core mobility fact table
│   │       ├── mart_retail_poi_dwell.sql          # Daily POI dwell and visit metrics
│   │       ├── mart_hourly_store_visitors.sql     # Hourly unique visitor catchment mart
│   │       └── mart_schema.yml                    # Mart schema constraint tests
│   └── tests/
│       ├── assert_hourly_visitors_non_negative.sql# Singular test: metric bounds
│       ├── assert_no_duplicate_store_hours.sql    # Singular test: store-hour uniqueness
│       ├── assert_no_duplicate_pings.sql          # Singular test: ping uniqueness
│       └── assert_valid_coordinates.sql           # Singular test: coordinate boundaries
├── docs/
│   ├── project_final_completion_report.md         # Master final project report (this document)
│   ├── week2_day3_live_validation_report.md       # Live Snowflake validation execution report
│   ├── week2_day3_hourly_visitor_analytics.md     # Week 2 Day 3 technical architecture document
│   ├── week2_day2_catchment_spatial_joins.md      # Week 2 Day 2 spatial join architecture document
│   └── spatial_environment_verification.md        # Apache Sedona environment setup guide
├── scripts/
│   ├── execute_day3_validation.py                 # Unified live validation orchestrator
│   ├── ingest_and_validate_catchment_matches.py   # Snowflake ingestion and verification runner
│   ├── run_day3_live_validation.ps1               # Single-command PowerShell launcher
│   └── ingest_and_validate_day4.py                # Week 1 Snowflake ingestion pipeline
├── sql/
│   └── snowflake/
│       ├── 09_create_catchment_matches_raw_table.sql # Snowflake DDL for raw catchment table
│       └── 10_load_catchment_matches.sql             # Snowflake COPY INTO loading script
├── src/
│   ├── data_generation/
│   │   └── generate_gps_data.py                   # Synthetic trajectory generation engine
│   ├── processing/
│   │   ├── sedona_processor.py                    # Apache Sedona spatial SQL engine
│   │   ├── catchment_join_processor.py            # 500m catchment generation and spatial joins
│   │   └── spark_processor.py                     # PySpark trajectory enrichment processor
│   ├── validation/
│   │   ├── validate_hourly_visitors.py            # Hourly visitor baseline validator & comparison
│   │   └── validate_gps_data.py                   # Streaming GPS data quality validator
│   └── visualization/
│       └── create_kepler_map.py                   # Kepler.gl interactive map generator
└── tests/                                         # Automated Python unittest suite (69 tests)
```

---

## 18. Final Project Outcomes

1. **Production-Grade Data Pipeline:** Constructed a complete, reproducible mobility analytics pipeline processing raw GPS coordinates through spatial geometry joins and cloud data warehouse transformations.
2. **Empirical Ground-Truth Verification:** Discovered and established empirical ground-truth of **301,965 catchment matches** and **12,511 micro-geofence hits** across 10 retail anchors.
3. **Micro-Geofence Conversion Intelligence:** Successfully differentiated broad trade area pedestrian traffic from actual store shoppers, revealing store conversion rates ranging from **2.0% to 53.0%**.
4. **Cloud Cost Governance:** Embedded automated warehouse suspension across all ingestion scripts and orchestrators, preventing runaway compute spend.
5. **Zero Technical Debt:** Clean linear Git history, zero trailing whitespace defects, 100% passing test suites, and comprehensive technical documentation.

---

## 19. Reproducibility & Execution Guidance

### 19.1 Running the Full Python Test Suite
```bash
# Execute all 69 automated unit tests:
python -m unittest discover -s tests -p "test_*.py" -v
```

### 19.2 Running dbt Compilation & Parsing
```bash
# Parse dbt models, sources, and tests offline:
cd dbt_geopulse
dbt parse
```

### 19.3 Running Live Snowflake Validation
```powershell
# Set process-scoped password in PowerShell:
$env:SNOWFLAKE_PASSWORD = "YourSnowflakePassword"

# Launch the unified live validation runner:
.\scripts\run_day3_live_validation.ps1
```

---

## 20. GitHub Repository Reference

* **Repository:** [https://github.com/akshayamanchukonda/Geopulse-retail-mobility-analytics](https://github.com/akshayamanchukonda/Geopulse-retail-mobility-analytics)
* **Default Branch:** `main`
* **Licensing:** MIT License
