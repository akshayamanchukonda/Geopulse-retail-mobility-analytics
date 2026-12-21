# GeoPulse: Hyper-Local Retail Mobility Analytics

[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Apache Sedona](https://img.shields.io/badge/Apache_Sedona-1.9.1-brightgreen.svg)](https://sedona.apache.org/)
[![Apache Spark](https://img.shields.io/badge/Apache_Spark-3.5.1-orange.svg)](https://spark.apache.org/)
[![Snowflake](https://img.shields.io/badge/Snowflake-GEOGRAPHY-29B5E8.svg)](https://www.snowflake.com/)
[![dbt](https://img.shields.io/badge/dbt-1.13-FF694B.svg)](https://www.getdbt.com/)
[![Kepler.gl](https://img.shields.io/badge/Kepler.gl-Geospatial_BI-1FBAD6.svg)](https://kepler.gl/)
[![Airflow](https://img.shields.io/badge/Apache_Airflow-2.10.5-017CEE.svg)](https://airflow.apache.org/)
[![H3](https://img.shields.io/badge/Uber_H3-4.5.1-000000.svg)](https://h3geo.org/)
[![Python Tests](https://img.shields.io/badge/Python_Tests-148%20Passed-brightgreen.svg)]()
[![Frontend Tests](https://img.shields.io/badge/Frontend_Tests-17%20Passed-brightgreen.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> **GeoPulse** is an enterprise-grade spatial data engineering and hyper-local retail mobility analytics platform. It ingests, cleanses, spatially joins, models, and visualizes high-velocity mobile GPS telemetry to deliver actionable foot-traffic intelligence, visit dwell times, 500m catchment pedestrian sizing, and micro-geofence conversion rates across physical retail commercial hubs.

---

## 1. Project Overview & Business Problem

In physical brick-and-mortar retail corridors, shopping malls, and commercial hubs, leasing executives and retail brand managers operate with limited visibility compared to e-commerce platforms:
- **Passerby vs. Visitor Discrimination:** Differentiating between consumers transiting along commercial corridors versus those crossing physical store thresholds.
- **Dwell Time Granularity:** Quantifying customer visit durations to isolate quick errands (< 5 min) from active shopping visits (15–60 min).
- **500m Catchment Sizing:** Evaluating hourly pedestrian density within a 500-meter walkshed around target stores.
- **Micro-Geofence Conversions:** Calculating conversion rates from the 500m catchment into individual store perimeters (20m–55m radius).
- **Spatial Precision & Noise:** Mitigating urban GPS multipath degradation through kinematic filtering and native spatial data warehousing.

GeoPulse provides an end-to-end data pipeline that generates physically realistic mobile trajectories, performs distributed spatial joins in Apache Sedona, loads records into Snowflake utilizing native `GEOGRAPHY` types, transforms data via a dbt Medallion DAG, and visualizes mobility dynamics.

---

## 2. Technology Stack

- **Core Language:** Python 3.11.9
- **Distributed Spatial Computing:** Apache Sedona 1.9.1 on PySpark 3.5.1 (Scala 2.12.18, Java 11), including native `ST_H3CellIDs`
- **Hexagonal Spatial Indexing:** Uber H3 4.5.1 (configurable resolutions `6–12`, default `10` at ~66m edge length)
- **Workflow Orchestration:** Apache Airflow 2.10.5 (Docker Compose + PostgreSQL 15 + isolated `/opt/dbt_venv`)
- **Cloud Data Warehouse:** Snowflake Data Cloud (`GEOPULSE_DB`, `COMPUTE_WH`, `RAW`/`STAGING`/`ANALYTICS` schemas) with local fallback mode
- **Transformation Layer:** dbt Core 1.13 with `dbt-snowflake` 1.12.6 (`stg_catchment_matches+` topological builds)
- **Backend API & Frontend Dashboard:** Python `ThreadingHTTPServer` JSON API + React 18, Redux, Kepler.gl 3.2.0, Vite 5.4, OpenFreeMap basemaps
- **Quality Assurance & Testing:** Python `unittest` (`148` automated tests), Frontend `vitest` (`17` automated tests), and dbt schema & singular SQL tests (`84` nodes under `stg_catchment_matches+`)
- **Configuration & Security:** Process-scoped environment variables, strict `.gitignore` protecting credentials and datasets

---

## 3. End-to-End Architecture

```mermaid
flowchart TD
    A["1. Synthetic GPS Generation<br/>(Kinematics, Herald Sq POIs)"] --> B["2. Data Cleaning & Validation<br/>(Bounds, Timestamps, Jump Filters)"]
    B --> C["3. Snowflake Raw Telemetry<br/>(@GEOPULSE_RAW_STAGE, COPY INTO)"]
    B --> D["4. Apache Sedona Spatial Engine<br/>(PySpark 3.5.1, SedonaContext)"]
    D --> E["5. 500m Retail Catchment Joins<br/>(EPSG:32618 Buffers, ST_Intersects)"]
    E --> F["6. Snowflake Catchment Matches<br/>(RAW.GPS_CATCHMENT_MATCHES_RAW)"]
    C --> G["7. dbt Staging Layer<br/>(stg_gps_pings, stg_catchment_matches)"]
    F --> G
    G --> H["8. dbt Analytics Marts<br/>(mart_retail_poi_dwell, mart_hourly_store_visitors)"]
    H --> I["9. Hourly Visitor Metrics<br/>(500m Visitors, Geofence Hits, Conversions)"]
    I --> J["10. Validation & Quality Gates<br/>(50 Store-Hour Comparison, 148 Python Tests, 17 Frontend Tests)"]
    J --> K["11. Apache Airflow 2.10.5 DAG<br/>(6-Task Daily Orchestration + dbt build)"]
    K --> L["12. React + Kepler.gl 3.2.0 Dashboard<br/>(3D H3 Hexagons + 24-Hour Time Slider)"]
```

---

## 4. Key Project Metrics & Verified Ground Truth

| Metric Domain | Target Invariant | Verified Empirical Result | Status |
| :--- | :--- | :--- | :---: |
| **GPS Telemetry Generated** | Realistic kinematics & dwell times | **48,879 records** (Standard) / **250,000 records** (Large) | **PASS** |
| **Retail POI Anchors** | Herald Square commercial anchors | **10 retail stores** (Macy's, Apple, Zara, Target, Sephora, etc.) | **PASS** |
| **Catchment Buffer Radius** | Planar UTM Zone 18N metric buffer | **500.0 meters** radius per store | **PASS** |
| **Micro-Geofence Radius** | Physical store perimeter | **20.0 to 55.0 meters** radius per store | **PASS** |
| **Spatial Join Matches** | Sedona `ST_Intersects` join | **301,965 catchment-match records** (0 nulls) | **PASS** |
| **Micro-Geofence Hits** | Pings inside physical store boundaries | **12,511 records** | **PASS** |
| **Hourly Visitor Partitions** | 10 stores $\times$ 5 observation hours | **50 store-hour partitions** | **PASS** |
| **Python Baseline Comparison** | Bitwise match vs. reference baseline | **50 / 50 partitions match (100.0%, 0 mismatches)** | **PASS** |
| **Snowflake Raw Ingestion** | Live loading into `GEOPULSE_DB` | **301,965 rows loaded** (Account `MTQYIST-WL54051`) | **LIVE VERIFIED** |
| **dbt Models Executed** | Medallion transformation views & tables | **6 models total** (2 Day 3 models live verified) | **PASS** |
| **dbt Quality Tests** | Schema & custom singular tests | **21 / 21 selected tests passed** (0 errors, 0 warnings) | **PASS** |
| **Python Automated Tests** | Full Python regression suite | **148 passed, 0 failed, 0 errors** | **PASS** |
| **Frontend Automated Tests** | React + Kepler.gl + Time Slider (`vitest`) | **17 passed, 0 failed** (`5` test files) | **PASS** |
| **Airflow & dbt Orchestration** | 6-task daily DAG (`geopulse_daily_pipeline`) | **84 dbt nodes** (`stg_catchment_matches+`) | **PASS** |
| **Cloud Cost Governance** | Auto-suspension of `COMPUTE_WH` | Enforced in `finally` blocks; zero continuous compute | **PASS** |

---

## 5. Repository Structure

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
│   ├── dbt_project.yml                            # dbt project specification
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
│   ├── project_final_completion_report.md         # Master final project report (comprehensive review)
│   ├── week2_day3_live_validation_report.md       # Live Snowflake validation execution report
│   ├── week2_day3_hourly_visitor_analytics.md     # Week 2 Day 3 technical architecture document
│   ├── week2_day2_catchment_spatial_joins.md      # Week 2 Day 2 spatial join architecture document
│   ├── spatial_environment_verification.md        # Apache Sedona environment setup guide
│   └── snowflake_setup.md                         # Snowflake setup and DDL guide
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

## 6. Execution Instructions

### 6.1 Running the Automated Test Suite
Execute the complete 69-test automated test suite:
```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

### 6.2 Generating Synthetic GPS Telemetry
```bash
# Standard benchmark (48,879 records, 100 devices, 4 hours)
python src/data_generation/generate_gps_data.py --preset standard

# Large-scale benchmark (250,000 records)
python src/data_generation/generate_gps_data.py --devices 250 --duration 8.0 --target-records 250000 --output data/raw/gps_telemetry_large.csv
```

### 6.3 Executing Apache Sedona Spatial Catchment Joins
```bash
python src/processing/catchment_join_processor.py
```
*Generates 500m metric catchment polygons in EPSG:32618, executes spatial joins against GPS pings, and exports 301,965 matches to `data/processed/gps_catchment_matches.csv`.*

### 6.4 Validating Hourly Retail Visitor Baseline
```bash
python src/validation/validate_hourly_visitors.py
```
*Calculates independent ground-truth aggregates across all 50 store-hour partitions and exports `data/processed/reference_hourly_visitors.csv`.*

### 6.5 Compiling & Parsing dbt Models
```bash
cd dbt_geopulse
dbt parse
```

### 6.6 Running Live Snowflake Validation
To execute the live validation against Snowflake:
```powershell
# Set process-scoped password:
$env:SNOWFLAKE_PASSWORD = "YourPassword"

# Launch unified orchestrator:
.\scripts\run_day3_live_validation.ps1
```

---

## 7. Interactive Visualization

Generate the standalone interactive Kepler.gl mobility map:
```bash
python src/visualization/create_kepler_map.py --file data/sample/sample_gps_pings.csv
```
*Open `visualizations/kepler_mobility_map.html` in any browser to explore GPU-accelerated 3D device paths, velocity heatmaps, and retail geofence dwell points.*

### 7.1 Week 4 Live Dashboard (3D H3 Hexagons & 24-Hour Time Slider)
Launch the local JSON API (with `/api/h3-aggregation`) and React + Kepler.gl 3.2.0 dashboard:
```powershell
# Terminal 1: Start Python API backend (port 8000)
.\.venv\Scripts\python.exe -m backend.server

# Terminal 2: Start Vite React + Kepler.gl dashboard (port 5173)
cd frontend
npm run dev
```
*Supports configurable H3 resolution (`Res 8–11`, default `10` via Apache Sedona `ST_H3CellIDs` / `h3`), Strict Geofence vs 500m Catchment switching, and interactive 24-hour (`00:00–23:00 UTC`) playback with `0.5x`/`1x`/`2x` speed controls.*

---

## 8. Documentation Index

* [GeoPulse Completion Audit](GEOPULSE_COMPLETION_AUDIT.md)
* [Final Four Requirements Report](GEOPULSE_FINAL_FOUR_REQUIREMENTS_REPORT.md)
* [Snowflake Live Integration Report](SNOWFLAKE_LIVE_INTEGRATION_REPORT.md)
* [Week 4 Hourly Map Sync Fix Report](WEEK4_HOURLY_MAP_SYNC_FIX_REPORT.md)
* [Week 4 Slider Final Verification](WEEK4_SLIDER_FINAL_VERIFICATION.md)
* [Week 4 Day 3 Airflow & dbt Final Report](reports/WEEK4_DAY3_FINAL_REPORT.md)
* [Week 4 Day 4 H3 Spatial Aggregation & 3D Kepler Report](reports/WEEK4_DAY4_FINAL_REPORT.md)
* [Week 4 Day 5 24-Hour Time Slider & Animation Report](reports/WEEK4_DAY5_FINAL_REPORT.md)
* [Master Project Final Completion Report](docs/project_final_completion_report.md)
* [Week 2 Day 3 Live Snowflake Validation Report](docs/week2_day3_live_validation_report.md)
* [Week 2 Day 3 Hourly Visitor Analytics Architecture](docs/week2_day3_hourly_visitor_analytics.md)
* [Week 2 Day 2 Catchment Spatial Joins Technical Document](docs/week2_day2_catchment_spatial_joins.md)
* [Apache Sedona Spatial Environment Verification](docs/spatial_environment_verification.md)
* [Snowflake Infrastructure & Ingestion Setup](docs/snowflake_setup.md)

---

## 9. License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
