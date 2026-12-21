import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { fetchAllDashboardData } from './api';
import KeplerMapPanel from './components/KeplerMapPanel';
import StoreComparisonChart from './components/StoreComparisonChart';
import HourlyVisitorTrendChart from './components/HourlyVisitorTrendChart';
import TimeSliderControl from './components/TimeSliderControl';
import {
  filterValidCatchmentGeoJson,
  filterValidGpsRows,
  filterValidH3Rows,
  filterValidHourlyRows,
  filterValidOverlapRows,
  filterValidStoreRows
} from './keplerConfig';
import './App.css';

const LAYER_LABELS = [
  { key: 'h3', label: 'F. H3 3D Hexagons', shape: 'hex', color: '#f97316' },
  { key: 'gps', label: 'A. GPS Movement', shape: 'dot', color: '#22d3ee' },
  { key: 'stores', label: 'B. Store Locations (POIs)', shape: 'ring', color: '#10b981' },
  { key: 'catchments', label: 'C. 500m Catchments', shape: 'poly', color: '#38bdf8' },
  { key: 'hourly', label: 'D. Hourly Activity', shape: 'halo', color: '#f59e0b' },
  { key: 'overlap', label: 'E. Store Overlap', shape: 'arc', color: '#f43f5e' }
];

function GeoPulseLogoIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 2C7.86 2 4.5 5.36 4.5 9.5C4.5 15.13 12 22 12 22C12 22 19.5 15.13 19.5 9.5C19.5 5.36 16.14 2 12 2Z"
        stroke="#38bdf8"
        strokeWidth="1.8"
        fill="rgba(56, 189, 248, 0.14)"
      />
      <circle cx="12" cy="9.5" r="2.75" fill="#22d3ee" />
    </svg>
  );
}

function MetricIcon({ type }) {
  switch (type) {
    case 'devices':
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          <circle cx="9" cy="7" r="4" stroke="currentColor" strokeWidth="1.8" />
          <path d="M22 21v-2a4 4 0 0 0-3-3.87" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          <path d="M16 3.13a4 4 0 0 1 0 7.75" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case 'stores':
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M3 9l1.5-5h15L21 9" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
          <path d="M4 9v11h16V9" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
          <path d="M9 20v-6h6v6" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
        </svg>
      );
    case 'gps':
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1.8" />
          <path d="M12 2v3M12 19v3M2 12h3M19 12h3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          <circle cx="12" cy="12" r="7" stroke="currentColor" strokeWidth="1.4" strokeDasharray="3 3" />
        </svg>
      );
    case 'overlap':
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="9" cy="12" r="6" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="15" cy="12" r="6" stroke="currentColor" strokeWidth="1.8" />
        </svg>
      );
    case 'clock':
    default:
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.8" />
          <path d="M12 7v5l3 2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
  }
}

export default function App() {
  const [classification, setClassification] = useState('STRICT_GEOFENCE');
  const [selectedDate, setSelectedDate] = useState('');
  const [selectedHour, setSelectedHour] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('ALL');
  const [selectedPoi, setSelectedPoi] = useState('');
  const [h3Resolution, setH3Resolution] = useState(10);
  const [visibleLayers, setVisibleLayers] = useState({
    h3: true,
    gps: true,
    stores: true,
    catchments: true,
    hourly: true,
    overlap: true
  });

  const [rawData, setRawData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const loadSeqRef = useRef(0);

  const loadData = useCallback(async () => {
    const reqId = ++loadSeqRef.current;
    setLoading(true);
    setError('');
    try {
      const result = await fetchAllDashboardData({
        classification,
        date: selectedDate || null,
        hour: selectedHour === '' ? null : Number(selectedHour),
        poiId: selectedPoi || null,
        h3Resolution
      });
      if (reqId !== loadSeqRef.current) return;
      setRawData(result);
      if (Array.isArray(result.endpointErrors) && result.endpointErrors.length > 0) {
        setError(`Partial API warning — ${result.endpointErrors.join(' | ')}`);
      }
    } catch (err) {
      if (reqId !== loadSeqRef.current) return;
      setError(err?.message || 'Failed to connect to GeoPulse backend API.');
    } finally {
      if (reqId === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, [classification, selectedDate, selectedHour, selectedPoi, h3Resolution]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const toggleLayer = (key) => {
    setVisibleLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const resetFilters = () => {
    setSelectedDate('');
    setSelectedHour('');
    setSelectedCategory('ALL');
    setSelectedPoi('');
    setH3Resolution(10);
  };

  const hasActiveFilters =
    selectedDate !== '' ||
    selectedHour !== '' ||
    selectedCategory !== 'ALL' ||
    selectedPoi !== '' ||
    h3Resolution !== 10;

  const allStores = rawData?.stores?.stores || [];
  const categories = useMemo(() => {
    const set = new Set(allStores.map((s) => s.category).filter(Boolean));
    return ['ALL', ...Array.from(set).sort()];
  }, [allStores]);

  const filteredStores = useMemo(
    () => filterValidStoreRows(allStores, selectedCategory, selectedPoi),
    [allStores, selectedCategory, selectedPoi]
  );

  const filteredGps = useMemo(
    () => filterValidGpsRows(rawData?.gps?.records || [], selectedCategory, selectedPoi),
    [rawData, selectedCategory, selectedPoi]
  );

  const filteredCatchments = useMemo(
    () => filterValidCatchmentGeoJson(rawData?.catchments?.geojson, selectedCategory, selectedPoi),
    [rawData, selectedCategory, selectedPoi]
  );

  const filteredHourly = useMemo(
    () => filterValidHourlyRows(rawData?.hourly?.records || [], selectedCategory, selectedPoi),
    [rawData, selectedCategory, selectedPoi]
  );

  const filteredHourlyTrend = useMemo(
    () =>
      filterValidHourlyRows(
        rawData?.hourlyTrend?.records || rawData?.hourly?.records || [],
        selectedCategory,
        selectedPoi
      ),
    [rawData, selectedCategory, selectedPoi]
  );

  const filteredOverlap = useMemo(
    () => filterValidOverlapRows(rawData?.overlap?.records || [], selectedPoi),
    [rawData, selectedPoi]
  );

  const filteredH3 = useMemo(
    () => filterValidH3Rows(rawData?.h3?.hexagons || [], selectedPoi),
    [rawData, selectedPoi]
  );
  const h3PeakVisitors = useMemo(
    () => filteredH3.reduce((acc, cell) => Math.max(acc, Number(cell.unique_visitors) || 0), 0),
    [filteredH3]
  );

  const metrics = rawData?.summary?.metrics || {};
  const availableHours = rawData?.summary?.available_hours || [];
  const availableDates = rawData?.summary?.available_dates || [];
  const dataSource =
    rawData?.summary?.data_source ||
    rawData?.overlap?.data_source ||
    rawData?.gps?.data_source ||
    rawData?.hourly?.data_source ||
    'local_fallback';
  const isLiveSnowflake = dataSource === 'snowflake';
  const visibleLayerCount = Object.values(visibleLayers).filter(Boolean).length;

  return (
    <div className="dashboard-shell">
      <header className="dashboard-header">
        <div className="brand-block">
          <div className="brand-mark">
            <GeoPulseLogoIcon />
          </div>
          <div>
            <div className="brand-title-row">
              <h1>GeoPulse Retail Mobility Analytics</h1>
              <span className="corridor-pill">Herald Square · NYC</span>
            </div>
            <p className="subtitle">
              Retail Mobility &amp; Geospatial Intelligence ·{' '}
              {availableDates.length ? availableDates.join(', ') : '2026-11-12'} ·{' '}
              {availableHours.length
                ? `${String(availableHours[0]).padStart(2, '0')}:00–${String(
                    availableHours[availableHours.length - 1]
                  ).padStart(2, '0')}:59 UTC`
                : '09:00–13:59 UTC'}
            </p>
          </div>
        </div>

        <div className="header-badges">
          <span
            className={`source-badge ${isLiveSnowflake ? 'badge-live' : 'badge-fallback'}`}
            data-testid="data-source-badge"
          >
            <span className="status-dot" />
            {isLiveSnowflake ? 'Live Snowflake' : 'Local Sample Fallback'}
          </span>
          <button type="button" className="refresh-btn" onClick={loadData} disabled={loading}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>
            <strong>Backend Connection Error:</strong> {error}
          </span>
          <button type="button" onClick={loadData}>
            Retry
          </button>
        </div>
      )}

      <section className="kpi-grid" aria-label="Summary Metrics">
        <article className="kpi-card kpi-cyan">
          <div className="kpi-top">
            <span className="kpi-label">Unique Devices</span>
            <span className="kpi-icon"><MetricIcon type="devices" /></span>
          </div>
          <strong className="kpi-value" data-testid="kpi-unique-devices">
            {metrics.unique_devices ?? '—'}
          </strong>
          <span className="kpi-note">Deduplicated mobile visitor IDs</span>
        </article>

        <article className="kpi-card kpi-emerald">
          <div className="kpi-top">
            <span className="kpi-label">Retail Stores (POIs)</span>
            <span className="kpi-icon"><MetricIcon type="stores" /></span>
          </div>
          <strong className="kpi-value" data-testid="kpi-store-count">
            {filteredStores.length || metrics.store_count || '—'}
          </strong>
          <span className="kpi-note">Herald Square commercial anchors</span>
        </article>

        <article className="kpi-card kpi-sky">
          <div className="kpi-top">
            <span className="kpi-label">GPS Observations</span>
            <span className="kpi-icon"><MetricIcon type="gps" /></span>
          </div>
          <strong className="kpi-value" data-testid="kpi-gps-observations">
            {typeof metrics.total_gps_observations === 'number'
              ? metrics.total_gps_observations.toLocaleString()
              : '—'}
          </strong>
          <span className="kpi-note">
            Strict geofence hits:{' '}
            {typeof metrics.strict_geofence_observations === 'number'
              ? metrics.strict_geofence_observations.toLocaleString()
              : '—'}
          </span>
        </article>

        <article className="kpi-card kpi-rose">
          <div className="kpi-top">
            <span className="kpi-label">Multi-Store Overlap</span>
            <span className="kpi-icon"><MetricIcon type="overlap" /></span>
          </div>
          <strong className="kpi-value" data-testid="kpi-overlap-pct">
            {typeof metrics.network_multi_store_pct === 'number'
              ? `${metrics.network_multi_store_pct}%`
              : '—'}
          </strong>
          <span className="kpi-note">
            {classification} · avg {metrics.network_avg_stores_per_device ?? '—'} stores/device
          </span>
        </article>

        <article className="kpi-card kpi-amber">
          <div className="kpi-top">
            <span className="kpi-label">
              {selectedHour === '' ? 'Time Window' : `Hour ${String(selectedHour).padStart(2, '0')}:00 Devices`}
            </span>
            <span className="kpi-icon"><MetricIcon type="clock" /></span>
          </div>
          <strong className="kpi-value" data-testid="kpi-hour-visitors">
            {selectedHour === ''
              ? `${availableHours.length || 5} hrs`
              : metrics.selected_hour_unique_devices ?? '—'}
          </strong>
          <span className="kpi-note">
            {selectedHour === ''
              ? `${filteredH3.length} H3 cells (Res ${h3Resolution})`
              : `${filteredH3.length} H3 cells · peak ${h3PeakVisitors} visitors`}
          </span>
        </article>
      </section>

      <main className="main-workspace">
        <aside className="control-sidebar">
          <div className="panel-section">
            <h2>Population Classification</h2>
            <div className="segmented-control" role="group" aria-label="Visit Classification">
              <button
                type="button"
                className={classification === 'STRICT_GEOFENCE' ? 'active' : ''}
                onClick={() => setClassification('STRICT_GEOFENCE')}
              >
                Strict Geofence
              </button>
              <button
                type="button"
                className={classification === 'CATCHMENT' ? 'active' : ''}
                onClick={() => setClassification('CATCHMENT')}
              >
                500m Catchment
              </button>
            </div>
            <p className="helper-note">
              {classification === 'STRICT_GEOFENCE'
                ? 'Physical store boundary entries only (is_inside_store_geofence = TRUE).'
                : '500m buffer proximity matches. Catchment membership does NOT confirm a physical store visit.'}
            </p>
          </div>

          <div className="panel-section">
            <div className="section-header-row">
              <h2>Spatial &amp; Temporal Filters</h2>
              {hasActiveFilters && (
                <button type="button" className="reset-link-btn" onClick={resetFilters}>
                  Reset
                </button>
              )}
            </div>

            <label htmlFor="date-select">Observation Date (UTC)</label>
            <select
              id="date-select"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
            >
              <option value="">All Available Dates</option>
              {availableDates.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>

            <label htmlFor="hour-select">Observation Hour (UTC)</label>
            <select
              id="hour-select"
              value={selectedHour}
              onChange={(e) => setSelectedHour(e.target.value)}
            >
              <option value="">All Available Hours</option>
              {availableHours.map((h) => (
                <option key={h} value={String(h)}>
                  {String(h).padStart(2, '0')}:00 – {String(h).padStart(2, '0')}:59 UTC
                </option>
              ))}
            </select>

            <label htmlFor="category-select">Store Category</label>
            <select
              id="category-select"
              value={selectedCategory}
              onChange={(e) => {
                setSelectedCategory(e.target.value);
                setSelectedPoi('');
              }}
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat === 'ALL' ? 'All Categories' : cat}
                </option>
              ))}
            </select>

            <label htmlFor="store-select">Store / POI</label>
            <select
              id="store-select"
              value={selectedPoi}
              onChange={(e) => setSelectedPoi(e.target.value)}
            >
              <option value="">All 10 Stores</option>
              {allStores
                .filter((s) => selectedCategory === 'ALL' || s.category === selectedCategory)
                .map((s) => (
                  <option key={s.poi_id} value={s.poi_id}>
                    {s.poi_name}
                  </option>
                ))}
            </select>

            <label htmlFor="h3-res-select">H3 Hexagon Resolution</label>
            <select
              id="h3-res-select"
              value={h3Resolution}
              onChange={(e) => setH3Resolution(Number(e.target.value))}
              data-testid="h3-resolution-select"
            >
              <option value={8}>Res 8 (~461m corridor)</option>
              <option value={9}>Res 9 (~174m block)</option>
              <option value={10}>Res 10 (~66m store · Default)</option>
              <option value={11}>Res 11 (~25m micro)</option>
            </select>
          </div>

          <div className="panel-section">
            <div className="section-header-row">
              <h2>Map Layers &amp; Legend</h2>
              <span className="layer-count-pill">{visibleLayerCount}/6</span>
            </div>
            <div className="layer-toggles">
              {LAYER_LABELS.map(({ key, label, shape, color }) => (
                <label
                  key={key}
                  className={`layer-toggle-row ${visibleLayers[key] ? 'is-on' : 'is-off'}`}
                >
                  <input
                    type="checkbox"
                    checked={visibleLayers[key]}
                    onChange={() => toggleLayer(key)}
                  />
                  <span
                    className={`legend-swatch swatch-${shape}`}
                    style={{ '--swatch-color': color }}
                  />
                  <span className="layer-name-text">{label}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="panel-section disclaimer-box">
            <h2>Analytical Caveats</h2>
            <ul>
              <li>
                <strong>Catchment ≠ Store Visit:</strong> 500m polygons capture corridor proximity,
                not confirmed building entry.
              </li>
              <li>
                <strong>Mobility Overlap ≠ Lost Sales:</strong> Shared devices reflect foot-traffic
                co-occurrence, not revenue transfer.
              </li>
              <li>
                <strong>Synthetic Data:</strong> Simulated mobility trajectories for analytics R&amp;D.
              </li>
            </ul>
          </div>
        </aside>

        <section className="map-and-tables">
          <div className="map-card">
            <div className="map-toolbar">
              <div className="map-toolbar-left">
                <span className="map-toolbar-title">Interactive Corridor Map</span>
                <span className="map-meta-chip">{classification}</span>
                {selectedDate !== '' && (
                  <span className="map-meta-chip">{selectedDate}</span>
                )}
                {selectedHour !== '' && (
                  <span className="map-meta-chip">
                    {String(selectedHour).padStart(2, '0')}:00 UTC
                  </span>
                )}
              </div>
              <div className="map-toolbar-right">
                <span>{filteredH3.length} H3 cells</span>
                <span>·</span>
                <span>{filteredGps.length.toLocaleString()} GPS pts</span>
                <span>·</span>
                <span>{filteredStores.length} POIs</span>
                <span>·</span>
                <span>{filteredOverlap.length} pairs</span>
              </div>
            </div>

            <TimeSliderControl
              selectedHour={selectedHour}
              availableHours={availableHours}
              onSelectHour={setSelectedHour}
              onResetHour={() => setSelectedHour('0')}
            />

            <div className="map-stage">
              {loading && !rawData && (
                <div className="loading-overlay">Loading GeoPulse geospatial layers...</div>
              )}
              <KeplerMapPanel
                gpsRecords={filteredGps}
                storeRecords={filteredStores}
                catchmentGeoJson={filteredCatchments}
                hourlyRecords={filteredHourly}
                overlapRecords={filteredOverlap}
                h3Records={filteredH3}
                visibleLayers={visibleLayers}
              />
            </div>

            <div className="h3-legend-bar" data-testid="h3-legend-bar">
              <span className="h3-legend-title">
                3D H3 Density (Res {h3Resolution} · {classification})
              </span>
              <div className="h3-legend-scale">
                <span>Low</span>
                <span className="h3-gradient-ramp" aria-hidden="true" />
                <span>High ({h3PeakVisitors} max visitors)</span>
              </div>
              <span className="h3-legend-note">
                Column height &amp; color = deduplicated unique visitors
              </span>
            </div>
          </div>

          <StoreComparisonChart
            storeComparisonRows={rawData?.storeComparison?.stores || []}
            stores={filteredStores}
            hourlyRecords={filteredHourly}
            overlapRecords={rawData?.overlap?.records || []}
            classification={classification}
            selectedHour={selectedHour}
            loading={loading}
            error={error}
          />

          <HourlyVisitorTrendChart
            hourlyRecords={filteredHourlyTrend}
            stores={filteredStores}
            availableHours={availableHours}
            classification={classification}
            selectedHour={selectedHour}
            selectedPoi={selectedPoi}
            loading={loading}
            error={error}
          />

          <div className="tables-grid">
            <div className="table-card">
              <div className="table-header-row">
                <h3>
                  Top Store-Pair Overlap ({classification}
                  {selectedHour !== '' ? ` · Hour ${String(selectedHour).padStart(2, '0')}` : ''})
                </h3>
                <span className="table-count-chip">{filteredOverlap.length} pairs</span>
              </div>
              {filteredOverlap.length === 0 ? (
                <p className="empty-state">No overlapping store pairs match the current filter.</p>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Store A</th>
                        <th>Store B</th>
                        <th className="num-col">Shared</th>
                        <th className="num-col">A→B %</th>
                        <th className="num-col">B→A %</th>
                        <th className="num-col">Jaccard %</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredOverlap.slice(0, 8).map((row) => (
                        <tr key={`${row.store_a_id}_${row.store_b_id}_${row.visit_hour ?? 'all'}`}>
                          <td className="store-cell">{row.store_a_name}</td>
                          <td className="store-cell">{row.store_b_name}</td>
                          <td className="num-col">
                            <span className="metric-pill">{row.shared_count_metric}</span>
                          </td>
                          <td className="num-col">{row.store_a_pct_metric}%</td>
                          <td className="num-col">{row.store_b_pct_metric}%</td>
                          <td className="num-col highlight-metric">
                            {row.jaccard_pct_metric !== null ? `${row.jaccard_pct_metric}%` : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="table-card">
              <div className="table-header-row">
                <h3>Hourly Store Activity</h3>
                <span className="table-count-chip">{filteredHourly.length} rows</span>
              </div>
              {filteredHourly.length === 0 ? (
                <p className="empty-state">No hourly visitor records match the current filter.</p>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Store</th>
                        <th>Hour</th>
                        <th className="num-col">Strict Visitors</th>
                        <th className="num-col">500m Catchment</th>
                        <th className="num-col">Catchment Pings</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredHourly.slice(0, 10).map((row) => (
                        <tr key={row.store_hourly_sk || `${row.store_id}_${row.visit_hour}`}>
                          <td className="store-cell">{row.store_name}</td>
                          <td>
                            <span className="hour-badge">
                              {String(row.visit_hour).padStart(2, '0')}:00
                            </span>
                          </td>
                          <td className="num-col highlight-metric">
                            {row.geofence_unique_visitors}
                          </td>
                          <td className="num-col">{row.unique_visitors}</td>
                          <td className="num-col">
                            {row.total_catchment_pings.toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
