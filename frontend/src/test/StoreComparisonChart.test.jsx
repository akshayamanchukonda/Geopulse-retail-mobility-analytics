import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import StoreComparisonChart, { buildStoreComparisonRows } from '../components/StoreComparisonChart';

const SAMPLE_STORES = [
  { poi_id: 'POI_MACYS_01', poi_name: "Macy's Herald Square Flagship", category: 'Department Store' },
  { poi_id: 'POI_APPLE_02', poi_name: 'Apple Store Retail', category: 'Electronics' },
  { poi_id: 'POI_STARBUCKS_06', poi_name: 'Starbucks Reserve & Cafe', category: 'Food & Beverage' }
];

const SAMPLE_HOURLY = [
  {
    store_id: 'POI_MACYS_01',
    visit_hour: 9,
    unique_visitors: 100,
    total_catchment_pings: 7500,
    geofence_unique_visitors: 28,
    geofence_pings: 300,
    avg_dwell_time_sec: 420.0
  },
  {
    store_id: 'POI_MACYS_01',
    visit_hour: 10,
    unique_visitors: 100,
    total_catchment_pings: 8100,
    geofence_unique_visitors: 49,
    geofence_pings: 520,
    avg_dwell_time_sec: 510.0
  },
  {
    store_id: 'POI_APPLE_02',
    visit_hour: 10,
    unique_visitors: 100,
    total_catchment_pings: 8000,
    geofence_unique_visitors: 31,
    geofence_pings: 240,
    avg_dwell_time_sec: 600.0
  }
];

const SAMPLE_OVERLAP = [
  {
    store_a_id: 'POI_APPLE_02',
    store_b_id: 'POI_MACYS_01',
    visit_classification: 'STRICT_GEOFENCE',
    store_a_unique_visitors: 76,
    store_b_unique_visitors: 89
  },
  {
    store_a_id: 'POI_MACYS_01',
    store_b_id: 'POI_STARBUCKS_06',
    visit_classification: 'STRICT_GEOFENCE',
    store_a_unique_visitors: 89,
    store_b_unique_visitors: 60
  }
];

describe('StoreComparisonChart', () => {
  it('computes accurate period and hourly comparison metrics without double-counting', () => {
    const periodRows = buildStoreComparisonRows({
      stores: SAMPLE_STORES,
      hourlyRecords: SAMPLE_HOURLY,
      overlapRecords: SAMPLE_OVERLAP,
      classification: 'STRICT_GEOFENCE',
      selectedHour: ''
    });

    const macys = periodRows.find((r) => r.poiId === 'POI_MACYS_01');
    expect(macys.uniqueVisitors).toBe(89);
    expect(macys.catchmentPings).toBe(15600);
    expect(macys.geofencePings).toBe(820);
    expect(macys.geofenceCapturePct).toBeCloseTo(5.26, 2);

    const hour10Rows = buildStoreComparisonRows({
      stores: SAMPLE_STORES,
      hourlyRecords: [SAMPLE_HOURLY[1], SAMPLE_HOURLY[2]],
      overlapRecords: SAMPLE_OVERLAP,
      classification: 'STRICT_GEOFENCE',
      selectedHour: '10'
    });

    expect(hour10Rows).toHaveLength(2);
    expect(hour10Rows.find((r) => r.poiId === 'POI_MACYS_01').uniqueVisitors).toBe(49);
    expect(hour10Rows.find((r) => r.poiId === 'POI_APPLE_02').uniqueVisitors).toBe(31);
  });

  it('switches comparison metrics and updates selected store tooltip', () => {
    render(
      <StoreComparisonChart
        stores={SAMPLE_STORES}
        hourlyRecords={SAMPLE_HOURLY}
        overlapRecords={SAMPLE_OVERLAP}
        classification="STRICT_GEOFENCE"
        selectedHour=""
      />
    );

    expect(screen.getByText('Store Comparison Chart')).toBeInTheDocument();
    expect(screen.getByTestId('comparison-tooltip')).toHaveTextContent("Macy's Herald Square Flagship");

    fireEvent.click(screen.getByRole('button', { name: 'Avg Dwell (s)' }));
    expect(screen.getByText(/Ping-weighted average dwell duration/)).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('comparison-bar-POI_APPLE_02'));
    expect(screen.getByTestId('comparison-tooltip')).toHaveTextContent('Apple Store Retail');
    expect(screen.getByTestId('comparison-tooltip')).toHaveTextContent('600 s');
  });

  it('renders loading, error, and empty states cleanly', () => {
    const { rerender } = render(<StoreComparisonChart stores={[]} loading={true} />);
    expect(screen.getByTestId('comparison-loading')).toBeInTheDocument();

    rerender(<StoreComparisonChart stores={[]} loading={false} error="API timeout" />);
    expect(screen.getByTestId('comparison-error')).toHaveTextContent('API timeout');

    rerender(<StoreComparisonChart stores={[]} loading={false} error="" />);
    expect(screen.getByTestId('comparison-empty')).toBeInTheDocument();
  });
});
