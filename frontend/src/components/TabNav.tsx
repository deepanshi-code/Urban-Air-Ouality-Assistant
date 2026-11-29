import React, { useRef } from 'react';
import type { LucideIcon } from 'lucide-react';

export interface TabItem<T extends string> {
  id: T;
  label: string;
  icon: LucideIcon;
}

interface TabNavProps<T extends string> {
  tabs: ReadonlyArray<TabItem<T>>;
  activeId: T;
  onChange: (id: T) => void;
  label: string;
  idPrefix: string;
}

export const tabDomId = (prefix: string, id: string) => `${prefix}-tab-${id}`;
export const panelDomId = (prefix: string, id: string) => `${prefix}-panel-${id}`;

/**
 * WAI-ARIA tabs pattern with roving tabindex and automatic activation:
 * ArrowLeft / ArrowRight move (wrapping), Home / End jump to the ends.
 */
export function TabNav<T extends string>({ tabs, activeId, onChange, label, idPrefix }: TabNavProps<T>) {
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next: number;
    switch (e.key) {
      case 'ArrowRight':
        next = (index + 1) % tabs.length;
        break;
      case 'ArrowLeft':
        next = (index - 1 + tabs.length) % tabs.length;
        break;
      case 'Home':
        next = 0;
        break;
      case 'End':
        next = tabs.length - 1;
        break;
      default:
        return;
    }
    e.preventDefault();
    onChange(tabs[next].id);
    tabRefs.current[next]?.focus();
  };

  return (
    <div role="tablist" aria-label={label} className="flex items-center gap-1 overflow-x-auto no-scrollbar -mb-px">
      {tabs.map((tab, index) => {
        const selected = tab.id === activeId;
        const Icon = tab.icon;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              tabRefs.current[index] = el;
            }}
            type="button"
            role="tab"
            id={tabDomId(idPrefix, tab.id)}
            aria-selected={selected}
            aria-controls={panelDomId(idPrefix, tab.id)}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.id)}
            onKeyDown={(e) => handleKeyDown(e, index)}
            className={`inline-flex items-center gap-2 h-11 px-3 text-sm font-medium shrink-0 border-b-2 transition-colors ${
              selected
                ? 'border-accent text-ink'
                : 'border-transparent text-muted hover:text-ink hover:border-line-strong'
            }`}
          >
            <Icon className={`w-4 h-4 ${selected ? 'text-accent' : ''}`} aria-hidden="true" />
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
