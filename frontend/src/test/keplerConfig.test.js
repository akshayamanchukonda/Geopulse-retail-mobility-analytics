import { describe, it, expect } from 'vitest';
import {
  buildKeplerDatasetsAndConfig,
  filterValidCatchmentGeoJson,
  filterValidGpsRows,
  filterValidH3Rows,
  filterValidOverlapRows,
  filterValidStoreRows,
  isValidCoordinate
} from '../keplerConfig';
import { OPENFREEMAP_DARK_STYLE, OPENFREEMAP_MAP_STYLES } from '../store';

describe('GeoPulse Kepler.gl data validation and layer builder', () => {
  it('filters out invalid coordinates safely', () => {
    expect(isValidCoordinate(40.7508, -73.9892)).toBe(true);
    expect(isValidCoordinate(95, -73.98)).toBe(false);
    expect(isValidCoordinate(40.75, -185)).toBe(false);
    expect(isValidCoordinate(null, -73.98)).toBe(false);
    expect(isValidCoordinate('NaN', -73.98)).toBe(false);

    const stores = filterValidStoreRows([
      { poi_id: 'POI_1', category: 'Electronics', latitude: 40.75, longitude: -73.98 },
      { poi_id: 'BAD_1', category: 'Electronics', latitude: 999, longitude: -73.98 }
    ]);
    expect(stores).toHaveLength(1);
    expect(stores[0].poi_id).toBe('POI_1');

    const gps = filterValidGpsRows([
      { device_id: 'DEV_1', matched_poi_category: 'Electronics', latitude: 40.75, longitude: -73.98 },
      { device_id: 'DEV_BAD', matched_poi_category: 'Electronics', latitude: null, longitude: -73.98 }
    ]);
    expect(gps).toHaveLength(1);
  });

  it('builds all 5 Kepler datasets and config safely with valid data', () => {
    const result = buildKeplerDatasetsAndConfig({
      gpsRecords: [
        {
          device_id: 'DEV_1',
          observed_at: '2026-11-12 10:00:00',
          latitude: 40.75,
          longitude: -73.98,
          matched_poi_name: 'Apple Store Retail',
          movement_state: 'DWELLING',
          is_inside_store_geofence: true
        }
      ],
      storeRecords: [
        {
          poi_id: 'POI_APPLE_02',
          poi_name: 'Apple Store Retail',
          category: 'Electronics',
          latitude: 40.7496,
          longitude: -73.9878,
          radius_meters: 30
        }
      ],
      catchmentGeoJson: {
        type: 'FeatureCollection',
        features: [
          {
            type: 'Feature',
            properties: { poi_id: 'POI_APPLE_02', poi_name: 'Apple Store Retail', catchment_radius_meters: 500 },
            geometry: {
              type: 'Polygon',
              coordinates: [[[-73.99, 40.75], [-73.98, 40.75], [-73.98, 40.74], [-73.99, 40.75]]]
            }
          }
        ]
      },
      hourlyRecords: [
        {
          store_hourly_sk: 'sk1',
          store_id: 'POI_APPLE_02',
          store_name: 'Apple Store Retail',
          visit_date: '2026-11-12',
          visit_hour: 10,
          geofence_unique_visitors: 25,
          unique_visitors: 100,
          total_catchment_pings: 300,
          latitude: 40.7496,
          longitude: -73.9878
        }
      ],
      overlapRecords: filterValidOverlapRows([
        {
          store_a_id: 'POI_APPLE_02',
          store_a_name: 'Apple Store Retail',
          store_a_lat: 40.7496,
          store_a_lon: -73.9878,
          store_b_id: 'POI_MACYS_01',
          store_b_name: "Macy's Herald Square Flagship",
          store_b_lat: 40.7508,
          store_b_lon: -73.9892,
          visit_classification: 'STRICT_GEOFENCE',
          shared_unique_devices: 67,
          store_a_overlap_pct: 88.16,
          store_b_overlap_pct: 75.28,
          jaccard_overlap_pct: 68.37
        }
      ]),
      h3Records: filterValidH3Rows([
        {
          h3_index: '8a2a100d2c27fff',
          resolution: 10,
          center_lat: 40.750596,
          center_lon: -73.988812,
          unique_visitors: 65,
          strict_unique_visitors: 65,
          catchment_unique_visitors: 67,
          observation_count: 11950,
          primary_poi_id: 'POI_APPLE_02',
          primary_poi_name: 'Apple Store Retail'
        },
        {
          h3_index: '',
          unique_visitors: 10,
          observation_count: 10
        }
      ])
    });

    expect(result.datasets.map((d) => d.info.id)).toEqual([
      'gps_movements',
      'store_locations',
      'catchment_areas',
      'hourly_activity',
      'store_overlap',
      'h3_hexagons'
    ]);
    expect(result.config.config.visState.layers).toHaveLength(6);
    expect(result.config.config.visState.layerOrder).toEqual([
      'layer_h3_hexagons',
      'layer_store_locations',
      'layer_store_overlap',
      'layer_hourly_activity',
      'layer_gps_movements',
      'layer_catchment_areas'
    ]);
    const h3Layer = result.config.config.visState.layers[0];
    expect(h3Layer.type).toBe('hexagonId');
    expect(h3Layer.config.columns).toEqual({ hex_id: 'h3_index' });
    expect(h3Layer.config.visConfig.enable3d).toBe(true);
    expect(result.config.config.mapStyle.styleType).toBe('openfreemap_dark');
    expect(OPENFREEMAP_DARK_STYLE.url).toBe('https://tiles.openfreemap.org/styles/dark');
    expect(JSON.stringify(OPENFREEMAP_MAP_STYLES)).not.toContain('cartocdn.com');
  });

  it('handles empty datasets without crashing', () => {
    const empty = buildKeplerDatasetsAndConfig({});
    expect(empty.datasets).toEqual([]);
    expect(filterValidCatchmentGeoJson(null).features).toEqual([]);
  });
});
