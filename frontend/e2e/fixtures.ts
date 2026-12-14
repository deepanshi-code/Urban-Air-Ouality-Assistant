import { test as base, expect, type Locator, type Page } from '@playwright/test';

/** The six dashboard tabs, in visual order (accessible names). */
export const TAB_NAMES = [
  'Overview',
  'GenAI Assistant',
  'Choice Simulator',
  'Routines & Swaps',
  'Community & Tracker',
  'AI Model Lab',
] as const;

/** Headline AQI in the "Air quality right now" card; its text is e.g. "312 US AQI". */
export function aqiHero(page: Page): Locator {
  return page.getByRole('region', { name: 'Air quality right now' }).getByText(/^\d+ US AQI$/);
}

/** Open the dashboard and wait until the first city (New Delhi) has rendered. */
export async function openDashboard(page: Page): Promise<void> {
  await page.goto('/');
  await expect(aqiHero(page)).toBeVisible();
}

export async function openTab(page: Page, name: (typeof TAB_NAMES)[number]): Promise<Locator> {
  await page.getByRole('tab', { name }).click();
  await expect(page.getByRole('tab', { name })).toHaveAttribute('aria-selected', 'true');
  return page.getByRole('tabpanel', { name });
}

interface Fixtures {
  /** Console errors and uncaught page errors seen during the test. */
  consoleErrors: string[];
}

/**
 * Every test collects console errors and page errors; a test fails if any appear, so a
 * regression that only shows up as a runtime error in the browser is still caught.
 */
export const test = base.extend<Fixtures>({
  consoleErrors: [
    async ({ page }, use) => {
      // Hermetic: third-party requests (Google Fonts) are answered locally with an empty
      // body so a slow or offline network can neither block rendering nor log errors.
      await page.route(
        (url) => url.hostname !== '127.0.0.1' && url.hostname !== 'localhost',
        (route) => {
          const type = route.request().resourceType();
          return route.fulfill({ status: 200, contentType: type === 'stylesheet' ? 'text/css' : 'text/plain', body: '' });
        },
      );
      const errors: string[] = [];
      page.on('console', (msg) => {
        if (msg.type() === 'error') errors.push(msg.text());
      });
      page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));
      await use(errors);
      expect(errors, 'browser console errors').toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
