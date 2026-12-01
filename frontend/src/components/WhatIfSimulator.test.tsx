import { describe, expect, it } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { WhatIfSimulator } from './WhatIfSimulator';
import {
  airDataFixture,
  expectNoA11yViolations,
  jsonResponse,
  mockFetch,
  profileFixture,
  requestBody,
  whatIfFixture,
} from '../test/helpers';

type Choices = Record<string, unknown>;

describe('WhatIfSimulator', () => {
  it('uses radio groups for each habit and re-runs the simulation on keyboard changes', async () => {
    const fetchMock = mockFetch({ 'POST /api/what-if': whatIfFixture });
    const user = userEvent.setup();
    const { container } = render(<WhatIfSimulator airData={airDataFixture} profile={profileFixture} />);

    expect(await screen.findByText('Removes 99% of PM2.5')).toBeInTheDocument();
    expect((requestBody(fetchMock, 0) as { choices: Choices }).choices).toMatchObject({
      purifier_mode: 'diy_box',
      window_habit: 'smart_window',
      cooking_fuel: 'gas',
    });

    const filtration = screen.getByRole('radiogroup', { name: 'Indoor filtration' });
    expect(within(filtration).getByRole('radio', { name: 'DIY MERV-13' })).toHaveAttribute('aria-checked', 'true');
    within(filtration).getByRole('radio', { name: 'DIY MERV-13' }).focus();
    await user.keyboard('{ArrowRight}');
    expect(within(filtration).getByRole('radio', { name: 'HEPA 13' })).toHaveAttribute('aria-checked', 'true');

    await waitFor(() => {
      const last = fetchMock.mock.calls.length - 1;
      expect((requestBody(fetchMock, last) as { choices: Choices }).choices.purifier_mode).toBe('hepa_13');
    });
    expect(screen.getAllByRole('radiogroup')).toHaveLength(5);
    await expectNoA11yViolations(container);
  });

  it('shows an error when the simulation fails', async () => {
    mockFetch({ 'POST /api/what-if': () => jsonResponse({ error: { code: 'bad', message: 'Invalid choices' } }, 422) });
    render(<WhatIfSimulator airData={airDataFixture} profile={{ ...profileFixture, has_purifier: true }} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid choices');
    expect(screen.getByRole('radio', { name: 'HEPA 13' })).toHaveAttribute('aria-checked', 'true');
  });
});
