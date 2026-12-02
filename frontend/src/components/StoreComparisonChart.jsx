import React, { useMemo, useState } from 'react';

const METRIC_MODES = [
  { key: 'unique_visitors', label: 'Unique Visitors', unit: '' },
  { key: 'avg_dwell_sec', label: 'Avg Dwell (s)', unit: 's' },
  { key: 'geofence_capture_pct', label: 'Geofence Share %', unit: '%' }
];

function toSafeNum(val, fallback = 0) {
  const n = Number(val);
  return Number.isFinite(n) ? n : fallback;
}

/**
 * Derive verified store-level comparison rows from existing API payloads
 * (/api/stores, /api/hourly-visitors, /api/store-overlap) without double-counting
 * unique devices across hours.
 */
export function buildStoreComparisonRows({
  storeComparisonRows = [],
  stores = [],
  hourlyRecords = [],
  overlapRecords = [],
  classification = 'STRICT_GEOFENCE',
  selectedHour = ''
}) {
  if (!Array.isArray(stores) || stores.length === 0) {
    return [];
  }

  // Prefer validated rows from dedicated /api/store-comparison endpoint when available
  if (Array.isArray(storeComparisonRows) && storeComparisonRows.length > 0) {
    const allowedStoreIds = new Set(stores.map((s) => s.poi_id));
    const apiFiltered = storeComparisonRows.filter((row) => allowedStoreIds.has(row.store_id));
    if (apiFiltered.length > 0) {
      return apiFiltered.map((row) => {
        const isStrict = classification === 'STRICT_GEOFENCE';
        const exactCount = isStrict ? row.has_exact_strict_count : row.has_exact_catchment_count;
        const val = isStrict ? row.strict_unique_visitors : row.catchment_unique_visitors;
        const hrs = Array.isArray(row.hourly_breakdown) ? row.hourly_breakdown : [];
        const meanHourlyStrict =
          hrs.length > 0
            ? Number(
                (
                  hrs.reduce((acc, h) => acc + toSafeNum(h.strict_unique_visitors, 0), 0) /
                  hrs.length
                ).toFixed(1)
              )
            : 0;
        return {
          poiId: row.store_id,
          poiName: row.store_name,
          category: row.category || 'Retail',
          uniqueVisitors: toSafeNum(val, 0),
          hasExactUniqueCount: Boolean(exactCount),
          avgDwellSec: Number(toSafeNum(row.avg_dwell_time_sec, 0).toFixed(1)),
          geofenceCapturePct: Number(toSafeNum(row.geofence_capture_pct, 0).toFixed(2)),
          catchmentPings: Math.max(0, toSafeNum(row.total_catchment_pings, 0)),
          geofencePings: Math.max(0, toSafeNum(row.geofence_pings, 0)),
          meanHourlyStrict
        };
      });
    }
  }

  // Exact period unique visitors per store from FCT_STORE_CANNIBALIZATION (/api/store-overlap)
  const periodUniqueMap = new Map();
  for (const pair of overlapRecords || []) {
    if (pair.visit_classification && pair.visit_classification !== classification) {
      continue;
    }
    if (pair.store_a_id && typeof pair.store_a_unique_visitors === 'number') {
      periodUniqueMap.set(pair.store_a_id, pair.store_a_unique_visitors);
    }
    if (pair.store_b_id && typeof pair.store_b_unique_visitors === 'number') {
      periodUniqueMap.set(pair.store_b_id, pair.store_b_unique_visitors);
    }
  }

  // Aggregate additive hourly ping/dwell statistics from MART_HOURLY_STORE_VISITORS (/api/hourly-visitors)
  const hourlyAggMap = new Map();
  for (const row of hourlyRecords || []) {
    const sid = row.store_id;
    if (!sid) continue;
    const current = hourlyAggMap.get(sid) || {
      hoursCount: 0,
      catchmentPings: 0,
      geofencePings: 0,
      weightedDwellSum: 0,
      dwellWeight: 0,
      hourlyStrictVisitors: null,
      hourlyCatchmentVisitors: null,
      strictHourSum: 0
    };
    const cPings = Math.max(0, toSafeNum(row.total_catchment_pings, 0));
    const gPings = Math.max(0, toSafeNum(row.geofence_pings, 0));
    const avgDwell = Math.max(0, toSafeNum(row.avg_dwell_time_sec, 0));
    const gVisitors = Math.max(0, toSafeNum(row.geofence_unique_visitors, 0));
    const cVisitors = Math.max(0, toSafeNum(row.unique_visitors, 0));

    current.hoursCount += 1;
    current.catchmentPings += cPings;
    current.geofencePings += gPings;
    current.strictHourSum += gVisitors;
    if (cPings > 0) {
      current.weightedDwellSum += avgDwell * cPings;
      current.dwellWeight += cPings;
    } else {
      current.weightedDwellSum += avgDwell;
      current.dwellWeight += 1;
    }

    if (selectedHour !== '' && Number(row.visit_hour) === Number(selectedHour)) {
      current.hourlyStrictVisitors = gVisitors;
      current.hourlyCatchmentVisitors = cVisitors;
    }
    hourlyAggMap.set(sid, current);
  }

  const rows = [];
  for (const store of stores) {
    const agg = hourlyAggMap.get(store.poi_id);
    // If an hour filter is active and no hourly record matched this store, skip it
    if (selectedHour !== '' && !agg) {
      continue;
    }

    let uniqueVisitors = null;
    if (selectedHour !== '') {
      uniqueVisitors =
        classification === 'STRICT_GEOFENCE'
          ? agg?.hourlyStrictVisitors ?? null
          : agg?.hourlyCatchmentVisitors ?? null;
    } else if (periodUniqueMap.has(store.poi_id)) {
      uniqueVisitors = periodUniqueMap.get(store.poi_id);
    }

    const catchmentPings = agg?.catchmentPings ?? 0;
    const geofencePings = agg?.geofencePings ?? 0;
    const avgDwellSec =
      agg && agg.dwellWeight > 0
        ? Number((agg.weightedDwellSum / agg.dwellWeight).toFixed(1))
        : 0;
    const geofenceCapturePct =
      catchmentPings > 0
        ? Number(((geofencePings * 100) / catchmentPings).toFixed(2))
        : 0;
    const meanHourlyStrict =
      agg && agg.hoursCount > 0
        ? Number((agg.strictHourSum / agg.hoursCount).toFixed(1))
        : 0;

    // Require at least hourly or period data before charting a store
    if (uniqueVisitors === null && !agg) {
      continue;
    }

    rows.push({
      poiId: store.poi_id,
      poiName: store.poi_name,
      category: store.category || 'Retail',
      uniqueVisitors: uniqueVisitors ?? 0,
      hasExactUniqueCount: uniqueVisitors !== null,
      avgDwellSec,
      geofenceCapturePct,
      catchmentPings,
      geofencePings,
      meanHourlyStrict
    });
  }

  return rows;
}

export default function StoreComparisonChart({
  storeComparisonRows = [],
  stores = [],
  hourlyRecords = [],
  overlapRecords = [],
  classification = 'STRICT_GEOFENCE',
  selectedHour = '',
  loading = false,
  error = ''
}) {
  const [metricKey, setMetricKey] = useState('unique_visitors');
  const [hoveredPoiId, setHoveredPoiId] = useState(null);

  const rows = useMemo(
    () =>
      buildStoreComparisonRows({
        storeComparisonRows,
        stores,
        hourlyRecords,
        overlapRecords,
        classification,
        selectedHour
      }),
    [storeComparisonRows, stores, hourlyRecords, overlapRecords, classification, selectedHour]
  );

  const sortedRows = useMemo(() => {
    const copy = [...rows];
    copy.sort((a, b) => {
      if (metricKey === 'avg_dwell_sec') return b.avgDwellSec - a.avgDwellSec;
      if (metricKey === 'geofence_capture_pct') return b.geofenceCapturePct - a.geofenceCapturePct;
      return b.uniqueVisitors - a.uniqueVisitors;
    });
    return copy;
  }, [rows, metricKey]);

  const maxValue = useMemo(() => {
    const vals = sortedRows.map((r) => {
      if (metricKey === 'avg_dwell_sec') return r.avgDwellSec;
      if (metricKey === 'geofence_capture_pct') return r.geofenceCapturePct;
      return r.uniqueVisitors;
    });
    return Math.max(1, ...vals);
  }, [sortedRows, metricKey]);

  const activeRow =
    sortedRows.find((r) => r.poiId === hoveredPoiId) || sortedRows[0] || null;

  const activeMetricMeta = METRIC_MODES.find((m) => m.key === metricKey) || METRIC_MODES[0];

  const getMetricValue = (row) => {
    if (metricKey === 'avg_dwell_sec') return row.avgDwellSec;
    if (metricKey === 'geofence_capture_pct') return row.geofenceCapturePct;
    return row.uniqueVisitors;
  };

  const formatMetricValue = (row) => {
    const val = getMetricValue(row);
    if (metricKey === 'avg_dwell_sec') return `${val.toFixed(1)} s`;
    if (metricKey === 'geofence_capture_pct') return `${val.toFixed(2)}%`;
    return row.hasExactUniqueCount ? val.toLocaleString() : '—';
  };

  const barToneClass =
    metricKey === 'avg_dwell_sec'
      ? 'bar-amber'
      : metricKey === 'geofence_capture_pct'
      ? 'bar-cyan'
      : classification === 'STRICT_GEOFENCE'
      ? 'bar-emerald'
      : 'bar-sky';

  const subtitleText =
    metricKey === 'unique_visitors'
      ? selectedHour === ''
        ? `Deduplicated period visitors (${classification}) across ${sortedRows.length} stores`
        : `Hour ${String(selectedHour).padStart(2, '0')}:00 UTC unique visitors (${classification})`
      : metricKey === 'avg_dwell_sec'
      ? `Ping-weighted average dwell duration per store (${selectedHour === '' ? 'all hours' : `${String(selectedHour).padStart(2, '0')}:00 UTC`})`
      : `Micro-geofence ping share of 500m corridor pings per store`;

  return (
    <section
      className="comparison-card"
      aria-label="Store Comparison Chart"
      data-testid="store-comparison-section"
    >
      <div className="comparison-header">
        <div>
          <h3>Store Comparison Chart</h3>
          <p className="comparison-subtitle">{subtitleText}</p>
        </div>

        <div className="comparison-metric-switch" role="group" aria-label="Comparison Metric">
          {METRIC_MODES.map((m) => (
            <button
              key={m.key}
              type="button"
              className={metricKey === m.key ? 'active' : ''}
              onClick={() => setMetricKey(m.key)}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>

      {loading && sortedRows.length === 0 ? (
        <p className="empty-state" data-testid="comparison-loading">
          Loading store comparison analytics...
        </p>
      ) : error && sortedRows.length === 0 ? (
        <p className="empty-state" data-testid="comparison-error">
          Store comparison unavailable: {error}
        </p>
      ) : sortedRows.length === 0 ? (
        <p className="empty-state" data-testid="comparison-empty">
          No store comparison records match the active filters.
        </p>
      ) : (
        <div className="comparison-body">
          <div
            className="comparison-bars"
            role="list"
            aria-label={`Stores ranked by ${activeMetricMeta.label}`}
          >
            {sortedRows.map((row, idx) => {
              const rawVal = getMetricValue(row);
              const pctWidth = Math.max(2, Math.min(100, (rawVal / maxValue) * 100));
              const isSelected = activeRow?.poiId === row.poiId;
              return (
                <button
                  key={row.poiId}
                  type="button"
                  role="listitem"
                  className={`comparison-row-btn ${isSelected ? 'is-focused' : ''}`}
                  onMouseEnter={() => setHoveredPoiId(row.poiId)}
                  onFocus={() => setHoveredPoiId(row.poiId)}
                  onClick={() => setHoveredPoiId(row.poiId)}
                  data-testid={`comparison-bar-${row.poiId}`}
                >
                  <span className="comp-rank">{idx + 1}</span>
                  <span className="comp-store-label" title={`${row.poiName} (${row.category})`}>
                    <span className="comp-store-name">{row.poiName}</span>
                    <span className="comp-store-cat">{row.category}</span>
                  </span>
                  <span className="comp-track" aria-hidden="true">
                    <svg width="100%" height="10" preserveAspectRatio="none">
                      <rect
                        x="0"
                        y="1"
                        width="100%"
                        height="8"
                        rx="4"
                        className="comp-track-bg"
                      />
                      <rect
                        x="0"
                        y="1"
                        width={`${pctWidth}%`}
                        height="8"
                        rx="4"
                        className={`comp-track-fill ${barToneClass}`}
                      />
                    </svg>
                  </span>
                  <span className="comp-val">{formatMetricValue(row)}</span>
                </button>
              );
            })}
          </div>

          {activeRow && (
            <aside className="comparison-tooltip-card" data-testid="comparison-tooltip">
              <div className="comp-tip-head">
                <span className="comp-tip-eyebrow">Selected Store Breakdown</span>
                <strong>{activeRow.poiName}</strong>
                <span className="comp-tip-cat">{activeRow.category}</span>
              </div>
              <dl className="comp-tip-stats">
                <div>
                  <dt>Unique Visitors ({classification})</dt>
                  <dd>{activeRow.hasExactUniqueCount ? activeRow.uniqueVisitors : '—'}</dd>
                </div>
                <div>
                  <dt>Mean Hourly Strict Visitors</dt>
                  <dd>{activeRow.meanHourlyStrict}</dd>
                </div>
                <div>
                  <dt>Avg Dwell Time</dt>
                  <dd>{activeRow.avgDwellSec} s</dd>
                </div>
                <div>
                  <dt>Geofence Ping Share</dt>
                  <dd>{activeRow.geofenceCapturePct}%</dd>
                </div>
                <div>
                  <dt>Geofence / Catchment Pings</dt>
                  <dd>
                    {activeRow.geofencePings.toLocaleString()} /{' '}
                    {activeRow.catchmentPings.toLocaleString()}
                  </dd>
                </div>
              </dl>
            </aside>
          )}
        </div>
      )}
    </section>
  );
}
