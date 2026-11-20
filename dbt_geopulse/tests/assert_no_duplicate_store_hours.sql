-- ==============================================================================
-- Singular Test: assert_no_duplicate_store_hours
-- Validates that the store hourly aggregation key (store_id, visit_date, visit_hour)
-- is strictly unique with zero duplicate partitions in mart_hourly_store_visitors.
-- Returns failing rows (test passes when 0 rows returned).
-- ==============================================================================

SELECT
    store_id,
    visit_date,
    visit_hour,
    COUNT(*) AS row_count
FROM {{ ref('mart_hourly_store_visitors') }}
GROUP BY
    store_id,
    visit_date,
    visit_hour
HAVING COUNT(*) > 1
