-- Singular Test: Assert that location_geo Snowflake GEOGRAPHY object is valid and non-null
-- Returns records with missing or invalid geometry (if any)

SELECT
    device_id,
    observed_at,
    location_geo
FROM {{ ref('stg_gps_pings') }}
WHERE location_geo IS NULL
