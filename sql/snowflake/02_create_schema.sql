-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 02: Schema Creation (Medallion / Multi-tier Architecture)
-- ==============================================================================

USE DATABASE GEOPULSE_DB;

-- Schema 1: RAW - Landing zone for unmodified ingested GPS telemetry
CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW
    COMMENT = 'Raw landing zone for external GPS telemetry pings directly loaded from stage';

-- Schema 2: STAGING - Cleansed, typed, and spatially enriched tables (GEOGRAPHY data types)
CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING
    COMMENT = 'Cleansed staging layer containing GEOGRAPHY points, validated coordinates, and deduplicated records';

-- Schema 3: ANALYTICS - Business marts, retail store dimensions, and foot-traffic aggregates
CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.ANALYTICS
    COMMENT = 'Curated dimensional and analytical models for retail mobility reporting and Kepler.gl visualization';

-- Verification
SHOW SCHEMAS IN DATABASE GEOPULSE_DB;
