import { useEffect, useRef, useState } from 'react';
import type { AirQualityData, AnswerLanguage, ChatMessage as ChatMessageData, GenAIStatus, HouseholdProfile } from '../../types/air';
import { api, describeError, isAbortError, normaliseChatMessage, toLocationPayload } from '../../utils/api';
import { ErrorAlert } from '../ErrorAlert';
import { ChatComposer } from './ChatComposer';
import { ChatContextPanel } from './ChatContextPanel';
import { ChatMessage } from './ChatMessage';
import { buildWelcome } from './chatContent';

interface AssistantChatProps {
  airData: AirQualityData;
  profile: HouseholdProfile;
  genai: GenAIStatus | null;
  language: AnswerLanguage;
  onLanguageChange: (language: AnswerLanguage) => void;
}

/** Grounded chat with the air-quality assistant. Owns the conversation and request lifecycle. */
export function AssistantChat({ airData, profile, genai, language, onLanguageChange }: AssistantChatProps) {
  const [messages, setMessages] = useState<ChatMessageData[]>(() => [buildWelcome(airData, profile, genai)]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Cancel any in-flight request when the tab unmounts.
  useEffect(() => () => abortRef.current?.abort(), []);

  // Keep the welcome message's top in view on mount. After the user sends, follow the question and
  // the typing indicator; when a reply lands, scroll to where it starts so long answers read top-down.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || messages.length <= 1) return;
    const last = logRef.current?.lastElementChild;
    if (!loading && last && messages[messages.length - 1].role === 'assistant') {
      el.scrollTop += last.getBoundingClientRect().top - el.getBoundingClientRect().top - 16;
    } else {
      el.scrollTop = el.scrollHeight;
    }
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
        { message: text, location: toLocationPayload(airData.location), profile, history, language },
        controller.signal,
      );
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          headline: res.headline,
          engine: res.engine,
          notice: language === 'hi' && !/gemini/i.test(res.engine) ? 'hindi-unavailable' : undefined,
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

  const send = (prompt?: string) => void handleSend(prompt);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <section
        className="lg:col-span-8 card flex flex-col h-[70vh] min-h-[480px] lg:h-[620px] overflow-hidden"
        aria-label="Chat with the air quality assistant"
      >
        {/* Focusable so keyboard users can scroll long conversations. */}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
        <div ref={scrollRef} tabIndex={0} className="flex-1 p-4 sm:p-6 overflow-y-auto space-y-6 motion-safe:scroll-smooth">
          <div
            ref={logRef}
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="Conversation"
            aria-busy={loading}
            className="space-y-6"
          >
            {messages.map((msg, idx) => (
              <ChatMessage key={idx} message={msg} busy={loading} onFollowUp={send} />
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

        <ChatComposer
          value={input}
          onChange={setInput}
          onSubmit={() => send()}
          busy={loading}
          language={language}
          placeholder={`Ask about ${airData.location.name}'s smog, indoor hacks, or safe routines...`}
        />
      </section>

      <ChatContextPanel
        airData={airData}
        profile={profile}
        genai={genai}
        language={language}
        onLanguageChange={onLanguageChange}
        busy={loading}
        onPrompt={send}
      />
    </div>
  );
}
