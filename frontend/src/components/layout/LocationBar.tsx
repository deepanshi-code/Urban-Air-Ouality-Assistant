import type { AirQualityData, GenAIStatus } from '../../types/air';
import { PRESET_CITIES } from '../../constants';
import { formatLocalTimestamp, toDateTimeAttr } from '../../utils/format';

interface LocationBarProps {
  airData: AirQualityData | null;
  genai: GenAIStatus | null;
  onSelectPreset: (city: string) => void;
}

/** Current location, data freshness / provenance badges and the preset hotspot chips. */
export function LocationBar({ airData, genai, onSelectPreset }: LocationBarProps) {
  const isLive = airData?.data_source === 'open-meteo-live';
  const activeCity = airData?.location.name.toLowerCase();

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-muted min-w-0">
        {airData ? (
          <>
            <span className="font-medium text-ink">
              {airData.location.name}
              {airData.location.country ? `, ${airData.location.country}` : ''}
            </span>
            <span aria-hidden="true">·</span>
            <span className="num">
              Updated <time dateTime={toDateTimeAttr(airData.updated_at)}>{formatLocalTimestamp(airData.updated_at)}</time>
            </span>
            <span className={`badge ${isLive ? 'bg-aqi-good/10 text-aqi-good' : 'bg-raised text-ink-2'}`}>
              <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full ${isLive ? 'bg-aqi-good' : 'bg-muted'}`} />
              {isLive ? 'Live data' : 'Modelled estimate'}
            </span>
            <span className="badge bg-accent/10 text-accent" data-testid="engine-badge">
              {genai?.enabled ? 'Gemini' : 'Local AI'}
            </span>
          </>
        ) : (
          <span>Loading location…</span>
        )}
      </div>

      <div
        role="group"
        aria-labelledby="preset-label"
        className="flex items-center gap-1.5 overflow-x-auto no-scrollbar -mx-4 px-4 sm:mx-0 sm:px-0"
      >
        <span id="preset-label" className="text-xs text-muted mr-1 shrink-0">
          Winter smog hotspots
        </span>
        {PRESET_CITIES.map((city) => (
          <button
            type="button"
            key={city}
            aria-pressed={activeCity === city.toLowerCase()}
            onClick={() => onSelectPreset(city)}
            className="chip"
          >
            {city}
          </button>
        ))}
      </div>
    </div>
  );
}
