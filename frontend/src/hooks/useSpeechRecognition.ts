import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  SpeechRecognitionConstructor,
  SpeechRecognitionEventLike,
  SpeechRecognitionLike,
  SpeechWindow,
} from '../types/speech';

export function getSpeechRecognition(): SpeechRecognitionConstructor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as SpeechWindow;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** Joins every result (interim and final) into one transcript string. */
function joinTranscript(event: SpeechRecognitionEventLike): string {
  let text = '';
  for (let i = 0; i < event.results.length; i += 1) {
    text += event.results[i][0]?.transcript ?? '';
  }
  return text.trim();
}

const ERROR_MESSAGES: Record<string, string> = {
  'not-allowed': 'Microphone permission was denied.',
  'service-not-allowed': 'Microphone permission was denied.',
  'no-speech': 'No speech was detected. Try again.',
  'audio-capture': 'No microphone was found.',
};

export interface SpeechRecognitionControls {
  listening: boolean;
  error: string | null;
  start: () => void;
  stop: () => void;
}

interface Options {
  /** BCP 47 tag, e.g. `en-IN` or `hi-IN`. */
  lang: string;
  onTranscript: (text: string) => void;
}

/**
 * Voice input via the Web Speech API. Returns `null` when the browser has no support,
 * so callers can render nothing instead of a dead control.
 */
export function useSpeechRecognition({ lang, onTranscript }: Options): SpeechRecognitionControls | null {
  const [Recognition] = useState(getSpeechRecognition);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const onTranscriptRef = useRef(onTranscript);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  useEffect(() => () => recognitionRef.current?.abort(), []);

  const stop = useCallback(() => {
    recognitionRef.current?.stop();
  }, []);

  const start = useCallback(() => {
    if (!Recognition) return;
    recognitionRef.current?.abort();
    const recognition = new Recognition();
    recognition.lang = lang;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.onresult = (event) => onTranscriptRef.current(joinTranscript(event));
    recognition.onerror = (event) => {
      if (event.error !== 'aborted') setError(ERROR_MESSAGES[event.error] ?? 'Voice input stopped unexpectedly.');
    };
    recognition.onend = () => {
      if (recognitionRef.current === recognition) recognitionRef.current = null;
      setListening(false);
    };
    recognitionRef.current = recognition;
    setError(null);
    try {
      recognition.start();
      setListening(true);
    } catch {
      recognitionRef.current = null;
      setError('Voice input could not start.');
    }
  }, [Recognition, lang]);

  if (!Recognition) return null;
  return { listening, error, start, stop };
}
