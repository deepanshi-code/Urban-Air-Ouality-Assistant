import React, { useId, useMemo } from 'react';
import type { WhatIfResult } from '../types/air';
import { DataTableDetails } from './DataTableDetails';

type HourlyPoint = WhatIfResult['hourly_comparison'][number];

interface SimulatorChartProps {
  points: HourlyPoint[];
}

const WIDTH = 720;
const HEIGHT = 225;
const PAD_L = 44;
const PAD_R = 16;
const PAD_T = 20;
const PAD_B = 34;
const INNER_W = WIDTH - PAD_L - PAD_R;
const INNER_H = HEIGHT - PAD_T - PAD_B;

const avg = (values: number[]) =>
  values.length ? Math.round((values.reduce((a, b) => a + b, 0) / values.length) * 10) / 10 : 0;

export function summariseSimulation(points: HourlyPoint[]): string {
  if (!points.length) return 'No simulation data available.';
  const peak = points.reduce((a, b) => (b.outdoor_pm25 > a.outdoor_pm25 ? b : a));
  return (
    `Outdoor PM2.5 peaks at ${peak.outdoor_pm25} µg/m³ at ${peak.time_label}. ` +
    `Average indoor PM2.5 is ${avg(points.map((p) => p.baseline_indoor_pm25))} µg/m³ at baseline ` +
    `and ${avg(points.map((p) => p.optimized_indoor_pm25))} µg/m³ with your choices.`
  );
}

interface LegendItemProps {
  label: string;
  /** Stroke token class, matching the series it describes. */
  className: string;
  dashed?: boolean;
  bold?: boolean;
}

function LegendItem({ label, className, dashed = false, bold = false }: LegendItemProps) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="16" height="6" viewBox="0 0 16 6" className="overflow-visible">
        <line
          x1="0"
          y1="3"
          x2="16"
          y2="3"
          className={className}
          strokeWidth={bold ? 2.5 : 1.75}
          strokeDasharray={dashed ? '4 3' : undefined}
          strokeLinecap="round"
        />
      </svg>
      {label}
    </span>
  );
}

export const SimulatorChart: React.FC<SimulatorChartProps> = ({ points }) => {
  const titleId = useId();
  const descId = useId();

  const paths = useMemo(() => {
    if (!points.length) return null;
    const maxVal =
      Math.max(
        40,
        ...points.map((p) => Math.max(p.outdoor_pm25, p.baseline_indoor_pm25, p.optimized_indoor_pm25)),
      ) * 1.1;
    const stepX = INNER_W / Math.max(1, points.length - 1);
    const toPath = (selector: (p: HourlyPoint) => number) =>
      points
        .map((pt, i) => {
          const x = PAD_L + i * stepX;
          const y = PAD_T + INNER_H - (selector(pt) / maxVal) * INNER_H;
          return `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
        })
        .join(' ');
    return {
      maxVal,
      stepX,
      outdoor: toPath((p) => p.outdoor_pm25),
      baseline: toPath((p) => p.baseline_indoor_pm25),
      optimized: toPath((p) => p.optimized_indoor_pm25),
    };
  }, [points]);

  if (!paths) return null;

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="min-w-0">
          <h4 className="text-[15px] font-semibold text-ink tracking-tight">24-hour indoor PM2.5 simulation</h4>
          <p className="text-sm text-muted mt-0.5">Mass-balance model, µg/m³</p>
        </div>
        <div aria-hidden="true" className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
          <LegendItem className="stroke-muted" dashed label="Outdoor" />
          <LegendItem className="stroke-ink-2/50" label="Indoor baseline" />
          <LegendItem className="stroke-accent" bold label="With your choices" />
        </div>
      </div>

      <div className="overflow-x-auto sm:overflow-visible">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="w-full min-w-[560px] sm:min-w-0 h-auto overflow-visible"
        role="img"
        aria-labelledby={`${titleId} ${descId}`}
      >
        <title id={titleId}>Indoor versus outdoor PM2.5 simulation</title>
        <desc id={descId}>{summariseSimulation(points)}</desc>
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
                {Math.round(paths.maxVal * frac)}
              </text>
            </g>
          );
        })}

        <path d={paths.outdoor} fill="none" className="stroke-muted" strokeWidth={1.5} strokeDasharray="5 4" />
        <path
          d={paths.baseline}
          fill="none"
          className="stroke-ink-2/50"
          strokeWidth={1.75}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d={paths.optimized}
          fill="none"
          className="stroke-accent"
          strokeWidth={2.5}
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {points.map(
          (pt, idx) =>
            idx % 3 === 0 && (
              <text
                key={pt.time_label + idx}
                x={PAD_L + idx * paths.stepX}
                y={HEIGHT - 10}
                textAnchor="middle"
                className="fill-muted text-[11px] num"
              >
                {pt.time_label}
              </text>
            ),
        )}
      </svg>
      </div>

      <DataTableDetails
        caption="Hourly indoor and outdoor PM2.5 simulation"
        columns={['Time', 'Outdoor PM2.5', 'Baseline indoor', 'With your choices', 'Safe to ventilate']}
        rows={points.map((p) => [
          p.time_label,
          p.outdoor_pm25,
          p.baseline_indoor_pm25,
          p.optimized_indoor_pm25,
          p.is_ventilation_safe ? 'Yes' : 'No',
        ])}
      />
    </div>
  );
};
