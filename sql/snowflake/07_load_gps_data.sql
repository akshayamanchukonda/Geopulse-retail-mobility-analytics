-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 07: GPS Telemetry Bulk Ingestion Pipeline (Day 4)
-- Database: GEOPULSE_DB | Schema: RAW
-- Target Table: GEOPULSE_DB.RAW.GPS_PINGS_RAW
-- Staging Table: GEOPULSE_DB.STAGING.GPS_PINGS_STAGING
-- CRITICAL: Native GEOGRAPHY constructed with Longitude first, Latitude second:
--           ST_MAKEPOINT(LONGITUDE, LATITUDE)
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- ------------------------------------------------------------------------------
-- Step 1: Pre-Load Validation (Dry Run via Temporary Table)
-- Validates staged file schema and format without modifying target table.
-- Returns parsing errors if malformed data exists.
-- Session-scoped temporary table enables direct COPY validation,
-- resolving Snowflake error 002302 (transformation queries do not support VALIDATION_MODE).
-- ------------------------------------------------------------------------------
CREATE OR REPLACE TEMPORARY TABLE GEOPULSE_DB.RAW.GPS_PINGS_VALIDATION_TMP (
    DEVICE_ID           VARCHAR(100),
    LATITUDE            FLOAT,
    LONGITUDE           FLOAT,
    PING_TIMESTAMP      TIMESTAMP_NTZ,
    HORIZONTAL_ACCURACY FLOAT,
    SPEED_MPS           FLOAT,
    HEADING             FLOAT,
    MOVEMENT_STATE      VARCHAR(32),
    NEAREST_POI         VARCHAR(64),
    DWELL_TIME_SEC      INTEGER
);

COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_VALIDATION_TMP
FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
PATTERN = '.*gps_telemetry_standard[.]csv([.]gz)?'
VALIDATION_MODE = 'RETURN_ERRORS';

-- ------------------------------------------------------------------------------
-- Step 2: Production Bulk Load
-- Ingests standard dataset into RAW landing table with audit lineage.
-- Executes only after pre-load validation passes with 0 errors.
-- ------------------------------------------------------------------------------
COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW (
    DEVICE_ID,
    LATITUDE,
    LONGITUDE,
    PING_TIMESTAMP,
    LOCATION,
    HORIZONTAL_ACCURACY,
    SPEED_MPS,
    HEADING,
    MOVEMENT_STATE,
    NEAREST_POI,
    DWELL_TIME_SEC,
    _SOURCE_FILE,
    _ROW_NUMBER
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
ON_ERROR = 'ABORT_STATEMENT'
PURGE = FALSE;

-- ------------------------------------------------------------------------------
-- Step 3: Ingestion Audit Check
-- Inspect load history, row counts, and status for GPS_PINGS_RAW
-- ------------------------------------------------------------------------------
SELECT
    FILE_NAME,
    ROW_COUNT,
    ROW_PARSED,
    ERROR_COUNT,
    STATUS,
    LAST_LOAD_TIME
FROM TABLE(INFORMATION_SCHEMA.COPY_HISTORY(
    TABLE_NAME => 'GPS_PINGS_RAW',
    START_TIME => DATEADD(HOURS, -24, CURRENT_TIMESTAMP())
))
ORDER BY LAST_LOAD_TIME DESC;

-- ------------------------------------------------------------------------------
-- Step 4: Spatial Transformation & Staging Merge
-- Merges validated records into STAGING.GPS_PINGS_STAGING.
-- Deduplicates on (DEVICE_ID, PING_TIMESTAMP) and preserves native GEOGRAPHY.
-- Idempotent: Can be safely rerun without creating duplicates.
-- ------------------------------------------------------------------------------
MERGE INTO GEOPULSE_DB.STAGING.GPS_PINGS_STAGING AS target
USING (
    SELECT
        DEVICE_ID,
        LATITUDE,
        LONGITUDE,
        PING_TIMESTAMP,
        LOCATION,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE,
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
        DEVICE_ID,
        LATITUDE,
        LONGITUDE,
        PING_TIMESTAMP,
        LOCATION,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE
    )
    VALUES (
        src.DEVICE_ID,
        src.LATITUDE,
        src.LONGITUDE,
        src.PING_TIMESTAMP,
        src.LOCATION,
        src.HORIZONTAL_ACCURACY,
        src.SPEED_MPS,
        src.HEADING,
        src.MOVEMENT_STATE,
        src.NEAREST_POI,
        src.DWELL_TIME_SEC,
        src._SOURCE_FILE
    );
