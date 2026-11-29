import React, { useEffect, useId, useRef, useState } from 'react';
import { Check, ShieldCheck, Sparkles, Users, X } from 'lucide-react';
import type { GenAIStatus, HouseholdProfile } from '../types/air';
import { LIMITS } from '../constants';
import { describeError } from '../utils/api';
import { ErrorAlert } from './ErrorAlert';

interface ProfileModalProps {
  open: boolean;
  profile: HouseholdProfile;
  genai: GenAIStatus | null;
  onSaveProfile: (next: HouseholdProfile) => Promise<void>;
  onClose: () => void;
  /** Element to refocus when the dialog closes (usually the button that opened it). */
  returnFocusRef?: React.RefObject<HTMLElement>;
}

type CareFlag = 'has_children' | 'has_elderly' | 'has_asthma' | 'has_purifier';

const CARE_FLAGS: Array<{ key: CareFlag; label: string }> = [
  { key: 'has_children', label: 'Children' },
  { key: 'has_elderly', label: 'Elderly' },
  { key: 'has_asthma', label: 'Asthma / allergy' },
  { key: 'has_purifier', label: 'Own purifier' },
];

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

const fieldClass = 'input';
const labelClass = 'block text-sm font-medium text-ink mb-1.5';

/** Modal is mounted only while open, so the form always starts from the latest profile. */
export const ProfileModal: React.FC<ProfileModalProps> = (props) =>
  props.open ? <ProfileDialog {...props} /> : null;

const ProfileDialog: React.FC<ProfileModalProps> = ({
  profile,
  genai,
  onSaveProfile,
  onClose,
  returnFocusRef,
}) => {
  const [form, setForm] = useState<HouseholdProfile>(profile);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const firstFieldRef = useRef<HTMLInputElement>(null);
  const titleId = useId();
  const descId = useId();
  const fieldId = useId();

  // Move focus in on open; restore it to the trigger on close.
  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const returnTarget = returnFocusRef?.current;
    firstFieldRef.current?.focus();
    return () => {
      (returnTarget ?? previouslyFocused)?.focus();
    };
  }, [returnFocusRef]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== 'Tab' || !dialogRef.current) return;
    const focusables = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onSaveProfile({ ...form, household_name: form.household_name.trim() || 'My Household' });
      onClose();
    } catch (err) {
      setError(describeError(err, 'Could not save your profile.'));
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/40 backdrop-blur-sm">
      {/* Keyboard handling lives on the dialog so Escape and the focus trap work for every control inside. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        onKeyDown={handleKeyDown}
        className="card shadow-pop w-full max-w-lg max-h-[90vh] flex flex-col overflow-hidden"
      >
        <div className="flex items-start justify-between gap-4 px-5 sm:px-6 py-4 border-b border-line">
          <div className="flex items-start gap-3 min-w-0">
            <span
              aria-hidden="true"
              className="w-8 h-8 rounded-lg bg-raised text-ink-2 flex items-center justify-center shrink-0"
            >
              <Users className="w-4 h-4" />
            </span>
            <div className="min-w-0">
              <h2 id={titleId} className="text-[15px] font-semibold text-ink tracking-tight">
                Household lifestyle & AI settings
              </h2>
              <p id={descId} className="text-sm text-muted mt-0.5">
                Personalizes smog guidance, routines, and indoor exposure math
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="Close household settings" className="btn-icon shrink-0">
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col min-h-0">
          <div className="px-5 sm:px-6 py-5 space-y-5 overflow-y-auto">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor={`${fieldId}-name`} className={labelClass}>
                  Household name
                </label>
                <input
                  ref={firstFieldRef}
                  id={`${fieldId}-name`}
                  type="text"
                  autoComplete="off"
                  maxLength={LIMITS.householdName}
                  value={form.household_name}
                  onChange={(e) => setForm({ ...form, household_name: e.target.value })}
                  className={fieldClass}
                />
              </div>
              <div>
                <label htmlFor={`${fieldId}-size`} className={labelClass}>
                  Family members
                </label>
                <input
                  id={`${fieldId}-size`}
                  type="number"
                  min={LIMITS.householdSizeMin}
                  max={LIMITS.householdSizeMax}
                  value={form.household_size}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      household_size: Math.min(
                        LIMITS.householdSizeMax,
                        Math.max(LIMITS.householdSizeMin, Number(e.target.value) || LIMITS.householdSizeMin),
                      ),
                    })
                  }
                  className={`${fieldClass} num`}
                />
              </div>
            </div>

            <fieldset>
              <legend className="text-sm font-medium text-ink mb-1.5">Sensitive airway & health care</legend>
              <div className="grid grid-cols-2 gap-2">
                {CARE_FLAGS.map((item) => {
                  const active = form[item.key];
                  return (
                    <button
                      type="button"
                      key={item.key}
                      aria-pressed={active}
                      onClick={() => setForm({ ...form, [item.key]: !active })}
                      className={`flex items-center gap-2.5 h-9 px-3 rounded-lg border text-sm text-left transition-colors ${
                        active
                          ? 'border-accent bg-accent/10 text-ink'
                          : 'border-line bg-surface text-ink-2 hover:bg-raised hover:border-line-strong'
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className={`w-4 h-4 shrink-0 rounded border flex items-center justify-center transition-colors ${
                          active ? 'bg-accent border-accent text-accent-ink' : 'border-line-strong bg-surface'
                        }`}
                      >
                        {active && <Check className="w-3 h-3" strokeWidth={3} />}
                      </span>
                      {item.label}
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label htmlFor={`${fieldId}-commute`} className={labelClass}>
                  Primary commute
                </label>
                <select
                  id={`${fieldId}-commute`}
                  value={form.commute_mode}
                  onChange={(e) =>
                    setForm({ ...form, commute_mode: e.target.value as HouseholdProfile['commute_mode'] })
                  }
                  className={fieldClass}
                >
                  <option value="car">Car / cab</option>
                  <option value="metro">Metro / bus</option>
                  <option value="bike_walk">Walk / cycle</option>
                  <option value="wfh">Work from home</option>
                </select>
              </div>
              <div>
                <label htmlFor={`${fieldId}-fuel`} className={labelClass}>
                  Cooking fuel
                </label>
                <select
                  id={`${fieldId}-fuel`}
                  value={form.cooking_fuel}
                  onChange={(e) =>
                    setForm({ ...form, cooking_fuel: e.target.value as HouseholdProfile['cooking_fuel'] })
                  }
                  className={fieldClass}
                >
                  <option value="gas">Gas stove</option>
                  <option value="electric_hood">Electric + hood</option>
                  <option value="induction">Induction</option>
                  <option value="biomass">Wood / biomass</option>
                </select>
              </div>
              <div>
                <label htmlFor={`${fieldId}-home`} className={labelClass}>
                  Home type
                </label>
                <select
                  id={`${fieldId}-home`}
                  value={form.home_type}
                  onChange={(e) =>
                    setForm({ ...form, home_type: e.target.value as HouseholdProfile['home_type'] })
                  }
                  className={fieldClass}
                >
                  <option value="apartment">Apartment</option>
                  <option value="house">Independent house</option>
                </select>
              </div>
            </div>

            <div className="rounded-lg bg-raised border border-line p-4 space-y-1">
              <p className="flex items-center gap-2 text-sm font-medium text-ink">
                <Sparkles className="w-4 h-4 text-muted shrink-0" aria-hidden="true" />
                AI engine: {genai?.enabled ? `Google Gemini (${genai.model})` : 'Local Atmospheric AI Engine'}
              </p>
              <p className="text-xs text-muted leading-relaxed">
                {genai?.enabled
                  ? 'Conversational replies are generated server-side by Google Gemini, grounded in live ML telemetry.'
                  : 'Gemini is not configured on the server, so replies use the built-in grounded engine.'}{' '}
                API keys are managed on the server only and never stored in your browser.
              </p>
            </div>

            {error && <ErrorAlert message={error} />}
          </div>

          <div className="flex items-center justify-end gap-2 px-5 sm:px-6 py-4 border-t border-line bg-surface">
            <button type="button" onClick={onClose} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving} aria-busy={saving} className="btn-primary">
              <ShieldCheck className="w-4 h-4" aria-hidden="true" />
              {saving ? 'Saving...' : 'Save & tailor plan'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
