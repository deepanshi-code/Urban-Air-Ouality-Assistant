import type { PlanTimelineHour } from '../../types/air';
import { AQI_BG, aqiLevel } from '../../utils/aqi';
import { DataTableDetails } from '../DataTableDetails';
import { PLAN_ACTIVITY_BY_ID } from './planActivities';

interface PlanTimelineProps {
  timeline: ReadonlyArray<PlanTimelineHour>;
}

function activityNames(hour: PlanTimelineHour): string {
  return hour.activity_ids.map((id) => PLAN_ACTIVITY_BY_ID[id].label).join(', ');
}

/**
 * 24-hour strip: one cell per forecast hour with an AQI-band colour bar, the hour, the AQI number
 * and icons for scheduled activities (so nothing relies on colour alone). The strip itself is
 * hidden from assistive tech; the table below is its text alternative. It scrolls inside its own
 * container on narrow screens.
 */
export function PlanTimeline({ timeline }: PlanTimelineProps) {
  return (
    <div className="min-w-0">
      <div className="overflow-x-auto pb-1" data-testid="plan-timeline-strip">
        <ol aria-hidden="true" className="flex gap-1 min-w-max">
          {timeline.map((hour, idx) => {
            const scheduled = hour.activity_ids.length > 0;
            return (
              <li
                key={`${idx}-${hour.time_label}`}
                title={`${hour.time_label} · AQI ${hour.aqi} ${hour.aqi_category}${scheduled ? ` · ${activityNames(hour)}` : ''}`}
                className={`w-11 shrink-0 rounded-lg border bg-surface overflow-hidden text-center ${
                  scheduled ? 'border-accent ring-1 ring-accent' : 'border-line'
                }`}
              >
                <div className={`h-2 ${AQI_BG[aqiLevel(hour.aqi)]}`} />
                <div className="px-0.5 py-1">
                  <div className="text-[10px] text-muted num">{hour.time_label}</div>
                  <div className="text-xs font-semibold text-ink num">{hour.aqi}</div>
                  <div className="h-4 mt-0.5 flex items-center justify-center gap-0.5 text-accent">
                    {hour.activity_ids.map((id) => {
                      const Icon = PLAN_ACTIVITY_BY_ID[id].icon;
                      return <Icon key={id} className="w-3.5 h-3.5" />;
                    })}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
      <DataTableDetails
        caption="Hour-by-hour forecast AQI and scheduled activities"
        columns={['Hour', 'AQI', 'Category', 'Scheduled']}
        rows={timeline.map((hour) => [hour.time_label, hour.aqi, hour.aqi_category, activityNames(hour) || '—'])}
      />
    </div>
  );
}
