# GeoPulse: Architecture & Technical Design Specification

## 1. Project Overview & Business Problem

**GeoPulse** is an enterprise spatial data engineering and hyper-local retail mobility analytics platform. In physical retail environments, commercial landlords and retailers suffer from an information vacuum compared to e-commerce:
- **Lack of foot-traffic visibility:** Inability to measure total passerby volume versus storefront entries.
- **Unknown customer dwell time:** Difficulty isolating quick errand passersby (< 5 min) from high-intent shoppers (15–60 min).
- **Unmapped multi-store shopping journeys:** Inability to analyze cross-shopping behaviors (e.g., Apple Store visitors subsequently visiting Starbucks or Zara).

GeoPulse bridges this gap by engineering an end-to-end spatial pipeline capable of generating, processing, enriching, modeling, and visualizing high-velocity mobile device GPS telemetry.

---

## 2. End-to-End System Architecture

```mermaid
flowchart TD
    subgraph DataGeneration ["Phase 2: Synthetic Telemetry Generation"]
        POIs["Retail POI Catalog<br/>(Herald Sq Corridor, NYC)"] --> Generator["SyntheticGPSGenerator<br/>(State Machine & Kinematics)"]
        Generator --> RawCSV["Raw CSV Telemetry<br/>(data/raw/)"]
        Generator --> SampleCSV["Sample Test CSV<br/>(data/sample/)"]
        Generator --> Validator["GPSDataValidator<br/>(Quality & Kinematic Gate)"]
        Validator --> ValidReport["Validation Report<br/>(reports/*.json)"]
    end

    subgraph SparkProcessing ["Phase 3: PySpark & Local Processing"]
        RawCSV --> SparkEngine["PySpark Processor<br/>(Schema & Window Lags)"]
        SparkEngine --> CleanCSV["Cleaned Telemetry<br/>(data/processed/)"]
    end

    subgraph SnowflakeCloud ["Phase 4: Snowflake Spatial Storage"]
        RawCSV -->|PUT / Staging| Stage["@GEOPULSE_RAW_STAGE<br/>(Internal Named Stage)"]
        Stage -->|COPY INTO| RawTable["RAW.RAW_GPS_PINGS<br/>(Landing Layer)"]
        RawTable -->|ST_MAKEPOINT Long, Lat| StagingTable["STAGING.STG_GPS_PINGS<br/>(GEOGRAPHY Point Type)"]
        DimPOIs["ANALYTICS.DIM_RETAIL_POI<br/>(Store Geofences)"] -.-> SpatialJoin["Spatial Distance & Geofences<br/>(ST_DWITHIN, ST_DISTANCE)"]
        StagingTable --> SpatialJoin
    end

    subgraph DBTTransformation ["Phase 5: dbt Transformations"]
        RawTable -.-> STG_Model["stg_gps_pings<br/>(Cleansed View)"]
        STG_Model --> INT_Model["int_device_movement<br/>(Window Trajectories)"]
        INT_Model --> FCT_Model["fct_device_mobility<br/>(Analytical Mart)"]
    end

    subgraph Visualization ["Phase 6: Kepler.gl Geospatial BI"]
        SampleCSV --> KeplerBuilder["KeplerMapBuilder<br/>(Config & HTML Generator)"]
        KeplerBuilder --> KeplerHTML["visualizations/kepler_mobility_map.html<br/>(Interactive Scrubber & Heatmap)"]
        KeplerBuilder --> KeplerConfig["visualizations/kepler_config.json<br/>(Kepler Schema Config)"]
    end
```

---

## 3. Component Deep Dive

### 3.1 Synthetic GPS Generation Engine (`src/data_generation/`)
- **Spatial Anchor:** Centered on the high-density Herald Square commercial corridor (Latitude: `40.750504`, Longitude: `-73.988045`).
- **Kinematic Plausibility:** Implements the Haversine great-circle formula and forward geodesic azimuth projections. Speeds are strictly bounded to urban pedestrian and transit physical dynamics (walking: $1.1 - 1.6\text{ m/s}$; dwelling jitter: $< 0.3\text{ m/s}$).
- **Indoor Multipath Noise:** Simulates GPS signal attenuation inside concrete/steel structures by degrading accuracy to $8.0 - 16.0\text{ m}$ and adding Gaussian coordinate jitter.
- **Reproducibility:** Seeded pseudo-random number generator (`--seed 42`) guarantees 100% deterministic outputs.

### 3.2 Quality Validation Engine (`src/validation/`)
Streaming line-by-line validation enforcing:
1. **Schema completeness:** `DeviceID`, `Lat`, `Long`, `Timestamp`.
2. **Geographical boundaries:** $-90.0 \le \text{Lat} \le 90.0$ and $-180.0 \le \text{Long} \le 180.0$.
3. **Temporal monotonicity:** Strict non-decreasing timestamps per device.
4. **Kinematic velocity filter:** Flags impossible coordinate jumps ($> 45\text{ m/s}$ or $162\text{ km/h}$).
5. **Uniqueness:** Deduplication on `(DeviceID, Timestamp)`.

### 3.3 PySpark & Local Processing Pipeline (`src/processing/`)
- **PySpark Architecture:** Implements `SparkSession` with explicit `StructType` schemas and Window functions (`Window.partitionBy("DeviceID").orderBy("Timestamp")`).
- **Resilient Fallback:** Provides a standard Python window-emulation engine for execution on developer environments without Java/Hadoop configurations.
- **Computed Attributes:** Generates `PingSequence`, `StepDistanceMeters`, and `CalculatedSpeed_mps`.

### 3.4 Snowflake Spatial Data Cloud (`sql/snowflake/`)
- **Medallion Architecture:**
  - `RAW`: Exact schema mirror from CSV landing files with audit columns (`_INGESTED_AT`, `_SOURCE_FILE`, `_ROW_NUMBER`).
  - `STAGING`: Strongly typed attributes, partitioned by `DATE(TIMESTAMP)`, and native `GEOGRAPHY` point geometry generated via `ST_MAKEPOINT(LONG, LAT)`.
  - `ANALYTICS`: Dimensional retail footprints (`STORE_CENTER`, `STORE_BOUNDARY`) and mobility marts.
- **Safe Execution:** All scripts use `IF NOT EXISTS` DDL, dry-run `VALIDATION_MODE = 'RETURN_ERRORS'`, and prevent unapproved cloud execution.

### 3.5 dbt Modeling Layer (`dbt_geopulse/`)
- **Staging (`stg_gps_pings.sql`):** Cleanses strings, standardizes nulls, filters boundary violations, and generates native Snowflake GEOGRAPHY points.
- **Intermediate (`int_device_movement.sql`):** Calculates trajectory metrics between consecutive pings using `LAG()` and Snowflake spatial `ST_DISTANCE()`.
- **Marts (`fct_device_mobility.sql`):** Produces surrogate primary keys (`MD5`), retail visit flags (`is_retail_visit`), and store geofence flags.

### 3.6 Kepler.gl Geospatial BI Visualizer (`src/visualization/`)
- Generates official Kepler.gl schema JSON (`visualizations/kepler_config.json`).
- Exports a standalone, dark-mode HTML map (`visualizations/kepler_mobility_map.html`) featuring point layers, heatmaps, trajectory paths, store buffers, and interactive timeline playback.

---

## 4. Telemetry Data Dictionary

| Column Name | Data Type | Mandatory | Range / Format | Description |
| :--- | :--- | :--- | :--- | :--- |
| `DeviceID` | VARCHAR(64) | YES | `DEV_000001` - `DEV_999999` | Anonymized pseudonymous mobile device identifier. |
| `Lat` | NUMBER(10, 6) | YES | `[-90.000000, 90.000000]` | WGS-84 latitude in decimal degrees. |
| `Long` | NUMBER(10, 6) | YES | `[-180.000000, 180.000000]` | WGS-84 longitude in decimal degrees. |
| `Timestamp` | TIMESTAMP_NTZ | YES | `YYYY-MM-DD HH24:MI:SS` | UTC observation timestamp. |
| `HorizontalAccuracy` | FLOAT | NO | `3.0 - 20.0` | GPS receiver horizontal accuracy estimate in meters. |
| `Speed_mps` | FLOAT | NO | `0.0 - 25.0` | Instantaneous device speed in meters per second. |
| `Heading` | FLOAT | NO | `0.0 - 359.9` | Travel direction azimuth in degrees from true North. |
| `MovementState` | VARCHAR(32) | NO | `DWELLING`, `WALKING`, `TRANSITING` | High-level mobility behavioral activity state. |
| `NearestPOI` | VARCHAR(64) | NO | `POI_MACYS_01`, etc. | Code of the closest retail Point of Interest. |
| `DwellTimeSec` | INTEGER | NO | $\ge 0$ | Cumulative dwell time in seconds at current location. |
