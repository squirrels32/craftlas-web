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
  const rgbHex = (c, opacity = 1) => {
    const m = String(c || '').match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[ ,/]+/).filter(Boolean).map((x) => parseFloat(x));
    const a = (p.length >= 4 ? p[3] : 1) * opacity;
    if (a <= 0.01) return null;
    const hex = '#' + p.slice(0, 3).map((x) => Math.round(x).toString(16).padStart(2, '0')).join('').toUpperCase();
    return a >= 0.995 ? hex : hex + Math.round(a * 255).toString(16).padStart(2, '0').toUpperCase();
  };
  const ICON_FONT = /icon|awesome|material|feather|ionic|entypo|octicon|antdesign|evil|foundation|zocial|lucide/i;
  const isPress = (el, cs) => el.tagName === 'A' || el.tagName === 'BUTTON' || el.getAttribute('role') === 'button' ||
    el.getAttribute('role') === 'link' || el.getAttribute('role') === 'tab' || cs.cursor === 'pointer' || el.hasAttribute('onclick');
  let id = 0;
  function walk(el, parentId, depth, inPress, clip, parentOpacity = 1) {
    if (out.length >= maxNodes || !(el instanceof Element)) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return;
    if (/blur\(/.test(cs.filter || '') && !el.querySelector('input,textarea,button,[role=button],a')) return;   // decorative glow
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1 || r.right < 0 || r.left > vw) { return; }
    if (clip && (r.right <= clip.l + 1 || r.left >= clip.r - 1 || r.bottom <= clip.t + 1 || r.top >= clip.b - 1)) return;   // hidden by a clipping parent
    let myClip = clip;
    if (el !== document.body && el !== document.documentElement) {
      // hidden/clip crops both ways; a scroll area crops only across its scroll direction, so content further down a
      // vertical list (or along a horizontal carousel) is still drawn (the frame grows to fit it)
      const clipX = /(hidden|clip)/.test(cs.overflowX) || (/(scroll|auto)/.test(cs.overflowY) && !/(scroll|auto)/.test(cs.overflowX) && /(hidden|clip|scroll|auto)/.test(cs.overflowX));
      const clipY = /(hidden|clip)/.test(cs.overflowY);
      if (clipX || clipY) {
        myClip = { l: clipX ? Math.max(clip ? clip.l : -1e9, r.left) : (clip ? clip.l : -1e9), r: clipX ? Math.min(clip ? clip.r : 1e9, r.right) : (clip ? clip.r : 1e9),
                   t: clipY ? Math.max(clip ? clip.t : -1e9, r.top) : (clip ? clip.t : -1e9), b: clipY ? Math.min(clip ? clip.b : 1e9, r.bottom) : (clip ? clip.b : 1e9) };
      }
    }
    let ownText = Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').replace(/\s+/g, ' ').trim();
    let isPlaceholder = false;
    if (!ownText && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {
      ownText = (el.value || el.getAttribute('placeholder') || '').trim();
      isPlaceholder = !el.value && !!ownText;
    }
    const op = parseFloat(cs.opacity);
    const opacity = (Number.isFinite(op) ? op : 1) * parentOpacity;      // what you actually see, including parents
    if (opacity < 0.15 && !el.matches('input,textarea,button,[role=button],a')) return;   // near-invisible decoration
    const bg = rgbHex(cs.backgroundColor, opacity);
    // F3: icons — vector icons and icon-font glyphs are kept as icons (drawn as image crops of the screenshot)
    const isIcon = el.tagName === 'svg' || (ownText && (/[\uE000-\uF8FF]/.test(ownText) || ICON_FONT.test(cs.fontFamily)) && ownText.length <= 3);
    const sides = ['Top', 'Right', 'Bottom', 'Left'].map((sd) => (cs['border' + sd + 'Style'] !== 'none' && parseFloat(cs['border' + sd + 'Width'])) || 0);
    const bw = Math.max(...sides);
    const sideCol = ['Top', 'Right', 'Bottom', 'Left'][sides.findIndex((v) => v === bw)] || 'Top';
    const bc = bw ? rgbHex(cs['border' + sideCol + 'Color'], opacity) : null;
    const img = el.tagName === 'IMG' || (cs.backgroundImage && cs.backgroundImage !== 'none');
    // real controls (buttons, links, tabs) are always hotspots, even inside a tappable card; "pointer cursor only"
    // elements count only when they aren't already inside a hotspot
    const semantic = el.tagName === 'A' || el.tagName === 'BUTTON' || ['button', 'link', 'tab', 'switch', 'checkbox', 'radio', 'menuitem'].includes(el.getAttribute('role') || '') || el.hasAttribute('onclick');
    const press = semantic || (!inPress && isPress(el, cs));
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
        text: ownText && !isIcon ? ownText.slice(0, 200) : '', icon: isIcon,
        color: ownText ? (isPlaceholder ? (rgbHex(getComputedStyle(el, '::placeholder').color, opacity) || '#94A3B8') : rgbHex(cs.color, opacity)) : null,
        lineHeight: ownText ? (parseFloat(cs.lineHeight) || Math.round(parseFloat(cs.fontSize) * 1.25)) : null,
        ellipsis: ownText ? (cs.textOverflow === 'ellipsis' || (cs.webkitLineClamp && cs.webkitLineClamp !== 'none')) : false,
        textAlign: ownText && /center|right|end/.test(cs.textAlign) ? (cs.textAlign === 'end' ? 'right' : cs.textAlign) : null,
        strokeSides: bw && sides.some((v) => v !== bw) ? sides : null,
        fontSize: ownText ? Math.round(parseFloat(cs.fontSize)) : null, bold: ownText ? (parseInt(cs.fontWeight) >= 600) : false,
        fill: bg, stroke: bc, strokeWidth: bw || 0, radius: Math.round(radius), image: !!img, svg: el.tagName === 'svg',
        press, href: el.getAttribute('href') || null, label: el.getAttribute('aria-label') || null,
        testId: el.getAttribute('data-testid') || null,
      });
    }
    if (el.tagName === 'svg') return;
    for (const c of el.children) walk(c, myId, depth + 1, inPress || press, myClip, opacity);
  }
  const rootEl = rootSel ? (Array.from(document.querySelectorAll(rootSel)).pop() || document.body) : document.body;
  walk(rootEl, 0, 0, false, null);
  return { nodes: out, scrollHeight: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), url: location.href, title: document.title };
}

process.on('unhandledRejection', (e) => { console.log('warn ' + (e && e.message || e)); });
const vp = job.viewport || { width: 390, height: 844 };
// Restart the browser every N screens so memory can't build up over a long scan (job.restartEvery, 0 = never).
const restartEvery = Number.isFinite(job.restartEvery) ? job.restartEvery : 10;
let browser = null;
let page = null;
function closeWithTimeout(b) {
  let t;
  const timer = new Promise((r) => { t = setTimeout(r, 10000); t.unref(); });
  return Promise.race([b.close().catch(() => {}), timer]).finally(() => clearTimeout(t));
}
async function openBrowser() {
  if (browser) await closeWithTimeout(browser);
  browser = await chromium.launch({ executablePath: findChromium() });
  page = await browser.newPage({ viewport: vp, deviceScaleFactor: 1 });
}
await openBrowser();
// Resume (job.resume): keep screens a previous partial run already saved; render only the rest.
const results = [];
if (job.resume && fs.existsSync(outPath)) {
  try {
    const prev = JSON.parse(fs.readFileSync(outPath, 'utf8'));
    const same = prev.baseUrl === job.baseUrl && (prev.query || '') === (job.query || '') &&
      JSON.stringify(prev.viewport || {}) === JSON.stringify(vp);
    if (!same) {
      console.log('resume skipped: the earlier run used a different address or screen size');
    } else {
      const wanted = new Set(job.routes.map((r) => r.route));
      for (const pr of prev.routes || []) if (!pr.error && wanted.has(pr.route)) results.push(pr);
      console.log(`resume kept ${results.length} of ${job.routes.length} screens`);
    }
  } catch (e) { console.log('warn resume: ' + (e && e.message || e)); }
}
const doneRoutes = new Set(results.map((r) => r.route));
let renderedThisRun = 0;
for (const r of job.routes) {
  if (doneRoutes.has(r.route)) { console.log(`ok ${r.route} kept`); continue; }
  if (restartEvery > 0 && renderedThisRun > 0 && renderedThisRun % restartEvery === 0) {
    await openBrowser();
    console.log(`restart browser after ${renderedThisRun} screens`);
  }
  renderedThisRun += 1;
  const url = job.baseUrl.replace(/\/$/, '') + (r.route || '/') + (job.query ? (r.route.includes('?') ? '&' : '?') + job.query : '');
  const t0 = Date.now();
  try {
    await page.goto(url, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(job.settleMs || 1500);
    for (const d of (job.dismiss || [])) {          // close dev overlays/banners by accessibility label or exact text
      const loc = page.locator(`[aria-label="${d}"]`).or(page.getByText(d, { exact: true })).first();
      if (await loc.isVisible().catch(() => false)) { await loc.click({ timeout: 3000 }).catch(() => {}); await page.waitForTimeout(500); }
    }
    // Full-height capture: screens that scroll inside an inner scroll area are grown to their content height (≤ 3
    // screens) so everything below the fold renders (lazy lists included), then read and screenshotted in one go.
    let grown = false;
    if (job.fullHeight !== false) {
      const need = await page.evaluate(() => {
        let extra = 0;
        document.querySelectorAll('*').forEach((el) => {
          const cs = getComputedStyle(el);
          if (/(auto|scroll)/.test(cs.overflowY) && el.scrollHeight > el.clientHeight + 20) extra = Math.max(extra, el.scrollHeight - el.clientHeight);
        });
        return Math.max(extra, document.documentElement.scrollHeight - window.innerHeight);
      }).catch(() => 0);
      if (need > 20) {
        const h = Math.min(vp.height * 3, vp.height + need);
        await page.setViewportSize({ width: vp.width, height: Math.round(h) });
        await page.waitForTimeout(job.settleMs || 1500);
        grown = true;
      }
    }
    const data = await page.evaluate(extract, job.maxNodes || 1400);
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
    if (grown) { await page.setViewportSize(vp).catch(() => {}); }
    if (false) {
    }
    results.push({ ...r, url, finalUrl: data.url, title: data.title, scrollHeight: data.scrollHeight, nodes: data.nodes, shot, ms: Date.now() - t0 });
    fs.writeFileSync(outPath, JSON.stringify({ viewport: vp, baseUrl: job.baseUrl, query: job.query || '', routes: results, partial: true }));   // saved after every screen
    console.log(`ok ${r.route} ${data.nodes.length} nodes ${Date.now() - t0}ms`);
  } catch (e) {
    results.push({ ...r, url, error: String(e && e.message || e) });
    console.log(`fail ${r.route} ${e}`);
  }
}
fs.writeFileSync(outPath, JSON.stringify({ viewport: vp, baseUrl: job.baseUrl, query: job.query || '', routes: results }, null, 0));
await closeWithTimeout(browser);
process.exit(0);
