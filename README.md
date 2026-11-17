# GeoPulse: Hyper-Local Retail Mobility Analytics

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Snowflake](https://img.shields.io/badge/Snowflake-GEOGRAPHY-29B5E8.svg)](https://www.snowflake.com/)
[![dbt](https://img.shields.io/badge/dbt-Snowflake_Adapter-FF694B.svg)](https://www.getdbt.com/)
[![Kepler.gl](https://img.shields.io/badge/Kepler.gl-Geospatial_BI-1FBAD6.svg)](https://kepler.gl/)
[![Tests](https://img.shields.io/badge/Tests-42%20Passed-brightgreen.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> **GeoPulse** is an enterprise spatial data engineering and hyper-local retail mobility analytics platform focused on ingesting, processing, modeling, and visualizing mobile device telemetry to deliver actionable foot-traffic intelligence, visit dwell times, and cross-shopping journey analytics for physical retail commercial hubs.

---

## 1. Project Overview & Business Problem

In physical brick-and-mortar retail corridors and shopping malls, property managers, commercial leasing teams, and retail brands operate with minimal visibility compared to their e-commerce counterparts:
- **Passerby vs. Visitor Traffic:** Inability to reliably differentiate between consumers passing along commercial corridors versus those entering store premises.
- **Dwell Time Granularity:** Inability to measure customer visit durations, separating quick errands (< 5 min) from high-intent shopping visits (15–60 min).
- **Cross-Store Journeys:** Lack of attribution across multiple shopping stops (e.g., Apple Store visitors subsequently visiting Starbucks, Target, or Zara).
- **Spatial Precision:** GPS multipath noise and signal degradation inside concrete/steel buildings requires specialized geospatial data engineering.

GeoPulse provides an end-to-end data pipeline that models realistic mobile device movement, cleanses and processes high-velocity telemetry, loads data into Snowflake using native `GEOGRAPHY` objects, performs dbt medallion transformations, and visualizes mobility dynamics via Kepler.gl.

---

## 2. Technology Stack

- **Data Generation & Modeling:** Python 3 (Pure Python standard library with zero mandatory external dependencies for core generation)
- **Distributed & Local Processing:** PySpark DataFrames (with automatic local Window-emulation fallback)
- **Cloud Data Warehouse:** Snowflake Data Cloud with native `GEOGRAPHY` support, `ST_MAKEPOINT`, `ST_DISTANCE`, `ST_DWITHIN`, and clustering keys
- **Transformation & Modeling Layer:** dbt (data build tool) with `dbt-snowflake` adapter
- **Geospatial BI Visualization:** Kepler.gl, Leaflet, CartoDB Dark Matter tiles
- **Quality Assurance & Testing:** Python `unittest`, strict coordinate & kinematic validation
- **Configuration & Secrets:** `python-dotenv`, YAML, Git (.gitignore protecting credentials)

---

## 3. Architecture & End-to-End Workflow

```mermaid
flowchart LR
    subgraph S1 ["1. Synthetic Generation"]
        A["Retail POI Catalog<br/>(Herald Sq, NYC)"] --> B["SyntheticGPSGenerator<br/>(Kinematics & Dwells)"]
        B --> C["Raw GPS CSV<br/>(data/raw/)"]
    end

    subgraph S2 ["2. Processing & QA"]
        C --> D["GPSDataValidator<br/>(Bounds & Jumps)"]
        C --> E["PySpark / Local Processor<br/>(Window Trajectories)"]
        E --> F["Cleaned Telemetry<br/>(data/processed/)"]
    end

    subgraph S3 ["3. Snowflake Storage"]
        C -->|GZIP PUT| G["@GEOPULSE_RAW_STAGE<br/>(Internal Stage)"]
        G -->|Validation Temp Table| V["GPS_PINGS_VALIDATION_TMP<br/>(RETURN_ERRORS)"]
        V -->|COPY INTO| H["RAW.GPS_PINGS_RAW<br/>(48,879 Rows Landed)"]
        H -->|Spatial MERGE Long, Lat| I["STAGING.GPS_PINGS_STAGING<br/>(48,879 GEOGRAPHY Points)"]
    end

    subgraph S4 ["4. dbt Transformation"]
        H -.-> J["stg_gps_pings (View)"]
        J --> K["int_device_movement (View)"]
        K --> L["fct_device_mobility (Table)"]
        L --> M["mart_retail_poi_dwell (Table)"]
    end

    subgraph S5 ["5. Geospatial BI"]
        C --> N["KeplerMapBuilder"]
        N --> O["kepler_mobility_map.html<br/>(Interactive Map)"]
        N --> P["kepler_config.json<br/>(Kepler Config)"]
    end
```

---

## 4. Project Directory Structure

```
Geopulse-retail-mobility-analytics/
├── .env.example                               # Template environment configuration (no secrets committed)
├── .gitignore                                 # Protects virtualenvs, credentials, and generated datasets
├── README.md                                  # Main project documentation
├── pyproject.toml                             # Modern packaging and tool configuration
├── requirements.txt                           # Core production dependencies
├── requirements-dev.txt                       # Development, linting, and testing dependencies
├── setup.py                                   # Package setup configuration
│
├── config/
│   ├── settings.py                            # Centralized project configuration, paths, and defaults
│   └── profiles.yml.example                   # Example dbt Snowflake profile
│
├── data/
│   ├── raw/                                   # Generated raw GPS telemetry (gitignored)
│   ├── processed/                             # Cleansed, window-enriched telemetry (gitignored)
│   ├── sample/                                # Lightweight test sample datasets
│   └── reference/
│       └── retail_locations.csv               # POI catalog with store coordinates and radii
│
├── dbt_geopulse/                              # Complete dbt transformation project
│   ├── dbt_project.yml                        # dbt project specification
│   ├── packages.yml                           # dbt dependencies (dbt_utils 1.1.1)
│   ├── package-lock.yml                       # Locked package lockfile
│   ├── profiles.yml.example                   # Sanitized dbt profile template
│   ├── models/
│   │   ├── sources.yml                        # RAW_GPS_PINGS and GPS_PINGS_RAW source schema definitions
│   │   ├── staging/
│   │   │   ├── stg_gps_pings.sql              # Cleansed view with ST_MAKEPOINT(Long, Lat)
│   │   │   └── staging_schema.yml             # Staging schema tests & column documentation
│   │   ├── intermediate/
│   │   │   ├── int_device_movement.sql        # Window lag trajectory distance & speed calculations
│   │   │   └── intermediate_schema.yml        # Intermediate schema tests & documentation
│   │   └── marts/
│   │       ├── fct_device_mobility.sql        # Analytical mobility fact table with retail visit flags
│   │       ├── mart_retail_poi_dwell.sql      # Daily retail POI foot traffic & dwell metrics mart
│   │       └── mart_schema.yml                # Mart schema tests & documentation
│   └── tests/
│       ├── assert_chronological_timestamps.sql # Singular test: timestamps not in future or ancient
│       ├── assert_kinematic_speed_bounds.sql   # Singular test: speed non-negative and <= 100 m/s
│       ├── assert_no_duplicate_pings.sql       # Singular test: uniqueness of (device_id, observed_at)
│       ├── assert_valid_coordinates.sql        # Singular test: WGS-84 coordinate bounds
│       └── assert_valid_geography_location.sql # Singular test: non-null location_geo objects
│
├── docs/
│   ├── architecture.md                        # Detailed technical design & data dictionary
│   ├── snowflake_setup.md                     # Snowflake setup, staging, and COPY INTO guide
│   ├── dbt_setup.md                           # dbt setup, DAG compilation, and execution instructions
│   └── execution_guide.md                     # Step-by-step developer execution guide
│
├── reports/
│   ├── geopulse_week1_master_technical_delivery_report.md # Comprehensive Week 1 technical master delivery report
│   ├── week1_day1_report.md                   # Day 1 data synthesis report
│   ├── week1_day2_report.md                   # Day 2 PySpark and Kepler.gl report
│   ├── week1_day3_report.md                   # Day 3 Snowflake DDL report
│   └── week1_verification_report.md           # Empirical Week 1 test & benchmark verification report
│
├── scripts/
│   ├── ingest_and_validate_day4.py            # Automated Snowflake stage PUT, COPY INTO, and MERGE runner
│   ├── stage_and_load_snowflake.py            # Snowflake staging and loading CLI utility
│   ├── verify_snowflake_day3.py               # Automated Day 3 Snowflake object verification
│   └── verify_snowflake_day4.py               # Day 4 validation query script
│
├── src/
│   ├── __init__.py
│   ├── data_generation/
│   │   ├── __init__.py
│   │   ├── generate_gps_data.py               # Core synthetic GPS trajectory generation CLI
│   │   └── poi_catalog.py                     # Retail store points of interest & geofence catalog
│   ├── processing/
│   │   ├── __init__.py
│   │   └── spark_processor.py                 # PySpark and local Window trajectory processor
│   ├── validation/
│   │   ├── __init__.py
│   │   └── validate_gps_data.py               # Streaming data quality & kinematic validation engine
│   ├── visualization/
│   │   ├── __init__.py
│   │   └── create_kepler_map.py               # Kepler.gl JSON config and interactive HTML builder
│   └── utils/
│       ├── __init__.py
│       ├── geo_utils.py                       # Geodesic Haversine, bearing, and projection math
│       └── logger.py                          # Standardized structured logging
│
├── sql/
│   └── snowflake/
│       ├── 01_create_database.sql             # Database DDL
│       ├── 02_create_schema.sql               # Medallion schemas (RAW, STAGING, ANALYTICS)
│       ├── 03_create_raw_table.sql            # GPS_PINGS_RAW table with audit metadata
│       ├── 04_create_geography_points.sql     # Staging table with ST_MAKEPOINT(Long, Lat)
│       ├── 05_create_file_format.sql          # CSV_FORMAT_GEOPULSE named file format
│       ├── 06_create_stage.sql                # GEOPULSE_RAW_STAGE internal stage
│       ├── 07_load_gps_data.sql               # Hardened COPY INTO and MERGE operations
│       ├── 08_validate_loaded_data.sql        # Post-load assertions & spatial intelligence queries
│       └── day3_setup_all.sql                 # Consolidated single-pass Day 3 setup
│
├── tests/                                     # Python unittest test suite (41 tests)
│   ├── __init__.py
│   ├── test_dbt_structure.py                  # dbt models, sources, singular tests, and DAG dependencies
│   ├── test_geo_utils.py                      # Geodesic distance and coordinate math tests
│   ├── test_gps_generation.py                 # Generator schema, continuity, and reproducibility tests
│   ├── test_gps_validation.py                 # Validation engine tests (nulls, ranges, duplicates)
│   ├── test_snowflake_day3_structure.py       # Snowflake Day 3 DDL syntax and idempotency tests
│   ├── test_snowflake_day4_ingestion.py       # Ingestion patterns, staging MERGE, and trajectory queries
│   ├── test_spark_processing.py               # PySpark / local engine window enrichment tests
│   └── test_visualization.py                  # Kepler config schema and HTML map generation tests
│
└── visualizations/
    ├── kepler_config.json                     # Kepler.gl visual layer configuration
    └── kepler_mobility_map.html               # Standalone interactive GPU-accelerated mobility map
```

---

## 5. Dataset Specifications

| Dataset | Presets | Records | Devices | Duration | Intended Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Sample Dataset** | `--preset sample` | **1,846** | 15 | 0.5 Hours | Rapid testing & CI/CD pipeline |
| **Standard Dataset** | `--preset standard` | **48,879** | 100 | 4.0 Hours | Production benchmark & Snowflake loading |
| **Large Benchmark** | `--devices 250 --target-records 250000` | **250,000** | 246 | 8.0 Hours | Scalability testing & Spark performance |

---

## 6. Execution Instructions

### 6.1 Synthetic GPS Data Generation
Generate reproducible mobile device movement datasets:

```bash
# 1. Quick test sample (1,846 records, 15 devices)
python src/data_generation/generate_gps_data.py --preset sample

# 2. Standard benchmark (48,879 records, 100 devices, 4 hours)
python src/data_generation/generate_gps_data.py --preset standard

# 3. Large-scale benchmark (250,000 to 1,000,000 records)
python src/data_generation/generate_gps_data.py --devices 250 --duration 8.0 --target-records 250000 --output data/raw/gps_telemetry_large.csv
```

### 6.2 Data Quality Validation
Run the streaming validator to inspect schema conformity, bounds, duplicates, and kinematic jumps:

```bash
python src/validation/validate_gps_data.py data/sample/sample_gps_pings.csv
python src/validation/validate_gps_data.py data/raw/gps_telemetry_standard.csv
```

### 6.3 PySpark & Local Processing Pipeline
Execute the data processing pipeline to remove duplicates, enforce types, and calculate window lag trajectory metrics:

```bash
python src/processing/spark_processor.py data/raw/gps_telemetry_standard.csv
```
*Output:* `data/processed/cleaned_gps_telemetry.csv`

### 6.4 Kepler.gl Geospatial Map
Generate the interactive HTML visualization and Kepler JSON configuration:

```bash
python src/visualization/create_kepler_map.py --file data/sample/sample_gps_pings.csv
```

**How to open:**
- Double-click or open `visualizations/kepler_mobility_map.html` in any browser.
- Or upload `data/sample/sample_gps_pings.csv` together with `visualizations/kepler_config.json` to [https://kepler.gl/demo](https://kepler.gl/demo).

### 6.5 Snowflake Ingestion & Spatial Analytics (Day 4)
Execute Day 4 automated data ingestion and spatial analytics verification:

```bash
# Automated ingestion into RAW and MERGE into STAGING:
python scripts/ingest_and_validate_day4.py
```
For complete SQL execution instructions and DDL architecture, see [`docs/snowflake_setup.md`](docs/snowflake_setup.md).

### 6.6 dbt Project Transformation & Testing (Day 5)
Validate, compile, and execute the dbt transformation DAG:

```bash
# Parse dbt project and validate models, sources, and tests:
dbt parse --project-dir dbt_geopulse --profiles-dir dbt_geopulse

# Execute transformations and run data-quality tests against Snowflake:
cd dbt_geopulse
dbt run
dbt test
```

---

## 7. Running the Test Suite

Execute the complete 42-test unit test suite using Python's native test runner:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

---

## 8. Actual Week 1 Verification Status

| Component | Target Metric | Measured Result | Status |
| :--- | :--- | :--- | :--- |
| **Synthetic GPS Generator** | Realistic kinematics & retail stops | 48,879 records in 2.1s; 250k in 9.0s | **PASS (100%)** |
| **Data Quality Validation** | 0 critical errors on standard data | 48,879/48,879 valid records | **PASS (100%)** |
| **Kinematic Plausibility** | Speed threshold $\le 45\text{ m/s}$ | Mean walking speed $1.22\text{ m/s}$ | **PASS (100%)** |
| **Trajectory Processing Pipeline** | Window lag attributes & deduplication | Enriched `PingSequence`, `CalculatedSpeed_mps` (Native PySpark 3.5.1 on Adoptium OpenJDK 17) | **PASS (100%)** |
| **Snowflake SQL Suite (Day 3/4)** | DDL & Ingestion for DB, RAW, STAGING & GEOGRAPHY | Hardened with `IF NOT EXISTS`; `ST_MAKEPOINT(Long, Lat)` | **PASS (100%)** |
| **Snowflake Ingestion Pipeline** | Live automated COPY INTO & MERGE | **48,879 records in RAW and 48,879 in STAGING** (0 errors, 100 devices) | **LIVE VERIFIED** |
| **dbt Architecture** | Staging, intermediate, and marts DAG | 4 models, 5 singular SQL tests, generic schema tests | **PASS (100%)** |
| **Kepler.gl Map** | Interactive visualization & timeline scrubber | Generated 679 KB standalone HTML map (3,000 pings) | **PASS (100%)** |
| **Automated Unit Tests** | Unittest test pass rate | **42 passed, 0 failed, 0 errors** | **PASS (100%)** |

For the full detailed technical audit, see [`reports/geopulse_week1_master_technical_delivery_report.md`](reports/geopulse_week1_master_technical_delivery_report.md).
