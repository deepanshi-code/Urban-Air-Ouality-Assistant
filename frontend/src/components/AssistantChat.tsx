import React, { useEffect, useId, useRef, useState } from 'react';
import { Bot, Send, Sparkles } from 'lucide-react';
import type { AirQualityData, ChatMessage, GenAIStatus, HouseholdProfile } from '../types/air';
import { LIMITS } from '../constants';
import { api, describeError, isAbortError, normaliseChatMessage, toLocationPayload } from '../utils/api';
import { ErrorAlert } from './ErrorAlert';

interface AssistantChatProps {
  airData: AirQualityData;
  profile: HouseholdProfile;
  genai: GenAIStatus | null;
}

const STARTER_PROMPTS = [
  'Give me a complete smog survival briefing for my family today',
  'My child has asthma — how should we prep for tonight’s smog peak?',
  'How do I build a low-cost $45 DIY indoor air filter?',
  'Compare metro vs car commute and cooking swaps this week',
];

/** Renders `**bold**` markdown safely as React nodes (no innerHTML). */
function renderFormattedText(text: string, strongClass = 'font-semibold text-ink'): React.ReactNode {
  return text.split('\n').map((line, idx) => {
    const parts = line.split(/(\*\*.*?\*\*)/g);
    return (
      <p key={idx} className={line.trim() === '' ? 'h-2' : 'leading-relaxed'}>
        {parts.map((part, pIdx) =>
          part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
            <strong key={pIdx} className={strongClass}>
              {part.slice(2, -2)}
            </strong>
          ) : (
            <span key={pIdx}>{part}</span>
          ),
        )}
      </p>
    );
  });
}

function engineLabel(genai: GenAIStatus | null, long: boolean): string {
  if (genai?.enabled) return long ? `Google ${genai.model} (Live GenAI + ML Grounded)` : genai.model;
  return long ? 'Local Atmospheric AI Engine (ML + Grounded NLG)' : 'Local ML + NLG';
}

function buildWelcome(airData: AirQualityData, profile: HouseholdProfile, genai: GenAIStatus | null): ChatMessage {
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

export const AssistantChat: React.FC<AssistantChatProps> = ({ airData, profile, genai }) => {
  const [messages, setMessages] = useState<ChatMessage[]>(() => [buildWelcome(airData, profile, genai)]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const inputId = useId();
  const counterId = useId();

  // Cancel any in-flight request when the tab unmounts.
  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, loading]);

  const handleSend = async (promptText?: string) => {
    const text = normaliseChatMessage(promptText ?? input);
    if (!text || loading) return;

    const history = messages.map(({ role, content }) => ({ role, content }));
    setMessages((prev) => [...prev, { role: 'user', content: text }]);
    if (promptText === undefined) setInput('');
    setLoading(true);
    setError(null);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await api.sendChat(
        { message: text, location: toLocationPayload(airData.location), profile, history },
        controller.signal,
      );
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          headline: res.headline,
          engine: res.engine,
          content: res.reply,
          impact_cards: res.impact_cards,
          suggested_followups: res.suggested_followups,
        },
      ]);
    } catch (err) {
      if (isAbortError(err)) return;
      setError(describeError(err, 'The assistant could not answer right now. Please try again.'));
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
      }
    }
  };

  const remaining = LIMITS.chatMessage - input.length;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div className="lg:col-span-4 space-y-6">
        <section className="card p-5 sm:p-6" aria-labelledby="grounding-title">
          <div className="flex items-start gap-3">
            <span
              aria-hidden="true"
              className="w-8 h-8 rounded-lg bg-raised text-ink-2 flex items-center justify-center shrink-0"
            >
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
            <div className="flex justify-between gap-4 py-2.5 first:pt-0">
              <dt className="text-muted">Location</dt>
              <dd className="font-medium text-ink text-right num">
                {airData.location.name} (AQI {airData.current.us_aqi})
              </dd>
            </div>
            <div className="flex justify-between gap-4 py-2.5">
              <dt className="text-muted">Household</dt>
              <dd className="font-medium text-ink text-right num">
                {profile.household_size} people · {profile.home_type}
              </dd>
            </div>
            <div className="flex justify-between gap-4 py-2.5">
              <dt className="text-muted">Care flags</dt>
              <dd className="font-medium text-ink text-right">
                {[profile.has_children && 'Kids', profile.has_elderly && 'Elderly', profile.has_asthma && 'Asthma']
                  .filter(Boolean)
                  .join(', ') || 'Standard'}
              </dd>
            </div>
            <div className="flex justify-between gap-4 py-2.5 last:pb-0">
              <dt className="text-muted">AI engine</dt>
              <dd className="font-medium text-ink text-right">{engineLabel(genai, false)}</dd>
            </div>
          </dl>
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
                disabled={loading}
                onClick={() => handleSend(prompt)}
                className="w-full text-left rounded-lg border border-line px-3 py-2.5 text-sm leading-snug text-ink-2 hover:bg-raised hover:text-ink hover:border-line-strong transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {prompt}
              </button>
            ))}
          </div>
        </section>
      </div>

      <section className="lg:col-span-8 card flex flex-col h-[620px] overflow-hidden" aria-label="Chat with the air quality assistant">
        {/* Focusable so keyboard users can scroll long conversations. */}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
        <div ref={scrollRef} tabIndex={0} className="flex-1 p-5 sm:p-6 overflow-y-auto space-y-6">
          <div
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="Conversation"
            aria-busy={loading}
            className="space-y-6"
          >
            {messages.map((msg, idx) => (
              <div key={idx} className={`flex gap-3 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {msg.role === 'assistant' && (
                  <div
                    aria-hidden="true"
                    className="w-8 h-8 rounded-lg bg-accent/10 text-accent flex items-center justify-center shrink-0"
                  >
                    <Bot className="w-4 h-4" />
                  </div>
                )}

                <div
                  className={`min-w-0 rounded-card text-sm ${
                    msg.role === 'user'
                      ? 'max-w-[80%] rounded-tr-md bg-accent text-accent-ink px-4 py-2.5'
                      : 'max-w-[88%] rounded-tl-md bg-raised text-ink-2 px-4 py-3.5 space-y-3'
                  }`}
                >
                  <span className="sr-only">{msg.role === 'user' ? 'You said:' : 'Assistant replied:'}</span>
                  {msg.headline && (
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-line">
                      <span className="font-semibold text-ink tracking-tight">{msg.headline}</span>
                      {msg.engine && (
                        <span className="badge bg-surface border border-line text-muted font-medium">{msg.engine}</span>
                      )}
                    </div>
                  )}

                  <div className="space-y-1.5">
                    {renderFormattedText(msg.content, msg.role === 'user' ? 'font-semibold' : 'font-semibold text-ink')}
                  </div>

                  {msg.impact_cards && msg.impact_cards.length > 0 && (
                    <dl className="grid grid-cols-1 sm:grid-cols-3 rounded-lg border border-line bg-surface divide-y sm:divide-y-0 sm:divide-x divide-line">
                      {msg.impact_cards.map((card) => (
                        <div key={card.label} className="px-3 py-2 min-w-0">
                          <dt className="text-xs text-muted">{card.label}</dt>
                          <dd className="num text-sm font-semibold text-ink mt-0.5">{card.value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}

                  {msg.suggested_followups && msg.suggested_followups.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {msg.suggested_followups.map((follow) => (
                        <button
                          type="button"
                          key={follow}
                          disabled={loading}
                          onClick={() => handleSend(follow)}
                          className="chip h-auto min-h-7 py-1 text-left leading-snug shrink disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          <span aria-hidden="true" className="mr-1 text-muted">
                            +
                          </span>
                          {follow}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          <p role="status" className={loading ? 'flex items-center gap-2 text-xs text-muted pl-11' : 'sr-only'}>
            {loading && (
              <>
                <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
                Analyzing live telemetry & calculating direct impact...
              </>
            )}
          </p>
        </div>

        {error && <ErrorAlert message={error} className="mx-4 mb-3" />}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend();
          }}
          className="p-4 border-t border-line bg-surface flex flex-col gap-1.5"
        >
          <div className="flex gap-2">
            <label htmlFor={inputId} className="sr-only">
              Message the air quality assistant
            </label>
            <input
              id={inputId}
              type="text"
              value={input}
              maxLength={LIMITS.chatMessage}
              aria-describedby={counterId}
              autoComplete="off"
              onChange={(e) => setInput(e.target.value.slice(0, LIMITS.chatMessage))}
              placeholder={`Ask about ${airData.location.name}'s smog, indoor hacks, or safe routines...`}
              className="input flex-1 h-10"
            />
            <button
              type="submit"
              disabled={loading || !input.trim()}
              aria-label={loading ? 'Ask AI (sending, please wait)' : 'Ask AI: send message'}
              className="btn-primary h-10 px-4 shrink-0"
            >
              <Send className="w-4 h-4" aria-hidden="true" />
              Ask AI
            </button>
          </div>
          <p id={counterId} className="num text-[11px] text-muted text-right">
            {remaining} of {LIMITS.chatMessage} characters remaining
          </p>
        </form>
      </section>
    </div>
  );
};
