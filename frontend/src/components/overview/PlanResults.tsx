import { AlertTriangle, Clock } from 'lucide-react';
import type { DayPlan } from '../../types/air';
import { AQI_SOFT, aqiLevel } from '../../utils/aqi';
import { PLAN_ACTIVITY_BY_ID } from './planActivities';

const STATUS_STYLE: Record<DayPlan['assumptions'][number]['status'], string> = {
  Sourced: 'bg-aqi-good/10 text-aqi-good',
  Modelled: 'bg-accent/10 text-accent',
  Assumption: 'bg-raised text-ink-2',
};

/** Scheduled activities (chronological), the total saving, and how the figures were derived. */
export function PlanResults({ plan }: { plan: DayPlan }) {
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink">
        <span className="font-semibold num">{plan.total_dose_saved_pct}% less smoke</span> breathed across these activities
        than at their worst times{' '}
        <span className="text-muted num">
          ({plan.total_dose_ug} vs {plan.total_worst_dose_ug} µg PM2.5, modelled)
        </span>
        .
      </p>

      <ol className="grid grid-cols-1 md:grid-cols-2 gap-3" aria-label="Recommended schedule">
        {plan.activities.map((item) => {
          const Icon = PLAN_ACTIVITY_BY_ID[item.id].icon;
          return (
            <li key={item.id} className="rounded-lg border border-line bg-raised/60 p-3.5 min-w-0">
              <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink">
                  <Icon className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
                  {item.label}
                </h3>
                <span className={`badge ${AQI_SOFT[aqiLevel(item.forecast_aqi)]}`}>
                  AQI <span className="num">{item.forecast_aqi}</span> · {item.aqi_category}
                </span>
              </div>
              <p className="mt-1 inline-flex items-center gap-1 text-sm text-ink num">
                <Clock className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
                <span className="sr-only">Recommended time: </span>
                {item.start}–{item.end} {item.day}
              </p>
              <p className="mt-1 text-xs font-medium text-accent">
                {item.dose_saved_pct > 0
                  ? `${item.dose_saved_pct}% less smoke than at ${item.worst_time}`
                  : 'Air is about the same all window — any time works'}
              </p>
              <p className="mt-1 text-xs text-ink-2 leading-relaxed">{item.tip}</p>
              {item.overlaps && (
                <p className="mt-1.5 inline-flex items-start gap-1 text-xs text-aqi-usg">
                  <AlertTriangle className="w-3.5 h-3.5 mt-px shrink-0" aria-hidden="true" />
                  Overlaps another activity — no free cleaner hour in its window.
                </p>
              )}
            </li>
          );
        })}
      </ol>

      <details className="text-xs">
        <summary className="cursor-pointer font-medium text-accent hover:underline w-fit rounded">How this is calculated</summary>
        <ul className="mt-2 space-y-1.5">
          {plan.assumptions.map((a) => (
            <li key={a.label} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-ink-2">
              <span className={`badge ${STATUS_STYLE[a.status]}`}>{a.status}</span>
              <span className="font-medium text-ink">{a.label}:</span>
              <span>{a.value}</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-muted">Planning aid based on the forecast, not medical advice.</p>
      </details>
    </div>
  );
}
