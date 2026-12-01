import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  buildSafeWindowIcs,
  downloadTextFile,
  escapeIcsText,
  foldIcsLine,
  icsFileName,
  parseTimeLabel,
} from './ics';

// Local wall-clock time; DTSTART/DTEND are floating so they must match these fields exactly.
const NOW = new Date(2026, 11, 1, 9, 30, 15);

function build(startLabel: string, endLabel: string, city = 'New Delhi') {
  const ics = buildSafeWindowIcs({ city, startLabel, endLabel, avgAqi: 75, now: NOW });
  if (ics === null) throw new Error('expected a calendar');
  return ics;
}

/** Unfolds continuation lines (RFC 5545 §3.1) and returns the value of a property. */
function prop(ics: string, name: string): string | undefined {
  const unfolded = ics.replace(/\r\n /g, '');
  return unfolded.split('\r\n').find((l) => l.startsWith(`${name}:`))?.slice(name.length + 1);
}

describe('parseTimeLabel', () => {
  it.each([
    ['22:00', { hour: 22, minute: 0 }],
    ['7:30', { hour: 7, minute: 30 }],
    ['10 PM', { hour: 22, minute: 0 }],
    ['12 am', { hour: 0, minute: 0 }],
    ['12:15 pm', { hour: 12, minute: 15 }],
  ])('parses %s', (label, expected) => {
    expect(parseTimeLabel(label)).toEqual(expected);
  });

  it.each(['', 'soon', '25:00', '10:75', '13 PM', '0 am', '22'])('rejects %j', (label) => {
    expect(parseTimeLabel(label)).toBeNull();
  });
});

describe('escapeIcsText', () => {
  it('escapes backslashes, semicolons, commas and every newline style', () => {
    expect(escapeIcsText('a\\b;c,d\ne\r\nf\rg')).toBe('a\\\\b\\;c\\,d\\ne\\nf\\ng');
  });
});

describe('foldIcsLine', () => {
  it('leaves short lines alone', () => {
    expect(foldIcsLine('SUMMARY:short')).toBe('SUMMARY:short');
  });

  it('folds at 75 octets without splitting multi-byte characters', () => {
    const line = `DESCRIPTION:${'—'.repeat(60)}`;
    const folded = foldIcsLine(line);
    const encoder = new TextEncoder();
    const parts = folded.split('\r\n');
    expect(parts.length).toBeGreaterThan(1);
    parts.forEach((p, i) => {
      expect(encoder.encode(p).length).toBeLessThanOrEqual(75);
      if (i > 0) expect(p.startsWith(' ')).toBe(true);
    });
    expect(folded.replace(/\r\n /g, '')).toBe(line);
  });
});

describe('buildSafeWindowIcs', () => {
  it('produces a valid VCALENDAR with CRLF line endings', () => {
    const ics = build('22:00', '23:00');
    expect(ics.startsWith('BEGIN:VCALENDAR\r\n')).toBe(true);
    expect(ics.endsWith('END:VCALENDAR\r\n')).toBe(true);
    expect(ics.replace(/\r\n/g, '')).not.toMatch(/[\r\n]/);
    for (const line of ['VERSION:2.0', 'BEGIN:VEVENT', 'END:VEVENT']) {
      expect(ics.split('\r\n')).toContain(line);
    }
    expect(prop(ics, 'PRODID')).toMatch(/^-\/\/Urban Air Quality Assistant/);
  });

  it('uses floating local times for today and a UTC DTSTAMP', () => {
    const ics = build('22:00', '23:00');
    expect(prop(ics, 'DTSTART')).toBe('20261201T220000');
    expect(prop(ics, 'DTEND')).toBe('20261201T230000');
    const stamp = NOW.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
    expect(prop(ics, 'DTSTAMP')).toBe(stamp);
    expect(prop(ics, 'UID')).toBe('20261201T220000-new-delhi@urban-air-quality-assistant');
  });

  it('rolls the end over to the next day when the window crosses midnight', () => {
    const ics = build('23:00', '02:00');
    expect(prop(ics, 'DTSTART')).toBe('20261201T230000');
    expect(prop(ics, 'DTEND')).toBe('20261202T020000');
  });

  it('rolls over month and year boundaries', () => {
    const ics = buildSafeWindowIcs({ city: 'Seoul', startLabel: '22:00', endLabel: '01:00', avgAqi: 40, now: new Date(2026, 11, 31, 8) });
    expect(prop(ics ?? '', 'DTEND')).toBe('20270101T010000');
  });

  it('writes an escaped summary and AQI description', () => {
    const ics = build('22:00', '23:00', 'Krakow; Old Town, PL');
    expect(prop(ics, 'SUMMARY')).toBe('Ventilate home — clean-air window');
    const description = prop(ics, 'DESCRIPTION') ?? '';
    expect(description).toContain('Forecast AQI ~75 (Moderate) in Krakow\\; Old Town\\, PL between 22:00 and 23:00.\\n');
    expect(prop(ics, 'LOCATION')).toBe('Krakow\\; Old Town\\, PL');
    expect(prop(ics, 'UID')).toContain('-krakow-old-town-pl@');
  });

  it('returns null for unparseable labels', () => {
    expect(buildSafeWindowIcs({ city: 'X', startLabel: 'dusk', endLabel: '23:00', avgAqi: 1, now: NOW })).toBeNull();
  });

  it('defaults to the current time', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2027, 0, 5, 12));
    const ics = buildSafeWindowIcs({ city: 'X', startLabel: '13:00', endLabel: '14:00', avgAqi: 1 });
    vi.useRealTimers();
    expect(prop(ics ?? '', 'DTSTART')).toBe('20270105T130000');
  });
});

describe('icsFileName', () => {
  it('slugifies the city', () => {
    expect(icsFileName('Mexico City')).toBe('clean-air-window-mexico-city.ics');
    expect(icsFileName('!!!')).toBe('clean-air-window-city.ics');
  });
});

describe('downloadTextFile', () => {
  const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  afterEach(() => {
    vi.useRealTimers();
    URL.createObjectURL = original.create;
    URL.revokeObjectURL = original.revoke;
  });

  it('downloads through a temporary object URL and revokes it', () => {
    vi.useFakeTimers();
    const createObjectURL = vi.fn((blob: Blob) => {
      void blob;
      return 'blob:calendar';
    });
    const revokeObjectURL = vi.fn();
    URL.createObjectURL = createObjectURL;
    URL.revokeObjectURL = revokeObjectURL;
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      expect(this.download).toBe('event.ics');
      expect(this.href).toBe('blob:calendar');
    });

    downloadTextFile('event.ics', 'BEGIN:VCALENDAR');

    expect(click).toHaveBeenCalledTimes(1);
    expect(createObjectURL.mock.calls[0][0].type).toBe('text/calendar;charset=utf-8');
    expect(document.querySelector('a[download]')).toBeNull();
    vi.runAllTimers();
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:calendar');
  });
});
