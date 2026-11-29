/* Asset window: "+ New workbench" (#fcWbNewBtn) opens a movable, resizable window inside the canvas (#stage).
 * Each window owns one artboard in this app's Workbench. Its tools add real wireframe layers (frame, rectangle,
 * ellipse, text, button, card) into that artboard, and the window shows a live preview of the artboard.
 * Nothing leaves the Workbench until it is staged and synced, like any other Workbench layer. */
(function () {
  if (window.__fcAssetWindowInit) return;
  window.__fcAssetWindowInit = true;

  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : 'expo-ui';
  if (APP === 'hextech-shield-tv') APP = 'hextech-shield-tv-dev';
  var PORT = Number(location.port) || 8445;
  var BASE = location.protocol + '//' + location.hostname + ':' + (location.protocol === 'http:' ? (window.FC_PROXY_HTTP_PORT || 8082) : (window.FC_PROXY_HTTPS_PORT || 8445));
  var count = 0;
  // Pages mode: each workbench is a real page ("WB · name") shown on the main canvas. Trying it on Craftlas first.
  var PAGES = APP === 'figcraft_android';
  window.__fcWbPagesMode = PAGES;
  var PG = { pages: [], current: 0, main: [], loaded: false, busy: false, lastMain: 0, wasOn: null, renaming: false };
  var LASTWB = 'fcWbLastPage:' + APP;

  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function toast(msg, kind) { try { if (typeof showStudioToast === 'function') showStudioToast(msg, kind || 'info'); } catch (_) { } }

  async function wb(body) {
    var res = await fetch(BASE + '/api/proto/mutate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ appId: APP, studioPort: PORT, op: 'wb_tool' }, body))
    });
    var d = await res.json().catch(function () { return {}; });
    if (!res.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + res.status));
    return d;
  }
  async function bounds(id) {
    var r = await fetch('/api/node-subtree?id=' + encodeURIComponent(id), { cache: 'no-store' });
    var d = await r.json().catch(function () { return {}; });
    var n = d && (d.node || d);
    return (n && n.absoluteBounds) || null;
  }

  function css() {
    if (document.getElementById('fcAwCss')) return;
    var st = document.createElement('style'); st.id = 'fcAwCss';
    st.textContent =
      '.fc-aw{position:absolute;z-index:70;display:flex;flex-direction:column;min-width:340px;min-height:280px;background:linear-gradient(180deg,#171a26 0%,#11131b 100%);border:1px solid rgba(148,163,184,.14);border-radius:16px;box-shadow:0 0 0 1px rgba(0,0,0,.4),0 30px 80px -10px rgba(0,0,0,.75),inset 0 1px 0 rgba(255,255,255,.05);overflow:hidden;font:500 12px Inter,system-ui,sans-serif;color:#e2e8f0;}' +
      '.fc-aw-head{display:flex;align-items:center;gap:10px;height:44px;padding:0 10px 0 14px;cursor:grab;user-select:none;flex-shrink:0;}' +
      '.fc-aw-head,.fc-aw-tools{zoom:.8;}' +   /* header + Add shape bar at 80% size */
      '.fc-aw-head.drag{cursor:grabbing;}' +
      '.fc-aw-ic{width:24px;height:24px;border-radius:7px;display:grid;place-items:center;background:linear-gradient(135deg,#6366f1,#8b5cf6);box-shadow:0 4px 12px rgba(99,102,241,.45);flex-shrink:0;}' +
      '.fc-aw-ic svg{width:13px;height:13px;stroke:#fff;}' +
      '.fc-aw-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#f1f5f9;font:650 13px Inter,sans-serif;letter-spacing:-.01em;pointer-events:none;}' +
      '.fc-aw-x{margin-left:auto;width:28px;height:28px;border-radius:8px;border:0;background:transparent;color:#64748b;cursor:pointer;display:grid;place-items:center;font-size:13px;transition:background .15s,color .15s;}' +
      '.fc-aw-x:hover{background:rgba(239,68,68,.14);color:#fca5a5;}' +
      '.fc-aw-tools{position:relative;margin:0 12px;flex-shrink:0;z-index:5;}' +
      '.fc-aw-dd{display:inline-flex;align-items:center;gap:8px;height:34px;padding:0 12px 0 10px;border-radius:10px;border:1px solid rgba(129,140,248,.35);background:linear-gradient(180deg,rgba(99,102,241,.22),rgba(99,102,241,.12));color:#e0e7ff;cursor:pointer;font:600 12px Inter,sans-serif;transition:background .15s,border-color .15s;}' +
      '.fc-aw-dd:hover:not(:disabled),.fc-aw-tools.open .fc-aw-dd{border-color:#818cf8;background:rgba(99,102,241,.32);color:#fff;}' +
      '.fc-aw-dd .pl{width:18px;height:18px;border-radius:6px;display:grid;place-items:center;background:#6366f1;color:#fff;font-size:14px;line-height:1;}' +
      '.fc-aw-dd .cv{width:12px;height:12px;stroke:currentColor;fill:none;stroke-width:2.2;opacity:.75;transition:transform .15s;}' +
      '.fc-aw-tools.open .fc-aw-dd .cv{transform:rotate(180deg);}' +
      '.fc-aw-dd:disabled{opacity:.5;cursor:default;}' +
      '.fc-aw-menu{position:absolute;left:0;top:40px;min-width:190px;padding:5px;display:none;flex-direction:column;gap:1px;background:#161925;border:1px solid rgba(148,163,184,.16);border-radius:12px;box-shadow:0 18px 40px rgba(0,0,0,.6);}' +
      '.fc-aw-tools.open .fc-aw-menu{display:flex;}' +
      '.fc-aw-menu button{display:flex;align-items:center;gap:10px;height:32px;padding:0 10px;border-radius:8px;border:0;background:transparent;color:#cbd5e1;cursor:pointer;font:500 12px Inter,sans-serif;text-align:left;white-space:nowrap;}' +
      '.fc-aw-menu button svg{width:15px;height:15px;stroke:currentColor;fill:none;stroke-width:1.8;color:#818cf8;}' +
      '.fc-aw-menu button:hover:not(:disabled){background:rgba(129,140,248,.16);color:#fff;}' +
      '.fc-aw-menu button:disabled{opacity:.4;cursor:default;}' +
      '.fc-aw-body{flex:1;min-height:0;display:flex;gap:12px;padding:12px;}' +
      '.fc-aw-prev{position:relative;flex:1;min-width:0;display:flex;align-items:center;justify-content:center;border-radius:12px;overflow:hidden;background-color:#0a0c12;background-image:radial-gradient(rgba(148,163,184,.13) 1px,transparent 1px);background-size:16px 16px;box-shadow:inset 0 0 0 1px rgba(148,163,184,.1);}' +
      '.fc-aw-hl{position:absolute;pointer-events:none;border:2px solid #818cf8;background:rgba(129,140,248,.18);border-radius:3px;box-shadow:0 0 0 1px rgba(0,0,0,.5),0 0 12px rgba(129,140,248,.7);transition:all .12s ease;}' +
      '.fc-aw-prev img{max-width:calc(100% - 24px);max-height:calc(100% - 24px);object-fit:contain;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.5);}' +
      '.fc-aw-prev .ph{display:flex;flex-direction:column;align-items:center;gap:10px;color:#64748b;font-size:12px;text-align:center;padding:20px;line-height:1.5;max-width:220px;}' +
      '.fc-aw-prev .ph::before{content:"";width:40px;height:40px;border-radius:12px;border:1.5px dashed rgba(129,140,248,.45);background:rgba(129,140,248,.06);}' +
      '.fc-aw-side{width:160px;flex-shrink:0;display:flex;flex-direction:column;min-height:0;}' +
      '.fc-aw-side h4{margin:2px 2px 8px;color:#64748b;font:700 10px Inter,sans-serif;letter-spacing:.09em;text-transform:uppercase;}' +
      '.fc-aw-list{flex:1;min-height:0;overflow:auto;display:flex;flex-direction:column;gap:2px;scrollbar-width:thin;}' +
      '.fc-aw-list .it{display:flex;align-items:center;gap:8px;padding:7px 9px;border-radius:8px;color:#cbd5e1;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer;transition:background .12s;}' +
      '.fc-aw-list .it::before{content:"";flex:none;width:6px;height:6px;border-radius:2px;background:#818cf8;opacity:.7;}' +
      '.fc-aw-list .it:hover{background:rgba(129,140,248,.14);color:#fff;}' +
      '.fc-aw-list .empty{color:#475569;font-size:11.5px;padding:6px 2px;line-height:1.5;}' +
      '.fc-aw-foot{display:flex;align-items:center;gap:7px;padding:9px 14px;border-top:1px solid rgba(148,163,184,.08);background:rgba(2,6,23,.35);color:#64748b;font-size:11px;flex-shrink:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '.fc-aw-foot::before{content:"";width:6px;height:6px;border-radius:50%;background:#34d399;box-shadow:0 0 6px #34d399;flex:none;}' +
      '.fc-aw-rz{position:absolute;right:3px;bottom:3px;width:12px;height:12px;cursor:nwse-resize;border-right:2px solid rgba(148,163,184,.35);border-bottom:2px solid rgba(148,163,184,.35);border-radius:0 0 4px 0;}';
    document.head.appendChild(st);
  }

  var KINDS = [
    { key: 'frame', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3v18M17 3v18M3 7h18M3 17h18"/></svg> Frame', kind: 'frame', w: 240, h: 140, name: 'Frame' },
    { key: 'rect', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="6" width="16" height="12" rx="1.5"/></svg> Rectangle', kind: 'rectangle', w: 160, h: 90, name: 'Rectangle' },
    { key: 'ellipse', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8"/></svg> Ellipse', kind: 'ellipse', w: 90, h: 90, name: 'Ellipse' },
    { key: 'text', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><path d="M5 6h14M12 6v13M9 19h6"/></svg> Text', kind: 'text', w: 160, h: 30, name: 'Text', text: 'Text' },
    { key: 'button', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="8" width="18" height="8" rx="4"/><path d="M9 12h6"/></svg> Button', kind: 'rectangle', w: 180, h: 48, name: 'Button', props: { cornerRadius: 12, fill: '#818CF8' } },
    { key: 'card', label: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M4 10h16"/></svg> Card', kind: 'rectangle', w: 300, h: 160, name: 'Card', props: { cornerRadius: 16, fill: '#1A2334' } }
  ];

  var GEOM_KEY = 'fcAwGeom';
  function loadGeom() {
    var d = { left: 40, top: 40, width: 560, height: 420 };
    try { var g = JSON.parse(localStorage.getItem(GEOM_KEY) || 'null'); if (g && isFinite(g.left) && isFinite(g.top)) d = { left: +g.left, top: +g.top, width: +g.width || 560, height: +g.height || 420 }; } catch (_) { }
    var st = document.getElementById('stage');   // keep it on screen if the stage got smaller
    if (st && st.clientWidth) {
      d.width = Math.min(d.width, st.clientWidth); d.height = Math.min(d.height, st.clientHeight);
      d.left = Math.max(0, Math.min(d.left, st.clientWidth - 120)); d.top = Math.max(0, Math.min(d.top, st.clientHeight - 60));
    }
    return d;
  }
  function saveGeom(el) {
    try { localStorage.setItem(GEOM_KEY, JSON.stringify({ left: el.offsetLeft, top: el.offsetTop, width: el.offsetWidth, height: el.offsetHeight })); } catch (_) { }
    allWins().forEach(function (w) { if (w !== el) { w.style.left = el.style.left || (el.offsetLeft + 'px'); w.style.top = el.style.top || (el.offsetTop + 'px'); w.style.width = el.offsetWidth + 'px'; w.style.height = el.offsetHeight + 'px'; } });
  }
  function openWindow() {
    css();
    var stage = document.getElementById('stage');
    if (!stage) { toast('The canvas is not ready yet', 'amber'); return; }
    count += 1;
    var w = { artId: 0, nextY: 24, items: [], busy: false };
    var el = document.createElement('div');
    el.className = 'fc-aw';
    // Position and size are remembered (this browser, every app): new windows and reloads open where you left it.
    var g = loadGeom();
    el.style.left = g.left + 'px'; el.style.top = g.top + 'px';
    el.style.width = g.width + 'px'; el.style.height = g.height + 'px';
    var title = 'Assets ' + (count < 10 ? '0' + count : count);
    el.dataset.title = title; el.dataset.n = String(count);
    el.innerHTML =
      '<div class="fc-aw-head"><span class="fc-aw-ic"><svg viewBox="0 0 24 24" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/></svg></span><span class="fc-aw-name">' + esc(title) + '</span><button type="button" class="fc-aw-x" title="Close window (the layers stay in the Workbench)">✕</button></div>' +
      '<div class="fc-aw-tools"><button type="button" class="fc-aw-dd" title="Add a shape to this asset set"><span class="pl">+</span>Add shape<svg class="cv" viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></button>' +
      '<div class="fc-aw-menu">' + KINDS.map(function (k) { return '<button type="button" data-k="' + k.key + '">' + k.label + '</button>'; }).join('') + '</div></div>' +
      '<div class="fc-aw-body"><div class="fc-aw-prev"></div></div>' +
      '<div class="fc-aw-foot">Saved to the Workbench · stage and sync to add to the wireframe</div>' +
      '<div class="fc-aw-rz" title="Resize"></div>';
    stage.appendChild(el);
    ['mousedown', 'pointerdown', 'wheel', 'click', 'contextmenu', 'keydown'].forEach(function (ev) { el.addEventListener(ev, function (e) { e.stopPropagation(); }); });

    var prev = el.querySelector('.fc-aw-prev'), list = document.createElement('div') /* asset list panel removed; kept detached so the code that fills it still runs */, nameIn = { value: title };
    var btns = el.querySelectorAll('.fc-aw-tools button');
    function setBusy(b) { w.busy = b; btns.forEach(function (x) { x.disabled = b || !w.artId; }); }

    function refreshPreview() {
      if (!w.artId) return;
      el.dataset.view = ''; el.dataset.shown = String(w.artId);
      var src = BASE + '/api/proto/render.png?appId=' + encodeURIComponent(APP) + '&studioPort=' + PORT + '&id=' + w.artId + '&rev=' + Date.now();
      prev.innerHTML = '<img alt="Artboard preview">';
      var img = prev.firstChild;
      img.onerror = function () { prev.innerHTML = ''; };
      img.src = src;
    }
    function renderList() {
      list.innerHTML = w.items.length ? w.items.map(function (it) { return '<div class="it" data-id="' + it.id + '" title="Select on canvas">' + esc(it.name) + '</div>'; }).join('') : '<div class="empty">No assets yet. Pick a shape above.</div>';
    }
    list.addEventListener('click', function (e) {
      var it = e.target.closest && e.target.closest('.it'); if (!it) return;
      try { if (typeof selectLayer === 'function') selectLayer(Number(it.getAttribute('data-id')), false); } catch (_) { }
    });

    // One artboard per window, created in this app's Workbench only when the first asset is added
    // (opening the window alone creates nothing).
    var artP = null;
    function ensureArt() {
      if (w.artId) return Promise.resolve(w.artId);
      if (artP) return artP;
      return (artP = (async function () {
      try {
        var out = await wb({ action: 'create', kind: 'frame', x: 0, y: 0, width: 420, height: 600 });
        w.artId = Number(out.nodeId || 0); el.dataset.art = String(w.artId || ''); try { filterLayers(); } catch (_) { }
        if (!w.artId) throw new Error('no artboard id returned');
        await wb({ action: 'set', nodeId: w.artId, props: { name: nameIn.value, fill: '#0F141F' } });
        try { if (typeof pollState === 'function') await pollState(true); } catch (_) { }
        refreshPreview();
        return w.artId;
      } catch (err) {
        artP = null; w.artId = 0;
        prev.innerHTML = ''; toast('Could not create the artboard: ' + ((err && err.message) || err), 'amber');
        throw err;
      }
    })());
    }

    var tools = el.querySelector('.fc-aw-tools');
    tools.querySelector('.fc-aw-dd').addEventListener('click', function () { tools.classList.toggle('open'); });
    document.addEventListener('pointerdown', function (e) { if (!tools.contains(e.target)) tools.classList.remove('open'); }, true);
    el.addEventListener('keydown', function (e) { if (e.key === 'Escape') tools.classList.remove('open'); });
    tools.addEventListener('click', async function (e) {
      if (e.target.closest && e.target.closest('button[data-k]')) tools.classList.remove('open');
      var b = e.target.closest && e.target.closest('button[data-k]'); if (!b || w.busy) return;
      var k = KINDS.filter(function (x) { return x.key === b.getAttribute('data-k'); })[0]; if (!k) return;
      setBusy(true);
      try {
        await ensureArt();
        var ab = await bounds(w.artId);
        if (!ab) throw new Error('artboard not found');
        if (w.nextY + k.h > ab.height - 16) w.nextY = 24;               // wrap back to the top when the artboard is full
        var n = w.items.filter(function (x) { return x.base === k.name; }).length + 1;
        var body = { action: 'create', kind: k.kind, parentId: w.artId, x: ab.x + 24, y: ab.y + w.nextY, width: k.w, height: k.h };
        if (k.text) body.text = k.text;
        var out = await wb(body);
        var id = Number(out.nodeId || 0);
        var name = k.name + ' ' + n;
        if (id) {
          try { await wb({ action: 'set', nodeId: id, props: Object.assign({ name: name }, k.props || {}) }); } catch (_) { }
          w.items.push({ id: id, name: name, base: k.name });
        }
        w.nextY += k.h + 16;
        renderList();
        try { if (typeof pollState === 'function') await pollState(true); } catch (_) { }
        refreshPreview();
      } catch (err) {
        toast('Could not add ' + k.name.toLowerCase() + ': ' + String((err && err.message) || err).slice(0, 120), 'amber');
      } finally { setBusy(false); }
    });


    el.querySelector('.fc-aw-x').addEventListener('click', function () {
      // On the Workbench tab, ✕ goes back to the first tab (canvas); the window is kept, not closed.
      var t1 = document.querySelector('#leftTabBar > .tb:nth-child(1)'), t2 = document.querySelector('#leftTabBar > .tb:nth-child(2)');
      if (t2 && t2.classList.contains('active') && t1) { el.style.display = 'none'; t1.click(); } else el.remove();
    });

    // drag by the title bar, resize from the corner (kept inside the canvas)
    var head = el.querySelector('.fc-aw-head');
    head.addEventListener('pointerdown', function (e) {
      if (e.target.closest('button')) return;
      var sx = e.clientX, sy = e.clientY, ox = el.offsetLeft, oy = el.offsetTop;
      head.classList.add('drag'); head.setPointerCapture(e.pointerId);
      function mv(ev) {
        el.style.left = Math.max(0, Math.min(stage.clientWidth - 80, ox + ev.clientX - sx)) + 'px';
        el.style.top = Math.max(0, Math.min(stage.clientHeight - 40, oy + ev.clientY - sy)) + 'px';
      }
      function up() { saveGeom(el); head.classList.remove('drag'); head.removeEventListener('pointermove', mv); head.removeEventListener('pointerup', up); }
      head.addEventListener('pointermove', mv); head.addEventListener('pointerup', up);
    });
    var rz = el.querySelector('.fc-aw-rz');
    rz.addEventListener('pointerdown', function (e) {
      var sx = e.clientX, sy = e.clientY, ow = el.offsetWidth, oh = el.offsetHeight;
      rz.setPointerCapture(e.pointerId);
      function mv(ev) { el.style.width = Math.max(300, ow + ev.clientX - sx) + 'px'; el.style.height = Math.max(260, oh + ev.clientY - sy) + 'px'; }
      function up() { saveGeom(el); rz.removeEventListener('pointermove', mv); rz.removeEventListener('pointerup', up); }
      rz.addEventListener('pointermove', mv); rz.addEventListener('pointerup', up);
    });
    return el;
  }

  // New workbench button: open a window and make it the one showing (others are kept, hidden).
  window.fcAssetWindowOpen = function () { allClosed = false; var el = openWindow(); if (el) activate(el); return el; };

  // While the 2nd #leftTabBar tab is the active one (.tb.active) the Workbench window shows and
  // #panPlane is hidden; on any other tab the window is put away (kept, not closed).
  // The first tab, when tapped, also hides #panPlane (planeOff) until another tab is tapped.
  var current = null, planeOff = false, allClosed = false;
  function wbTabActive() {
    var t2 = document.querySelector('#leftTabBar > .tb:nth-child(2)');
    return !!(t2 && t2.classList.contains('active'));
  }
  function sync() {
    if (PAGES) { try { pgSync(); } catch (_) { } return; }
    var on = wbTabActive();
    if (on) {
      // none open: open one, unless you just deleted them all (then wait for + or the next visit to the tab)
      if ((!current || !current.isConnected) && !allClosed) current = openWindow();
      if (current && current.style.display === 'none') {
        current.style.display = 'flex';
        var st = document.getElementById('stage'); if (st) st.appendChild(current);
      }
    } else if (current && current.isConnected && current.style.display !== 'none') {
      current.style.display = 'none';
    }
    var pp = document.getElementById('panPlane');
    if (pp) {
      var winOn = [].some.call(document.querySelectorAll('#stage > .fc-aw'), function (w) { return w.style.display !== 'none'; });
      // display:none (not visibility) - #canvasImg sets visibility:visible on itself on every load.
      var want = (on || winOn || planeOff) ? 'none' : '';
      if (pp.style.display !== want) pp.style.display = want;
      if (pp.style.visibility) pp.style.visibility = '';
    }
  }
  document.addEventListener('click', function (e) {
    if (!e.isTrusted || !e.target || !e.target.closest) return;
    var tab = e.target.closest('#leftTabBar > .tb'); if (!tab) return;
    planeOff = false;   // the canvas plane shows on every tab except the Workbench tab
    if (tab !== document.querySelector('#leftTabBar > .tb:nth-child(2)')) allClosed = false;
    setTimeout(sync, 0);
  }, true);
  (function watch() {
    var bar = document.getElementById('leftTabBar'), st = document.getElementById('stage');
    if (!bar || !st) return setTimeout(watch, 500);
    new MutationObserver(sync).observe(bar, { attributes: true, subtree: true, attributeFilter: ['class'] });
    new MutationObserver(sync).observe(st, { childList: true });
    sync();
  })();

  // Hovering a row in the Workbench Layers list (#fcWbLayers) highlights that layer in the window's
  // preview. A layer from another artboard swaps the preview to that artboard while hovered.
  var hlTok = 0, hlRoot = 0;
  function awVisible() { return current && current.isConnected && current.style.display !== 'none' ? current : null; }
  function rootRowOf(row) {
    var pad = function (r) { return parseFloat(r.style.paddingLeft) || 0; };
    var r = row, p = pad(row);
    while (r && p > 6) { r = r.previousElementSibling; if (r && r.classList.contains('wbl-row') && pad(r) < p) { row = r; p = pad(r); } }
    return row;
  }
  function previewSrc(id) { return BASE + '/api/proto/render.png?appId=' + encodeURIComponent(APP) + '&studioPort=' + PORT + '&id=' + id + '&rev=' + Date.now(); }
  // What the preview shows when nothing is hovered: the row you clicked, else this window's own artboard,
  // else the first copy in the list, so nothing listed in the Workbench is invisible.
  function firstCopyId() {
    var h = document.getElementById('fcAwCopiesHead'), r = h && h.nextElementSibling;
    while (r && !(r.classList.contains('wbl-row') && !r.classList.contains('fc-aw-off'))) r = r.nextElementSibling;
    return r ? Number(r.getAttribute('data-id')) || 0 : 0;
  }
  function baseOf(aw) { return Number(aw.dataset.view || 0) || Number(aw.dataset.art || 0) || firstCopyId(); }
  function showBase() {
    var aw = awVisible(); if (!aw || hlRoot) return;
    var id = baseOf(aw), prev = aw.querySelector('.fc-aw-prev'); if (!prev) return;
    if (!id) { if (prev.querySelector('img')) prev.innerHTML = ''; aw.dataset.shown = ''; return; }
    if (aw.dataset.shown === String(id) && prev.querySelector('img')) return;
    aw.dataset.shown = String(id);
    prev.innerHTML = '<img alt="Preview">'; prev.firstChild.src = previewSrc(id);
  }
  document.addEventListener('click', function (e) {
    var row = e.target && e.target.closest && e.target.closest('#fcWbLayers .wbl-row');
    if (!row || e.target.closest('button,.chev,[data-chev]')) return;
    var aw = awVisible(); if (!aw) return;
    aw.dataset.view = rootRowOf(row).getAttribute('data-id') || '';
    hlRoot = 0; showBase();
    if (highlight.last === row) highlight(row);
  }, true);
  function clearHl(restore) {
    var aw = current; if (!aw) return;
    var prev = aw.querySelector('.fc-aw-prev'); if (!prev) return;
    var hl = prev.querySelector('.fc-aw-hl'); if (hl) hl.remove();
    if (restore && hlRoot) {
      hlRoot = 0;
      var own = baseOf(aw), img = prev.querySelector('img');
      if (own && img) img.src = previewSrc(own);
      else if (!own) prev.innerHTML = '';
    }
  }
  async function highlight(row) {
    var aw = awVisible(); if (!aw) return;
    var id = Number(row.getAttribute('data-id')); if (!id) return;
    var rootId = Number(rootRowOf(row).getAttribute('data-id')) || id;
    var tok = ++hlTok, prev = aw.querySelector('.fc-aw-prev');
    var nb = await bounds(id), rb = rootId === id ? nb : await bounds(rootId);
    if (tok !== hlTok || !nb || !rb) return;
    var own = baseOf(aw), img = prev.querySelector('img');
    if (rootId !== own) {
      if (hlRoot !== rootId || !img) {
        prev.innerHTML = '<img alt="Artboard preview">'; img = prev.firstChild; img.src = previewSrc(rootId);
        hlRoot = rootId;
      }
    } else if (hlRoot) { hlRoot = 0; if (img) img.src = previewSrc(own); }
    if (!img) return;
    if (!img.complete || !img.naturalWidth) await new Promise(function (ok) { img.addEventListener('load', ok, { once: true }); img.addEventListener('error', ok, { once: true }); });
    if (tok !== hlTok || !img.naturalWidth) return;
    var ir = img.getBoundingClientRect(), pr = prev.getBoundingClientRect(), k = ir.width / rb.width;
    var hl = prev.querySelector('.fc-aw-hl'); if (!hl) { hl = document.createElement('div'); hl.className = 'fc-aw-hl'; prev.appendChild(hl); }
    hl.style.left = (ir.left - pr.left + (nb.x - rb.x) * k) + 'px';
    hl.style.top = (ir.top - pr.top + (nb.y - rb.y) * k) + 'px';
    hl.style.width = Math.max(2, nb.width * k) + 'px';
    hl.style.height = Math.max(2, nb.height * k) + 'px';
  }
  document.addEventListener('mouseover', function (e) {
    var row = e.target && e.target.closest && e.target.closest('#fcWbLayers .wbl-row');
    if (row) { if (row !== highlight.last) { highlight.last = row; highlight(row); } return; }
    if (highlight.last && !(e.target.closest && e.target.closest('#fcWbLayers'))) { highlight.last = null; hlTok++; clearHl(true); }
  }, true);

  // Switcher header at the top of #fcWbLayers: one chip per open workbench window. Click a chip to
  // show that workbench (only one shows at a time); × on a chip closes it for good.
  function allWins() { return [].slice.call(document.querySelectorAll('#stage > .fc-aw')).sort(function (a, b) { return (+a.dataset.n || 0) - (+b.dataset.n || 0); }); }
  function activate(el) {
    if (!el || !el.isConnected) return;
    current = el;
    allWins().forEach(function (w) { if (w !== el) w.style.display = 'none'; });
    el.style.display = 'flex';
    var st = document.getElementById('stage'); if (st && st.lastElementChild !== el) st.appendChild(el);
    renderSwitch(); sync();
  }
  function switchCss() {
    if (document.getElementById('fcAwSwCss')) return;
    var c = document.createElement('style'); c.id = 'fcAwSwCss';
    c.textContent = '#fcAwSwitch{display:flex;gap:6px;overflow-x:auto;padding:2px 4px 8px;margin-bottom:4px;border-bottom:1px solid rgba(255,255,255,.07);scrollbar-width:thin;}' +
      '#fcAwSwitch .sw{flex:none;display:flex;align-items:center;gap:6px;height:28px;padding:0 6px 0 10px;border-radius:8px;border:1px solid rgba(255,255,255,.1);background:#141824;color:#94a3b8;font:600 11.5px Inter,sans-serif;cursor:pointer;white-space:nowrap;}' +
      '#fcAwSwitch .sw:hover{color:#e2e8f0;border-color:rgba(129,140,248,.4);}' +
      '#fcAwSwitch .sw.on{background:rgba(79,70,229,.25);border-color:#818cf8;color:#fff;}' +
      '#fcAwSwitch .sw .cx{width:18px;height:18px;border-radius:5px;display:grid;place-items:center;color:#64748b;font-size:11px;}' +
      '#fcWbLayers .fc-aw-lhead{margin:8px 6px 4px;color:#64748b;font:700 10px Inter,sans-serif;letter-spacing:.09em;text-transform:uppercase;}' +
      '#fcWbLayers .wbl-row.fc-aw-off{display:none!important;}#fcWbEmpty.fc-aw-off{display:none!important;}' +
      '#fcAwSwitch .add{flex:none;margin-left:auto;position:sticky;right:0;width:28px;height:28px;border-radius:8px;border:1px solid rgba(129,140,248,.4);background:#1e1b4b;color:#c7d2fe;font:600 16px/1 Inter,sans-serif;cursor:pointer;box-shadow:-8px 0 8px #0f121a;}' +
      '#fcAwSwitch .ren{flex:none;margin-left:auto;position:sticky;right:34px;width:28px;height:28px;border-radius:8px;border:1px solid rgba(255,255,255,.12);background:#141824;color:#c7d2fe;font:600 13px/1 Inter,sans-serif;cursor:pointer;box-shadow:-8px 0 8px #0f121a;}' +
      '#fcAwSwitch .ren:hover{border-color:#818cf8;color:#fff;}' +
      '#fcAwSwitch .ren + .add{margin-left:0;}' +
      '#fcAwSwitch .sw input{width:110px;height:20px;border:0;border-bottom:1px solid #818cf8;background:transparent;color:#fff;font:600 11.5px Inter,sans-serif;outline:none;}' +
      '#fcAwSwitch .add:hover{background:#4f46e5;color:#fff;}' +
      '#fcAwSwitch .sw .cx:hover{background:rgba(239,68,68,.18);color:#fca5a5;}';
    document.head.appendChild(c);
  }
  var renaming = false;
  function renderSwitch() {
    if (PAGES) { try { pgRender(); } catch (_) { } return; }
    if (renaming) return;
    var L = document.getElementById('fcWbLayers'); if (!L) return;
    var wins = allWins(), bar = document.getElementById('fcAwSwitch');
    if (!wins.length && !allClosed) { if (bar) bar.remove(); filterLayers(); return; }
    switchCss();
    if (!bar) { bar = document.createElement('div'); bar.id = 'fcAwSwitch'; }
    if (L.firstChild !== bar) L.insertBefore(bar, L.firstChild);
    var html = wins.map(function (w, i) {
      return '<div class="sw' + (w === current ? ' on' : '') + '" data-i="' + i + '" title="Show this workbench">' + esc(w.dataset.title || ('Workbench ' + (i + 1))) +
        '<span class="cx" data-x="' + i + '" title="Close this workbench">✕</span></div>';
    }).join('') + (wins.length ? '<button type="button" class="ren" title="Rename the active workbench">✎</button>' : '') + '<button type="button" class="add" title="New workbench">+</button>';
    if (bar.innerHTML !== html) bar.innerHTML = html;
    filterLayers();
  }
  // Each workbench shows only its own assets: the Layers rows under its artboard. Rows from other
  // workbenches' artboards are hidden. The empty-state card is hidden while any workbench exists.
  function filterLayers() {
    if (PAGES) { try { pgLayers(); } catch (_) { } return; }
    var L = document.getElementById('fcWbLayers'); if (!L) return;
    var any = allWins().length > 0, own = current && current.isConnected ? String(current.dataset.art || '') : '';
    var emp = document.getElementById('fcWbEmpty'); if (emp) emp.classList.toggle('fc-aw-off', any);
    // Copies sent to the Workbench (🛠) belong to no window, so every workbench shows them under a "Copies" heading.
    // only real copies (sandbox roots), not the artboards each workbench window makes
    var copies = {};
    var hc = window.__fcWbHasCopy || {}; for (var ok in hc) if (hc[ok]) copies[String(hc[ok])] = 1;
    var root = '', firstCopy = null, firstOwn = null;
    [].forEach.call(L.querySelectorAll('.wbl-row'), function (row) {
      if ((parseFloat(row.style.paddingLeft) || 0) <= 6) root = row.getAttribute('data-id') || '';
      var isCopy = !!copies[root];
      var hide = any && root !== own && !isCopy;
      if (row.classList.contains('fc-aw-off') !== hide) row.classList.toggle('fc-aw-off', hide);
      if (!hide && isCopy && !firstCopy) firstCopy = row;
      if (!hide && !isCopy && own && root === own && !firstOwn) firstOwn = row;
    });
    function head(id, label, before) {
      var h = document.getElementById(id);
      if (!before || !any) { if (h) h.remove(); return; }
      if (!h) { h = document.createElement('div'); h.id = id; h.className = 'fc-aw-lhead'; }
      if (h.textContent !== label) h.textContent = label;
      if (h.nextSibling !== before) before.parentNode.insertBefore(h, before);
    }
    head('fcAwCopiesHead', 'Copies', firstCopy);
    head('fcAwOwnHead', (current && current.dataset.title) || 'This workbench', firstOwn);
    try { showBase(); } catch (_) { }
  }
  document.addEventListener('click', function (e) {
    var t = e.target; if (!t || !t.closest) return;
    if (PAGES) return;
    if (t.closest('#fcAwSwitch .ren')) { e.preventDefault(); e.stopPropagation(); startRename(); return; }
    if (t.closest('#fcAwSwitch .sw input')) { e.stopPropagation(); return; }
    if (t.closest('#fcAwSwitch .add')) { e.preventDefault(); e.stopPropagation(); window.fcAssetWindowOpen(); return; }
    var x = t.closest('#fcAwSwitch .cx'), chip = t.closest('#fcAwSwitch .sw');
    if (!chip) return;
    e.preventDefault(); e.stopPropagation();
    var wins = allWins();
    if (x) {
      // ✕ deletes this workbench: its window and the artboard it made (copies sent to the Workbench stay).
      var w = wins[Number(x.getAttribute('data-x'))]; if (!w) return;
      var art = Number(w.dataset.art || 0);
      var was = w === current; w.remove();
      if (art) wb({ action: 'delete', nodeIds: [art] }).catch(function () { toast('Could not delete that workbench\'s artboard', 'amber'); });
      var left = allWins();
      if (!left.length) { allClosed = true; current = null; }
      else if (was || !current || !current.isConnected) { current = left[left.length - 1]; activate(current); }
      renderSwitch(); sync();
      return;
    }
    activate(wins[Number(chip.getAttribute('data-i'))]);
  }, true);
  (function watchLayers() {
    var L = document.getElementById('fcWbLayers'), st = document.getElementById('stage');
    if (!L || !st) return setTimeout(watchLayers, 700);
    new MutationObserver(function () { if (!document.getElementById('fcAwSwitch') || L.firstChild !== document.getElementById('fcAwSwitch')) renderSwitch(); else filterLayers(); }).observe(L, { childList: true, subtree: true });
    new MutationObserver(renderSwitch).observe(st, { childList: true });
    renderSwitch();
    // #fcWbLayers can be rebuilt by the Workbench panel; put the header back if it went missing.
    setInterval(function () {
      var b = document.getElementById('fcAwSwitch'), L2 = document.getElementById('fcWbLayers');
      if (L2 && allWins().length && (!b || L2.firstChild !== b)) renderSwitch(); else filterLayers();
    }, 1000);
  })();

  // ✎ in the switcher: rename the active workbench inline (Enter/click away saves, Esc cancels).
  // The new name shows on the chip and the window header, and goes onto its artboard if it has one.
  function startRename() {
    var el = current && current.isConnected ? current : null; if (!el || renaming) return;
    var chip = document.querySelector('#fcAwSwitch .sw.on'); if (!chip) return;
    renaming = true;
    var old = el.dataset.title || '';
    chip.innerHTML = '<input type="text" spellcheck="false" maxlength="60">';
    var inp = chip.firstChild; inp.value = old; inp.focus(); inp.select();
    var done = false;
    function finish(save) {
      if (done) return; done = true;
      var v = inp.value.trim();
      renaming = false;
      if (save && v && v !== old) {
        el.dataset.title = v;
        var nm = el.querySelector('.fc-aw-name'); if (nm) nm.textContent = v;
        var art = Number(el.dataset.art || 0);
        if (art) wb({ action: 'set', nodeId: art, props: { name: v } }).catch(function () { toast('Could not rename the artboard', 'amber'); });
      }
      var bar = document.getElementById('fcAwSwitch'); if (bar) bar.innerHTML = '';
      renderSwitch();
    }
    inp.addEventListener('keydown', function (e) {
      e.stopPropagation();
      if (e.key === 'Enter') finish(true); else if (e.key === 'Escape') finish(false);
    });
    inp.addEventListener('blur', function () { finish(true); });
  }

  // Canvas lock: a 🔒 button beside the canvas HUD. Unlocked, drag the wireframe (#canvasImg) to move it
  // (grab cursor). Locked, it stays put: no drag-panning or zooming; clicks still select. Remembered per app.
  (function canvasLock() {
    var KEY = 'fcCanvasLock:' + APP;
    var LOCK = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>';
    var OPEN = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/></svg>';
    var c = document.createElement('style');
    c.textContent = '#stage:not(.fc-locked) #canvasImg{cursor:grab;}#stage:not(.fc-locked).dragging #canvasImg{cursor:grabbing;}' +
      '#fcCanvasLockBtn{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 10px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:rgba(13,17,23,.62);backdrop-filter:blur(12px);color:#94a3b8;font:600 10.5px Inter,sans-serif;cursor:pointer;pointer-events:auto;}' +
      '#fcCanvasLockBtn:hover{color:#e2e8f0;border-color:rgba(129,140,248,.45);}' +
      '#fcCanvasLockBtn.on{background:rgba(245,158,11,.16);border-color:rgba(245,158,11,.55);color:#fcd34d;}';
    document.head.appendChild(c);
    function apply(on) {
      window.__fcCanvasLock = on;
      try { localStorage.setItem(KEY, on ? '1' : '0'); } catch (_) { }
      var st = document.getElementById('stage'); if (st) st.classList.toggle('fc-locked', on);
      var b = document.getElementById('fcCanvasLockBtn');
      if (b) { b.classList.toggle('on', on); b.innerHTML = (on ? LOCK : OPEN) + (on ? 'Locked' : 'Lock'); b.title = on ? 'Canvas locked in place. Click to unlock and drag it again.' : 'Drag the canvas to move it. Click to lock it in place.'; }
    }
    function mount() {
      var hc = document.getElementById('hudCoords'), box = hc && hc.parentElement;
      if (!box) return false;
      if (document.getElementById('fcCanvasLockBtn')) return true;
      var b = document.createElement('button'); b.type = 'button'; b.id = 'fcCanvasLockBtn'; b.setAttribute('data-no-close-drawer', '');
      ['mousedown', 'pointerdown', 'touchstart'].forEach(function (ev) { b.addEventListener(ev, function (e) { e.stopPropagation(); }); });
      b.addEventListener('click', function (e) { e.stopPropagation(); apply(!window.__fcCanvasLock); });
      box.parentElement.insertBefore(b, box.nextSibling);
      var saved = false; try { saved = localStorage.getItem(KEY) === '1'; } catch (_) { }
      apply(saved);
      return true;
    }
    (function tryMount() { if (!mount()) setTimeout(tryMount, 700); })();
    setInterval(mount, 2000);   // the HUD can be rebuilt
  })();

  // ===================== Pages mode =====================
  async function pgApi(action, extra) {
    var r = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ appId: APP, studioPort: PORT, op: 'wb_pages', action: action }, extra || {})) });
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + r.status));
    PG.pages = d.pages || []; PG.current = d.current || 0; PG.main = d.mainPages || []; PG.loaded = true;
    window.__fcWbOnPage = PG.pages.some(function (p) { return p.id === PG.current; });
    if (PG.main.indexOf(PG.current) >= 0) PG.lastMain = PG.current;
    return d;
  }
  function onWbPage() { return PG.pages.some(function (p) { return p.id === PG.current; }); }
  async function goPage(id) {
    if (!id) return;
    if (typeof selectPage === 'function') await selectPage(id);
    else await fetch('/api/select-page?id=' + id, { method: 'POST' });
    await pgApi('list');
    if (PG.pages.some(function (p) { return p.id === id; })) { try { localStorage.setItem(LASTWB, String(id)); } catch (_) { } }
    pgRender();
  }
  function nextName() {
    var n = 1, names = PG.pages.map(function (p) { return p.name; });
    while (names.indexOf('Assets ' + (n < 10 ? '0' + n : n)) >= 0) n++;
    return 'Assets ' + (n < 10 ? '0' + n : n);
  }
  async function pgAdd() {
    if (PG.busy) return; PG.busy = true;
    try { var d = await pgApi('add', { name: nextName() }); if (d.pageId) await goPage(d.pageId); }
    catch (err) { toast('Could not add a workbench: ' + err.message, 'amber'); }
    finally { PG.busy = false; pgRender(); }
  }
  async function pgSync() {
    var on = wbTabActive();
    // the canvas always shows here (the workbench IS the canvas now); old floating windows are not used
    var pp = document.getElementById('panPlane'); if (pp && pp.style.display) pp.style.display = '';
    allWins().forEach(function (w) { w.remove(); });
    if (on === PG.wasOn) return;
    PG.wasOn = on;
    if (PG.busy) return; PG.busy = true;
    try {
      await pgApi('list');
      if (on) {
        if (!onWbPage()) {
          var last = 0; try { last = Number(localStorage.getItem(LASTWB) || 0); } catch (_) { }
          var target = PG.pages.some(function (p) { return p.id === last; }) ? last : (PG.pages[0] && PG.pages[0].id);
          PG.busy = false;
          if (target) await goPage(target); else await pgAdd();
        }
      } else if (onWbPage()) {
        PG.busy = false;
        await goPage(PG.lastMain || PG.main[0]);
      }
    } catch (err) { toast('Workbench pages: ' + err.message, 'amber'); }
    finally { PG.busy = false; pgRender(); }
  }
  function pgRender() {
    var L = document.getElementById('fcWbLayers'); if (!L || PG.renaming) return;
    switchCss();
    var bar = document.getElementById('fcAwSwitch');
    if (!bar) { bar = document.createElement('div'); bar.id = 'fcAwSwitch'; }
    if (L.firstChild !== bar) L.insertBefore(bar, L.firstChild);
    var html = PG.pages.map(function (p) {
      return '<div class="sw' + (p.id === PG.current ? ' on' : '') + '" data-pid="' + p.id + '" title="Open this workbench">' + esc(p.name) +
        '<span class="cx" data-del="' + p.id + '" title="Delete this workbench">✕</span></div>';
    }).join('') + (onWbPage() ? '<button type="button" class="ren" title="Rename this workbench">✎</button>' : '') +
      '<button type="button" class="add" title="New workbench">+</button>';
    if (bar.innerHTML !== html) bar.innerHTML = html;
    pgLayers();
  }
  // The Workbench panel lists the layers on the workbench page you're on (click to select).
  function pgLayers() {
    var L = document.getElementById('fcWbLayers'); if (!L) return;
    [].forEach.call(L.querySelectorAll('.wbl-row, .fc-aw-lhead'), function (r) { if (!r.classList.contains('fc-aw-off')) r.classList.add('fc-aw-off'); });
    var emp = document.getElementById('fcWbEmpty'); if (emp) emp.classList.add('fc-aw-off');
    var box = document.getElementById('fcPgLayers');
    if (!box) { box = document.createElement('div'); box.id = 'fcPgLayers'; }
    var bar = document.getElementById('fcAwSwitch');
    if (bar && box.previousSibling !== bar) bar.parentNode.insertBefore(box, bar.nextSibling);
    var tree = onWbPage() ? (window.latestPageTree || (typeof latestPageTree !== 'undefined' ? latestPageTree : [])) : [];
    var sel = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? Number(currentSelectedNode.id) : 0;
    var rows = [];
    (function walk(ns, d) { (ns || []).forEach(function (n) { if (!n) return; rows.push('<div class="pgr' + (n.id === sel ? ' sel' : '') + '" data-id="' + n.id + '" style="padding-left:' + (10 + d * 14) + 'px">' + esc(n.name || n.type) + '</div>'); if (d < 2) walk(n.children, d + 1); }); })(tree, 0);
    var html = !onWbPage() ? '' : rows.length ? rows.join('') :
      '<div class="pge">This workbench is empty. Use the toolbar at the bottom to draw frames, shapes and text here, like in Figma.</div>';
    if (box.innerHTML !== html) box.innerHTML = html;
  }
  (function pgCss() {
    var c = document.createElement('style');
    c.textContent = '#fcPgLayers{display:flex;flex-direction:column;gap:1px;padding:2px 2px 8px;}' +
      '#fcPgLayers .pgr{height:30px;display:flex;align-items:center;border-radius:7px;color:#cbd5e1;font:500 12px Inter,sans-serif;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcPgLayers .pgr:hover{background:rgba(129,140,248,.12);color:#fff;}#fcPgLayers .pgr.sel{background:rgba(129,140,248,.24);color:#fff;}' +
      '#fcPgLayers .pge{color:#64748b;font-size:12px;line-height:1.5;padding:14px 8px;}';
    document.head.appendChild(c);
  })();
  document.addEventListener('click', function (e) {
    if (!PAGES) return;
    var t = e.target; if (!t || !t.closest) return;
    var row = t.closest('#fcPgLayers .pgr');
    if (row) { e.stopPropagation(); try { if (typeof selectLayer === 'function') selectLayer(Number(row.getAttribute('data-id')), false); } catch (_) { } return; }
    if (!t.closest('#fcAwSwitch')) return;
    e.preventDefault(); e.stopPropagation();
    if (t.closest('.add')) { pgAdd(); return; }
    if (t.closest('.ren')) { pgRename(); return; }
    if (t.closest('.sw input')) return;
    var del = t.closest('.cx');
    if (del) {
      var pid = Number(del.getAttribute('data-del')), p = PG.pages.filter(function (x) { return x.id === pid; })[0];
      if (!p || !confirm('Delete the workbench "' + p.name + '" and everything on it?')) return;
      (async function () {
        try {
          var wasCur = pid === PG.current;
          if (wasCur) {
            var other = PG.pages.filter(function (x) { return x.id !== pid; })[0];
            if (typeof selectPage === 'function') await selectPage(other ? other.id : (PG.lastMain || PG.main[0]));
          }
          await pgApi('delete', { pageId: pid });
          if (wasCur) await pgApi('list');
        } catch (err) { toast('Could not delete: ' + err.message, 'amber'); }
        pgRender();
      })();
      return;
    }
    var chip = t.closest('.sw');
    if (chip) goPage(Number(chip.getAttribute('data-pid')));
  }, true);
  function pgRename() {
    var chip = document.querySelector('#fcAwSwitch .sw.on'); if (!chip || PG.renaming) return;
    var pid = Number(chip.getAttribute('data-pid')), p = PG.pages.filter(function (x) { return x.id === pid; })[0]; if (!p) return;
    PG.renaming = true;
    chip.innerHTML = '<input type="text" spellcheck="false" maxlength="60">';
    var inp = chip.firstChild; inp.value = p.name; inp.focus(); inp.select();
    var done = false;
    function finish(save) {
      if (done) return; done = true; PG.renaming = false;
      var v = inp.value.trim();
      if (save && v && v !== p.name) pgApi('rename', { pageId: pid, name: v }).then(pgRender).catch(function (err) { toast('Could not rename: ' + err.message, 'amber'); pgRender(); });
      else pgRender();
    }
    inp.addEventListener('keydown', function (e) { e.stopPropagation(); if (e.key === 'Enter') finish(true); else if (e.key === 'Escape') finish(false); });
    inp.addEventListener('blur', function () { finish(true); });
  }
  if (PAGES) {
    window.fcAssetWindowOpen = function () { pgAdd(); };       // the panel's "+ New workbench" button
    setInterval(function () { try { sync(); if (wbTabActive()) pgRender(); } catch (_) { } }, 700);
  }
})();
