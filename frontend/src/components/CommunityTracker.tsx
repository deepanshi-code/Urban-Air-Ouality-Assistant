import React, { useId, useRef, useState } from 'react';
import { CheckCircle2, Flame, MapPin, Megaphone, ThumbsUp } from 'lucide-react';
import type { CommunityReport, TrackerState } from '../types/air';
import {
  LIMITS,
  REPORT_TYPES,
  SEVERITIES,
  SEVERITY_LABELS,
  isReportType,
  isSeverity,
  type ReportType,
  type Severity,
} from '../constants';
import { describeError, type NewCommunityReport } from '../utils/api';
import { AQI_SOFT } from '../utils/aqi';
import { ErrorAlert } from './ErrorAlert';
import { Stat } from './ui';

interface CommunityTrackerProps {
  city: string;
  tracker: TrackerState;
  reports: CommunityReport[];
  onAddReport: (payload: NewCommunityReport) => Promise<void>;
  onUpvote: (reportId: number) => Promise<void>;
}

interface FieldErrors {
  neighborhood?: string;
  description?: string;
}

export function validateReport(neighborhood: string, description: string): FieldErrors {
  const errors: FieldErrors = {};
  if (!neighborhood.trim()) errors.neighborhood = 'Enter a neighborhood or street.';
  else if (neighborhood.trim().length > LIMITS.reportNeighborhood)
    errors.neighborhood = `Keep it under ${LIMITS.reportNeighborhood} characters.`;
  if (!description.trim()) errors.description = 'Describe what nearby families should know.';
  else if (description.trim().length > LIMITS.reportDescription)
    errors.description = `Keep it under ${LIMITS.reportDescription} characters.`;
  return errors;
}

const inputClass = 'input aria-[invalid=true]:border-aqi-unhealthy';
const labelClass = 'block mb-1.5 text-xs font-medium text-ink-2';

/** Severity badge colours: High → unhealthy, Medium → sensitive groups, Low / clean pocket → good. */
function badgeClass(rep: CommunityReport): string {
  if (rep.report_type === 'Clean-Air Pocket' || rep.severity === 'Low') return AQI_SOFT.good;
  if (rep.severity === 'High') return AQI_SOFT.unhealthy;
  return AQI_SOFT.usg;
}

export const CommunityTracker: React.FC<CommunityTrackerProps> = ({
  city,
  tracker,
  reports,
  onAddReport,
  onUpvote,
}) => {
  const [neighborhood, setNeighborhood] = useState('');
  const [reportType, setReportType] = useState<ReportType>(REPORT_TYPES[0]);
  const [severity, setSeverity] = useState<Severity>('High');
  const [description, setDescription] = useState('');
  const [author, setAuthor] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState('');
  const neighborhoodRef = useRef<HTMLInputElement>(null);
  const descriptionRef = useRef<HTMLTextAreaElement>(null);
  const id = useId();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    setStatusMessage('');
    const errors = validateReport(neighborhood, description);
    setFieldErrors(errors);
    if (errors.neighborhood) {
      neighborhoodRef.current?.focus();
      return;
    }
    if (errors.description) {
      descriptionRef.current?.focus();
      return;
    }

    setSubmitting(true);
    try {
      await onAddReport({
        city,
        neighborhood: neighborhood.trim(),
        report_type: reportType,
        severity,
        description: description.trim(),
        author: author.trim().slice(0, LIMITS.reportAuthor) || 'Local Resident',
      });
      setNeighborhood('');
      setDescription('');
      setStatusMessage(`Report posted to the ${city} community pulse.`);
    } catch (err) {
      setSubmitError(describeError(err, 'Could not post your report.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpvote = async (reportId: number) => {
    try {
      await onUpvote(reportId);
    } catch (err) {
      setSubmitError(describeError(err, 'Could not record your vote.'));
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div className="lg:col-span-5 space-y-6">
        <section className="card p-5 sm:p-6" aria-labelledby={`${id}-ledger`}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 id={`${id}-ledger`} className="text-[15px] font-semibold text-ink tracking-tight">
                Family clean-air impact
              </h3>
              <p className="text-sm text-muted mt-0.5">Saved in this browser across sessions</p>
            </div>
            <span className="badge bg-raised text-ink-2 num shrink-0">
              <Flame className="w-3 h-3 text-muted" aria-hidden="true" /> {tracker.streak_days}-day streak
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
              <p className="mt-2 rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
                Check off actions in Overview or Routines to start logging your impact.
              </p>
            ) : (
              <ul className="max-h-60 overflow-y-auto pr-1 divide-y divide-line">
                {tracker.recent_logs.map((log) => (
                  <li key={log.id} className="flex items-center justify-between gap-3 py-2.5">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <CheckCircle2 className="w-4 h-4 text-aqi-good shrink-0" aria-hidden="true" />
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-ink truncate">{log.title}</div>
                        <div className="text-xs text-muted num truncate">
                          {log.city} · {log.completed_date} {log.created_at}
                        </div>
                      </div>
                    </div>
                    <span className="num text-xs font-medium text-ink-2 shrink-0">
                      −{log.pm25_saved_ugm3} µg/m³
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>

        <form
          onSubmit={handleSubmit}
          noValidate
          aria-labelledby={`${id}-form-title`}
          className="card p-5 sm:p-6 space-y-4"
        >
          <div>
            <h3 id={`${id}-form-title`} className="text-[15px] font-semibold text-ink tracking-tight">
              Report smog or a clean-air spot
            </h3>
            <p className="text-sm text-muted mt-0.5">Help nearby families plan walks, commutes and ventilation.</p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor={`${id}-hood`} className={labelClass}>
                Neighborhood or street <span className="font-normal text-muted">(required)</span>
              </label>
              <input
                ref={neighborhoodRef}
                id={`${id}-hood`}
                type="text"
                required
                aria-required="true"
                aria-invalid={Boolean(fieldErrors.neighborhood)}
                aria-describedby={fieldErrors.neighborhood ? `${id}-hood-err` : undefined}
                maxLength={LIMITS.reportNeighborhood}
                placeholder="e.g. Ring Road, Sector 14"
                value={neighborhood}
                onChange={(e) => setNeighborhood(e.target.value)}
                className={inputClass}
              />
              {fieldErrors.neighborhood && (
                <p id={`${id}-hood-err`} className="mt-1 text-xs text-aqi-unhealthy">
                  {fieldErrors.neighborhood}
                </p>
              )}
            </div>
            <div>
              <label htmlFor={`${id}-author`} className={labelClass}>
                Your name <span className="font-normal text-muted">(optional)</span>
              </label>
              <input
                id={`${id}-author`}
                type="text"
                autoComplete="nickname"
                maxLength={LIMITS.reportAuthor}
                placeholder="Local Resident"
                value={author}
                onChange={(e) => setAuthor(e.target.value)}
                className={inputClass}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor={`${id}-type`} className={labelClass}>
                Report type
              </label>
              <select
                id={`${id}-type`}
                value={reportType}
                onChange={(e) => {
                  if (isReportType(e.target.value)) setReportType(e.target.value);
                }}
                className={inputClass}
              >
                {REPORT_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-severity`} className={labelClass}>
                Severity
              </label>
              <select
                id={`${id}-severity`}
                value={severity}
                onChange={(e) => {
                  if (isSeverity(e.target.value)) setSeverity(e.target.value);
                }}
                className={inputClass}
              >
                {SEVERITIES.map((s) => (
                  <option key={s} value={s}>
                    {SEVERITY_LABELS[s]}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label htmlFor={`${id}-desc`} className={labelClass}>
              Description <span className="font-normal text-muted">(required)</span>
            </label>
            <textarea
              ref={descriptionRef}
              id={`${id}-desc`}
              required
              aria-required="true"
              aria-invalid={Boolean(fieldErrors.description)}
              aria-describedby={`${id}-desc-count${fieldErrors.description ? ` ${id}-desc-err` : ''}`}
              rows={3}
              maxLength={LIMITS.reportDescription}
              placeholder="What should families nearby know? e.g. smoky intersection, or a shaded park with cleaner air"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className={`${inputClass} resize-y`}
            />
            <div className="flex justify-between gap-2 mt-1 text-xs">
              <span id={`${id}-desc-err`} className="text-aqi-unhealthy">
                {fieldErrors.description}
              </span>
              <span id={`${id}-desc-count`} className="num text-muted shrink-0">
                {description.length}/{LIMITS.reportDescription}
              </span>
            </div>
          </div>

          {submitError && <ErrorAlert message={submitError} />}
          <p role="status" className="sr-only">
            {statusMessage}
          </p>

          <button type="submit" disabled={submitting} className="btn-primary w-full">
            <Megaphone className="w-4 h-4" aria-hidden="true" />
            {submitting ? 'Posting…' : `Post to ${city} community pulse`}
          </button>
        </form>
      </div>

      <section className="card lg:col-span-7 p-5 sm:p-6" aria-labelledby={`${id}-feed`}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={`${id}-feed`} className="text-[15px] font-semibold text-ink tracking-tight">
              Community smog pulse
            </h3>
            <p className="text-sm text-muted mt-0.5">
              Hyperlocal reports from families in {city} and partner neighborhoods
            </p>
          </div>
          <span className="badge bg-raised text-ink-2 num shrink-0">
            {reports.length} active {reports.length === 1 ? 'report' : 'reports'}
          </span>
        </div>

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
                      {rep.neighborhood}, {rep.city}
                    </span>
                  </div>
                  <span className="num text-xs text-muted">{rep.created_at}</span>
                </div>

                <p className="text-sm text-ink-2 leading-relaxed">{rep.description}</p>

                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-muted">Reported by {rep.author}</span>
                  <button
                    type="button"
                    onClick={() => void handleUpvote(rep.id)}
                    aria-label={`Helpful (${rep.upvotes}): upvote report from ${rep.neighborhood}`}
                    className="btn-secondary h-7 px-2.5 text-xs"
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
    </div>
  );
};
