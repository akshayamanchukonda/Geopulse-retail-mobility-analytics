-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 05: Named File Formats
-- Defines standardized file parsing specifications for CSV and Parquet ingestion.
-- ==============================================================================

USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- 1. Standard CSV File Format for GPS Telemetry
CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
    TYPE = 'CSV'
    FIELD_DELIMITER = ','
    RECORD_DELIMITER = '\n'
    SKIP_HEADER = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    NULL_IF = ('NULL', 'null', '', '\\N')
    EMPTY_FIELD_AS_NULL = TRUE
    TRIM_SPACE = TRUE
    ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE
    DATE_FORMAT = 'AUTO'
    TIMESTAMP_FORMAT = 'AUTO'
    COMPRESSION = 'AUTO'
    COMMENT = 'Standard CSV parser for GeoPulse GPS telemetry files with header skipping and null handling';

-- 2. Optional Snappy Parquet File Format
CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.PARQUET_FORMAT_GEOPULSE
    TYPE = 'PARQUET'
    COMPRESSION = 'SNAPPY'
    COMMENT = 'Binary columnar Parquet parser for high-throughput mobile telemetry ingestion';

-- Verification
SHOW FILE FORMATS IN SCHEMA GEOPULSE_DB.RAW;
