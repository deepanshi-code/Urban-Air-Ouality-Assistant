/**
 * Display formatting shared by every panel, so numbers and timestamps read the same everywhere.
 * The UI is English, so grouping uses en-US conventions regardless of the browser locale
 * (stable output for tests and screenshots).
 */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const formatters = new Map<string, Intl.NumberFormat>();

function numberFormat(minDecimals: number, maxDecimals: number): Intl.NumberFormat {
  const key = `${minDecimals}:${maxDecimals}`;
  let fmt = formatters.get(key);
  if (!fmt) {
    fmt = new Intl.NumberFormat('en-US', { minimumFractionDigits: minDecimals, maximumFractionDigits: maxDecimals });
    formatters.set(key, fmt);
  }
  return fmt;
}

export interface NumberFormatOptions {
  /** Fixed number of decimals (pads and rounds). Overrides maxDecimals. */
  decimals?: number;
  /** Upper bound on decimals; trailing zeros are dropped. Defaults to 6, i.e. the value as given. */
  maxDecimals?: number;
}

/**
 * Thousands separators and optional rounding: 1450 → "1,450", 0.6609 → "0.6609".
 * Non-finite values render as an en dash so a missing metric never shows "NaN".
 */
export function formatNumber(value: number, { decimals, maxDecimals = 6 }: NumberFormatOptions = {}): string {
  if (!Number.isFinite(value)) return '–';
  const fmt = decimals === undefined ? numberFormat(0, maxDecimals) : numberFormat(decimals, decimals);
  // Avoid "-0" after rounding a tiny negative value.
  const out = fmt.format(value);
  return /^-0(\.0+)?$/.test(out) ? out.slice(1) : out;
}

const LOCAL_TIMESTAMP = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/;

/**
 * Backend timestamps are the city's local wall-clock time ("2026-12-20 21:25"), not UTC, so they
 * are reformatted as text rather than through Date (which would shift them into the browser's zone).
 * "2026-12-20 21:25" → "20 Dec, 21:25"; unrecognised input is returned unchanged.
 */
export function formatLocalTimestamp(value: string): string {
  const match = LOCAL_TIMESTAMP.exec(value);
  if (!match) return value;
  const [, , month, day, hour, minute] = match;
  const monthName = MONTHS[Number(month) - 1];
  if (!monthName) return value;
  return `${Number(day)} ${monthName}, ${hour}:${minute}`;
}

/** Machine-readable form for a <time dateTime> attribute ("2026-12-20T21:25"), or undefined. */
export function toDateTimeAttr(value: string): string | undefined {
  const match = LOCAL_TIMESTAMP.exec(value);
  if (!match) return undefined;
  const [, year, month, day, hour, minute] = match;
  return `${year}-${month}-${day}T${hour}:${minute}`;
}
