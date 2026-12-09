const API_BASE = '';

async function fetchJson(url) {
  const response = await fetch(`${API_BASE}${url}`);
  const text = await response.text();
  let data = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = {};
    }
  }
  if (!response.ok) {
    throw new Error(
      data.error || `HTTP ${response.status} from ${url}`
    );
  }
  return data;
}

export async function fetchAllDashboardData({
  classification = 'STRICT_GEOFENCE',
  date = null,
  hour = null,
  poiId = null,
  h3Resolution = 10,
  gpsLimit = 1800
} = {}) {
  const hasDateFilter = date !== null && date !== '';
  const hasHourFilter = hour !== null && hour !== '';
  const dateParam = hasDateFilter ? `&date=${encodeURIComponent(date)}` : '';
  const hourParam = hasHourFilter ? `&hour=${encodeURIComponent(hour)}` : '';
  const poiParam = poiId ? `&poi_id=${encodeURIComponent(poiId)}` : '';
  const storeParam = poiId ? `&store_id=${encodeURIComponent(poiId)}` : '';
  const clsParam = `classification=${encodeURIComponent(classification)}`;
  const resParam = `resolution=${encodeURIComponent(h3Resolution)}`;
  const hourlyQuery = [
    dateParam.replace(/^&/, ''),
    hourParam.replace(/^&/, ''),
    storeParam.replace(/^&/, '')
  ]
    .filter(Boolean)
    .join('&');
  const hourlySuffix = hourlyQuery ? `?${hourlyQuery}` : '';
  const comparisonSort =
    classification === 'STRICT_GEOFENCE' ? 'strict_unique_visitors' : 'catchment_unique_visitors';
  const comparisonQuery = [
    dateParam.replace(/^&/, ''),
    hourParam.replace(/^&/, ''),
    storeParam.replace(/^&/, ''),
    `sort_by=${comparisonSort}`
  ]
    .filter(Boolean)
    .join('&');

  const requests = [
    { key: 'summary', url: `/api/summary?${clsParam}${dateParam}${hourParam}`, fallback: null },
    { key: 'stores', url: '/api/stores', fallback: { data_source: 'unavailable', count: 0, stores: [] } },
    { key: 'catchments', url: '/api/catchments', fallback: { data_source: 'unavailable', count: 0, geojson: { type: 'FeatureCollection', features: [] } } },
    { key: 'gps', url: `/api/gps-movements?limit=${gpsLimit}${dateParam}${hourParam}${poiParam}`, fallback: { data_source: 'unavailable', count: 0, records: [] } },
    { key: 'hourly', url: `/api/hourly-visitors${hourlySuffix}`, fallback: { data_source: 'unavailable', count: 0, records: [] } },
    { key: 'overlap', url: `/api/store-overlap?${clsParam}${dateParam}${hourParam}`, fallback: { data_source: 'unavailable', count: 0, records: [] } },
    { key: 'storeComparison', url: `/api/store-comparison?${comparisonQuery}`, fallback: { data_source: 'unavailable', count: 0, summary: {}, stores: [] } },
    {
      key: 'h3',
      url: `/api/h3-aggregation?${resParam}&${clsParam}${dateParam}${hourParam}${poiParam}`,
      fallback: {
        data_source: 'unavailable',
        resolution: h3Resolution,
        count: 0,
        summary: { total_cells: 0, total_observations: 0, max_unique_visitors: 0, total_cell_visitor_visits: 0 },
        hexagons: []
      }
    }
  ];

  if (hasHourFilter) {
    const trendQuery = [dateParam.replace(/^&/, ''), storeParam.replace(/^&/, '')]
      .filter(Boolean)
      .join('&');
    const trendSuffix = trendQuery ? `?${trendQuery}` : '';
    requests.push({
      key: 'hourlyTrend',
      url: `/api/hourly-visitors${trendSuffix}`,
      fallback: { data_source: 'unavailable', count: 0, records: [] }
    });
  }

  const settled = await Promise.allSettled(
    requests.map((req) => fetchJson(req.url))
  );

  const output = {};
  const endpointErrors = [];

  settled.forEach((res, idx) => {
    const req = requests[idx];
    if (res.status === 'fulfilled') {
      output[req.key] = res.value;
    } else {
      output[req.key] = req.fallback;
      const msg = res.reason?.message || 'Request failed';
      endpointErrors.push(`${req.url.split('?')[0]}: ${msg}`);
    }
  });

  if (!hasHourFilter) {
    output.hourlyTrend = output.hourly;
  }

  if (endpointErrors.length === requests.length) {
    throw new Error(endpointErrors[0] || 'Unable to connect to GeoPulse backend API.');
  }

  output.endpointErrors = endpointErrors;
  return output;
}
