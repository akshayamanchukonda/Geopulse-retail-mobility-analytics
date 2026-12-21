import React, { useEffect, useState } from 'react';

export const SPEED_OPTIONS = [
  { label: '0.5x', ms: 2400 },
  { label: '1x', ms: 1200 },
  { label: '2x', ms: 600 }
];

export default function TimeSliderControl({
  selectedHour = '',
  availableHours = [],
  onSelectHour,
  onResetHour
}) {
  const [isPlaying, setIsPlaying] = useState(false);
  const [speedMs, setSpeedMs] = useState(1200);

  const hasSelectedHour = selectedHour !== '' && selectedHour !== null && selectedHour !== undefined;
  const numericHour = hasSelectedHour ? Number(selectedHour) : 0;
  const observedSet = new Set((availableHours || []).map((h) => Number(h)));
  const isHourObserved = !hasSelectedHour || observedSet.has(numericHour);

  // Stop playback cleanly when hour 23 is reached.
  useEffect(() => {
    if (isPlaying && hasSelectedHour && numericHour >= 23) {
      setIsPlaying(false);
    }
  }, [isPlaying, hasSelectedHour, numericHour]);

  // Advance hours sequentially during playback.
  useEffect(() => {
    if (!isPlaying) return undefined;
    const timer = window.setInterval(() => {
      onSelectHour((prev) => {
        if (prev === '' || prev === null || prev === undefined) {
          return '0';
        }
        const curr = Number(prev);
        if (!Number.isFinite(curr) || curr >= 23) {
          return '23';
        }
        return String(curr + 1);
      });
    }, speedMs);
    return () => window.clearInterval(timer);
  }, [isPlaying, speedMs, onSelectHour]);

  const handleManualHour = (nextVal) => {
    setIsPlaying(false);
    onSelectHour(String(nextVal));
  };

  const handlePrev = () => {
    setIsPlaying(false);
    if (!hasSelectedHour) {
      const startHour = availableHours.length > 0 ? availableHours[0] : 0;
      onSelectHour(String(startHour));
      return;
    }
    const prev = Math.max(0, numericHour - 1);
    onSelectHour(String(prev));
  };

  const handleNext = () => {
    setIsPlaying(false);
    if (!hasSelectedHour) {
      const startHour = availableHours.length > 0 ? availableHours[0] : 0;
      onSelectHour(String(startHour));
      return;
    }
    const next = Math.min(23, numericHour + 1);
    onSelectHour(String(next));
  };

  const handlePlayPause = () => {
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (!hasSelectedHour || numericHour >= 23) {
      const firstObserved = availableHours.length > 0 ? availableHours[0] : 0;
      onSelectHour(String(numericHour >= 23 ? 0 : firstObserved));
    }
    setIsPlaying(true);
  };

  const handleReset = () => {
    setIsPlaying(false);
    if (onResetHour) {
      onResetHour();
    } else {
      onSelectHour('0');
    }
  };

  const displayLabel = hasSelectedHour
    ? `${String(numericHour).padStart(2, '0')}:00 – ${String(numericHour).padStart(2, '0')}:59 UTC`
    : 'All Hours (00:00 – 23:59 UTC)';

  return (
    <section
      className="time-slider-bar"
      aria-label="24-Hour Time Slider Controls"
      data-testid="time-slider-control"
    >
      <div className="time-slider-top">
        <div className="time-slider-heading">
          <span className="time-slider-title">24-Hour Mobility Timeline</span>
          <span className="time-hour-badge" data-testid="time-slider-hour-display">
            {displayLabel}
          </span>
          {hasSelectedHour && (
            <span
              className={`time-status-pill ${isHourObserved ? 'has-data' : 'is-empty'}`}
              data-testid="time-slider-data-status"
            >
              {isHourObserved ? 'Observed Data' : 'Empty Hour (0 obs)'}
            </span>
          )}
        </div>

        <div className="time-transport-controls">
          <button
            type="button"
            className="time-btn"
            onClick={handlePrev}
            disabled={hasSelectedHour && numericHour <= 0}
            aria-label="Previous Hour"
            data-testid="time-prev-btn"
          >
            Prev
          </button>
          <button
            type="button"
            className={`time-btn time-btn-primary ${isPlaying ? 'is-playing' : ''}`}
            onClick={handlePlayPause}
            aria-label={isPlaying ? 'Pause Playback' : 'Play 24-Hour Animation'}
            data-testid="time-play-btn"
          >
            {isPlaying ? 'Pause' : 'Play'}
          </button>
          <button
            type="button"
            className="time-btn"
            onClick={handleNext}
            disabled={hasSelectedHour && numericHour >= 23}
            aria-label="Next Hour"
            data-testid="time-next-btn"
          >
            Next
          </button>
          <button
            type="button"
            className="time-btn"
            onClick={handleReset}
            aria-label="Reset Hour Filter"
            data-testid="time-reset-btn"
          >
            Reset
          </button>
          <label className="speed-select-label" htmlFor="time-speed-select">
            Speed
            <select
              id="time-speed-select"
              value={speedMs}
              onChange={(e) => setSpeedMs(Number(e.target.value))}
              aria-label="Animation Speed"
              data-testid="time-speed-select"
            >
              {SPEED_OPTIONS.map((opt) => (
                <option key={opt.ms} value={opt.ms}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="time-range-row">
        <span className="time-edge-label">00:00</span>
        <input
          type="range"
          min="0"
          max="23"
          step="1"
          value={hasSelectedHour ? numericHour : 0}
          onChange={(e) => handleManualHour(e.target.value)}
          aria-label="Select UTC Hour (0 to 23)"
          data-testid="time-slider-range"
        />
        <span className="time-edge-label">23:00</span>
      </div>

      <div className="time-ticks-row" aria-hidden="true">
        {Array.from({ length: 24 }, (_, hr) => {
          const isActive = hasSelectedHour && numericHour === hr;
          const hasObs = observedSet.has(hr);
          return (
            <button
              key={hr}
              type="button"
              tabIndex={-1}
              className={`time-tick ${hasObs ? 'has-obs' : ''} ${isActive ? 'is-active' : ''}`}
              onClick={() => handleManualHour(hr)}
              title={`${String(hr).padStart(2, '0')}:00 UTC`}
            >
              {String(hr).padStart(2, '0')}
            </button>
          );
        })}
      </div>
    </section>
  );
}
