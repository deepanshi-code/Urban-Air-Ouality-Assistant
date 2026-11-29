import React from 'react';
import { BrainCircuit, Cpu, Sigma } from 'lucide-react';
import type { MLExplainability } from '../types/air';
import { DataTableDetails } from './DataTableDetails';
import { Stat } from './ui';

interface ModelLabProps {
  explain: MLExplainability | null;
}

export const ModelLab: React.FC<ModelLabProps> = ({ explain }) => {
  if (!explain) {
    return (
      <div role="status" className="card p-8 text-center text-sm text-muted">
        Loading scikit-learn model telemetry...
      </div>
    );
  }

  const importanceSummary =
    'Feature importance bar chart: ' +
    explain.feature_importances.map((f) => `${f.feature} ${f.importance_pct}%`).join(', ') +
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
            <p className="text-sm text-muted mt-1 max-w-2xl">
              {explain.algorithm} trained on <span className="num">{explain.training_samples.toLocaleString()}</span>{' '}
              atmospheric winter-inversion boundary-layer observations.
            </p>
          </div>
        </div>

        <dl className="mt-5 pt-5 border-t border-line grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-5">
          <Stat label="Holdout test R²" value={explain.r2_score} hint="Explained atmospheric variance" />
          <Stat label="Prediction error (MAE)" value={explain.mae_ugm3} unit="µg/m³" hint="Mean absolute error" />
          <Stat label="RMSE" value={explain.rmse_ugm3} unit="µg/m³" hint="Root mean squared error" />
        </dl>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 card p-5 sm:p-6 space-y-5" aria-labelledby="feature-importance-heading">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-muted" aria-hidden="true" />
            <h3 id="feature-importance-heading" className="text-[15px] font-semibold text-ink tracking-tight">
              ML feature importance (winter smog forecasting)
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
                    style={{ width: `${Math.min(100, Math.max(4, f.importance_pct * 2.1))}%` }}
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
              <h4 className="text-sm font-medium text-ink mb-1.5">1. Boundary-layer smog dispersion</h4>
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
              By coupling live Open-Meteo telemetry with gradient-boosted inversion prediction and
              indoor air-exchange physics, every family choice produces transparent, verifiable health
              and emissions math rather than generic tips.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
};
