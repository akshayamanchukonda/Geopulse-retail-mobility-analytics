# GeoPulse: Snowflake Spatial Data Engineering Setup Guide

This guide details the step-by-step execution workflow to configure Snowflake, create internal stages, load raw GPS telemetry datasets, and convert spatial coordinates into native Snowflake `GEOGRAPHY` objects.

> [!IMPORTANT]
> In accordance with project safety guidelines, all SQL scripts are pre-configured, modular, and safe to execute (`IF NOT EXISTS`). Do not run paid cloud operations or execute against production without authorized credentials.

---

## 1. Prerequisites

1. Access to a Snowflake account (Trial or Enterprise) with permissions to create databases, schemas, stages, and file formats (e.g. `SYSADMIN` or `ACCOUNTADMIN`).
2. SnowSQL CLI installed, or access to the Snowflake Web UI (Snowsight).
3. Local generated GPS dataset (e.g., `data/sample/sample_gps_pings.csv` or `data/raw/gps_telemetry_standard.csv`).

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
| **08** | `08_validate_loaded_data.sql` | Runs validation assertions (row counts, null checks, bounds) and spatial queries (`ST_DWITHIN`, `ST_DISTANCE`, `ST_MAKELINE`). |
| **ALL**| `day3_setup_all.sql` | Consolidated, safe, idempotent Day 3 DDL script for single-pass execution. |

---

## 2.1 Day 3 Infrastructure Specification

### Database & Schema Topology
* **Database:** `GEOPULSE_DB` (1-day standard Time Travel data retention)
* **Schemas:**
  * `GEOPULSE_DB.RAW`: Raw landing zone for staged telemetry files
  * `GEOPULSE_DB.STAGING`: Cleansed, typed, and spatially enriched layer
  * `GEOPULSE_DB.ANALYTICS`: Dimensional retail models, POI buffers, and foot-traffic marts

### Required Table Specifications
Both primary GPS tables share standardized core columns:

| Column Name | Data Type | Nullable | Description |
| :--- | :--- | :--- | :--- |
| `DEVICE_ID` | `VARCHAR(100)` | No | Pseudonymous mobile device identifier |
| `LATITUDE` | `FLOAT` | No | WGS-84 latitude in decimal degrees |
| `LONGITUDE` | `FLOAT` | No | WGS-84 longitude in decimal degrees |
| `PING_TIMESTAMP` | `TIMESTAMP_NTZ` | No | Observation timestamp in UTC |
| `LOCATION` | `GEOGRAPHY` | Yes (Raw) / No (Staging) | Native WGS-84 point: `ST_MAKEPOINT(LONGITUDE, LATITUDE)` |

### Spatial Points Order
> [!CRITICAL]
> Snowflake's `ST_MAKEPOINT` constructor strictly expects arguments in **(Longitude, Latitude)** order: `ST_MAKEPOINT(LONGITUDE, LATITUDE)`. Passing latitude first causes inverted hemisphere errors.

### Python Verification Procedure
Run the automated verification suite using native username/password authentication:

```powershell
$env:SNOWFLAKE_PASSWORD = "YourPassword"
.\.venv\Scripts\python.exe scripts\verify_snowflake_day3.py
Remove-Item env:SNOWFLAKE_PASSWORD
```

---

## 3. Staging and Loading Files

### Method A: Using SnowSQL CLI
Open a terminal and connect to your Snowflake account:

```bash
snowsql -a <your_account_identifier> -u <your_username> -r GEOPULSE_ADMIN_ROLE -w GEOPULSE_WH -d GEOPULSE_DB -s RAW
```

Upload the raw CSV file to the internal named stage:

```sql
PUT file://C:/Users/.../data/raw/gps_telemetry_standard.csv @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE AUTO_COMPRESS=TRUE OVERWRITE=TRUE;
```

Verify that the file is staged:

```sql
LIST @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE;
```

### Method B: Using GeoPulse Python Loader CLI

To inspect generated staging and loading commands without connecting (dry run):

```bash
python scripts/stage_and_load_snowflake.py --file data/sample/sample_gps_pings.csv
```

To execute against Snowflake once `.env` credentials are configured:

```bash
python scripts/stage_and_load_snowflake.py --file data/sample/sample_gps_pings.csv --execute
```

---

## 4. Executing the Loading Pipeline (Day 4)

### Automated Pipeline Execution
Run the complete ingestion and validation workflow via the official Python runner:

```powershell
$env:SNOWFLAKE_PASSWORD = "YourPassword"
.\.venv\Scripts\python.exe scripts\ingest_and_validate_day4.py
Remove-Item env:SNOWFLAKE_PASSWORD
```

### Manual SQL Ingestion Workflow

#### Step 1: Stage Upload (PUT)
Upload the standard telemetry CSV into the internal stage:
```sql
PUT file://C:/Users/.../data/raw/gps_telemetry_standard.csv @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE AUTO_COMPRESS=TRUE OVERWRITE=FALSE;
```

#### Step 2: Pre-Load Validation (Dry Run)
Before modifying the table, execute a validation pass:

```sql
COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW (
    DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION,
    HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE,
    NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE, _ROW_NUMBER
)
FROM (
    SELECT
        t.$1::VARCHAR(100),
        t.$2::FLOAT,
        t.$3::FLOAT,
        t.$4::TIMESTAMP_NTZ,
        ST_MAKEPOINT(t.$3::FLOAT, t.$2::FLOAT), -- Longitude ($3) first, Latitude ($2) second
        t.$5::FLOAT,
        t.$6::FLOAT,
        t.$7::FLOAT,
        t.$8::VARCHAR(32),
        t.$9::VARCHAR(64),
        t.$10::INTEGER,
        METADATA$FILENAME,
        METADATA$FILE_ROW_NUMBER
    FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE t
)
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
PATTERN = '.*gps_telemetry_standard[.]csv([.]gz)?'
VALIDATION_MODE = 'RETURN_ERRORS';
```

If 0 rows are returned, all 48,879 records conform to schema specifications.

#### Step 3: Production Bulk Load
Execute production ingestion into `RAW.GPS_PINGS_RAW`:

```sql
COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW (
    DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION,
    HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE,
    NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE, _ROW_NUMBER
)
FROM (
    SELECT
        t.$1::VARCHAR(100),
        t.$2::FLOAT,
        t.$3::FLOAT,
        t.$4::TIMESTAMP_NTZ,
        ST_MAKEPOINT(t.$3::FLOAT, t.$2::FLOAT),
        t.$5::FLOAT,
        t.$6::FLOAT,
        t.$7::FLOAT,
        t.$8::VARCHAR(32),
        t.$9::VARCHAR(64),
        t.$10::INTEGER,
        METADATA$FILENAME,
        METADATA$FILE_ROW_NUMBER
    FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE t
)
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
PATTERN = '.*gps_telemetry_standard[.]csv([.]gz)?'
ON_ERROR = 'CONTINUE'
PURGE = FALSE;
```

#### Step 4: Staging Merge & Deduplication
Execute spatial transformation into `STAGING.GPS_PINGS_STAGING`:

```sql
MERGE INTO GEOPULSE_DB.STAGING.GPS_PINGS_STAGING AS target
USING (
    SELECT
        DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION,
        HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE,
        NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE,
        ROW_NUMBER() OVER (
            PARTITION BY DEVICE_ID, PING_TIMESTAMP
            ORDER BY _INGESTED_AT DESC
        ) AS dedup_rank
    FROM GEOPULSE_DB.RAW.GPS_PINGS_RAW
    WHERE LATITUDE BETWEEN -90.0 AND 90.0
      AND LONGITUDE BETWEEN -180.0 AND 180.0
      AND DEVICE_ID IS NOT NULL
      AND PING_TIMESTAMP IS NOT NULL
) AS src
ON target.DEVICE_ID = src.DEVICE_ID
   AND target.PING_TIMESTAMP = src.PING_TIMESTAMP
WHEN NOT MATCHED AND src.dedup_rank = 1 THEN
    INSERT (
        DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION,
        HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE,
        NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE
    )
    VALUES (
        src.DEVICE_ID, src.LATITUDE, src.LONGITUDE, src.PING_TIMESTAMP,
        src.LOCATION, src.HORIZONTAL_ACCURACY, src.SPEED_MPS, src.HEADING,
        src.MOVEMENT_STATE, src.NEAREST_POI, src.DWELL_TIME_SEC, src._SOURCE_FILE
    );
```
COPY INTO GEOPULSE_DB.RAW.RAW_GPS_PINGS
FROM (
    SELECT
        t.$1::VARCHAR(64),
        t.$2::NUMBER(10, 6),
        t.$3::NUMBER(10, 6),
        t.$4::TIMESTAMP_NTZ,
        t.$5::FLOAT,
        t.$6::FLOAT,
        t.$7::FLOAT,
        t.$8::VARCHAR(32),
        t.$9::VARCHAR(64),
        t.$10::INTEGER,
        METADATA$FILENAME,
        METADATA$FILE_ROW_NUMBER
    FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE t
)
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
ON_ERROR = 'CONTINUE'
PURGE = FALSE;
```

---

## 5. Converting to Native Snowflake GEOGRAPHY

> [!WARNING]
> In GIS standards and Snowflake `GEOGRAPHY`, coordinate parameter order is **Longitude first, Latitude second**: `ST_MAKEPOINT(Long, Lat)`. Supplying `(Lat, Long)` will corrupt spatial calculations!

Execute the staging merge:

```sql
MERGE INTO GEOPULSE_DB.STAGING.STG_GPS_PINGS AS target
USING (
    SELECT
        DEVICE_ID,
        LAT,
        LONG,
        TIMESTAMP,
        ST_MAKEPOINT(LONG, LAT) AS LOCATION_GEO,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE,
        ROW_NUMBER() OVER (PARTITION BY DEVICE_ID, TIMESTAMP ORDER BY _INGESTED_AT DESC) AS dedup_rank
    FROM GEOPULSE_DB.RAW.RAW_GPS_PINGS
    WHERE LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
      AND DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
) AS src
ON target.DEVICE_ID = src.DEVICE_ID AND target.TIMESTAMP = src.TIMESTAMP
WHEN NOT MATCHED AND src.dedup_rank = 1 THEN
    INSERT (DEVICE_ID, LAT, LONG, TIMESTAMP, LOCATION_GEO, HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE, NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE)
    VALUES (src.DEVICE_ID, src.LAT, src.LONG, src.TIMESTAMP, src.LOCATION_GEO, src.HORIZONTAL_ACCURACY, src.SPEED_MPS, src.HEADING, src.MOVEMENT_STATE, src.NEAREST_POI, src.DWELL_TIME_SEC, src._SOURCE_FILE);
```

---

## 6. Post-Load Spatial Verification

Run the validation suite in `sql/snowflake/08_validate_loaded_data.sql`:
1. **Row Count Verification:** Confirm raw versus staged counts match.
2. **Quality Assertions:** Confirm `INVALID_LAT_COUNT = 0`, `INVALID_LONG_COUNT = 0`, and `NULL_GEOGRAPHY_COUNT = 0`.
3. **Geofencing Query:** Test `ST_DWITHIN(LOCATION_GEO, ST_MAKEPOINT(-73.9892, 40.7508), 35.0)` to verify spatial filtering around Macy's Flagship.
4. **Trajectory Query:** Test `ST_MAKELINE` to generate LineString geometries from ordered pings.
