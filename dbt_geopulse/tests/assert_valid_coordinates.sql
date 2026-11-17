-- Singular Test: Assert that all GPS ping coordinates fall within valid WGS-84 ranges
-- Latitude must be between -90 and +90 degrees
-- Longitude must be between -180 and +180 degrees
-- Returns failing rows (if any)

SELECT
    device_id,
    observed_at,
    latitude,
    longitude
FROM {{ ref('stg_gps_pings') }}
WHERE latitude < -90.0 OR latitude > 90.0
   OR longitude < -180.0 OR longitude > 180.0
