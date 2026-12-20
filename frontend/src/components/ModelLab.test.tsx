import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ModelLab } from './ModelLab';
import { expectNoA11yViolations, mlFixture } from '../test/helpers';

describe('ModelLab benchmark', () => {
  it('compares the served model with every baseline', () => {
    render(<ModelLab explain={mlFixture} />);
    const section = screen.getByRole('region', { name: 'Benchmark against simple baselines' });
    const table = within(section).getByRole('table', { name: 'Model and baselines on the test window' });
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(4); // header + 3 methods
    const model = within(table).getByRole('rowheader', { name: 'Model (blended with persistence, served)' }).closest('tr');
    expect(model).not.toBeNull();
    const cells = within(model as HTMLElement).getAllByRole('cell').map((c) => c.textContent);
    expect(cells).toEqual(['8.20', '−1.4', '62.8%']);
    const persistence = within(table).getByRole('rowheader', { name: 'Persistence' }).closest('tr') as HTMLElement;
    expect(within(persistence).getAllByRole('cell').map((c) => c.textContent)).toEqual(['11.00', '0.0', '54.4%']);
    const seasonal = within(table).getByRole('rowheader', { name: /seasonal naive/i }).closest('tr') as HTMLElement;
    expect(within(seasonal).getAllByRole('cell')[1]).toHaveTextContent('+2.5');
    expect(section).toHaveTextContent('Best baseline overall: Seasonal naive (24 h earlier) (model skill 21.9%)');
  });

  it('reports skill and blend weight per horizon, including where the model loses', () => {
    render(<ModelLab explain={mlFixture} />);
    const table = screen.getByRole('table', { name: 'Model skill by forecast horizon' });
    const day = within(table).getByRole('rowheader', { name: '24 h' }).closest('tr') as HTMLElement;
    expect(within(day).getAllByRole('cell').map((c) => c.textContent)).toEqual([
      '0.70',
      '9.40',
      '25.4%',
      'Seasonal naive (24 h earlier) (9.00)',
      '−4.4%',
    ]);
    expect(screen.getByText(/w_k × gradient boosting/)).toBeInTheDocument();
  });

  it('hides the benchmark when none is available', () => {
    render(<ModelLab explain={{ ...mlFixture, data_source: 'synthetic', benchmark: null }} />);
    expect(screen.queryByRole('region', { name: 'Benchmark against simple baselines' })).not.toBeInTheDocument();
  });

  it('has no axe violations with the benchmark tables', async () => {
    const { container } = render(<ModelLab explain={mlFixture} />);
    await expectNoA11yViolations(container);
  });
});
