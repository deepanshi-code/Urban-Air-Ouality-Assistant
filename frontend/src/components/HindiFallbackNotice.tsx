interface HindiFallbackNoticeProps {
  className?: string;
}

/**
 * Bilingual note shown when Hindi was requested but the English-only local engine answered.
 * Each part carries its own `lang` so screen readers switch pronunciation correctly.
 */
export function HindiFallbackNotice({ className = '' }: HindiFallbackNoticeProps) {
  return (
    <p role="note" className={`rounded-lg border border-line px-3 py-2 text-xs text-muted ${className}`}>
      <span lang="hi">हिंदी उत्तरों के लिए Gemini की ज़रूरत है, जो अभी उपलब्ध नहीं है, इसलिए यह उत्तर अंग्रेज़ी में है।</span>{' '}
      <span lang="en">(Hindi answers need Gemini, which is unavailable right now, so this answer is in English.)</span>
    </p>
  );
}
