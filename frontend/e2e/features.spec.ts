import { expect, openDashboard, openTab, test } from './fixtures';

const LOCAL_ENGINE = 'Local Atmospheric AI Engine (ML + Grounded NLG)';

test('the assistant answers a typed question and labels the engine', async ({ page }) => {
  await openDashboard(page);
  const panel = await openTab(page, 'GenAI Assistant');

  const log = panel.getByRole('log', { name: 'Conversation' });
  await expect(log).toBeVisible();
  const engineBadges = log.getByText(LOCAL_ENGINE, { exact: true });
  const before = await engineBadges.count();

  const question = 'Is it safe to go for a run this evening?';
  await panel.getByRole('textbox', { name: 'Message the air quality assistant' }).fill(question);
  await panel.getByRole('button', { name: 'Ask AI: send message' }).click();

  await expect(log.getByText(question, { exact: true })).toBeVisible();
  await expect(engineBadges).toHaveCount(before + 1);
  await expect(log).toHaveAttribute('aria-busy', 'false');
  await expect(panel.getByRole('textbox', { name: 'Message the air quality assistant' })).toHaveValue('');
});

test('the what-if simulator recalculates the inhaled dose when a choice changes', async ({ page }) => {
  await openDashboard(page);
  const panel = await openTab(page, 'Choice Simulator');

  // Hint under "Lung dose reduction": "<baseline> → <scenario> µg/day" (thousands separated, e.g. "1,698").
  const dose = panel.getByText(/→ [\d.,]+ µg\/day$/);
  await expect(dose).toBeVisible();
  const before = (await dose.textContent()) ?? '';

  const masking = panel.getByRole('radiogroup', { name: 'Outdoor masking' });
  await expect(masking.getByRole('radio', { name: 'N95 / KN95' })).toHaveAttribute('aria-checked', 'true');
  await masking.getByRole('radio', { name: 'No mask' }).click();
  await expect(masking.getByRole('radio', { name: 'No mask' })).toHaveAttribute('aria-checked', 'true');

  await expect(dose).not.toHaveText(before);
  const scenario = (text: string) => Number(/→ ([\d.,]+)/.exec(text)?.[1].replace(/,/g, ''));
  // Dropping the N95 must increase the modelled daily dose.
  expect(scenario((await dose.textContent()) ?? '')).toBeGreaterThan(scenario(before));
});

test('a submitted community report appears in the feed', async ({ page }) => {
  await openDashboard(page);
  const panel = await openTab(page, 'Community & Tracker');

  const form = panel.getByRole('form', { name: 'Report smog or a clean-air spot' });
  // Letters only and unique per run: the backend's moderation rejects long digit runs (phone
  // numbers) and duplicate descriptions for the same city.
  const token = Array.from({ length: 8 }, () => String.fromCharCode(97 + Math.floor(Math.random() * 26))).join('');
  const neighborhood = `Lane ${token}`;
  await form.getByRole('textbox', { name: /Neighborhood or street/ }).fill(neighborhood);
  await form.getByRole('textbox', { name: /Your name/ }).fill('Playwright');
  await form.getByRole('combobox', { name: 'Report type' }).selectOption('Construction Dust');
  await form.getByRole('combobox', { name: 'Severity' }).selectOption('Medium');
  await form.getByRole('textbox', { name: /Description/ }).fill(`Dust clouds from an open construction site near the ${token} crossing.`);
  await form.getByRole('button', { name: 'Post to New Delhi community pulse' }).click();

  await expect(form.getByRole('status')).toHaveText('Report posted to the New Delhi community pulse.');
  await expect(form.getByRole('textbox', { name: /Neighborhood or street/ })).toHaveValue('');

  const feed = panel.getByRole('region', { name: 'Community smog pulse' });
  const item = feed.getByRole('listitem').filter({ hasText: neighborhood });
  await expect(item).toBeVisible();
  await expect(item).toContainText('Dust clouds from an open construction site');
  await expect(item.getByRole('button', { name: new RegExp(`upvote report from ${neighborhood}`) })).toBeVisible();
});

test('the report form blocks an empty submission and focuses the first invalid field', async ({ page }) => {
  await openDashboard(page);
  const panel = await openTab(page, 'Community & Tracker');
  const form = panel.getByRole('form', { name: 'Report smog or a clean-air spot' });

  await form.getByRole('button', { name: /community pulse/ }).click();
  const hood = form.getByRole('textbox', { name: /Neighborhood or street/ });
  await expect(hood).toBeFocused();
  await expect(hood).toHaveAttribute('aria-invalid', 'true');
});

test('moderation rejects a report containing a link and shows the reason', async ({ page, consoleErrors }) => {
  await openDashboard(page);
  const panel = await openTab(page, 'Community & Tracker');
  const form = panel.getByRole('form', { name: 'Report smog or a clean-air spot' });

  await form.getByRole('textbox', { name: /Neighborhood or street/ }).fill('Ring Road');
  await form.getByRole('textbox', { name: /Description/ }).fill('Cheap purifiers at www.spam-shop.example today');
  await form.getByRole('button', { name: /community pulse/ }).click();

  await expect(form.getByRole('alert')).toBeVisible();
  await expect(panel.getByRole('region', { name: 'Community smog pulse' })).not.toContainText('Cheap purifiers');
  // The rejected POST (HTTP 422) is expected here; any other console error still fails the test.
  const unexpected = consoleErrors.filter((e) => !/status of 422/.test(e));
  consoleErrors.splice(0, consoleErrors.length, ...unexpected);
});
