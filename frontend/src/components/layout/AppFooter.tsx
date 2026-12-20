import { ExternalLink } from 'lucide-react';
import type { GenAIStatus } from '../../types/air';

export const METHODS_URL = 'https://github.com/deepanshi-code/Urban-Air-Ouality-Assistant/blob/main/docs/ASSUMPTIONS.md';

const SOURCES: ReadonlyArray<{ label: string; href: string }> = [
  { label: 'Open-Meteo air quality & weather', href: 'https://open-meteo.com/en/docs/air-quality-api' },
  { label: 'WHO 2021 air quality guidelines', href: 'https://www.who.int/publications/i/item/9789240034228' },
  { label: 'US EPA AQI breakpoints', href: 'https://www.airnow.gov/aqi/aqi-basics/' },
];

const LINK = 'inline-flex items-center gap-1 underline-offset-2 hover:text-ink hover:underline';

/** Data provenance, the methods document and the medical disclaimer. */
export function AppFooter({ genai }: { genai: GenAIStatus | null }) {
  return (
    <footer className="border-t border-line">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 grid gap-5 sm:grid-cols-2 text-xs text-muted">
        <div className="space-y-2">
          <h2 className="eyebrow">Data sources</h2>
          <ul className="space-y-1.5 [@media(pointer:coarse)]:space-y-0">
            {SOURCES.map((s) => (
              <li key={s.href}>
                <a href={s.href} target="_blank" rel="noreferrer" className={LINK}>
                  {s.label}
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                  <span className="sr-only">(opens in a new tab)</span>
                </a>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-2">
          <h2 className="eyebrow">About the numbers</h2>
          <p className="leading-relaxed">
            Forecasts, doses and savings are modelled estimates. Guidance is informational and not a substitute for medical
            advice.
            {genai?.enabled ? ` Conversational AI by Google Gemini (${genai.model}).` : ''}
          </p>
          <a href={METHODS_URL} target="_blank" rel="noreferrer" className={`${LINK} font-medium text-accent`}>
            Methods & assumptions
            <ExternalLink className="w-3 h-3" aria-hidden="true" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        </div>
      </div>
    </footer>
  );
}
