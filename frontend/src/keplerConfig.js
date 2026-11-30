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

export function buildKeplerDatasetsAndConfig({
  gpsRecords = [],
  storeRecords = [],
  catchmentGeoJson = { type: 'FeatureCollection', features: [] },
  hourlyRecords = [],
  overlapRecords = [],
  visibleLayers = {
    gps: true,
    stores: true,
    catchments: true,
    hourly: true,
    overlap: true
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

  // Kepler renders index 0 at the highest z-order (top) and the last index at the bottom.
  const layers = [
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
              ]
            }
          }
        }
      },
      mapState: {
        latitude: 40.7503,
        longitude: -73.9883,
        zoom: 15.2,
        pitch: 35,
        bearing: 0
      },
      mapStyle: {
        styleType: 'openfreemap_dark'
      }
    }
  };

  return { datasets, config };
}
