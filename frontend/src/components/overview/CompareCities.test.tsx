import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CompareCities } from './CompareCities';
import { compareFixture, expectNoA11yViolations, jsonResponse, mockFetch } from '../../test/helpers';

function setup(currentCity = 'New Delhi') {
  const onSelectCity = vi.fn<(name: string) => void>();
  const user = userEvent.setup();
  const utils = render(<CompareCities currentCity={currentCity} onSelectCity={onSelectCity} />);
  return { onSelectCity, user, ...utils };
}

async function rows() {
  const list = await screen.findByRole('list');
  return within(list).getAllByRole('button');
}

describe('CompareCities', () => {
  it('lists cities cleanest first with AQI, category, bar and safe window', async () => {
    const fetchMock = mockFetch({ 'GET /api/compare': compareFixture });
    const { container } = setup();

    const buttons = await rows();
    expect(buttons.map((b) => b.textContent)).toEqual([
      expect.stringContaining('London'),
      expect.stringContaining('New Delhi'),
      expect.stringContaining('Lahore'),
    ]);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/compare');

    const lahore = buttons[2];
    expect(within(lahore).getByText('320')).toHaveClass('text-aqi-hazard');
    expect(within(lahore).getByText('Hazardous')).toBeInTheDocument();
    expect(within(lahore).getByText('Safe window 14:00–15:00')).toBeInTheDocument();
    const bar = lahore.querySelector('.bg-aqi-hazard') as HTMLElement;
    expect(bar.style.width).toBe('64%');
    expect((buttons[0].querySelector('.bg-aqi-good') as HTMLElement).style.width).toBe('8.4%');

    expect(screen.getByText(/Cleanest: London · Most polluted: Lahore/)).toBeInTheDocument();
    expect(container.querySelector('.animate-pulse')).toBeNull();
  });

  it('highlights the current city case-insensitively', async () => {
    mockFetch({ 'GET /api/compare': compareFixture });
    setup('new delhi');
    const [london, delhi] = await rows();
    expect(delhi).toHaveAttribute('aria-current', 'true');
    expect(within(delhi).getByText('Current city')).toBeInTheDocument();
    expect(london).not.toHaveAttribute('aria-current');
  });

  it('switches the app to the clicked city', async () => {
    mockFetch({ 'GET /api/compare': compareFixture });
    const { user, onSelectCity } = setup();
    await rows();
    await user.click(screen.getByRole('button', { name: /lahore/i }));
    expect(onSelectCity).toHaveBeenCalledWith('Lahore');
  });

  it('offers the comparison as a data table', async () => {
    mockFetch({ 'GET /api/compare': compareFixture });
    setup();
    const table = await screen.findByRole('table', { name: 'US AQI by city, cleanest first' });
    const bodyRows = within(table).getAllByRole('row').slice(1);
    expect(bodyRows).toHaveLength(3);
    expect(within(bodyRows[1]).getByRole('rowheader')).toHaveTextContent('New Delhi');
    expect(bodyRows[1]).toHaveTextContent('20:00 (AQI 260)');
  });

  it('shows skeletons while loading', () => {
    mockFetch({ 'GET /api/compare': () => new Promise<Response>(() => undefined) });
    const { container } = setup();
    expect(container.querySelectorAll('.animate-pulse')).toHaveLength(4);
    expect(screen.getByRole('region', { name: 'Compare winter hotspots' })).toHaveAttribute('aria-busy', 'true');
  });

  it('shows an empty state', async () => {
    mockFetch({ 'GET /api/compare': { cities: [], cleanest: '', most_polluted: '' } });
    setup();
    expect(await screen.findByText(/no comparison data/i)).toBeInTheDocument();
  });

  it('shows an error with a working retry', async () => {
    let fail = true;
    mockFetch({
      'GET /api/compare': () => (fail ? jsonResponse({ error: { code: 'x', message: 'Upstream timeout' } }, 504) : jsonResponse(compareFixture)),
    });
    const { user } = setup();
    const alert = await screen.findByRole('alert');
    fail = false;
    await user.click(within(alert).getByRole('button', { name: 'Retry' }));
    expect(await rows()).toHaveLength(3);
  });

  it('has no axe violations', async () => {
    mockFetch({ 'GET /api/compare': compareFixture });
    const { container } = setup();
    await rows();
    await expectNoA11yViolations(container);
  });
});
