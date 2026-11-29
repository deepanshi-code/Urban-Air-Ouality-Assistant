import { describe, expect, it } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from './App';
import {
  airDataFixture,
  expectNoA11yViolations,
  healthFixture,
  jsonResponse,
  mlFixture,
  mockFetch,
  profileFixture,
  recsFixture,
  requestBody,
  trackerFixture,
  whatIfFixture,
} from './test/helpers';

function mockBackend(overrides: Record<string, unknown> = {}) {
  return mockFetch({
    'GET /api/profile': profileFixture,
    'GET /api/tracker': trackerFixture,
    'GET /api/ml/explain': mlFixture,
    'GET /api/health': healthFixture,
    'GET /api/air-quality': airDataFixture,
    'POST /api/recommendations': recsFixture,
    'GET /api/community/reports': { reports: [] },
    'POST /api/what-if': whatIfFixture,
    ...overrides,
  });
}

async function renderLoaded() {
  const user = userEvent.setup();
  const utils = render(<App />);
  await screen.findByRole('heading', { name: 'Air quality right now' });
  return { user, ...utils };
}

describe('App', () => {
  it('renders landmarks, a single h1 and a skip link', async () => {
    mockBackend();
    await renderLoaded();

    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.getByRole('banner')).toBeInTheDocument();
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');
    expect(screen.getByRole('contentinfo')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Dashboard sections' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute('href', '#main-content');
  });

  it('announces the loaded city AQI with category text and shows the Gemini badge', async () => {
    mockBackend();
    await renderLoaded();

    const main = screen.getByRole('main');
    expect(within(main).getAllByRole('status')[0]).toHaveTextContent(
      'Showing New Delhi, India. AQI 212, Very Unhealthy.',
    );
    expect(screen.getByTestId('engine-badge')).toHaveTextContent('Gemini');
  });

  it('posts only the location (not air data) when fetching recommendations', async () => {
    const fetchMock = mockBackend();
    await renderLoaded();

    const idx = fetchMock.mock.calls.findIndex(([url]) => String(url) === '/api/recommendations');
    expect(requestBody(fetchMock, idx)).toEqual({
      location: { city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' },
      profile: profileFixture,
    });
  });

  it('switches tabs with the keyboard and lazy-loads the panel', async () => {
    mockBackend();
    const { user } = await renderLoaded();

    const overviewTab = screen.getByRole('tab', { name: 'Overview' });
    overviewTab.focus();
    await user.keyboard('{ArrowRight}');

    const assistantTab = screen.getByRole('tab', { name: 'GenAI Assistant' });
    expect(assistantTab).toHaveFocus();
    expect(assistantTab).toHaveAttribute('aria-selected', 'true');

    const panel = screen.getByRole('tabpanel', { name: 'GenAI Assistant' });
    expect(panel).toHaveAttribute('id', assistantTab.getAttribute('aria-controls'));
    expect(await within(panel).findByRole('log', { name: 'Conversation' })).toBeInTheDocument();
  });

  it('opens the simulator tab and runs a what-if with the location payload', async () => {
    const fetchMock = mockBackend();
    const { user } = await renderLoaded();

    await user.click(screen.getByRole('tab', { name: 'Choice Simulator' }));

    expect(await screen.findByRole('img', { name: /indoor versus outdoor/i })).toBeInTheDocument();
    const idx = fetchMock.mock.calls.findIndex(([url]) => String(url) === '/api/what-if');
    const body = requestBody(fetchMock, idx) as { location: unknown; choices: Record<string, unknown> };
    expect(body.location).toEqual({ city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' });
    expect(body.choices).toMatchObject({ home_type: 'apartment', outdoor_hours: 2 });
  });

  it('shows an accessible alert with a friendly message when rate limited', async () => {
    mockBackend({
      'GET /api/air-quality': () => jsonResponse({ error: { code: 'rate_limited', message: 'nope' } }, 429),
    });
    render(<App />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/too many requests/i);
    expect(within(alert).getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('opens the profile dialog from the header and restores focus on close', async () => {
    mockBackend();
    const { user } = await renderLoaded();
    const trigger = screen.getByRole('button', { name: /household settings/i });

    await user.click(trigger);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');

    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it('has no axe violations on the overview', async () => {
    mockBackend();
    const { container } = await renderLoaded();
    await expectNoA11yViolations(container);
  });

  it('has no axe violations on the community and routines tabs', async () => {
    mockBackend();
    const { user, container } = await renderLoaded();

    await user.click(screen.getByRole('tab', { name: 'Community & Tracker' }));
    await screen.findByRole('heading', { name: /community smog pulse/i });
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole('tab', { name: 'Routines & Swaps' }));
    await screen.findByRole('heading', { name: /tailored routines/i });
    await expectNoA11yViolations(container);
  });
});
