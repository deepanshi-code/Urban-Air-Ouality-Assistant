import type { AirQualityData } from '../../types/air';
import { formatNumber } from '../../utils/format';
import { Card } from '../ui';

/** Each pollutant against its WHO 2021 guideline; the guideline sits at 25% of the bar. */
export function PollutantsCard({ airData }: { airData: AirQualityData }) {
  return (
    <Card
      title="Pollutants vs. WHO guidelines"
      titleId="pollutants-heading"
      description={`Dominant driver: ${airData.current.dominant_pollutant}. Bars show concentration relative to the WHO 2021 guideline (marker).`}
    >
      <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-8 gap-y-5">
        {airData.pollutants.map((pol) => {
          const over = pol.who_multiple > 1;
          const pct = Math.min(100, (pol.value / (pol.who_limit * 4)) * 100);
          return (
            <li key={pol.key} className="min-w-0">
              <div className="flex items-baseline justify-between gap-2">
                <h4 className="text-sm font-medium text-ink">{pol.name}</h4>
                <span className={`badge ${over ? 'bg-aqi-unhealthy/10 text-aqi-unhealthy' : 'bg-aqi-good/10 text-aqi-good'}`}>
                  {formatNumber(pol.who_multiple)}× · {over ? 'Above' : 'Within'} limit
                </span>
              </div>
              <p className="mt-1 num">
                <span className="text-2xl font-semibold tracking-tight text-ink">{formatNumber(pol.value)}</span>{' '}
                <span className="text-xs text-muted">
                  {pol.unit} · limit {formatNumber(pol.who_limit)}
                </span>
              </p>
              <div aria-hidden="true" className="relative mt-2 h-1.5 rounded-full bg-raised">
                <div
                  className={`h-full rounded-full ${over ? 'bg-aqi-unhealthy' : 'bg-aqi-good'}`}
                  style={{ width: `${Math.max(3, pct)}%` }}
                />
                <div className="absolute top-[-3px] bottom-[-3px] left-1/4 w-px bg-ink/50" />
              </div>
              <p className="mt-2 text-xs text-muted leading-relaxed">{pol.role}</p>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
