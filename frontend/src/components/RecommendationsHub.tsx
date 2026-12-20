import React, { useMemo, useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp, Circle, Leaf, Lightbulb, Route, Sparkles } from 'lucide-react';
import type { RecommendationItem } from '../types/air';
import { Stat } from './ui';

interface RecommendationsHubProps {
  recommendations: RecommendationItem[];
  completedIds: string[];
  onToggleDone: (item: RecommendationItem) => void;
}

const CATEGORIES = ['All', 'Indoor Air Quality Hack', 'Low-Emission Daily Routine', 'Sustainable Alternative'];

function CategoryIcon({ category }: { category: string }) {
  if (category.includes('Indoor')) return <Lightbulb className="w-3 h-3" aria-hidden="true" />;
  if (category.includes('Routine')) return <Route className="w-3 h-3" aria-hidden="true" />;
  return <Leaf className="w-3 h-3" aria-hidden="true" />;
}

export const RecommendationsHub: React.FC<RecommendationsHubProps> = ({
  recommendations,
  completedIds,
  onToggleDone,
}) => {
  const [filter, setFilter] = useState('All');
  const [expandedId, setExpandedId] = useState<string | null>(recommendations[0]?.id ?? null);

  const filtered = useMemo(
    () => (filter === 'All' ? recommendations : recommendations.filter((r) => r.category === filter)),
    [filter, recommendations],
  );
  const completed = useMemo(() => new Set(completedIds), [completedIds]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-ink tracking-tight">
            Tailored routines, indoor hacks & sustainable swaps
          </h2>
          <p className="text-sm text-muted mt-0.5">
            Ranked by your local smog severity and household profile, with direct lung and carbon math
          </p>
        </div>

        <div role="group" aria-label="Filter by category" className="flex flex-wrap gap-1.5">
          {CATEGORIES.map((cat) => (
            <button
              type="button"
              key={cat}
              aria-pressed={filter === cat}
              onClick={() => setFilter(cat)}
              className="chip"
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      <ul className="grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
        {filtered.map((item) => {
          const isDone = completed.has(item.id);
          const isOpen = expandedId === item.id;
          const detailsId = `rec-details-${item.id}`;
          return (
            <li key={item.id} className={`card p-5 sm:p-6 flex flex-col ${isDone ? 'border-aqi-good/40' : ''}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 space-y-2">
                  <span className="badge bg-raised text-ink-2">
                    <CategoryIcon category={item.category} />
                    {item.category}
                  </span>
                  <h3 className="text-[15px] font-semibold text-ink tracking-tight leading-snug">{item.title}</h3>
                </div>

                <button
                  type="button"
                  aria-pressed={isDone}
                  aria-label={`${isDone ? 'Done' : 'Mark done'}: ${item.short_label}`}
                  onClick={() => onToggleDone(item)}
                  className={
                    isDone
                      ? 'btn h-8 px-3 text-xs shrink-0 bg-aqi-good/10 text-aqi-good border border-aqi-good/30'
                      : 'btn-secondary h-8 px-3 text-xs shrink-0'
                  }
                >
                  {isDone ? (
                    <>
                      <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> Done
                    </>
                  ) : (
                    <>
                      <Circle className="w-3.5 h-3.5 text-muted" aria-hidden="true" /> Mark done
                    </>
                  )}
                </button>
              </div>

              <dl className="grid grid-cols-3 gap-4 my-4 py-4 border-y border-line">
                <Stat label="PM2.5 cut" value={`−${item.pm25_drop_ugm3}`} unit="µg/m³" />
                <Stat label="Lung dose" value={`−${item.lung_dose_drop_pct}%`} />
                <Stat label="CO₂e / week" value={`−${item.co2_saved_kg_week}`} unit="kg" />
              </dl>

              <p className="rounded-lg bg-raised px-3 py-2.5 text-sm text-ink-2 leading-relaxed">
                <span className="font-medium text-ink inline-flex items-center gap-1.5 mr-1">
                  <Sparkles className="w-3.5 h-3.5 text-muted" aria-hidden="true" /> Direct impact:
                </span>
                {item.direct_impact_summary}
              </p>

              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls={detailsId}
                onClick={() => setExpandedId(isOpen ? null : item.id)}
                className="btn-ghost mt-3 -mx-2 px-2 justify-between"
              >
                <span>{isOpen ? 'Hide science & action steps' : 'Why it works & step-by-step'}</span>
                {isOpen ? (
                  <ChevronUp className="w-4 h-4 text-muted" aria-hidden="true" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-muted" aria-hidden="true" />
                )}
              </button>

              <div id={detailsId} hidden={!isOpen} className="mt-2 pt-4 border-t border-line space-y-3 text-sm">
                <p className="text-ink-2 leading-relaxed">
                  <strong className="font-medium text-ink">Why this works: </strong>
                  {item.why_it_works}
                </p>
                <ol className="space-y-2">
                  {item.steps.map((step, i) => (
                    <li key={i} className="flex items-start gap-2.5 text-ink-2">
                      <span
                        aria-hidden="true"
                        className="num w-5 h-5 rounded-full bg-raised border border-line text-ink-2 text-[11px] font-semibold flex items-center justify-center shrink-0 mt-px"
                      >
                        {i + 1}
                      </span>
                      <span className="leading-relaxed">{step}</span>
                    </li>
                  ))}
                </ol>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
};
