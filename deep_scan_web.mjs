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
    // A sentence with an inline styled word inside (<Text>…<Text bold>Profile</Text>…</Text>) is ONE text block:
    // take the whole sentence and don't draw the inline word separately (it would land on top of the sentence).
    const inlineKids = Array.from(el.children).filter((k) => getComputedStyle(k).display === 'inline' && k.textContent.trim());
    let inlineMerged = false;
    if (ownText && inlineKids.length && inlineKids.length === el.children.length) {
      ownText = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
      inlineMerged = true;
    }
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
      const isField = (el.tagName === 'INPUT' && !/^(checkbox|radio|button|submit|hidden|file|range|color)$/i.test(el.type || '')) || el.tagName === 'TEXTAREA';
      if (press || isField) el.setAttribute('data-fcds', String(myId));   // lets the crawler tap/type into it later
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
        field: isField ? { type: (el.type || 'text').toLowerCase(), placeholder: el.getAttribute('placeholder') || '',
                           name: el.getAttribute('name') || '', autocomplete: el.getAttribute('autocomplete') || '',
                           inputMode: el.getAttribute('inputmode') || '', label: el.getAttribute('aria-label') || '',
                           padL: Math.round(parseFloat(cs.paddingLeft) || 0), align: cs.textAlign } : null,
      });
    }
    if (el.tagName === 'svg') return;
    if (inlineMerged) return;
    for (const c of el.children) walk(c, myId, depth + 1, inPress || press, myClip, opacity);
  }
  const rootEl = rootSel ? (Array.from(document.querySelectorAll(rootSel)).pop() || document.body) : document.body;
  walk(rootEl, 0, 0, false, null);
  return { nodes: out, scrollHeight: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight), url: location.href, title: document.title };
}

process.on('unhandledRejection', (e) => { console.log('warn ' + (e && e.message || e)); });
// Phone-frame mode (job.frame = {width, height, growTo}): the app renders itself inside a phone preview (its real mobile
// header, tab bar and system buttons). The phone screen is found by its size, grown to fit the content, and is the root.
const FRAME = job.frame && job.frame.width ? job.frame : null;
// window height = phone height, so CSS like minHeight:'100vh' sizes like on a real phone (a tall window made such
// screens stretch and the phone grow to the cap); only the phone screen element itself is grown to fit content
const vp = FRAME ? { width: FRAME.width + 240, height: FRAME.height } : (job.viewport || { width: 390, height: 844 });
const outVp = FRAME ? { width: FRAME.width, height: FRAME.height } : vp;
async function prepPhone() {
  if (!FRAME) return null;
  const res = await page.evaluate((f) => {
    const all = Array.from(document.querySelectorAll('div'));
    const scr = all.find((e) => { const q = e.getBoundingClientRect(); return Math.abs(q.width - f.width) < 2 && Math.abs(q.height - f.height) < 2; });
    if (!scr) return null;
    scr.setAttribute('data-fc-screen', '1');
    let need = 0;
    scr.querySelectorAll('*').forEach((el) => { const cs = getComputedStyle(el);
      if (/(auto|scroll)/.test(cs.overflowY) && el.scrollHeight > el.clientHeight + 20) need = Math.max(need, el.scrollHeight - el.clientHeight); });
    need = Math.min(need, f.height * ((f.growTo || 3) - 1));
    if (need > 20) {
      const grow = (el) => { const h = el.getBoundingClientRect().height; el.style.height = (h + need) + 'px'; el.style.maxHeight = 'none'; };
      let a = scr; for (let i = 0; i < 2 && a; i++) { grow(a); a = a.parentElement; }     // screen + bezel
    }
    const q = scr.getBoundingClientRect();
    return { left: q.left + window.scrollX, top: q.top + window.scrollY, width: q.width, height: q.height, grown: need };
  }, FRAME).catch(() => null);
  if (res && res.grown > 20) await page.waitForTimeout(job.settleMs || 1500);
  if (res) { const q = await page.locator('[data-fc-screen="1"]').first().boundingBox().catch(() => null); if (q) { res.left = q.x; res.top = q.y; res.height = q.height; } }
  return res;
}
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
      JSON.stringify(prev.viewport || {}) === JSON.stringify(outVp);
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
    const phone = await prepPhone();
    if (FRAME && !phone) throw new Error('phone screen not found (check webPreview.frame size)');
    if (!FRAME && job.fullHeight !== false) {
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
    const data = await page.evaluate(extract, phone ? { max: job.maxNodes || 1400, root: '[data-fc-screen="1"]' } : (job.maxNodes || 1400));
    // Screenshot NOW, in exactly the state the elements were read in (icon crops are cut from it by position).
    // Taking it after the tap probe reloaded the page shifted the layout and every icon crop was off.
    let shot = null;
    if (job.shotsDir) {
      shot = path.join(job.shotsDir, (r.name || 'route').replace(/[^\w.-]+/g, '_') + '.png');
      if (phone) {
        // the phone can be taller than the window: enlarge the window just for the shot, hide everything outside the
        // phone (dev pills/overlays), shoot, then restore — element positions inside the phone don't change
        await page.addStyleTag({ content: 'body *{visibility:hidden !important}[data-fc-screen],[data-fc-screen] *{visibility:visible !important}' }).catch(() => {});
        await page.setViewportSize({ width: vp.width, height: Math.ceil(phone.top + phone.height + 4) }).catch(() => {});
        await page.waitForTimeout(400);
        const q = await page.locator('[data-fc-screen="1"]').first().boundingBox().catch(() => null);
        const clip = q ? { x: q.x, y: q.y, width: q.width, height: q.height } : { x: phone.left, y: phone.top, width: phone.width, height: phone.height };
        await page.screenshot({ path: shot, clip }).catch(() => { shot = null; });
        await page.setViewportSize(vp).catch(() => {});
      } else await page.screenshot({ path: shot, fullPage: true }).catch(() => { shot = null; });
    }
    if (phone) {                                    // positions relative to the phone screen
      for (const nd of data.nodes) { nd.x = Math.round(nd.x - phone.left); nd.y = Math.round(nd.y - phone.top); }
      data.scrollHeight = Math.round(phone.height);
    }
    // Field probe: for each text field, type a realistic sample value on a fresh copy of the page and capture the whole
    // screen afterwards (enabled buttons, suggestions, extra fields) — drawn as a "filled" state frame in the wireframe.
    if (job.probeFields !== false) {
      const sample = (f) => {
        const k = [f.type, f.placeholder, f.name, f.autocomplete, f.inputMode, f.label].join(' ').toLowerCase();
        if (/email/.test(k)) return 'alex.morgan@example.com';
        if (/tel|phone|mobile/.test(k)) return '(512) 555-0142';
        if (/pass/.test(k)) return 'Sample-pass-123';
        if (/otp|code|pin|verif/.test(k)) return '123456';
        if (/zip|postal/.test(k)) return '78701';
        if (/(address|street|pickup|drop|from|to\b|location|city)/.test(k)) return '200 Congress Ave, Austin, TX';
        if (/(price|amount|budget|\$|number|qty|quantity|year)/.test(k) || f.type === 'number' || f.inputMode === 'numeric' || f.inputMode === 'decimal') return '250';
        if (/date/.test(k) || f.type === 'date') return '2026-12-15';
        if (/search|filter|find/.test(k) || f.type === 'search') return 'Austin';
        if (/(name|full name|first|last)/.test(k)) return 'Alex Morgan';
        if (/(url|website|link)/.test(k) || f.type === 'url') return 'https://example.com';
        return 'Sample text';
      };
      const fields = data.nodes.filter((n) => n.field).slice(0, job.maxFields || 6);
      for (const n of fields) {
        try {
          await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 }).catch(() => {});
          await page.waitForTimeout(700);
          for (const d of (job.dismiss || [])) {
            const loc = page.locator(`[aria-label="${d}"]`).or(page.getByText(d, { exact: true })).first();
            if (await loc.isVisible().catch(() => false)) await loc.click({ timeout: 2000 }).catch(() => {});
          }
          const ph = await prepPhone();
          await page.evaluate(extract, ph ? { max: job.maxNodes || 1400, root: '[data-fc-screen="1"]' } : (job.maxNodes || 1400));
          const el = page.locator(`[data-fcds="${n.id}"]`).first();
          if (!(await el.isVisible().catch(() => false))) { n.fill_state = { result: 'not-found' }; continue; }
          const value = sample(n.field);
          const before = page.url();
          await el.click({ timeout: 2500 }).catch(() => {});
          await el.fill('').catch(() => {});
          await el.pressSequentially(value, { delay: 15 }).catch(() => {});
          await page.waitForTimeout(job.fieldWaitMs || 1500);
          const ph2 = FRAME ? await page.locator('[data-fc-screen="1"]').first().boundingBox().catch(() => null) : null;
          const after = await page.evaluate(extract, ph2 ? { max: job.maxNodes || 1400, root: '[data-fc-screen="1"]' } : (job.maxNodes || 1400));
          if (ph2) for (const nd of after.nodes) { nd.x = Math.round(nd.x - ph2.x); nd.y = Math.round(nd.y - ph2.y); }
          let fshot = null;
          if (job.shotsDir) {
            fshot = path.join(job.shotsDir, (r.name || 'route').replace(/[^\w.-]+/g, '_') + `__field${n.id}.png`);
            if (ph2) {
              await page.addStyleTag({ content: 'body *{visibility:hidden !important}[data-fc-screen],[data-fc-screen] *{visibility:visible !important}' }).catch(() => {});
              await page.setViewportSize({ width: vp.width, height: Math.ceil(ph2.y + ph2.height + 4) }).catch(() => {});
              await page.waitForTimeout(300);
              const q3 = await page.locator('[data-fc-screen="1"]').first().boundingBox().catch(() => null) || ph2;
              await page.screenshot({ path: fshot, clip: { x: q3.x, y: q3.y, width: q3.width, height: q3.height } }).catch(() => { fshot = null; });
              await page.setViewportSize(vp).catch(() => {});
            }
            else await page.screenshot({ path: fshot }).catch(() => { fshot = null; });
          }
          n.fill_state = { result: page.url() !== before ? 'navigate' : 'state', value, nodes: after.nodes, shot: fshot,
                     height: ph2 ? Math.round(ph2.height) : null };
        } catch (e) { n.fill_state = { result: 'error' }; }
      }
    }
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
          const ph2 = await prepPhone();
          await page.evaluate(extract, ph2 ? { max: job.maxNodes || 1400, root: '[data-fc-screen="1"]' } : (job.maxNodes || 1400));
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
    if (grown) { await page.setViewportSize(vp).catch(() => {}); }
    // Native chrome pass: some apps draw their bottom tab bar only in a mobile/preview mode. Open the route in that
    // mode (setting webPreview.chromeQuery), find the tab bar (elements with role="tab"), and capture it exactly:
    // an image of the bar plus each tab's box/label/selected state for hotspots.
    let chrome = null;
    if (job.chromeQuery && r.tabChrome) {
      try {
        const cu = job.baseUrl.replace(/\/$/, '') + (r.route || '/') + (r.route.includes('?') ? '&' : '?') + job.chromeQuery;
        await page.setViewportSize({ width: Math.max(vp.width, 480), height: Math.max(vp.height, 1000) });
        await page.goto(cu, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => {});
        await page.waitForTimeout(job.settleMs || 1500);
        for (const d of (job.dismiss || [])) {
          const loc = page.locator(`[aria-label="${d}"]`).or(page.getByText(d, { exact: true })).first();
          if (await loc.isVisible().catch(() => false)) { await loc.click({ timeout: 3000 }).catch(() => {}); await page.waitForTimeout(500); }
        }
        const info = await page.evaluate(() => {
          const tabs = Array.from(document.querySelectorAll('[role="tab"]')).filter((t) => t.getBoundingClientRect().width > 0);
          if (tabs.length < 2) return null;
          // the bar = closest common ancestor of the tabs, widened to the full-width shell that holds it
          let bar = tabs[0].parentElement;
          while (bar && !tabs.every((t) => bar.contains(t))) bar = bar.parentElement;
          if (!bar) return null;
          const tw = bar.getBoundingClientRect().width;
          while (bar.parentElement && Math.abs(bar.parentElement.getBoundingClientRect().width - tw) < 2 &&
                 bar.parentElement.getBoundingClientRect().height < 140) bar = bar.parentElement;
          const br = bar.getBoundingClientRect();
          bar.setAttribute('data-fc-tabbar', '1');
          const lowest = Math.max(...tabs.map((t) => t.getBoundingClientRect().bottom));
          return { w: br.width, h: br.height, top: br.top, atBottom: lowest > window.innerHeight * 0.5,
                   tabs: tabs.map((t) => { const q = t.getBoundingClientRect();
                     return { x: q.left - br.left, y: q.top - br.top, w: q.width, h: q.height,
                              label: t.getAttribute('aria-label') || t.textContent.trim(),
                              selected: t.getAttribute('aria-selected') === 'true' }; }) };
        });
        if (info && info.atBottom && job.shotsDir) {
          const img = path.join(job.shotsDir, 'chrome_' + (r.name || 'route').replace(/[^\w.-]+/g, '_') + '.png');
          await page.locator('[data-fc-tabbar="1"]').first().screenshot({ path: img }).catch(() => {});
          if (fs.existsSync(img)) chrome = { ...info, img };
        }
      } catch (e) { console.log('warn chrome ' + (e && e.message || e)); }
      await page.setViewportSize(vp).catch(() => {});
    }
    results.push({ ...r, url, finalUrl: data.url, title: data.title, scrollHeight: data.scrollHeight, nodes: data.nodes, shot, chrome, ms: Date.now() - t0 });
    fs.writeFileSync(outPath, JSON.stringify({ viewport: outVp, baseUrl: job.baseUrl, query: job.query || '', routes: results, partial: true }));   // saved after every screen
    console.log(`ok ${r.route} ${data.nodes.length} nodes ${Date.now() - t0}ms`);
  } catch (e) {
    results.push({ ...r, url, error: String(e && e.message || e) });
    console.log(`fail ${r.route} ${e}`);
  }
}
fs.writeFileSync(outPath, JSON.stringify({ viewport: outVp, baseUrl: job.baseUrl, query: job.query || '', routes: results }, null, 0));
await closeWithTimeout(browser);
process.exit(0);
