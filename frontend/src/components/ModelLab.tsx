import React from 'react';
import { AlertTriangle, BrainCircuit, Cpu, ListChecks, Scale, Sigma } from 'lucide-react';
import type { BenchmarkSummary, MLExplainability } from '../types/air';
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

/** Share in [0, 1] as a percentage with one decimal, e.g. 0.628 -> "62.8%". */
function formatShare(share: number): string {
  return `${(Math.round(share * 1000) / 10).toFixed(1)}%`;
}

/** Signed µg/m³ with a true minus sign, e.g. -13.61 -> "−13.6", 2.1 -> "+2.1". */
function formatBias(bias: number): string {
  const rounded = Math.round(bias * 10) / 10;
  if (rounded === 0) return '0.0';
  return `${rounded < 0 ? '−' : '+'}${Math.abs(rounded).toFixed(1)}`;
}

const cellClass = 'px-3 py-1.5';
const headClass = `${cellClass} font-semibold`;

const BenchmarkTables: React.FC<{ benchmark: BenchmarkSummary; testSamples: number }> = ({ benchmark, testSamples }) => (
  <section className="card p-5 sm:p-6 space-y-5" aria-labelledby="benchmark-heading">
    <div className="flex items-center gap-2">
      <ListChecks className="w-4 h-4 text-muted" aria-hidden="true" />
      <h3 id="benchmark-heading" className="text-[15px] font-semibold text-ink tracking-tight">
        Benchmark against simple baselines
      </h3>
    </div>
    <p className="text-sm text-muted max-w-3xl">
      Every method forecasts the same <span className="num">{testSamples.toLocaleString()}</span> held-out hours. Lower
      error is better. AQI category accuracy is the share of forecasts that land in the observed US-EPA band, which is
      what people act on. Best baseline overall: {benchmark.best_baseline} (model skill{' '}
      <span className="num">{formatSkill(benchmark.skill_vs_best_baseline)}</span>).
    </p>

    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full text-left text-xs num">
        <caption className="sr-only">Model and baselines on the test window</caption>
        <thead className="bg-raised text-muted">
          <tr>
            <th scope="col" className={headClass}>
              Method
            </th>
            <th scope="col" className={`${headClass} text-right`}>
              MAE (µg/m³)
            </th>
            <th scope="col" className={`${headClass} text-right`}>
              Bias (µg/m³)
            </th>
            <th scope="col" className={`${headClass} text-right`}>
              Correct AQI category
            </th>
          </tr>
        </thead>
        <tbody>
          {benchmark.methods.map((m) => {
            const served = m.key === 'model';
            return (
              <tr key={m.key} className={`border-t border-line ${served ? 'bg-raised/60' : ''}`}>
                <th scope="row" className={`${cellClass} ${served ? 'font-semibold text-ink' : 'font-medium text-ink-2'}`}>
                  {m.label}
                </th>
                <td className={`${cellClass} text-right`}>{m.mae_ugm3.toFixed(2)}</td>
                <td className={`${cellClass} text-right`}>{formatBias(m.bias_ugm3)}</td>
                <td className={`${cellClass} text-right`}>{formatShare(m.aqi_category_accuracy)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>

    <div>
      <h4 className="text-sm font-medium text-ink mb-3">Skill by forecast horizon</h4>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full text-left text-xs num">
          <caption className="sr-only">Model skill by forecast horizon</caption>
          <thead className="bg-raised text-muted">
            <tr>
              <th scope="col" className={headClass}>
                Horizon
              </th>
              <th scope="col" className={`${headClass} text-right`}>
                Weight on model
              </th>
              <th scope="col" className={`${headClass} text-right`}>
                Model MAE
              </th>
              <th scope="col" className={`${headClass} text-right`}>
                Skill vs persistence
              </th>
              <th scope="col" className={headClass}>
                Best baseline
              </th>
              <th scope="col" className={`${headClass} text-right`}>
                Skill vs best baseline
              </th>
            </tr>
          </thead>
          <tbody>
            {benchmark.horizons.map((h) => (
              <tr key={h.horizon_h} className="border-t border-line">
                <th scope="row" className={`${cellClass} font-medium text-ink-2`}>
                  {h.horizon_h} h
                </th>
                <td className={`${cellClass} text-right`}>{h.blend_weight.toFixed(2)}</td>
                <td className={`${cellClass} text-right`}>{h.model_mae_ugm3.toFixed(2)}</td>
                <td className={`${cellClass} text-right`}>{formatSkill(h.skill_vs_persistence)}</td>
                <td className={`${cellClass} text-ink-2`}>
                  {h.best_baseline} (<span className="num">{h.best_baseline_mae_ugm3.toFixed(2)}</span>)
                </td>
                <td className={`${cellClass} text-right`}>{formatSkill(h.skill_vs_best_baseline)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>

    <p className="text-xs text-muted leading-relaxed max-w-3xl">{benchmark.blend_note}</p>
  </section>
);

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

      {explain.benchmark && <BenchmarkTables benchmark={explain.benchmark} testSamples={explain.test_samples} />}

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
