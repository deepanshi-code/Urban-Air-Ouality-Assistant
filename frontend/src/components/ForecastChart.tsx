import React, { useId, useMemo, useState } from 'react';
import type { ForecastPoint } from '../types/air';
import { aqiCategory, aqiColor } from '../utils/aqi';
import { DataTableDetails } from './DataTableDetails';

interface ForecastChartProps {
  trajectory: ForecastPoint[];
  safeWindowLabel: string;
}

const WIDTH = 1000;
const HEIGHT = 260;
const PAD_L = 44;
const PAD_R = 16;
const PAD_T = 24;
const PAD_B = 34;
const INNER_W = WIDTH - PAD_L - PAD_R;
const INNER_H = HEIGHT - PAD_T - PAD_B;

/** Plain-language summary used as the chart's accessible description. */
export function summariseForecast(trajectory: ForecastPoint[], safeWindowLabel: string): string {
  if (!trajectory.length) return 'No forecast data available.';
  const peak = trajectory.reduce((a, b) => (b.aqi > a.aqi ? b : a));
  const low = trajectory.reduce((a, b) => (b.aqi < a.aqi ? b : a));
  return (
    `Predicted AQI over the next ${trajectory.length} hours ranges from ${low.aqi} ` +
    `(${aqiCategory(low.aqi)}) at ${low.time_label} to a peak of ${peak.aqi} ` +
    `(${aqiCategory(peak.aqi)}) at ${peak.time_label}. ` +
    `Safest ventilation window: ${safeWindowLabel}.`
  );
}

export const ForecastChart: React.FC<ForecastChartProps> = ({ trajectory, safeWindowLabel }) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const titleId = useId();
  const descId = useId();

  // Geometry only depends on the data; avoid recomputing it on every hover re-render.
  const chart = useMemo(() => {
    if (!trajectory.length) return null;
    const maxAqi = Math.max(180, ...trajectory.map((d) => d.aqi)) * 1.12;
    const stepX = INNER_W / Math.max(1, trajectory.length - 1);
    const points = trajectory.map((d, idx) => ({
      ...d,
      x: PAD_L + idx * stepX,
      y: PAD_T + INNER_H - (d.aqi / maxAqi) * INNER_H,
    }));
    const linePath = points
      .map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
      .join(' ');
    const base = (PAD_T + INNER_H).toFixed(1);
    const areaPath = `${linePath} L ${points[points.length - 1].x.toFixed(1)} ${base} L ${points[0].x.toFixed(1)} ${base} Z`;
    const safeIndices = points.flatMap((p, idx) => (p.is_ventilation_safe ? [idx] : []));
    return { maxAqi, stepX, points, linePath, areaPath, safeIndices };
  }, [trajectory]);

  const summary = useMemo(
    () => summariseForecast(trajectory, safeWindowLabel),
    [trajectory, safeWindowLabel],
  );

  if (!chart) return null;
  const { maxAqi, stepX, points, linePath, areaPath, safeIndices } = chart;
  const activePoint = hoveredIdx !== null ? points[hoveredIdx] : null;

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold text-ink tracking-tight">24-hour AQI forecast</h3>
          <p className="text-sm text-muted mt-0.5">
            Shaded band marks the safest window to briefly ventilate ({safeWindowLabel}).
          </p>
        </div>
        <div aria-hidden="true" className="flex items-center gap-4 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm bg-aqi-good/10 border border-dashed border-aqi-good/50" />
            Safe window
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-0.5 rounded-full bg-accent" />
            Predicted AQI
          </span>
        </div>
      </div>

      <div className="overflow-x-auto sm:overflow-visible">
      <div className="relative min-w-[600px] sm:min-w-0">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className="w-full h-auto overflow-visible"
          role="img"
          aria-labelledby={`${titleId} ${descId}`}
        >
          <title id={titleId}>24-hour predicted AQI forecast</title>
          <desc id={descId}>{summary}</desc>
          {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
            const y = PAD_T + INNER_H * (1 - frac);
            return (
              <g key={frac}>
                <line
                  x1={PAD_L}
                  y1={y}
                  x2={WIDTH - PAD_R}
                  y2={y}
                  className="stroke-line"
                  strokeWidth={1}
                  shapeRendering="crispEdges"
                />
                <text x={PAD_L - 8} y={y + 4} textAnchor="end" className="fill-muted text-[11px] num">
                  {Math.round(maxAqi * frac)}
                </text>
              </g>
            );
          })}

          {safeIndices.length > 0 && (
            <rect
              x={points[safeIndices[0]].x - stepX * 0.35}
              y={PAD_T}
              width={(safeIndices.length - 1) * stepX + stepX * 0.7}
              height={INNER_H}
              rx={6}
              className="fill-aqi-good/10 stroke-aqi-good/40"
              strokeWidth={1}
              strokeDasharray="4 3"
            />
          )}

          <path d={areaPath} className="fill-accent/10" />
          <path
            d={linePath}
            fill="none"
            className="stroke-accent"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          />

          {activePoint && (
            <line
              x1={activePoint.x}
              y1={PAD_T}
              x2={activePoint.x}
              y2={PAD_T + INNER_H}
              className="stroke-line-strong"
              strokeWidth={1}
            />
          )}

          {points.map((p, idx) => (
            <g
              key={p.time_label + idx}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="cursor-pointer"
            >
              <rect x={p.x - stepX / 2} y={PAD_T} width={stepX} height={INNER_H} fill="transparent" />
              <circle
                cx={p.x}
                cy={p.y}
                r={hoveredIdx === idx ? 4.5 : 3}
                fill={aqiColor(p.aqi)}
                className="stroke-surface"
                strokeWidth={1.5}
              />
              {idx % 3 === 0 && (
                <text x={p.x} y={HEIGHT - 10} textAnchor="middle" className="fill-muted text-[11px] num">
                  {p.time_label}
                </text>
              )}
            </g>
          ))}
        </svg>

        {activePoint && (
          <div
            aria-hidden="true"
            className="card shadow-pop pointer-events-none absolute z-10 px-3 py-2 text-xs whitespace-nowrap"
            style={{
              left: `${Math.min(88, Math.max(12, (activePoint.x / WIDTH) * 100))}%`,
              top: `calc(${(activePoint.y / HEIGHT) * 100}% - 10px)`,
              transform: 'translate(-50%, -100%)',
            }}
          >
            <div className="font-semibold text-ink num">{activePoint.time_label}</div>
            <div className="mt-1 flex items-center gap-1.5 text-ink-2">
              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: aqiColor(activePoint.aqi) }} />
              <span className="num">AQI {activePoint.aqi}</span>
              <span className="text-muted">· {aqiCategory(activePoint.aqi)}</span>
            </div>
            <div className="mt-0.5 text-muted num">
              PM2.5 {activePoint.pm25} µg/m³ · Wind {activePoint.wind_kmh} km/h
            </div>
          </div>
        )}
      </div>
      </div>

      <DataTableDetails
        caption="Hourly AQI forecast"
        columns={['Time', 'AQI', 'Category', 'PM2.5 (µg/m³)', 'Wind (km/h)', 'Safe to ventilate']}
        rows={trajectory.map((p) => [
          p.time_label,
          p.aqi,
          aqiCategory(p.aqi),
          p.pm25,
          p.wind_kmh,
          p.is_ventilation_safe ? 'Yes' : 'No',
        ])}
      />
    </div>
  );
};
