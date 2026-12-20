import { useId } from 'react';
import { CheckCircle2, ClipboardList, Flame } from 'lucide-react';
import type { TrackerState } from '../../types/air';
import { formatLocalTimestamp, formatNumber } from '../../utils/format';
import { EmptyState, Stat } from '../ui';

interface ImpactTrackerProps {
  tracker: TrackerState;
  /** Opens the routines tab, where actions are checked off. The empty state shows a button when given. */
  onOpenRoutines?: () => void;
}

/** Running totals of the household's completed clean-air actions. */
export function ImpactTracker({ tracker, onOpenRoutines }: ImpactTrackerProps) {
  const id = useId();
  const streak = tracker.streak_days > 0 ? `${tracker.streak_days}-day streak` : 'No streak yet';
  return (
    <section className="card p-5 sm:p-6" aria-labelledby={`${id}-ledger`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id={`${id}-ledger`} className="text-[15px] font-semibold text-ink tracking-tight">
            Family clean-air impact
          </h3>
          <p className="text-sm text-muted mt-0.5">Saved in this browser across sessions</p>
        </div>
        <span className="badge bg-raised text-ink-2 num shrink-0">
          <Flame className="w-3 h-3 text-muted" aria-hidden="true" /> {streak}
        </span>
      </div>

      <dl className="mt-5 grid grid-cols-3 gap-4">
        <Stat label="Actions done" value={tracker.total_actions_completed} />
        <Stat label="PM2.5 avoided" value={tracker.total_pm25_avoided_ugm3} unit="µg/m³" />
        <Stat label="CO₂e saved" value={tracker.total_co2_saved_kg} unit="kg" />
      </dl>

      <div className="mt-5 pt-5 border-t border-line">
        <h4 className="eyebrow mb-1">Recent actions</h4>
        {tracker.recent_logs.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            className="mt-2"
            message="Check off actions in Overview or Routines to start logging your impact."
            action={
              onOpenRoutines && (
                <button type="button" onClick={onOpenRoutines} className="btn-secondary">
                  Browse routines
                </button>
              )
            }
          />
        ) : (
          <ul className="max-h-60 overflow-y-auto pr-1 divide-y divide-line">
            {tracker.recent_logs.map((log) => (
              <li key={log.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <CheckCircle2 className="w-4 h-4 text-aqi-good shrink-0" aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-ink truncate">{log.title}</div>
                    <div className="text-xs text-muted num truncate">
                      {log.city} · {formatLocalTimestamp(`${log.completed_date} ${log.created_at}`)}
                    </div>
                  </div>
                </div>
                <span className="num text-xs font-medium text-ink-2 shrink-0">−{formatNumber(log.pm25_saved_ugm3)} µg/m³</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
