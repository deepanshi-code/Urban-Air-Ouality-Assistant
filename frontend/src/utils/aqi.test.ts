import { describe, expect, it } from 'vitest';
import { AQI_BANDS, aqiCategory, aqiColor, aqiLevel, aqiScalePosition } from './aqi';

describe('AQI helpers', () => {
  it.each([
    [0, 'Good', 'good'],
    [50, 'Good', 'good'],
    [51, 'Moderate', 'moderate'],
    [150, 'Unhealthy for Sensitive Groups', 'usg'],
    [151, 'Unhealthy', 'unhealthy'],
    [300, 'Very Unhealthy', 'very'],
    [301, 'Hazardous', 'hazard'],
  ])('classifies %i as %s', (aqi, category, level) => {
    expect(aqiCategory(aqi)).toBe(category);
    expect(aqiLevel(aqi)).toBe(level);
  });

  it('gives each band a distinct chart colour', () => {
    const colours = AQI_BANDS.map((b) => aqiColor(b.max));
    expect(new Set(colours).size).toBe(AQI_BANDS.length);
  });

  it('places the scale marker monotonically and clamps out-of-range values', () => {
    expect(aqiScalePosition(-10)).toBe(0);
    expect(aqiScalePosition(0)).toBe(0);
    expect(aqiScalePosition(50)).toBeCloseTo(100 / 6);
    expect(aqiScalePosition(500)).toBe(100);
    expect(aqiScalePosition(900)).toBe(100);
    const samples = [0, 25, 75, 125, 175, 250, 400, 500].map(aqiScalePosition);
    expect([...samples].sort((a, b) => a - b)).toEqual(samples);
  });
});
