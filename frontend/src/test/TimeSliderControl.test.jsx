import React, { useState } from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import TimeSliderControl from '../components/TimeSliderControl';

function ControlledSliderHarness({ initialHour = '', availableHours = [9, 10, 11, 12, 13] }) {
  const [hour, setHour] = useState(initialHour);
  return (
    <TimeSliderControl
      selectedHour={hour}
      availableHours={availableHours}
      onSelectHour={setHour}
      onResetHour={() => setHour('')}
    />
  );
}

describe('TimeSliderControl (24-Hour Slider & Animation)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('supports manual slider selection from 0 to 23, Prev/Next navigation, and Reset', () => {
    render(<ControlledSliderHarness />);

    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent(
      'All Hours (00:00 – 23:59 UTC)'
    );

    const slider = screen.getByTestId('time-slider-range');
    expect(slider).toHaveAttribute('min', '0');
    expect(slider).toHaveAttribute('max', '23');

    fireEvent.change(slider, { target: { value: '10' } });
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('10:00 – 10:59 UTC');
    expect(screen.getByTestId('time-slider-data-status')).toHaveTextContent('Observed Data');

    fireEvent.click(screen.getByTestId('time-next-btn'));
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('11:00 – 11:59 UTC');

    fireEvent.click(screen.getByTestId('time-prev-btn'));
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('10:00 – 10:59 UTC');

    // Empty hour renders cleanly without crashing
    fireEvent.change(slider, { target: { value: '3' } });
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('03:00 – 03:59 UTC');
    expect(screen.getByTestId('time-slider-data-status')).toHaveTextContent('Empty Hour (0 obs)');

    fireEvent.click(screen.getByTestId('time-reset-btn'));
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent(
      'All Hours (00:00 – 23:59 UTC)'
    );
  });

  it('plays sequentially, respects speed selector, pauses on manual move, and stops at hour 23', () => {
    render(<ControlledSliderHarness initialHour="20" />);

    fireEvent.change(screen.getByTestId('time-speed-select'), { target: { value: '600' } });
    fireEvent.click(screen.getByTestId('time-play-btn'));
    expect(screen.getByTestId('time-play-btn')).toHaveTextContent('Pause');

    act(() => {
      vi.advanceTimersByTime(600);
    });
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('21:00 – 21:59 UTC');

    act(() => {
      vi.advanceTimersByTime(1200);
    });
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('23:00 – 23:59 UTC');
    // Playback automatically stops cleanly at hour 23
    expect(screen.getByTestId('time-play-btn')).toHaveTextContent('Play');

    // Manual slider movement pauses active playback
    fireEvent.change(screen.getByTestId('time-slider-range'), { target: { value: '9' } });
    fireEvent.click(screen.getByTestId('time-play-btn'));
    expect(screen.getByTestId('time-play-btn')).toHaveTextContent('Pause');

    fireEvent.change(screen.getByTestId('time-slider-range'), { target: { value: '12' } });
    expect(screen.getByTestId('time-play-btn')).toHaveTextContent('Play');
    act(() => {
      vi.advanceTimersByTime(2400);
    });
    expect(screen.getByTestId('time-slider-hour-display')).toHaveTextContent('12:00 – 12:59 UTC');
  });

  it('cleans up animation interval timer on unmount without leaks', () => {
    const clearSpy = vi.spyOn(window, 'clearInterval');
    const { unmount } = render(<ControlledSliderHarness initialHour="9" />);

    fireEvent.click(screen.getByTestId('time-play-btn'));
    unmount();
    expect(clearSpy).toHaveBeenCalled();
    clearSpy.mockRestore();
  });
});
