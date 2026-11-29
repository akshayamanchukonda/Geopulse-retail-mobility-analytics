-- =============================================================================
-- assert_no_duplicate_store_pairs: Each canonical store pair appears once
-- per visit classification. Returns duplicates (test passes if 0 rows).
-- =============================================================================

SELECT
    store_a_id,
    store_b_id,
    visit_classification,
    COUNT(*) AS pair_count
FROM {{ ref('fct_store_cannibalization') }}
GROUP BY
    store_a_id,
    store_b_id,
    visit_classification
HAVING COUNT(*) > 1
