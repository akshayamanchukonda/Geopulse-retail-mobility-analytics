-- =============================================================================
-- assert_no_self_overlap_pairs: No store should be paired with itself
-- Returns rows where store_a_id equals store_b_id (test passes if 0 rows)
-- =============================================================================

SELECT
    store_pair_sk,
    store_a_id,
    store_b_id,
    visit_classification
FROM {{ ref('int_store_pair_overlap') }}
WHERE store_a_id = store_b_id
