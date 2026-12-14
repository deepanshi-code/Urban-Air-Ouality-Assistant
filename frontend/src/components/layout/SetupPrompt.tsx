import { Users, X } from 'lucide-react';

interface SetupPromptProps {
  /** Opens the household settings dialog. */
  onSetUp: () => void;
  /** Hides the prompt for good on this device. */
  onDismiss: () => void;
}

/**
 * Non-blocking first-run prompt: advice depends on who lives at home, so new visitors are invited
 * to describe their household instead of silently inheriting an example profile.
 */
export function SetupPrompt({ onSetUp, onDismiss }: SetupPromptProps) {
  return (
    <section
      aria-labelledby="setup-heading"
      className="card p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center gap-4 border-accent/30 bg-accent/5"
    >
      <span aria-hidden="true" className="w-10 h-10 shrink-0 rounded-lg bg-accent/10 text-accent flex items-center justify-center">
        <Users className="w-5 h-5" />
      </span>
      <div className="min-w-0 flex-1">
        <h2 id="setup-heading" className="text-[15px] font-semibold text-ink tracking-tight">
          Make the advice fit your home
        </h2>
        <p className="text-sm text-ink-2 mt-0.5">
          Tell us who lives with you (children, older relatives, asthma), how you commute and how you cook. It takes a minute and
          changes which actions we recommend first.
        </p>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <button type="button" onClick={onSetUp} className="btn-primary">
          Set up household
        </button>
        <button type="button" onClick={onDismiss} className="btn-icon" aria-label="Dismiss household setup prompt">
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
