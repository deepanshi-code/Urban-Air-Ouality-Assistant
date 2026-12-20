import { expect, openDashboard, test } from './fixtures';

test('toggling exercise re-plans the day against the real backend', async ({ page }) => {
  await openDashboard(page);
  const planner = page.getByRole('region', { name: 'Plan your day' });
  const schedule = planner.getByRole('list', { name: 'Recommended schedule' });
  await expect(schedule).toBeVisible();

  const exerciseRow = schedule.getByRole('listitem').filter({ has: page.getByRole('heading', { name: 'Outdoor exercise' }) });
  await expect(exerciseRow).toHaveCount(1);
  // Every row states its time, AQI category and the saving versus the worst time.
  await expect(exerciseRow).toContainText(/Recommended time: \d{2}:00–\d{2}:\d{2} (today|tomorrow)/);
  await expect(exerciseRow).toContainText(/AQI \d+ · /);
  await expect(exerciseRow).toContainText(/(\d+% less smoke than at \d{2}:00|any time works)/);
  await expect(planner).toContainText(/\d+% less smoke breathed across these activities/);

  const toggle = planner.getByRole('group', { name: 'Activities to plan' }).getByRole('button', { name: 'Outdoor exercise' });
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
  const replan = page.waitForResponse((r) => r.url().endsWith('/api/plan') && r.request().method() === 'POST');
  await toggle.click();
  const response = await replan;
  expect(response.status()).toBe(200);
  const sent = response.request().postDataJSON() as { activities: Array<{ id: string; enabled: boolean }> };
  expect(sent.activities.find((a) => a.id === 'exercise')?.enabled).toBe(false);

  await expect(toggle).toHaveAttribute('aria-pressed', 'false');
  await expect(exerciseRow).toHaveCount(0);
  await expect(schedule.getByRole('heading', { name: 'Errands' })).toBeVisible();
});

test('the 24-hour plan timeline has a text alternative', async ({ page }) => {
  await openDashboard(page);
  const planner = page.getByRole('region', { name: 'Plan your day' });
  await expect(planner.getByRole('list', { name: 'Recommended schedule' })).toBeVisible();

  await planner.getByText('View data as table').click();
  const table = planner.getByRole('table', { name: 'Hour-by-hour forecast AQI and scheduled activities' });
  await expect(table).toBeVisible();
  await expect(table.getByRole('row')).toHaveCount(25); // header + 24 hours
  await expect(table.getByRole('row').filter({ hasText: 'Outdoor exercise' })).toHaveCount(1);
  await expect(table.getByRole('row').filter({ hasText: 'Air out the home' })).toHaveCount(1);
});
