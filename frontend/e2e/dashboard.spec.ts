import { TAB_NAMES, aqiHero, expect, openDashboard, openTab, test } from './fixtures';

test.describe('dashboard shell', () => {
  test('loads with landmarks, the AQI hero and no console errors', async ({ page }) => {
    await openDashboard(page);

    await expect(page).toHaveTitle(/.+/);
    await expect(page.getByRole('banner')).toBeVisible();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Dashboard sections' })).toBeVisible();
    await expect(page.getByRole('main')).toBeVisible();
    await expect(page.getByRole('contentinfo')).toBeVisible();
    await expect(page.getByRole('tablist', { name: 'Dashboard sections' }).getByRole('tab')).toHaveCount(TAB_NAMES.length);
    await expect(page.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true');

    const hero = page.getByRole('region', { name: 'Air quality right now' });
    await expect(hero).toBeVisible();
    await expect(aqiHero(page)).toHaveText(/^\d+ US AQI$/);
    await expect(page.getByRole('main').getByText('New Delhi, India', { exact: true }).first()).toBeVisible();
    // consoleErrors (auto fixture) asserts there were no console / page errors.
  });

  test('skip link and tabs are keyboard operable (roving tabindex, arrows, Home/End)', async ({ page }) => {
    await openDashboard(page);

    await page.keyboard.press('Tab');
    const skip = page.getByRole('link', { name: 'Skip to main content' });
    await expect(skip).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('main')).toBeFocused();

    const tab = (name: (typeof TAB_NAMES)[number]) => page.getByRole('tab', { name });
    await tab('Overview').focus();
    await page.keyboard.press('ArrowRight');
    await expect(tab('GenAI Assistant')).toBeFocused();
    await expect(tab('GenAI Assistant')).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('tabpanel', { name: 'GenAI Assistant' })).toBeVisible();

    await page.keyboard.press('End');
    await expect(tab('AI Model Lab')).toBeFocused();
    await expect(tab('AI Model Lab')).toHaveAttribute('aria-selected', 'true');

    await page.keyboard.press('ArrowRight'); // wraps to the first tab
    await expect(tab('Overview')).toBeFocused();
    await expect(tab('Overview')).toHaveAttribute('aria-selected', 'true');

    await page.keyboard.press('ArrowLeft'); // wraps to the last tab
    await expect(tab('AI Model Lab')).toBeFocused();

    await page.keyboard.press('Home');
    await expect(tab('Overview')).toBeFocused();
    // Only the selected tab is in the Tab sequence.
    await expect(page.locator('[role="tab"][tabindex="0"]')).toHaveCount(1);
  });

  test('a preset city chip switches the location and the AQI', async ({ page }) => {
    await openDashboard(page);
    const delhiAqi = await aqiHero(page).textContent();

    const presets = page.getByRole('group', { name: 'Winter smog hotspots' });
    await expect(presets.getByRole('button', { name: 'New Delhi' })).toHaveAttribute('aria-pressed', 'true');
    await presets.getByRole('button', { name: 'London' }).click();

    await expect(presets.getByRole('button', { name: 'London' })).toHaveAttribute('aria-pressed', 'true');
    await expect(presets.getByRole('button', { name: 'New Delhi' })).toHaveAttribute('aria-pressed', 'false');
    await expect(page.getByRole('main').getByText(/^London, /).first()).toBeVisible();
    await expect(page.getByRole('main').getByRole('status').first()).toContainText('Showing London');
    await expect(aqiHero(page)).not.toHaveText(delhiAqi ?? '');
  });

  test('the daily briefing renders from the local engine', async ({ page }) => {
    await openDashboard(page);
    const briefing = page.getByRole('region', { name: /Today.s briefing/ });
    await expect(briefing).toBeVisible();
    await expect(briefing).toHaveAttribute('aria-busy', 'false');
    await expect(briefing.getByText('Local engine', { exact: true })).toBeVisible();
    await expect(briefing.getByText(/^(Low|Moderate|High|Severe) risk$/)).toBeVisible();
    await expect(briefing.getByRole('listitem').first()).toBeVisible();
  });

  test('choosing Hindi without Gemini shows a bilingual notice and the English briefing', async ({ page }) => {
    await openDashboard(page);
    const briefing = page.getByRole('region', { name: /Today.s briefing/ });
    await expect(briefing).toHaveAttribute('aria-busy', 'false');
    const language = briefing.getByRole('radiogroup', { name: 'Briefing language' });
    await language.getByRole('radio', { name: 'हिंदी' }).click();
    await expect(language.getByRole('radio', { name: 'हिंदी' })).toHaveAttribute('aria-checked', 'true');

    const note = briefing.getByRole('note');
    await expect(note).toContainText('Hindi answers need Gemini');
    await expect(briefing.getByText('Local engine', { exact: true })).toBeVisible();
  });

  test('the theme toggle persists across a reload', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'light' });
    await openDashboard(page);
    const html = page.locator('html');
    await expect(html).toHaveClass(/\blight\b/);

    await page.getByRole('button', { name: 'Switch to dark theme' }).click();
    await expect(html).toHaveClass(/\bdark\b/);
    await expect(page.getByRole('button', { name: 'Switch to light theme' })).toBeVisible();

    await page.reload();
    await expect(aqiHero(page)).toBeVisible();
    await expect(html).toHaveClass(/\bdark\b/);
    await expect(page.getByRole('button', { name: 'Switch to light theme' })).toBeVisible();

    await page.getByRole('button', { name: 'Switch to light theme' }).click();
    await page.reload();
    await expect(aqiHero(page)).toBeVisible();
    await expect(html).toHaveClass(/\blight\b/);
  });

  test('the first-run household prompt can be dismissed and stays dismissed after reload', async ({ page }) => {
    await openDashboard(page);
    const prompt = page.getByRole('region', { name: 'Make the advice fit your home' });
    await expect(prompt).toBeVisible();

    // "Set up household" opens the household dialog; closing it keeps the prompt.
    await prompt.getByRole('button', { name: 'Set up household' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toBeHidden();

    await prompt.getByRole('button', { name: 'Dismiss household setup prompt' }).click();
    await expect(prompt).toBeHidden();

    await page.reload();
    await expect(aqiHero(page)).toBeVisible();
    await expect(page.getByRole('region', { name: 'Make the advice fit your home' })).toHaveCount(0);
  });

  test('every tab panel renders content', async ({ page }) => {
    await openDashboard(page);
    for (const name of TAB_NAMES) {
      const panel = await openTab(page, name);
      await expect(panel).toBeVisible();
      // Lazy panels show a "Loading section…" status first; wait for real content.
      await expect(panel.getByText('Loading section…')).toHaveCount(0);
      await expect(panel.getByRole('heading').first()).toBeAttached();
    }
  });
});
