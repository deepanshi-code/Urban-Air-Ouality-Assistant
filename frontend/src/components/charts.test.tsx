import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { ForecastChart, summariseForecast } from './ForecastChart';
import { SimulatorChart, summariseSimulation } from './SimulatorChart';
import { ModelLab } from './ModelLab';
import { airDataFixture, expectNoA11yViolations, mlFixture, whatIfFixture } from '../test/helpers';

const trajectory = airDataFixture.ml_forecast.trajectory;

describe('ForecastChart', () => {
  it('exposes an accessible name and data summary', () => {
    render(<ForecastChart trajectory={trajectory} safeWindowLabel="22:00–23:00" />);
    const chart = screen.getByRole('img', { name: /24-hour predicted aqi forecast/i });
    expect(chart).toHaveAccessibleName(/peak of 210 \(Very Unhealthy\) at 20:00/);
    expect(chart).toHaveAccessibleName(/safest ventilation window: 22:00–23:00/i);
  });

  it('offers a data table alternative with category text', () => {
    render(<ForecastChart trajectory={trajectory} safeWindowLabel="22:00–23:00" />);
    const table = screen.getByRole('table', { name: 'Hourly AQI forecast', hidden: true });
    expect(within(table).getAllByRole('row', { hidden: true })).toHaveLength(trajectory.length + 1);
    expect(within(table).getByText('Unhealthy for Sensitive Groups')).toBeInTheDocument();
  });

  it('renders nothing for empty data', () => {
    const { container } = render(<ForecastChart trajectory={[]} safeWindowLabel="" />);
    expect(container).toBeEmptyDOMElement();
    expect(summariseForecast([], '')).toMatch(/no forecast/i);
  });

  it('has no axe violations', async () => {
    const { container } = render(<ForecastChart trajectory={trajectory} safeWindowLabel="22:00–23:00" />);
    await expectNoA11yViolations(container);
  });
});

describe('SimulatorChart', () => {
  it('summarises peak outdoor and average indoor levels', () => {
    render(<SimulatorChart points={whatIfFixture.hourly_comparison} />);
    const chart = screen.getByRole('img', { name: /indoor versus outdoor pm2\.5/i });
    expect(chart).toHaveAccessibleName(/peaks at 170 µg\/m³ at 19:00/);
    expect(chart).toHaveAccessibleName(/88\.3 µg\/m³ at baseline and 29 µg\/m³ with your choices/);
    expect(summariseSimulation([])).toMatch(/no simulation/i);
  });

  it('has no axe violations', async () => {
    const { container } = render(<SimulatorChart points={whatIfFixture.hourly_comparison} />);
    await expectNoA11yViolations(container);
  });
});

describe('ModelLab', () => {
  it('describes the feature-importance bars', () => {
    render(<ModelLab explain={mlFixture} />);
    expect(screen.getByRole('img', { name: /feature importance bar chart: wind speed 35%, humidity 20%/i })).toBeInTheDocument();
  });

  it('announces loading state', () => {
    render(<ModelLab explain={null} />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading/i);
  });

  it('has no axe violations', async () => {
    const { container } = render(<ModelLab explain={mlFixture} />);
    await expectNoA11yViolations(container);
  });

  it('states the real-data provenance', () => {
    render(<ModelLab explain={mlFixture} />);
    expect(
      screen.getByText('Trained on 4,320 hourly observations from Open-Meteo for 2 cities, 2026-09-02 to 2026-11-30.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
  });

  it('compares the model with persistence and reports skill', () => {
    render(<ModelLab explain={mlFixture} />);
    const section = screen.getByRole('region', { name: /model vs persistence baseline/i });
    expect(within(section).getByText('Persistence MAE')).toBeInTheDocument();
    expect(within(section).getByText('11')).toBeInTheDocument();
    expect(within(section).getByText('25.5%')).toBeInTheDocument();
    expect(within(section).getByText('Lower error than persistence')).toBeInTheDocument();
    expect(
      within(section).getByRole('img', {
        name: /1 h ahead, model 5.1 versus persistence 3.2 µg\/m³; 24 h ahead, model 9.4 versus persistence 12.6/i,
      }),
    ).toBeInTheDocument();
    const table = within(section).getByRole('table', { name: /mean absolute error by forecast horizon/i });
    expect(within(table).getAllByRole('row')).toHaveLength(3);
  });

  it('flags synthetic fallback data honestly', async () => {
    const synthetic = {
      ...mlFixture,
      data_source: 'synthetic' as const,
      training_data: { cities: [], date_range: null, hours: 0, rows: 0 },
      skill_vs_persistence: -0.123,
      mae_by_horizon: [],
    };
    const { container } = render(<ModelLab explain={synthetic} />);
    expect(screen.getByRole('note')).toHaveTextContent(/only measure how well the model fits its own formula/i);
    expect(screen.getByText(/12,000 synthetic samples/)).toBeInTheDocument();
    expect(screen.getByText('−12.3%')).toBeInTheDocument();
    expect(screen.getByText('No better than persistence')).toBeInTheDocument();
    expect(screen.queryByText('Error by forecast horizon')).not.toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it('uses the singular for one city', () => {
    const oneCity = { ...mlFixture, training_data: { ...mlFixture.training_data, cities: ['London'] } };
    render(<ModelLab explain={oneCity} />);
    expect(screen.getByText(/from Open-Meteo for 1 city,/)).toBeInTheDocument();
  });
});
