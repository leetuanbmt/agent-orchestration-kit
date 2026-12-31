// Actual browser smoke for the installed localhost dashboard; never exposes the session value.
const {chromium} = require('playwright');
const fs = require('fs');
(async () => {
  const cfg = JSON.parse(fs.readFileSync(0,'utf8'));
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext();
    const [name,value] = cfg.cookie.split('=');
    await context.addCookies([{name,value,url:cfg.base,httpOnly:true,sameSite:'Strict'}]);
    const page = await context.newPage();
    await page.goto(cfg.base);
    await page.waitForFunction(()=>/Live/.test(document.getElementById('live').textContent));
    const footer = await page.locator('#footer').textContent();
    if (cfg.observer && !/observer/i.test(footer)) throw Error('observer guidance missing');
    await page.locator('#nav [data-key="tasks"] button').click();
    await page.locator('#task-rows tr').filter({hasText:'Smoke task'}).click();
    await page.locator('#drawer-body .technical').waitFor();
    if (await page.locator('.task-actions').count()) throw Error('read-only dashboard exposes actions');
    console.log('Browser observer smoke: passed');
  } finally { await browser.close(); }
})().catch(err=>{console.error(err.message);process.exit(1)});
