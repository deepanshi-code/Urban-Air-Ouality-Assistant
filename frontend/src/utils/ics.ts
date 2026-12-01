import { aqiCategory } from './aqi';

/**
 * Minimal RFC 5545 (iCalendar) generator for the clean-air ventilation window.
 * Pure: the current time is injected, so output is deterministic in tests.
 */

const CRLF = '\r\n';
const MAX_LINE_OCTETS = 75;

export interface HourMinute {
  hour: number;
  minute: number;
}

/** Parses "22:00", "7:30", "10 PM" or "10:30 pm". Returns null for anything else. */
export function parseTimeLabel(label: string): HourMinute | null {
  const match = /^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$/i.exec(label);
  if (!match) return null;
  let hour = Number(match[1]);
  const minute = match[2] ? Number(match[2]) : 0;
  const meridiem = match[3]?.toLowerCase();
  if (meridiem) {
    if (hour < 1 || hour > 12) return null;
    hour = (hour % 12) + (meridiem === 'pm' ? 12 : 0);
  } else if (match[2] === undefined) {
    return null; // a bare number is ambiguous
  }
  if (hour > 23 || minute > 59) return null;
  return { hour, minute };
}

/** RFC 5545 §3.3.11 TEXT escaping: backslash, semicolon, comma and line breaks. */
export function escapeIcsText(value: string): string {
  return value
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r\n|\r|\n/g, '\\n');
}

/** RFC 5545 §3.1 line folding: at most 75 octets per line, continuation lines start with a space. */
export function foldIcsLine(line: string): string {
  const encoder = new TextEncoder();
  const parts: string[] = [];
  let current = '';
  let currentOctets = 0;
  for (const char of line) {
    const octets = encoder.encode(char).length;
    const limit = parts.length === 0 ? MAX_LINE_OCTETS : MAX_LINE_OCTETS - 1;
    if (currentOctets + octets > limit) {
      parts.push(current);
      current = '';
      currentOctets = 0;
    }
    current += char;
    currentOctets += octets;
  }
  parts.push(current);
  return parts.join(`${CRLF} `);
}

const pad = (n: number) => String(n).padStart(2, '0');

/** Floating local date-time (no "Z", no TZID): the event happens at that wall-clock time anywhere. */
function formatLocal(d: Date): string {
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}T${pad(d.getHours())}${pad(d.getMinutes())}00`;
}

function formatUtc(d: Date): string {
  return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}T${pad(d.getUTCHours())}${pad(
    d.getUTCMinutes(),
  )}${pad(d.getUTCSeconds())}Z`;
}

function slugify(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'city';
}

export interface SafeWindowEvent {
  city: string;
  startLabel: string;
  endLabel: string;
  avgAqi: number;
  /** Defaults to the current time; injected in tests. */
  now?: Date;
}

/**
 * Builds a VCALENDAR with one VEVENT for today's ventilation window. If the end label is
 * not after the start label the window crosses midnight, so the end rolls to the next day.
 * Returns null when either label cannot be parsed.
 */
export function buildSafeWindowIcs({ city, startLabel, endLabel, avgAqi, now = new Date() }: SafeWindowEvent): string | null {
  const start = parseTimeLabel(startLabel);
  const end = parseTimeLabel(endLabel);
  if (!start || !end) return null;

  const startDate = new Date(now.getFullYear(), now.getMonth(), now.getDate(), start.hour, start.minute);
  const endDate = new Date(now.getFullYear(), now.getMonth(), now.getDate(), end.hour, end.minute);
  if (endDate <= startDate) endDate.setDate(endDate.getDate() + 1);

  const description =
    `Forecast AQI ~${avgAqi} (${aqiCategory(avgAqi)}) in ${city} between ${startLabel} and ${endLabel}.\n` +
    'Open windows to air out the home, then close them again before the window ends.';

  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Urban Air Quality Assistant//Clean-air window//EN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    'BEGIN:VEVENT',
    `UID:${formatLocal(startDate)}-${slugify(city)}@urban-air-quality-assistant`,
    `DTSTAMP:${formatUtc(now)}`,
    `DTSTART:${formatLocal(startDate)}`,
    `DTEND:${formatLocal(endDate)}`,
    `SUMMARY:${escapeIcsText('Ventilate home — clean-air window')}`,
    `DESCRIPTION:${escapeIcsText(description)}`,
    `LOCATION:${escapeIcsText(city)}`,
    'TRANSP:TRANSPARENT',
    'END:VEVENT',
    'END:VCALENDAR',
  ];
  return lines.map(foldIcsLine).join(CRLF) + CRLF;
}

export function icsFileName(city: string): string {
  return `clean-air-window-${slugify(city)}.ics`;
}

/** Triggers a browser download of `content` without navigating away. */
export function downloadTextFile(filename: string, content: string, mimeType = 'text/calendar;charset=utf-8'): void {
  const url = URL.createObjectURL(new Blob([content], { type: mimeType }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Revoke on the next tick so the download has started in every browser.
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
