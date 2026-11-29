/**
 * Single source of truth for values shared between the UI and the API client.
 * Keep these in sync with the backend validation rules.
 */

export const REPORT_TYPES = [
  'Leaf / Waste Burning',
  'Traffic Bottleneck',
  'Construction Dust',
  'Clean-Air Pocket',
] as const;
export type ReportType = (typeof REPORT_TYPES)[number];

export const SEVERITIES = ['High', 'Medium', 'Low'] as const;
export type Severity = (typeof SEVERITIES)[number];

export const SEVERITY_LABELS: Record<Severity, string> = {
  High: 'High Severity',
  Medium: 'Medium Severity',
  Low: 'Low / Clean Zone',
};

export const LIMITS = {
  chatMessage: 1000,
  chatHistoryTurns: 8,
  chatHistoryContent: 2000,
  reportNeighborhood: 80,
  reportDescription: 400,
  reportAuthor: 40,
  householdName: 60,
  householdSizeMin: 1,
  householdSizeMax: 12,
} as const;

export const CLIENT_ID_STORAGE_KEY = 'uaqa-client-id';
export const SEARCH_DEBOUNCE_MS = 300;
export const DEFAULT_CITY = 'New Delhi';

export function isReportType(value: string): value is ReportType {
  return (REPORT_TYPES as readonly string[]).includes(value);
}

export function isSeverity(value: string): value is Severity {
  return (SEVERITIES as readonly string[]).includes(value);
}
