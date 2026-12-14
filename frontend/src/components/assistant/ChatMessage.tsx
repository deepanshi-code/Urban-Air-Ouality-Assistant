import { HindiFallbackNotice } from '../HindiFallbackNotice';
import React from 'react';
import { Bot } from 'lucide-react';
import type { ChatMessage as ChatMessageData } from '../../types/air';

/** Renders `**bold**` markdown safely as React nodes (no innerHTML). */
function renderFormattedText(text: string, strongClass: string): React.ReactNode {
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

interface ChatMessageProps {
  message: ChatMessageData;
  /** Follow-up chips are disabled while a reply is pending. */
  busy: boolean;
  onFollowUp: (prompt: string) => void;
}

export function ChatMessage({ message, busy, onFollowUp }: ChatMessageProps) {
  const isUser = message.role === 'user';
  return (
    <div className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <div aria-hidden="true" className="w-8 h-8 rounded-lg bg-accent/10 text-accent flex items-center justify-center shrink-0">
          <Bot className="w-4 h-4" />
        </div>
      )}

      <div
        className={`min-w-0 rounded-card text-sm break-words ${
          isUser
            ? 'max-w-[80%] rounded-tr-md bg-accent text-accent-ink px-4 py-2.5'
            : 'max-w-[88%] rounded-tl-md bg-raised text-ink-2 px-4 py-3.5 space-y-3'
        }`}
      >
        <span className="sr-only">{isUser ? 'You said:' : 'Assistant replied:'}</span>
        {message.headline && (
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-line">
            <span className="font-semibold text-ink tracking-tight">{message.headline}</span>
            {message.engine && (
              <span className="badge bg-surface border border-line text-muted font-medium">{message.engine}</span>
            )}
          </div>
        )}

        {message.notice === 'hindi-unavailable' && <HindiFallbackNotice className="bg-surface" />}

        <div className="space-y-1.5">
          {renderFormattedText(message.content, isUser ? 'font-semibold' : 'font-semibold text-ink')}
        </div>

        {message.impact_cards && message.impact_cards.length > 0 && (
          <dl className="grid grid-cols-1 sm:grid-cols-3 rounded-lg border border-line bg-surface divide-y sm:divide-y-0 sm:divide-x divide-line">
            {message.impact_cards.map((card) => (
              <div key={card.label} className="px-3 py-2 min-w-0">
                <dt className="text-xs text-muted">{card.label}</dt>
                <dd className="num text-sm font-semibold text-ink mt-0.5">{card.value}</dd>
              </div>
            ))}
          </dl>
        )}

        {message.suggested_followups && message.suggested_followups.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {message.suggested_followups.map((follow) => (
              <button
                type="button"
                key={follow}
                disabled={busy}
                onClick={() => onFollowUp(follow)}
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
  );
}
