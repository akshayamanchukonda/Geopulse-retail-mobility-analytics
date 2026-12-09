import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { Provider } from 'react-redux';
import App from '../App';
import { createGeoPulseStore } from '../store';

// Mock KeplerGl component for jsdom (no WebGL context in jsdom) while preserving Redux store integration
vi.mock('@kepler.gl/components', () => ({
  default: ({ id, width, height }) => (
    <div data-testid="kepler-gl-mock" data-map-id={id} data-width={width} data-height={height}>
      Kepler.gl Map Mock ({width}x{height})
    </div>
  )
}));

const MOCK_API_PAYLOAD = {
  '/api/summary': {
    data_source: 'local_fallback',
    available_dates: ['2026-11-12'],
    available_hours: [9, 10, 11, 12, 13],
    metrics: {
      unique_devices: 100,
      store_count: 10,
      total_gps_observations: 301965,
      strict_geofence_observations: 12511,
      network_multi_store_pct: 100.0,
      network_avg_stores_per_device: 7.52,
      store_pair_count: 45,
      selected_hour_unique_devices: 96
    }
  },
  '/api/stores': {
    data_source: 'local_reference',
    count: 2,
    stores: [
      {
        poi_id: 'POI_APPLE_02',
        poi_name: 'Apple Store Retail',
        category: 'Electronics',
        latitude: 40.7496,
        longitude: -73.9878,
        radius_meters: 30
      },
      {
        poi_id: 'POI_MACYS_01',
        poi_name: "Macy's Herald Square Flagship",
        category: 'Department Store',
        latitude: 40.7508,
        longitude: -73.9892,
        radius_meters: 55
      }
    ]
  },
  '/api/catchments': {
    data_source: 'local_processed',
    count: 1,
    geojson: {
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          properties: { poi_id: 'POI_APPLE_02', poi_name: 'Apple Store Retail', category: 'Electronics', catchment_radius_meters: 500 },
          geometry: { type: 'Polygon', coordinates: [[[-73.99, 40.75], [-73.98, 40.75], [-73.98, 40.74], [-73.99, 40.75]]] }
        }
      ]
    }
  },
  '/api/gps-movements': {
    data_source: 'local_fallback',
    count: 1,
    records: [
      {
        device_id: 'DEV_000001',
        observed_at: '2026-11-12 10:00:00',
        visit_hour: 10,
        latitude: 40.7496,
        longitude: -73.9878,
        matched_poi_id: 'POI_APPLE_02',
        matched_poi_name: 'Apple Store Retail',
        matched_poi_category: 'Electronics',
        movement_state: 'DWELLING',
        is_inside_store_geofence: true
      }
    ]
  },
  '/api/hourly-visitors': {
    data_source: 'local_fallback',
    count: 1,
    records: [
      {
        store_hourly_sk: 'sk_1',
        store_id: 'POI_APPLE_02',
        store_name: 'Apple Store Retail',
        store_category: 'Electronics',
        visit_date: '2026-11-12',
        visit_hour: 10,
        geofence_unique_visitors: 31,
        unique_visitors: 100,
        total_catchment_pings: 2500,
        latitude: 40.7496,
        longitude: -73.9878
      }
    ]
  },
  '/api/store-overlap': {
    data_source: 'local_fallback',
    classification: 'STRICT_GEOFENCE',
    count: 1,
    records: [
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
    ]
  },
  '/api/store-comparison': {
    data_source: 'local_fallback',
    count: 2,
    summary: {
      total_catchment_pings: 4500,
      total_geofence_pings: 600,
      avg_geofence_capture_pct: 13.33,
      peak_strict_store_id: 'POI_MACYS_01',
      peak_catchment_store_id: 'POI_APPLE_02'
    },
    stores: [
      {
        store_id: 'POI_MACYS_01',
        store_name: "Macy's Herald Square Flagship",
        category: 'Department Store',
        strict_unique_visitors: 89,
        catchment_unique_visitors: 100,
        has_exact_strict_count: true,
        has_exact_catchment_count: true,
        has_reliable_dwell: true,
        avg_dwell_time_sec: 410,
        geofence_capture_pct: 18.0,
        total_catchment_pings: 2000,
        geofence_pings: 360,
        hours_observed: [10],
        hourly_breakdown: []
      },
      {
        store_id: 'POI_APPLE_02',
        store_name: 'Apple Store Retail',
        category: 'Electronics',
        strict_unique_visitors: 76,
        catchment_unique_visitors: 100,
        has_exact_strict_count: true,
        has_exact_catchment_count: true,
        has_reliable_dwell: true,
        avg_dwell_time_sec: 325,
        geofence_capture_pct: 9.6,
        total_catchment_pings: 2500,
        geofence_pings: 240,
        hours_observed: [10],
        hourly_breakdown: []
      }
    ]
  },
  '/api/h3-aggregation': {
    data_source: 'local_fallback',
    classification: 'STRICT_GEOFENCE',
    resolution: 10,
    count: 1,
    summary: {
      total_cells: 1,
      total_observations: 1200,
      max_unique_visitors: 65,
      total_cell_visitor_visits: 65
    },
    hexagons: [
      {
        h3_index: '8a2a100d2c27fff',
        resolution: 10,
        center_lat: 40.750596,
        center_lon: -73.988812,
        visit_hour: 10,
        classification: 'STRICT_GEOFENCE',
        unique_visitors: 65,
        strict_unique_visitors: 65,
        catchment_unique_visitors: 67,
        observation_count: 1200,
        strict_observations: 900,
        primary_poi_id: 'POI_APPLE_02',
        primary_poi_name: 'Apple Store Retail',
        primary_poi_category: 'Electronics'
      }
    ]
  }
};

function renderWithStore() {
  const store = createGeoPulseStore();
  return render(
    <Provider store={store}>
      <App />
    </Provider>
  );
}

describe('GeoPulse Dashboard App', () => {
  beforeEach(() => {
    global.fetch = vi.fn((url) => {
      const path = String(url).split('?')[0];
      const payload = MOCK_API_PAYLOAD[path];
      return Promise.resolve({
        ok: true,
        status: 200,
        text: async () => JSON.stringify(payload),
        json: async () => payload
      });
    });
  });

  it('renders dashboard title, Kepler map, KPI cards, and fallback badge', async () => {
    renderWithStore();
    expect(screen.getByText('GeoPulse Retail Mobility Analytics')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId('kpi-unique-devices')).toHaveTextContent('100');
    });

    expect(screen.getByTestId('kepler-gl-mock')).toBeInTheDocument();
    expect(screen.getByTestId('time-slider-control')).toBeInTheDocument();
    expect(screen.getByTestId('h3-legend-bar')).toBeInTheDocument();
    expect(screen.getByTestId('h3-resolution-select')).toHaveValue('10');
    expect(screen.getByTestId('store-comparison-section')).toBeInTheDocument();
    expect(screen.getByTestId('hourly-trend-section')).toBeInTheDocument();
    expect(screen.getByTestId('data-source-badge')).toHaveTextContent('Local Sample Fallback');
    expect(screen.getByTestId('map-attribution')).toHaveTextContent('OpenFreeMap');
    expect(screen.getByTestId('map-attribution')).toHaveTextContent('OpenMapTiles');
    expect(screen.getByTestId('map-attribution')).toHaveTextContent('OpenStreetMap');
    expect(screen.getByText('68.37%')).toBeInTheDocument();
  });

  it('updates filters cleanly and triggers API reload on classification switch', async () => {
    renderWithStore();
    await waitFor(() => {
      expect(screen.getByTestId('kpi-unique-devices')).toHaveTextContent('100');
    });

    fireEvent.click(screen.getByRole('button', { name: '500m Catchment' }));
    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('classification=CATCHMENT'));
    });

    const dateSelect = screen.getByLabelText('Observation Date (UTC)');
    fireEvent.change(dateSelect, { target: { value: '2026-11-12' } });
    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('date=2026-11-12'));
    });

    const hourSelect = screen.getByLabelText('Observation Hour (UTC)');
    fireEvent.change(hourSelect, { target: { value: '10' } });
    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('hour=10'));
    });

    const resSelect = screen.getByTestId('h3-resolution-select');
    fireEvent.change(resSelect, { target: { value: '9' } });
    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('/api/h3-aggregation?resolution=9'));
    });
  });

  it('displays error banner gracefully when backend is unreachable', async () => {
    global.fetch = vi.fn(() => Promise.reject(new Error('Network offline')));
    renderWithStore();

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Network offline');
    });
  });

  it('keeps dashboard and working layers visible when one endpoint fails', async () => {
    global.fetch = vi.fn((url) => {
      const path = String(url).split('?')[0];
      if (path === '/api/gps-movements') {
        return Promise.resolve({
          ok: false,
          status: 500,
          text: async () => JSON.stringify({ error: 'GPS query timeout' })
        });
      }
      const payload = MOCK_API_PAYLOAD[path];
      return Promise.resolve({
        ok: true,
        status: 200,
        text: async () => JSON.stringify(payload)
      });
    });

    renderWithStore();

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('/api/gps-movements: GPS query timeout');
    });
    expect(screen.getByTestId('kpi-unique-devices')).toHaveTextContent('100');
    expect(screen.getByTestId('kepler-gl-mock')).toBeInTheDocument();
  });
});
