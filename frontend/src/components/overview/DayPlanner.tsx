import { useId, useMemo, useState } from 'react';
import { CalendarClock } from 'lucide-react';
import type { AirQualityData, HouseholdProfile, PlanActivityId } from '../../types/air';
import { usePlan } from '../../hooks/usePlan';
import { ErrorAlert } from '../ErrorAlert';
import { Skeleton } from '../ui';
import { PlanResults } from './PlanResults';
import { PlanTimeline } from './PlanTimeline';
import {
  DEFAULT_SELECTION,
  PLAN_ACTIVITIES,
  TIME_PRESETS,
  toPlanRequest,
  type PlanSelection,
  type TimePreset,
} from './planActivities';

interface DayPlannerProps {
  location: AirQualityData['location'];
  profile: HouseholdProfile;
}

function PlannerSkeleton() {
  return (
    <div aria-hidden="true" className="space-y-3">
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-4 w-2/3" />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </div>
    </div>
  );
}

/**
 * "Plan your day": the household picks activities (and optionally a preferred time); the server
 * schedules each into the cleanest forecast hour of its window and reports the smoke it saves.
 */
export function DayPlanner({ location, profile }: DayPlannerProps) {
  const headingId = useId();
  const [selection, setSelection] = useState<PlanSelection>(DEFAULT_SELECTION);
  const activities = useMemo(() => toPlanRequest(selection), [selection]);
  const { data, loading, error, retry } = usePlan(location, profile, activities);
  const enabled = PLAN_ACTIVITIES.filter((a) => selection[a.id].enabled);

  const toggle = (id: PlanActivityId) =>
    setSelection((prev) => ({ ...prev, [id]: { ...prev[id], enabled: !prev[id].enabled } }));
  const setTime = (id: PlanActivityId, time: TimePreset) =>
    setSelection((prev) => ({ ...prev, [id]: { ...prev[id], time } }));

  return (
    <section aria-labelledby={headingId} aria-busy={loading} className="card p-5 sm:p-6 min-w-0">
      <div className="flex items-center gap-3 mb-4">
        <span aria-hidden="true" className="w-8 h-8 rounded-lg bg-accent/10 text-accent flex items-center justify-center shrink-0">
          <CalendarClock className="w-4 h-4" />
        </span>
        <div className="min-w-0">
          <h2 id={headingId} className="text-[15px] font-semibold text-ink tracking-tight">
            Plan your day
          </h2>
          <p className="text-sm text-muted">Fit your activities into the cleanest hours of the next 24 hours.</p>
        </div>
      </div>

      <div role="group" aria-label="Activities to plan" className="flex flex-wrap gap-2">
        {PLAN_ACTIVITIES.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" className="chip gap-1.5" aria-pressed={selection[id].enabled} onClick={() => toggle(id)}>
            <Icon className="w-3.5 h-3.5" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      {enabled.length > 0 && (
        <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
          {enabled.map(({ id, label, usual }) => (
            <div key={id} className="flex items-center justify-between gap-2 text-xs text-ink-2 min-w-0">
              <label htmlFor={`${headingId}-${id}`} className="truncate">
                {label}
              </label>
              <select
                id={`${headingId}-${id}`}
                aria-label={`Preferred time for ${label}`}
                className="input h-8 w-40 shrink-0 text-xs"
                value={selection[id].time}
                onChange={(e) => setTime(id, e.target.value as TimePreset)}
              >
                {TIME_PRESETS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.value === 'usual' ? `Usual (${usual})` : p.label}
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
      )}

      <p role="status" className="sr-only">
        {loading ? 'Planning your day…' : ''}
      </p>

      <div className="mt-5">
        {error ? (
          <ErrorAlert message={error} onRetry={retry} />
        ) : !data ? (
          <PlannerSkeleton />
        ) : data.activities.length === 0 ? (
          <p className="rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
            Pick at least one activity above to see its cleanest time.
          </p>
        ) : (
          <div className={`space-y-4 transition-opacity motion-reduce:transition-none ${loading ? 'opacity-60' : ''}`}>
            <PlanTimeline timeline={data.timeline} />
            <PlanResults plan={data} />
          </div>
        )}
      </div>
    </section>
  );
}
