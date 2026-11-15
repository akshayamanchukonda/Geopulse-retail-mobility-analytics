-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Snowflake Read-Only Connection Verification Query Worksheet
-- Account: MTQYIST-WL54051 | User: Akshaya131207 | Warehouse: COMPUTE_WH
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;

SELECT
    CURRENT_ACCOUNT() AS ACCOUNT_NAME,
    CURRENT_USER() AS USER_NAME,
    CURRENT_ROLE() AS ACTIVE_ROLE,
    CURRENT_WAREHOUSE() AS ACTIVE_WAREHOUSE,
    CURRENT_DATABASE() AS ACTIVE_DATABASE,
    CURRENT_SCHEMA() AS ACTIVE_SCHEMA,
    CURRENT_VERSION() AS SNOWFLAKE_VERSION;
