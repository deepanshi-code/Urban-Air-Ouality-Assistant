import React from 'react';
import { ArrowRight, Bot, Check, Clock, Droplets, MessageSquareWarning, ShieldAlert, Wind } from 'lucide-react';
import type {
  AirQualityData,
  HouseholdProfile,
  RecommendationItem,
  RecommendationsResponse,
  TrackerState,
} from '../types/air';
import { AQI_SOFT, AQI_TEXT, aqiLevel } from '../utils/aqi';
import { ForecastChart } from './ForecastChart';
import { AqiScale, Card, Stat } from './ui';

interface OverviewPanelProps {
  airData: AirQualityData;
  recs: RecommendationsResponse | null;
  tracker: TrackerState;
  profile: HouseholdProfile;
  onToggleAction: (item: RecommendationItem) => void;
  onOpenRoutines: () => void;
  onOpenAssistant: () => void;
}

interface TimingItemProps {
  icon: React.ReactNode;
  label: string;
  value: string;
  detail: string;
  emphasis?: boolean;
}

function TimingItem({ icon, label, value, detail, emphasis = false }: TimingItemProps) {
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
    </div>
  );
}

export const OverviewPanel: React.FC<OverviewPanelProps> = ({
  airData,
  recs,
  tracker,
  profile,
  onToggleAction,
  onOpenRoutines,
  onOpenAssistant,
}) => {
  const { current, location, weather, ml_forecast: forecast } = airData;
  const win = forecast.safe_ventilation_window;
  const safeWindow = `${win.start_label}–${win.end_label}`;
  const completed = new Set(tracker.today_completed_ids);
  const level = aqiLevel(current.us_aqi);
  const topActions = recs?.recommendations.slice(0, 4) ?? [];
  const doneCount = topActions.filter((a) => completed.has(a.id)).length;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Current conditions */}
        <section aria-labelledby="aq-status-heading" className="card lg:col-span-7 p-5 sm:p-6 flex flex-col gap-6">
          <div>
            <h2 id="aq-status-heading" className="eyebrow">
              Air quality right now
            </h2>
            <div className="mt-3 flex flex-wrap items-end gap-x-5 gap-y-2">
              <p className={`num text-6xl font-semibold leading-none tracking-tight ${AQI_TEXT[level]}`}>
                {current.us_aqi}
                <span className="sr-only"> US AQI</span>
              </p>
              <div className="pb-1">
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
            <Stat
              label="Temperature"
              value={`${weather.temperature_c}°`}
              unit="C"
              hint={`${weather.humidity_pct}% humidity`}
            />
          </dl>

          <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 rounded-lg bg-raised/60 border border-line p-4">
            <TimingItem
              emphasis
              icon={<Droplets className="w-4 h-4" />}
              label="Best time to ventilate"
              value={safeWindow}
              detail={`Forecast AQI ~${win.avg_aqi}`}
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

        {/* Today's actions */}
        <section aria-labelledby="suggestions-heading" className="card lg:col-span-5 p-5 sm:p-6 flex flex-col">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 id="suggestions-heading" className="text-[15px] font-semibold text-ink tracking-tight">
                Today’s suggestions
              </h3>
              <p className="text-sm text-muted mt-0.5">Tailored for {profile.household_name}</p>
            </div>
            <button type="button" onClick={onOpenRoutines} className="btn-ghost h-8 px-2.5 -mr-2 text-accent hover:text-accent">
              View all<span className="sr-only"> recommendations</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>

          <p className={`mt-4 rounded-lg px-3 py-2 text-xs font-medium flex items-center gap-2 ${AQI_SOFT[level]}`}>
            <MessageSquareWarning className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            Mask advice: {current.mask_advice}
          </p>

          <ul className="mt-3 divide-y divide-line">
            {topActions.map((item) => {
              const done = completed.has(item.id);
              return (
                <li key={item.id} className="py-3 first:pt-2">
                  <button
                    type="button"
                    aria-pressed={done}
                    onClick={() => onToggleAction(item)}
                    className="w-full flex items-start gap-3 text-left rounded-lg group"
                  >
                    <span
                      aria-hidden="true"
                      className={`mt-0.5 w-5 h-5 shrink-0 rounded-md border flex items-center justify-center transition-colors ${
                        done ? 'bg-accent border-accent text-accent-ink' : 'border-line-strong group-hover:border-accent'
                      }`}
                    >
                      {done && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm font-medium ${done ? 'text-muted line-through' : 'text-ink'}`}>
                        {item.short_label}
                      </span>
                      <span className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted num">
                        <span>{item.category}</span>
                        <span>−{item.lung_dose_drop_pct}% inhaled dose</span>
                        <span>−{item.co2_saved_kg_week} kg CO₂e/wk</span>
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          <div className="mt-auto pt-4 border-t border-line space-y-3">
            <div>
              <div className="flex justify-between text-xs text-muted mb-1.5">
                <span>Completed today</span>
                <span className="num font-medium text-ink">
                  {doneCount} of {topActions.length}
                </span>
              </div>
              <div
                role="progressbar"
                aria-label="Suggestions completed today"
                aria-valuemin={0}
                aria-valuemax={topActions.length}
                aria-valuenow={doneCount}
                className="h-1.5 rounded-full bg-raised overflow-hidden"
              >
                <div
                  className="h-full rounded-full bg-accent transition-all"
                  style={{ width: `${topActions.length ? (doneCount / topActions.length) * 100 : 0}%` }}
                />
              </div>
            </div>
            <button type="button" onClick={onOpenAssistant} className="btn-primary w-full">
              <Bot className="w-4 h-4" aria-hidden="true" /> Ask the assistant
            </button>
          </div>
        </section>
      </div>

      <Card padded>
        <ForecastChart trajectory={forecast.trajectory} safeWindowLabel={safeWindow} />
      </Card>

      <Card
        title="Pollutants vs. WHO guidelines"
        titleId="pollutants-heading"
        description={`Dominant driver: ${current.dominant_pollutant}. Bars show concentration relative to the WHO 2021 guideline (marker).`}
      >
        <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-8 gap-y-5">
          {airData.pollutants.map((pol) => {
            const over = pol.who_multiple > 1;
            // Scale: guideline sits at 25% of the bar, so up to 4× the limit is visible.
            const pct = Math.min(100, (pol.value / (pol.who_limit * 4)) * 100);
            return (
              <li key={pol.key} className="min-w-0">
                <div className="flex items-baseline justify-between gap-2">
                  <h4 className="text-sm font-medium text-ink">{pol.name}</h4>
                  <span className={`badge ${over ? 'bg-aqi-unhealthy/10 text-aqi-unhealthy' : 'bg-aqi-good/10 text-aqi-good'}`}>
                    {pol.who_multiple}× · {over ? 'Above' : 'Within'} limit
                  </span>
                </div>
                <p className="mt-1 num">
                  <span className="text-2xl font-semibold tracking-tight text-ink">{pol.value}</span>{' '}
                  <span className="text-xs text-muted">
                    {pol.unit} · limit {pol.who_limit}
                  </span>
                </p>
                <div aria-hidden="true" className="relative mt-2 h-1.5 rounded-full bg-raised">
                  <div
                    className={`h-full rounded-full ${over ? 'bg-aqi-unhealthy' : 'bg-aqi-good'}`}
                    style={{ width: `${Math.max(3, pct)}%` }}
                  />
                  <div className="absolute top-[-3px] bottom-[-3px] left-1/4 w-px bg-ink/50" />
                </div>
                <p className="mt-2 text-xs text-muted leading-relaxed">{pol.role}</p>
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
};
