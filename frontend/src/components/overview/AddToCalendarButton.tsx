import { useState } from 'react';
import { CalendarPlus } from 'lucide-react';
import type { AirQualityData } from '../../types/air';
import { buildSafeWindowIcs, downloadTextFile, icsFileName, parseTimeLabel } from '../../utils/ics';

type SafeWindow = AirQualityData['ml_forecast']['safe_ventilation_window'];

interface AddToCalendarButtonProps {
  city: string;
  window: SafeWindow;
}

/** Downloads today's clean-air ventilation window as an .ics calendar event. */
export function AddToCalendarButton({ city, window: win }: AddToCalendarButtonProps) {
  const [status, setStatus] = useState('');
  const valid = parseTimeLabel(win.start_label) !== null && parseTimeLabel(win.end_label) !== null;

  const handleClick = () => {
    const ics = buildSafeWindowIcs({
      city,
      startLabel: win.start_label,
      endLabel: win.end_label,
      avgAqi: win.avg_aqi,
    });
    if (!ics) return;
    downloadTextFile(icsFileName(city), ics);
    setStatus(`Calendar event for ${win.start_label}–${win.end_label} downloaded.`);
  };

  if (!valid) return null;

  return (
    <>
      <button type="button" onClick={handleClick} className="btn-secondary h-7 px-2.5 text-xs mt-2">
        <CalendarPlus className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
        Add to calendar
      </button>
      <span role="status" className="sr-only">
        {status}
      </span>
    </>
  );
}
