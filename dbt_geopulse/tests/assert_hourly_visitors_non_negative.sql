-- ==============================================================================
-- Singular Test: assert_hourly_visitors_non_negative
-- Validates that unique visitor counts, geofence visitor counts, and ping counts
-- are non-negative, and that unique visitors never exceed total catchment pings.
-- Returns failing rows (test passes when 0 rows returned).
-- ==============================================================================

SELECT
    store_hourly_sk,
    store_id,
    visit_date,
    visit_hour,
    unique_visitors,
    total_catchment_pings,
    geofence_unique_visitors,
    geofence_pings
FROM {{ ref('mart_hourly_store_visitors') }}
WHERE unique_visitors < 0
   OR total_catchment_pings < 0
   OR geofence_unique_visitors < 0
   OR geofence_pings < 0
   OR unique_visitors > total_catchment_pings
   OR geofence_unique_visitors > unique_visitors
   OR geofence_pings > total_catchment_pings
