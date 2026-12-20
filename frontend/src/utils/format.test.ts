import { describe, expect, it } from 'vitest';
import { formatLocalTimestamp, formatNumber, toDateTimeAttr } from './format';

describe('formatNumber', () => {
  it('adds thousands separators and keeps the given precision by default', () => {
    expect(formatNumber(1450)).toBe('1,450');
    expect(formatNumber(1698.25)).toBe('1,698.25');
    expect(formatNumber(0.6609)).toBe('0.6609');
    expect(formatNumber(42)).toBe('42');
  });

  it('rounds to a maximum number of decimals without padding', () => {
    expect(formatNumber(12.3456, { maxDecimals: 1 })).toBe('12.3');
    expect(formatNumber(12, { maxDecimals: 1 })).toBe('12');
  });

  it('pads to a fixed number of decimals', () => {
    expect(formatNumber(4, { decimals: 1 })).toBe('4.0');
    expect(formatNumber(12345.678, { decimals: 2 })).toBe('12,345.68');
  });

  it('never shows negative zero or NaN', () => {
    expect(formatNumber(-0.04, { decimals: 1 })).toBe('0.0');
    expect(formatNumber(-0.4, { maxDecimals: 0 })).toBe('0');
    expect(formatNumber(Number.NaN)).toBe('–');
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe('–');
  });

  it('keeps the sign of real negatives', () => {
    expect(formatNumber(-1234.5)).toBe('-1,234.5');
  });
});

describe('formatLocalTimestamp', () => {
  it('formats the backend local wall-clock time without shifting time zones', () => {
    expect(formatLocalTimestamp('2026-12-20 21:25')).toBe('20 Dec, 21:25');
    expect(formatLocalTimestamp('2026-01-05T07:03')).toBe('5 Jan, 07:03');
  });

  it('returns unrecognised input unchanged', () => {
    expect(formatLocalTimestamp('09:00')).toBe('09:00');
    expect(formatLocalTimestamp('2026-13-01 10:00')).toBe('2026-13-01 10:00');
    expect(formatLocalTimestamp('')).toBe('');
  });
});

describe('toDateTimeAttr', () => {
  it('produces a valid HTML datetime value', () => {
    expect(toDateTimeAttr('2026-12-20 21:25')).toBe('2026-12-20T21:25');
    expect(toDateTimeAttr('yesterday')).toBeUndefined();
  });
});
