-- =============================================================================
-- assert_cannibalization_counts_valid: Business rule validations
--   1. Shared devices must not exceed either store's unique visitor count.
--   2. Visitor counts must be non-negative.
--   3. Network multi-store devices must not exceed network total devices.
--   4. Network multi-store percentage must be [0, 100].
-- Returns violating rows (test passes if 0 rows).
-- =============================================================================

SELECT
    store_pair_sk,
    store_a_id,
    store_b_id,
    visit_classification,
    shared_unique_devices,
    store_a_unique_visitors,
    store_b_unique_visitors,
    network_unique_devices,
    network_multi_store_devices,
    network_multi_store_pct
FROM {{ ref('fct_store_cannibalization') }}
WHERE shared_unique_devices > store_a_unique_visitors
   OR shared_unique_devices > store_b_unique_visitors
   OR shared_unique_devices < 0
   OR store_a_unique_visitors < 0
   OR store_b_unique_visitors < 0
   OR network_multi_store_devices > network_unique_devices
   OR network_multi_store_pct < 0.0
   OR network_multi_store_pct > 100.0
