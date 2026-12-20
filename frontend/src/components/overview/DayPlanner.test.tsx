import { describe, expect, it } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DayPlanner } from './DayPlanner';
import { toPlanRequest, DEFAULT_SELECTION } from './planActivities';
import type { PlanActivityRequest } from '../../types/air';
import { airDataFixture, expectNoA11yViolations, jsonResponse, mockFetch, profileFixture, requestBody } from '../../test/helpers';
import { emptyPlanFixture, planFixture } from '../../test/planFixture';

function renderPlanner() {
  return render(<DayPlanner location={airDataFixture.location} profile={profileFixture} />);
}

function sentActivities(fetchMock: ReturnType<typeof mockFetch>, call: number): PlanActivityRequest[] {
  return (requestBody(fetchMock, call) as { activities: PlanActivityRequest[] }).activities;
}

describe('toPlanRequest', () => {
  it('sends every activity with its enabled flag and a window only when one is chosen', () => {
    expect(toPlanRequest({ ...DEFAULT_SELECTION, cooking: { enabled: true, time: 'evening' } })).toEqual([
      { id: 'school_run', enabled: false },
      { id: 'exercise', enabled: true },
      { id: 'errands', enabled: true },
      { id: 'ventilate', enabled: true },
      { id: 'cooking', enabled: true, window: [18, 22] },
    ]);
  });
});

describe('DayPlanner', () => {
  it('shows a skeleton, then the schedule, savings and total', async () => {
    const fetchMock = mockFetch({ 'POST /api/plan': planFixture });
    const { container } = renderPlanner();

    const section = screen.getByRole('region', { name: 'Plan your day' });
    expect(section).toHaveAttribute('aria-busy', 'true');
    expect(within(section).getByRole('status')).toHaveTextContent('Planning your day…');
    expect(container.querySelector('.animate-pulse')).not.toBeNull();

    const schedule = await screen.findByRole('list', { name: 'Recommended schedule' });
    expect(section).toHaveAttribute('aria-busy', 'false');
    const rows = within(schedule).getAllByRole('listitem');
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByRole('heading', { name: 'Outdoor exercise' })).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent('Recommended time: 15:00–16:00 tomorrow');
    expect(within(rows[0]).getByText(/AQI/)).toHaveTextContent('AQI 95 · Moderate');
    expect(within(rows[0]).getByText('67% less smoke than at 20:00')).toBeInTheDocument();
    expect(within(rows[0]).getByText(planFixture.activities[0].tip)).toBeInTheDocument();
    // Zero saving and an unavoidable overlap are explained in words.
    expect(within(rows[1]).getByText(/any time works/)).toBeInTheDocument();
    expect(within(rows[1]).getByText(/Overlaps another activity/)).toBeInTheDocument();

    expect(section).toHaveTextContent('65% less smoke breathed across these activities than at their worst times');
    expect(section).toHaveTextContent('54.5 vs 155 µg PM2.5, modelled');
    expect(within(section).getByText('Assumption', { selector: '.badge' })).toBeInTheDocument();

    expect(sentActivities(fetchMock, 0)).toEqual(toPlanRequest(DEFAULT_SELECTION));
  });

  it('gives the 24-hour timeline a text alternative and does not rely on colour', async () => {
    mockFetch({ 'POST /api/plan': planFixture });
    renderPlanner();
    await screen.findByRole('list', { name: 'Recommended schedule' });

    const strip = screen.getByTestId('plan-timeline-strip');
    expect(strip.querySelector('ol')).toHaveAttribute('aria-hidden', 'true');
    expect(strip.querySelectorAll('li')).toHaveLength(24);
    // Each cell prints its AQI number, and scheduled cells are outlined.
    expect(strip.querySelectorAll('li')[0]).toHaveTextContent('18:00210');
    expect(strip.querySelectorAll('li.border-accent')).toHaveLength(2);

    const table = screen.getByRole('table', { name: 'Hour-by-hour forecast AQI and scheduled activities' });
    const tableRows = within(table).getAllByRole('row');
    expect(tableRows).toHaveLength(25);
    expect(within(table).getByRole('row', { name: /15:00 95 Moderate Outdoor exercise/ })).toBeInTheDocument();
    expect(within(table).getByRole('row', { name: /18:00 210 Very Unhealthy —/ })).toBeInTheDocument();
  });

  it('toggling an activity sends the updated payload', async () => {
    const fetchMock = mockFetch({ 'POST /api/plan': planFixture });
    const user = userEvent.setup();
    renderPlanner();
    await screen.findByRole('list', { name: 'Recommended schedule' });

    const group = screen.getByRole('group', { name: 'Activities to plan' });
    const exercise = within(group).getByRole('button', { name: 'Outdoor exercise' });
    expect(exercise).toHaveAttribute('aria-pressed', 'true');
    await user.click(exercise);
    expect(exercise).toHaveAttribute('aria-pressed', 'false');
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(sentActivities(fetchMock, 1).find((a) => a.id === 'exercise')).toEqual({ id: 'exercise', enabled: false });
    // Its preferred-time select disappears with it.
    expect(screen.queryByRole('combobox', { name: 'Preferred time for Outdoor exercise' })).toBeNull();

    await user.click(within(group).getByRole('button', { name: 'School run' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(sentActivities(fetchMock, 2).find((a) => a.id === 'school_run')).toEqual({ id: 'school_run', enabled: true });
  });

  it('a preferred time sends that window', async () => {
    const fetchMock = mockFetch({ 'POST /api/plan': planFixture });
    const user = userEvent.setup();
    renderPlanner();
    await screen.findByRole('list', { name: 'Recommended schedule' });

    const select = screen.getByRole('combobox', { name: 'Preferred time for Outdoor exercise' });
    expect(select).toHaveDisplayValue('Usual (06:00–21:00)');
    await user.selectOptions(select, 'Evening (18–22)');
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(sentActivities(fetchMock, 1).find((a) => a.id === 'exercise')).toEqual({ id: 'exercise', enabled: true, window: [18, 22] });
  });

  it('shows an empty state when nothing is selected', async () => {
    mockFetch({ 'POST /api/plan': emptyPlanFixture });
    renderPlanner();
    expect(await screen.findByText('Pick at least one activity above to see its cleanest time.')).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('shows an inline error and retries', async () => {
    let fail = true;
    const fetchMock = mockFetch({
      'POST /api/plan': () => (fail ? jsonResponse({ error: { code: 'x', message: 'down' } }, 503) : jsonResponse(planFixture)),
    });
    const user = userEvent.setup();
    renderPlanner();

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/server ran into a problem/i);
    fail = false;
    await user.click(within(alert).getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('list', { name: 'Recommended schedule' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('has no axe violations once loaded', async () => {
    mockFetch({ 'POST /api/plan': planFixture });
    const { container } = renderPlanner();
    await screen.findByRole('list', { name: 'Recommended schedule' });
    await expectNoA11yViolations(container);
  });
});
