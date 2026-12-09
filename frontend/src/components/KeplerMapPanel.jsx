import React, { Component, useEffect, useMemo, useRef, useState } from 'react';
import { useDispatch } from 'react-redux';
import KeplerGl from '@kepler.gl/components';
import { addDataToMap } from '@kepler.gl/actions';
import { buildKeplerDatasetsAndConfig } from '../keplerConfig';
import { OPENFREEMAP_MAP_STYLES } from '../store';

class MapErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message || 'Unable to initialize WebGL / Kepler.gl map.'
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="map-fallback" role="alert">
          <h3>Kepler.gl Map Renderer Unavailable</h3>
          <p>{this.state.message}</p>
          <p className="muted">
            Tip: Ensure hardware acceleration / WebGL is enabled in your browser.
          </p>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function KeplerMapPanel({
  gpsRecords,
  storeRecords,
  catchmentGeoJson,
  hourlyRecords,
  overlapRecords,
  h3Records = [],
  visibleLayers
}) {
  const dispatch = useDispatch();
  const containerRef = useRef(null);
  const [size, setSize] = useState({ width: 960, height: 620 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;

    const updateSize = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        setSize({
          width: Math.floor(rect.width),
          height: Math.floor(rect.height)
        });
      }
    };

    updateSize();
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(updateSize);
      observer.observe(el);
      return () => observer.disconnect();
    }
    window.addEventListener('resize', updateSize);
    return () => window.removeEventListener('resize', updateSize);
  }, []);

  const payload = useMemo(
    () =>
      buildKeplerDatasetsAndConfig({
        gpsRecords,
        storeRecords,
        catchmentGeoJson,
        hourlyRecords,
        overlapRecords,
        h3Records,
        visibleLayers
      }),
    [gpsRecords, storeRecords, catchmentGeoJson, hourlyRecords, overlapRecords, h3Records, visibleLayers]
  );

  useEffect(() => {
    if (!payload.datasets.length) return;
    dispatch(
      addDataToMap({
        datasets: payload.datasets,
        options: { centerMap: false, readOnly: false },
        config: payload.config
      })
    );
  }, [dispatch, payload]);

  const hasAnyData = payload.datasets.length > 0;

  return (
    <div className="kepler-container" ref={containerRef} data-testid="kepler-map-wrapper">
      {!hasAnyData && (
        <div className="map-empty-hint" data-testid="map-empty-hint">
          No valid geospatial records match the current filter selection.
        </div>
      )}
      <MapErrorBoundary>
        <KeplerGl
          id="geopulse_map"
          mapboxApiAccessToken="openfreemap-public-tiles"
          mapStyles={OPENFREEMAP_MAP_STYLES}
          mapStylesReplaceDefault={true}
          width={size.width}
          height={size.height}
          appName="GeoPulse Retail Mobility Analytics"
          version="v1"
        />
      </MapErrorBoundary>
      <div className="map-attribution-bar" data-testid="map-attribution">
        <span>Basemap:</span>
        <a href="https://openfreemap.org" target="_blank" rel="noopener noreferrer">
          OpenFreeMap
        </a>
        <span>·</span>
        <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener noreferrer">
          OpenMapTiles
        </a>
        <span>·</span>
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noopener noreferrer"
        >
          © OpenStreetMap
        </a>
      </div>
    </div>
  );
}
