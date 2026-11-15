-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 06: Internal Stage Creation
-- Prepares secure internal Snowflake staging area for loading raw GPS telemetry files.
-- ==============================================================================

USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- Create Internal Named Stage
CREATE STAGE IF NOT EXISTS GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE
    FILE_FORMAT = GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
    DIRECTORY = (ENABLE = TRUE)
    COMMENT = 'Secure internal Snowflake staging area for raw GPS CSV files before loading';

-- ------------------------------------------------------------------------------
-- Loading Workflow Instructions:
-- To upload local CSV data into this internal stage using SnowSQL or Python CLI:
--
-- Via SnowSQL:
--   snowsql -a <account> -u <user> -d GEOPULSE_DB -s RAW -w GEOPULSE_WH
--   PUT file://c:/.../data/raw/gps_telemetry_standard.csv @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE AUTO_COMPRESS=TRUE;
--
-- Via GeoPulse Python Loader CLI:
--   python scripts/stage_and_load_snowflake.py --file data/raw/gps_telemetry_standard.csv
-- ------------------------------------------------------------------------------

-- Inspect Stage Contents (Run after staging files)
LIST @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE;
