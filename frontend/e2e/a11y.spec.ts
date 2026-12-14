import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { aqiHero, expect, test } from './fixtures';

const WCAG_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/** Full WCAG 2.x A/AA axe scan of the overview (colour-contrast included); returns serious/critical findings. */
async function scanOverview(page: Page, scheme: 'light' | 'dark'): Promise<string[]> {
  await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(aqiHero(page)).toBeVisible();
  await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${scheme}\\b`));
  // Wait for the briefing card so its badges and text are part of the scan.
  await expect(page.getByRole('region', { name: /Today.s briefing/ })).toHaveAttribute('aria-busy', 'false');
  await page.waitForLoadState('networkidle');

  // preload: false stops axe fetching cross-origin stylesheets itself (blocked by the app's CSP
  // connect-src, which would log a console error); colour-contrast uses computed styles anyway.
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).options({ preload: false }).analyze();
  const ran = [...results.passes, ...results.violations, ...results.incomplete].some((r) => r.id === 'color-contrast');
  expect(ran, 'color-contrast rule ran').toBe(true);

  return results.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .flatMap((v) => v.nodes.map((n) => `[${v.impact}] ${v.id}: ${n.target.join(' ')} {{${n.html.slice(0, 160)}}} — ${n.failureSummary?.replace(/\s+/g, ' ')}`));
}

// Light theme previously failed WCAG 1.4.3 (accent badge 4.20:1, "within limit" badge 4.38:1). Fixed by darkening
// the light-theme accent and AQI colour tokens; every tinted badge is now >= 5.3:1. Do not loosen the rule set.
test('axe: overview has no serious/critical violations (light theme, colour contrast on)', async ({ page }) => {
  expect(await scanOverview(page, 'light'), 'axe violations (light)').toEqual([]);
});

test('axe: overview has no serious/critical violations (dark theme, colour contrast on)', async ({ page }) => {
  expect(await scanOverview(page, 'dark'), 'axe violations (dark)').toEqual([]);
});
