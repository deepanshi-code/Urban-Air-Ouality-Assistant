import React from 'react';
import { AlertTriangle } from 'lucide-react';

interface ErrorAlertProps {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  className?: string;
}

/** Assertive, accessible error banner. Render only when there is an error. */
export const ErrorAlert: React.FC<ErrorAlertProps> = ({
  message,
  onRetry,
  retryLabel = 'Retry',
  className = '',
}) => (
  <div
    role="alert"
    className={`px-4 py-3 rounded-lg bg-aqi-unhealthy/10 border border-aqi-unhealthy/30 text-aqi-unhealthy text-sm flex items-center justify-between gap-3 ${className}`}
  >
    <span className="inline-flex items-center gap-2">
      <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
      {message}
    </span>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="btn-secondary h-8 text-ink shrink-0"
      >
        {retryLabel}
      </button>
    )}
  </div>
);
