-- =============================================================================
-- assert_valid_hourly_overlap: Validates hourly overlap model data quality
--   1. Visit hour must be between 0 and 23.
--   2. All visitor counts must be non-negative.
--   3. Shared devices must not exceed either store's hourly visitor count.
--   4. Hourly overlap percentages must be [0, 100].
--   5. Store A must lexicographically precede Store B (canonical ordering).
-- Returns violating rows (test passes if 0 rows).
-- =============================================================================

SELECT
    hourly_overlap_sk,
    store_a_id,
    store_b_id,
    visit_date,
    visit_hour,
    visit_classification,
    store_a_hourly_visitors,
    store_b_hourly_visitors,
    hourly_shared_devices
FROM {{ ref('fct_hourly_store_overlap') }}
WHERE visit_hour < 0 OR visit_hour > 23
   OR store_a_hourly_visitors < 0
   OR store_b_hourly_visitors < 0
   OR hourly_shared_devices < 0
   OR hourly_shared_devices > store_a_hourly_visitors
   OR hourly_shared_devices > store_b_hourly_visitors
   OR store_a_hourly_overlap_pct < 0.0 OR store_a_hourly_overlap_pct > 100.0
   OR store_b_hourly_overlap_pct < 0.0 OR store_b_hourly_overlap_pct > 100.0
   OR store_a_id >= store_b_id
