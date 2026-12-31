// Reproducible product screenshots from the actual installed localhost Web UI.
const { chromium } = require('playwright');
const path = require('path');
const [url, output] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, locale: 'en-US' });
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  async function open(hash) {
    await page.goto(url + hash);
    await page.waitForFunction(() => /Live/.test(document.querySelector('#live')?.textContent || ''));
    await page.evaluate(() => document.fonts.ready);
  }
  async function shot(filename) {
    await page.screenshot({ path: path.join(output, filename), animations: 'disabled', caret: 'hide', fullPage: true });
  }
  try {
    await open('#view=settings');
    await page.selectOption('#theme', 'light');
    await open('#view=overview');
    await page.getByText('Paginate GET /orders (page, per_page)', { exact: true }).first().waitFor();
    await shot('web-overview-light.png');
    await open('#view=settings');
    await page.selectOption('#theme', 'dark');
    await open('#view=accounts');
    await page.locator('#accounts-view').getByText('work', { exact: true }).first().waitFor();
    await shot('web-accounts-dark.png');
    await open('#view=settings');
    await page.selectOption('#theme', 'light');
    await open('#view=tasks&s=all');
    await page.locator('#task-rows tr').filter({ hasText: 'Paginate GET /orders (page, per_page)' }).click();
    await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      /Verification checks/.test(document.getElementById('drawer-body').innerText));
    await shot('web-drawer-light.png');
    await page.setViewportSize({ width: 390, height: 844 });
    await open('#view=overview');
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
      throw new Error('Horizontal overflow in mobile dashboard');
    }
    await shot('web-mobile-light.png');
    if (errors.length) throw new Error(errors.join('\n'));
    console.log('Captured 4 actual Web views; no JavaScript exceptions or mobile overflow.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
