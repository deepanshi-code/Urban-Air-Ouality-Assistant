import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from './App';
import {
  airDataFixture,
  briefingFixture,
  compareFixture,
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
import { planFixture } from './test/planFixture';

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
    'POST /api/briefing': briefingFixture,
    'POST /api/plan': planFixture,
    'GET /api/compare': compareFixture,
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

  it('shows the AI briefing first and the city comparison on the overview', async () => {
    const fetchMock = mockBackend();
    await renderLoaded();

    const briefing = screen.getByRole('region', { name: 'Today’s briefing' });
    expect(await within(briefing).findByText(briefingFixture.headline)).toBeInTheDocument();
    const overview = screen.getByRole('tabpanel', { name: 'Overview' });
    expect(overview.querySelector('section')).toBe(briefing);

    const idx = fetchMock.mock.calls.findIndex(([url]) => String(url) === '/api/briefing');
    expect(requestBody(fetchMock, idx)).toMatchObject({ language: 'en', profile: profileFixture });

    const compare = screen.getByRole('region', { name: 'Compare winter hotspots' });
    expect(await within(compare).findByRole('button', { name: /new delhi/i })).toHaveAttribute('aria-current', 'true');
  });

  it('switches city from the comparison card', async () => {
    const lahore = { ...airDataFixture, location: { ...airDataFixture.location, name: 'Lahore', country: 'Pakistan' } };
    const fetchMock = mockBackend({
      'GET /api/air-quality': (_init: RequestInit | undefined, url: URL) =>
        jsonResponse(url.searchParams.get('city') === 'Lahore' ? lahore : airDataFixture),
    });
    const { user } = await renderLoaded();

    const compare = screen.getByRole('region', { name: 'Compare winter hotspots' });
    await user.click(await within(compare).findByRole('button', { name: /lahore/i }));

    const main = screen.getByRole('main');
    await waitFor(() => expect(within(main).getAllByRole('status')[0]).toHaveTextContent('Showing Lahore, Pakistan.'));
    expect(fetchMock.mock.calls.some(([url]) => String(url) === '/api/air-quality?city=Lahore')).toBe(true);
    expect(screen.getByRole('button', { name: 'Lahore', pressed: true })).toBeInTheDocument();
  });

  it('toggles the theme on the root element', async () => {
    mockBackend();
    const { user } = await renderLoaded();
    const root = document.documentElement;
    const initiallyDark = root.classList.contains('dark');

    await user.click(screen.getByRole('button', { name: /switch to (dark|light) theme/i }));

    expect(root.classList.contains('dark')).toBe(!initiallyDark);
    expect(root.classList.contains('light')).toBe(initiallyDark);
  });

  it('logs a suggestion to the tracker and reflects it as pressed', async () => {
    const fetchMock = mockBackend({
      'POST /api/tracker': { ...trackerFixture, today_completed_ids: ['hepa'] },
    });
    const { user } = await renderLoaded();

    const action = screen.getByRole('button', { name: /bedroom hepa/i });
    expect(action).toHaveAttribute('aria-pressed', 'false');
    await user.click(action);

    await waitFor(() => expect(action).toHaveAttribute('aria-pressed', 'true'));
    const idx = fetchMock.mock.calls.findIndex(([url, init]) => String(url) === '/api/tracker' && init?.method === 'POST');
    expect(requestBody(fetchMock, idx)).toMatchObject({ action_id: 'hepa', city: 'New Delhi' });
  });

  it('reports tracker failures in an alert', async () => {
    mockBackend({ 'POST /api/tracker': () => jsonResponse({}, 500) });
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: /bedroom hepa/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/server ran into a problem/i);
  });

  it('retries a failed city load from the alert', async () => {
    let fail = true;
    mockBackend({
      'GET /api/air-quality': () => (fail ? jsonResponse({}, 503) : jsonResponse(airDataFixture)),
    });
    const user = userEvent.setup();
    render(<App />);

    const alert = await screen.findByRole('alert');
    fail = false;
    await user.click(within(alert).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { name: 'Air quality right now' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('uses the browser location and explains when it is unavailable', async () => {
    const fetchMock = mockBackend();
    const { user } = await renderLoaded();
    const button = screen.getByRole('button', { name: 'Use my current location' });

    vi.stubGlobal('navigator', { ...navigator, geolocation: undefined });
    await user.click(button);
    expect(await screen.findByRole('alert')).toHaveTextContent(/not supported/i);

    const getCurrentPosition = vi.fn((ok: PositionCallback) =>
      ok({ coords: { latitude: 31.5, longitude: 74.3 } } as GeolocationPosition),
    );
    vi.stubGlobal('navigator', { ...navigator, geolocation: { getCurrentPosition } });
    await user.click(button);
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).includes('lat=31.5&lon=74.3'))).toBe(true),
    );

    const denied = vi.fn((_ok: PositionCallback, fail?: PositionErrorCallback | null) =>
      fail?.({ code: 1 } as GeolocationPositionError),
    );
    vi.stubGlobal('navigator', { ...navigator, geolocation: { getCurrentPosition: denied } });
    await user.click(button);
    expect(await screen.findByRole('alert')).toHaveTextContent(/permission denied/i);
  });

  it('invites first-time visitors to set up their household, and remembers dismissal', async () => {
    mockBackend();
    const { user, unmount } = await renderLoaded();
    const prompt = screen.getByRole('region', { name: 'Make the advice fit your home' });

    await user.click(within(prompt).getByRole('button', { name: 'Set up household' }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');

    await user.click(screen.getByRole('button', { name: 'Dismiss household setup prompt' }));
    expect(screen.queryByRole('region', { name: 'Make the advice fit your home' })).toBeNull();
    unmount();

    mockBackend();
    await renderLoaded();
    expect(screen.queryByRole('region', { name: 'Make the advice fit your home' })).toBeNull();
  });

  it('hides the setup prompt once the household is saved', async () => {
    mockBackend({ 'POST /api/profile': profileFixture });
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: 'Set up household' }));
    await user.click(screen.getByRole('button', { name: /save & tailor plan/i }));
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Make the advice fit your home' })).toBeNull());
  });

  it('saves the profile and refreshes recommendations with it', async () => {
    const saved = { ...profileFixture, household_name: 'Renamed Family' };
    const fetchMock = mockBackend({ 'POST /api/profile': saved });
    const { user } = await renderLoaded();

    await user.click(screen.getByRole('button', { name: /household settings/i }));
    await user.click(screen.getByRole('button', { name: /save & tailor plan/i }));

    await waitFor(() => expect(screen.getByText('Tailored for Renamed Family')).toBeInTheDocument());
    const recCalls = fetchMock.mock.calls.filter(([url]) => String(url) === '/api/recommendations');
    expect(recCalls).toHaveLength(2);
    expect(JSON.parse(String(recCalls[1][1]?.body))).toMatchObject({ profile: saved });
  });

  it('falls back to defaults when start-up requests fail and still loads the city', async () => {
    mockBackend({
      'GET /api/profile': () => jsonResponse({}, 500),
      'GET /api/tracker': () => jsonResponse({}, 500),
      'GET /api/ml/explain': () => jsonResponse({}, 500),
      'GET /api/health': () => jsonResponse({}, 500),
    });
    const { user } = await renderLoaded();
    expect(screen.getByText('Tailored for Your household')).toBeInTheDocument();
    expect(screen.getByTestId('engine-badge')).toHaveTextContent('Local AI');

    await user.click(screen.getByRole('tab', { name: 'AI Model Lab' }));
    expect(await screen.findByText(/loading scikit-learn model telemetry/i)).toBeInTheDocument();
  });

  it('opens the assistant from the overview with the persisted language', async () => {
    window.localStorage.setItem('uaqa-language', 'hi');
    mockBackend();
    const { user } = await renderLoaded();
    await user.click(screen.getByRole('button', { name: /ask the assistant/i }));
    const group = await screen.findByRole('radiogroup', { name: 'Answer language' });
    expect(within(group).getByRole('radio', { name: 'हिंदी' })).toHaveAttribute('aria-checked', 'true');
  });
});
