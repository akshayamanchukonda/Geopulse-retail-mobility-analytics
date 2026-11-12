-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 01: Database Creation
-- ==============================================================================

-- Set context (Adjust role / warehouse as appropriate for your Snowflake account)
-- USE ROLE ACCOUNTADMIN;
-- USE WAREHOUSE COMPUTE_WH;

-- Create GeoPulse Database with data retention and comment
CREATE DATABASE IF NOT EXISTS GEOPULSE_DB
    COMMENT = 'GeoPulse Retail Mobility Analytics Database - Week 1 Ingestion and Spatial Transformations'
    DATA_RETENTION_TIME_IN_DAYS = 1;

-- Verification
SHOW DATABASES LIKE 'GEOPULSE_DB';
