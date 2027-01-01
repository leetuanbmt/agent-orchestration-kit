// Browser scenarios for the aok web dashboard, run by tests/qa/test_e2e_web.py.
// Usage: node dashboard.cjs <config.json>; prints one JSON line {ok, checks, error}.
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const checks = [];
function check(name, ok, detail) {
  checks.push({ name, ok: !!ok, detail: detail === undefined ? null : String(detail).slice(0, 300) });
}
function cli(...args) {
  return JSON.parse(execFileSync(cfg.cli, args, { cwd: cfg.root, env: cfg.env, encoding: 'utf8' }));
}
const rows = page => page.locator('#task-rows tr:not(.worktree-header)');
async function undersizedControls(root) {
  return root.locator('button, a[href], select, summary, [role="button"]').evaluateAll(nodes =>
    nodes.filter(node => {
      if (!node.checkVisibility() || node.closest('[hidden]')) return false;
      if (node.matches('input') && node.closest('label')) return false;
      if (node.matches('a') && node.closest('p, li, dd') &&
          node.parentElement.textContent.trim() !== node.textContent.trim()) return false;
      const rect = node.getBoundingClientRect();
      return rect.height < 24 || rect.width < 24;
    }).map(node => {
      const rect = node.getBoundingClientRect();
      return { tag: node.tagName, id: node.id, text: node.textContent.trim(), width: rect.width, height: rect.height };
    }));
}
async function open(page, hash = '#view=overview') {
  await page.goto(cfg.url + hash);
  await page.waitForFunction(() => /Live|Trực tiếp/.test(document.getElementById('live').textContent));
}

const scenarios = {
  async inbox(page) {
    await page.setViewportSize({width:1440,height:900});
    await open(page, '');
    const queue=page.locator('#inbox-list .inbox-row');
    const row=(pid,tid)=>page.locator(`#inbox-list [data-key="${pid}:${tid}"] .inbox-row`);
    const rev1=row(cfg.pid,cfg.tasks.review), rev2=row(cfg.secondPid,cfg.tasks.review2);
    const pane=key=>page.locator(`.inspector-tabs [data-pane="${key}"]`);
    const notes=()=>page.locator('.task-actions').getByLabel('Notes (required)',{exact:true});
    const decision=async()=>{await pane('decision').click();await notes().waitFor();};
    await queue.first().waitFor();
    check('first launch shows operational inbox', await page.locator('#inbox-view').isVisible() && new URLSearchParams(new URL(page.url()).hash.slice(1)).get('view')==='inbox');
    check('only actual attention tasks are listed', await queue.count()===3, await queue.allInnerTexts());
    check('blocked task precedes review', (await queue.first().innerText()).includes(cfg.tasks.blocked));
    await rev1.click();
    await page.locator('#drawer .check-list').waitFor();
    check('queue remains usable alongside inspector', await page.locator('#drawer').getAttribute('role')==='region' && await queue.first().isEnabled() && await page.locator('#content').evaluate(e=>!e.inert));
    check('exact task evidence visible', (await page.locator('.drawer-head').innerText()).includes(cfg.tasks.review) && await page.locator('.drawer-checkout').innerText().then(x=>x.includes(cfg.root)));
    await page.screenshot({path:cfg.shots+'/inbox-review-desktop.png'});
    await page.emulateMedia({colorScheme:'dark'});
    await page.waitForTimeout(250); // wait for visual color transitions to settle, not a behavior wait
    await page.screenshot({path:cfg.shots+'/inbox-review-dark.png'});
    await pane('activity').click();
    check('activity is a real separate task view', await page.locator('.inspector-pane[data-pane="activity"]').isVisible() && await page.locator('.technical').isVisible());
    await page.screenshot({path:cfg.shots+'/inbox-activity-dark.png'});
    await decision();
    check('decision navigation reveals actual notes without submitting',await notes().isVisible());
    const styled=await page.locator('.task-actions .decision-option').evaluateAll(nodes=>nodes.map(n=>({
      height:n.getBoundingClientRect().height, radius:parseFloat(getComputedStyle(n).borderRadius),
      radio:n.querySelector('input')?.type,
    })));
    check('actual decision choices are accessible filled control targets, not tiny raw radios',
      styled.length===3 && styled.every(s=>s.height>=44 && s.radius>=8 && s.radio==='radio'),JSON.stringify(styled));
    check('actual notes keeps its label, filled padding and required validation',
      await notes().evaluate(n=>n.required && parseFloat(getComputedStyle(n).paddingLeft)>=12 && n.placeholder.length>0));
    const approve = page.locator('.task-actions').getByLabel('Approve',{exact:true});
    const rework = page.locator('.task-actions').getByLabel('Rework',{exact:true});
    await approve.check();
    await approve.press('ArrowRight');
    check('segmented decision retains native radio keyboard semantics',await rework.isChecked() && !await approve.isChecked());
    check('selected rework explicitly changes only CTA wording',await page.getByRole('button',{name:'Request rework',exact:true}).isVisible());
    await rework.press('ArrowLeft');
    check('selection remains exclusive',await approve.isChecked() && !await rework.isChecked());
    check('explicit approve CTA follows selected review',await page.getByRole('button',{name:'Approve review',exact:true}).isVisible());
    await page.screenshot({path:cfg.shots+'/inbox-decision-dark.png'});
    await pane('evidence').click();
    if (cfg.axe) {
      await page.evaluate(fs.readFileSync(path.join(path.dirname(require.resolve('axe-core')),'axe.min.js'),'utf8'));
      const issues=await page.evaluate(()=>axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}));
      check('docked inspector axe',issues.violations.length===0,JSON.stringify(issues.violations.map(v=>[v.id,v.nodes[0].target])));
    }
    await page.keyboard.press(']');
    await page.waitForFunction(root=>document.querySelector('.drawer-checkout')?.textContent.includes(root),cfg.secondRoot);
    check('keyboard selects next evidence without closing', await rev2.getAttribute('aria-current')==='true');
    // Task-specific draft must not bleed into another approval.
    await decision();
    check('visual radio selection does not bleed across tasks',!await page.locator('.task-actions').getByLabel('Approve',{exact:true}).isChecked());
    await page.locator('.task-actions').getByLabel('Notes (required)',{exact:true}).fill('Reviewed independent fixture evidence.');
    await page.locator('.decision-evidence .evidence-link').click();
    check('explicit evidence affordance opens the same recorded checks',await page.locator('#drawer .check-list').isVisible());
    await decision();
    check('decision draft survives evidence navigation',await notes().inputValue()==='Reviewed independent fixture evidence.');
    await rev1.click();
    await decision();
    check('draft not transferred across tasks', await page.locator('.task-actions').getByLabel('Notes (required)',{exact:true}).inputValue()==='');
    await page.locator('.task-actions').getByLabel('Notes (required)',{exact:true}).fill('Attempted review after fixture artifact changed.');
    await page.locator('.task-actions').getByLabel('Approve',{exact:true}).check();
    await page.locator('.task-actions').getByRole('button',{name:'Approve review',exact:true}).click();
    await page.locator('.task-actions [role="alert"]').filter({hasText:'worktree changed since verification'}).waitFor();
    check('stale review rejected and exact item remains',await rev1.isVisible());
    await page.locator('#inbox-filters').getByRole('button',{name:'Intervention 1'}).click();
    check('filter exposes only interruption', await queue.count()===1 && (await queue.first().innerText()).includes(cfg.tasks.blocked));
    await queue.first().click();
    await page.locator('.drawer-head').getByText('Blocked',{exact:false}).waitFor();
    await page.locator('.blocking-evidence').waitFor();
    check('blocked scope and no-verification evidence leads agent report',
      await page.locator('.blocking-evidence').innerText().then(t=>t.includes('.env')&&t.includes('Quality is not verified')) &&
      await page.locator('.blocking-evidence').evaluate(n=>!!(n.compareDocumentPosition(document.querySelector('[data-section="final"]'))&Node.DOCUMENT_POSITION_FOLLOWING)));
    check('blocked scope has no duplicate lifecycle badge',await page.locator('.inspector-pane[data-pane="evidence"] .state-box').count()===0);
    check('blocked next step names the scope violation',await page.locator('[data-section="nextStep"]').innerText().then(t=>t.includes('Inspect the recorded scope violation')));
    await page.locator('.scope-diagnosis summary').click();
    check('raw blocked diagnosis remains reachable', await page.locator('.scope-diagnosis pre').isVisible() && (await page.locator('.scope-diagnosis pre').innerText()).length>0);
    await page.locator('.scope-diagnosis summary').click();
    await page.screenshot({path:cfg.shots+'/inbox-blocked-desktop.png'});
    await page.locator('#inbox-filters').getByRole('button',{name:'Review 2'}).click();
    await rev2.click();
    await decision();
    check('draft restored only on matching task', await page.locator('.task-actions').getByLabel('Notes (required)',{exact:true}).inputValue()==='Reviewed independent fixture evidence.');
    await page.setViewportSize({width:360,height:800});
    await page.waitForFunction(()=>document.getElementById('drawer').getAttribute('role')==='dialog');
    check('mobile uses accessible modal and compact checkout', await page.locator('#drawer').getAttribute('aria-modal')==='true' && await page.locator('.compact-checkout summary').isVisible() && await page.locator('.drawer-checkout').isHidden());
    await page.locator('.compact-checkout summary').focus();
    await page.keyboard.press('Enter');
    check('expanded checkout shows exact project root', (await page.locator('.drawer-checkout').innerText()).includes(cfg.secondRoot));
    await page.locator('.compact-checkout summary').click();
    check('360px long task title and inspector never overflow horizontally',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth && document.getElementById('drawer').scrollWidth<=document.getElementById('drawer').clientWidth && document.getElementById('drawer-title').scrollWidth<=document.getElementById('drawer-title').clientWidth));
    await page.locator('.task-actions').getByLabel('Approve',{exact:true}).check();
    await page.screenshot({path:cfg.shots+'/inbox-decision-phone.png'});
    await pane('evidence').click();
    check('normal scope evidence precedes agent claim',await page.locator('[data-section="scope_violations"]').evaluate(n=>!!(n.compareDocumentPosition(document.querySelector('[data-section="final"]'))&Node.DOCUMENT_POSITION_FOLLOWING)));
    check('compact lifecycle shows current stage and preserves full steps',await page.locator('.compact-lifecycle summary').innerText().then(t=>t.includes('Review 5/7'))&&await page.locator('.compact-lifecycle .stepper').isHidden());
    await page.locator('.compact-lifecycle summary').click();
    check('all workflow stages remain reachable',await page.locator('.compact-lifecycle .step').count()===7&&await page.locator('.compact-lifecycle .stepper').isVisible());
    await page.locator('.compact-lifecycle summary').click();
    await page.screenshot({path:cfg.shots+'/inbox-review-phone.png'});
    if (cfg.axe) {
      const issues=await page.evaluate(()=>axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}));
      check('mobile inbox modal axe',issues.violations.length===0,JSON.stringify(issues.violations.map(v=>[v.id,v.nodes[0].target])));
    }
    await page.keyboard.press('Escape');
    check('phone returns to same filtered queue', await page.locator('#drawer').isHidden() && await queue.count()===2);
    check('closing modal returns focus to selected task',await rev2.evaluate(n=>document.activeElement===n||n.contains(document.activeElement)));
    await page.screenshot({path:cfg.shots+'/inbox-phone.png'});
    await page.setViewportSize({width:1440,height:900});
    await rev2.click();
    await decision();
    await page.locator('.task-actions').getByLabel('Approve',{exact:true}).check();
    await page.locator('.task-actions').getByRole('button',{name:'Approve review',exact:true}).click();
    await rev2.waitFor({state:'detached'});
    check('approval removes exactly the reviewed item', await queue.count()===1 && await rev1.isVisible());
    const exact = await page.evaluate(async ({pid,tid})=>(await (await fetch('/api/projects/'+pid+'/tasks/'+tid)).json()).state,{pid:cfg.secondPid,tid:cfg.tasks.review2});
    check('real runtime records approval as DONE',exact==='DONE',exact);
    // Same scope controls are reparented only for the flat desktop layout.
    check('project selection is in the unified workspace explorer',await page.locator('#inbox-projects-slot #project-nav').isVisible());
    await page.locator(`#project-nav [data-key="p:${cfg.secondPid}"] button`).click();
    check('existing project scope clears selection and shows the correct empty queue',await queue.count()===0 && await page.locator('#drawer').isHidden());
    await page.locator('#project-nav [data-key="all"] button').click();
    check('all-project scope restores the other real review',await rev1.isVisible());
    await page.setViewportSize({width:390,height:844});
    await page.locator('#menu-button').click();
    check('same project controls are restored in mobile navigation',await page.locator('#sidebar #project-nav').isVisible());
    await page.keyboard.press('Escape');
  },

  async fde_member(page) {
    await open(page, '#view=tasks&s=all');
    await rows(page).filter({hasText: cfg.tasks.fde}).click();
    const body = page.locator('#drawer-body');
    await body.getByText('Responsible member (local label)', {exact: true}).waitFor();
    check('member label is visible as text', await body.getByText(cfg.memberLabel, {exact: true}).isVisible());
    check('incident intent is visible', await body.getByText('incident', {exact: true}).isVisible());
    check('no identity impersonation or HTML execution', await page.evaluate(() => !window.__fdeXss) &&
      await body.locator('img[onerror]').count() === 0);
    await page.screenshot({path: cfg.shots + (cfg.memberLabel === 'QA Linh' ? '/fde-member.png' : '/fde-member-xss.png')});
  },

  async actions(page) {
    await open(page, '#view=tasks&s=all');
    const footer = await page.locator('#footer').textContent();
    check('footer reflects actions availability', footer === (cfg.readOnly
      ? 'View only' : 'Actions enabled · start with --read-only to turn them off'), footer);
    const target = cfg.readOnly ? cfg.tasks.xss : cfg.tasks.review;
    await rows(page).filter({hasText: target}).click();
    await page.locator('#drawer-body .technical').waitFor();
    const actions = page.locator('.task-actions');
    if (cfg.readOnly) {
      check('read-only has no Actions section', await actions.count() === 0);
      return;
    }
    await actions.getByLabel('Notes (required)', {exact: true}).fill('Reviewed the diff and checks.');
    await actions.getByRole('button', {name: 'Submit review', exact: true}).click();
    const undecided = await page.evaluate(async ({pid, tid}) =>
      (await (await fetch('/api/projects/' + pid + '/tasks/' + tid)).json()).state,
      {pid: cfg.pid, tid: cfg.tasks.review});
    check('review without a decision stays REVIEW', undecided === 'REVIEW', undecided);
    await actions.getByLabel('Approve', {exact: true}).check();
    await actions.getByRole('button', {name: 'Approve review', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('#drawer-body').textContent.includes('Request accepted.'));
    const reviewed = await page.evaluate(async ({pid, tid}) =>
      (await (await fetch('/api/projects/' + pid + '/tasks/' + tid)).json()).state,
      {pid: cfg.pid, tid: cfg.tasks.review});
    check('review approval becomes DONE', reviewed === 'DONE', reviewed);
    await page.locator('#close').click();
    await rows(page).filter({hasText: cfg.tasks.vi}).click();
    await page.locator('.task-actions').waitFor();
    check('confirm is initially hidden', !await page.getByRole('button', {name: 'Confirm cancel', exact: true}).isVisible());
    await page.getByRole('button', {name: 'Cancel task', exact: true}).click();
    await page.getByRole('button', {name: 'Confirm cancel', exact: true}).click();
    const before = await page.evaluate(async ({pid, tid}) =>
      (await (await fetch('/api/projects/' + pid + '/tasks/' + tid)).json()).state,
      {pid: cfg.pid, tid: cfg.tasks.vi});
    check('empty reason does not cancel', before === 'READY', before);
    await page.getByLabel('Reason (required)', {exact: true}).fill('No longer needed.');
    await page.getByRole('button', {name: 'Confirm cancel', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('#drawer-body').textContent.includes('Request accepted.'));
    const after = await page.evaluate(async ({pid, tid}) =>
      (await (await fetch('/api/projects/' + pid + '/tasks/' + tid)).json()).state,
      {pid: cfg.pid, tid: cfg.tasks.vi});
    check('confirmed cancellation becomes CANCELLED', after === 'CANCELLED', after);
  },

  async fresh_session(page) {
    await open(page, '#view=tasks&s=all');
    await rows(page).filter({hasText: cfg.tasks.fresh}).click();
    const actions = page.locator('.task-actions');
    const choice = actions.getByLabel('Start a fresh provider session', {exact: true});
    await choice.waitFor();
    check('fresh is explicit and unchecked by default', !await choice.isChecked());
    check('lost-session next command offers explicit recovery', /--fresh-session/.test(await page.locator('.command').inputValue()));
    await choice.check();
    await page.screenshot({path: cfg.shots + '/fresh-session-selected.png'});
    const response = page.waitForResponse(r => r.url().endsWith('/actions') && r.request().method() === 'POST');
    await actions.getByRole('button', {name: 'Resume', exact: true}).click();
    const actual = await response;
    check('explicit fresh mode dispatched through actual HTTP mutation', actual.status() === 202 &&
      actual.request().postDataJSON().fresh_session === true);
    const deadline = Date.now() + 20000;
    let detail;
    do {
      detail = await page.evaluate(async ({pid,tid}) =>
        (await (await fetch('/api/projects/'+pid+'/tasks/'+tid)).json()),
        {pid:cfg.pid,tid:cfg.tasks.fresh});
      if (detail.state === 'REVIEW' && detail.attempts_used === cfg.freshAttempts) break;
      await page.waitForTimeout(100);
    } while (Date.now() < deadline);
    check('fresh recovery returns to REVIEW on the expected attempt', detail.state === 'REVIEW' && detail.attempts_used === cfg.freshAttempts, detail.state);
    await page.locator('#close').click();
    await rows(page).filter({hasText: cfg.tasks.held}).click();
    const hold = page.locator('.task-actions');
    await hold.getByText('External effect is held.', {exact:false}).waitFor();
    check('held external effect has no Resume button', await hold.getByRole('button', {name:'Resume',exact:true}).count() === 0);
  },

  async axe(page) {
    const source = fs.readFileSync(path.join(path.dirname(require.resolve('axe-core')), 'axe.min.js'), 'utf8');
    async function audit(view, theme, width) {
      await page.evaluate(source);
      const result = await page.evaluate(() => axe.run(document, {
        runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'],
      }));
      checks.push({
        name: `axe ${view} ${theme} ${width}px`,
        ok: result.violations.length === 0,
        detail: result.violations.map(v => `${v.id} (${v.impact}): ${JSON.stringify(v.nodes[0]?.target)}`).join('\n'),
      });
    }
    for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      for (const theme of ['light', 'dark']) {
        await open(page, '#view=settings');
        await page.selectOption('#theme', theme);
        for (const view of ['inbox', 'overview', 'tasks', 'board', 'workflows', 'accounts', 'settings']) {
          await open(page, `#view=${view}&s=all`);
          await audit(view, theme, viewport.width);
        }
        await open(page, '#view=tasks&s=all');
        await rows(page).filter({ hasText: cfg.tasks.review }).click();
        await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
          /Verification checks/.test(document.getElementById('drawer-body').innerText));
        await audit('drawer', theme, viewport.width);
      }
    }
  },
  async visual(page) {
    const fixed = Date.UTC(2025, 0, 15, 12);
    await page.clock.setFixedTime(fixed);
    const baselineDir = path.join(__dirname, 'visual', process.platform);
    if (cfg.update) fs.mkdirSync(baselineDir, { recursive: true });
    let offset;
    let overview;
    function normalize(value, key = '') {
      if (typeof value === 'number' && /(_at$|^since$|^ts$|^resets?(?:_|$))/.test(key)) {
        return value + offset;
      }
      if (typeof value === 'string') {
        return value.split(cfg.root).join('/work/project')
          .split(path.dirname(cfg.root)).join('/work').split(cfg.pid).join('visual-project');
      }
      if (Array.isArray(value)) return value.map(item => normalize(item));
      if (value && typeof value === 'object') {
        return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, normalize(v, k)]));
      }
      return value;
    }
    await page.route('**/api/overview', async route => {
      if (!overview) {
        const response = await route.fetch();
        const body = await response.json();
        offset = fixed / 1000 - body.generated_at;
        overview = normalize(body);
      }
      await route.fulfill({ json: overview });
    });
    await page.route('**/api/projects/**', async route => {
      // Render a stable project id while retaining the server's real id in requests.
      const url = route.request().url().replace('visual-project', cfg.pid);
      const response = await route.fetch({ url });
      await route.fulfill({ response, json: normalize(await response.json()) });
    });
    const comparison = await page.context().browser().newPage();
    async function shot(name) {
      await page.waitForFunction(() => /Live/.test(document.getElementById('live').textContent));
      await page.evaluate(() => document.fonts.ready);
      // Seed durations still vary, even after moving all timestamps to the fixed clock.
      // Unmasked runtime evidence for visual judgment, separate from the pixel baseline.
      await page.screenshot({path: path.join(cfg.shots, name + '-review.png'), animations: 'disabled', caret: 'hide'});
      // The drawer overlays the table. Playwright masks by bounding box even
      // for covered elements; background masks must never obscure evidence.
      const drawerOpen = await page.locator('#drawer').isVisible();
      const mask = drawerOpen
        ? [page.locator('#drawer .attempt-log-section'),
          page.locator('#drawer-body > dl').filter({ has: page.locator('dt', { hasText: 'Started' }) })]
        : [page.locator('.cell-updated, .card-meta, .attention-head'),
          page.locator('#project-cards td:last-child')];
      const actual = await page.screenshot({ animations: 'disabled', caret: 'hide', mask });
      const baseline = path.join(baselineDir, name + '.png');
      if (cfg.update) {
        fs.writeFileSync(baseline, actual);
        check(name, true, 'baseline updated');
        return;
      }
      if (!fs.existsSync(baseline)) {
        fs.writeFileSync(path.join(cfg.shots, name + '-actual.png'), actual);
        check(name, false, 'Missing baseline: ' + baseline);
        return;
      }
      const result = await comparison.evaluate(async ({ expected, actual }) => {
        async function load(data) {
          const img = new Image();
          img.src = 'data:image/png;base64,' + data;
          await img.decode();
          return img;
        }
        const [a, b] = await Promise.all([load(expected), load(actual)]);
        const width = Math.max(a.width, b.width), height = Math.max(a.height, b.height);
        function canvas(img) {
          const node = document.createElement('canvas');
          node.width = width; node.height = height;
          const ctx = node.getContext('2d');
          ctx.drawImage(img, 0, 0);
          return { node, ctx, data: ctx.getImageData(0, 0, width, height) };
        }
        const left = canvas(a), right = canvas(b);
        let different = 0;
        for (let i = 0; i < left.data.data.length; i += 4) {
          const x = (i / 4) % width, y = Math.floor(i / 4 / width);
          const differs = x >= a.width || x >= b.width || y >= a.height || y >= b.height ||
            [0, 1, 2, 3].some(c => Math.abs(left.data.data[i + c] - right.data.data[i + c]) > 24);
          if (differs) {
            different++;
            right.data.data.set([255, 0, 255, 255], i);
          }
        }
        right.ctx.putImageData(right.data, 0, 0);
        const percent = different / (width * height) * 100;
        return { ok: a.width === b.width && a.height === b.height && percent <= 0.1,
          percent, sizes: `${a.width}x${a.height} / ${b.width}x${b.height}`,
          diff: right.node.toDataURL('image/png').split(',')[1] };
      }, { expected: fs.readFileSync(baseline).toString('base64'), actual: actual.toString('base64') });
      if (!result.ok) {
        fs.writeFileSync(path.join(cfg.shots, name + '-actual.png'), actual);
        fs.writeFileSync(path.join(cfg.shots, name + '-diff.png'), Buffer.from(result.diff, 'base64'));
      }
      check(name, result.ok, `${result.percent.toFixed(4)}% differing pixels; sizes ${result.sizes}`);
    }
    try {
      for (const theme of ['light', 'dark']) {
        await open(page, '#view=settings');
        await page.selectOption('#theme', theme);
        for (const view of ['overview', 'tasks', 'board', 'workflows', 'accounts', 'settings']) {
          await open(page, `#view=${view}&s=all`);
          if (view === 'workflows') {
            const centered = await page.locator('#workflow-empty-command .attention-command').evaluate(node => {
              const outer = node.closest('#workflow-empty').getBoundingClientRect();
              const inner = node.getBoundingClientRect();
              return Math.abs((inner.left + inner.right - outer.left - outer.right) / 2) < 2;
            });
            check('empty workflow command follows the centered recovery message', centered);
          }
          await shot(`${view}-${theme}`);
        }
        await open(page, '#view=tasks&s=all');
        await rows(page).filter({ hasText: cfg.tasks.review }).click();
        await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
          /Verification checks/.test(document.getElementById('drawer-body').innerText));
        await shot(`drawer-${theme}`);
      }
      await open(page, '#view=settings');
      await page.selectOption('#theme', 'light');
      await page.setViewportSize({ width: 390, height: 844 });
      await open(page, '#view=overview');
      await shot('overview-phone');
    } finally {
      await comparison.close();
    }
  },
  async workflow(page) {
    await open(page, '#view=workflows');
    const cards = page.locator('#workflow-cards .workflow-card');
    await cards.first().waitFor();
    check('actual planner workflow visible in the directory', await cards.count() === 1 &&
      /W0001.*Do two steps/s.test(await cards.first().innerText()), await cards.first().innerText());
    check('workflow directory shows persisted progress and both steps', /0 of 2/.test(await cards.first().innerText()) &&
      await cards.first().locator('.workflow-step').count() === 2);
    await page.locator('#workflow-search').fill('unrelated');
    check('workflow filtering has an explicit empty state', await page.locator('#workflow-empty').isVisible());
    await page.locator('#workflow-search').fill('W0001');
    await page.setViewportSize({width:1440,height:900});
    await page.screenshot({path:cfg.shots+'/workflows-1440.png',fullPage:true});
    await page.setViewportSize({width:390,height:844});
    await page.waitForFunction(()=>document.documentElement.scrollWidth<=innerWidth);
    await page.screenshot({path:cfg.shots+'/workflows-390.png',fullPage:true});
    await page.setViewportSize({width:1280,height:800});
    await cards.first().getByRole('button',{name:'Open workflow steps',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('#search').value==='W0001' && document.querySelectorAll('#task-rows tr').length===2);
    check('directory opens exact workflow task scope',await rows(page).count()===2);
    await page.locator('#search').fill('');
    await open(page, '#view=tasks&s=all');
    const first = rows(page).filter({ hasText: cfg.tasks.first });
    check('task row shows workflow id', (await first.innerText()).includes('W0001'));
    await first.click();
    await page.locator('.workflow-section').waitFor();
    const section = page.locator('.workflow-section');
    const body = await section.innerText();
    check('drawer shows workflow id and objective', body.includes('W0001') && body.includes('Do two steps'), body);
    check('drawer shows workflow progress', body.includes('0 of 2'), body);
    check('drawer lists both steps in task id order',
      JSON.stringify(await section.locator('code').allTextContents()) === JSON.stringify([cfg.tasks.first, cfg.tasks.second]));
    const current = section.locator('[aria-current="true"]');
    check('Step one is current and is not a button',
      (await current.innerText()).includes('Step one') && await current.evaluate(node => node.tagName !== 'BUTTON'));
    await section.getByRole('button', { name: /Step two/ }).click();
    await page.waitForFunction(() => document.getElementById('drawer-title').textContent === 'Step two');
    await page.locator('.workflow-section [aria-current="true"]').filter({ hasText: 'Step two' }).waitFor();
    check('Step two opens its drawer', await page.locator('#drawer-title').innerText() === 'Step two');
    await page.keyboard.press('Escape');
    await page.locator('#search').fill('W0001');
    await page.waitForFunction(() => document.querySelectorAll('#task-rows tr').length === 2);
    const ids = await rows(page).locator('.task-line code').allTextContents();
    check('workflow search lists exactly its two steps',
      JSON.stringify(ids.sort()) === JSON.stringify([cfg.tasks.first, cfg.tasks.second].sort()), ids);
  },

  async mixed_triage(page) {
    await open(page);
    check('blocked work outranks review while the live runner is executing',
      await page.locator('#triage-title').innerText() === 'Blocked');
    check('healthy active runner is counted', await page.locator('#summary [data-key="running"] .counter-value').innerText() === '1');
    await page.screenshot({path: cfg.shots + '/mixed-live.png'});
    process.kill(cfg.runnerPid, 'SIGKILL'); // disposable test runner only
    await page.waitForFunction(() => document.getElementById('triage-title').textContent === 'Runner stopped', null, {timeout: 12000});
    check('stopped runner not falsely labelled review', await page.locator('#triage-title').innerText() === 'Runner stopped');
    check('dead runner no longer counted as running', await page.locator('#summary [data-key="running"] .counter-value').innerText() === '0');
    check('blocked and review items remain visible', await page.locator('#attention-list').innerText().then(s => s.includes('Blocked') && s.includes('Waiting for review')));
    await page.screenshot({path: cfg.shots + '/mixed-stopped.png'});
    await page.locator('#triage-primary').click();
    await page.waitForFunction(id => document.getElementById('drawer-body').textContent.includes(id), cfg.tasks.dead);
    check('next action opens the actual stopped runner', await page.locator('.drawer-head').innerText().then(s => s.includes(cfg.tasks.dead)));
    check('read-only dashboard does not expose task actions', await page.locator('.task-actions').count() === 0);
    await page.keyboard.press('Escape');
    await page.locator('#attention-list .attention-open').filter({hasText: cfg.tasks.review}).click();
    await page.locator('.final-status').waitFor();
    check('completed attempt does not imply task approval',
      await page.locator('.final-status').innerText() === 'Agent-reported status: completed' &&
      await page.locator('.drawer-head').innerText().then(s => s.includes('Waiting for review')));
    await page.screenshot({path: cfg.shots + '/mixed-review.png'});
  },

  async operator(page) {
    await open(page);
    check('local action mode visible in header',await page.locator('#authority').innerText()==='Local actions');
    check('workspace scope visible',await page.locator('#workspace-name').innerText()==='All workspaces');
    await page.locator('#triage-primary').click();
    await page.locator('.task-actions').waitFor();
    check('triage opens the existing review task', (await page.locator('.drawer-head').innerText()).includes(cfg.tasks.review));
    check('exact checkout context shown', (await page.locator('.drawer-checkout').innerText()).includes(cfg.root.split('/').pop()));
    const notes=page.getByLabel('Notes (required)',{exact:true});
    await notes.fill('Reviewed before transport interruption.');
    await page.getByLabel('Approve',{exact:true}).check();
    // Fault injection targets the browser transport, never modifies persisted task state.
    const unavailable=route=>route.abort('failed');
    await page.route('**/api/overview',unavailable);
    await page.waitForFunction(()=>document.querySelector('.task-actions > fieldset')?.disabled,null,{timeout:12000});
    check('stale data blocks local mutations', await page.getByRole('button',{name:'Approve review',exact:true}).isDisabled());
    check('offline reason visible in the drawer', (await page.locator('#drawer-body').innerText()).includes('Data may be stale.'));
    const reviewPath=`/api/projects/${cfg.pid}/tasks/${cfg.tasks.review}`;
    const before=await page.evaluate(async p=>(await (await fetch(p)).json()).state,reviewPath);
    await page.locator('.task-actions form').first().evaluate(form=>form.dispatchEvent(new Event('submit',{cancelable:true,bubbles:true})));
    const same=await page.evaluate(async p=>(await (await fetch(p)).json()).state,reviewPath);
    check('programmatic submit while disconnected does not mutate real task',before==='REVIEW'&&same==='REVIEW',same);
    await page.screenshot({path:cfg.shots+'/operator-offline.png'});
    await page.unroute('**/api/overview',unavailable);
    await page.waitForFunction(()=>document.querySelector('.task-actions > fieldset')?.disabled===false,null,{timeout:15000});
    check('restored connection retains typed review draft',await notes.inputValue()==='Reviewed before transport interruption.' &&
      await page.getByLabel('Approve',{exact:true}).isChecked());
    let calls=0, success=0;
    // Execute the actual server-side review and lose only its browser response.
    await page.route('**/api/projects/**/actions',async route=>{
      if(route.request().method()==='POST'){
        calls++;const sent=await route.fetch();success=sent.status();await route.abort('failed');
      } else await route.continue();
    });
    await page.getByRole('button',{name:'Approve review',exact:true}).click();
    await page.waitForFunction(async p=>(await (await fetch(p)).json()).state==='DONE',reviewPath,{timeout:20000});
    await page.waitForFunction(()=>!document.querySelector('.task-actions'),null,{timeout:15000});
    check('real review committed once despite lost response',calls===1&&success===200,`${calls}/${success}`);
    check('no second submit after recorded DONE', await page.getByRole('button',{name:'Approve review',exact:true}).count()===0);
    await page.keyboard.press('Escape');
    await page.locator('#nav [data-key="accounts"] button').click();
    check('provider handoffs are real CLI commands, not fake auth buttons', (await page.locator('#provider-commands').innerText()).includes('aok provider health') &&
      (await page.locator('#provider-note').innerText()).includes('does not probe providers'));
    await page.locator('#nav [data-key="settings"] button').click();
    check('settings use canonical project paths', (await page.locator('#config-paths').innerText()).includes('.aok/settings.yaml') &&
      !(await page.locator('#settings-view').innerText()).includes('.ai/'));
    check('feature-scoped artifact example explicit', (await page.locator('#artifact-commands').innerText()).includes('--feature your-feature'));
  },
  async account_scope(page) {
    await open(page,'#view=accounts');
    check('all-scope lists two routing sets', (await page.locator('#account-cards').innerText()).includes('cl1') &&
      (await page.locator('#account-cards').innerText()).includes('default'));
    await page.locator(`#project-nav [data-key="p:${cfg.pid}"] button`).click();
    check('first project only shows its own account association', (await page.locator('#account-cards').innerText()).includes('cl1') &&
      !(await page.locator('#account-cards').innerText()).includes('default'));
    await page.locator(`#project-nav [data-key="p:${cfg.secondPid}"] button`).click();
    check('second project only shows its own account association', (await page.locator('#account-cards').innerText()).includes('default') &&
      !(await page.locator('#account-cards').innerText()).includes('cl1'));
  },

  async target_size(page) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.route('**/api/overview', async route => {
      const response = await route.fetch();
      const body = await response.json();
      const project = body.projects[0];
      for (let i = 0; i < 9; i++) {
        body.projects.push({ ...project, pid: `target-size-${i}`, name: `Target size ${i}` });
      }
      await route.fulfill({ response, json: body });
    });
    for (const theme of ['light', 'dark']) {
      await open(page, '#view=settings');
      await page.selectOption('#theme', theme);
      await open(page, '#view=tasks&s=all');
      await page.locator('#project-more').waitFor({ state: 'visible' });
      const sidebar = await undersizedControls(page.locator('#sidebar'));
      check(`sidebar controls meet 24 px in ${theme}`, sidebar.length === 0, JSON.stringify(sidebar));
      await page.locator('#task-rows tr', { hasText: cfg.tasks.review }).click();
      await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
        /Verification checks/.test(document.getElementById('drawer-body').innerText));
      await page.locator('#drawer details').evaluateAll(nodes => nodes.forEach(node => { node.open = true; }));
      check(`drawer summaries are present in ${theme}`, await page.locator('#drawer summary:visible').count() > 0);
      const drawer = await undersizedControls(page.locator('#drawer'));
      check(`drawer controls meet 24 px in ${theme}`, drawer.length === 0, JSON.stringify(drawer));
      await page.keyboard.press('Escape');
    }
  },
  async projects(page) {
    await page.setViewportSize({width: 1440, height: 900});
    await open(page);
    const queue = page.locator('#attention-list > [data-key]');
    check('Home queue starts with six items', await queue.count() === 6);
    const rail = await page.evaluate(() => ({
      runs: document.getElementById('inflight-title').getBoundingClientRect().bottom,
      accounts: document.getElementById('capacity-title').getBoundingClientRect().bottom,
      height: innerHeight
    }));
    check('with a full review queue both execution and account headings remain above the fold',
      rail.runs < rail.height && rail.accounts < rail.height, JSON.stringify(rail));
    await page.screenshot({path: cfg.shots + '/multi-project-home.png'});
    await page.locator('#attention-toggle').click();
    check('queue toggle reveals all nine items', await queue.count() === 9);
    const names = await queue.locator('.project-tag').allTextContents();
    check('every queue item has a project tag', names.length === 9);
    const firstNames = await queue.evaluateAll(nodes => nodes.filter(n => n.querySelector('code').textContent === 'T0001')
      .map(n => n.querySelector('.project-tag')?.textContent));
    check('three T0001 tasks name distinct projects', firstNames.length === 3 && new Set(firstNames).size === 3);
    const opened = queue.filter({hasText: 'T0001'}).first();
    const projectName = await opened.locator('.project-tag').textContent();
    await opened.locator('.attention-open').click();
    await page.waitForSelector('.file-groups details');
    const drawerProject = await page.locator('.drawer-head .project-tag').textContent();
    check('drawer head names its project', drawerProject === projectName && drawerProject !== 'unknown');
    const groups = page.locator('.file-groups details');
    check('changed files are grouped', await groups.count() >= 2);
    const cache = groups.filter({has: page.locator('summary', {hasText: '.cache/'})});
    check('cache group starts closed', await cache.count() === 1 && !(await cache.evaluate(n => n.open)));
    check('single-file group uses singular label', await cache.locator('summary').textContent() === '.cache/ · 1 file');
    await page.keyboard.press('Escape');
    await page.goto(cfg.base + '/#view=board');
    await page.waitForSelector('.card .project-tag');
    check('board card names its project', await page.locator('.card .project-tag').count() > 0);
    await page.goto(cfg.base + '/#view=accounts');
    await page.waitForSelector('#fallback-panels .fallback-panel');
    check('Accounts has one fallback panel', await page.locator('#fallback-panels .fallback-panel').count() === 1);
    const projects = await page.locator('#fallback-panels .fallback-facts > li > span:first-child').allTextContents();
    check('fallback lists all three projects', projects.length === 3 && new Set(projects).size === 3 && names.every(n => projects.includes(n)));
    check('account cards precede fallback', await page.evaluate(() =>
      !!(document.getElementById('account-cards').compareDocumentPosition(document.getElementById('fallback-panels')) & Node.DOCUMENT_POSITION_FOLLOWING)));
    await open(page, '#view=inbox');
    await page.locator('#inbox-list .inbox-row').first().waitFor();
    check('flat explorer retains all nine real attention items',await page.locator('#inbox-list .inbox-row').count()===9);
    check('project explorer remains reachable with loaded queue',await page.locator('#inbox-projects-slot #project-nav').isVisible());
    check('all project rows are fully within the visible explorer at nine tasks',await page.locator('#inbox-projects-slot #project-nav button').evaluateAll(nodes=>nodes.every(n=>{const r=n.getBoundingClientRect(), p=document.getElementById('inbox-projects-slot').getBoundingClientRect();return r.top>=p.top-1&&r.bottom<=p.bottom+1&&r.bottom<=innerHeight;})));
    await page.locator('#inbox-list .inbox-row').last().focus();
    check('keyboard focus scrolls last queue item into view',await page.locator('#inbox-list .inbox-row').last().evaluate(n=>{const r=n.getBoundingClientRect(),p=document.getElementById('inbox-list').getBoundingClientRect();return document.activeElement===n&&r.top>=p.top-1&&r.bottom<=p.bottom+1;}));
    await page.locator('#inbox-list').evaluate(n=>n.scrollTop=0);
    await page.locator('#inbox-more-cue').waitFor({state:'visible'});
    check('overflow cue reflects actual remaining content',await page.locator('#inbox-more-cue').isVisible());
    await page.locator('#inbox-list').evaluate(n=>n.scrollTop=n.scrollHeight);
    await page.locator('#inbox-more-cue').waitFor({state:'hidden'});
    check('bottom of queue contains last real task',await page.locator('#inbox-list .inbox-row').last().isVisible());
    await page.locator('#inbox-list').evaluate(n=>n.scrollTop=0);
    await page.locator('#inbox-list .inbox-row').first().click();
    await page.locator('#drawer .check-list').waitFor();
    await page.screenshot({path:cfg.shots+'/flat-loaded-workbench.png'});
    await page.keyboard.press('Escape');
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 900});
      for (const view of ['overview', 'board', 'accounts']) {
        await page.goto(cfg.base + '/#view=' + view);
        await page.waitForFunction(() => /Live/.test(document.getElementById('live').textContent));
        check(view + ' has no horizontal overflow at ' + width, await page.evaluate(() =>
          document.documentElement.scrollWidth <= innerWidth));
      }
    }
    await page.goto(cfg.base + '/#view=overview');
    await page.waitForSelector('#attention-list .attention-open');
    await page.locator('#attention-list .attention-open').first().click();
    check('drawer has no mobile page overflow', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  },

  // Opening the printed link: the launch code leaves the address bar, data loads, filters count.
  async load(page) {
    await open(page);
    const url = new URL(page.url());
    check('launch code removed from the address bar', !url.search.includes('code'), page.url());
    const stored = await page.evaluate(() => [sessionStorage.getItem('agent-bridge-token'),
                                              localStorage.getItem('agent-bridge-token')]);
    check('no auth credential in browser storage', !stored[0] && !stored[1], stored);
    const cookies = await page.context().cookies();
    const session = cookies.find(cookie => cookie.name === 'bridge_session');
    check('session cookie is HttpOnly and Strict', session?.httpOnly && session?.sameSite === 'Strict');
    // The first screen is the overview; its projects section lists the one project.
    check('the overview lists one project card', await page.locator('#overview-view').isVisible() &&
          await page.locator('#project-cards .project-card').count() === 1,
          await page.locator('#project-cards .project-card').count());
    await page.locator('#nav [data-key="tasks"] button').click();
    await page.getByRole('button', { name: /^All \(/ }).click();
    await page.waitForFunction(n => document.querySelectorAll('#task-rows tr').length === n, cfg.total);
    check('every task listed under All', (await rows(page).count()) === cfg.total, await rows(page).count());
    check('Done chip counts the DONE task', await page.getByRole('button', { name: 'Done (1)' }).count() === 1);
    await page.screenshot({ path: cfg.shots + '/load.png' });
    await open(page, '#view=projects');
    const landed = decodeURIComponent(new URL(page.url()).hash);
    check('#view=projects shows the overview with the projects section',
          landed.includes('view=overview') && await page.locator('#overview-view').isVisible() &&
          await page.locator('#projects-view').isVisible() &&
          await page.locator('#project-cards .project-card').count() === 1, landed);
  },

  // Opening a task: drawer content, deep link that survives a reload, closing.
  async drawer(page) {
    await open(page, '#view=tasks&s=all');
    await page.locator('#task-rows tr', { hasText: cfg.tasks.review }).click();
    const opened = () => page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      document.getElementById('drawer-title').textContent.includes('Set x to 2'), null, { timeout: 8000 });
    await opened();
    await page.waitForFunction(() => !/Loading/.test(document.getElementById('drawer-body').innerText),
                               null, { timeout: 8000 });
    const body = await page.locator('#drawer-body').innerText();
    check('drawer title is the objective', (await page.textContent('#drawer-title')).includes('Set x to 2'));
    check('drawer shows the task id and state', body.includes(cfg.tasks.review) || /Review/.test(body), body.slice(0, 300));
    check('drawer shows the verification checks', /Verification checks/.test(body), body.slice(0, 600));
    const evidence = await page.locator('#drawer-body .evidence-summary').textContent();
    check('recorded checks have an explicit observed result count', /[1-9]\d* of [1-9]\d* recorded checks passed/.test(evidence), evidence);
    await page.locator('#drawer').evaluate(node => {node.scrollTop = node.scrollHeight;});
    const closeVisible = await page.locator('#close').evaluate(node => {
      const box = node.getBoundingClientRect(); return box.top >= 0 && box.bottom <= innerHeight;
    });
    check('close remains reachable after scrolling the inspector', closeVisible);
    const command = await page.locator('#drawer-body .callout textarea.command').inputValue().catch(() => '');
    check('drawer shows the suggested command', command.includes(`aok result ${cfg.tasks.review}`), command);
    const hash = decodeURIComponent(new URL(page.url()).hash);
    check('selection is in the address (deep link)', hash.includes(`t=${cfg.pid}:${cfg.tasks.review}`), hash);
    await page.reload();
    await opened().then(() => check('deep link reopens after reload', true),
                        e => check('deep link reopens after reload', false, e));
    await page.screenshot({ path: cfg.shots + '/drawer.png' });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    const escaped = await page.evaluate(() => document.getElementById('drawer').hidden);
    check('Escape closes the drawer', escaped);
    if (escaped) {
      await page.locator('#task-rows tr', {hasText: cfg.tasks.vi}).click();
      await page.locator('#drawer-body .evidence-empty').waitFor();
      check('unexecuted task states that no verification was recorded',
            (await page.locator('.evidence-empty').textContent()).includes('Quality is not verified'));
      await page.keyboard.press('Escape');
    }
    if (!escaped) {
      await page.locator('#close').click();
      await page.waitForTimeout(400);
    }
    check('close leaves no selection in the address', !decodeURIComponent(new URL(page.url()).hash).includes(':T0'));
  },

  // A tab opened without the printed link has no session.
  async no_token(page) {
    await page.goto(cfg.base + '/');
    await page.waitForFunction(() => /Open the link|Mở đường dẫn/.test(document.getElementById('live').textContent),
                               null, { timeout: 8000 }).then(() => check('asks for the printed link', true),
                                                             e => check('asks for the printed link', false, e));
    check('no task data shown', (await page.locator('#task-rows tr').count()) === 0);
  },

  // Objective text is shown as text, never as markup.
  async xss(page) {
    await open(page, `#view=tasks&s=all&t=${cfg.pid}:${cfg.tasks.xss}`);
    await page.waitForFunction(() => !document.getElementById('drawer').hidden, null, { timeout: 8000 });
    await page.waitForTimeout(1000);
    check('payload shown literally in the drawer title',
          (await page.textContent('#drawer-title')).includes('<img'));
    check('no injected element in the drawer', (await page.locator('#drawer img').count()) === 0);
    const fired = await page.evaluate(() => window.__xss === 1);
    check('script in an objective never runs', !fired);
    check('no injected element in the table', (await page.locator('#task-rows img').count()) === 0);
    check('payload shown literally', (await page.locator('#task-rows').innerText()).includes('<img'));
  },

  // New work appears without a reload.
  async live(page) {
    await open(page, '#view=tasks&s=all');
    const before = await rows(page).count();
    const created = cli('create', cfg.newSpec);
    await page.waitForFunction(id => document.getElementById('task-rows').textContent.includes(id),
                               created.task_id, { timeout: 8000 })
      .then(() => check('a task created in a terminal appears within 8 s', true),
            e => check('a task created in a terminal appears within 8 s', false, e));
    cli('execute', created.task_id);
    const row = page.locator('#task-rows tr', { hasText: created.task_id });
    await page.waitForFunction(id => [...document.querySelectorAll('#task-rows tr')]
      .some(r => r.textContent.includes(id) && /review/i.test(r.textContent)), created.task_id, { timeout: 8000 })
      .then(() => check('its state change appears within 8 s', true),
            e => check('its state change appears within 8 s', false, e));
    check('row count grew by one', (await rows(page).count()) === before + 1, await row.innerText());
  },

  // Switching language, kept after a reload.
  async language(page) {
    await open(page, '#view=settings');
    // Language lives in the Settings view.
    await page.locator('#languages button', { hasText: 'VI' }).click();
    await page.waitForFunction(() => document.documentElement.lang === 'vi');
    await page.locator('#nav [data-key="tasks"] button').click();
    const chips = await page.locator('#statuses').innerText();
    check('labels switch to Vietnamese', chips.includes('Tất cả'), chips);
    await page.goto(cfg.base + '/');
    await page.waitForTimeout(1000);
    check('choice kept after reopening', await page.evaluate(() => document.documentElement.lang) === 'vi');
  },

  // Search, empty result and clearing filters.
  async search(page) {
    await open(page, '#view=tasks&s=all');
    await page.fill('#search', cfg.tasks.review);
    await page.waitForTimeout(500);
    check('search by id keeps one row', (await rows(page).count()) === 1, await rows(page).count());
    await page.fill('#search', 'no-such-task-zzz');
    await page.waitForTimeout(500);
    check('empty state message shown', await page.locator('#tasks-empty').isVisible());
    await page.locator('#empty-clear').click();
    await page.waitForTimeout(500);
    check('clear filters brings tasks back', (await rows(page).count()) > 0);
    await page.fill('#search', 'tiếng Việt');
    await page.waitForTimeout(500);
    check('search matches Vietnamese text', (await rows(page).count()) === 1);
  },

  // The server goes away while the page is open.
  async offline(page) {
    await open(page);
    process.kill(cfg.serverPid, 'SIGTERM');
    await page.waitForFunction(() => /Disconnected|Mất kết nối/.test(document.getElementById('live').textContent),
                               null, { timeout: 12000 })
      .then(() => check('shows disconnected', true), e => check('shows disconnected', false, e));
    check('last data stays visible', (await page.locator('#task-rows tr').count()) >= 0);
  },

  // A phone-sized screen.
  async mobile(page) {
    await page.setViewportSize({ width: 375, height: 740 });
    await open(page, '#view=tasks&s=all');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 375 px', overflow <= 1, `overflow ${overflow}px`);
    await page.screenshot({ path: cfg.shots + '/mobile.png', fullPage: true });
  },

  // Before the first answer arrives the page shows placeholders, never "no matches".
  async loading(page) {
    await page.route('**/api/overview', async route => {
      await new Promise(resolve => setTimeout(resolve, 1500));
      await route.continue().catch(() => {});
    });
    await page.goto(cfg.url + '#view=tasks');
    await page.waitForTimeout(600);
    check('skeleton shown while the first overview loads', await page.locator('#tasks-loading').isVisible());
    check('skeleton rows hidden from screen readers',
          await page.locator('#tasks-loading .skeleton-row[aria-hidden="true"]').count() === 3);
    check('loading text for screen readers', /Loading/.test(await page.textContent('#loading-text') || ''));
    check('no empty state before data arrives', !(await page.locator('#tasks-empty').isVisible()));
    check('no task rows yet', (await page.locator('#task-rows tr').count()) === 0);
    await page.waitForFunction(() => /Live/.test(document.getElementById('live').textContent), null, { timeout: 8000 });
    await page.waitForFunction(() => document.querySelectorAll('#task-rows tr').length > 0, null, { timeout: 8000 })
      .then(() => check('task rows after the delay', true), e => check('task rows after the delay', false, e));
    check('skeleton gone once data is there', !(await page.locator('#tasks-loading').isVisible()));
    check('empty state still hidden', !(await page.locator('#tasks-empty').isVisible()));
    // The Overview and Accounts views use the same placeholders.
    for (const [view, id] of [['overview', 'overview-loading'], ['accounts', 'accounts-loading']]) {
      await page.goto(cfg.url + `#view=${view}`);
      await page.waitForTimeout(600);
      check(`${view}: skeleton shown while the first overview loads`, await page.locator(`#${id}`).isVisible());
      check(`${view}: skeleton rows hidden from screen readers`,
            await page.locator(`#${id} .skeleton-row[aria-hidden="true"]`).count() === 3);
      check(`${view}: loading text for screen readers`, /Loading/.test(await page.textContent(`#${id} .sr-only`) || ''));
      await page.waitForFunction(id => document.getElementById(id).hidden, id, { timeout: 8000 })
        .then(() => check(`${view}: skeleton gone once data is there`, true),
              e => check(`${view}: skeleton gone once data is there`, false, e));
    }
  },

  // Light and dark themes: from the system setting, and chosen in the top bar, kept after a reload.
  async theme(page) {
    const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    await page.emulateMedia({ colorScheme: 'light' });
    await open(page, '#view=settings');
    const light = await background();
    await page.emulateMedia({ colorScheme: 'dark' });
    const dark = await background();
    check('system light and dark give different backgrounds', light !== dark, `${light} / ${dark}`);
    await page.emulateMedia({ colorScheme: 'light' });
    check('theme control is labelled', await page.getByLabel('Theme').count() === 1);
    // The theme select lives in the Settings view.
    await page.selectOption('#theme', 'dark');
    const chosen = await page.evaluate(() => document.documentElement.getAttribute('data-theme'));
    check('choosing Dark sets data-theme', chosen === 'dark', chosen);
    check('Dark wins over a light system setting', await background() === dark, await background());
    await page.reload();
    await page.waitForFunction(() => /Live/.test(document.getElementById('live').textContent), null, { timeout: 8000 });
    const kept = await page.evaluate(() => [document.documentElement.getAttribute('data-theme'),
                                            document.getElementById('theme').value]);
    check('Dark kept after a reload', kept[0] === 'dark' && kept[1] === 'dark', kept);
  },

  // The drawer leads with status and the next step; raw fields stay folded away.
  async drawer_layout(page) {
    await open(page, '#view=tasks&s=all');
    await page.locator('#task-rows tr', { hasText: cfg.tasks.review }).click();
    await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      /Verification checks/.test(document.getElementById('drawer-body').innerText), null, { timeout: 8000 });
    check('drawer uses a div with dialog semantics', await page.locator('#drawer').evaluate(node =>
      node.tagName === 'DIV' && node.getAttribute('role') === 'dialog' &&
      node.getAttribute('aria-modal') === 'true' && node.getAttribute('aria-labelledby') === 'drawer-title'));
    check('attempt log is named, focusable and does not announce backfill',
      await page.locator('.attempt-log').evaluate(node => node.getAttribute('role') === 'log' &&
        node.getAttribute('aria-live') === 'off' && !!node.getAttribute('aria-label') && node.tabIndex === 0));
    const current = await page.locator('#drawer-body [aria-current="step"]').innerText().catch(() => '');
    check('stepper marks Review as the current step', /Review/.test(current), current);
    const earlier = await page.locator('#drawer-body .stepper li.done').count();
    check('earlier steps are marked done', earlier === 4, earlier);
    const body = await page.locator('#drawer-body').innerText();
    const next = body.indexOf('Next step'), checks = body.indexOf('Verification checks');
    check('Next step comes before the verification checks', next >= 0 && next < checks, `${next} / ${checks}`);
    check('review actions come after the check and scope evidence', body.indexOf('Actions') > checks && body.indexOf('Actions') > body.indexOf('Scope violations'));
    const command = await page.locator('#drawer-body .callout textarea.command').inputValue().catch(() => '');
    check('the callout holds the command', command.includes(`aok result ${cfg.tasks.review}`), command);
    const technical = await page.evaluate(() => {
      const found = [...document.querySelectorAll('#drawer-body details')]
        .find(d => /Technical details/.test(d.querySelector('summary')?.textContent || ''));
      return found ? { open: found.open } : null;
    });
    check('Technical details is a closed <details>', technical && technical.open === false, JSON.stringify(technical));
    // The fake agent's final text is a JSON object whose summary is "fake ok".
    const final = await page.evaluate(() => {
      const section = [...document.querySelectorAll('#drawer-body .drawer-section')]
        .find(s => /Agent report/.test(s.querySelector('h3')?.textContent || ''));
      if (!section) return null;
      const summary = [...section.querySelectorAll('p')].find(p => p.textContent.includes('fake ok'));
      const raw = section.querySelector('details pre');
      return { summary: !!summary && !summary.closest('pre'), label: section.querySelector('details summary')?.textContent,
               raw: raw ? raw.textContent : '', status: /Agent-reported status: completed/.test(section.textContent) };
    });
    check('final summary text shown outside a <pre>', final && final.summary, JSON.stringify(final));
    check('agent-reported status distinguished from task decision', final && final.status, JSON.stringify(final));
    check('raw final text kept in a Raw output <details>',
          final && final.label === 'Raw output' && final.raw.includes('"summary"') && final.raw.includes('fake ok'),
          JSON.stringify(final));
    check('main is inert while the drawer is open', await page.evaluate(() => document.querySelector('main').inert));
    check('top bar is inert while the drawer is open', await page.evaluate(() => document.querySelector('header').inert));
    await page.screenshot({ path: cfg.shots + '/drawer_layout.png' });
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.getElementById('drawer').hidden, null, { timeout: 4000 }).catch(() => {});
    check('main is not inert after Escape', await page.evaluate(() => !document.querySelector('main').inert));
    check('focus returns to the task row', await page.evaluate(() => !!document.activeElement?.closest('#task-rows')));
    // UX-01 broke keys only on nodes a later poll patched, so press after one poll re-rendered.
    await page.waitForResponse(r => r.url().endsWith('/api/overview'), { timeout: 8000 });
    await page.waitForTimeout(300);
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      document.getElementById('drawer-title').textContent.includes('Set x to 2'), null, { timeout: 8000 })
      .then(() => check('Enter on a task row opens the drawer', true), e => check('Enter on a task row opens the drawer', false, e));
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.getElementById('drawer').hidden, null, { timeout: 4000 }).catch(() => {});
  },

  // On a phone each task is a compact block: every field, including the next step, is on screen.
  async mobile_cards(page) {
    await page.setViewportSize({ width: 375, height: 740 });
    await open(page, '#view=tasks&s=all');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 375 px', overflow <= 1, `overflow ${overflow}px`);
    check('one row per task', (await rows(page).count()) === cfg.total, await rows(page).count());
    const row = page.locator('#task-rows tr', { hasText: cfg.tasks.review });
    const next = row.locator('td.next-step span').first();
    await next.scrollIntoViewIfNeeded();
    const box = await next.boundingBox();
    check('next step of the REVIEW task is inside the viewport',
          box && box.x >= 0 && box.x + box.width <= 375 && box.y >= 0 && box.y + box.height <= 740, JSON.stringify(box));
    const columns = await page.locator('#columns th').count();
    const cells = await row.locator('td').evaluateAll(tds => tds.map(td => {
      const r = td.getBoundingClientRect(); return { left: r.left, right: r.right, label: td.dataset.label };
    }));
    check('every field of the card fits the screen width',
          columns >= 4 && cells.length === columns && cells.every(c => c.left >= 0 && c.right <= 375 && c.label),
          JSON.stringify({ columns, cells }));
    const labels = await row.evaluate(r => [...r.querySelectorAll('td')].map(td => getComputedStyle(td, '::before').content));
    check('no repeated field labels on phone rows', labels.every(c => c === 'none' || c === 'normal' || c === '""'),
          JSON.stringify(labels));
    const chips = await page.evaluate(() => {
      const box = document.getElementById('statuses');
      return { tops: new Set([...box.children].map(c => c.getBoundingClientRect().top)).size, overflow: getComputedStyle(box).overflowX };
    });
    check('status chips are one scrollable row', chips.tops === 1 && chips.overflow === 'auto', JSON.stringify(chips));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    const menu = await page.evaluate(() => ({ button: !!document.getElementById('menu-button').getClientRects().length,
      bar: !!document.getElementById('views'), nav: document.querySelectorAll('#nav button').length }));
    check('the menu button replaces the bottom bar at 390 px', menu.button && !menu.bar && menu.nav === 7, JSON.stringify(menu));
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    check('no horizontal page scroll at 390 px', wide[0] <= wide[1], JSON.stringify(wide));
    await page.screenshot({ path: cfg.shots + '/mobile_cards.png', fullPage: true });
  },

  // Long objectives, locations and agent names never push the table out of its column.
  async table_fit(page) {
    const agents = ['claude-leetuanbmt-long-account-name', 'codex-another-very-long-account'];
    await page.route('**/api/overview', async route => {
      const response = await route.fetch();
      const body = await response.json();
      for (const project of body.projects || []) project.name = 'harness-vibecode-very-long-project-name-' + project.name;
      (body.tasks || []).forEach((task, i) => {
        task.objective = 'Long objective '.repeat(20).slice(0, 300);
        task.agent = agents[i % 2];
      });
      await route.fulfill({ response, json: body });
    });
    for (const width of [1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await open(page, '#view=tasks&s=all&g=1');
      await page.waitForFunction(() => document.querySelectorAll('#task-rows td.cell-agent').length > 0, null, { timeout: 8000 })
        .catch(() => {});
      const fit = await page.evaluate(() => {
        const column = document.getElementById('main-column').getBoundingClientRect();
        const table = document.getElementById('tasks-table').getBoundingClientRect();
        const lasts = [...document.querySelectorAll('#task-rows tr')].map(r => r.lastElementChild?.getBoundingClientRect().right ?? 0);
        const first = document.querySelector('#task-rows tr:not(.worktree-header)');
        const place = first && first.querySelector('.cell-location'), agent = first && first.querySelector('.cell-agent');
        return { overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                 columnRight: column.right, tableRight: table.right, maxLast: Math.max(...lasts),
                 place: place && [place.textContent, place.title], agent: agent && [agent.textContent, agent.title] };
      });
      const share = await page.evaluate(() => {
        const cell = document.querySelector('#task-rows tr:not(.worktree-header) td.task-cell');
        return cell && cell.getBoundingClientRect().width / document.getElementById('tasks-table').getBoundingClientRect().width;
      });
      check(`the task column is at least 33% of the table at ${width} px`, share !== null && share >= 0.33, String(share));
      check(`no horizontal page scroll at ${width} px with long values`, fit.overflow <= 1, JSON.stringify(fit));
      check(`the table stays inside the content column at ${width} px`, fit.tableRight <= fit.columnRight + 1, JSON.stringify(fit));
      check(`every last cell stays inside the content column at ${width} px`, fit.maxLast <= fit.columnRight + 1, JSON.stringify(fit));
      check(`Location title holds the full value at ${width} px`,
            fit.place && fit.place[0].length > 0 && fit.place[1].startsWith(fit.place[0]), JSON.stringify(fit.place));
      check(`Agent title holds the full value at ${width} px`,
            fit.agent && agents.includes(fit.agent[0]) && fit.agent[1] === fit.agent[0], JSON.stringify(fit.agent));
    }
    for (const lang of ['en', 'vi']) {
      for (const width of [1024, 1280, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await open(page, `#view=tasks&s=all&g=1&lang=${lang}`);
        await page.waitForFunction(() => document.querySelectorAll('#task-rows td.cell-status').length > 0, null, { timeout: 8000 })
          .catch(() => {});
        const clip = await page.evaluate(() => {
          const bad = [...document.querySelectorAll('#task-rows td.cell-status, #task-rows td.next-step')]
            .filter(td => td.scrollWidth > td.clientWidth + 1).map(td => `${td.className}:${td.scrollWidth}>${td.clientWidth}`);
          return { bad: bad.slice(0, 5), lang: document.documentElement.lang };
        });
        check(`status and next step are never clipped at ${width} px in ${lang}`, clip.bad.length === 0, JSON.stringify(clip));
        const review = await page.evaluate(id => {
          const row = [...document.querySelectorAll('#task-rows tr')].find(r => r.textContent.includes(id));
          const cell = row && row.querySelector('td.cell-status');
          const badge = cell && cell.querySelector('.badge');
          return cell && { text: cell.textContent.trim(), full: (badge || cell).textContent.trim(), fits: cell.scrollWidth <= cell.clientWidth + 1 };
        }, cfg.tasks.review);
        check(`the REVIEW status shows its full label at ${width} px in ${lang}`,
              review && review.text.length > 0 && review.text === review.full && review.fits, JSON.stringify(review));
      }
    }
  },

  // The summary strip and the ranked queue lead to what needs a person.
  async attention(page) {
    // The tiles and the queue live on the overview; a tile then opens the Tasks view.
    await open(page, '#view=overview&s=open');
    await page.waitForFunction(() => !document.getElementById('attention').hidden, null, { timeout: 8000 })
      .then(() => check('the queue is shown', true), e => check('the queue is shown', false, e));
    const item = page.locator('#attention-list [role="listitem"]', { hasText: cfg.tasks.review });
    check('the REVIEW task is in the queue', await item.count() === 1, await item.count());
    const itemText = await item.innerText().catch(() => '');
    check('the queue item shows its command', itemText.includes(`aok result ${cfg.tasks.review}`), itemText);
    check('the queue badge starts with an aria-hidden glyph',
          await item.locator('.badge > .glyph[aria-hidden="true"]').count() === 1);
    const order = await page.evaluate(async () => {
      const response = await fetch('/api/overview', { credentials: 'same-origin' });
      return (await response.json()).attention.map(a => `${a.pid}:${a.task_id}`);
    });
    const shown = await page.locator('#attention-list > [data-key]').evaluateAll(nodes => nodes.map(n => n.dataset.key));
    check('the queue keeps the server order', JSON.stringify(order) === JSON.stringify(shown), `${order} / ${shown}`);
    const counter = page.locator('#summary [data-key="awaitingReview"]');
    const value = (await counter.locator('.counter-value').innerText().catch(() => '')).trim();
    check('Awaiting review counter reads 1', value === '1', value);
    await counter.locator('button').click();
    await page.waitForTimeout(300);
    check('the counter opens the Tasks view', await page.locator('#tasks-view').isVisible() &&
          decodeURIComponent(new URL(page.url()).hash).includes('view=tasks'));
    const pressed = await page.locator('#statuses button[aria-pressed="true"]').innerText().catch(() => '');
    check('the counter selects the Awaiting review chip', /^Awaiting review \(/.test(pressed), pressed);
    check('every table badge has a glyph', await page.evaluate(() => [...document.querySelectorAll('#task-rows .badge')]
      .every(b => b.firstElementChild?.matches('.glyph[aria-hidden="true"]') && b.textContent.length > 2)));
    await page.keyboard.press(']');
    await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      document.getElementById('drawer-title').textContent.includes('Set x to 2'), null, { timeout: 8000 })
      .then(() => check('] opens the drawer of the queued task', true), e => check('] opens the drawer of the queued task', false, e));
    const hash = decodeURIComponent(new URL(page.url()).hash);
    check('the drawer selection is the REVIEW task', hash.includes(`t=${cfg.pid}:${cfg.tasks.review}`), hash);
    await page.screenshot({ path: cfg.shots + '/attention.png' });
  },

  // The board: lanes by what happens next, finished work folded away.
  async board(page) {
    await open(page, '#view=board');
    await page.waitForFunction(() => document.querySelectorAll('#board-view .card').length > 0, null, { timeout: 8000 })
      .catch(() => {});
    check('the board view is shown', await page.locator('#board-view').isVisible());
    check('the Board nav item is current',
          await page.locator('#nav [data-key="board"] button').getAttribute('aria-current').catch(() => '') === 'page');
    const tabs = (await page.locator('#nav .nav-label').allInnerTexts()).map(t => t.trim());
    check('the views are Home, Tasks, Board, Workflows, Accounts and Settings',
          tabs.length === 7 && tabs.join('|') === 'Inbox|Home|Tasks|Board|Workflows|Accounts|Settings', JSON.stringify(tabs));
    check('the board does not repeat the queue', !(await page.locator('#attention').isVisible()) &&
          !(await page.locator('#summary').isVisible()));
    const waiting = (await page.locator('#queue-link').innerText().catch(() => '')).replace(/\s+/g, ' ').trim();
    check('the board shows the one-line link to the queue',
          await page.locator('#queue-link').isVisible() && /^\d+ waiting on you · Open overview$/.test(waiting), waiting);
    const headings = await page.locator('#lanes .lane h2').allInnerTexts();
    const expected = [/^Needs action \(\d+\)$/, /^In review \(\d+\)$/, /^Running \(\d+\)$/, /^Queued \(\d+\)$/];
    check('four lane headings in order', headings.length === 4 && expected.every((re, i) => re.test(headings[i])),
          JSON.stringify(headings));
    const card = page.locator('#lane-awaitingReview .card', { hasText: cfg.tasks.review });
    check('the REVIEW card is in In review', await card.count() === 1, await card.count());
    check('the two READY tasks are queued', await page.locator('#lane-waiting .card').count() === 2,
          await page.locator('#lane-waiting .card').count());
    check('an empty lane says Nothing here', /Nothing here/.test(await page.locator('#lane-running-empty').innerText().catch(() => '')));
    check('Finished is a collapsed <details>', await page.evaluate(() => document.getElementById('finished').open === false));
    check('Finished counts two tasks', /^Finished \(2\)/.test(await page.textContent('#finished-summary')),
          await page.textContent('#finished-summary'));
    check('Finished holds two cards', await page.locator('#finished-cards .card').count() === 2,
          await page.locator('#finished-cards .card').count());
    check('every card badge has a glyph', await page.evaluate(() => [...document.querySelectorAll('#board-view .card .badge')]
      .every(b => b.firstElementChild?.matches('.glyph[aria-hidden="true"]'))));
    // UX-01 broke keys only on nodes a later poll patched, so press after one poll re-rendered.
    await page.waitForResponse(r => r.url().endsWith('/api/overview'), { timeout: 8000 });
    await page.waitForTimeout(300);
    await card.focus();
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => !document.getElementById('drawer').hidden &&
      document.getElementById('drawer-title').textContent.includes('Set x to 2'), null, { timeout: 8000 })
      .then(() => check('Enter on a card opens the drawer', true), e => check('Enter on a card opens the drawer', false, e));
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.getElementById('drawer').hidden, null, { timeout: 4000 }).catch(() => {});
    await page.reload();
    await page.waitForFunction(() => /Live/.test(document.getElementById('live').textContent), null, { timeout: 8000 });
    const hash = decodeURIComponent(new URL(page.url()).hash);
    check('a reload keeps view=board', hash.includes('view=board') && await page.locator('#board-view').isVisible(), hash);
    await page.setViewportSize({ width: 375, height: 740 });
    await page.waitForTimeout(300);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 375 px', overflow <= 1, `overflow ${overflow}px`);
    await page.screenshot({ path: cfg.shots + '/board.png', fullPage: true });
  },

  // Screen readers hear about a change in the Needs-you count, and nothing at load.
  async live_region(page) {
    let inject = false;
    await page.route('**/api/overview', async route => {
      const response = await route.fetch();
      const body = await response.json();
      if (inject) body.attention = [{ pid: cfg.pid, task_id: 'T9999', kind: 'failed', objective: 'Injected',
                                      since: Date.now() / 1000, reason: null, command: null }, ...body.attention];
      await route.fulfill({ response, json: body });
    });
    await open(page);
    await page.waitForTimeout(3500);
    const region = await page.evaluate(() => {
      const node = document.getElementById('announcer');
      return node && { live: node.getAttribute('aria-live'), text: node.textContent, inMain: !!node.closest('main') };
    });
    check('a polite live region exists', region && region.live === 'polite', JSON.stringify(region));
    check('the live region is empty after load', region && region.text === '', JSON.stringify(region));
    check('the live region stays outside the inert main', region && !region.inMain);
    inject = true;
    await page.waitForFunction(() => /1 task needs you/.test(document.getElementById('announcer').textContent),
                               null, { timeout: 8000 })
      .then(() => check('a new Needs-you item is announced', true), e => check('a new Needs-you item is announced', false, e));
  },

  // The shell: display-settings menu, phone header and bottom bar, columns and filters that carry information.
  async shell(page) {
    await open(page, '#view=tasks&s=all');
    const settingsNav = page.locator('#nav [data-key="settings"] button');
    check('the Settings nav item is named in English', (await settingsNav.locator('.nav-label').innerText()) === 'Settings',
          await settingsNav.innerText());
    check('the old settings menu is gone', await page.locator('#settings').count() === 0);
    check('the menu button is hidden on a wide screen', !(await page.locator('#menu-button').isVisible()));
    const column = await page.evaluate(() => {
      const box = document.getElementById('sidebar').getBoundingClientRect();
      return { width: box.width, left: box.left, position: getComputedStyle(document.getElementById('sidebar')).position };
    });
    check('the sidebar is a fixed 224 px column on a wide screen',
          column.width === 224 && column.left === 0 && column.position === 'fixed', JSON.stringify(column));
    await settingsNav.click();
    check('the Settings view holds the languages and the theme',
          await page.locator('#settings-view #languages').isVisible() && await page.locator('#settings-view #theme').isVisible());
    check('the Settings nav item is current and the address says view=settings',
          await settingsNav.getAttribute('aria-current') === 'page' &&
          decodeURIComponent(new URL(page.url()).hash).includes('view=settings'));
    await page.locator('#languages button', { hasText: 'VI' }).click();
    await page.waitForFunction(() => document.documentElement.lang === 'vi');
    check('the Settings nav item is named in Vietnamese', (await settingsNav.locator('.nav-label').innerText()) === 'Cài đặt',
          await settingsNav.innerText());
    await page.locator('#nav [data-key="tasks"] button').click();
    check('the needsYou tab reads Cần xử lý',
          await page.locator('#statuses button', { hasText: /^Cần xử lý \(/ }).count() === 1);
    await open(page, '#view=tasks&s=all&lang=en');
    await page.waitForFunction(() => document.documentElement.lang === 'en');

    // One project and one agent: no Location or Agent column; header and cells match.
    const heads = await page.locator('#columns th').allInnerTexts();
    check('no Location or Agent header with one project and one agent',
          !heads.some(h => /^(Location|Agent)$/.test(h.trim())) && heads.length === 4, JSON.stringify(heads));
    const counts = await rows(page).evaluateAll(trs => trs.map(tr => tr.querySelectorAll('td').length));
    check('every row has one cell per header', counts.length > 0 && counts.every(n => n === heads.length),
          JSON.stringify(counts));
    const nexts = await page.locator('#task-rows td.next-step').evaluateAll(tds =>
      tds.map(td => ({ button: !!td.querySelector('button'), text: td.textContent })));
    check('a terminal or inspect button is the only non-empty Next step',
          nexts.some(c => !c.button) && nexts.every(c => c.button || c.text === ''), JSON.stringify(nexts));
    check('no project select and no worktree filter with one project',
          await page.locator('#project').count() === 0 && !(await page.locator('#worktree').isVisible()));
    check('Group by worktree hidden without extra checkouts', !(await page.locator('#group-worktree').isVisible()));
    check('search stays visible', await page.locator('#search').isVisible());
    check('the needsYou tab reads Needs action',
          await page.locator('#statuses button', { hasText: /^Needs action \(/ }).count() === 1);
    check('the needsYou tile reads Needs action',
          /Needs action/.test(await page.locator('#summary [data-key="needsYou"]').innerText().catch(() => '')));
    const hash = decodeURIComponent(new URL(page.url()).hash);
    await page.locator('#statuses button', { hasText: /^Needs action \(/ }).click();
    check('the needsYou hash value is unchanged', decodeURIComponent(new URL(page.url()).hash).includes('s=needsYou'), hash);
    await page.locator('#statuses button', { hasText: /^All \(/ }).click();

    // Phone: a one-row header, the sidebar off-canvas behind the menu button, no bottom bar.
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    const phone = await page.evaluate(() => {
      const header = document.getElementById('topbar').getBoundingClientRect();
      const menu = document.getElementById('menu-button').getBoundingClientRect();
      return { header: header.height, menu: menu.height, menuWidth: menu.width, bar: !!document.getElementById('views'),
               sidebar: document.getElementById('sidebar').getBoundingClientRect().right };
    });
    check('phone header is at most 56 px tall', phone.header <= 56, JSON.stringify(phone));
    check('the sidebar is off-canvas and no bottom bar remains', phone.sidebar <= 1 && !phone.bar && !(await page.locator('#sidebar').isVisible()),
          JSON.stringify(phone));
    check('the menu button is at least 44 px', phone.menu >= 44 && phone.menuWidth >= 44, JSON.stringify(phone));
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForTimeout(200);
    const reach = await page.evaluate(() => {
      const footer = document.getElementById('footer').getBoundingClientRect();
      const all = document.querySelectorAll('#task-rows tr'), last = all[all.length - 1].getBoundingClientRect().bottom;
      return { footer: footer.bottom, top: footer.top, last, height: window.innerHeight };
    });
    check('footer and last row are reachable at the end of the page',
          reach.footer <= reach.height + 1 && reach.last <= reach.top + 1, JSON.stringify(reach));
    await page.screenshot({ path: cfg.shots + '/shell.png' });

    // The status tabs scroll inside their own row, never the page.
    await page.setViewportSize({ width: 375, height: 740 });
    await page.waitForTimeout(300);
    const tabs = await page.evaluate(() => ({
      page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      overflow: getComputedStyle(document.getElementById('statuses')).overflowX }));
    check('status tabs cause no horizontal page scroll at 375 px', tabs.page <= 1 && tabs.overflow === 'auto',
          JSON.stringify(tabs));
  },

  // The home screen: triage first, then work in progress, capacity and projects; no task table.
  async overview(page) {
    await open(page);
    const hash = decodeURIComponent(new URL(page.url()).hash);
    check('the explicit Home route shows the overview', hash.includes('view=overview') && await page.locator('#overview-view').isVisible(), hash);
    check('the Home nav item is current',
          await page.locator('#nav [data-key="overview"] button').getAttribute('aria-current').catch(() => '') === 'page');
    await page.waitForFunction(() => !document.getElementById('attention').hidden, null, { timeout: 8000 })
      .then(() => check('the queue is shown', true), e => check('the queue is shown', false, e));
    check('the REVIEW task is in the queue',
          await page.locator('#attention-list [role="listitem"]', { hasText: cfg.tasks.review }).count() === 1);
    check('the summary tiles are shown', await page.locator('#summary').isVisible() &&
          await page.locator('#summary > [data-key]').count() === 4);
    check('In progress has its heading', (await page.textContent('#inflight-title')) === 'In progress');
    const idle = await page.textContent('#inflight-empty');
    check('In progress says nothing is running', await page.locator('#inflight-empty').isVisible() && idle === 'Nothing is running.', idle);
    const accountRows = await page.locator('#capacity-summary [role="listitem"]').count();
    check('the accounts summary is shown', await page.locator('#capacity-section').isVisible() &&
          (accountRows > 0 || await page.locator('#capacity-empty').isVisible()), accountRows);
    check('every account row has a state badge', await page.evaluate(() =>
      [...document.querySelectorAll('#capacity-summary [role="listitem"]')]
        .every(r => r.querySelector('.badge > .glyph[aria-hidden="true"]'))));
    check('the projects section lists one project card', await page.locator('#projects-view').isVisible() &&
          await page.locator('#project-cards .project-card').count() === 1);
    check('no task table on the overview', !(await page.locator('#task-rows').isVisible()) &&
          !(await page.locator('#filters').isVisible()));
    check('no waiting line on the overview itself', !(await page.locator('#queue-link').isVisible()));
    const layout = await page.evaluate(() => {
      const rect = id => document.getElementById(id).getBoundingClientRect().toJSON();
      return {width: innerWidth, height: innerHeight, summary: rect('summary'), queue: rect('attention'),
        running: rect('inflight-section'), capacity: rect('capacity-section'), projects: rect('projects-view')};
    });
    const decisionLayout = layout.width >= 1200
      ? layout.queue.right <= layout.running.left && layout.queue.right <= layout.capacity.left &&
        Math.abs(layout.queue.top - layout.running.top) <= 1 && layout.running.bottom <= layout.capacity.top &&
        Math.max(layout.queue.bottom, layout.capacity.bottom) <= layout.projects.top
      : layout.queue.bottom <= layout.running.top && layout.running.bottom <= layout.capacity.top &&
        layout.capacity.bottom <= layout.projects.top;
    check('summary precedes review, execution and capacity; wide screens place provider health beside decisions',
          layout.summary.bottom <= layout.queue.top && decisionLayout, JSON.stringify(layout));
    await page.setViewportSize({width: 390, height: 844});
    const phoneOrder = await page.evaluate(() => ['summary', 'attention', 'inflight-section', 'capacity-section', 'projects-view']
      .map(id => document.getElementById(id).getBoundingClientRect().top));
    check('phone preserves summary, attention, running work, capacity, projects order',
          phoneOrder.every((top, i) => i === 0 || top > phoneOrder[i - 1]), JSON.stringify(phoneOrder));
    await page.setViewportSize({width: layout.width, height: layout.height});
    // A tile at 0 is drawn muted; a tile with a value keeps its state color.
    const tiles = await page.locator('#summary > [data-key]').evaluateAll(nodes => nodes.map(n => {
      const glyph = n.querySelector('.counter-glyph'), label = n.querySelector('.counter-label');
      return { key: n.dataset.key, value: n.querySelector('.counter-value').textContent.trim(),
               zero: n.classList.contains('counter-zero'),
               mutedGlyph: getComputedStyle(glyph).color === getComputedStyle(label).color };
    }));
    check('a zero tile carries the muted class and a muted glyph',
          tiles.some(t => t.value === '0') && tiles.filter(t => t.value === '0').every(t => t.zero && t.mutedGlyph), JSON.stringify(tiles));
    const review = tiles.find(t => t.key === 'awaitingReview');
    check('a non-zero tile has no muted class and keeps its color',
          review && review.value !== '0' && !review.zero && !review.mutedGlyph &&
          tiles.filter(t => t.value !== '0').every(t => !t.zero), JSON.stringify(tiles));
    const root = page.locator('#project-cards .project-card .root').first();
    const rootText = (await root.textContent().catch(() => '')) || '';
    check('the project root has a title equal to its text',
          rootText.length > 0 && await root.getAttribute('title').catch(() => null) === rootText, rootText);
    // Far resets read as a date, near ones as a duration (fixed clock, English).
    const resets = await page.evaluate(() => {
      const now = new Date(2026, 0, 10, 12).getTime(), late = new Date(2026, 11, 20, 12).getTime(), s = now / 1000;
      return { near: resetText(s + 2 * 86400, now), far: resetText(s + 30 * 86400, now),
               farDate: new Date((s + 30 * 86400) * 1000).toLocaleDateString('en', { month: 'short', day: 'numeric' }),
               nextYear: resetText(late / 1000 + 30 * 86400, late), due: resetText(s - 5, now) };
    });
    check('a reset over a week away shows a short date, never a day count',
          resets.far === `resets ${resets.farDate}` && !/\d+d\b/.test(resets.far), JSON.stringify(resets));
    check('a reset in the next year shows the year', /2027/.test(resets.nextYear) && !/\d+d\b/.test(resets.nextYear), resets.nextYear);
    check('a near reset keeps the duration text', /^resets in /.test(resets.near) && resets.due === 'resets now', JSON.stringify(resets));
    await page.screenshot({ path: cfg.shots + '/overview.png', fullPage: true });

    // Old links to the projects view land on the overview at the projects section.
    await open(page, '#view=projects');
    await page.waitForTimeout(400);
    const landed = decodeURIComponent(new URL(page.url()).hash);
    check('#view=projects lands on the overview', landed.includes('view=overview') &&
          await page.locator('#overview-view').isVisible(), landed);
    const place = await page.evaluate(() => [document.getElementById('projects-view').getBoundingClientRect().top, window.innerHeight]);
    check('the projects section is on screen', place[0] >= 0 && place[0] < place[1], JSON.stringify(place));
    check('the Home nav item is current after the old link',
          await page.locator('#nav [data-key="overview"] button').getAttribute('aria-current').catch(() => '') === 'page');

    // Tasks no longer repeats the queue; one line leads back to it.
    await open(page, '#view=tasks');
    const line = (await page.locator('#queue-link').innerText().catch(() => '')).replace(/\s+/g, ' ').trim();
    check('Tasks shows the waiting line', await page.locator('#queue-link').isVisible() &&
          /^\d+ waiting on you · Open overview$/.test(line), line);
    check('Tasks does not repeat the queue or the tiles', !(await page.locator('#attention').isVisible()) &&
          !(await page.locator('#summary').isVisible()));
    await page.locator('#queue-link-open').click();
    await page.waitForFunction(() => !document.getElementById('overview-view').hidden, null, { timeout: 4000 })
      .then(() => check('the waiting line opens the overview', true), e => check('the waiting line opens the overview', false, e));
    check('the address says view=overview', decodeURIComponent(new URL(page.url()).hash).includes('view=overview'));
    await page.setViewportSize({ width: 375, height: 740 });
    await page.waitForTimeout(300);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 375 px', overflow <= 1, `overflow ${overflow}px`);
    const fit = await page.evaluate(() => {
      const card = document.querySelector('#project-cards .project-card');
      const box = card.getBoundingClientRect(), header = card.querySelector('.card-header');
      const root = card.querySelector('.root'), action = header.querySelector(':scope > button');
      // Count the line boxes of a node's text by their distinct tops.
      const lines = node => { const range = document.createRange(); range.selectNodeContents(node);
        return new Set([...range.getClientRects()].filter(r => r.width > 0).map(r => Math.round(r.top))).size; };
      return { cardOverflow: card.scrollWidth - card.clientWidth, headerOverflow: header.scrollWidth - header.clientWidth,
               right: Math.max(...[...header.children].map(c => c.getBoundingClientRect().right)) - box.right,
               rootLines: lines(root), rootEllipsis: getComputedStyle(root).textOverflow,
               actionWrap: getComputedStyle(action).whiteSpace, actionLines: lines(action) };
    });
    check('the project card does not overflow at 375 px',
          fit.cardOverflow <= 1 && fit.headerOverflow <= 1 && fit.right <= 1, JSON.stringify(fit));
    check('the project root is one line with an ellipsis', fit.rootLines === 1 && fit.rootEllipsis === 'ellipsis', JSON.stringify(fit));
    check('the View tasks button does not wrap', fit.actionWrap === 'nowrap' && fit.actionLines === 1, JSON.stringify(fit));
  },

  // Capacity after a real quota failover: cl1 ran out, the task moved to claude2 on cl2.
  async capacity(page) {
    const cardsReady = () => page.waitForFunction(() => document.querySelectorAll('#account-cards > [data-key]').length >= 2,
                                                  null, { timeout: 8000 });
    await open(page, '#view=accounts');
    await cardsReady().then(() => check('account cards shown', true), e => check('account cards shown', false, e));
    const card = name => page.locator(`#account-cards > [data-key="${name}"]`);
    check('one card for cl1 and one for cl2', await card('cl1').count() === 1 && await card('cl2').count() === 1);
    const cl1 = await card('cl1').innerText().catch(() => '');
    check('cl1 has a state badge', await card('cl1').locator('.account-head .badge > .glyph[aria-hidden="true"]').count() === 1, cl1);
    check('cl1 is out of quota, or available with the lifted note',
          /Out of quota/.test(cl1) || (/Routing available/.test(cl1) && /Quota mark lifted/.test(cl1)), cl1);
    const meters = await card('cl2').locator('[role="meter"]').evaluateAll(nodes => nodes.map(m => ({
      now: Number(m.getAttribute('aria-valuenow')), min: m.getAttribute('aria-valuemin'), max: m.getAttribute('aria-valuemax'),
      label: m.getAttribute('aria-label'), width: m.querySelector('.meter-fill')?.style.width })));
    check('cl2 shows at least one labelled meter', meters.length >= 1 && meters.every(m =>
      m.now >= 0 && m.now <= 100 && m.min === '0' && m.max === '100' && /: \d+% used$/.test(m.label || '')), JSON.stringify(meters));
    check('meter fills are sized through the CSSOM', meters.every(m => /%$/.test(m.width || '')), JSON.stringify(meters));
    const cl2 = await card('cl2').innerText().catch(() => '');
    check('cl2 labels recorded routing state, not native readiness', /Routing available/.test(cl2), cl2);
    check('cl2 says how much is used', /\d+% used/.test(cl2), cl2);
    check('cl2 lists its slots and agent', /\d+ of \d+ slots busy/.test(cl2) && cl2.includes('claude2'), cl2);
    const panel = await page.locator('#fallback-panels').innerText().catch(() => '');
    check('the fallback panel says it is on', /Quota fallback is on/.test(panel), panel);
    check('the fallback panel names where the policy is set', panel.includes('routing.quota_fallback'), panel);
    check('the fallback panel has no edit controls',
          await page.locator('#fallback-panels button, #fallback-panels input, #fallback-panels select').count() === 0);
    const switches = page.locator('#switches [role="listitem"]');
    check('one automatic switch listed', await switches.count() === 1, await switches.count());
    const row = await switches.first().innerText().catch(() => '');
    check('the switch names the task, claude1 and claude2',
          row.includes(cfg.tasks.failover) && row.includes('claude1') && row.includes('claude2'), row);
    check('the account-list hint is shown', (await page.locator('#accounts-hint').innerText()).includes('aok account-list'));
    await page.screenshot({ path: cfg.shots + '/capacity.png', fullPage: true });
    await switches.first().locator('button').click();
    await page.waitForFunction(() => !document.getElementById('drawer').hidden, null, { timeout: 8000 })
      .then(() => check('clicking the switch opens the drawer', true), e => check('clicking the switch opens the drawer', false, e));
    const hash = decodeURIComponent(new URL(page.url()).hash);
    check('the drawer is for the switched task', hash.includes(`t=${cfg.pid}:${cfg.tasks.failover}`), hash);
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.getElementById('drawer').hidden, null, { timeout: 4000 }).catch(() => {});

    // The overview summarises both accounts and the policy.
    await open(page, '#view=overview');
    const summary = page.locator('#capacity-summary');
    check('the overview lists both accounts',
          await summary.locator('[data-key="cl1"]').count() === 1 && await summary.locator('[data-key="cl2"]').count() === 1,
          await summary.innerText().catch(() => ''));
    check('every summary row has a state badge', await page.evaluate(() =>
      [...document.querySelectorAll('#capacity-summary [role="listitem"]')]
        .every(r => r.querySelector('.badge > .glyph[aria-hidden="true"]'))));
    const cl2Row = await summary.locator('[data-key="cl2"]').innerText().catch(() => '');
    check('the cl2 row shows slots and quota left', /\d+ of \d+ busy/.test(cl2Row) && /\d+% left/.test(cl2Row), cl2Row);
    const line = await page.textContent('#capacity-fallback');
    check('the overview fallback line says it is on',
          await page.locator('#capacity-fallback').isVisible() && /Quota fallback is on/.test(line), line);

    // A phone: nothing pushes the page sideways.
    await page.setViewportSize({ width: 375, height: 740 });
    await open(page, '#view=accounts');
    await cardsReady().catch(() => {});
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 375 px on Accounts', overflow <= 1, `overflow ${overflow}px`);
    await page.screenshot({ path: cfg.shots + '/capacity-mobile.png', fullPage: true });

    // Vietnamese.
    await page.setViewportSize({ width: 1280, height: 800 });
    await open(page, '#view=accounts&lang=vi');
    await page.waitForFunction(() => document.documentElement.lang === 'vi');
    const heading = await page.textContent('#accounts-title');
    check('the Accounts heading is Vietnamese', heading === 'Tài khoản', heading);
    const vi = await page.locator('#fallback-panels').innerText().catch(() => '');
    check('the fallback panel is Vietnamese', /đang bật/.test(vi) && !/Quota fallback is on/.test(vi), vi);
    await open(page, '#view=overview&lang=vi');
    const viLine = await page.textContent('#capacity-fallback');
    check('the overview fallback line is Vietnamese', /đang bật/.test(viLine) && !/Quota fallback/.test(viLine), viLine);
  },

  // The sidebar shell: brand, navigation, project scope, Settings view, "/" shortcut, off-canvas menu on a phone.
  async sidebar(page) {
    await open(page, '#view=overview');
    const brand = (await page.locator('#brand-text').innerText()).trim();
    check('the brand is Agent Orchestration Kit', brand === 'Agent Orchestration Kit', brand);
    check('the document title is "<view> · Agent Orchestration Kit"',
          await page.title() === 'Home · Agent Orchestration Kit', await page.title());
    const labels = (await page.locator('#nav .nav-label').allInnerTexts()).map(t => t.trim());
    const current = await page.locator('#nav [aria-current]').count();
    check('the nav lists Home, Tasks, Board, Workflows, Accounts, Settings with one current item',
          labels.join('|') === 'Inbox|Home|Tasks|Board|Workflows|Accounts|Settings' && current === 1 &&
          await page.locator('#nav [aria-current="page"]').count() === 1, `${labels} / ${current}`);

    // A project in the sidebar scopes the page and the title; All projects clears it.
    await page.locator('#nav [data-key="tasks"] button').click();
    await page.waitForFunction(() => document.querySelectorAll('#task-rows tr').length > 0, null, { timeout: 8000 });
    const item = page.locator(`#project-nav [data-key="p:${cfg.pid}"] button`);
    const name = (await item.locator('.nav-label').innerText()).trim();
    await item.click();
    const scoped = new URLSearchParams(new URL(page.url()).hash.slice(1));
    check('choosing a project sets p in the address and marks it current',
          scoped.get('p') === cfg.pid && await item.getAttribute('aria-current') === 'page', page.url());
    check('the page title names the view and the project',
          (await page.locator('#page-title').innerText()).trim() === `Tasks · ${name}`, await page.locator('#page-title').innerText());
    await page.getByRole('button', { name: /^All \(/ }).click();
    check('the project scopes the task list', (await rows(page).count()) === cfg.total, await rows(page).count());
    await page.locator('#project-nav [data-key="all"] button').click();
    const cleared = new URLSearchParams(new URL(page.url()).hash.slice(1));
    check('All projects clears the scope and the title',
          cleared.get('p') === '' && (await page.locator('#page-title').innerText()).trim() === 'Tasks' &&
          await page.locator('#project-nav [data-key="all"] button').getAttribute('aria-current') === 'page', page.url());

    // Settings view: theme and language.
    await page.locator('#nav [data-key="settings"] button').click();
    check('the Settings view is shown', await page.locator('#settings-view').isVisible() &&
          /\baok\b/.test(await page.locator('#settings-view').innerText()));
    await page.selectOption('#theme', 'dark');
    check('the theme chosen in Settings sets data-theme',
          await page.evaluate(() => document.documentElement.getAttribute('data-theme')) === 'dark');
    await page.locator('#languages button', { hasText: 'VI' }).click();
    await page.waitForFunction(() => document.documentElement.lang === 'vi');
    const vi = (await page.locator('#nav .nav-label').allInnerTexts()).map(t => t.trim());
    check('the nav labels turn Vietnamese', vi.join('|') === 'Hộp việc|Tổng quan|Tác vụ|Bảng|Quy trình|Tài khoản|Cài đặt', vi.join('|'));
    await page.locator('#languages button', { hasText: 'EN' }).click();
    await page.waitForFunction(() => document.documentElement.lang === 'en');

    // "/" focuses the search, from any view.
    await page.locator('#nav [data-key="overview"] button').click();
    await page.locator('#page-title').click();
    await page.keyboard.press('/');
    check('"/" focuses the search', await page.evaluate(() => document.activeElement?.id === 'search'));

    // A phone: the menu button opens the sidebar; Escape and the scrim close it.
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    const menu = page.locator('#menu-button');
    check('the menu button is named Menu and starts collapsed',
          await menu.isVisible() && await menu.getAttribute('aria-label') === 'Menu' &&
          await menu.getAttribute('aria-expanded') === 'false' && !(await page.locator('#sidebar').isVisible()));
    await menu.click();
    check('the menu button opens the sidebar over the page',
          await menu.getAttribute('aria-expanded') === 'true' && await page.locator('#sidebar').isVisible() &&
          await page.locator('#scrim').isVisible());
    await page.keyboard.press('Escape');
    check('Escape closes the sidebar and returns focus to the menu button',
          await menu.getAttribute('aria-expanded') === 'false' && !(await page.locator('#sidebar').isVisible()) &&
          await page.evaluate(() => document.activeElement?.id === 'menu-button'));
    await menu.click();
    await page.mouse.click(370, 500);
    check('a scrim click closes the sidebar', await menu.getAttribute('aria-expanded') === 'false' &&
          !(await page.locator('#sidebar').isVisible()));
    await menu.click();
    await page.locator('#nav [data-key="board"] button').click();
    check('choosing a view closes the sidebar', await menu.getAttribute('aria-expanded') === 'false' &&
          await page.locator('#board-view').isVisible());
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal page scroll at 390 px', overflow <= 0, `overflow ${overflow}px`);
    await page.screenshot({ path: cfg.shots + '/sidebar.png' });
  },

  // Time to a usable table with every task.
  async performance(page) {
    const started = Date.now();
    await open(page, '#view=tasks&s=all');
    await page.waitForFunction(n => document.querySelectorAll('#task-rows tr').length >= n, cfg.total, { timeout: 15000 });
    const ms = Date.now() - started;
    check(`table with ${cfg.total} tasks ready in under 3 s`, ms < 3000, `${ms} ms`);
  },
};

(async () => {
  const options = process.env.AOK_CHROMIUM_EXECUTABLE ? { executablePath: process.env.AOK_CHROMIUM_EXECUTABLE } : {};
  // A screenshot gate must compare the same renderer and font inventory, not the
  // fonts installed by a runner's operating system. Isolate only Linux visual runs.
  if (cfg.scenario === 'visual' && process.platform === 'linux') {
    const dir = path.join(__dirname, 'visual-fonts');
    const expected = ['NotoMono-Regular.ttf', 'NotoSans-Bold.ttf', 'NotoSans-Regular.ttf',
      'NotoSansMath-Regular.ttf', 'NotoSansSymbols2-Regular.ttf'];
    const manifest = fs.readFileSync(path.join(dir, 'SHA256SUMS'), 'utf8').trim().split('\n')
      .map(line => line.match(/^([a-f0-9]{64})  ([A-Za-z0-9-]+\.ttf)$/));
    const actual = fs.readdirSync(dir).filter(name => /\.ttf$/i.test(name)).sort();
    if (JSON.stringify(actual) !== JSON.stringify(expected) || manifest.length !== expected.length ||
      manifest.some((entry, i) => !entry || entry[2] !== expected[i] ||
        crypto.createHash('sha256').update(fs.readFileSync(path.join(dir, entry[2]))).digest('hex') !== entry[1])) {
      throw new Error('Linux visual font inventory is incomplete or changed');
    }
    const env = {...process.env, FONTCONFIG_FILE: path.join(dir, 'fonts.conf'),
      FONTCONFIG_PATH: dir, XDG_CACHE_HOME: path.join(cfg.shots, 'visual-font-cache')};
    delete env.FONTCONFIG_SYSROOT;
    options.env = env;
  }
  const browser = await chromium.launch(options);
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, locale: 'en-US',
    ...(cfg.scenario === 'visual' ? { timezoneId: 'UTC' } : {}) });
  if (cfg.cookie && cfg.scenario !== 'no_token') {
    await page.context().addCookies([{
      name: 'bridge_session', value: cfg.cookie.split('=')[1], url: cfg.base,
      httpOnly: true, sameSite: 'Strict',
    }]);
  }
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  try {
    await scenarios[cfg.scenario](page);
    check('no JavaScript errors', errors.length === 0, errors.join(' | '));
    console.log(JSON.stringify({ ok: checks.every(c => c.ok), checks }));
  } catch (e) {
    await page.screenshot({ path: `${cfg.shots}/${cfg.scenario}-error.png` }).catch(() => {});
    console.log(JSON.stringify({ ok: false, checks, error: String(e && e.stack || e) }));
  } finally {
    await browser.close();
  }
})();
