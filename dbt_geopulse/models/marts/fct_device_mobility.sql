{{ config(
    materialized='table',
    tags=['marts', 'analytics']
) }}

WITH intermediate_movement AS (
    SELECT * FROM {{ ref('int_device_movement') }}
)

SELECT
    -- Surrogate Primary Key
    MD5(CONCAT(device_id, '_', TO_VARCHAR(observed_at, 'YYYYMMDDHH24MISS'))) AS mobility_ping_sk,
    
    -- Dimensions
    device_id,
    observed_at,
    observation_date,
    observation_hour,
    nearest_poi_id,
    movement_state,
    
    -- Geospatial Coordinates & Native GEOGRAPHY
    latitude,
    longitude,
    location_geo,
    horizontal_accuracy_m,
    heading_deg,
    
    -- Mobility Metrics
    reported_speed_mps,
    calculated_speed_mps,
    step_distance_meters,
    time_since_prev_ping_sec,
    dwell_time_sec,
    ping_sequence_number,
    is_kinematic_anomaly,
    
    -- Convenience Flags for Retail Analytics
    CASE WHEN movement_state = 'DWELLING' OR dwell_time_sec >= 300 THEN TRUE ELSE FALSE END AS is_retail_visit,
    CASE WHEN nearest_poi_id IS NOT NULL AND nearest_poi_id != 'UNKNOWN' THEN TRUE ELSE FALSE END AS is_near_retail_poi,
    
    CURRENT_TIMESTAMP() AS dbt_updated_at
FROM intermediate_movement
