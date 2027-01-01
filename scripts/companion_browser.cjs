// Run against an actual AOK companion CLI process and a trust-store CA.
const { chromium } = require('playwright');
const fs = require('fs');
const assert = require('node:assert/strict');
(async () => {
  const cfg = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch(cfg.chrome ? {executablePath: cfg.chrome} : {});
  try {
    if (cfg.preflight) {
      console.log(JSON.stringify({result:'BROWSER_LAUNCH_VERIFIED',browser:browser.version()}));
      return;
    }
    const context = await browser.newContext({viewport:{width:1280,height:900}, locale:'en-US'});
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(cfg.base);
    await page.locator('#code').waitFor();
    assert.match(page.url(), /\/pair$/);
    await page.screenshot({path:cfg.output+'/pair-desktop.png'});
    await page.locator('#code').fill('deliberate-wrong-code');
    const [wrong] = await Promise.all([page.waitForResponse(r=>r.url().endsWith('/pair')&&r.request().method()==='POST'),page.getByRole('button',{name:'Connect',exact:true}).click()]);
    assert.equal(wrong.status(),403);
    await page.locator('#pair-error').waitFor({state:'visible'});
    await page.locator('#code').fill(cfg.code);
    const [paired] = await Promise.all([page.waitForResponse(r=>r.url().endsWith('/pair')&&r.request().method()==='POST'),page.getByRole('button',{name:'Connect',exact:true}).click()]);
    if (paired.status() !== 303) { const h=await paired.request().allHeaders(); console.error(JSON.stringify({origin:h.origin,site:h['sec-fetch-site'],mode:h['sec-fetch-mode']})); }
    assert.equal(paired.status(),303, 'Pair submit must redirect (HTTP '+paired.status()+') '+(paired.status()===403?await paired.text():''));
    await page.waitForFunction(() => /Live/.test(document.getElementById('live')?.textContent || ''));
    assert.match(await page.locator('#footer').textContent(), /Companion.*view only/);
    const overview = await page.evaluate(async()=> (await fetch('/api/overview')).json());
    assert.equal(overview.actions,false);
    assert.equal(overview.projects.length,1);
    assert.equal(overview.accounts.length,0);
    assert.equal(overview.tasks[0].state,'REVIEW');
    const tid = overview.tasks[0].task_id, pid = overview.projects[0].pid;
    await page.locator('#nav [data-key="tasks"] button').click();
    await page.locator('#task-rows tr').filter({hasText:cfg.objective}).click();
    await page.locator('#drawer-body .technical').waitFor();
    assert.equal(await page.locator('.task-actions').count(),0);
    assert.equal(await page.locator('.attempt-log-section').count(),0);
    assert.match(await page.locator('#drawer-body').textContent(), /Attempt logs are available only on the execution host/);
    await page.screenshot({path:cfg.output+'/web-desktop-task.png'});
    const status = await page.evaluate(async ({pid,tid}) => (await fetch(`/api/projects/${pid}/tasks/${tid}/actions`, {method:'POST',headers:{'Content-Type':'application/json'},body:'{"action":"resume"}'})).status,{pid,tid});
    assert.equal(status,405);
    await page.setViewportSize({width:390,height:844});
    await page.waitForTimeout(250);
    await page.screenshot({path:cfg.output+'/web-mobile-viewport-task.png'});
    assert.ok(await page.evaluate(()=> document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors,[]);
    // A distinct user/browser is denied; the old pairing code cannot be replayed.
    const second = await browser.newContext();
    const unpaired = await second.newPage();
    await unpaired.goto(cfg.base);
    await unpaired.locator('#code').fill(cfg.code);
    const rejected = await Promise.all([unpaired.waitForResponse(r=>r.url().endsWith('/pair')&&r.request().method()==='POST'),unpaired.getByRole('button',{name:'Connect',exact:true}).click()]);
    assert.equal(rejected[0].status(),403);
    await unpaired.locator('#pair-error').waitFor({state:'visible'});
    const local = await browser.newContext({viewport:{width:1280,height:900},locale:'en-US'});
    const localPage = await local.newPage();
    await localPage.goto(cfg.localUrl);
    await localPage.waitForFunction(() => /Live/.test(document.getElementById('live')?.textContent || ''));
    await localPage.locator('#nav [data-key="accounts"] button').click();
    const route = localPage.locator('#account-cards .account-head .badge').first();
    await route.waitFor();
    assert.match(await route.textContent(), /Routing available/);
    await localPage.screenshot({path:cfg.output+'/web-local-routing.png'});
    console.log(JSON.stringify({result:'VERIFIED_REAL_BROWSER',browser:browser.version(),tls:'trusted test CA; no certificate bypass',desktopViewport:'1280x900',mobileViewport:'390x844 (not native)',state:'REVIEW',remoteMutation:405,wrongCode:403,replay:403,localAccountBadge:'Routing available (recorded, not provider readiness)',jsErrors:errors.length}));
  } finally { await browser.close(); }
})().catch(err=>{console.error(err.message);process.exit(1)});
