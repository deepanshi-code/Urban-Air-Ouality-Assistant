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
});
