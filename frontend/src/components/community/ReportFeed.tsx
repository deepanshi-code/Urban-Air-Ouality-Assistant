import { useId, useState } from 'react';
import { MapPin, ThumbsUp } from 'lucide-react';
import type { CommunityReport } from '../../types/air';
import { describeError } from '../../utils/api';
import { AQI_SOFT } from '../../utils/aqi';
import { ErrorAlert } from '../ErrorAlert';

interface ReportFeedProps {
  city: string;
  reports: CommunityReport[];
  onUpvote: (reportId: number) => Promise<void>;
}

/** Severity badge colours: High → unhealthy, Medium → sensitive groups, Low / clean pocket → good. */
function badgeClass(rep: CommunityReport): string {
  if (rep.report_type === 'Clean-Air Pocket' || rep.severity === 'Low') return AQI_SOFT.good;
  if (rep.severity === 'High') return AQI_SOFT.unhealthy;
  return AQI_SOFT.usg;
}

/** Hyperlocal community reports with upvoting. */
export function ReportFeed({ city, reports, onUpvote }: ReportFeedProps) {
  const id = useId();
  const [error, setError] = useState<string | null>(null);

  const handleUpvote = async (reportId: number) => {
    setError(null);
    try {
      await onUpvote(reportId);
    } catch (err) {
      setError(describeError(err, 'Could not record your vote.'));
    }
  };

  return (
    <section className="card lg:col-span-7 p-5 sm:p-6" aria-labelledby={`${id}-feed`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id={`${id}-feed`} className="text-[15px] font-semibold text-ink tracking-tight">
            Community smog pulse
          </h3>
          <p className="text-sm text-muted mt-0.5">Hyperlocal reports from families in {city} and partner neighborhoods</p>
        </div>
        <span className="badge bg-raised text-ink-2 num shrink-0">
          {reports.length} active {reports.length === 1 ? 'report' : 'reports'}
        </span>
      </div>

      {error && <ErrorAlert message={error} className="mt-4" />}

      {reports.length === 0 ? (
        <p className="mt-4 rounded-lg border border-dashed border-line px-4 py-8 text-center text-sm text-muted">
          No reports yet for {city}. Share the first one using the form.
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-line">
          {reports.map((rep) => (
            <li key={rep.id} className="py-4 last:pb-0 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className={`badge ${badgeClass(rep)}`}>
                    {rep.report_type} · {rep.severity}
                  </span>
                  <span className="inline-flex items-center gap-1 text-sm font-medium text-ink min-w-0">
                    <MapPin className="w-3.5 h-3.5 text-muted shrink-0" aria-hidden="true" />
                    <span className="break-words min-w-0">
                      {rep.neighborhood}, {rep.city}
                    </span>
                  </span>
                </div>
                <span className="num text-xs text-muted">{rep.created_at}</span>
              </div>

              <p className="text-sm text-ink-2 leading-relaxed break-words">{rep.description}</p>

              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-muted min-w-0 truncate">Reported by {rep.author}</span>
                <button
                  type="button"
                  onClick={() => void handleUpvote(rep.id)}
                  aria-label={`Helpful (${rep.upvotes}): upvote report from ${rep.neighborhood}`}
                  className="btn-secondary h-7 px-2.5 text-xs shrink-0"
                >
                  <ThumbsUp className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
                  Helpful <span className="num">({rep.upvotes})</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
