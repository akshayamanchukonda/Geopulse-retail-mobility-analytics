{{ config(
    materialized='table',
    tags=['marts', 'analytics', 'retail']
) }}

WITH mobility_facts AS (
    SELECT * FROM {{ ref('fct_device_mobility') }}
    WHERE nearest_poi_id IS NOT NULL
      AND nearest_poi_id != 'UNKNOWN'
),

poi_daily_aggregation AS (
    SELECT
        -- Surrogate Key
        MD5(CONCAT(nearest_poi_id, '_', TO_VARCHAR(observation_date, 'YYYYMMDD'))) AS poi_daily_sk,
        nearest_poi_id,
        observation_date,
        COUNT(*) AS total_pings,
        COUNT(DISTINCT device_id) AS unique_devices,
        COUNT_IF(is_retail_visit) AS retail_visit_pings,
        COUNT(DISTINCT CASE WHEN is_retail_visit THEN device_id ELSE NULL END) AS unique_visitors,
        ROUND(AVG(dwell_time_sec), 2) AS avg_dwell_time_sec,
        MAX(dwell_time_sec) AS max_dwell_time_sec,
        SUM(dwell_time_sec) AS total_dwell_time_sec,
        ROUND(AVG(calculated_speed_mps), 2) AS avg_speed_mps,
        CURRENT_TIMESTAMP() AS dbt_updated_at
    FROM mobility_facts
    GROUP BY
        nearest_poi_id,
        observation_date
)

SELECT
    poi_daily_sk,
    nearest_poi_id,
    observation_date,
    total_pings,
    unique_devices,
    retail_visit_pings,
    unique_visitors,
    avg_dwell_time_sec,
    max_dwell_time_sec,
    total_dwell_time_sec,
    avg_speed_mps,
    dbt_updated_at
FROM poi_daily_aggregation
