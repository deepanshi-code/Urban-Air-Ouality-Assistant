/** US EPA AQI category text, so severity is never conveyed by colour alone. */
export function aqiCategory(aqi: number): string {
  if (aqi <= 50) return 'Good';
  if (aqi <= 100) return 'Moderate';
  if (aqi <= 150) return 'Unhealthy for Sensitive Groups';
  if (aqi <= 200) return 'Unhealthy';
  if (aqi <= 300) return 'Very Unhealthy';
  return 'Hazardous';
}

export type AqiLevel = 'good' | 'moderate' | 'usg' | 'unhealthy' | 'very' | 'hazard';

export function aqiLevel(aqi: number): AqiLevel {
  if (aqi <= 50) return 'good';
  if (aqi <= 100) return 'moderate';
  if (aqi <= 150) return 'usg';
  if (aqi <= 200) return 'unhealthy';
  if (aqi <= 300) return 'very';
  return 'hazard';
}

/** EPA scale bands, in order, for scale bars and legends. */
export const AQI_BANDS: ReadonlyArray<{ level: AqiLevel; min: number; max: number; label: string }> = [
  { level: 'good', min: 0, max: 50, label: 'Good' },
  { level: 'moderate', min: 51, max: 100, label: 'Moderate' },
  { level: 'usg', min: 101, max: 150, label: 'Sensitive' },
  { level: 'unhealthy', min: 151, max: 200, label: 'Unhealthy' },
  { level: 'very', min: 201, max: 300, label: 'Very unhealthy' },
  { level: 'hazard', min: 301, max: 500, label: 'Hazardous' },
];

/** Full literal class names (Tailwind JIT needs them verbatim). Colours come from theme tokens. */
export const AQI_TEXT: Record<AqiLevel, string> = {
  good: 'text-aqi-good',
  moderate: 'text-aqi-moderate',
  usg: 'text-aqi-usg',
  unhealthy: 'text-aqi-unhealthy',
  very: 'text-aqi-very',
  hazard: 'text-aqi-hazard',
};

export const AQI_BG: Record<AqiLevel, string> = {
  good: 'bg-aqi-good',
  moderate: 'bg-aqi-moderate',
  usg: 'bg-aqi-usg',
  unhealthy: 'bg-aqi-unhealthy',
  very: 'bg-aqi-very',
  hazard: 'bg-aqi-hazard',
};

export const AQI_SOFT: Record<AqiLevel, string> = {
  good: 'bg-aqi-good/10 text-aqi-good',
  moderate: 'bg-aqi-moderate/10 text-aqi-moderate',
  usg: 'bg-aqi-usg/10 text-aqi-usg',
  unhealthy: 'bg-aqi-unhealthy/10 text-aqi-unhealthy',
  very: 'bg-aqi-very/10 text-aqi-very',
  hazard: 'bg-aqi-hazard/10 text-aqi-hazard',
};

/** Hex values for SVG charts (theme-independent mid-tones readable on light and dark). */
export function aqiColor(aqi: number): string {
  if (aqi <= 50) return '#22C55E';
  if (aqi <= 100) return '#EAB308';
  if (aqi <= 150) return '#F97316';
  if (aqi <= 200) return '#EF4444';
  if (aqi <= 300) return '#A855F7';
  return '#E11D48';
}

/**
 * Marker position (0–100%) on a scale where each EPA band gets equal width,
 * the convention used by most AQI displays.
 */
export function aqiScalePosition(aqi: number): number {
  const clamped = Math.max(0, Math.min(500, aqi));
  const idx = AQI_BANDS.findIndex((b) => clamped <= b.max);
  const band = AQI_BANDS[idx === -1 ? AQI_BANDS.length - 1 : idx];
  const bandStart = idx === 0 ? 0 : band.min - 1;
  const within = (clamped - bandStart) / (band.max - bandStart);
  const width = 100 / AQI_BANDS.length;
  return Math.min(100, (Math.max(0, idx) + within) * width);
}
