// Deep scan (render-first): open each route of a running web build headlessly at a device size and read the DOM
// into a layout spec (frames / text / rects with boxes, colours, radius, borders, pressables). App-agnostic.
// usage: node deep_scan_web.mjs <job.json> <out.json>
//   job = {appRoot, baseUrl, query, viewport:{width,height}, routes:[{name, route, file}], chromium?}
import { createRequire } from 'module';
import fs from 'fs';
import path from 'path';

const [,, jobPath, outPath] = process.argv;
const job = JSON.parse(fs.readFileSync(jobPath, 'utf8'));

function loadPlaywright() {
  for (const base of [path.join(job.appRoot || '.', 'package.json'), path.join(process.cwd(), 'package.json')]) {
    try { return createRequire(base)('playwright'); } catch (_) {}
  }
  throw new Error('Playwright is not installed (looked in the app and here). Install it with: npm i -D playwright');
}
const { chromium } = loadPlaywright();

function findChromium() {
  if (job.chromium && fs.existsSync(job.chromium)) return job.chromium;
  const root = path.join(process.env.HOME || '/root', '.cache', 'ms-playwright');
  try {
    for (const d of fs.readdirSync(root).sort().reverse()) {
      for (const cand of [path.join(root, d, 'chrome-headless-shell-linux64', 'chrome-headless-shell'), path.join(root, d, 'chrome-linux', 'chrome')]) {
        if (fs.existsSync(cand)) return cand;
      }
    }
  } catch (_) {}
  return undefined; // let Playwright use its own
}

// Runs inside the page: walk visible elements and keep the ones that draw something (text, fill, border, image, pressable).
function extract(arg) {
  const maxNodes = typeof arg === 'object' ? (arg.max || 900) : (arg || 900);
  const rootSel = typeof arg === 'object' ? arg.root : null;
  const out = [];
  const vw = window.innerWidth;
  const rgbHex = (c) => {
    const m = String(c || '').match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x));
    if (p.length === 4 && p[3] === 0) return null;
    return '#' + p.slice(0, 3).map((x) => Math.round(x).toString(16).padStart(2, '0')).join('').toUpperCase();
  };
  const isPress = (el, cs) => el.tagName === 'A' || el.tagName === 'BUTTON' || el.getAttribute('role') === 'button' ||
    el.getAttribute('role') === 'link' || el.getAttribute('role') === 'tab' || cs.cursor === 'pointer' || el.hasAttribute('onclick');
  let id = 0;
  function walk(el, parentId, depth, inPress) {
    if (out.length >= maxNodes || !(el instanceof Element)) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1 || r.right < 0 || r.left > vw) { return; }
    const ownText = Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').replace(/\s+/g, ' ').trim();
    const bg = rgbHex(cs.backgroundColor);
    const bw = parseFloat(cs.borderTopWidth) || 0;
    const bc = bw ? rgbHex(cs.borderTopColor) : null;
    const img = el.tagName === 'IMG' || (cs.backgroundImage && cs.backgroundImage !== 'none');
    const press = !inPress && isPress(el, cs);   // only the outermost tappable element is a hotspot
    const radius = parseFloat(cs.borderTopLeftRadius) || 0;
    const shadow = cs.boxShadow && cs.boxShadow !== 'none';
    const draws = ownText || bg || bc || img || press || shadow || el.tagName === 'svg';
    let myId = parentId;
    if (draws) {
      myId = ++id;
      if (press) el.setAttribute('data-fcds', String(myId));   // lets the crawler tap it later
      out.push({
        id: myId, parent: parentId, depth, tag: el.tagName.toLowerCase(),
        x: Math.round(r.left), y: Math.round(r.top + window.scrollY), w: Math.round(r.width), h: Math.round(r.height),
        text: ownText ? ownText.slice(0, 200) : '', color: ownText ? rgbHex(cs.color) : null,
        fontSize: ownText ? Math.round(parseFloat(cs.fontSize)) : null, bold: ownText ? (parseInt(cs.fontWeight) >= 600) : false,
        fill: bg, stroke: bc, strokeWidth: bw || 0, radius: Math.round(radius), image: !!img, svg: el.tagName === 'svg',
        press, href: el.getAttribute('href') || null, label: el.getAttribute('aria-label') || null,
        testId: el.getAttribute('data-testid') || null,
      });
    }
    if (el.tagName === 'svg') return;
    for (const c of el.children) walk(c, myId, depth + 1, inPress || press);
  }
  const rootEl = rootSel ? (Array.from(document.querySelectorAll(rootSel)).pop() || document.body) : document.body;
  walk(rootEl, 0, 0, false);
  return { nodes: out, scrollHeight: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), url: location.href, title: document.title };
}

process.on('unhandledRejection', (e) => { console.log('warn ' + (e && e.message || e)); });
const browser = await chromium.launch({ executablePath: findChromium() });
const vp = job.viewport || { width: 390, height: 844 };
const page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
const results = [];
for (const r of job.routes) {
  const url = job.baseUrl.replace(/\/$/, '') + (r.route || '/') + (job.query ? (r.route.includes('?') ? '&' : '?') + job.query : '');
  const t0 = Date.now();
  try {
    await page.goto(url, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(job.settleMs || 1500);
    for (const d of (job.dismiss || [])) {          // close dev overlays/banners by accessibility label or exact text
      const loc = page.locator(`[aria-label="${d}"]`).or(page.getByText(d, { exact: true })).first();
      if (await loc.isVisible().catch(() => false)) { await loc.click({ timeout: 3000 }).catch(() => {}); await page.waitForTimeout(500); }
    }
    const data = await page.evaluate(extract, job.maxNodes || 900);
    // Tap probe: tap each hotspot on a fresh copy of the page and record where it goes (exact navigation targets).
    if (job.probeTaps) {
      const presses = data.nodes.filter((n) => n.press).slice(0, job.maxTaps || 25);
      const base = new URL(page.url());
      for (const n of presses) {
        try {
          await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 }).catch(() => {});
          await page.waitForTimeout(700);
          for (const d of (job.dismiss || [])) {
            const loc = page.locator(`[aria-label="${d}"]`).or(page.getByText(d, { exact: true })).first();
            if (await loc.isVisible().catch(() => false)) await loc.click({ timeout: 2000 }).catch(() => {});
          }
          // ids are stable only if the page renders the same way; re-run extract to re-tag, then tap by id
          await page.evaluate(extract, job.maxNodes || 900);
          const el = page.locator(`[data-fcds="${n.id}"]`).first();
          if (!(await el.isVisible().catch(() => false))) { n.tap = { result: 'not-found' }; continue; }
          const before = page.url();
          const dialogsBefore = await page.locator('[role="dialog"], [aria-modal="true"]').count().catch(() => 0);
          await el.click({ timeout: 2500 }).catch(() => {});
          await page.waitForTimeout(job.tapWaitMs || 1200);
          const after = page.url();
          const dialogs = await page.locator('[role="dialog"], [aria-modal="true"]').count().catch(() => 0);
          if (after !== before) { const u = new URL(after); n.tap = { result: 'navigate', path: u.pathname }; }
          else if (dialogs > dialogsBefore) {
            // capture the popup itself so it can be drawn as an overlay frame
            const dlg = await page.evaluate(extract, { max: 400, root: '[role="dialog"], [aria-modal="true"]' }).catch(() => null);
            n.tap = { result: 'dialog', dialog: dlg ? dlg.nodes : null };
          }
          else n.tap = { result: 'same' };
        } catch (e) { n.tap = { result: 'error' }; }
      }
      await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 }).catch(() => {});
    }
    let shot = null;
    if (job.shotsDir) {
      shot = path.join(job.shotsDir, (r.name || 'route').replace(/[^\w.-]+/g, '_') + '.png');
      await page.screenshot({ path: shot, fullPage: true }).catch(() => { shot = null; });
    }
    results.push({ ...r, url, finalUrl: data.url, title: data.title, scrollHeight: data.scrollHeight, nodes: data.nodes, shot, ms: Date.now() - t0 });
    fs.writeFileSync(outPath, JSON.stringify({ viewport: vp, routes: results, partial: true }));   // saved after every screen
    console.log(`ok ${r.route} ${data.nodes.length} nodes ${Date.now() - t0}ms`);
  } catch (e) {
    results.push({ ...r, url, error: String(e && e.message || e) });
    console.log(`fail ${r.route} ${e}`);
  }
}
fs.writeFileSync(outPath, JSON.stringify({ viewport: vp, routes: results }, null, 0));
await Promise.race([browser.close().catch(() => {}), new Promise((r) => setTimeout(r, 10000))]);
process.exit(0);
