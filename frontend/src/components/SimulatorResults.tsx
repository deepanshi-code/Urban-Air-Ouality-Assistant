import React from 'react';
import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import type { WhatIfResult } from '../types/air';
import { formatNumber } from '../utils/format';
import { ErrorAlert } from './ErrorAlert';
import { SimulatorChart } from './SimulatorChart';
import { Skeleton, Stat } from './ui';

interface DirectionHintProps {
  scenario: number;
  baseline: number;
  children: React.ReactNode;
}

/** Hint text coloured by direction: lower than baseline is better for every metric shown here. */
function DirectionHint({ scenario, baseline, children }: DirectionHintProps) {
  if (scenario === baseline) return <>{children}</>;
  const better = scenario < baseline;
  const Arrow = better ? ArrowDownRight : ArrowUpRight;
  return (
    <span className={`inline-flex items-center gap-0.5 ${better ? 'text-aqi-good' : 'text-aqi-unhealthy'}`}>
      <Arrow className="w-3 h-3 shrink-0" aria-hidden="true" />
      {children}
    </span>
  );
}

function ResultStats({ result }: { result: WhatIfResult }) {
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5">
      <Stat
        label="Lung dose reduction"
        value={
          <span className={result.lung_dose_reduction_pct > 0 ? 'text-aqi-good' : undefined}>
            −{formatNumber(result.lung_dose_reduction_pct)}%
          </span>
        }
        hint={`${formatNumber(result.baseline_daily_dose_ug)} → ${formatNumber(result.scenario_daily_dose_ug)} µg/day`}
      />
      <Stat
        label="Indoor PM2.5 (avg)"
        value={result.scenario_avg_indoor_pm25}
        unit="µg/m³"
        hint={
          <DirectionHint scenario={result.scenario_avg_indoor_pm25} baseline={result.baseline_avg_indoor_pm25}>
            vs {formatNumber(result.baseline_avg_indoor_pm25)} baseline
          </DirectionHint>
        }
      />
      <Stat
        label="Cigarette equivalent"
        value={result.scenario_cigarette_equiv}
        unit="/day"
        hint={
          <DirectionHint scenario={result.scenario_cigarette_equiv} baseline={result.baseline_cigarette_equiv}>
            from {formatNumber(result.baseline_cigarette_equiv)}/day
          </DirectionHint>
        }
      />
      <Stat
        label="CO₂e avoided"
        value={
          <span className={result.weekly_co2_saved_kg > 0 ? 'text-aqi-good' : undefined}>
            {formatNumber(result.weekly_co2_saved_kg)}
          </span>
        }
        unit="kg/wk"
        hint={`≈ ${formatNumber(result.annual_trees_equivalent)} trees/yr`}
      />
    </dl>
  );
}

interface SimulatorResultsProps {
  result: WhatIfResult | null;
  loading: boolean;
  error: string | null;
}

/** Right-hand column of the what-if simulator: headline metrics, the 24 h chart and per-choice impact. */
export function SimulatorResults({ result, loading, error }: SimulatorResultsProps) {
  return (
    <div className="lg:col-span-7" aria-busy={loading}>
      {/* Kept outside the spaced stack so the visually hidden status adds no top margin to the first card. */}
      <p role="status" className="sr-only">
        {loading ? 'Recalculating simulation…' : result ? `Lung dose reduced by ${result.lung_dose_reduction_pct}%` : ''}
      </p>
      <div className="space-y-6">
        {error && <ErrorAlert message={error} />}
        {!result && loading && (
          <div aria-hidden="true" className="space-y-6">
            <Skeleton className="h-28" />
            <Skeleton className="h-72" />
          </div>
        )}
        {result && (
          <div className={`space-y-6 transition-opacity ${loading ? 'opacity-70' : ''}`}>
            <div className="card relative p-5 sm:p-6">
              {loading && (
                <span aria-hidden="true" className="absolute top-3 right-4 text-xs text-muted">
                  Recalculating…
                </span>
              )}
              <ResultStats result={result} />
            </div>

            <div className="card p-5 sm:p-6">
              <SimulatorChart points={result.hourly_comparison} />
            </div>

            <section className="card p-5 sm:p-6" aria-labelledby="whatif-breakdown">
              <h4 id="whatif-breakdown" className="text-[15px] font-semibold text-ink tracking-tight">
                Impact of each choice
              </h4>
              {result.choice_explanations.length === 0 ? (
                <p className="mt-2 text-sm text-muted">Pick at least one mitigation option to see its quantified impact.</p>
              ) : (
                <ul className="mt-2 divide-y divide-line">
                  {result.choice_explanations.map((item) => (
                    <li key={item.choice} className="py-3 last:pb-0">
                      <p className="text-sm font-medium text-ink">{item.choice}</p>
                      <p className="mt-0.5 text-sm text-ink-2 leading-relaxed">{item.impact}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
