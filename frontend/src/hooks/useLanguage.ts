import { useCallback, useState } from 'react';
import type { AnswerLanguage } from '../types/air';
import { LANGUAGE_STORAGE_KEY } from '../constants';
import { readStorage, writeStorage } from '../utils/storage';

export function isAnswerLanguage(value: unknown): value is AnswerLanguage {
  return value === 'en' || value === 'hi';
}

/** Answer language for the assistant and daily briefing, persisted per browser. */
export function useLanguage(): [AnswerLanguage, (next: AnswerLanguage) => void] {
  const [language, setLanguageState] = useState<AnswerLanguage>(() => {
    const saved = readStorage(LANGUAGE_STORAGE_KEY);
    return isAnswerLanguage(saved) ? saved : 'en';
  });

  const setLanguage = useCallback((next: AnswerLanguage) => {
    setLanguageState(next);
    writeStorage(LANGUAGE_STORAGE_KEY, next);
  }, []);

  return [language, setLanguage];
}
