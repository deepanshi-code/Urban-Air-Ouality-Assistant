import React from 'react';
import type { LucideIcon } from 'lucide-react';
import { AQI_BANDS, AQI_BG, aqiLevel, aqiScalePosition } from '../utils/aqi';
import { formatNumber } from '../utils/format';

interface CardProps extends Omit<React.HTMLAttributes<HTMLElement>, 'title'> {
  as?: 'section' | 'div' | 'article' | 'li';
  title?: React.ReactNode;
  titleId?: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  padded?: boolean;
}

/** Standard surface with an optional header row (title, description, trailing action). */
export function Card({
  as: Tag = 'section',
  title,
  titleId,
  description,
  action,
  padded = true,
  className = '',
  children,
  ...rest
}: CardProps) {
  return (
    <Tag className={`card ${padded ? 'p-5 sm:p-6' : ''} ${className}`} aria-labelledby={title ? titleId : undefined} {...rest}>
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
          <div className="min-w-0">
            {title && (
              <h3 id={titleId} className="text-[15px] font-semibold text-ink tracking-tight">
                {title}
              </h3>
            )}
            {description && <p className="text-sm text-muted mt-0.5">{description}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
      )}
      {children}
    </Tag>
  );
}

interface StatProps {
  label: string;
  value: React.ReactNode;
  unit?: string;
  hint?: React.ReactNode;
  icon?: React.ReactNode;
}

/** Label/value pair for metric rows. Render inside a <dl>. Numeric values get thousands separators. */
export function Stat({ label, value, unit, hint, icon }: StatProps) {
  return (
    <div className="min-w-0">
      <dt className="flex items-center gap-1.5 text-xs text-muted">
        {icon}
        {label}
      </dt>
      <dd className="mt-1 flex items-baseline gap-1 text-ink">
        <span className="num text-lg font-semibold tracking-tight">
          {typeof value === 'number' ? formatNumber(value) : value}
        </span>
        {unit && <span className="text-xs text-muted">{unit}</span>}
      </dd>
      {hint && <dd className="text-xs text-muted mt-0.5">{hint}</dd>}
    </div>
  );
}

/** Horizontal EPA AQI scale with a marker at the current value. */
export function AqiScale({ aqi }: { aqi: number }) {
  const pos = aqiScalePosition(aqi);
  const level = aqiLevel(aqi);
  return (
    <div>
      <div className="relative" aria-hidden="true">
        <div className="flex h-2 gap-0.5 rounded-full overflow-hidden">
          {AQI_BANDS.map((band) => (
            <div
              key={band.level}
              className={`flex-1 ${AQI_BG[band.level]} ${band.level === level ? 'opacity-100' : 'opacity-30'}`}
            />
          ))}
        </div>
        <div
          className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-surface border-[3px] border-ink shadow"
          style={{ left: `${pos}%` }}
        />
      </div>
      <div className="mt-2 grid grid-cols-6 text-[11px] text-muted num" aria-hidden="true">
        {AQI_BANDS.map((band) => (
          <span key={band.level} className="truncate">
            {band.min}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden="true" className={`rounded-card bg-raised animate-pulse ${className}`} />;
}

interface EmptyStateProps {
  icon: LucideIcon;
  /** One line telling the user what will appear here and how to get it. */
  message: React.ReactNode;
  /** Optional next step, e.g. a button that opens the tab where the data comes from. */
  action?: React.ReactNode;
  className?: string;
}

/** Placeholder for a list or panel with nothing to show yet: icon, one-line guidance and an optional action. */
export function EmptyState({ icon: Icon, message, action, className = '' }: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center gap-3 rounded-lg border border-dashed border-line px-4 py-6 text-center ${className}`}
    >
      <span aria-hidden="true" className="w-9 h-9 rounded-lg bg-raised text-muted flex items-center justify-center">
        <Icon className="w-4 h-4" />
      </span>
      <p className="text-sm text-muted max-w-sm">{message}</p>
      {action}
    </div>
  );
}
