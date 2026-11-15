# GeoPulse: Hyper-Local Retail Mobility Analytics

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Snowflake](https://img.shields.io/badge/Snowflake-GEOGRAPHY-29B5E8.svg)](https://www.snowflake.com/)
[![dbt](https://img.shields.io/badge/dbt-Snowflake_Adapter-FF694B.svg)](https://www.getdbt.com/)
[![Kepler.gl](https://img.shields.io/badge/Kepler.gl-Geospatial_BI-1FBAD6.svg)](https://kepler.gl/)
[![Tests](https://img.shields.io/badge/Tests-23%20Passed-brightgreen.svg)]()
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
        C -->|PUT| G["@GEOPULSE_RAW_STAGE<br/>(Internal Stage)"]
        G -->|COPY INTO| H["RAW.RAW_GPS_PINGS<br/>(Landing Table)"]
        H -->|ST_MAKEPOINT Long, Lat| I["STAGING.STG_GPS_PINGS<br/>(GEOGRAPHY Points)"]
    end

    subgraph S4 ["4. dbt Transformation"]
        H -.-> J["stg_gps_pings (View)"]
        J --> K["int_device_movement (View)"]
        K --> L["fct_device_mobility (Table)"]
    end

    subgraph S5 ["5. Geospatial BI"]
        C --> M["KeplerMapBuilder"]
        M --> N["kepler_mobility_map.html<br/>(Interactive Map)"]
        M --> O["kepler_config.json<br/>(Kepler Config)"]
    end
```

---

## 4. Project Directory Structure

```
Geopulse-retail-mobility-analytics/
├── .env.example                       # Template environment configuration (no secrets committed)
├── .gitignore                          # Protects virtualenvs, credentials, and generated datasets
├── README.md                           # Main project documentation
├── pyproject.toml                      # Modern packaging and tool configuration
├── requirements.txt                    # Core production dependencies
├── requirements-dev.txt                # Development, linting, and testing dependencies
├── setup.py                            # Package setup configuration
│
├── config/
│   ├── settings.py                     # Centralized project configuration, paths, and defaults
│   └── profiles.yml.example            # Example dbt Snowflake profile
│
├── data/
│   ├── raw/                            # Generated raw GPS telemetry (gitignored)
│   ├── processed/                      # Cleansed, window-enriched telemetry (gitignored)
│   ├── sample/                         # Lightweight test sample datasets
│   └── reference/
│       └── retail_locations.csv        # POI catalog with store coordinates and radii
│
├── dbt_geopulse/                       # Complete dbt transformation project
│   ├── dbt_project.yml                 # dbt project specification
│   ├── packages.yml                    # dbt dependencies (dbt_utils)
│   └── models/
│       ├── sources.yml                 # Snowflake raw source table declarations
│       ├── staging/
│       │   ├── stg_gps_pings.sql       # Cleansed view with ST_MAKEPOINT(Long, Lat)
│       │   └── staging_schema.yml      # Schema tests & column documentation
│       ├── intermediate/
│       │   └── int_device_movement.sql # Window lag trajectory distance & speed calculations
│       └── marts/
│           ├── fct_device_mobility.sql # Analytical mobility fact table with retail visit flags
│           └── mart_schema.yml         # Mart schema tests
│
├── docs/
│   ├── architecture.md                 # Detailed technical design & data dictionary
│   ├── snowflake_setup.md              # Snowflake setup, staging, and COPY INTO guide
│   └── execution_guide.md              # Step-by-step developer execution guide
│
├── reports/
│   └── week1_verification_report.md    # Empirical Week 1 test & benchmark verification report
│
├── scripts/
│   └── stage_and_load_snowflake.py     # Snowflake staging and loading CLI utility
│
├── src/
│   ├── __init__.py
│   ├── data_generation/
│   │   ├── __init__.py
│   │   ├── generate_gps_data.py        # Core synthetic GPS trajectory generation CLI
│   │   └── poi_catalog.py              # Retail store points of interest & geofence catalog
│   ├── processing/
│   │   ├── __init__.py
│   │   └── spark_processor.py          # PySpark and local Window trajectory processor
│   ├── validation/
│   │   ├── __init__.py
│   │   └── validate_gps_data.py        # Streaming data quality & kinematic validation engine
│   ├── visualization/
│   │   ├── __init__.py
│   │   └── create_kepler_map.py        # Kepler.gl JSON config and interactive HTML builder
│   └── utils/
│       ├── __init__.py
│       ├── geo_utils.py                # Geodesic Haversine, bearing, and projection math
│       └── logger.py                   # Standardized structured logging
│
├── sql/
│   └── snowflake/
│       ├── 01_create_database.sql      # Database DDL
│       ├── 02_create_schema.sql        # Medallion schemas (RAW, STAGING, ANALYTICS)
│       ├── 03_create_raw_table.sql     # RAW_GPS_PINGS table with audit metadata
│       ├── 04_create_geography_points.sql # Staging table with ST_MAKEPOINT(Long, Lat)
│       ├── 05_create_file_format.sql   # CSV_FORMAT_GEOPULSE named file format
│       ├── 06_create_stage.sql         # GEOPULSE_RAW_STAGE internal stage
│       ├── 07_load_gps_data.sql        # Dry-run validation and production COPY INTO
│       └── 08_validate_loaded_data.sql # Post-load assertions & spatial intelligence queries
│
├── tests/                              # Python unittest test suite (23 tests)
│   ├── __init__.py
│   ├── test_dbt_structure.py           # dbt project and SQL DAG validation
│   ├── test_geo_utils.py               # Geodesic distance and coordinate math tests
│   ├── test_gps_generation.py          # Generator schema, continuity, and reproducibility tests
│   ├── test_gps_validation.py          # Validation engine tests (nulls, ranges, duplicates)
│   ├── test_spark_processing.py        # PySpark / local engine window enrichment tests
│   └── test_visualization.py           # Kepler config schema and HTML map generation tests
│
└── visualizations/
    ├── kepler_mobility_map.html        # Interactive dark-theme geospatial visualization
    └── kepler_config.json              # Official Kepler.gl schema configuration
```

---

## 5. Installation & Environment Setup

### 5.1 Clone Repository
```bash
git clone https://github.com/your-username/Geopulse-retail-mobility-analytics.git
cd Geopulse-retail-mobility-analytics
```

### 5.2 Create Virtual Environment
```bash
# macOS/Linux
python3 -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 5.3 Install Dependencies
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### 5.4 Environment Configuration
```bash
Copy-Item .env.example .env   # Windows
cp .env.example .env          # Linux/macOS
```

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

### 6.5 Snowflake Infrastructure & Setup (Day 3)
Execute Day 3 infrastructure deployment and verification against Snowflake:

```bash
# Consolidated DDL deployment via Python:
python scripts/setup_snowflake_day3.py

# Independent post-deployment schema and GEOGRAPHY verification:
python scripts/verify_snowflake_day3.py
```
For complete SQL execution instructions and DDL architecture, see [`docs/snowflake_setup.md`](docs/snowflake_setup.md).

### 6.6 dbt Project Transformation
Once Snowflake credentials are configured:

```bash
cd dbt_geopulse
dbt debug
dbt run
dbt test
```

---

## 7. Running the Test Suite

Execute the complete 29-test unit test suite using Python's native test runner:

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
| **Snowflake SQL Suite (Day 3)** | DDL for DB, RAW, STAGING, tables & GEOGRAPHY | Hardened with `IF NOT EXISTS`; `ST_MAKEPOINT(Long, Lat)` | **PASS (100%)** |
| **Snowflake Infrastructure Setup** | Automated Python DDL runner & verification | Verified schema structure, constraints, and `LOCATION GEOGRAPHY` | **READY** |
| **dbt Architecture** | Staging, intermediate, and marts DAG | Verified model lineage and schema tests | **READY** |
| **Kepler.gl Map** | Interactive visualization & timeline scrubber | Generated 679 KB standalone HTML map (3,000 pings) | **PASS (100%)** |
| **Automated Unit Tests** | Unittest test pass rate | **29 passed, 0 failed, 0 errors** | **PASS (100%)** |

For the full detailed verification audit, see [`reports/week1_verification_report.md`](reports/week1_verification_report.md).
