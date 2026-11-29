import React, { useEffect, useId, useState } from 'react';
import { Search } from 'lucide-react';
import type { CitySearchResult } from '../types/air';
import { SEARCH_DEBOUNCE_MS } from '../constants';
import { api, isAbortError } from '../utils/api';
import { useDebouncedValue } from '../hooks/useDebouncedValue';

export interface CitySelection {
  name: string;
  lat?: number;
  lon?: number;
  country?: string;
}

interface CitySearchProps {
  onSelect: (city: CitySelection) => void;
}

/**
 * Debounced city autocomplete following the ARIA 1.2 combobox + listbox pattern.
 * Stale requests are aborted so out-of-order responses never overwrite newer ones.
 */
export const CitySearch: React.FC<CitySearchProps> = ({ onSelect }) => {
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<CitySearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const debouncedQuery = useDebouncedValue(query.trim(), SEARCH_DEBOUNCE_MS);
  const baseId = useId();
  const inputId = `${baseId}-input`;
  const listId = `${baseId}-list`;
  const optionId = (i: number) => `${baseId}-opt-${i}`;

  useEffect(() => {
    if (!debouncedQuery) {
      setSuggestions([]);
      return;
    }
    const controller = new AbortController();
    api
      .searchCities(debouncedQuery, controller.signal)
      .then((res) => {
        setSuggestions(res.cities);
        setActiveIndex(-1);
      })
      .catch((err: unknown) => {
        if (!isAbortError(err)) setSuggestions([]);
      });
    return () => controller.abort();
  }, [debouncedQuery]);

  const expanded = open && suggestions.length > 0;

  const select = (city: CitySearchResult) => {
    setQuery('');
    setSuggestions([]);
    setOpen(false);
    setActiveIndex(-1);
    onSelect({ name: city.name, lat: city.lat, lon: city.lon, country: city.country });
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setOpen(true);
      if (suggestions.length) setActiveIndex((i) => (i + 1) % suggestions.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (suggestions.length) setActiveIndex((i) => (i <= 0 ? suggestions.length - 1 : i - 1));
    } else if (e.key === 'Enter' && expanded && activeIndex >= 0) {
      e.preventDefault();
      select(suggestions[activeIndex]);
    } else if (e.key === 'Escape') {
      setOpen(false);
      setActiveIndex(-1);
    }
  };

  return (
    <div className="relative w-full sm:max-w-sm">
      <label htmlFor={inputId} className="sr-only">
        Search any city worldwide
      </label>
      <Search
        className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted pointer-events-none"
        aria-hidden="true"
      />
      <input
        id={inputId}
        type="text"
        role="combobox"
        autoComplete="off"
        maxLength={100}
        aria-autocomplete="list"
        aria-expanded={expanded}
        aria-controls={listId}
        aria-activedescendant={expanded && activeIndex >= 0 ? optionId(activeIndex) : undefined}
        value={query}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
        }}
        onKeyDown={handleKeyDown}
        placeholder="Search any city worldwide..."
        className="input pl-9 bg-raised border-transparent hover:border-line focus:bg-surface"
      />
      <ul
        id={listId}
        role="listbox"
        aria-label="City suggestions"
        hidden={!expanded}
        className="absolute left-0 right-0 mt-1.5 py-1 rounded-lg bg-surface border border-line shadow-pop overflow-hidden z-40"
      >
        {suggestions.map((c, idx) => (
          <li
            key={`${c.name}-${c.lat}-${c.lon}`}
            id={optionId(idx)}
            role="option"
            aria-selected={idx === activeIndex}
            tabIndex={-1}
            // mousedown (not click) so selection happens before the input blurs and closes the list.
            onMouseDown={(e) => {
              e.preventDefault();
              select(c);
            }}
            className={`w-full text-left px-3 py-2 text-sm cursor-pointer flex items-center justify-between gap-3 ${
              idx === activeIndex ? 'bg-raised' : 'hover:bg-raised'
            }`}
          >
            <span className="font-medium text-ink">
              {c.name}, {c.country}
            </span>
            <span className="text-xs text-muted">{c.region}</span>
          </li>
        ))}
      </ul>
      <p role="status" className="sr-only">
        {expanded ? `${suggestions.length} cities found. Use up and down arrows to choose.` : ''}
      </p>
    </div>
  );
};
