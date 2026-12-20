import { BarChart3 } from 'lucide-react';
import type { CityComparison } from '../../types/air';
import { useCompareCities } from '../../hooks/useCompareCities';
import { AQI_BG, AQI_TEXT, aqiLevel } from '../../utils/aqi';
import { DataTableDetails } from '../DataTableDetails';
import { ErrorAlert } from '../ErrorAlert';
import { Card, EmptyState, Skeleton } from '../ui';

interface CompareCitiesProps {
  currentCity: string;
  onSelectCity: (name: string) => void;
}

function CityRow({ city, current, onSelect }: { city: CityComparison; current: boolean; onSelect: () => void }) {
  const level = aqiLevel(city.us_aqi);
  const width = Math.max(2, Math.min(100, (city.us_aqi / 500) * 100));
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-current={current ? 'true' : undefined}
        className={`w-full text-left rounded-lg border px-3 py-2.5 transition-colors motion-reduce:transition-none ${
          current ? 'border-accent bg-accent/5' : 'border-transparent hover:bg-raised'
        }`}
      >
        <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
          <span className="min-w-0 break-words text-sm font-medium text-ink">
            {city.name}
            {city.country && <span className="text-muted font-normal">, {city.country}</span>}
          </span>
          <span className="shrink-0 flex items-baseline gap-2">
            <span className={`num text-base font-semibold ${AQI_TEXT[level]}`}>
              {city.us_aqi}
              <span className="sr-only"> US AQI</span>
            </span>
            <span className="text-xs text-muted">{city.category}</span>
          </span>
        </span>
        <span aria-hidden="true" className="mt-2 block h-1.5 rounded-full bg-raised overflow-hidden">
          <span className={`block h-full rounded-full ${AQI_BG[level]}`} style={{ width: `${width}%` }} />
        </span>
        <span className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-xs text-muted num">
          <span>Safe window {city.safe_window}</span>
          {current && <span className="font-medium text-accent">Current city</span>}
        </span>
      </button>
    </li>
  );
}

/** Winter smog hotspots side by side; selecting a row switches the dashboard to that city. */
export function CompareCities({ currentCity, onSelectCity }: CompareCitiesProps) {
  const { data, loading, error, retry } = useCompareCities();
  const active = currentCity.toLowerCase();

  return (
    <Card
      title="Compare winter hotspots"
      titleId="compare-heading"
      description={
        data && data.cities.length > 0
          ? `Cleanest: ${data.cleanest} · Most polluted: ${data.most_polluted}. Select a city to switch.`
          : 'Live AQI across cities that face winter smog.'
      }
      aria-busy={loading}
    >
      {error ? (
        <ErrorAlert message={error} onRetry={retry} />
      ) : !data ? (
        <div aria-hidden="true" className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      ) : data.cities.length === 0 ? (
        <EmptyState icon={BarChart3} message="No comparison data available right now. Try again in a few minutes." action={
          <button type="button" onClick={retry} className="btn-secondary">
            Retry
          </button>
        } />
      ) : (
        <>
          <ul className="grid grid-cols-1 md:grid-cols-2 gap-x-4 gap-y-1">
            {data.cities.map((city) => (
              <CityRow
                key={city.name}
                city={city}
                current={city.name.toLowerCase() === active}
                onSelect={() => onSelectCity(city.name)}
              />
            ))}
          </ul>
          <DataTableDetails
            caption="US AQI by city, cleanest first"
            columns={['City', 'US AQI', 'Category', 'PM2.5 (µg/m³)', 'Safe window', 'Peak']}
            rows={data.cities.map((c) => [
              c.name,
              c.us_aqi,
              c.category,
              c.pm25,
              c.safe_window,
              `${c.peak.time_label} (AQI ${c.peak.aqi})`,
            ])}
          />
        </>
      )}
    </Card>
  );
}
