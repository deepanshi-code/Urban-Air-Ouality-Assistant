import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CitySearch } from './CitySearch';
import { mockFetch } from '../test/helpers';

const cities = [
  { name: 'London', country: 'United Kingdom', region: 'England', lat: 51.5, lon: -0.12, preset: true },
  { name: 'London', country: 'Canada', region: 'Ontario', lat: 42.98, lon: -81.24, preset: false },
];

describe('CitySearch', () => {
  it('debounces typing into a single request and selects with the keyboard', async () => {
    const fetchMock = mockFetch({ 'GET /api/cities/search': { cities, presets: [] } });
    const onSelect = vi.fn();
    const user = userEvent.setup();
    render(<CitySearch onSelect={onSelect} />);

    const combo = screen.getByRole('combobox', { name: /search any city/i });
    await user.type(combo, 'London');

    await waitFor(() => expect(combo).toHaveAttribute('aria-expanded', 'true'));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain('q=London');
    expect(screen.getAllByRole('option')).toHaveLength(2);
    expect(screen.getByRole('status')).toHaveTextContent('2 cities found');

    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(combo).toHaveAttribute('aria-activedescendant', screen.getAllByRole('option')[1].id);
    await user.keyboard('{Enter}');

    expect(onSelect).toHaveBeenCalledWith({ name: 'London', country: 'Canada', lat: 42.98, lon: -81.24 });
    expect(combo).toHaveValue('');
    expect(combo).toHaveAttribute('aria-expanded', 'false');
  });

  it('closes the list on Escape', async () => {
    mockFetch({ 'GET /api/cities/search': { cities, presets: [] } });
    const user = userEvent.setup();
    render(<CitySearch onSelect={vi.fn()} />);
    const combo = screen.getByRole('combobox');

    await user.type(combo, 'Lon');
    await waitFor(() => expect(combo).toHaveAttribute('aria-expanded', 'true'));
    await user.keyboard('{Escape}');
    expect(combo).toHaveAttribute('aria-expanded', 'false');
  });
});
