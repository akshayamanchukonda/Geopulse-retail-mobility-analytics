-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 07: COPY INTO Raw GPS Telemetry Loading Pipeline
-- Executes high-throughput bulk ingestion with error handling and audit metadata.
-- ==============================================================================

USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- ------------------------------------------------------------------------------
-- Step 1: Pre-Load Validation (Dry Run)
-- Validates staged files against table schema without modifying target table.
-- Returns parse errors if malformed data exists.
-- ------------------------------------------------------------------------------
COPY INTO GEOPULSE_DB.RAW.RAW_GPS_PINGS (
    DEVICE_ID,
    LAT,
    LONG,
    TIMESTAMP,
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
VALIDATION_MODE = 'RETURN_ERRORS';

-- ------------------------------------------------------------------------------
-- Step 2: Production Bulk Load
-- Executes actual loading with ON_ERROR resilience and lineage capture.
-- ------------------------------------------------------------------------------
COPY INTO GEOPULSE_DB.RAW.RAW_GPS_PINGS (
    DEVICE_ID,
    LAT,
    LONG,
    TIMESTAMP,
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

-- ------------------------------------------------------------------------------
-- Step 3: Ingestion Audit Check
-- Inspect loaded row counts and file statuses
-- ------------------------------------------------------------------------------
SELECT
    FILE_NAME,
    ROW_COUNT,
    ROW_PARSED,
    ERROR_COUNT,
    STATUS,
    LAST_LOAD_TIME
FROM TABLE(INFORMATION_SCHEMA.COPY_HISTORY(
    TABLE_NAME => 'RAW_GPS_PINGS',
    START_TIME => DATEADD(HOURS, -24, CURRENT_TIMESTAMP())
))
ORDER BY LAST_LOAD_TIME DESC;

-- ------------------------------------------------------------------------------
-- Step 4: Spatial Transformation & Staging Merge
-- Transforms raw coordinates into STAGING.STG_GPS_PINGS with ST_MAKEPOINT(LONG, LAT).
-- ------------------------------------------------------------------------------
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
        ROW_NUMBER() OVER (
            PARTITION BY DEVICE_ID, TIMESTAMP 
            ORDER BY _INGESTED_AT DESC
        ) AS dedup_rank
    FROM GEOPULSE_DB.RAW.RAW_GPS_PINGS
    WHERE LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
      AND DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
) AS src
ON target.DEVICE_ID = src.DEVICE_ID 
   AND target.TIMESTAMP = src.TIMESTAMP
WHEN NOT MATCHED AND src.dedup_rank = 1 THEN
    INSERT (
        DEVICE_ID,
        LAT,
        LONG,
        TIMESTAMP,
        LOCATION_GEO,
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
        src.LAT,
        src.LONG,
        src.TIMESTAMP,
        src.LOCATION_GEO,
        src.HORIZONTAL_ACCURACY,
        src.SPEED_MPS,
        src.HEADING,
        src.MOVEMENT_STATE,
        src.NEAREST_POI,
        src.DWELL_TIME_SEC,
        src._SOURCE_FILE
    );
