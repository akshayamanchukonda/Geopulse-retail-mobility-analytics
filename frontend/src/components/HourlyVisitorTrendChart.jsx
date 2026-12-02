import React, { useEffect, useMemo, useState } from 'react';

const SERIES_COLORS = ['#38bdf8', '#10b981', '#f59e0b', '#22d3ee', '#f43f5e'];

function toSafeNum(val, fallback = 0) {
  const n = Number(val);
  return Number.isFinite(n) ? n : fallback;
}

export function formatHourLabel(hour) {
  const h = Number(hour);
  if (!Number.isInteger(h) || h < 0 || h > 23) return '--:--';
  return `${String(h).padStart(2, '0')}:00`;
}

/**
 * Derive verified hourly visitor trend timeline and series from /api/hourly-visitors rows.
 * Preserves gap hours (missing observations -> null) so line charts break cleanly instead of
 * fabricating interpolated visitor counts, and never sums store-hour unique visitors into a
 * fake network unique-device count.
 */
export function buildHourlyTrendSeries({
  hourlyRecords = [],
  availableHours = [],
  classification = 'STRICT_GEOFENCE',
  focusedStoreId = '',
  viewMode = 'comparison',
  maxStores = 5
}) {
  const validRecords = (hourlyRecords || []).filter((row) => {
    const h = Number(row?.visit_hour);
    return row?.store_id && Number.isInteger(h) && h >= 0 && h <= 23;
  });

  const validExpectedHours = (availableHours || [])
    .map((h) => Number(h))
    .filter((h) => Number.isInteger(h) && h >= 0 && h <= 23);

  if (validRecords.length === 0) {
    const fallbackTimeline = Array.from(new Set(validExpectedHours)).sort((a, b) => a - b);
    return {
      hours: fallbackTimeline,
      missingHours: [],
      series: [],
      hourStats: new Map(),
      effectiveMode: focusedStoreId ? 'single_store' : viewMode,
      focusedStoreName: null
    };
  }

  const recordHours = validRecords.map((r) => Number(r.visit_hour));
  const combinedHours = [...recordHours, ...validExpectedHours];
  const minHour = Math.min(...combinedHours);
  const maxHour = Math.max(...combinedHours);

  const timelineHours = [];
  for (let h = minHour; h <= maxHour; h += 1) {
    timelineHours.push(h);
  }

  const observedHoursSet = new Set(recordHours);
  const missingHours = timelineHours.filter((h) => !observedHoursSet.has(h));

  // Aggregate per-hour statistics cleanly for tooltip context & single/overall modes
  const byStoreHour = new Map(); // store_id -> Map<hour, row>
  const storeMeta = new Map(); // store_id -> { storeId, storeName, category, totalMetric, activeHours }
  const hourAgg = new Map(); // hour -> { storeCount, strictSum, catchmentSum, catchmentPings, geofencePings, weightedDwellSum, dwellWeight }

  for (const row of validRecords) {
    const sid = row.store_id;
    const h = Number(row.visit_hour);
    const strictVis = Math.max(0, toSafeNum(row.geofence_unique_visitors, 0));
    const catchmentVis = Math.max(0, toSafeNum(row.unique_visitors, 0));
    const cPings = Math.max(0, toSafeNum(row.total_catchment_pings, 0));
    const gPings = Math.max(0, toSafeNum(row.geofence_pings, 0));
    const avgDwell = Math.max(0, toSafeNum(row.avg_dwell_time_sec, 0));

    if (!byStoreHour.has(sid)) {
      byStoreHour.set(sid, new Map());
    }
    byStoreHour.get(sid).set(h, {
      strictVisitors: strictVis,
      catchmentVisitors: catchmentVis,
      catchmentPings: cPings,
      geofencePings: gPings,
      avgDwellSec: avgDwell
    });

    const metricVal = classification === 'STRICT_GEOFENCE' ? strictVis : catchmentVis;
    const existingMeta = storeMeta.get(sid) || {
      storeId: sid,
      storeName: row.store_name || sid,
      category: row.store_category || 'Retail',
      totalMetric: 0,
      peakMetric: 0,
      activeHours: 0
    };
    existingMeta.totalMetric += metricVal;
    existingMeta.peakMetric = Math.max(existingMeta.peakMetric, metricVal);
    existingMeta.activeHours += 1;
    storeMeta.set(sid, existingMeta);

    const hEntry = hourAgg.get(h) || {
      storeCount: 0,
      strictSum: 0,
      catchmentSum: 0,
      catchmentPings: 0,
      geofencePings: 0,
      weightedDwellSum: 0,
      dwellWeight: 0
    };
    hEntry.storeCount += 1;
    hEntry.strictSum += strictVis;
    hEntry.catchmentSum += catchmentVis;
    hEntry.catchmentPings += cPings;
    hEntry.geofencePings += gPings;
    const dWeight = cPings > 0 ? cPings : 1;
    hEntry.weightedDwellSum += avgDwell * dWeight;
    hEntry.dwellWeight += dWeight;
    hourAgg.set(h, hEntry);
  }

  const hourStats = new Map();
  for (const h of timelineHours) {
    const raw = hourAgg.get(h);
    if (!raw) {
      hourStats.set(h, {
        hour: h,
        isMissing: true,
        storeCount: 0,
        meanStrictVisitors: null,
        meanCatchmentVisitors: null,
        totalCatchmentPings: 0,
        geofencePings: 0,
        avgDwellSec: null
      });
    } else {
      hourStats.set(h, {
        hour: h,
        isMissing: false,
        storeCount: raw.storeCount,
        meanStrictVisitors: Number((raw.strictSum / raw.storeCount).toFixed(1)),
        meanCatchmentVisitors: Number((raw.catchmentSum / raw.storeCount).toFixed(1)),
        totalCatchmentPings: raw.catchmentPings,
        geofencePings: raw.geofencePings,
        avgDwellSec:
          raw.dwellWeight > 0 ? Number((raw.weightedDwellSum / raw.dwellWeight).toFixed(1)) : 0
      });
    }
  }

  const resolvedStoreId =
    focusedStoreId && byStoreHour.has(focusedStoreId)
      ? focusedStoreId
      : byStoreHour.size === 1
      ? Array.from(byStoreHour.keys())[0]
      : '';

  // Single-store view: show both Strict Geofence and 500m Catchment trajectories together
  if (resolvedStoreId) {
    const sMap = byStoreHour.get(resolvedStoreId);
    const sInfo = storeMeta.get(resolvedStoreId);
    const strictPoints = timelineHours.map((h) => {
      const rec = sMap?.get(h);
      return rec
        ? {
            hour: h,
            value: rec.strictVisitors,
            pings: rec.geofencePings,
            dwellSec: rec.avgDwellSec
          }
        : { hour: h, value: null, pings: 0, dwellSec: null };
    });
    const catchmentPoints = timelineHours.map((h) => {
      const rec = sMap?.get(h);
      return rec
        ? {
            hour: h,
            value: rec.catchmentVisitors,
            pings: rec.catchmentPings,
            dwellSec: rec.avgDwellSec
          }
        : { hour: h, value: null, pings: 0, dwellSec: null };
    });

    return {
      hours: timelineHours,
      missingHours,
      hourStats,
      effectiveMode: 'single_store',
      focusedStoreName: sInfo?.storeName || resolvedStoreId,
      series: [
        {
          id: `${resolvedStoreId}_strict`,
          label: 'Strict Geofence Visitors',
          color: '#10b981',
          dashed: false,
          points: strictPoints
        },
        {
          id: `${resolvedStoreId}_catchment`,
          label: '500m Catchment Visitors',
          color: '#38bdf8',
          dashed: false,
          points: catchmentPoints
        }
      ]
    };
  }

  // Overall corridor averages view: compares Corridor Mean Strict vs Mean 500m Catchment / store
  if (viewMode === 'overall') {
    const meanStrictPoints = timelineHours.map((h) => {
      const st = hourStats.get(h);
      return {
        hour: h,
        value: st && !st.isMissing ? st.meanStrictVisitors : null,
        pings: st?.geofencePings ?? 0,
        dwellSec: st?.avgDwellSec ?? null
      };
    });
    const meanCatchmentPoints = timelineHours.map((h) => {
      const st = hourStats.get(h);
      return {
        hour: h,
        value: st && !st.isMissing ? st.meanCatchmentVisitors : null,
        pings: st?.totalCatchmentPings ?? 0,
        dwellSec: st?.avgDwellSec ?? null
      };
    });

    return {
      hours: timelineHours,
      missingHours,
      hourStats,
      effectiveMode: 'overall',
      focusedStoreName: null,
      series: [
        {
          id: 'corridor_mean_strict',
          label: 'Corridor Avg Strict / Store',
          color: '#10b981',
          dashed: false,
          points: meanStrictPoints
        },
        {
          id: 'corridor_mean_catchment',
          label: 'Corridor Avg Catchment / Store',
          color: '#38bdf8',
          dashed: false,
          points: meanCatchmentPoints
        }
      ]
    };
  }

  // Multi-store comparison view: plot top N stores + dashed Corridor Mean reference line
  const rankedStores = Array.from(storeMeta.values()).sort(
    (a, b) => b.totalMetric - a.totalMetric || b.peakMetric - a.peakMetric
  );
  const topStores = rankedStores.slice(0, maxStores);

  const storeSeries = topStores.map((meta, idx) => {
    const sMap = byStoreHour.get(meta.storeId);
    const points = timelineHours.map((h) => {
      const rec = sMap?.get(h);
      if (!rec) return { hour: h, value: null, pings: 0, dwellSec: null };
      const isStrict = classification === 'STRICT_GEOFENCE';
      return {
        hour: h,
        value: isStrict ? rec.strictVisitors : rec.catchmentVisitors,
        pings: isStrict ? rec.geofencePings : rec.catchmentPings,
        dwellSec: rec.avgDwellSec
      };
    });
    return {
      id: meta.storeId,
      label: meta.storeName,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
      dashed: false,
      points
    };
  });

  if (storeSeries.length > 1) {
    storeSeries.push({
      id: 'corridor_avg_ref',
      label: 'Corridor Avg / Store',
      color: '#94a3b8',
      dashed: true,
      points: timelineHours.map((h) => {
        const st = hourStats.get(h);
        const val =
          !st || st.isMissing
            ? null
            : classification === 'STRICT_GEOFENCE'
            ? st.meanStrictVisitors
            : st.meanCatchmentVisitors;
        return {
          hour: h,
          value: val,
          pings: st?.totalCatchmentPings ?? 0,
          dwellSec: st?.avgDwellSec ?? null
        };
      })
    });
  }

  return {
    hours: timelineHours,
    missingHours,
    hourStats,
    effectiveMode: 'comparison',
    focusedStoreName: null,
    series: storeSeries
  };
}

function buildLineSegments(coords) {
  const segments = [];
  let current = [];
  for (const pt of coords) {
    if (pt === null) {
      if (current.length > 0) {
        segments.push(current);
        current = [];
      }
    } else {
      current.push(pt);
    }
  }
  if (current.length > 0) {
    segments.push(current);
  }
  return segments;
}

export default function HourlyVisitorTrendChart({
  hourlyRecords = [],
  stores = [],
  availableHours = [],
  classification = 'STRICT_GEOFENCE',
  selectedHour = '',
  selectedPoi = '',
  loading = false,
  error = ''
}) {
  const [viewMode, setViewMode] = useState('comparison');
  const [localStoreId, setLocalStoreId] = useState('');
  const [hoveredHour, setHoveredHour] = useState(null);

  useEffect(() => {
    setLocalStoreId(selectedPoi || '');
  }, [selectedPoi]);

  const effectiveStoreId = selectedPoi || localStoreId;

  const trend = useMemo(
    () =>
      buildHourlyTrendSeries({
        hourlyRecords,
        availableHours,
        classification,
        focusedStoreId: effectiveStoreId,
        viewMode
      }),
    [hourlyRecords, availableHours, classification, effectiveStoreId, viewMode]
  );

  const { hours, missingHours, series, hourStats, effectiveMode, focusedStoreName } = trend;

  const yMax = useMemo(() => {
    const vals = [];
    for (const s of series) {
      for (const p of s.points) {
        if (typeof p.value === 'number' && Number.isFinite(p.value)) {
          vals.push(p.value);
        }
      }
    }
    if (vals.length === 0) return 10;
    const rawMax = Math.max(...vals);
    if (rawMax <= 10) return Math.max(5, Math.ceil(rawMax * 1.2));
    return Math.ceil((rawMax * 1.12) / 5) * 5;
  }, [series]);

  const defaultActiveHour = useMemo(() => {
    if (selectedHour !== '' && hours.includes(Number(selectedHour))) {
      return Number(selectedHour);
    }
    for (const h of hours) {
      const st = hourStats.get(h);
      if (st && !st.isMissing) return h;
    }
    return hours[0] ?? null;
  }, [hours, hourStats, selectedHour]);

  const activeHour =
    hoveredHour !== null && hours.includes(hoveredHour) ? hoveredHour : defaultActiveHour;

  // SVG chart geometry
  const W = 680;
  const H = 236;
  const padL = 44;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const xForIndex = (idx) => {
    if (hours.length <= 1) return padL + plotW / 2;
    return padL + (idx / (hours.length - 1)) * plotW;
  };
  const yForValue = (val) => padT + plotH - (val / yMax) * plotH;

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(yMax * t));

  const activeHourMeta = activeHour !== null ? hourStats.get(activeHour) : null;
  const singleStoreHourDetail = useMemo(() => {
    if (effectiveMode !== 'single_store' || activeHour === null) return null;
    const strictPt = series[0]?.points?.find((p) => p.hour === activeHour);
    const catchmentPt = series[1]?.points?.find((p) => p.hour === activeHour);
    if (!strictPt && !catchmentPt) return null;
    const isGap = strictPt?.value === null && catchmentPt?.value === null;
    return {
      isMissing: isGap,
      dwellSec: strictPt?.dwellSec ?? catchmentPt?.dwellSec ?? null,
      geofencePings: strictPt?.pings ?? 0,
      catchmentPings: catchmentPt?.pings ?? 0
    };
  }, [effectiveMode, series, activeHour]);
  const selectableStores = useMemo(() => {
    const map = new Map();
    for (const st of stores || []) {
      map.set(st.poi_id, st.poi_name);
    }
    for (const row of hourlyRecords || []) {
      if (row.store_id && !map.has(row.store_id)) {
        map.set(row.store_id, row.store_name || row.store_id);
      }
    }
    return Array.from(map.entries())
      .map(([id, name]) => ({ id, name }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [stores, hourlyRecords]);

  const subtitle =
    effectiveMode === 'single_store'
      ? `Strict Geofence vs 500m Catchment hourly visitor curve for ${focusedStoreName}`
      : effectiveMode === 'overall'
      ? `Corridor average hourly visitors per active store (Strict Geofence vs 500m Catchment)`
      : `Top stores hourly unique visitors (${classification})${
          selectedHour !== '' ? ` · Highlighting ${formatHourLabel(selectedHour)} UTC` : ''
        }`;

  return (
    <section
      className="trend-card"
      aria-label="Hourly Visitor Trend Visualization"
      data-testid="hourly-trend-section"
    >
      <div className="comparison-header">
        <div>
          <div className="trend-title-row">
            <h3>Hourly Visitor Trends</h3>
            {missingHours.length > 0 && (
              <span className="trend-gap-badge" data-testid="trend-missing-hours-badge">
                Missing hour gap: {missingHours.map(formatHourLabel).join(', ')}
              </span>
            )}
          </div>
          <p className="comparison-subtitle">{subtitle}</p>
        </div>

        <div className="trend-controls-row">
          {!selectedPoi && (
            <>
              <div className="comparison-metric-switch" role="group" aria-label="Trend View Mode">
                <button
                  type="button"
                  className={viewMode === 'comparison' && !localStoreId ? 'active' : ''}
                  onClick={() => {
                    setLocalStoreId('');
                    setViewMode('comparison');
                  }}
                >
                  Compare Stores
                </button>
                <button
                  type="button"
                  className={viewMode === 'overall' && !localStoreId ? 'active' : ''}
                  onClick={() => {
                    setLocalStoreId('');
                    setViewMode('overall');
                  }}
                >
                  Corridor Avg
                </button>
              </div>

              <select
                aria-label="Trend Store Focus"
                className="trend-store-select"
                value={localStoreId}
                onChange={(e) => setLocalStoreId(e.target.value)}
              >
                <option value="">All Visible Stores</option>
                {selectableStores.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.name}
                  </option>
                ))}
              </select>
            </>
          )}
        </div>
      </div>

      {loading && series.length === 0 ? (
        <p className="empty-state" data-testid="trend-loading">
          Loading hourly visitor trend series...
        </p>
      ) : error && series.length === 0 ? (
        <p className="empty-state" data-testid="trend-error">
          Hourly visitor trends unavailable: {error}
        </p>
      ) : series.length === 0 ? (
        <p className="empty-state" data-testid="trend-empty">
          No hourly visitor records available to plot for the current selection.
        </p>
      ) : (
        <div className="trend-body">
          <div className="trend-canvas-wrap">
            <svg
              className="trend-svg"
              viewBox={`0 0 ${W} ${H}`}
              role="img"
              aria-label="Hourly visitor trend line chart"
              data-testid="hourly-trend-svg"
            >
              {/* Horizontal Y gridlines & axis labels */}
              {yTicks.map((tick) => {
                const y = yForValue(tick);
                return (
                  <g key={`y-${tick}`}>
                    <line
                      x1={padL}
                      x2={W - padR}
                      y1={y}
                      y2={y}
                      className="trend-grid-line"
                    />
                    <text
                      x={padL - 8}
                      y={y + 4}
                      textAnchor="end"
                      className="trend-axis-label"
                    >
                      {tick}
                    </text>
                  </g>
                );
              })}

              {/* Vertical guide for selected sidebar hour or hovered hour */}
              {hours.map((h, idx) => {
                const x = xForIndex(idx);
                const isSelectedSidebarHour = selectedHour !== '' && Number(selectedHour) === h;
                const isActive = activeHour === h;
                const st = hourStats.get(h);
                return (
                  <g key={`x-${h}`}>
                    {st?.isMissing && (
                      <line
                        x1={x}
                        x2={x}
                        y1={padT}
                        y2={padT + plotH}
                        className="trend-gap-guide"
                      />
                    )}
                    {isSelectedSidebarHour && (
                      <line
                        x1={x}
                        x2={x}
                        y1={padT}
                        y2={padT + plotH}
                        className="trend-selected-guide"
                      />
                    )}
                    {isActive && (
                      <line
                        x1={x}
                        x2={x}
                        y1={padT}
                        y2={padT + plotH}
                        className="trend-hover-guide"
                      />
                    )}
                    <text
                      x={x}
                      y={H - 10}
                      textAnchor="middle"
                      className={`trend-axis-label ${isActive ? 'is-active' : ''}`}
                    >
                      {formatHourLabel(h)}
                    </text>
                  </g>
                );
              })}

              {/* Series polylines broken cleanly across null gap hours */}
              {series.map((s) => {
                const mappedCoords = s.points.map((pt, idx) =>
                  typeof pt.value === 'number' && Number.isFinite(pt.value)
                    ? { x: xForIndex(idx), y: yForValue(pt.value), hour: pt.hour, value: pt.value }
                    : null
                );
                const segments = buildLineSegments(mappedCoords);
                return (
                  <g key={s.id} data-testid={`trend-series-${s.id}`}>
                    {segments.map((seg, segIdx) => {
                      if (seg.length === 1) return null;
                      const ptsAttr = seg.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
                      return (
                        <polyline
                          key={`${s.id}-seg-${segIdx}`}
                          fill="none"
                          stroke={s.color}
                          strokeWidth={s.dashed ? 2 : 2.5}
                          strokeDasharray={s.dashed ? '5 4' : undefined}
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          points={ptsAttr}
                        />
                      );
                    })}
                    {mappedCoords.map((coord) =>
                      coord ? (
                        <circle
                          key={`${s.id}-pt-${coord.hour}`}
                          cx={coord.x}
                          cy={coord.y}
                          r={activeHour === coord.hour ? 5 : 3.5}
                          fill={coord.hour === activeHour ? '#f8fafc' : s.color}
                          stroke={s.color}
                          strokeWidth={activeHour === coord.hour ? 2.5 : 1.5}
                        />
                      ) : null
                    )}
                  </g>
                );
              })}

              {/* Accessible interactive hover/focus bands per hour */}
              {hours.map((h, idx) => {
                const x = xForIndex(idx);
                const bandW = hours.length > 1 ? plotW / hours.length : plotW;
                return (
                  <rect
                    key={`hit-${h}`}
                    x={Math.max(padL, x - bandW / 2)}
                    y={padT}
                    width={bandW}
                    height={plotH}
                    fill="transparent"
                    className="trend-hit-band"
                    tabIndex={0}
                    role="button"
                    aria-label={`Inspect hour ${formatHourLabel(h)} UTC`}
                    onMouseEnter={() => setHoveredHour(h)}
                    onFocus={() => setHoveredHour(h)}
                    onClick={() => setHoveredHour(h)}
                  />
                );
              })}
            </svg>

            <div className="trend-legend" aria-label="Trend Legend">
              {series.map((s) => (
                <span key={`leg-${s.id}`} className="trend-legend-item">
                  <span
                    className={`trend-legend-line ${s.dashed ? 'is-dashed' : ''}`}
                    style={{ '--series-color': s.color }}
                  />
                  <span>{s.label}</span>
                </span>
              ))}
            </div>
          </div>

          {activeHour !== null && (
            <aside className="comparison-tooltip-card trend-tooltip-card" data-testid="trend-tooltip">
              <div className="comp-tip-head">
                <span className="comp-tip-eyebrow">
                  {selectedHour !== '' && Number(selectedHour) === activeHour
                    ? 'Active Filter Hour'
                    : 'Hour Snapshot'}
                </span>
                <strong>{formatHourLabel(activeHour)} – {String(activeHour).padStart(2, '0')}:59 UTC</strong>
                <span className="comp-tip-cat">
                  {effectiveMode === 'single_store'
                    ? singleStoreHourDetail?.isMissing
                      ? `No observation for ${focusedStoreName}`
                      : `${focusedStoreName}${
                          typeof singleStoreHourDetail?.dwellSec === 'number'
                            ? ` · Avg dwell ${singleStoreHourDetail.dwellSec.toFixed(1)}s`
                            : ''
                        }`
                    : activeHourMeta?.isMissing
                    ? 'No hourly observation logged'
                    : `${activeHourMeta?.storeCount || 0} active store${
                        activeHourMeta?.storeCount === 1 ? '' : 's'
                      }${
                        typeof activeHourMeta?.avgDwellSec === 'number'
                          ? ` · Avg dwell ${activeHourMeta.avgDwellSec.toFixed(1)}s`
                          : ''
                      }`}
                </span>
              </div>

              <dl className="comp-tip-stats">
                {series.map((s) => {
                  const pt = s.points.find((p) => p.hour === activeHour);
                  const displayVal =
                    pt && typeof pt.value === 'number'
                      ? effectiveMode === 'overall' || s.dashed
                        ? `${pt.value.toFixed(1)} avg`
                        : `${pt.value.toLocaleString()} visitors`
                      : 'Gap / No data';
                  return (
                    <div key={`tip-${s.id}`}>
                      <dt className="trend-tip-label">
                        <span
                          className="trend-tip-dot"
                          style={{ backgroundColor: s.color }}
                        />
                        {s.label}
                      </dt>
                      <dd>{displayVal}</dd>
                    </div>
                  );
                })}
                {effectiveMode === 'single_store'
                  ? !singleStoreHourDetail?.isMissing && (
                      <div>
                        <dt>Store Catchment / Geofence Pings</dt>
                        <dd>
                          {(singleStoreHourDetail?.catchmentPings || 0).toLocaleString()} /{' '}
                          {(singleStoreHourDetail?.geofencePings || 0).toLocaleString()}
                        </dd>
                      </div>
                    )
                  : !activeHourMeta?.isMissing && (
                      <div>
                        <dt>Catchment / Geofence Pings</dt>
                        <dd>
                          {(activeHourMeta?.totalCatchmentPings || 0).toLocaleString()} /{' '}
                          {(activeHourMeta?.geofencePings || 0).toLocaleString()}
                        </dd>
                      </div>
                    )}
              </dl>
            </aside>
          )}
        </div>
      )}
    </section>
  );
}
