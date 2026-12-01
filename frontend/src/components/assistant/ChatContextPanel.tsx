import { Languages, Sparkles } from 'lucide-react';
import type { AirQualityData, AnswerLanguage, GenAIStatus, HouseholdProfile } from '../../types/air';
import { SegmentedControl } from '../SegmentedControl';
import { LANGUAGE_OPTIONS, STARTER_PROMPTS, careFlags, engineLabel } from './chatContent';

interface ChatContextPanelProps {
  airData: AirQualityData;
  profile: HouseholdProfile;
  genai: GenAIStatus | null;
  language: AnswerLanguage;
  onLanguageChange: (language: AnswerLanguage) => void;
  busy: boolean;
  onPrompt: (prompt: string) => void;
}

/** Left column of the assistant: what the answers are grounded in, answer language and starter prompts. */
export function ChatContextPanel({
  airData,
  profile,
  genai,
  language,
  onLanguageChange,
  busy,
  onPrompt,
}: ChatContextPanelProps) {
  const rows: Array<[string, string]> = [
    ['Location', `${airData.location.name} (AQI ${airData.current.us_aqi})`],
    ['Household', `${profile.household_size} people · ${profile.home_type}`],
    ['Care flags', careFlags(profile)],
    ['AI engine', engineLabel(genai, false)],
  ];

  return (
    <div className="lg:col-span-4 space-y-6">
      <section className="card p-5 sm:p-6" aria-labelledby="grounding-title">
        <div className="flex items-start gap-3">
          <span aria-hidden="true" className="w-8 h-8 rounded-lg bg-raised text-ink-2 flex items-center justify-center shrink-0">
            <Sparkles className="w-4 h-4" />
          </span>
          <div className="min-w-0">
            <h3 id="grounding-title" className="text-[15px] font-semibold text-ink tracking-tight">
              GenAI context grounding
            </h3>
            <p className="text-sm text-muted mt-0.5">Every answer uses your live city and family profile</p>
          </div>
        </div>

        <dl className="mt-4 divide-y divide-line text-sm">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-2.5 first:pt-0 last:pb-0">
              <dt className="text-muted shrink-0">{label}</dt>
              <dd className="font-medium text-ink text-right num min-w-0 break-words">{value}</dd>
            </div>
          ))}
        </dl>

        <SegmentedControl
          className="mt-5 pt-5 border-t border-line"
          label="Answer language"
          icon={Languages}
          options={LANGUAGE_OPTIONS}
          value={language}
          onChange={onLanguageChange}
        />
      </section>

      <section className="card p-5 sm:p-6" aria-labelledby="quick-prompts-title">
        <h4 id="quick-prompts-title" className="text-[15px] font-semibold text-ink tracking-tight">
          Quick family prompts
        </h4>
        <p className="text-sm text-muted mt-0.5">Start with a common question</p>
        <div className="mt-4 flex flex-col gap-2">
          {STARTER_PROMPTS.map((prompt) => (
            <button
              type="button"
              key={prompt}
              disabled={busy}
              onClick={() => onPrompt(prompt)}
              className="w-full text-left rounded-lg border border-line px-3 py-2.5 text-sm leading-snug text-ink-2 hover:bg-raised hover:text-ink hover:border-line-strong transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {prompt}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
