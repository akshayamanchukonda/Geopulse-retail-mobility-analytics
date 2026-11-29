-- =============================================================================
-- assert_no_duplicate_device_store_visits: Validates strict uniqueness at
-- (device_id, matched_poi_id, visit_date, visit_classification) grain.
-- Returns duplicate groups (test passes when 0 rows returned).
-- =============================================================================

SELECT
    device_id,
    matched_poi_id,
    visit_date,
    visit_classification,
    COUNT(*) AS duplicate_count
FROM {{ ref('int_device_store_visits') }}
GROUP BY
    device_id,
    matched_poi_id,
    visit_date,
    visit_classification
HAVING COUNT(*) > 1
