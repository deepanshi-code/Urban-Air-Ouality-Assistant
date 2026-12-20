import React, { useId, useRef } from 'react';
import type { LucideIcon } from 'lucide-react';

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  /** BCP 47 tag when the label is in another language (e.g. "hi" for हिंदी). */
  lang?: string;
}

interface SegmentedControlProps<T extends string> {
  label: string;
  options: ReadonlyArray<SegmentedOption<T>>;
  value: T;
  onChange: (value: T) => void;
  icon?: LucideIcon;
  /** Keep the group name for screen readers but hide it visually. */
  hideLabel?: boolean;
  className?: string;
}

const COLUMNS: Record<number, string> = {
  2: 'grid-cols-2',
  3: 'grid-cols-3',
  4: 'grid-cols-4',
};

/**
 * Single-choice segmented control following the WAI-ARIA radio group pattern:
 * one tab stop (roving tabindex); arrow keys move and select, wrapping; Home / End jump.
 */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  icon: Icon,
  hideLabel = false,
  className = '',
}: SegmentedControlProps<T>) {
  const labelId = useId();
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const selectedIndex = options.findIndex((o) => o.value === value);
  // If nothing matches, the first option stays reachable with Tab.
  const tabStop = selectedIndex === -1 ? 0 : selectedIndex;

  const select = (index: number) => {
    onChange(options[index].value);
    refs.current[index]?.focus();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = options.length - 1;
    let next: number;
    switch (e.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        next = index === last ? 0 : index + 1;
        break;
      case 'ArrowLeft':
      case 'ArrowUp':
        next = index === 0 ? last : index - 1;
        break;
      case 'Home':
        next = 0;
        break;
      case 'End':
        next = last;
        break;
      default:
        return;
    }
    e.preventDefault();
    select(next);
  };

  return (
    <div className={className}>
      <div
        id={labelId}
        className={hideLabel ? 'sr-only' : 'flex items-center gap-1.5 mb-2 text-xs font-medium text-ink-2'}
      >
        {Icon && <Icon className="w-3.5 h-3.5 text-muted" aria-hidden="true" />}
        {label}
      </div>
      <div
        role="radiogroup"
        aria-labelledby={labelId}
        className={`grid gap-1 p-1 rounded-lg bg-raised ${COLUMNS[options.length] ?? 'grid-cols-2'}`}
      >
        {options.map((opt, index) => {
          const checked = index === selectedIndex;
          return (
            <button
              key={opt.value}
              ref={(el) => {
                refs.current[index] = el;
              }}
              type="button"
              role="radio"
              aria-checked={checked}
              tabIndex={index === tabStop ? 0 : -1}
              lang={opt.lang}
              onClick={() => onChange(opt.value)}
              onKeyDown={(e) => handleKeyDown(e, index)}
              className={`segment min-h-[2rem] px-1.5 py-1.5 rounded-md text-xs font-medium leading-tight transition-colors motion-reduce:transition-none ${
                checked ? 'bg-surface shadow-card text-ink' : 'text-muted hover:text-ink'
              }`}
            >
              {opt.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
