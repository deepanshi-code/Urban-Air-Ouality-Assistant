import React, { useId, useRef, useState } from 'react';
import { Megaphone } from 'lucide-react';
import {
  LIMITS,
  REPORT_TYPES,
  SEVERITIES,
  SEVERITY_LABELS,
  isReportType,
  isSeverity,
  type ReportType,
  type Severity,
} from '../../constants';
import { describeError, type NewCommunityReport } from '../../utils/api';
import { ErrorAlert } from '../ErrorAlert';
import { validateReport, type ReportFieldErrors } from './validateReport';

interface ReportFormProps {
  city: string;
  onAddReport: (payload: NewCommunityReport) => Promise<void>;
}

const inputClass = 'input aria-[invalid=true]:border-aqi-unhealthy';
const labelClass = 'block mb-1.5 text-xs font-medium text-ink-2';
const optional = <span className="font-normal text-muted">(optional)</span>;
const required = <span className="font-normal text-muted">(required)</span>;

/** Validated form for posting a smog or clean-air report; errors are described and focused. */
export function ReportForm({ city, onAddReport }: ReportFormProps) {
  const [neighborhood, setNeighborhood] = useState('');
  const [reportType, setReportType] = useState<ReportType>(REPORT_TYPES[0]);
  const [severity, setSeverity] = useState<Severity>('High');
  const [description, setDescription] = useState('');
  const [author, setAuthor] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<ReportFieldErrors>({});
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
    if (errors.neighborhood) return neighborhoodRef.current?.focus();
    if (errors.description) return descriptionRef.current?.focus();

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

  return (
    <form onSubmit={handleSubmit} noValidate aria-labelledby={`${id}-form-title`} className="card p-5 sm:p-6 space-y-4">
      <div>
        <h3 id={`${id}-form-title`} className="text-[15px] font-semibold text-ink tracking-tight">
          Report smog or a clean-air spot
        </h3>
        <p className="text-sm text-muted mt-0.5">Help nearby families plan walks, commutes and ventilation.</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${id}-hood`} className={labelClass}>
            Neighborhood or street {required}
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
            Your name {optional}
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

      <div className="grid grid-cols-1 min-[400px]:grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${id}-type`} className={labelClass}>
            Report type
          </label>
          <select
            id={`${id}-type`}
            value={reportType}
            onChange={(e) => isReportType(e.target.value) && setReportType(e.target.value)}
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
            onChange={(e) => isSeverity(e.target.value) && setSeverity(e.target.value)}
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
          Description {required}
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
  );
}
