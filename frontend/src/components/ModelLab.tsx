import React from 'react';
import { AlertTriangle, BrainCircuit, Cpu, Scale, Sigma } from 'lucide-react';
import type { MLExplainability } from '../types/air';
import { DataTableDetails } from './DataTableDetails';
import { Stat } from './ui';

interface ModelLabProps {
  explain: MLExplainability | null;
}

/** Skill as a signed whole-ish percentage, e.g. 0.2559 -> "26%", -0.1 -> "−10%". */
function formatSkill(skill: number): string {
  const pct = Math.round(skill * 1000) / 10;
  return `${pct < 0 ? '−' : ''}${Math.abs(pct)}%`;
}

function provenanceText(explain: MLExplainability): string {
  const { training_data: data } = explain;
  if (explain.data_source === 'synthetic' || !data.date_range) {
    return `Trained on ${explain.training_samples.toLocaleString()} synthetic samples generated from the model's own dispersion formula.`;
  }
  const cities = data.cities.length;
  return (
    `Trained on ${data.rows.toLocaleString()} hourly observations from Open-Meteo for ${cities} ` +
    `${cities === 1 ? 'city' : 'cities'}, ${data.date_range.start} to ${data.date_range.end}.`
  );
}

export const ModelLab: React.FC<ModelLabProps> = ({ explain }) => {
  if (!explain) {
    return (
      <div role="status" className="card p-8 text-center text-sm text-muted">
        Loading scikit-learn model telemetry...
      </div>
    );
  }

  const isSynthetic = explain.data_source === 'synthetic';
  const skill = explain.skill_vs_persistence;
  const importanceSummary =
    'Feature importance bar chart: ' +
    explain.feature_importances.map((f) => `${f.feature} ${f.importance_pct}%`).join(', ') +
    '.';
  const horizonMax = Math.max(
    1,
    ...explain.mae_by_horizon.flatMap((h) => [h.model_mae_ugm3, h.persistence_mae_ugm3]),
  );
  const horizonSummary =
    'Mean absolute error by forecast horizon, model versus persistence: ' +
    explain.mae_by_horizon
      .map((h) => `${h.horizon_h} h ahead, model ${h.model_mae_ugm3} versus persistence ${h.persistence_mae_ugm3} µg/m³`)
      .join('; ') +
    '.';

  return (
    <div className="space-y-6">
      <div className="card p-5 sm:p-6">
        <div className="flex items-start gap-3">
          <span
            aria-hidden="true"
            className="w-8 h-8 rounded-lg bg-raised text-ink-2 flex items-center justify-center shrink-0"
          >
            <BrainCircuit className="w-4 h-4" />
          </span>
          <div className="min-w-0">
            <p className="eyebrow">Active ML pipeline</p>
            <p className="text-[15px] font-semibold text-ink tracking-tight mt-0.5">{explain.model_name}</p>
            <p className="text-sm text-muted mt-1 max-w-2xl">{explain.algorithm}</p>
            <p className="text-sm text-ink-2 mt-1 max-w-2xl">{provenanceText(explain)}</p>
          </div>
        </div>

        {isSynthetic && (
          <div
            role="note"
            className="mt-4 px-4 py-3 rounded-lg bg-raised border border-line text-sm text-ink flex items-start gap-2"
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-muted" aria-hidden="true" />
            <span>
              Real training data was unavailable, so these scores only measure how well the model fits its own
              formula. They say nothing about real-world accuracy.
            </span>
          </div>
        )}

        <dl className="mt-5 pt-5 border-t border-line grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-5">
          <Stat label="Hold-out R²" value={explain.r2_score} hint="Variance explained on unseen data" />
          <Stat label="Prediction error (MAE)" value={explain.mae_ugm3} unit="µg/m³" hint="Mean absolute error" />
          <Stat label="RMSE" value={explain.rmse_ugm3} unit="µg/m³" hint="Root mean squared error" />
        </dl>
      </div>

      <section className="card p-5 sm:p-6 space-y-5" aria-labelledby="baseline-heading">
        <div className="flex items-center gap-2">
          <Scale className="w-4 h-4 text-muted" aria-hidden="true" />
          <h3 id="baseline-heading" className="text-[15px] font-semibold text-ink tracking-tight">
            Model vs persistence baseline
          </h3>
        </div>
        <p className="text-sm text-muted max-w-3xl">
          Persistence assumes PM2.5 stays at the current reading. A useful forecaster has to beat it on the same{' '}
          <span className="num">{explain.test_samples.toLocaleString()}</span> held-out forecasts.
        </p>
        <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-5">
          <Stat label="Model MAE" value={explain.mae_ugm3} unit="µg/m³" hint={`R² ${explain.r2_score}`} />
          <Stat
            label="Persistence MAE"
            value={explain.baseline.mae_ugm3}
            unit="µg/m³"
            hint={`R² ${explain.baseline.r2_score}`}
          />
          <Stat
            label="Skill vs persistence"
            value={formatSkill(skill)}
            hint={skill > 0 ? 'Lower error than persistence' : 'No better than persistence'}
          />
        </dl>

        {explain.mae_by_horizon.length > 0 && (
          <div>
            <h4 className="text-sm font-medium text-ink mb-3">Error by forecast horizon</h4>
            <div role="img" aria-label={horizonSummary} className="space-y-3">
              {explain.mae_by_horizon.map((h) => (
                <div key={h.horizon_h} className="grid grid-cols-[3.5rem_1fr] items-center gap-3 text-xs">
                  <span className="num text-ink-2">{h.horizon_h} h</span>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <div className="flex-1 h-2 rounded-full bg-raised overflow-hidden">
                        <div
                          className="h-full rounded-full bg-accent"
                          style={{ width: `${(h.model_mae_ugm3 / horizonMax) * 100}%` }}
                        />
                      </div>
                      <span className="num w-12 text-right text-ink">{h.model_mae_ugm3}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="flex-1 h-2 rounded-full bg-raised overflow-hidden">
                        <div
                          className="h-full rounded-full bg-line-strong"
                          style={{ width: `${(h.persistence_mae_ugm3 / horizonMax) * 100}%` }}
                        />
                      </div>
                      <span className="num w-12 text-right text-muted">{h.persistence_mae_ugm3}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-3 flex flex-wrap gap-4 text-xs text-muted" aria-hidden="true">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-2 rounded-full bg-accent" /> Model MAE (µg/m³)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-2 rounded-full bg-line-strong" /> Persistence MAE (µg/m³)
              </span>
            </p>
            <DataTableDetails
              caption="Mean absolute error by forecast horizon"
              columns={['Horizon (h)', 'Model MAE (µg/m³)', 'Persistence MAE (µg/m³)']}
              rows={explain.mae_by_horizon.map((h) => [h.horizon_h, h.model_mae_ugm3, h.persistence_mae_ugm3])}
            />
          </div>
        )}

        <p className="text-xs text-muted leading-relaxed max-w-3xl">{explain.evaluation}</p>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 card p-5 sm:p-6 space-y-5" aria-labelledby="feature-importance-heading">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-muted" aria-hidden="true" />
            <h3 id="feature-importance-heading" className="text-[15px] font-semibold text-ink tracking-tight">
              ML feature importance (permutation, hold-out set)
            </h3>
          </div>
          <div role="img" aria-label={importanceSummary} className="space-y-3.5">
            {explain.feature_importances.map((f) => (
              <div key={f.feature} className="space-y-1.5">
                <div className="flex justify-between gap-3 text-sm">
                  <span className="text-ink-2 min-w-0 truncate">{f.feature}</span>
                  <span className="num font-medium text-ink">{f.importance_pct}%</span>
                </div>
                <div className="h-2 rounded-full bg-raised overflow-hidden">
                  <div
                    className="h-full rounded-full bg-accent"
                    style={{ width: `${Math.min(100, Math.max(2, f.importance_pct))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <DataTableDetails
            caption="Feature importance"
            columns={['Feature', 'Importance (%)']}
            rows={explain.feature_importances.map((f) => [f.feature, f.importance_pct])}
          />
        </section>

        <section className="lg:col-span-5 card p-5 sm:p-6 space-y-5" aria-labelledby="grounding-heading">
          <div className="flex items-center gap-2">
            <Sigma className="w-4 h-4 text-muted" aria-hidden="true" />
            <h3 id="grounding-heading" className="text-[15px] font-semibold text-ink tracking-tight">
              Physical & mathematical grounding
            </h3>
          </div>
          <div className="space-y-4">
            <div>
              <h4 className="text-sm font-medium text-ink mb-1.5">1. Forecast model formulation</h4>
              <code className="block font-mono text-xs bg-raised rounded-lg p-3 break-all text-ink-2 leading-relaxed">
                {explain.equations.dispersion}
              </code>
            </div>
            <div>
              <h4 className="text-sm font-medium text-ink mb-1.5">2. Indoor mass-balance differential solver</h4>
              <code className="block font-mono text-xs bg-raised rounded-lg p-3 break-all text-ink-2 leading-relaxed">
                {explain.equations.indoor_ode}
              </code>
            </div>
            <p className="text-sm text-ink-2 leading-relaxed">
              The forecaster learns a correction to persistence from historical PM2.5 and weather; the indoor solver
              turns that outdoor curve into indoor exposure for each household choice.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
};
