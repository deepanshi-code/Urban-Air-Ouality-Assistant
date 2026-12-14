import { TAB_NAMES, expect, openDashboard, openTab, test } from './fixtures';

test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

/**
 * Elements whose right edge passes the viewport, ignoring anything inside an intentional
 * horizontal scroller (tab strip, preset chips) and the app root, which clips overflow and
 * would otherwise hide a real layout bug from a plain scrollWidth check.
 */
function findOverflow(): string[] {
  const vw = document.documentElement.clientWidth;
  const appRoot = document.getElementById('root')?.firstElementChild ?? document.body;
  const offenders: string[] = [];
  for (const el of Array.from(appRoot.querySelectorAll<HTMLElement>('*'))) {
    if (el.closest('[hidden]')) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0 || rect.right <= vw + 1) continue;
    let scrolled = false;
    for (let a = el.parentElement; a && a !== appRoot; a = a.parentElement) {
      const ox = getComputedStyle(a).overflowX;
      if (ox !== 'visible') {
        scrolled = true;
        break;
      }
    }
    if (scrolled) continue;
    const name = (el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40);
    offenders.push(`<${el.tagName.toLowerCase()} class="${el.className}"> "${name}" right=${Math.round(rect.right)}`);
  }
  if (document.documentElement.scrollWidth > vw + 1) {
    offenders.push(`document scrollWidth ${document.documentElement.scrollWidth} > ${vw}`);
  }
  return offenders;
}

test('375px viewport: no horizontal overflow on any tab', async ({ page }) => {
  await openDashboard(page);
  for (const name of TAB_NAMES) {
    const panel = await openTab(page, name);
    await expect(panel.getByText('Loading section…')).toHaveCount(0);
    await expect(panel.getByRole('heading').first()).toBeAttached();
    // Let async content (briefing, simulator results, charts) settle before measuring.
    await page.waitForLoadState('networkidle');
    expect(await page.evaluate(findOverflow), `overflow on "${name}"`).toEqual([]);
  }
});
