import React from 'react';
import { Clock, Droplets, ShieldAlert, Wind } from 'lucide-react';
import type { AirQualityData } from '../../types/air';
import { AQI_TEXT, aqiLevel } from '../../utils/aqi';
import { AqiScale, Stat } from '../ui';
import { AddToCalendarButton } from './AddToCalendarButton';

interface TimingItemProps {
  icon: React.ReactNode;
  label: string;
  value: string;
  detail: string;
  emphasis?: boolean;
  action?: React.ReactNode;
}

function TimingItem({ icon, label, value, detail, emphasis = false, action }: TimingItemProps) {
  return (
    // dt/dd must be direct children of the <div> group inside <dl>, so the icon lives inside <dt>.
    <div className="relative pl-11 min-w-0">
      <dt className="text-xs text-muted">
        <span
          aria-hidden="true"
          className={`absolute left-0 top-0.5 w-8 h-8 rounded-lg flex items-center justify-center ${
            emphasis ? 'bg-accent/10 text-accent' : 'bg-surface border border-line text-muted'
          }`}
        >
          {icon}
        </span>
        {label}
      </dt>
      <dd className="num text-sm font-semibold text-ink">{value}</dd>
      <dd className="text-xs text-muted">{detail}</dd>
      {action && <dd>{action}</dd>}
    </div>
  );
}

/** Headline AQI, scale, key metrics and today's timing for the selected city. */
export function CurrentConditions({ airData }: { airData: AirQualityData }) {
  const { current, location, weather, ml_forecast: forecast } = airData;
  const win = forecast.safe_ventilation_window;
  const level = aqiLevel(current.us_aqi);

  return (
    <section aria-labelledby="aq-status-heading" className="card lg:col-span-7 p-5 sm:p-6 flex flex-col gap-6 min-w-0">
      <div>
        <h2 id="aq-status-heading" className="eyebrow">
          Air quality right now
        </h2>
        <div className="mt-3 flex flex-wrap items-end gap-x-5 gap-y-2">
          <p className={`num text-5xl sm:text-6xl font-semibold leading-none tracking-tight ${AQI_TEXT[level]}`}>
            {current.us_aqi}
            <span className="sr-only"> US AQI</span>
          </p>
          <div className="pb-1 min-w-0">
            <p className="text-xl font-semibold text-ink tracking-tight">{current.category}</p>
            <p className="text-xs text-muted">US AQI · dominant pollutant {current.dominant_pollutant}</p>
          </div>
        </div>
        <p className="mt-4 text-sm text-ink-2 max-w-xl leading-relaxed">{current.summary}</p>
      </div>

      <AqiScale aqi={current.us_aqi} />

      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5 pt-5 border-t border-line">
        <Stat label="PM2.5" value={current.pm25} unit="µg/m³" hint={`${current.who_pm25_multiple}× WHO guideline`} />
        <Stat label="Cigarette equivalent" value={current.cigarette_equivalent_per_day} unit="/day" hint="From 24h PM2.5 exposure" />
        <Stat label="Wind" value={weather.wind_speed_kmh} unit="km/h" hint="Low wind traps smog" />
        <Stat label="Temperature" value={`${weather.temperature_c}°`} unit="C" hint={`${weather.humidity_pct}% humidity`} />
      </dl>

      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 rounded-lg bg-raised/60 border border-line p-4">
        <TimingItem
          emphasis
          icon={<Droplets className="w-4 h-4" />}
          label="Best time to ventilate"
          value={`${win.start_label}–${win.end_label}`}
          detail={`Forecast AQI ~${win.avg_aqi}`}
          action={<AddToCalendarButton city={location.name} window={win} />}
        />
        <TimingItem
          icon={<Clock className="w-4 h-4" />}
          label="Peak smog"
          value={forecast.peak_smog.time_label}
          detail={`Forecast AQI ${forecast.peak_smog.aqi}`}
        />
        <TimingItem
          icon={<ShieldAlert className="w-4 h-4" />}
          label="Inversion risk"
          value={forecast.inversion_level}
          detail={`${forecast.inversion_risk_score}/100 trapping score`}
        />
      </dl>

      <p className="text-xs text-muted flex gap-2">
        <Wind className="w-3.5 h-3.5 shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          <span className="font-medium text-ink-2">Local context:</span> {location.winter_context}
        </span>
      </p>
    </section>
  );
}
