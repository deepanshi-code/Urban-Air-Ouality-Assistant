import { useCallback, useId } from 'react';
import { Mic, MicOff, Send } from 'lucide-react';
import type { AnswerLanguage } from '../../types/air';
import { LIMITS } from '../../constants';
import { useSpeechRecognition } from '../../hooks/useSpeechRecognition';

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  busy: boolean;
  placeholder: string;
  language: AnswerLanguage;
}

/** Message input with a character counter and optional voice input (Web Speech API). */
export function ChatComposer({ value, onChange, onSubmit, busy, placeholder, language }: ChatComposerProps) {
  const inputId = useId();
  const counterId = useId();
  const handleTranscript = useCallback(
    (text: string) => onChange(text.slice(0, LIMITS.chatMessage)),
    [onChange],
  );
  const speech = useSpeechRecognition({
    lang: language === 'hi' ? 'hi-IN' : 'en-IN',
    onTranscript: handleTranscript,
  });
  const remaining = LIMITS.chatMessage - value.length;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="p-3 sm:p-4 border-t border-line bg-surface flex flex-col gap-1.5"
    >
      <div className="flex gap-2">
        <label htmlFor={inputId} className="sr-only">
          Message the air quality assistant
        </label>
        <input
          id={inputId}
          type="text"
          value={value}
          maxLength={LIMITS.chatMessage}
          aria-describedby={counterId}
          autoComplete="off"
          lang={language}
          onChange={(e) => onChange(e.target.value.slice(0, LIMITS.chatMessage))}
          placeholder={placeholder}
          className="input flex-1 min-w-0 h-10"
        />
        {speech && (
          <button
            type="button"
            aria-pressed={speech.listening}
            aria-label={speech.listening ? 'Stop voice input' : 'Start voice input'}
            title={speech.listening ? 'Stop voice input' : 'Start voice input'}
            onClick={speech.listening ? speech.stop : speech.start}
            className={`btn-icon h-10 w-10 shrink-0 ${speech.listening ? 'border-accent text-accent bg-accent/10' : ''}`}
          >
            {speech.listening ? <MicOff className="w-4 h-4" aria-hidden="true" /> : <Mic className="w-4 h-4" aria-hidden="true" />}
          </button>
        )}
        <button
          type="submit"
          disabled={busy || !value.trim()}
          aria-label={busy ? 'Ask AI (sending, please wait)' : 'Ask AI: send message'}
          className="btn-primary h-10 px-3 sm:px-4 shrink-0"
        >
          <Send className="w-4 h-4" aria-hidden="true" />
          <span className="hidden sm:inline">Ask AI</span>
        </button>
      </div>
      <div className="flex items-center justify-between gap-2 text-[11px]">
        {speech ? (
          <p role="status" aria-live="polite" className="flex items-center gap-1.5 text-muted min-w-0">
            {speech.listening && (
              <>
                <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
                Listening…
              </>
            )}
            {!speech.listening && speech.error && <span className="text-aqi-unhealthy">{speech.error}</span>}
          </p>
        ) : (
          <span />
        )}
        <p id={counterId} className="num text-muted text-right shrink-0">
          {remaining} of {LIMITS.chatMessage} characters remaining
        </p>
      </div>
    </form>
  );
}
