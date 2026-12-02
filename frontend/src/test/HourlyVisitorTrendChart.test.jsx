import React from 'react';
import { describe, it, expect } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import HourlyVisitorTrendChart, {
  buildHourlyTrendSeries
} from '../components/HourlyVisitorTrendChart';

const STORES = [
  {
    poi_id: 'POI_MACYS_01',
    poi_name: "Macy's Herald Square Flagship",
    category: 'Department Store'
  },
  {
    poi_id: 'POI_APPLE_02',
    poi_name: 'Apple Store Retail',
    category: 'Electronics'
  }
];

const HOURLY_RECORDS = [
  {
    store_id: 'POI_MACYS_01',
    store_name: "Macy's Herald Square Flagship",
    store_category: 'Department Store',
    visit_hour: 9,
    geofence_unique_visitors: 40,
    unique_visitors: 95,
    total_catchment_pings: 1400,
    geofence_pings: 320,
    avg_dwell_time_sec: 410
  },
  {
    store_id: 'POI_MACYS_01',
    store_name: "Macy's Herald Square Flagship",
    store_category: 'Department Store',
    visit_hour: 10,
    geofence_unique_visitors: 52,
    unique_visitors: 99,
    total_catchment_pings: 1850,
    geofence_pings: 450,
    avg_dwell_time_sec: 430
  },
  {
    store_id: 'POI_MACYS_01',
    store_name: "Macy's Herald Square Flagship",
    store_category: 'Department Store',
    visit_hour: 11,
    geofence_unique_visitors: 45,
    unique_visitors: 97,
    total_catchment_pings: 1600,
    geofence_pings: 380,
    avg_dwell_time_sec: 390
  },
  {
    store_id: 'POI_APPLE_02',
    store_name: 'Apple Store Retail',
    store_category: 'Electronics',
    visit_hour: 9,
    geofence_unique_visitors: 28,
    unique_visitors: 90,
    total_catchment_pings: 1200,
    geofence_pings: 210,
    avg_dwell_time_sec: 300
  },
  {
    store_id: 'POI_APPLE_02',
    store_name: 'Apple Store Retail',
    store_category: 'Electronics',
    visit_hour: 10,
    geofence_unique_visitors: 31,
    unique_visitors: 100,
    total_catchment_pings: 1500,
    geofence_pings: 255,
    avg_dwell_time_sec: 325
  },
  {
    store_id: 'POI_APPLE_02',
    store_name: 'Apple Store Retail',
    store_category: 'Electronics',
    visit_hour: 11,
    geofence_unique_visitors: 24,
    unique_visitors: 88,
    total_catchment_pings: 1100,
    geofence_pings: 190,
    avg_dwell_time_sec: 295
  }
];

describe('HourlyVisitorTrendChart & buildHourlyTrendSeries', () => {
  it('computes store comparison and corridor average series accurately without double counting', () => {
    const res = buildHourlyTrendSeries({
      hourlyRecords: HOURLY_RECORDS,
      availableHours: [9, 10, 11],
      classification: 'STRICT_GEOFENCE',
      viewMode: 'comparison'
    });

    expect(res.effectiveMode).toBe('comparison');
    expect(res.hours).toEqual([9, 10, 11]);
    expect(res.missingHours).toEqual([]);
    // Top 2 stores + Corridor Avg / Store dashed line
    expect(res.series).toHaveLength(3);
    const macys = res.series.find((s) => s.id === 'POI_MACYS_01');
    const corridorRef = res.series.find((s) => s.id === 'corridor_avg_ref');
    expect(macys.points.map((p) => p.value)).toEqual([40, 52, 45]);
    // Mean strict at hour 10 = (52 + 31) / 2 = 41.5
    expect(corridorRef.points.find((p) => p.hour === 10).value).toBe(41.5);
  });

  it('detects missing hours and preserves null gaps across discontinuous observations', () => {
    const gappedRecords = HOURLY_RECORDS.filter((r) => r.visit_hour !== 10);
    const res = buildHourlyTrendSeries({
      hourlyRecords: gappedRecords,
      availableHours: [9, 10, 11],
      classification: 'STRICT_GEOFENCE',
      focusedStoreId: 'POI_APPLE_02'
    });

    expect(res.missingHours).toEqual([10]);
    expect(res.effectiveMode).toBe('single_store');
    const strictSeries = res.series.find((s) => s.id === 'POI_APPLE_02_strict');
    expect(strictSeries.points.map((p) => p.value)).toEqual([28, null, 24]);

    render(
      <HourlyVisitorTrendChart
        hourlyRecords={gappedRecords}
        stores={STORES}
        availableHours={[9, 10, 11]}
        selectedPoi="POI_APPLE_02"
      />
    );

    expect(screen.getByTestId('trend-missing-hours-badge')).toHaveTextContent('10:00');
  });

  it('switches between store comparison, corridor average, and individual store hover tooltips', () => {
    render(
      <HourlyVisitorTrendChart
        hourlyRecords={HOURLY_RECORDS}
        stores={STORES}
        availableHours={[9, 10, 11]}
        classification="STRICT_GEOFENCE"
        selectedHour="10"
      />
    );

    expect(screen.getByTestId('hourly-trend-svg')).toBeInTheDocument();
    expect(screen.getByTestId('trend-tooltip')).toHaveTextContent('Active Filter Hour');
    expect(screen.getByTestId('trend-tooltip')).toHaveTextContent('10:00 – 10:59 UTC');

    // Hover / click hour 09:00 inspection button
    fireEvent.click(screen.getByRole('button', { name: 'Inspect hour 09:00 UTC' }));
    expect(screen.getByTestId('trend-tooltip')).toHaveTextContent('09:00 – 09:59 UTC');
    expect(screen.getByTestId('trend-tooltip')).toHaveTextContent('40 visitors');

    // Switch to Corridor Avg view mode
    fireEvent.click(screen.getByRole('button', { name: 'Corridor Avg' }));
    expect(screen.getByText(/Corridor average hourly visitors per active store/i)).toBeInTheDocument();

    // Focus single store via inline dropdown
    fireEvent.change(screen.getByLabelText('Trend Store Focus'), {
      target: { value: 'POI_APPLE_02' }
    });
    expect(
      screen.getByText(/Strict Geofence vs 500m Catchment hourly visitor curve for Apple Store Retail/i)
    ).toBeInTheDocument();
  });

  it('renders loading, API error, and empty dataset states cleanly', () => {
    const { rerender } = render(
      <HourlyVisitorTrendChart hourlyRecords={[]} loading={true} />
    );
    expect(screen.getByTestId('trend-loading')).toBeInTheDocument();

    rerender(
      <HourlyVisitorTrendChart hourlyRecords={[]} loading={false} error="API timeout" />
    );
    expect(screen.getByTestId('trend-error')).toHaveTextContent('API timeout');

    rerender(
      <HourlyVisitorTrendChart hourlyRecords={[]} loading={false} error="" />
    );
    expect(screen.getByTestId('trend-empty')).toBeInTheDocument();
  });
});
