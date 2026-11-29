import React, { useEffect, useId, useMemo, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Clock, Flame, Home, Shield, Trees, Wind } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { AirQualityData, HouseholdProfile, WhatIfChoices, WhatIfResult } from '../types/air';
import { api, describeError, isAbortError } from '../utils/api';
import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { SimulatorChart } from './SimulatorChart';
import { ErrorAlert } from './ErrorAlert';
import { Stat } from './ui';

interface WhatIfSimulatorProps {
  airData: AirQualityData;
  profile: HouseholdProfile;
}

interface Option {
  id: string;
  label: string;
}

const PURIFIER_OPTIONS: Option[] = [
  { id: 'none', label: 'None' },
  { id: 'diy_box', label: 'DIY MERV-13' },
  { id: 'hepa_13', label: 'HEPA 13' },
];
const WINDOW_OPTIONS: Option[] = [
  { id: 'always_open', label: 'Always open' },
  { id: 'sealed_peak', label: 'Sealed' },
  { id: 'smart_window', label: 'ML safe window' },
];
const COOKING_OPTIONS: Option[] = [
  { id: 'gas', label: 'Gas stove' },
  { id: 'electric_hood', label: 'Electric + hood' },
  { id: 'induction', label: 'Induction' },
];
const MASK_OPTIONS: Option[] = [
  { id: 'none', label: 'No mask' },
  { id: 'surgical', label: 'Surgical' },
  { id: 'n95', label: 'N95 / KN95' },
];
const COMMUTE_OPTIONS: Option[] = [
  { id: 'car', label: 'Solo car' },
  { id: 'metro', label: 'Metro/bus' },
  { id: 'bike_walk', label: 'Walk/bike' },
  { id: 'wfh', label: 'WFH' },
];

/** Debounce slider / toggle bursts before hitting the simulator endpoint. */
const SIMULATION_DEBOUNCE_MS = 250;

interface OptionGroupProps {
  label: string;
  icon: LucideIcon;
  options: Option[];
  value: string;
  onChange: (id: string) => void;
  compact?: boolean;
}

function OptionGroup({ label, icon: Icon, options, value, onChange, compact = false }: OptionGroupProps) {
  const labelId = useId();
  return (
    <div>
      <div id={labelId} className="flex items-center gap-1.5 mb-2 text-xs font-medium text-ink-2">
        <Icon className="w-3.5 h-3.5 text-muted" aria-hidden="true" /> {label}
      </div>
      <div
        role="group"
        aria-labelledby={labelId}
        className={`grid gap-1 p-1 rounded-lg bg-raised ${compact ? 'grid-cols-4' : 'grid-cols-3'}`}
      >
        {options.map((opt) => {
          const selected = value === opt.id;
          return (
            <button
              type="button"
              key={opt.id}
              aria-pressed={selected}
              onClick={() => onChange(opt.id)}
              className={`min-h-[2rem] px-1.5 py-1.5 rounded-md text-xs font-medium leading-tight transition-colors ${
                selected ? 'bg-surface shadow-card text-ink' : 'text-muted hover:text-ink'
              }`}
            >
              {opt.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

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

export const WhatIfSimulator: React.FC<WhatIfSimulatorProps> = ({ airData, profile }) => {
  const [cookingFuel, setCookingFuel] = useState<string>(profile.cooking_fuel);
  const [purifierMode, setPurifierMode] = useState<string>(profile.has_purifier ? 'hepa_13' : 'diy_box');
  const [windowHabit, setWindowHabit] = useState<string>('smart_window');
  const [maskType, setMaskType] = useState<string>('n95');
  const [commuteMode, setCommuteMode] = useState<string>('metro');
  const [outdoorHours, setOutdoorHours] = useState<number>(2);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sliderId = useId();

  const choices = useMemo<WhatIfChoices>(
    () => ({
      cooking_fuel: cookingFuel,
      purifier_mode: purifierMode,
      window_habit: windowHabit,
      mask_type: maskType,
      commute_mode: commuteMode,
      home_type: profile.home_type,
      outdoor_hours: outdoorHours,
    }),
    [cookingFuel, purifierMode, windowHabit, maskType, commuteMode, profile.home_type, outdoorHours],
  );
  const debouncedChoices = useDebouncedValue(choices, SIMULATION_DEBOUNCE_MS);
  const { name, lat, lon, country } = airData.location;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .runWhatIf({ city: name, lat, lon, country }, debouncedChoices, controller.signal)
      .then(setResult)
      .catch((err: unknown) => {
        if (!isAbortError(err)) setError(describeError(err, 'Could not run the simulation.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [name, lat, lon, country, debouncedChoices]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <section className="card lg:col-span-5 p-5 sm:p-6" aria-labelledby="whatif-title">
        <h3 id="whatif-title" className="text-[15px] font-semibold text-ink tracking-tight">
          What-if simulator
        </h3>
        <p className="text-sm text-muted mt-0.5">
          Change household habits to see the modelled effect on indoor PM2.5 and your daily lung dose.
        </p>

        <div className="mt-5 space-y-5">
          <OptionGroup label="Indoor filtration" icon={Wind} options={PURIFIER_OPTIONS} value={purifierMode} onChange={setPurifierMode} />
          <OptionGroup label="Windows and ventilation" icon={Home} options={WINDOW_OPTIONS} value={windowHabit} onChange={setWindowHabit} />
          <OptionGroup label="Cooking method" icon={Flame} options={COOKING_OPTIONS} value={cookingFuel} onChange={setCookingFuel} />
          <OptionGroup label="Outdoor masking" icon={Shield} options={MASK_OPTIONS} value={maskType} onChange={setMaskType} />
          <OptionGroup label="Daily commute" icon={Trees} options={COMMUTE_OPTIONS} value={commuteMode} onChange={setCommuteMode} compact />

          <div className="pt-5 border-t border-line">
            <div className="flex items-baseline justify-between gap-2 mb-2">
              <label htmlFor={sliderId} className="flex items-center gap-1.5 text-xs font-medium text-ink-2">
                <Clock className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
                Hours outdoors per day
              </label>
              <span aria-hidden="true" className="num text-sm font-semibold text-ink">
                {outdoorHours} h
              </span>
            </div>
            <input
              id={sliderId}
              type="range"
              min={0.5}
              max={8}
              step={0.5}
              value={outdoorHours}
              aria-valuetext={`${outdoorHours} hours per day`}
              onChange={(e) => setOutdoorHours(Number(e.target.value))}
              className="w-full accent-[rgb(var(--accent))] cursor-pointer"
            />
            <div aria-hidden="true" className="mt-1 flex justify-between text-[11px] text-muted num">
              <span>0.5 h</span>
              <span>8 h</span>
            </div>
          </div>
        </div>
      </section>

      <div className="lg:col-span-7 space-y-6" aria-busy={loading}>
        {error && <ErrorAlert message={error} />}
        <p role="status" className="sr-only">
          {loading ? 'Recalculating simulation…' : result ? `Lung dose reduced by ${result.lung_dose_reduction_pct}%` : ''}
        </p>
        {result && (
          <div className={`space-y-6 transition-opacity ${loading ? 'opacity-70' : ''}`}>
            <div className="card relative p-5 sm:p-6">
              {loading && (
                <span aria-hidden="true" className="absolute top-3 right-4 text-xs text-muted">
                  Recalculating…
                </span>
              )}
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5">
                <Stat
                  label="Lung dose reduction"
                  value={
                    <span className={result.lung_dose_reduction_pct > 0 ? 'text-aqi-good' : undefined}>
                      −{result.lung_dose_reduction_pct}%
                    </span>
                  }
                  hint={`${result.baseline_daily_dose_ug} → ${result.scenario_daily_dose_ug} µg/day`}
                />
                <Stat
                  label="Indoor PM2.5 (avg)"
                  value={result.scenario_avg_indoor_pm25}
                  unit="µg/m³"
                  hint={
                    <DirectionHint scenario={result.scenario_avg_indoor_pm25} baseline={result.baseline_avg_indoor_pm25}>
                      vs {result.baseline_avg_indoor_pm25} baseline
                    </DirectionHint>
                  }
                />
                <Stat
                  label="Cigarette equivalent"
                  value={result.scenario_cigarette_equiv}
                  unit="/day"
                  hint={
                    <DirectionHint scenario={result.scenario_cigarette_equiv} baseline={result.baseline_cigarette_equiv}>
                      from {result.baseline_cigarette_equiv}/day
                    </DirectionHint>
                  }
                />
                <Stat
                  label="CO₂e avoided"
                  value={
                    <span className={result.weekly_co2_saved_kg > 0 ? 'text-aqi-good' : undefined}>
                      {result.weekly_co2_saved_kg}
                    </span>
                  }
                  unit="kg/wk"
                  hint={`≈ ${result.annual_trees_equivalent} trees/yr`}
                />
              </dl>
            </div>

            <div className="card p-5 sm:p-6">
              <SimulatorChart points={result.hourly_comparison} />
            </div>

            <section className="card p-5 sm:p-6" aria-labelledby="whatif-breakdown">
              <h4 id="whatif-breakdown" className="text-[15px] font-semibold text-ink tracking-tight">
                Impact of each choice
              </h4>
              {result.choice_explanations.length === 0 ? (
                <p className="mt-2 text-sm text-muted">
                  Pick at least one mitigation option to see its quantified impact.
                </p>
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
};
