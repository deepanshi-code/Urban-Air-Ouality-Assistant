import type { AirQualityData, AnswerLanguage, ChatMessage, GenAIStatus, HouseholdProfile } from '../../types/air';
import type { SegmentedOption } from '../SegmentedControl';

export const STARTER_PROMPTS = [
  'Give me a complete smog survival briefing for my family today',
  'My child has asthma — how should we prep for tonight’s smog peak?',
  'How do I build a low-cost $45 DIY indoor air filter?',
  'Compare metro vs car commute and cooking swaps this week',
];

export const LANGUAGE_OPTIONS: ReadonlyArray<SegmentedOption<AnswerLanguage>> = [
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिंदी', lang: 'hi' },
];

export function engineLabel(genai: GenAIStatus | null, long: boolean): string {
  if (genai?.enabled) return long ? `Google ${genai.model} (Live GenAI + ML Grounded)` : genai.model;
  return long ? 'Local Atmospheric AI Engine (ML + Grounded NLG)' : 'Local ML + NLG';
}

export function careFlags(profile: HouseholdProfile): string {
  return (
    [profile.has_children && 'Kids', profile.has_elderly && 'Elderly', profile.has_asthma && 'Asthma']
      .filter(Boolean)
      .join(', ') || 'Standard'
  );
}

/** Opening assistant message, grounded in the current city's numbers. */
export function buildWelcome(airData: AirQualityData, profile: HouseholdProfile, genai: GenAIStatus | null): ChatMessage {
  const { ml_forecast: f, current, location } = airData;
  return {
    role: 'assistant',
    headline: `Ready to protect ${profile.household_name} in ${location.name}`,
    engine: engineLabel(genai, true),
    content: `I'm synced with **${location.name}** (currently **AQI ${current.us_aqi} · ${current.category}**, PM2.5 **${current.pm25} µg/m³**).\nAsk me anything about safe school routines, indoor air quality hacks, or sustainable swaps—I'll quantify the exact impact on your lungs and emissions.`,
    impact_cards: [
      {
        label: 'Best Ventilation Window',
        value: `${f.safe_ventilation_window.start_label}–${f.safe_ventilation_window.end_label}`,
      },
      { label: 'Peak Smog Hour', value: `${f.peak_smog.time_label} (AQI ${f.peak_smog.aqi})` },
      { label: 'Inversion Risk', value: `${f.inversion_risk_score}/100 (${f.inversion_level})` },
    ],
    suggested_followups: STARTER_PROMPTS.slice(0, 3),
  };
}
