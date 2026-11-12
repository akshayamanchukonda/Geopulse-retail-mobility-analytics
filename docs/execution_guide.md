# GeoPulse: End-to-End Execution Guide (Week 1)

This guide provides reproducible, copy-pasteable instructions for setting up the environment, generating synthetic data, running the processing pipelines, creating Kepler.gl visualizations, and running the test suite.

---

## 1. Environment Setup

### 1.1 Clone and Navigate
```bash
git clone https://github.com/your-username/Geopulse-retail-mobility-analytics.git
cd Geopulse-retail-mobility-analytics
```

### 1.2 Virtual Environment & Dependencies
Create and activate a virtual environment:

```bash
# macOS / Linux
python3 -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Install runtime and development packages:

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### 1.3 Configuration
Copy the template configuration file:

```bash
# Windows
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

---

## 2. Synthetic GPS Data Generation

The generator creates realistic mobile device movements around the Herald Square Retail Corridor in NYC.

### 2.1 Fast Sample Dataset (1,846 records, 15 devices)
```bash
python src/data_generation/generate_gps_data.py --preset sample
```
*Output:* `data/sample/sample_gps_pings.csv`

### 2.2 Standard Benchmark Dataset (~48,800 records, 100 devices, 4 hours)
```bash
python src/data_generation/generate_gps_data.py --preset standard
```
*Output:* `data/raw/gps_telemetry_standard.csv`

### 2.3 Large-Scale Generation (~250,000 to 1,000,000 records)
```bash
# 250,000 records
python src/data_generation/generate_gps_data.py --devices 250 --duration 8.0 --target-records 250000 --output data/raw/gps_telemetry_large.csv

# 1,000,000 records (scale target)
python src/data_generation/generate_gps_data.py --devices 500 --duration 12.0 --target-records 1000000 --output data/raw/gps_telemetry_1M.csv
```

### 2.4 Custom Parameters & Reproducibility
```bash
python src/data_generation/generate_gps_data.py --devices 30 --duration 2.5 --interval 30 --seed 42 --output data/raw/custom_run.csv
```

---

## 3. Data Quality Validation

Validate generated or received GPS datasets against coordinate boundaries, nulls, temporal monotonicity, and kinematic jump limits:

```bash
# Validate Sample Dataset
python src/validation/validate_gps_data.py data/sample/sample_gps_pings.csv

# Validate Standard Dataset
python src/validation/validate_gps_data.py data/raw/gps_telemetry_standard.csv
```

A detailed JSON report is automatically saved to `reports/validation_report_<filename>.json`.

---

## 4. PySpark & Local Data Processing Pipeline

Run the data processor to enforce explicit schemas, drop duplicates, and compute sequential trajectory attributes (`PingSequence`, `StepDistanceMeters`, `CalculatedSpeed_mps`):

```bash
# Process standard raw telemetry
python src/processing/spark_processor.py data/raw/gps_telemetry_standard.csv
```

*Output:* `data/processed/cleaned_gps_telemetry.csv` (and `.parquet` if `pyarrow` is installed).

---

## 5. Kepler.gl Geospatial Visualization

Build the interactive map and Kepler.gl JSON configuration:

```bash
# Generate map using sample dataset
python src/visualization/create_kepler_map.py --file data/sample/sample_gps_pings.csv
```

### Exploring the Map:
1. **Interactive HTML Map:** Open `visualizations/kepler_mobility_map.html` in any web browser.
   - Use the **Time Scrubber** or click **Play** to animate devices over time.
   - Toggle layers: **Device GPS Points**, **Foot Traffic Heatmap**, **Movement Trajectories**, **Retail Store Geofences**.
   - Filter by specific device ID.
   - Click any point or store to inspect dwell times, velocities, and store attributes.
2. **Kepler.gl Cloud Exploration:** Open [https://kepler.gl/demo](https://kepler.gl/demo) and upload `data/sample/sample_gps_pings.csv` together with `visualizations/kepler_config.json`.

---

## 6. Snowflake Staging & Bulk Ingestion Workflow

To inspect the generated SQL staging and loading commands without connecting (safe dry run):

```bash
python scripts/stage_and_load_snowflake.py --file data/sample/sample_gps_pings.csv
```

To execute the SQL scripts in Snowflake, see `docs/snowflake_setup.md`.

---

## 7. dbt Transformation Project Setup

The dbt project is located in `dbt_geopulse/`.
Once Snowflake credentials are configured in `.env` or `~/.dbt/profiles.yml`:

```bash
cd dbt_geopulse

# Check connection
dbt debug

# Run staging, intermediate, and marts models
dbt run

# Run data quality & schema tests
dbt test
```

---

## 8. Running the Automated Unit Test Suite

Run all unit tests using Python's native `unittest` runner:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

All 23 tests across data generation, coordinate validation, Spark processing, dbt structure, and Kepler visualization should pass with `OK`.
