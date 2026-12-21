import { processGeojson, processRowObject } from '@kepler.gl/processors';

export function isValidCoordinate(lat, lon) {
  if (lat === null || lat === undefined || String(lat).trim() === '') return false;
  if (lon === null || lon === undefined || String(lon).trim() === '') return false;
  const latNum = Number(lat);
  const lonNum = Number(lon);
  if (!Number.isFinite(latNum) || !Number.isFinite(lonNum)) {
    return false;
  }
  return latNum >= -90 && latNum <= 90 && lonNum >= -180 && lonNum <= 180;
}

export function filterValidStoreRows(stores = [], category = 'ALL', poiId = '') {
  return stores.filter((s) => {
    if (!isValidCoordinate(s.latitude, s.longitude)) return false;
    if (category !== 'ALL' && s.category !== category) return false;
    if (poiId && s.poi_id !== poiId) return false;
    return true;
  });
}

export function filterValidGpsRows(records = [], category = 'ALL', poiId = '') {
  return records.filter((r) => {
    if (!isValidCoordinate(r.latitude, r.longitude)) return false;
    if (category !== 'ALL' && r.matched_poi_category !== category) return false;
    if (poiId && r.matched_poi_id !== poiId) return false;
    return true;
  });
}

export function filterValidCatchmentGeoJson(geojson, category = 'ALL', poiId = '') {
  if (!geojson || !Array.isArray(geojson.features)) {
    return { type: 'FeatureCollection', features: [] };
  }
  return {
    type: 'FeatureCollection',
    features: geojson.features.filter((feat) => {
      const props = feat?.properties || {};
      const geom = feat?.geometry || {};
      if (!geom.type || !Array.isArray(geom.coordinates)) return false;
      if (category !== 'ALL' && props.category !== category) return false;
      if (poiId && props.poi_id !== poiId) return false;
      return true;
    })
  };
}

export function filterValidHourlyRows(records = [], category = 'ALL', poiId = '') {
  return records.filter((r) => {
    if (!isValidCoordinate(r.latitude, r.longitude)) return false;
    if (category !== 'ALL' && r.store_category !== category) return false;
    if (poiId && r.store_id !== poiId) return false;
    return true;
  });
}

export function filterValidOverlapRows(records = [], poiId = '') {
  return records
    .filter((r) => {
      if (!isValidCoordinate(r.store_a_lat, r.store_a_lon)) return false;
      if (!isValidCoordinate(r.store_b_lat, r.store_b_lon)) return false;
      if (poiId && r.store_a_id !== poiId && r.store_b_id !== poiId) return false;
      return true;
    })
    .map((r) => ({
      ...r,
      shared_count_metric:
        r.shared_unique_devices ?? r.hourly_shared_devices ?? 0,
      store_a_pct_metric:
        r.store_a_overlap_pct ?? r.store_a_hourly_overlap_pct ?? 0,
      store_b_pct_metric:
        r.store_b_overlap_pct ?? r.store_b_hourly_overlap_pct ?? 0,
      jaccard_pct_metric: r.jaccard_overlap_pct ?? null
    }));
}

export function filterValidH3Rows(records = [], poiId = '') {
  return (records || []).filter((r) => {
    if (!r || typeof r.h3_index !== 'string' || r.h3_index.trim() === '') return false;
    if (poiId && r.primary_poi_id && r.primary_poi_id !== poiId) {
      const assoc = Array.isArray(r.associated_stores)
        ? r.associated_stores.some((s) => s.poi_id === poiId)
        : false;
      if (!assoc) return false;
    }
    const visitors = Number(r.unique_visitors ?? 0);
    const obs = Number(r.observation_count ?? 0);
    if (!Number.isFinite(visitors) || visitors < 0) return false;
    if (!Number.isFinite(obs) || obs < 0) return false;
    return true;
  });
}

function emptyRowDataset(id, label, fieldNames) {
  return {
    info: { id, label },
    data: {
      fields: fieldNames.map((name) => ({ name })),
      rows: []
    }
  };
}

export function buildKeplerDatasetsAndConfig({
  gpsRecords = [],
  storeRecords = [],
  catchmentGeoJson = { type: 'FeatureCollection', features: [] },
  hourlyRecords = [],
  overlapRecords = [],
  h3Records = [],
  visibleLayers = {
    gps: true,
    stores: true,
    catchments: true,
    hourly: true,
    overlap: true,
    h3: true
  }
}) {
  const datasets = [];

  if (gpsRecords.length > 0) {
    const processedGps = processRowObject(gpsRecords);
    if (processedGps) {
      datasets.push({
        info: { id: 'gps_movements', label: 'A. GPS Device Movement' },
        data: processedGps
      });
    }
  }

  if (storeRecords.length > 0) {
    const processedStores = processRowObject(storeRecords);
    if (processedStores) {
      datasets.push({
        info: { id: 'store_locations', label: 'B. Store Locations (10 POIs)' },
        data: processedStores
      });
    }
  }

  if (catchmentGeoJson.features && catchmentGeoJson.features.length > 0) {
    const processedCatchments = processGeojson(catchmentGeoJson);
    if (processedCatchments) {
      datasets.push({
        info: { id: 'catchment_areas', label: 'C. 500m Catchment Areas' },
        data: processedCatchments
      });
    }
  }

  if (hourlyRecords.length > 0) {
    const processedHourly = processRowObject(hourlyRecords);
    if (processedHourly) {
      datasets.push({
        info: { id: 'hourly_activity', label: 'D. Hourly Visitor Activity' },
        data: processedHourly
      });
    }
  }

  if (overlapRecords.length > 0) {
    const processedOverlap = processRowObject(overlapRecords);
    if (processedOverlap) {
      datasets.push({
        info: { id: 'store_overlap', label: 'E. Store Mobility Overlap' },
        data: processedOverlap
      });
    }
  }

  if (h3Records.length > 0) {
    const processedH3 = processRowObject(h3Records);
    if (processedH3) {
      datasets.push({
        info: { id: 'h3_hexagons', label: 'F. H3 3D Hexagons' },
        data: processedH3
      });
    }
  }

  // When base map datasets (stores/catchments) are present, explicitly emit empty
  // time-varying datasets so Kepler.gl clears stale hexagons/points/arcs on empty hours.
  if (datasets.length > 0) {
    const existingIds = new Set(datasets.map((d) => d.info.id));
    if (!existingIds.has('gps_movements')) {
      datasets.push(
        emptyRowDataset('gps_movements', 'A. GPS Device Movement', [
          'device_id',
          'observed_at',
          'visit_hour',
          'latitude',
          'longitude',
          'matched_poi_name',
          'movement_state',
          'is_inside_store_geofence'
        ])
      );
    }
    if (!existingIds.has('hourly_activity')) {
      datasets.push(
        emptyRowDataset('hourly_activity', 'D. Hourly Visitor Activity', [
          'store_name',
          'visit_date',
          'visit_hour',
          'geofence_unique_visitors',
          'unique_visitors',
          'total_catchment_pings',
          'latitude',
          'longitude'
        ])
      );
    }
    if (!existingIds.has('store_overlap')) {
      datasets.push(
        emptyRowDataset('store_overlap', 'E. Store Mobility Overlap', [
          'store_a_name',
          'store_b_name',
          'store_a_lat',
          'store_a_lon',
          'store_b_lat',
          'store_b_lon',
          'visit_classification',
          'shared_count_metric',
          'store_a_pct_metric',
          'store_b_pct_metric',
          'jaccard_pct_metric'
        ])
      );
    }
    if (!existingIds.has('h3_hexagons')) {
      datasets.push(
        emptyRowDataset('h3_hexagons', 'F. H3 3D Hexagons', [
          'h3_index',
          'unique_visitors',
          'strict_unique_visitors',
          'catchment_unique_visitors',
          'observation_count',
          'primary_poi_name'
        ])
      );
    }
  }

  // Kepler renders index 0 at the highest z-order (top) and the last index at the bottom.
  const layers = [
    {
      id: 'layer_h3_hexagons',
      type: 'hexagonId',
      config: {
        dataId: 'h3_hexagons',
        label: 'F. H3 3D Hexagons',
        color: [249, 115, 22],
        columns: { hex_id: 'h3_index' },
        isVisible: Boolean(visibleLayers.h3),
        visConfig: {
          opacity: 0.78,
          colorRange: {
            name: 'GeoPulse H3 Density',
            type: 'sequential',
            category: 'Custom',
            colors: ['#0ea5e9', '#22d3ee', '#10b981', '#f59e0b', '#f97316', '#f43f5e']
          },
          coverage: 0.88,
          enable3d: true,
          elevationScale: 8,
          sizeRange: [0, 500],
          filled: true,
          outline: false
        }
      },
      visualChannels: {
        colorField: { name: 'unique_visitors', type: 'integer' },
        colorScale: 'quantile',
        sizeField: { name: 'unique_visitors', type: 'integer' },
        sizeScale: 'linear'
      }
    },
    {
      id: 'layer_store_locations',
      type: 'point',
      config: {
        dataId: 'store_locations',
        label: 'B. Store Locations (10 POIs)',
        color: [16, 185, 129],
        columns: { lat: 'latitude', lng: 'longitude' },
        isVisible: Boolean(visibleLayers.stores),
        visConfig: {
          radius: 9,
          opacity: 0.98,
          outline: true,
          thickness: 2,
          strokeColor: [248, 250, 252],
          filled: true
        }
      }
    },
    {
      id: 'layer_store_overlap',
      type: 'arc',
      config: {
        dataId: 'store_overlap',
        label: 'E. Store Mobility Overlap',
        color: [244, 63, 94],
        columns: {
          lat0: 'store_a_lat',
          lng0: 'store_a_lon',
          lat1: 'store_b_lat',
          lng1: 'store_b_lon'
        },
        isVisible: Boolean(visibleLayers.overlap),
        visConfig: {
          opacity: 0.85,
          thickness: 2.5,
          sizeRange: [1.5, 6.5],
          colorRange: {
            name: 'GeoPulse Overlap',
            type: 'sequential',
            category: 'Custom',
            colors: ['#FBBF24', '#FB7185', '#F43F5E']
          }
        }
      },
      visualChannels: {
        sizeField: { name: 'shared_count_metric', type: 'integer' },
        sizeScale: 'linear'
      }
    },
    {
      id: 'layer_hourly_activity',
      type: 'point',
      config: {
        dataId: 'hourly_activity',
        label: 'D. Hourly Visitor Activity',
        color: [245, 158, 11],
        columns: { lat: 'latitude', lng: 'longitude' },
        isVisible: Boolean(visibleLayers.hourly),
        visConfig: {
          radius: 22,
          opacity: 0.36,
          outline: true,
          thickness: 1.5,
          strokeColor: [253, 224, 71],
          filled: true,
          radiusRange: [12, 34]
        }
      },
      visualChannels: {
        sizeField: { name: 'geofence_unique_visitors', type: 'integer' },
        sizeScale: 'sqrt'
      }
    },
    {
      id: 'layer_gps_movements',
      type: 'point',
      config: {
        dataId: 'gps_movements',
        label: 'A. GPS Device Movement',
        color: [34, 211, 238],
        columns: { lat: 'latitude', lng: 'longitude' },
        isVisible: Boolean(visibleLayers.gps),
        visConfig: {
          radius: 3.5,
          opacity: 0.65,
          outline: false,
          filled: true
        }
      }
    },
    {
      id: 'layer_catchment_areas',
      type: 'geojson',
      config: {
        dataId: 'catchment_areas',
        label: 'C. 500m Catchment Areas',
        color: [56, 189, 248],
        columns: { geojson: '_geojson' },
        isVisible: Boolean(visibleLayers.catchments),
        visConfig: {
          opacity: 0.05,
          strokeOpacity: 0.42,
          thickness: 1,
          filled: false,
          stroked: true,
          strokeColor: [56, 189, 248]
        }
      }
    }
  ];

  const layerOrder = layers.map((l) => l.id);

  const config = {
    version: 'v1',
    config: {
      visState: {
        layers,
        layerOrder,
        interactionConfig: {
          tooltip: {
            enabled: true,
            fieldsToShow: {
              gps_movements: [
                { name: 'device_id', format: null },
                { name: 'observed_at', format: null },
                { name: 'matched_poi_name', format: null },
                { name: 'movement_state', format: null },
                { name: 'is_inside_store_geofence', format: null }
              ],
              store_locations: [
                { name: 'poi_name', format: null },
                { name: 'poi_id', format: null },
                { name: 'category', format: null },
                { name: 'radius_meters', format: null }
              ],
              catchment_areas: [
                { name: 'poi_name', format: null },
                { name: 'poi_id', format: null },
                { name: 'catchment_radius_meters', format: null }
              ],
              hourly_activity: [
                { name: 'store_name', format: null },
                { name: 'visit_date', format: null },
                { name: 'visit_hour', format: null },
                { name: 'geofence_unique_visitors', format: null },
                { name: 'unique_visitors', format: null },
                { name: 'total_catchment_pings', format: null }
              ],
              store_overlap: [
                { name: 'store_a_name', format: null },
                { name: 'store_b_name', format: null },
                { name: 'visit_classification', format: null },
                { name: 'shared_count_metric', format: null },
                { name: 'store_a_pct_metric', format: null },
                { name: 'store_b_pct_metric', format: null },
                { name: 'jaccard_pct_metric', format: null }
              ],
              h3_hexagons: [
                { name: 'h3_index', format: null },
                { name: 'unique_visitors', format: null },
                { name: 'strict_unique_visitors', format: null },
                { name: 'catchment_unique_visitors', format: null },
                { name: 'observation_count', format: null },
                { name: 'primary_poi_name', format: null }
              ]
            }
          }
        }
      },
      mapState: {
        latitude: 40.7503,
        longitude: -73.9883,
        zoom: 15.2,
        pitch: 45,
        bearing: 0
      },
      mapStyle: {
        styleType: 'openfreemap_dark'
      }
    }
  };

  return { datasets, config };
}
