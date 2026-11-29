/* FigCraft native chrome (Android shell only): the app draws the top bar; the page keeps the canvas and reports its state. */
(function () {
  if (window.__fcNativeChromeV1) return;
  window.__fcNativeChromeV1 = true;
  function bridge() {
    try { return (window.FigCraftAndroid && typeof window.FigCraftAndroid.nativeState === 'function') ? window.FigCraftAndroid : null; } catch (_) { return null; }
  }
  if (!bridge()) return;
  var css = document.createElement('style');
  css.textContent = 'body > header { display: none !important; } body.fc-native-chrome #protoPlayOverlay .pp-topbar { display: none !important; }';
  (document.head || document.documentElement).appendChild(css);
  document.body.classList.add('fc-native-chrome');
  function txt(id) { var e = document.getElementById(id); return e ? String(e.textContent || '').replace(/\s+/g, ' ').trim() : ''; }
  function shown(id) { var e = document.getElementById(id); return !!(e && e.offsetParent !== null); }
  function state() {
    var ov = document.getElementById('protoPlayOverlay');
    return {
      page: txt('activePageLabel'),
      viewport: txt('hdrViewportLabel'),
      paginate: txt('pagHdrCountBadge'),
      play: !!(ov && ov.classList.contains('open')),
      edit: !!(ov && ov.classList.contains('edit-mode')),
      addOpen: shown('fcCanvasBlockPopover')
    };
  }
  var last = '';
  setInterval(function () {
    var b = bridge(); if (!b) return;
    var s = JSON.stringify(state());
    if (s !== last) { last = s; try { b.nativeState(s); } catch (_) { } }
  }, 500);

  var MENUS = {
    apps: { box: 'appsSwitchList', open: function () { if (window.openHeaderAppsMenu) window.openHeaderAppsMenu({ stopPropagation: function () { }, preventDefault: function () { } }); } },
    pages: { box: 'pageMenu', open: function () { if (window.toggleDropdown) window.toggleDropdown('pageMenu', null); } },
    more: { box: 'moreMenu', open: function () { if (window.toggleDropdown) window.toggleDropdown('moreMenu', null); } },
    add: { box: 'fcCanvasBlockPopover', open: function () { if (window.toggleCanvasBlockBuilder) window.toggleCanvasBlockBuilder(null, true); } }
  };
  function items(box) {
    var c = document.getElementById(box); if (!c) return [];
    return Array.prototype.filter.call(c.querySelectorAll('button, a, .menu-item'), function (b) { return String(b.textContent || '').trim().length > 0; });
  }
  function closeAll() { try { if (window.closeDropdowns) window.closeDropdowns(); } catch (_) { } }
  function click(id) { var e = document.getElementById(id); if (e) e.click(); }

  window.fcNativeCommand = function (cmd) {
    cmd = String(cmd || '');
    var b = bridge();
    if (cmd.indexOf('list:') === 0) {                       // native asks for the items of a menu
      var k = cmd.slice(5), m = MENUS[k]; if (!m || !b) return;
      m.open();
      var tries = 0;
      (function send() {                                   // some menus fill in asynchronously (e.g. the Studios list)
        var list = items(m.box);
        var loading = list.length === 0 || (list.length === 1 && /loading/i.test(String(list[0].textContent || '')));
        if (loading && tries++ < 12) { setTimeout(send, 250); return; }
        var labels = list.map(function (el) { return String(el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 100); });
        closeAll();
        if (b) b.nativeList(k, JSON.stringify(labels));
      })();
      return;
    }
    if (cmd.indexOf('pick:') === 0) {                       // native chose item N of a menu
      var parts = cmd.slice(5).split(':'), k2 = parts[0], idx = Number(parts[1]), m2 = MENUS[k2];
      if (!m2) return;
      m2.open();
      var el = items(m2.box)[idx];
      if (el) el.click();
      if (k2 !== 'add') closeAll();
      return;
    }
    if (cmd.indexOf('menu:') === 0) {                       // run the More-menu item whose text contains the word
      var word = cmd.slice(5).toLowerCase();
      var found = items('moreMenu').filter(function (el) { return String(el.textContent || '').toLowerCase().indexOf(word) !== -1; })[0];
      if (!found) { var b2 = document.getElementById('btnTogglePagination'); return; }
      found.click(); closeAll(); return;
    }
    if (cmd === 'interact') { if (!(document.getElementById('protoPlayOverlay') || {}).classList || !document.getElementById('protoPlayOverlay').classList.contains('open')) click('btnProtoPlay'); else if (window.setProtoMode) window.setProtoMode('play'); return; }
    if (cmd === 'back') { if (window.protoStepBack) window.protoStepBack(); return; }
    if (cmd === 'restart') { if (window.protoRestartFlow) window.protoRestartFlow(); return; }
    if (cmd === 'exit') { if (window.closeProtoPlayer) window.closeProtoPlayer(); return; }
    if (cmd === 'panel') { var lsb = document.getElementById('leftSidebar'); var open = lsb && !lsb.classList.contains('collapsed'); if (typeof toggleDrawer === 'function') toggleDrawer('left', !open); return; }
    if (cmd === 'play') { click('btnProtoPlay'); return; }
    if (cmd === 'gemini') { click('btnToggleGemini'); return; }
    if (cmd === 'viewport') { click('btnDeviceViewport'); return; }
    if (cmd === 'edit') { MENUS.add.open(); return; }
    if (cmd === 'stop') { if (window.closeProtoPlayer) window.closeProtoPlayer(); return; }
  };
})();
/* Studio top bar on narrow / folded screens: two rows. Row 1 = app picker, page picker, Paginate, more. Row 2 = viewport, Play, Edit & Add, Gemini. */
(function () {
  if (document.getElementById('fcDoubleHeaderCss')) return;
  var st = document.createElement('style'); st.id = 'fcDoubleHeaderCss';
  st.textContent = '@media (max-width: 640px) {' +
    'body > header { height: auto !important; min-height: 0 !important; padding: 8px 10px !important; row-gap: 8px !important; column-gap: 8px !important;' +
    '  grid-template-columns: minmax(0, 1fr) auto !important; grid-template-areas: "left right" "center center" !important; background: #14161f !important; align-items: stretch !important; }' +
    'body > header > .hdr-left { grid-area: left !important; width: auto !important; min-width: 0 !important; }' +
    'body > header > .hdr-right { grid-area: right !important; }' +
    'body > header > .hdr-center { grid-area: center !important; width: 100% !important; justify-self: stretch !important; justify-content: space-between !important; gap: 8px !important; }' +
    'body > header > .hdr-center > * { flex: 1 1 0% !important; min-width: 0 !important; justify-content: center !important; }' +
    'body > header > .hdr-center > #btnToggleGemini { flex: 0 0 36px !important; }' +
    'body > header .page-picker-wrap { flex: 1 1 0% !important; min-width: 0 !important; }' +
    'body > header .page-picker-btn { width: 100% !important; }' +
    'body > header .icon-btn.apps-pill { height: 34px !important; }' +
    '}';
  (document.head || document.documentElement).appendChild(st);
})();
/* Header calm-down: the Studio re-writes header labels every ~2s even when nothing changed. Skip identical writes inside <header> so the bar is not re-laid-out (jitter on narrow WebViews). */
(function () {
  if (window.__fcHdrCalm) return; window.__fcHdrCalm = true;
  function wrap(proto, prop, read) {
    var d = Object.getOwnPropertyDescriptor(proto, prop); if (!d || !d.set || !d.get) return;
    Object.defineProperty(proto, prop, { configurable: true, enumerable: d.enumerable, get: d.get, set: function (v) {
      try { if (this.closest && this.nodeType === 1 && this.closest('header') && String(v) === String(read(this))) return; } catch (_) { }
      return d.set.call(this, v);
    } });
  }
  try { wrap(Element.prototype, 'innerHTML', function (el) { return el.innerHTML; }); } catch (_) { }
  try { wrap(Node.prototype, 'textContent', function (el) { return el.textContent; }); } catch (_) { }
})();
/* Design Panel (v58) — Figma-style right-hand properties panel. Select an asset -> edit its properties live. */
(function () {
  if (window.__fcDesignPanelV58) return;
  window.__fcDesignPanelV58 = true;

  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : '';
  var PORT = Number(location.port) || 8445;
  var BASE = location.protocol + '//' + location.hostname + ':' + (location.protocol === 'http:' ? (window.FC_PROXY_HTTP_PORT || 8082) : (window.FC_PROXY_HTTPS_PORT || 8445));
  var READONLY = APP === (window.FC_SELF_APP || ''); // Craftlas never edits its own layouts

  var S = { id: 0, node: null, dismissedId: 0, token: 0, lastRev: null, busy: false };

  function esc(v) { return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  function num(v, d) { var n = parseFloat(v); return isFinite(n) ? n : (d == null ? 0 : d); }
  function r2(v) { return Math.round(num(v) * 100) / 100; }

  // ---------- styles ----------
  var css = document.createElement('style');
  css.id = 'fcDesignPanelCss';
  css.textContent =
    '#fcDesignPanel{position:fixed;top:58px;right:10px;bottom:10px;width:292px;z-index:9000;display:none;flex-direction:column;' +
    'background:rgba(18,21,26,.96);border:1px solid #2e3646;border-radius:12px;box-shadow:0 12px 40px rgba(0,0,0,.55);' +
    'color:#e8eaed;font:12px Inter,system-ui,sans-serif;backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);}' +
    '#fcDesignPanel.open{display:flex;}' +
    '#fcDesignPanel .dp-hd{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid #2e3646;flex-shrink:0;}' +
    '#fcDesignPanel .dp-title{flex:1;min-width:0;}' +
    '#fcDesignPanel .dp-name{width:100%;background:transparent;border:1px solid transparent;border-radius:6px;color:#ffd33d;font-weight:700;font-size:13px;padding:3px 5px;}' +
    '#fcDesignPanel .dp-name:hover,#fcDesignPanel .dp-name:focus{border-color:#3a4458;background:#0e1116;outline:none;}' +
    '#fcDesignPanel .dp-sub{color:#7c8494;font-size:10px;padding:0 6px;}' +
    '#fcDesignPanel .dp-x{background:#1b2029;border:1px solid #2e3646;color:#aab2c0;border-radius:6px;width:26px;height:26px;cursor:pointer;}' +
    '#fcDesignPanel .dp-body{flex:1;overflow-y:auto;overscroll-behavior:contain;touch-action:pan-y;padding-bottom:12px;}' +
    '#fcDesignPanel details{border-bottom:1px solid #232a37;}' +
    '#fcDesignPanel summary{cursor:pointer;list-style:none;padding:9px 12px;font-size:10.5px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:#8ea4be;display:flex;align-items:center;justify-content:space-between;}' +
    '#fcDesignPanel summary::-webkit-details-marker{display:none;}' +
    '#fcDesignPanel summary .dp-add{color:#ffd33d;font-size:15px;line-height:1;padding:0 4px;cursor:pointer;}' +
    '#fcDesignPanel .dp-sec{padding:2px 12px 10px;display:flex;flex-direction:column;gap:6px;}' +
    '#fcDesignPanel .dp-row{display:grid;grid-template-columns:1fr 1fr;gap:6px;}' +
    '#fcDesignPanel .dp-row3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;}' +
    '#fcDesignPanel .dp-row4{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;}' +
    '#fcDesignPanel label.dp-f{display:flex;align-items:center;gap:6px;background:#0e1116;border:1px solid #2a3140;border-radius:6px;padding:0 7px;height:28px;min-width:0;}' +
    '#fcDesignPanel label.dp-f:focus-within{border-color:#ffd33d;}' +
    '#fcDesignPanel label.dp-f>span{color:#6b7587;font-size:10px;font-weight:600;flex-shrink:0;min-width:10px;}' +
    '#fcDesignPanel input[type=text],#fcDesignPanel input[type=number],#fcDesignPanel select,#fcDesignPanel textarea{' +
    'background:transparent;border:0;color:#e8eaed;font:12px "JetBrains Mono",ui-monospace,monospace;width:100%;min-width:0;outline:none;padding:0;}' +
    '#fcDesignPanel select{cursor:pointer;} #fcDesignPanel select option{background:#12151a;}' +
    '#fcDesignPanel textarea{height:56px;resize:vertical;padding:6px 0;font-family:Inter,system-ui,sans-serif;}' +
    '#fcDesignPanel label.dp-ta{height:auto;align-items:flex-start;}' +
    '#fcDesignPanel .dp-swatch{width:22px;height:22px;border-radius:5px;border:1px solid #3a4458;padding:0;background:none;cursor:pointer;flex-shrink:0;}' +
    '#fcDesignPanel .dp-item{display:flex;align-items:center;gap:6px;}' +
    '#fcDesignPanel .dp-item label.dp-f{flex:1;}' +
    '#fcDesignPanel .dp-del{background:none;border:0;color:#7c8494;cursor:pointer;font-size:14px;padding:0 4px;}' +
    '#fcDesignPanel .dp-del:hover{color:#f87171;}' +
    '#fcDesignPanel .dp-chk{display:flex;align-items:center;gap:6px;color:#aab2c0;font-size:11.5px;}' +
    '#fcDesignPanel .dp-seg{display:flex;border:1px solid #2a3140;border-radius:6px;overflow:hidden;}' +
    '#fcDesignPanel .dp-seg button{flex:1;background:#0e1116;border:0;color:#8e96a4;height:26px;cursor:pointer;font-size:11px;}' +
    '#fcDesignPanel .dp-seg button.on{background:#ffd33d;color:#12151a;font-weight:700;}' +
    '#fcDesignPanel pre{margin:0;background:#0b0e13;border:1px solid #232a37;border-radius:8px;padding:9px;font:11px/1.5 "JetBrains Mono",ui-monospace,monospace;color:#9fe8b6;white-space:pre-wrap;word-break:break-all;max-height:220px;overflow:auto;user-select:text;}' +
    '#fcDesignPanel .dp-muted{color:#6b7587;font-size:11px;}' +
    '#fcDesignPanel .dp-toast{position:absolute;left:12px;right:12px;bottom:10px;background:#7f1d1d;color:#fff;border-radius:8px;padding:7px 10px;font-size:11px;display:none;}' +
    '#fcDesignPanel .dp-toast.ok{background:#14532d;} #fcDesignPanel .dp-toast.show{display:block;}' +
    '#fcDesignPanel .dp-ro{padding:8px 12px;color:#fbbf24;font-size:11px;}' +
    '@media (max-width:760px){#fcDesignPanel{top:auto;left:8px;right:8px;bottom:8px;width:auto;max-height:56vh;}}';
  document.head.appendChild(css);

  var panel = document.createElement('aside');
  panel.id = 'fcDesignPanel';
  panel.innerHTML =
    '<div class="dp-hd"><div class="dp-title"><input class="dp-name" id="dpName" type="text" spellcheck="false" aria-label="Layer name"/>' +
    '<div class="dp-sub" id="dpSub"></div></div><button type="button" class="dp-x" id="dpClose" title="Hide panel">✕</button></div>' +
    '<div class="dp-body" id="dpBody"></div><div class="dp-toast" id="dpToast"></div>';
  document.body.appendChild(panel);

  // Keep shortcuts / canvas deselect handlers from seeing panel interaction
  ['mousedown', 'mouseup', 'click', 'dblclick', 'touchstart', 'touchend', 'pointerdown', 'pointerup', 'wheel', 'keydown', 'keyup', 'keypress', 'copy', 'cut', 'paste', 'contextmenu'].forEach(function (ev) {
    panel.addEventListener(ev, function (e) { e.stopPropagation(); }, false);
  });

  var bodyEl = panel.querySelector('#dpBody');
  var nameEl = panel.querySelector('#dpName');
  var subEl = panel.querySelector('#dpSub');
  var toastEl = panel.querySelector('#dpToast');

  panel.querySelector('#dpClose').addEventListener('click', function () {
    S.dismissedId = S.id; hidePanel();
  });

  function toast(msg, ok) {
    toastEl.textContent = msg; toastEl.className = 'dp-toast show' + (ok ? ' ok' : '');
    clearTimeout(toast._t); toast._t = setTimeout(function () { toastEl.className = 'dp-toast'; }, ok ? 1200 : 4200);
  }
  function hidePanel() { panel.classList.remove('open'); }
  function placePanel() {
    var rs = document.getElementById('rightSidebar');
    var off = 10;
    if (rs && !rs.classList.contains('collapsed') && window.innerWidth > 760) off = (rs.offsetWidth || 0) + 18;
    panel.style.right = off + 'px';
  }

  // ---------- value helpers ----------
  function hex6(c) { c = String(c || ''); return /^#[0-9a-fA-F]{6}/.test(c) ? c.slice(0, 7) : '#000000'; }
  function fillColor(f) { return f && f.type === 'solid' ? (f.color || '#000000') : null; }
  function offXY(o) { if (Array.isArray(o)) return [num(o[0]), num(o[1])]; if (o && typeof o === 'object') return [num(o.x), num(o.y)]; return [0, 0]; }
  function radiusVal(cr) { if (Array.isArray(cr)) return cr.every(function (x) { return x === cr[0]; }) ? cr[0] : cr.join(', '); return cr == null ? 0 : cr; }

  function field(label, id, val, opts) {
    opts = opts || {};
    return '<label class="dp-f"><span>' + esc(label) + '</span><input id="' + id + '" type="' + (opts.type || 'number') + '" value="' + esc(val) + '"' +
      (opts.step ? ' step="' + opts.step + '"' : '') + (opts.min != null ? ' min="' + opts.min + '"' : '') + (opts.max != null ? ' max="' + opts.max + '"' : '') +
      (READONLY ? ' disabled' : '') + '/></label>';
  }
  function select(label, id, val, options) {
    return '<label class="dp-f"><span>' + esc(label) + '</span><select id="' + id + '"' + (READONLY ? ' disabled' : '') + '>' +
      options.map(function (o) { var v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o; return '<option value="' + esc(v) + '"' + (String(v) === String(val) ? ' selected' : '') + '>' + esc(t) + '</option>'; }).join('') +
      '</select></label>';
  }

  // ---------- CSS generation ----------
  function toCss(n) {
    var L = [], ab = n.absoluteBounds || {}, lay = n.layout || {};
    var w = n.width != null ? n.width : ab.width, h = n.height != null ? n.height : ab.height;
    if (w != null) L.push('width: ' + r2(w) + 'px;');
    if (h != null) L.push('height: ' + r2(h) + 'px;');
    if (lay.mode && lay.mode !== 'none') {
      L.push('display: flex;');
      L.push('flex-direction: ' + (lay.mode === 'horizontal' ? 'row' : 'column') + ';');
      if (lay.gap) L.push('gap: ' + r2(lay.gap) + 'px;');
      if (Array.isArray(lay.padding) && lay.padding.some(Boolean)) L.push('padding: ' + lay.padding.map(function (p) { return r2(p) + 'px'; }).join(' ') + ';');
      var jm = { min: 'flex-start', center: 'center', max: 'flex-end', spaceBetween: 'space-between', spaceAround: 'space-around', spaceEvenly: 'space-evenly' };
      if (lay.mainAlign) L.push('justify-content: ' + (jm[lay.mainAlign] || lay.mainAlign) + ';');
      if (lay.crossAlign) L.push('align-items: ' + (jm[lay.crossAlign] || lay.crossAlign) + ';');
      if (lay.wrap) L.push('flex-wrap: wrap;');
    }
    var fills = (n.fills || []).filter(function (f) { return f && f.visible !== false; });
    if (fills.length) {
      var f0 = fills[0];
      var col = fillColor(f0) || (f0.type && /gradient/i.test(f0.type) ? 'linear-gradient(...)' : null);
      if (col) L.push((n.type === 'TEXT' ? 'color: ' : 'background: ') + col + ';');
    }
    var st = (n.strokes || [])[0];
    if (st && n.strokeWeight) L.push('border: ' + r2(n.strokeWeight) + 'px solid ' + (fillColor(st) || 'currentColor') + ';');
    if (n.cornerRadius) L.push('border-radius: ' + (Array.isArray(n.cornerRadius) ? n.cornerRadius.map(function (c) { return r2(c) + 'px'; }).join(' ') : r2(n.cornerRadius) + 'px') + ';');
    if (n.opacity != null && n.opacity !== 1) L.push('opacity: ' + r2(n.opacity) + ';');
    var sh = (n.effects || []).filter(function (e) { return e.type === 'dropShadow' && e.visible !== false; }).map(function (e) {
      var o = offXY(e.offset); return o[0] + 'px ' + o[1] + 'px ' + r2(e.radius) + 'px ' + (e.spread ? r2(e.spread) + 'px ' : '') + (e.color || '#00000040');
    });
    if (sh.length) L.push('box-shadow: ' + sh.join(', ') + ';');
    if (n.clip) L.push('overflow: hidden;');
    if (n.type === 'TEXT') {
      if (n.fontFamily) L.push('font-family: ' + n.fontFamily + ';');
      if (n.fontSize) L.push('font-size: ' + r2(n.fontSize) + 'px;');
      if (n.fontStyle) L.push('font-weight: ' + (/bold/i.test(n.fontStyle) ? 700 : /semi/i.test(n.fontStyle) ? 600 : /medium/i.test(n.fontStyle) ? 500 : /light/i.test(n.fontStyle) ? 300 : 400) + ';');
      if (n.lineHeight && n.lineHeight !== 'Auto') L.push('line-height: ' + n.lineHeight + ';');
      if (n.letterSpacing && String(n.letterSpacing) !== '0') L.push('letter-spacing: ' + n.letterSpacing + 'px;');
      if (n.textAlign) L.push('text-align: ' + n.textAlign + ';');
    }
    return L.join('\n');
  }

  // ---------- render ----------
  function secOpen(title, inner, extraHdr, open) {
    return '<details' + (open === false ? '' : ' open') + '><summary><span>' + title + '</span>' + (extraHdr || '') + '</summary><div class="dp-sec">' + inner + '</div></details>';
  }

  function render() {
    var n = S.node;
    if (!n) return;
    var lay = n.layout || {}, mode = lay.mode && lay.mode !== 'none' ? lay.mode : '';
    var sz = n.sizing || {};
    var isText = n.type === 'TEXT';
    var isContainer = /^(FRAME|COMPONENT|INSTANCE|SECTION)$/.test(n.type || '');
    var pad = Array.isArray(lay.padding) ? lay.padding : [0, 0, 0, 0];
    var html = '';
    if (READONLY) html += '<div class="dp-ro">🔒 Craftlas never edits its own layout — view only. Use Master Orchestrator to change it.</div>';

    // Layout
    var L = '<div class="dp-row">' + field('X', 'dpX', r2(n.x != null ? n.x : (n.absoluteBounds || {}).x)) + field('Y', 'dpY', r2(n.y != null ? n.y : (n.absoluteBounds || {}).y)) + '</div>' +
      '<div class="dp-row">' + field('W', 'dpW', r2(n.width != null ? n.width : (n.absoluteBounds || {}).width), { min: 0 }) + field('H', 'dpH', r2(n.height != null ? n.height : (n.absoluteBounds || {}).height), { min: 0 }) + '</div>' +
      '<div class="dp-row">' + select('↔', 'dpSizeH', sz.horizontal || 'fixed', ['fixed', 'hug', 'fill']) + select('↕', 'dpSizeV', sz.vertical || 'fixed', ['fixed', 'hug', 'fill']) + '</div>' +
      '<div class="dp-row">' + field('∠', 'dpRot', r2(n.rotation || 0), { step: 1 }) + field('R', 'dpRad', radiusVal(n.cornerRadius), { type: 'text' }) + '</div>';
    html += secOpen('Layout', L);

    // Appearance
    var A = '<div class="dp-row">' + field('%', 'dpOpacity', Math.round((n.opacity == null ? 1 : n.opacity) * 100), { min: 0, max: 100 }) +
      select('◐', 'dpBlend', n.blend || 'normal', ['normal', 'multiply', 'screen', 'overlay', 'darken', 'lighten', 'color-dodge', 'color-burn', 'hard-light', 'soft-light', 'difference', 'exclusion']) + '</div>' +
      '<div style="display:flex;gap:14px;"><label class="dp-chk"><input type="checkbox" id="dpVisible"' + (n.visible === false ? '' : ' checked') + (READONLY ? ' disabled' : '') + '/> Visible</label>' +
      (isContainer ? '<label class="dp-chk"><input type="checkbox" id="dpClip"' + (n.clip ? ' checked' : '') + (READONLY ? ' disabled' : '') + '/> Clip content</label>' : '') + '</div>';
    html += secOpen('Appearance', A);

    // Auto layout
    if (isContainer) {
      var G = '<div class="dp-seg" id="dpDir">' + [['', 'None'], ['horizontal', '→ Row'], ['vertical', '↓ Column']].map(function (o) { return '<button type="button" data-v="' + o[0] + '" class="' + (mode === o[0] ? 'on' : '') + '">' + o[1] + '</button>'; }).join('') + '</div>';
      if (mode) {
        G += '<div class="dp-row">' + field('Gap', 'dpGap', r2(lay.gap || 0), { min: 0 }) + '<label class="dp-chk" style="padding-left:4px;"><input type="checkbox" id="dpWrap"' + (lay.wrap ? ' checked' : '') + (READONLY ? ' disabled' : '') + '/> Wrap</label></div>' +
          '<div class="dp-row4">' + field('T', 'dpPT', r2(pad[0])) + field('R', 'dpPR', r2(pad[1])) + field('B', 'dpPB', r2(pad[2])) + field('L', 'dpPL', r2(pad[3])) + '</div>' +
          '<div class="dp-row">' + select('Main', 'dpMain', lay.mainAlign || 'min', ['min', 'center', 'max', 'spaceBetween', 'spaceAround', 'spaceEvenly']) + select('Cross', 'dpCross', lay.crossAlign || 'min', ['min', 'center', 'max']) + '</div>';
      }
      html += secOpen('Auto layout', G);
    }

    // Typography
    if (isText) {
      var T = '<label class="dp-f dp-ta"><textarea id="dpChars"' + (READONLY ? ' disabled' : '') + '>' + esc(n.characters || '') + '</textarea></label>' +
        '<div class="dp-row">' + field('Aa', 'dpFont', n.fontFamily || '', { type: 'text' }) + field('Wt', 'dpStyle', n.fontStyle || '', { type: 'text' }) + '</div>' +
        '<div class="dp-row3">' + field('px', 'dpFS', r2(n.fontSize || 0), { min: 1 }) + field('LH', 'dpLH', n.lineHeight != null ? n.lineHeight : '', { type: 'text' }) + field('LS', 'dpLS', n.letterSpacing != null ? n.letterSpacing : '', { type: 'text' }) + '</div>' +
        '<div class="dp-seg" id="dpAlign">' + [['left', '⟸'], ['center', '≡'], ['right', '⟹'], ['justified', '☰']].map(function (o) { return '<button type="button" data-v="' + o[0] + '" class="' + (n.textAlign === o[0] ? 'on' : '') + '">' + o[1] + '</button>'; }).join('') + '</div>';
      html += secOpen('Typography', T);
    }

    // Fill
    var fills = n.fills || [];
    var F = fills.length ? fills.map(function (f, i) {
      var c = fillColor(f);
      if (c == null) return '<div class="dp-item"><span class="dp-muted">' + esc(f.type || 'paint') + ' (edit via MCP)</span><button type="button" class="dp-del" data-fdel="' + i + '">−</button></div>';
      return '<div class="dp-item"><input type="color" class="dp-swatch" data-fcol="' + i + '" value="' + hex6(c) + '"' + (READONLY ? ' disabled' : '') + '/>' +
        '<label class="dp-f"><input type="text" data-fhex="' + i + '" value="' + esc(c) + '" spellcheck="false"' + (READONLY ? ' disabled' : '') + '/></label>' +
        (READONLY ? '' : '<button type="button" class="dp-del" data-fdel="' + i + '" title="Remove fill">−</button>') + '</div>';
    }).join('') : '<div class="dp-muted">No fill</div>';
    html += secOpen('Fill', F, READONLY ? '' : '<span class="dp-add" id="dpAddFill" title="Add fill">＋</span>');

    // Stroke
    var st = (n.strokes || [])[0];
    var sc = fillColor(st);
    var ST = st ? '<div class="dp-item"><input type="color" class="dp-swatch" id="dpStrokeCol" value="' + hex6(sc) + '"' + (READONLY ? ' disabled' : '') + '/>' +
      '<label class="dp-f"><input type="text" id="dpStrokeHex" value="' + esc(sc || '') + '" spellcheck="false"' + (READONLY ? ' disabled' : '') + '/></label>' +
      (READONLY ? '' : '<button type="button" class="dp-del" id="dpStrokeDel" title="Remove stroke">−</button>') + '</div>' +
      '<div class="dp-row">' + field('W', 'dpStrokeW', r2(n.strokeWeight || 0), { min: 0, step: 0.5 }) + select('⊞', 'dpStrokeAlign', n.strokeAlign || 'inside', ['inside', 'center', 'outside']) + '</div>'
      : '<div class="dp-muted">No stroke</div>';
    html += secOpen('Stroke', ST, (READONLY || st) ? '' : '<span class="dp-add" id="dpAddStroke" title="Add stroke">＋</span>');

    // Effects
    var effs = n.effects || [];
    var E = effs.length ? effs.map(function (e, i) {
      if (e.type !== 'dropShadow') return '<div class="dp-item"><span class="dp-muted">' + esc(e.type) + ' ' + esc(e.radius != null ? e.radius : '') + '</span><button type="button" class="dp-del" data-edel="' + i + '">−</button></div>';
      var o = offXY(e.offset);
      return '<div style="display:flex;flex-direction:column;gap:5px;border-bottom:1px dashed #232a37;padding-bottom:6px;"><div class="dp-item"><input type="color" class="dp-swatch" data-ecol="' + i + '" value="' + hex6(e.color) + '"' + (READONLY ? ' disabled' : '') + '/>' +
        '<label class="dp-f"><input type="text" data-ehex="' + i + '" value="' + esc(e.color || '#00000040') + '" spellcheck="false"' + (READONLY ? ' disabled' : '') + '/></label>' +
        (READONLY ? '' : '<button type="button" class="dp-del" data-edel="' + i + '" title="Remove">−</button>') + '</div>' +
        '<div class="dp-row4">' + field('x', 'dpEX' + i, o[0]) .replace('id="dpEX' + i + '"', 'data-eprop="x" data-ei="' + i + '"') +
        field('y', 'dpEY' + i, o[1]).replace('id="dpEY' + i + '"', 'data-eprop="y" data-ei="' + i + '"') +
        field('blur', 'dpEB' + i, r2(e.radius || 0), { min: 0 }).replace('id="dpEB' + i + '"', 'data-eprop="radius" data-ei="' + i + '"') +
        field('sprd', 'dpES' + i, r2(e.spread || 0)).replace('id="dpES' + i + '"', 'data-eprop="spread" data-ei="' + i + '"') + '</div></div>';
    }).join('') : '<div class="dp-muted">No effects</div>';
    html += secOpen('Effects', E, READONLY ? '' : '<span class="dp-add" id="dpAddShadow" title="Add drop shadow">＋</span>');

    // CSS
    html += secOpen('CSS', '<pre id="dpCss">' + esc(toCss(n)) + '</pre><button type="button" class="dp-x" id="dpCopyCss" style="width:auto;padding:0 10px;align-self:flex-start;">Copy CSS</button>', '', false);

    bodyEl.innerHTML = html;
    nameEl.value = n.name || '';
    nameEl.disabled = READONLY;
    subEl.textContent = (n.type || 'LAYER') + ' · #' + n.id;
    bind();
  }

  // ---------- commit ----------
  async function commit(props, label) {
    if (READONLY || !S.id) return;
    S.busy = true;
    try {
      var res = await fetch(BASE + '/api/proto/mutate', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ appId: APP, studioPort: PORT, op: 'set', nodeId: S.id, props: props })
      });
      var data = await res.json().catch(function () { return {}; });
      if (!res.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + res.status));
      toast('✓ ' + (label || 'Updated'), true);
      if (typeof pollState === 'function') { try { pollState(true); } catch (_) { } }
      if (typeof window.refreshLeftLayerTreeNow === 'function') { try { window.refreshLeftLayerTreeNow(true); } catch (_) { } }
    } catch (err) {
      var m = String((err && err.message) || err);
      var mm = m.match(/"message"\s*:\s*"([^"]+)"/) || m.match(/error[^:]*:\s*(.+)$/i);
      toast('✕ ' + (mm ? mm[1] : m).slice(0, 160), false);
    } finally {
      S.busy = false;
      await load(S.id, true);
    }
  }

  function $(id) { return bodyEl.querySelector('#' + id); }
  function onChange(el, fn) { if (el) el.addEventListener('change', fn); }

  function bind() {
    var n = S.node;
    if (READONLY) { var cc = $('dpCopyCss'); if (cc) cc.addEventListener('click', copyCss); return; }

    onChange($('dpX'), function () { commit({ x: num(this.value) }, 'X'); });
    onChange($('dpY'), function () { commit({ y: num(this.value) }, 'Y'); });
    onChange($('dpW'), function () { commit({ width: Math.max(0, num(this.value)) }, 'Width'); });
    onChange($('dpH'), function () { commit({ height: Math.max(0, num(this.value)) }, 'Height'); });
    onChange($('dpSizeH'), function () { commit({ sizingH: this.value }, 'Sizing ↔'); });
    onChange($('dpSizeV'), function () { commit({ sizingV: this.value }, 'Sizing ↕'); });
    onChange($('dpRot'), function () { commit({ rotation: num(this.value) }, 'Rotation'); });
    onChange($('dpRad'), function () {
      var parts = String(this.value).split(/[ ,]+/).filter(Boolean).map(num);
      commit({ cornerRadius: parts.length === 4 ? parts : (parts[0] || 0) }, 'Radius');
    });
    onChange($('dpOpacity'), function () { commit({ opacity: Math.min(100, Math.max(0, num(this.value, 100))) / 100 }, 'Opacity'); });
    onChange($('dpBlend'), function () { commit({ blend: this.value }, 'Blend'); });
    onChange($('dpVisible'), function () { commit({ visible: this.checked }, 'Visibility'); });
    onChange($('dpClip'), function () { commit({ clip: this.checked }, 'Clip'); });

    var dir = $('dpDir');
    if (dir) dir.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      commit({ layout: b.getAttribute('data-v') || null }, 'Auto layout');
    });
    onChange($('dpGap'), function () { commit({ gap: Math.max(0, num(this.value)) }, 'Gap'); });
    onChange($('dpWrap'), function () { commit({ wrap: this.checked }, 'Wrap'); });
    ['dpPT', 'dpPR', 'dpPB', 'dpPL'].forEach(function (id) {
      onChange($(id), function () {
        commit({ padding: [num($('dpPT').value), num($('dpPR').value), num($('dpPB').value), num($('dpPL').value)] }, 'Padding');
      });
    });
    onChange($('dpMain'), function () { commit({ mainAlign: this.value }, 'Main align'); });
    onChange($('dpCross'), function () { commit({ crossAlign: this.value }, 'Cross align'); });

    onChange($('dpChars'), function () { commit({ characters: this.value }, 'Text'); });
    onChange($('dpFont'), function () { if (this.value.trim()) commit({ fontFamily: this.value.trim() }, 'Font'); });
    onChange($('dpStyle'), function () { if (this.value.trim()) commit({ fontStyle: this.value.trim() }, 'Weight'); });
    onChange($('dpFS'), function () { commit({ fontSize: Math.max(1, num(this.value, 14)) }, 'Font size'); });
    onChange($('dpLH'), function () { var v = this.value.trim(); if (v) commit({ lineHeight: /^auto$/i.test(v) ? 'Auto' : (isFinite(+v) ? +v : v) }, 'Line height'); });
    onChange($('dpLS'), function () { var v = this.value.trim(); if (v) commit({ letterSpacing: isFinite(+v) ? +v : v }, 'Letter spacing'); });
    var al = $('dpAlign');
    if (al) al.addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) commit({ textAlign: b.getAttribute('data-v') }, 'Align'); });

    // fills
    function writeFills(mut) {
      var arr = (n.fills || []).map(function (f) { return f; });
      mut(arr); commit({ fills: arr }, 'Fill');
    }
    bodyEl.querySelectorAll('[data-fcol]').forEach(function (el) {
      onChange(el, function () {
        var i = +el.getAttribute('data-fcol'), old = fillColor(n.fills[i]) || '', alpha = old.length === 9 ? old.slice(7) : '';
        writeFills(function (a) { a[i] = { type: 'solid', color: el.value + alpha }; });
      });
    });
    bodyEl.querySelectorAll('[data-fhex]').forEach(function (el) {
      onChange(el, function () {
        var i = +el.getAttribute('data-fhex'), v = el.value.trim();
        if (!/^#[0-9a-fA-F]{3,8}$/.test(v)) { toast('✕ Use a hex colour like #1a2b3c', false); load(S.id, true); return; }
        writeFills(function (a) { a[i] = { type: 'solid', color: v }; });
      });
    });
    bodyEl.querySelectorAll('[data-fdel]').forEach(function (el) {
      el.addEventListener('click', function () { var i = +el.getAttribute('data-fdel'); writeFills(function (a) { a.splice(i, 1); }); });
    });
    var af = $('dpAddFill');
    if (af) af.addEventListener('click', function (e) { e.preventDefault(); writeFills(function (a) { a.push({ type: 'solid', color: '#7c5cff' }); }); });

    // stroke
    function setStroke(hex) { commit({ strokes: [{ type: 'solid', color: hex }], strokeWeight: (n.strokeWeight || 1) }, 'Stroke'); }
    onChange($('dpStrokeCol'), function () { setStroke(this.value); });
    onChange($('dpStrokeHex'), function () {
      if (!/^#[0-9a-fA-F]{3,8}$/.test(this.value.trim())) { toast('✕ Use a hex colour', false); load(S.id, true); return; }
      setStroke(this.value.trim());
    });
    onChange($('dpStrokeW'), function () { commit({ strokeWeight: Math.max(0, num(this.value)) }, 'Stroke width'); });
    onChange($('dpStrokeAlign'), function () { commit({ strokeAlign: this.value }, 'Stroke align'); });
    var sd = $('dpStrokeDel'); if (sd) sd.addEventListener('click', function () { commit({ strokes: [], strokeWeight: 0 }, 'Stroke removed'); });
    var as = $('dpAddStroke'); if (as) as.addEventListener('click', function (e) { e.preventDefault(); commit({ strokes: [{ type: 'solid', color: '#8ea4be' }], strokeWeight: 1 }, 'Stroke added'); });

    // effects
    function normEffects() {
      return (n.effects || []).map(function (e) {
        if (e.type !== 'dropShadow') return e;
        var o = offXY(e.offset);
        return { type: 'dropShadow', color: e.color || '#00000040', offset: [o[0], o[1]], radius: num(e.radius), spread: num(e.spread) };
      });
    }
    function writeEffects(mut) { var a = normEffects(); mut(a); commit({ effects: a }, 'Effects'); }
    bodyEl.querySelectorAll('[data-ecol]').forEach(function (el) {
      onChange(el, function () {
        var i = +el.getAttribute('data-ecol'), old = (n.effects[i].color || ''), alpha = old.length === 9 ? old.slice(7) : '40';
        writeEffects(function (a) { a[i].color = el.value + alpha; });
      });
    });
    bodyEl.querySelectorAll('[data-ehex]').forEach(function (el) {
      onChange(el, function () {
        var i = +el.getAttribute('data-ehex');
        if (!/^#[0-9a-fA-F]{3,8}$/.test(el.value.trim())) { toast('✕ Use a hex colour', false); load(S.id, true); return; }
        writeEffects(function (a) { a[i].color = el.value.trim(); });
      });
    });
    bodyEl.querySelectorAll('[data-eprop]').forEach(function (el) {
      onChange(el, function () {
        var i = +el.getAttribute('data-ei'), p = el.getAttribute('data-eprop'), v = num(el.value);
        writeEffects(function (a) { if (p === 'x') a[i].offset[0] = v; else if (p === 'y') a[i].offset[1] = v; else a[i][p] = v; });
      });
    });
    bodyEl.querySelectorAll('[data-edel]').forEach(function (el) {
      el.addEventListener('click', function () { var i = +el.getAttribute('data-edel'); writeEffects(function (a) { a.splice(i, 1); }); });
    });
    var ash = $('dpAddShadow');
    if (ash) ash.addEventListener('click', function (e) { e.preventDefault(); writeEffects(function (a) { a.push({ type: 'dropShadow', color: '#00000040', offset: [0, 4], radius: 8, spread: 0 }); }); });

    var cc2 = $('dpCopyCss'); if (cc2) cc2.addEventListener('click', copyCss);
  }

  function copyCss() {
    var t = (S.node ? toCss(S.node) : '');
    var done = function () { toast('CSS copied', true); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, function () { fallback(); });
    else fallback();
    function fallback() {
      var ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); done(); } catch (_) { toast('Copy failed', false); }
      ta.remove();
    }
  }

  nameEl.addEventListener('change', function () { if (!READONLY && this.value.trim()) commit({ name: this.value.trim() }, 'Renamed'); });

  // ---------- loading / selection tracking ----------
  async function load(id, quiet) {
    if (!id) return;
    var tk = ++S.token;
    try {
      var res = await fetch(BASE + '/api/proto/node-props?appId=' + encodeURIComponent(APP) + '&studioPort=' + PORT + '&id=' + encodeURIComponent(id) + '&_=' + Date.now(), { cache: 'no-store' });
      var data = await res.json();
      if (tk !== S.token || id !== S.id) return;
      if (!data || !data.ok || !data.node) { if (!quiet) hidePanel(); return; }
      S.node = data.node;
      var ae = document.activeElement;
      if (quiet && ae && panel.contains(ae) && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName) && !S.busy) { return; } // don't clobber what the user is typing
      render(); placePanel(); panel.classList.add('open');
    } catch (_) { /* transient */ }
  }

  function currentSel() {
    try { if (typeof currentSelectedNode !== 'undefined' && currentSelectedNode && currentSelectedNode.id) return currentSelectedNode.id; } catch (_) { }
    return 0;
  }

  // The panel never opens on its own any more: only the "Props" button in the bottom action bar opens it.
  // While open it follows the current selection (canvas or Layer Tree).
  function isOpen() { return panel.classList.contains('open'); }
  setInterval(function () {
    var id = currentSel();
    if (!id) { S.id = 0; S.node = null; hidePanel(); syncBtn(); return; }
    if (id !== S.id) { S.id = id; if (isOpen()) load(id); return; }
    if (!isOpen()) return;
    var rev = (typeof latestRev !== 'undefined') ? latestRev : null;
    if (rev !== S.lastRev) { S.lastRev = rev; if (!S.busy) load(id, true); }
    placePanel();
  }, 350);

  // ---------- bottom-bar "Props" button ----------
  var bcss = document.createElement('style');
  bcss.textContent = '#quickSelNameBtn{display:none !important;}' +
    '#quickSelActions .dock-play-proto,#quickSelActions .dock-block-builder{display:none !important;}' +
    '#quickSelActions .fc-props-btn.on{border-color:rgba(255,211,61,.6);color:#ffd33d;background:rgba(255,211,61,.12);}';
  document.head.appendChild(bcss);

  function syncBtn() {
    var b = document.getElementById('fcPropsBtn');
    if (b) b.classList.toggle('on', isOpen());
  }
  function toggleProps(e) {
    if (e) { e.preventDefault(); e.stopPropagation(); }
    if (isOpen()) { hidePanel(); syncBtn(); return; }
    var id = currentSel();
    if (!id) return;
    S.id = id; S.dismissedId = 0; load(id); setTimeout(syncBtn, 400);
  }
  function ensureBtn() {
    var box = document.getElementById('quickSelActions');
    if (!box || !box.children.length || document.getElementById('fcPropsBtn')) return;
    var b = document.createElement('button');
    b.type = 'button'; b.id = 'fcPropsBtn'; b.className = 'icon-btn fc-props-btn';
    b.title = 'Open properties panel for the selected layer';
    b.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h10M18 6h2M4 12h2M10 12h10M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="18" cy="18" r="2"/></svg><span>Props</span>';
    b.addEventListener('click', toggleProps);
    b.addEventListener('touchend', function (e) { if (e.cancelable) e.preventDefault(); toggleProps(e); }, { passive: false });
    var copy = Array.prototype.find.call(box.children, function (c) { return /copySelectedRef/.test(c.getAttribute('onclick') || ''); });
    box.insertBefore(b, copy ? copy.nextSibling : null);
    syncBtn();
  }
  // Re-insert synchronously (MutationObserver callbacks run before the next paint) whenever the bar is rebuilt,
  // so the Props button never disappears for a frame and the bar width does not jitter.
  var __actObs = null, __actBox = null;
  function watchActions() {
    var box = document.getElementById('quickSelActions');
    if (!box) return;
    if (box !== __actBox) {
      if (__actObs) __actObs.disconnect();
      __actBox = box;
      __actObs = new MutationObserver(function () { ensureBtn(); });
      __actObs.observe(box, { childList: true });
    }
    ensureBtn();
  }
  setInterval(watchActions, 1000);
  panel.querySelector('#dpClose').addEventListener('click', function () { setTimeout(syncBtn, 0); });

  window.fcDesignPanelReload = function () { if (S.id) load(S.id); };
})();

/* Clicking empty canvas closes the left drawer (a click that lands on no asset). Drags and clicks on panels don't count. */
(function () {
  if (window.__fcCanvasCloseDrawerV1) return;
  window.__fcCanvasCloseDrawerV1 = true;
  var down = null;
  document.addEventListener('pointerdown', function (e) { down = { x: e.clientX, y: e.clientY, t: e.target }; }, true);
  document.addEventListener('pointerup', function (e) {
    if (!down) return;
    var moved = Math.abs(e.clientX - down.x) + Math.abs(e.clientY - down.y);
    var target = down.t; down = null;
    if (moved > 6 || !target || !target.closest) return;
    // only clicks that start on the canvas itself
    if (!target.closest('#stage')) return;
    if (target.closest('#leftSidebar, #rightSidebar, header, .fp-header, #protoPlayOverlay, #fcWbTools, #fcWbHelp, #fcWbGen, #fcWbInsp, #fcWbSelect, .quick-sel-pill, .restore-dock-btn, .zen-restore-btn, .stage-left-drawer-fab, .stage-right-drawer-fab, [data-no-close-drawer], .fc-aw, button, input')) return;
    setTimeout(function () {
      try {
        var sel = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null;
        if (sel) return;                                   // landed on an asset: keep the drawer
        var lsb = document.getElementById('leftSidebar');
        if (!lsb || lsb.classList.contains('collapsed')) return;
        if (typeof toggleDrawer === 'function') toggleDrawer('left', false);
      } catch (_) { }
    }, 260);
  }, true);
})();

/* Chip beside the canvas status HUD (top right): shows which footer tab (#leftTabBar) is active, with its icon and name. */
(function () {
  if (window.__fcWbHudButtonV1) return;
  window.__fcWbHudButtonV1 = true;
  var btn = null, lastSig = '';
  // mirror the active footer tab: its icon and its name (Layer Tree / Workbench / Context)
  function syncActive() {
    if (!btn) return;
    var tb = document.querySelector('#leftTabBar .tb.active');
    var name = tb ? (tb.getAttribute('title') || tb.getAttribute('aria-label') || '') : '';
    var ic = tb ? tb.querySelector('.tb-ic') : null;
    var sig = (tb && tb.getAttribute('data-t')) + '|' + name;
    if (sig === lastSig) return;
    lastSig = sig;
    btn.innerHTML = (ic ? '<span class="fc-hud-tab-ic" aria-hidden="true">' + ic.innerHTML + '</span>' : '') + '<span class="fc-hud-tab-lbl"></span>';
    btn.querySelector('.fc-hud-tab-lbl').textContent = name || 'Canvas';
    btn.setAttribute('data-tab', tb ? tb.getAttribute('data-t') : '');
    btn.title = name ? 'Active panel: ' + name : 'Active panel';
    btn.style.display = name ? (window.__fcWbActive ? 'none' : 'inline-flex') : 'none';
  }
  (function () {
    var st = document.createElement('style');
    st.textContent = '#fcWbHudBtn{display:inline-flex;align-items:center;gap:6px;}#fcWbHudBtn .fc-hud-tab-ic{display:inline-flex;width:14px;height:14px;}#fcWbHudBtn .fc-hud-tab-ic svg{width:14px;height:14px;}';
    document.head.appendChild(st);
  })();
  function ensure() {
    var hud = document.getElementById('hudMode');
    if (!hud || !hud.parentElement) return;
    if (btn && btn.isConnected) return;
    btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'fcWbHudBtn';
    btn.textContent = '';
    btn.title = 'Active panel';
    btn.style.cssText = 'position:relative;z-index:60;pointer-events:auto;margin-left:8px;height:24px;padding:0 10px;border-radius:7px;border:1px solid rgba(129,140,248,0.45);background:rgba(99,102,241,0.16);color:#c7d2fe;font:600 11px Inter,system-ui,sans-serif;cursor:pointer;white-space:nowrap;';
    btn.onclick = function (e) {                     // brings the active panel's sidebar back if it is hidden
      e.preventDefault(); e.stopPropagation();
      if (typeof toggleDrawer === 'function' && document.getElementById('leftSidebar') && document.getElementById('leftSidebar').classList.contains('collapsed')) toggleDrawer('left', true);
    };
    lastSig = '';
    hud.parentElement.appendChild(btn);
    hud.parentElement.style.pointerEvents = 'auto';
  }
  setInterval(function () {
    ensure();
    if (btn) { lastSig = window.__fcWbActive ? 'wb' : lastSig === 'wb' ? '' : lastSig; syncActive(); if (window.__fcWbActive) btn.style.display = 'none'; }
  }, 300);
  document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('#leftTabBar .tb')) setTimeout(function () { lastSig = ''; syncActive(); }, 0); }, true);
})();

/* ==========================================================================
   File menu (hamburger, top-left of the Studio header) + File → New app picker.
   Same actions as the Craftlas app: New, Open, Save, Export, Undo, Redo, Exit.
   ========================================================================== */
(function () {
  if (window.__fcFileMenuInstalled) return;
  window.__fcFileMenuInstalled = true;

  var TEAL = '#2dd4bf', INDIGO = '#818cf8';

  function toast(msg) {
    var t = document.getElementById('fcFileToast');
    if (!t) {
      t = document.createElement('div');
      t.id = 'fcFileToast';
      t.style.cssText = 'position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:100000;background:#181b26;border:1px solid rgba(255,255,255,0.12);color:#f1f5f9;padding:8px 16px;border-radius:999px;font:500 12px Inter,system-ui,sans-serif;box-shadow:0 12px 30px rgba(0,0,0,.5);opacity:0;transition:opacity .2s;pointer-events:none';
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.style.opacity = '1';
    clearTimeout(t.__timer);
    t.__timer = setTimeout(function () { t.style.opacity = '0'; }, 2200);
  }

  function nativeCmd(cmd) {
    if (typeof window.fcNativeCommand === 'function') window.fcNativeCommand(cmd);
  }

  /* ---------- File → New app picker ---------- */
  var STACKS = [
    { id: 'react-native', title: 'React Native', detail: 'Expo · iOS & Android', enabled: true },
    { id: 'android-native', title: 'Android Native', detail: 'Kotlin · Compose', enabled: false },
    { id: 'ios-native', title: 'iOS Native', detail: 'Swift · SwiftUI', enabled: false },
    { id: 'web', title: 'Web App', detail: 'HTML · CSS · JavaScript', enabled: false },
    { id: 'flutter', title: 'Flutter', detail: 'Dart · Material', enabled: false },
    { id: 'python', title: 'Python', detail: 'Flask · FastAPI', enabled: false }
  ];

  function css() {
    if (document.getElementById('fcNewAppCss')) return;
    var st = document.createElement('style');
    st.id = 'fcNewAppCss';
    st.textContent = [
      '#fcNewApp{position:fixed;inset:0;z-index:99999;background:#090a0f;color:#f8fafc;font-family:Inter,system-ui,sans-serif;overflow:auto;display:none}',
      '#fcNewApp.open{display:block}',
      '#fcNewApp .na-wrap{max-width:1100px;margin:0 auto;padding:18px 20px 40px}',
      '#fcNewApp .na-top{display:flex;align-items:center;justify-content:space-between;gap:10px}',
      '#fcNewApp .na-pill{background:#14161f;border:1px solid rgba(255,255,255,.09);color:#cbd5e1;border-radius:10px;padding:7px 13px;font:500 12px Inter,system-ui,sans-serif;cursor:pointer}',
      '#fcNewApp .na-pill:hover{background:#1a1d29}',
      '#fcNewApp .na-eyebrow{font:600 10.5px JetBrains Mono,monospace;letter-spacing:.08em;color:#a5b4fc;text-transform:uppercase}',
      '#fcNewApp h1{font-size:26px;font-weight:700;margin:14px 0 4px;letter-spacing:-.02em}',
      '#fcNewApp .na-sub{color:#94a3b8;font-size:13.5px;margin-bottom:18px}',
      '#fcNewApp .na-grid{display:grid;grid-template-columns:1fr;gap:14px}',
      '#fcNewApp .na-card{background:#12151f;border:1.5px solid rgba(255,255,255,.08);border-radius:18px;padding:22px;text-align:center;cursor:pointer;transition:transform .18s,border-color .18s}',
      '#fcNewApp .na-card.on{border-color:rgba(45,212,191,.7)}',
      '#fcNewApp .na-card.on:hover{transform:translateY(-2px);border-color:#2dd4bf}',
      '#fcNewApp .na-card.off{opacity:.42;cursor:not-allowed;filter:grayscale(.6)}',
      '#fcNewApp .na-card h2{font-size:20px;margin:0 0 6px}',
      '#fcNewApp .na-card p{color:#94a3b8;font-size:13px;margin:0}',
      '#fcNewApp .na-tag{display:inline-block;margin-top:12px;font:600 11px JetBrains Mono,monospace;color:#2dd4bf}',
      '#fcNewApp .na-card.off .na-tag{color:#475569}',
      '#fcNewApp .na-stack{display:flex;align-items:center;justify-content:space-between;gap:12px;background:#12151f;border:1.5px solid rgba(255,255,255,.08);border-radius:14px;padding:16px 18px;margin-top:10px}',
      '#fcNewApp .na-stack.on{border-color:rgba(45,212,191,.7);cursor:pointer}',
      '#fcNewApp .na-stack.off{opacity:.42}',
      '#fcNewApp .na-stack b{font-size:16px}',
      '#fcNewApp .na-stack span{color:#94a3b8;font-size:12.5px;display:block;margin-top:2px}',
      '#fcNewApp .na-form{display:grid;grid-template-columns:1fr;gap:12px;margin-top:14px}',
      '#fcNewApp .na-sec{background:#14161f;border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:16px}',
      '#fcNewApp .na-sec h3{font:700 11px Inter,system-ui,sans-serif;letter-spacing:.08em;color:#a5b4fc;text-transform:uppercase;margin:0 0 10px}',
      '#fcNewApp label{display:block;font-size:12px;color:#cbd5e1;margin:8px 0 4px}',
      '#fcNewApp input,#fcNewApp textarea{width:100%;background:#0e1018;border:1px solid rgba(255,255,255,.1);border-radius:10px;color:#f8fafc;padding:9px 11px;font:13.5px Inter,system-ui,sans-serif;outline:none;box-sizing:border-box}',
      '#fcNewApp input:focus,#fcNewApp textarea:focus{border-color:rgba(129,140,248,.7)}',
      '#fcNewApp .na-hint{font-size:11px;color:#64748b;margin-top:4px}',
      '#fcNewApp .na-hint.bad{color:#fb7185}',
      '#fcNewApp .na-chips{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}',
      '#fcNewApp .na-chip{background:#0f121b;border:1px solid rgba(255,255,255,.1);border-radius:12px;padding:10px;text-align:center;cursor:pointer;color:#e2e8f0;font-size:13px;font-weight:600}',
      '#fcNewApp .na-chip small{display:block;color:#64748b;font-weight:400;font-size:11px;margin-top:2px}',
      '#fcNewApp .na-chip.on{border-color:#2dd4bf;background:rgba(45,212,191,.1);color:#2dd4bf}',
      '#fcNewApp .na-create{width:100%;margin-top:16px;padding:13px;border:0;border-radius:12px;font:600 14px Inter,system-ui,sans-serif;cursor:pointer;background:#2dd4bf;color:#061316}',
      '#fcNewApp .na-create:disabled{background:#1e293b;color:#475569;cursor:not-allowed}',
      '#fcNewApp .na-preview{font:11px JetBrains Mono,monospace;color:#cbd5e1;background:#0d0f16;border:1px solid rgba(255,255,255,.08);border-radius:10px;padding:10px;white-space:pre;overflow:auto;margin:0}',
      '@media (min-width:760px){#fcNewApp .na-grid{grid-template-columns:1fr 1fr}#fcNewApp .na-form{grid-template-columns:1.3fr 1fr;align-items:start}}'
    ].join('\n');
    document.head.appendChild(st);
  }

  function slugify(s) { return String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''); }

  function openPicker() {
    css();
    var root = document.getElementById('fcNewApp');
    if (!root) {
      root = document.createElement('div');
      root.id = 'fcNewApp';
      document.body.appendChild(root);
    }
    showRoot(root);
    root.classList.add('open');
  }

  function closePicker() {
    var root = document.getElementById('fcNewApp');
    if (root) root.classList.remove('open');
  }

  function showRoot(root) {
    root.innerHTML =
      '<div class="na-wrap">' +
        '<div class="na-top"><button class="na-pill" data-act="back-hidden" style="visibility:hidden">← Back</button>' +
        '<span class="na-eyebrow">New app</span>' +
        '<button class="na-pill" data-act="close">Close</button></div>' +
        '<h1 style="text-align:center">New app</h1>' +
        '<div class="na-sub" style="text-align:center">Choose what you are building</div>' +
        '<div class="na-grid">' +
          '<div class="na-card on" data-act="front"><h2 style="color:#f8fafc">Front end</h2><p>What people see and tap</p><span class="na-tag">Pick a stack</span></div>' +
          '<div class="na-card off"><h2 style="color:#475569">Back end</h2><p>Data, logic and services</p><span class="na-tag">Coming soon</span></div>' +
        '</div>' +
      '</div>';
    bind(root);
  }

  function showStacks(root) {
    var list = STACKS.map(function (st) {
      return '<div class="na-stack ' + (st.enabled ? 'on' : 'off') + '" ' + (st.enabled ? 'data-act="rn"' : '') + '>' +
             '<div><b style="color:' + (st.enabled ? '#f8fafc' : '#475569') + '">' + st.title + '</b><span>' + st.detail + '</span></div>' +
             '<span style="font:600 11px JetBrains Mono,monospace;color:' + (st.enabled ? TEAL : '#475569') + '">' + (st.enabled ? 'Available' : 'Coming soon') + '</span></div>';
    }).join('');
    root.innerHTML =
      '<div class="na-wrap">' +
        '<div class="na-top"><button class="na-pill" data-act="back">← Back</button><span class="na-eyebrow">Step 02 · Front end</span><button class="na-pill" data-act="close">Close</button></div>' +
        '<h1 style="text-align:center">Front end</h1><div class="na-sub" style="text-align:center">Choose a stack</div>' +
        '<div style="max-width:640px;margin:0 auto">' + list + '</div>' +
      '</div>';
    bind(root);
  }

  function showRn(root) {
    var st = { name: '', slug: '', slugEdited: false, org: 'com.example', pkg: '', pkgEdited: false, version: '1.0.0', desc: '', template: 'Blank' };
    function derived() { return st.org.replace(/^\.+|\.+$/g, '') + '.' + (st.slugEdited ? st.slug : slugify(st.name)).replace(/-/g, ''); }
    function render() {
      var slug = st.slugEdited ? st.slug : slugify(st.name);
      var pkg = st.pkgEdited ? st.pkg : derived();
      var okSlug = /^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug);
      var okPkg = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(pkg);
      var okVer = /^\d+\.\d+\.\d+$/.test(st.version);
      var canCreate = !!st.name.trim() && okSlug && okPkg && okVer;
      var manifest = JSON.stringify({ expo: { name: st.name.trim() || 'Your app', slug: slug || 'your-app', version: st.version, template: st.template.toLowerCase(), ios: { bundleIdentifier: pkg }, android: { package: pkg }, description: st.desc.trim() || undefined } }, null, 2);
      root.querySelector('.na-form-wrap').innerHTML =
        '<div class="na-form">' +
          '<div>' +
            '<div class="na-sec"><h3>01 · App identity</h3>' +
              '<label>App name</label><input id="naName" value="' + st.name.replace(/"/g, '&quot;') + '" placeholder="Pulse Studio">' +
              '<label>URL slug</label><input id="naSlug" value="' + slug + '">' +
              '<div class="na-hint ' + (okSlug || !slug ? '' : 'bad') + '">' + (okSlug || !slug ? 'Lowercase letters, numbers and dashes' : 'Use lowercase letters, numbers and dashes only') + '</div>' +
            '</div>' +
            '<div class="na-sec" style="margin-top:12px"><h3>02 · Bundle &amp; release</h3>' +
              '<label>Organization</label><input id="naOrg" value="' + st.org + '">' +
              '<label>Package ID (Android &amp; iOS)</label><input id="naPkg" value="' + pkg + '">' +
              '<div class="na-hint ' + (okPkg ? '' : 'bad') + '">' + (okPkg ? 'Ready for the App Store and Google Play' : 'Needs at least two parts, like com.yourname.app') + '</div>' +
              '<label>Version</label><input id="naVer" value="' + st.version + '">' +
              '<div class="na-hint ' + (okVer ? '' : 'bad') + '">' + (okVer ? 'Example: 1.0.0' : 'Format: 1.0.0') + '</div>' +
            '</div>' +
            '<div class="na-sec" style="margin-top:12px"><h3>03 · Overview (optional)</h3>' +
              '<textarea id="naDesc" rows="2" maxlength="160" placeholder="What your app does, who it is for…">' + st.desc + '</textarea>' +
            '</div>' +
            '<div class="na-sec" style="margin-top:12px"><h3>04 · Starter template</h3><div class="na-chips">' +
              ['Blank|A single screen', 'Tabs|Bottom tab bar', 'Navigation|Stack of screens'].map(function (x) {
                var p = x.split('|'); return '<div class="na-chip ' + (st.template === p[0] ? 'on' : '') + '" data-tpl="' + p[0] + '">' + p[0] + '<small>' + p[1] + '</small></div>';
              }).join('') +
            '</div></div>' +
          '</div>' +
          '<div>' +
            '<div class="na-sec"><h3>Live app blueprint · v' + st.version + '</h3>' +
              '<div style="font:700 14px Inter,system-ui,sans-serif">' + (st.name.trim() || 'Your app') + '</div>' +
              '<div style="font:11px JetBrains Mono,monospace;color:#94a3b8;margin:2px 0 10px">' + (pkg || 'com.example.app') + '</div>' +
              '<pre class="na-preview">' + manifest.replace(/</g, '&lt;') + '</pre>' +
            '</div>' +
            '<button class="na-create" id="naCreate" ' + (canCreate ? '' : 'disabled') + '>Create React Native app →</button>' +
            '<div class="na-hint" style="text-align:center;margin-top:8px">' + (canCreate ? 'Ready to scaffold “' + st.name.trim() + '” (' + st.template + ')' : 'Complete the name, slug, package ID and version') + '</div>' +
          '</div>' +
        '</div>';

      var nm = root.querySelector('#naName'), sl = root.querySelector('#naSlug'), og = root.querySelector('#naOrg'), pk = root.querySelector('#naPkg'), vr = root.querySelector('#naVer'), ds = root.querySelector('#naDesc');
      nm.addEventListener('input', function () { st.name = nm.value; render(); keepFocus('naName'); });
      sl.addEventListener('input', function () { st.slug = sl.value.toLowerCase(); st.slugEdited = true; render(); keepFocus('naSlug'); });
      og.addEventListener('input', function () { st.org = og.value.toLowerCase(); render(); keepFocus('naOrg'); });
      pk.addEventListener('input', function () { st.pkg = pk.value.toLowerCase(); st.pkgEdited = true; render(); keepFocus('naPkg'); });
      vr.addEventListener('input', function () { st.version = vr.value; render(); keepFocus('naVer'); });
      ds.addEventListener('input', function () { st.desc = ds.value.slice(0, 160); render(); keepFocus('naDesc'); });
      root.querySelectorAll('[data-tpl]').forEach(function (c) { c.addEventListener('click', function () { st.template = c.getAttribute('data-tpl'); render(); }); });
      var cb = root.querySelector('#naCreate');
      if (cb) cb.addEventListener('click', function () {
        toast('Creating “' + st.name.trim() + '” (' + pkg + '): project setup comes next');
      });
    }
    var focusId = null;
    function keepFocus(id) { focusId = id; }
    root.innerHTML =
      '<div class="na-wrap">' +
        '<div class="na-top"><button class="na-pill" data-act="front-back">← Back</button><span class="na-eyebrow">Step 03 · Details</span><button class="na-pill" data-act="close">Close</button></div>' +
        '<h1 style="text-align:center">React Native app</h1><div class="na-sub" style="text-align:center">Tell us about the app</div>' +
        '<div class="na-form-wrap"></div>' +
      '</div>';
    bind(root);
    render();
    if (focusId) { var el = root.querySelector('#' + focusId); if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); } }
  }

  function bind(root) {
    root.querySelectorAll('[data-act]').forEach(function (el) {
      el.addEventListener('click', function () {
        var a = el.getAttribute('data-act');
        if (a === 'close') closePicker();
        else if (a === 'front') showStacks(root);
        else if (a === 'back') showRoot(root);
        else if (a === 'front-back') showStacks(root);
        else if (a === 'rn') showRn(root);
      });
    });
  }

  /* ---------- File → Integrate AI: pick Gemini or Claude and save its key (kept on the server) ---------- */
  function aiAppId() { return (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || ''; }
  function applyAiLabel(cfg) {
    if (!cfg || !cfg.label) return;
    window.__fcAiProvider = cfg;
    var l = document.querySelector('#ppTopGemBtn .pp-gem-lbl'); if (l && l.textContent !== cfg.label) l.textContent = cfg.label;
    var b = document.getElementById('ppTopGemBtn'); if (b) b.title = 'Choose ' + cfg.label + ' branch: Wireframe Only vs Apply to App';
  }
  function loadAiCfg() {
    return fetch('/api/ai/config?appId=' + encodeURIComponent(aiAppId()), { cache: 'no-store' }).then(function (r) { return r.json(); })
      .then(function (j) { if (j && j.ok) applyAiLabel(j); return j; }).catch(function () { return null; });
  }
  loadAiCfg();
  setInterval(function () { applyAiLabel(window.__fcAiProvider); }, 1500);   // Play's top bar is rebuilt; keep the label right
  function openAiDialog() {
    var old = document.getElementById('fcAiDlg'); if (old) old.remove();
    var w = document.createElement('div'); w.id = 'fcAiDlg';
    w.style.cssText = 'position:fixed;inset:0;z-index:100001;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;font:13px Inter,system-ui,sans-serif;color:#e2e8f0';
    w.innerHTML = '<div style="width:420px;background:#151925;border:1px solid rgba(255,255,255,.1);border-radius:14px;padding:20px;box-shadow:0 20px 50px rgba(0,0,0,.6)">' +
      '<div style="font-weight:700;font-size:16px;margin-bottom:4px">Integrate AI</div>' +
      '<div style="color:#94a3b8;font-size:12px;margin-bottom:14px">Pick the AI this app uses. The key is stored on the server only and is never shown again.</div>' +
      '<div id="fcAiProv" style="display:flex;gap:8px;margin-bottom:12px">' +
      '<button data-p="claude" type="button">Claude</button><button data-p="gemini" type="button">Gemini</button></div>' +
      '<input id="fcAiKey" type="password" autocomplete="off" spellcheck="false" style="width:100%;box-sizing:border-box;padding:9px 11px;border-radius:8px;border:1px solid rgba(255,255,255,.14);background:#0d1018;color:#f1f5f9;font:12px monospace">' +
      '<div id="fcAiMsg" style="min-height:18px;font-size:11.5px;color:#94a3b8;margin:8px 0 12px"></div>' +
      '<div style="display:flex;justify-content:flex-end;gap:8px"><button id="fcAiCancel" type="button">Cancel</button><button id="fcAiSave" type="button">Save</button></div></div>';
    document.body.appendChild(w);
    var btnCss = 'flex:1;padding:9px;border-radius:8px;border:1px solid rgba(255,255,255,.14);background:#0d1018;color:#e2e8f0;font:600 12.5px Inter,sans-serif;cursor:pointer';
    w.querySelectorAll('button').forEach(function (b) { b.style.cssText = btnCss; });
    document.getElementById('fcAiCancel').style.flex = document.getElementById('fcAiSave').style.flex = 'none';
    document.getElementById('fcAiCancel').style.padding = document.getElementById('fcAiSave').style.padding = '8px 16px';
    var save = document.getElementById('fcAiSave'); save.style.background = '#2dd4bf'; save.style.color = '#04201c'; save.style.border = 'none';
    var prov = 'claude', cfg = null, keyEl = document.getElementById('fcAiKey'), msg = document.getElementById('fcAiMsg');
    function paint() {
      w.querySelectorAll('#fcAiProv button').forEach(function (b) {
        var on = b.getAttribute('data-p') === prov;
        b.style.borderColor = on ? '#2dd4bf' : 'rgba(255,255,255,.14)'; b.style.background = on ? 'rgba(45,212,191,.12)' : '#0d1018';
      });
      var saved = cfg && cfg.provider === prov && cfg.hasKey;
      keyEl.placeholder = saved ? 'Key saved (' + cfg.keyHint + ') — leave blank to keep it' : (prov === 'claude' ? 'sk-ant-…' : 'AIza…');
    }
    w.querySelectorAll('#fcAiProv button').forEach(function (b) { b.onclick = function () { prov = b.getAttribute('data-p'); msg.textContent = ''; paint(); }; });
    w.addEventListener('click', function (e) { if (e.target === w) w.remove(); });
    document.getElementById('fcAiCancel').onclick = function () { w.remove(); };
    save.onclick = function () {
      msg.style.color = '#94a3b8'; msg.textContent = 'Saving…';
      fetch('/api/ai/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: aiAppId(), provider: prov, key: keyEl.value }) })
        .then(function (r) { return r.json(); }).then(function (j) {
          if (!j.ok) { msg.style.color = '#f87171'; msg.textContent = j.error || 'Could not save.'; return; }
          keyEl.value = ''; applyAiLabel(j); w.remove(); toast(j.label + ' is now this app’s AI' + (j.hasKey ? '' : ' (no key saved yet)'));
        }).catch(function () { msg.style.color = '#f87171'; msg.textContent = 'Could not reach the server.'; });
    };
    paint();
    loadAiCfg().then(function (j) { if (j && j.ok) { cfg = j; prov = j.hasKey ? j.provider : prov; paint(); } });
    setTimeout(function () { keyEl.focus(); }, 30);
  }

  /* ---------- File menu (hamburger) ---------- */
  var ITEMS = [
    { label: 'New', run: function () { openPicker(); } },
    { label: 'Import application', run: function () { openImportDialog(); } },
    { label: 'Scan application', run: function () { scanCurrentApp(); } },
    { label: 'Integrate AI', run: function () { openAiDialog(); } },
    { sep: true },
    { label: 'Save .figcraft', run: function () { nativeCmd('menu:Save'); } },
    { label: 'Export wireframe', run: function () { nativeCmd('menu:Export'); } },
    { sep: true },
    { label: 'Undo', run: function () { nativeCmd('menu:Undo'); } },
    { label: 'Redo', run: function () { nativeCmd('menu:Redo'); } },
    { sep: true },
    { label: 'Exit', run: function () { nativeCmd('exit'); } }
  ];

  function installFileMenu() {
    var hl = document.querySelector('.hdr-left');
    if (!hl || document.getElementById('btnFileMenu')) return;
    var wrap = document.createElement('div');
    wrap.id = 'fcFileWrap';
    wrap.style.cssText = 'position:relative;display:inline-flex;flex-shrink:0';
    var btn = document.createElement('button');
    btn.id = 'btnFileMenu';
    btn.className = 'icon-btn';
    btn.title = 'File menu';
    btn.setAttribute('aria-label', 'File menu');
    btn.style.cssText = 'width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;border-radius:9px;background:#14161f;border:1px solid rgba(255,255,255,.09);color:#e2e8f0;cursor:pointer;font-size:16px';
    btn.innerHTML = '&#9776;';
    var menu = document.createElement('div');
    menu.id = 'fcFileMenu';
    menu.style.cssText = 'display:none;position:absolute;top:38px;left:0;min-width:200px;background:#14161f;border:1px solid rgba(255,255,255,.1);border-radius:12px;padding:6px;z-index:10000;box-shadow:0 18px 40px rgba(0,0,0,.6)';
    ITEMS.forEach(function (it) {
      if (it.sep) {
        var hr = document.createElement('div');
        hr.style.cssText = 'height:1px;background:rgba(255,255,255,.08);margin:4px 2px';
        menu.appendChild(hr);
        return;
      }
      var row = document.createElement('div');
      row.textContent = it.label;
      row.style.cssText = 'padding:8px 10px;border-radius:8px;font:500 12.5px Inter,system-ui,sans-serif;color:#e2e8f0;cursor:pointer';
      row.addEventListener('mouseenter', function () { row.style.background = 'rgba(129,140,248,.14)'; });
      row.addEventListener('mouseleave', function () { row.style.background = 'transparent'; });
      row.addEventListener('click', function (ev) {
        ev.stopPropagation();
        menu.style.display = 'none';
        try { it.run(); } catch (e) { toast('That action is not available here'); }
      });
      menu.appendChild(row);
    });
    btn.addEventListener('click', function (ev) {
      ev.stopPropagation();
      menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
    });
    document.addEventListener('click', function () { menu.style.display = 'none'; });
    wrap.appendChild(btn);
    wrap.appendChild(menu);
    hl.insertBefore(wrap, hl.firstChild);
  }

  // ---- Import application: pick a folder on this server by browsing, then sync it as the app's root ----
  function openImportDialog() {
    if (document.getElementById('fcImportDlg')) return;
    var css = document.createElement('style');
    css.textContent = '#fcImportDlg{position:fixed;inset:0;z-index:20000;background:rgba(2,6,23,.6);display:flex;align-items:center;justify-content:center;font:500 12.5px Inter,system-ui,sans-serif;color:#e2e8f0;}' +
      '#fcImportDlg .box{width:560px;max-height:82vh;display:flex;flex-direction:column;background:#14161f;border:1px solid rgba(148,163,184,.16);border-radius:14px;padding:16px;box-shadow:0 30px 80px rgba(0,0,0,.7);}' +
      '#fcImportDlg h3{margin:0 0 4px;font:650 15px Inter,sans-serif;}#fcImportDlg .sub{color:#64748b;font-size:11.5px;margin-bottom:12px;line-height:1.5;}' +
      '#fcImportDlg .opts{display:flex;gap:6px;margin-bottom:10px;}#fcImportDlg .opt{flex:1;padding:7px 6px;border-radius:9px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#64748b;text-align:center;font-weight:600;font-size:11.5px;}' +
      '#fcImportDlg .opt.on{border-color:#818cf8;color:#e0e7ff;background:rgba(99,102,241,.18);}#fcImportDlg .opt.off{opacity:.45;}' +
      '#fcImportDlg .crumb{display:flex;align-items:center;gap:6px;margin-bottom:8px;}' +
      '#fcImportDlg .crumb .cur{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:500 11.5px "JetBrains Mono",monospace;color:#c7d2fe;background:#0a0c12;border:1px solid rgba(255,255,255,.08);border-radius:8px;padding:7px 9px;}' +
      '#fcImportDlg .list{flex:1;min-height:200px;max-height:340px;overflow:auto;border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0a0c12;padding:4px;}' +
      '#fcImportDlg .it{display:flex;align-items:center;gap:8px;padding:7px 9px;border-radius:8px;cursor:pointer;color:#cbd5e1;}#fcImportDlg .it:hover{background:rgba(129,140,248,.12);color:#fff;}' +
      '#fcImportDlg .it .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}' +
      '#fcImportDlg .tag{font-size:10px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;padding:2px 6px;border-radius:6px;background:rgba(52,211,153,.14);color:#6ee7b7;}' +
      '#fcImportDlg .tag.git{background:rgba(251,191,36,.14);color:#fcd34d;}' +
      '#fcImportDlg .empty{color:#64748b;padding:14px;font-size:11.5px;}' +
      '#fcImportDlg label{display:block;color:#94a3b8;font-size:11px;margin:10px 0 4px;letter-spacing:.04em;text-transform:uppercase;}' +
      '#fcImportDlg input{width:100%;box-sizing:border-box;height:34px;border-radius:9px;border:1px solid rgba(255,255,255,.1);background:#0a0c12;color:#f1f5f9;padding:0 10px;font:500 12.5px Inter,sans-serif;outline:none;}' +
      '#fcImportDlg input:focus{border-color:#818cf8;}' +
      '#fcImportDlg .err{color:#fca5a5;font-size:11.5px;min-height:16px;margin-top:8px;}' +
      '#fcImportDlg .row{display:flex;justify-content:flex-end;gap:8px;margin-top:8px;}' +
      '#fcImportDlg .btn{height:32px;padding:0 12px;border-radius:9px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#cbd5e1;cursor:pointer;font-weight:600;}' +
      '#fcImportDlg .btn.pri{background:#4f46e5;border-color:#818cf8;color:#fff;}#fcImportDlg .btn:disabled{opacity:.5;cursor:default;}';
    document.head.appendChild(css);
    var d = document.createElement('div');
    d.id = 'fcImportDlg';
    d.innerHTML = '<div class="box"><h3>Import application</h3>' +
      '<div class="sub">Find the app\'s root folder, then sync it. Craftlas links it and creates its wireframe. Scanning comes next.</div>' +
      '<div class="opts"><div class="opt on">Local folder</div><div class="opt off" title="Coming next">Git URL</div><div class="opt off" title="Coming next">Upload zip</div></div>' +
      '<div class="crumb"><button class="btn" id="fcImpUp" title="Up one folder">↑ Up</button><div class="cur" id="fcImpCur">…</div></div>' +
      '<div class="list" id="fcImpList"></div>' +
      '<label>App name</label><input id="fcImpName" placeholder="defaults to the folder name" maxlength="60">' +
      '<div class="err" id="fcImpErr"></div>' +
      '<div class="row"><button class="btn" id="fcImpCancel">Cancel</button><button class="btn pri" id="fcImpGo">Sync this folder as app root</button></div></div>';
    document.body.appendChild(d);
    var curEl = document.getElementById('fcImpCur'), listEl = document.getElementById('fcImpList');
    var nameIn = document.getElementById('fcImpName'), errEl = document.getElementById('fcImpErr');
    var go = document.getElementById('fcImpGo'), upBtn = document.getElementById('fcImpUp');
    var here = '/root', parent = null;
    function close() { d.remove(); }
    document.getElementById('fcImpCancel').onclick = close;
    d.addEventListener('mousedown', function (e) { if (e.target === d) close(); });
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });
    function esc2(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    async function load(p) {
      errEl.textContent = '';
      try {
        var r = await fetch('/api/import/browse?path=' + encodeURIComponent(p || here), { cache: 'no-store' });
        var j = await r.json().catch(function () { return {}; });
        if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
        here = j.path; parent = j.parent;
        curEl.textContent = here; curEl.title = here;
        upBtn.disabled = !parent;
        if (!nameIn.value) nameIn.placeholder = here.split('/').filter(Boolean).pop() || 'app name';
        listEl.innerHTML = j.entries.length ? j.entries.map(function (x) {
          var tag = x.isGit ? '<span class="tag git">git</span>' : (x.isProject ? '<span class="tag">project</span>' : '');
          return '<div class="it" data-p="' + esc2(x.path) + '" title="' + esc2(x.path) + '"><span>▸</span><span class="nm">' + esc2(x.name) + '</span>' + tag + '</div>';
        }).join('') : '<div class="empty">No folders here. Use ↑ Up, or sync this folder if it is the app root.</div>';
      } catch (err) { errEl.textContent = String((err && err.message) || err); }
    }
    listEl.addEventListener('click', function (e) {
      var it = e.target.closest && e.target.closest('.it'); if (it) load(it.getAttribute('data-p'));
    });
    upBtn.onclick = function () { if (parent) load(parent); };
    go.onclick = async function () {
      errEl.textContent = '';
      var name = nameIn.value.trim() || (here.split('/').filter(Boolean).pop() || '');
      go.disabled = true; go.textContent = 'Syncing…';
      try {
        var r = await fetch('/api/import/local', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name, path: here }) });
        var j = await r.json().catch(function () { return {}; });
        if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
        toast('Synced ' + j.id + ' (' + j.language + '). It is in the Apps menu now.', 'success');
        close();
      } catch (err) {
        errEl.textContent = String((err && err.message) || err);
        go.disabled = false; go.textContent = 'Sync this folder as app root';
      }
    };
    load('/root');
    setTimeout(function () { nameIn.focus(); }, 0);
  }
  // ---- Scan review: phase 1 (the stack). Shown after a scan; confirm the stack to save it. ----
  function esc3(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  var FIELD_LABEL = { reactNative: 'React Native', expoSdk: 'Expo SDK', navigation: 'Navigation', nodeRequired: 'Node required', language: 'Language', ui: 'UI', platform: 'Platform', device: 'Device', buildTool: 'Build tool',
    androidGradlePlugin: 'Android Gradle Plugin', kotlin: 'Kotlin', compileSdk: 'compileSdk', targetSdk: 'targetSdk', minSdk: 'minSdk',
    applicationId: 'Application ID', versionName: 'Version', libraries: 'Libraries', activities: 'Activities' };
  var SCAN_STEPS = [['reading', 'Read the code'], ['sorting', 'Sort screens and components'], ['engine', 'Start the wireframe engine'],
    ['screens', 'Draw the screens'], ['components', 'Draw the components'], ['saving', 'Save the wireframe']];
  // Overall scan progress 0–100 from the step + "N of M" in the step text (deep scans spend most time rendering)
  var SCAN_BANDS = { reading: [0, 4], sorting: [4, 78], engine: [78, 80], screens: [80, 92], components: [92, 97], saving: [97, 100] };
  window.fcScanProgress = function (st) {
    if (!st) return { pct: 0, label: '' };
    if (st.status === 'done') return { pct: 100, label: 'Done' };
    var band = SCAN_BANDS[st.step] || [0, 4], m = String(st.stepText || '').match(/(\d+) of (\d+)/);
    var f = m ? Math.min(1, (+m[1]) / Math.max(1, +m[2])) : 0.15;
    var pct = Math.round(band[0] + (band[1] - band[0]) * f);
    var eta = '';
    if (m && st.steps && st.steps.length > 1) {                 // ETA from the rate of "N of M" updates in this step
      var pts = st.steps.filter(function (s) { return s.step === st.step && /(\d+) of (\d+)/.test(s.text); });
      if (pts.length >= 2) {
        var a = pts[0], b = pts[pts.length - 1], na = +a.text.match(/(\d+) of/)[1], nb = +b.text.match(/(\d+) of/)[1];
        if (nb > na) { var per = (b.at - a.at) / (nb - na), left = Math.max(0, (+m[2] - nb) * per); var mins = Math.round(left / 60000); eta = left < 60000 ? '<1 min left' : '~' + mins + ' min left'; }
      }
    }
    return { pct: pct, label: (m ? m[1] + ' of ' + m[2] : ''), eta: eta };
  };
  function openScanReview(appId, res) {
    var old = document.getElementById('fcScanDlg'); if (old) old.remove();
    var css = document.getElementById('fcScanDlgCss');
    if (!css) {
      css = document.createElement('style'); css.id = 'fcScanDlgCss';
      css.textContent = '#fcScanDlg{position:fixed;inset:0;z-index:20000;background:rgba(2,6,23,.6);display:flex;align-items:center;justify-content:center;font:500 12.5px Inter,system-ui,sans-serif;color:#e2e8f0;}' +
        '#fcScanDlg .box{width:520px;max-height:82vh;display:flex;flex-direction:column;background:#14161f;border:1px solid rgba(148,163,184,.16);border-radius:14px;padding:18px;box-shadow:0 30px 80px rgba(0,0,0,.7);}' +
        '#fcScanDlg h3{margin:0 0 2px;font:650 15px Inter,sans-serif;}#fcScanDlg .sub{color:#64748b;font-size:11.5px;margin-bottom:12px;line-height:1.5;}' +
        '#fcScanDlg .phase{align-self:flex-start;font-size:10px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;padding:3px 7px;border-radius:6px;background:rgba(129,140,248,.18);color:#c7d2fe;margin-bottom:10px;}' +
        '#fcScanDlg .tbl{flex:1;min-height:0;overflow:auto;border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0a0c12;}' +
        '#fcScanDlg .r{display:grid;grid-template-columns:150px 1fr;gap:10px;padding:8px 10px;border-bottom:1px solid rgba(255,255,255,.05);}#fcScanDlg .r:last-child{border-bottom:0;}' +
        '#fcScanDlg .k{color:#94a3b8;font-size:11.5px;}#fcScanDlg .v{color:#f1f5f9;word-break:break-word;}#fcScanDlg .src{display:block;color:#64748b;font:500 10.5px "JetBrains Mono",monospace;margin-top:2px;}' +
        '#fcScanDlg .note{color:#fcd34d;font-size:11.5px;margin-top:10px;line-height:1.5;}' +
        '#fcScanDlg .row{display:flex;justify-content:flex-end;gap:8px;margin-top:12px;}' +
        '#fcScanDlg .btn{height:32px;padding:0 14px;border-radius:9px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#cbd5e1;cursor:pointer;font-weight:600;}' +
        '#fcScanDlg .btn.pri{background:#4f46e5;border-color:#818cf8;color:#fff;}#fcScanDlg .btn:disabled{opacity:.5;cursor:default;}' +
        '#fcScanDlg .err{color:#fca5a5;font-size:11.5px;margin-top:8px;min-height:14px;}' +
        '#fcScanDlg .warn{margin-top:10px;padding:9px 11px;border-radius:9px;background:rgba(245,158,11,.1);border:1px solid rgba(245,158,11,.4);color:#fcd34d;font-size:11.5px;line-height:1.5;}' +
        '#fcScanDlg .steps{border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0a0c12;padding:6px;}' +
        '#fcScanDlg .st{display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:8px;color:#64748b;}' +
        '#fcScanDlg .st .dot{width:18px;height:18px;border-radius:50%;border:1.5px solid rgba(148,163,184,.35);flex:none;display:grid;place-items:center;font-size:11px;}' +
        '#fcScanDlg .st.now{color:#f1f5f9;background:rgba(129,140,248,.1);}#fcScanDlg .st.now .dot{border-color:#818cf8;border-top-color:transparent;animation:fcScanSpin .8s linear infinite;}' +
        '#fcScanDlg .st.ok{color:#cbd5e1;}#fcScanDlg .st.ok .dot{border-color:#34d399;background:rgba(52,211,153,.16);color:#6ee7b7;}' +
        '#fcScanDlg .st.bad{color:#fca5a5;}#fcScanDlg .st.bad .dot{border-color:#f87171;color:#fca5a5;}' +
        '#fcScanDlg .live{color:#94a3b8;font:500 11px "JetBrains Mono",monospace;margin-top:10px;min-height:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
        '#fcScanDlg .sum{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px;}' +
        '#fcScanDlg .sum div{border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0a0c12;padding:10px;text-align:center;}' +
        '#fcScanDlg .fc-pbar{height:8px;border-radius:99px;background:#1e2330;overflow:hidden;margin:12px 0 4px}#fcScanDlg .fc-pbar-in{height:100%;background:linear-gradient(90deg,#6366f1,#2dd4bf);border-radius:99px;transition:width .5s ease}' +
        '#fcScanDlg .fc-pbar-t{display:flex;justify-content:space-between;font-size:11.5px;color:#94a3b8;margin-bottom:8px}#fcScanDlg .fc-pbar-t b{color:#e2e8f0}' +
        '#fcScanDlg .sum b{display:block;font:650 20px Inter,sans-serif;color:#f1f5f9;}#fcScanDlg .sum span{color:#64748b;font-size:11px;}' +
        '@keyframes fcScanSpin{to{transform:rotate(360deg)}}';
      document.head.appendChild(css);
    }
    var d = document.createElement('div'); d.id = 'fcScanDlg';
    d.innerHTML = '<div class="box" id="fcScanBox"></div>';
    document.body.appendChild(d);
    var box = document.getElementById('fcScanBox'), timer = null, closed = false;
    function close() { closed = true; if (timer) clearInterval(timer); d.remove(); }
    d.addEventListener('mousedown', function (e) { if (e.target === d) close(); });
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });

    // ---------- screen 1: confirm the stack ----------
    function showStack(stack, status) {
      var rows = [];
      (stack.fields || []).forEach(function (f) {
        var v = Array.isArray(f.value) ? f.value.join(', ') : String(f.value);
        rows.push('<div class="r"><div class="k">' + esc3(FIELD_LABEL[f.key] || f.key) + '</div><div class="v">' + esc3(v) + '<span class="src">' + esc3(f.source) + '</span></div></div>');
      });
      (stack.compat || []).forEach(function (c) {
        var bad = c.installedHere === false;
        rows.push('<div class="r"><div class="k">' + (bad ? '⚠ ' : '✓ ') + esc3(c.item) + '</div><div class="v">' + esc3(String(c.current)) + (c.required && c.required !== 'any' ? ' <span style="color:#64748b">(needs ' + esc3(c.required) + '+)</span>' : '') +
          '<span class="src">' + esc3(c.note) + '</span>' +
          (c.install ? '<div class="fc-inst" data-inst="' + esc3(c.install) + '" style="margin-top:6px;display:flex;gap:8px;align-items:center"><button class="btn" data-inst-btn="' + esc3(c.install) + '" style="height:28px;padding:0 12px;border-color:rgba(56,189,248,.5);color:#7dd3fc">⬇ Install</button><span class="fc-inst-st" style="font-size:11px;color:#94a3b8"></span></div>' : '') +
          '</div></div>');
      });
      var approved = status === 'stack-approved' || status === 'done' || status === 'failed';
      box.innerHTML = '<span class="phase">Scan · step 1 of 2</span><h3>Confirm the stack</h3>' +
        '<div class="sub">The scanner read <b>' + esc3(appId) + '</b>\'s build files and manifest. Check this is right, then start the scan of its screens.</div>' +
        '<div class="tbl" id="fcScanTbl">' + (rows.join('') || '<div class="r"><div class="k">Nothing found</div><div class="v">No stack markers were found in this folder.</div></div>') + '</div>' +
        '<div class="note" id="fcScanNote">' + (approved ? 'Stack already approved. Press the button to scan the screens and components.' : (stack.notes || []).map(esc3).join(' ')) + '</div>' +
        '<div class="warn"><b>Token warning.</b> The scan itself runs on this server and uses no AI tokens. Drawing real screen layouts needs a layout file written from the code by an AI, and that is what uses tokens (a full run of this app took about 15% of a weekly allowance). If the layout file already exists it is reused without new AI work.</div>' +
        '<div class="err" id="fcScanErr"></div>' +
        (stack.stack === 'react-native' ? '<div class="note" style="color:#c4b5fd"><b>Deep scan</b> renders every screen of the running web build in a headless browser, reads each element (position, size, text, colours, corners, borders) and taps every button to find where it goes. No AI tokens. Needs the app\'s web preview setting.</div>' : '') +
        '<div class="row"><button class="btn" id="fcScanCancel">Not now</button>' +
        (stack.stack === 'react-native' ? '<button class="btn" id="fcScanDeep" style="border-color:rgba(167,139,250,.6);color:#ddd6fe" title="Render every screen and tap every button (takes several minutes)">🔬 Deep scan</button>' : '') +
        '<button class="btn pri" id="fcScanApprove">' + (approved ? 'Scan screens' : 'Approve stack and scan') + '</button></div>';
      document.getElementById('fcScanCancel').onclick = close;
      document.getElementById('fcScanApprove').onclick = function () { runScan(false); };
      var deepBtn = document.getElementById('fcScanDeep');
      if (deepBtn) deepBtn.onclick = function () { runScan(true); };
      wireInstalls(stack);
    }

    // Toolchain installs: each missing piece of the stack gets an Install button (runs on the server, logged)
    function wireInstalls(stack) {
      var tmr = null;
      function paint(j) {
        var any = false;
        Object.keys((j && j.installs) || {}).forEach(function (a) {
          var x = j.installs[a], row = box.querySelector('[data-inst="' + a + '"]'); if (!row) return;
          var st = row.querySelector('.fc-inst-st'), b = row.querySelector('button');
          if (x.state === 'running') { any = true; b.disabled = true; b.textContent = '⏳ Installing…'; st.textContent = (x.tail || '').split('\n').filter(Boolean).slice(-1)[0] || ''; }
          else if (x.state === 'done') { b.disabled = true; b.textContent = '✓ Installed'; st.textContent = 'Re-open Scan to re-check the stack.'; }
          else if (x.state === 'failed') { b.disabled = false; b.textContent = '↻ Retry install'; st.innerHTML = '<span style="color:#fca5a5">Failed:</span> ' + esc3((x.tail || '').split('\n').filter(Boolean).slice(-2).join(' · ')); }
        });
        if (any && !closed) tmr = setTimeout(poll, 3000);
      }
      function poll() { fetch('/api/scan/install-status?appId=' + encodeURIComponent(appId), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(paint).catch(function () {}); }
      box.querySelectorAll('[data-inst-btn]').forEach(function (b) {
        b.onclick = function () {
          var a = b.getAttribute('data-inst-btn');
          var warn = a === 'node' ? 'Install a newer Node.js on this server?\nIt goes into /usr/local/bin (used by builds and terminals). Services that pin /usr/bin/node keep their version.' : (a === 'deps' ? 'Install this app\'s dependencies (npm/bun install in the app folder)?' : 'Install ' + a.replace('pm-', '') + ' globally?');
          if (!confirm(warn)) return;
          b.disabled = true; b.textContent = 'Starting…';
          fetch('/api/scan/install', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: appId, action: a }) })
            .then(function (r) { return r.json(); }).then(function (j) { if (!j.ok) { alert(j.error || 'Could not start'); b.disabled = false; b.textContent = '⬇ Install'; } poll(); });
        };
      });
      poll();
    }

    // ---------- screen 2: the scan running, then its result ----------
    function showRun(st) {
      var cur = st.step || 'reading', idx = -1, failed = st.status === 'failed', done = st.status === 'done';
      SCAN_STEPS.forEach(function (x, i) { if (x[0] === cur) idx = i; });
      if (done) idx = SCAN_STEPS.length;
      var list = SCAN_STEPS.map(function (x, i) {
        var cls = i < idx ? 'ok' : (i === idx ? (failed ? 'bad' : 'now') : '');
        return '<div class="st ' + cls + '"><span class="dot">' + (i < idx ? '✓' : (i === idx && failed ? '!' : '')) + '</span>' + esc3(x[1]) + '</div>';
      }).join('');
      var c = st.counts || {}, sum = '', btns;
      if (done) {
        sum = '<div class="sum"><div><b>' + (c.screens || 0) + '</b><span>screens</span></div><div><b>' + (c.components || 0) + '</b><span>components</span></div><div><b>' + (c.lowConfidence || 0) + '</b><span>low confidence</span></div></div>' +
          '<div class="note" style="color:#94a3b8">' + (c.drawn ? 'Drawn from the code' + (c.layers ? ' (' + c.layers + ' layers)' : '') + '. ' : 'Placeholder frames only: no drawn layout exists for this app yet. ') + 'Everything is marked Unreviewed.</div>';
        btns = '<button class="btn" id="fcScanAgain">Scan again</button><button class="btn" id="fcScanCmp">View components</button><button class="btn pri" id="fcScanScr">View screens</button>';
      } else if (failed) {
        btns = '<button class="btn" id="fcScanCancel2">Close</button><button class="btn pri" id="fcScanAgain">Try again</button>';
      } else btns = '<button class="btn" id="fcScanCancel2" title="The scan keeps running">Hide</button>';
      box.innerHTML = '<span class="phase">Scan · step 2 of 2</span><h3>' + (done ? 'Scan finished' : failed ? 'Scan failed' : 'Scanning the app') + '</h3>' +
        '<div class="sub">' + (done ? 'The wireframe for <b>' + esc3(appId) + '</b> is on the canvas.' : failed ? 'The scan of <b>' + esc3(appId) + '</b> stopped.' : 'Reading <b>' + esc3(appId) + '</b> and writing its wireframe. This window follows each step.') + '</div>' +
        (!done && !failed ? (function () { var p = window.fcScanProgress(st); return '<div class="fc-pbar"><div class="fc-pbar-in" style="width:' + p.pct + '%"></div></div><div class="fc-pbar-t"><b>' + p.pct + '%</b><span>' + esc3(p.label) + (p.eta ? ' · ' + esc3(p.eta) : '') + '</span></div>'; })() : '') +
        '<div class="steps">' + list + '</div>' +
        (failed ? '<div class="err">' + esc3(st.stepText || '') + '</div>' : '<div class="live">' + esc3(done ? '' : (st.stepText || 'Starting…')) + '</div>') + sum +
        '<div class="row">' + btns + '</div>';
      var x = document.getElementById('fcScanCancel2'); if (x) x.onclick = close;
      var a = document.getElementById('fcScanAgain'); if (a) a.onclick = function () { runScan(!!window.__fcLastDeep); };
      function go(pid) {
        close();
        var here = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || '';
        if (here !== appId) { if (typeof toast === 'function') toast('Open ' + appId + ' from the Apps menu to see its wireframe.', 'info'); return; }
        try { if (pid && typeof selectPage === 'function') selectPage(pid); } catch (_) { }
      }
      var s1 = document.getElementById('fcScanScr'); if (s1) s1.onclick = function () { go(st.screensPage); };
      var s2 = document.getElementById('fcScanCmp'); if (s2) s2.onclick = function () { go(st.componentsPage); };
    }
    function poll() {
      fetch('/api/scan/status?appId=' + encodeURIComponent(appId), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (j) {
        if (closed || !j.ok) return;
        if (j.status === 'scanning' || j.status === 'done' || j.status === 'failed') showRun(j);
        if (j.status === 'done' || j.status === 'failed') { clearInterval(timer); timer = null; }
      }).catch(function () { });
    }
    function runScan(deep) {
      window.__fcLastDeep = !!deep;
      showRun({ status: 'scanning', step: 'reading', stepText: deep ? 'Starting the deep scan…' : 'Starting…' });
      fetch('/api/scan/approve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: appId, deep: !!deep }) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status)); return j; }); })
        .then(function (j) { if (typeof toast === 'function') toast(j.note, 'success'); try { if (typeof pollState === 'function') pollState(true); } catch (_) { } poll(); })
        .catch(function (err) { if (!closed) { if (timer) { clearInterval(timer); timer = null; } showRun({ status: 'failed', step: 'reading', stepText: String((err && err.message) || err) }); } });
      if (timer) clearInterval(timer);
      timer = setInterval(poll, 600);
    }

    box.innerHTML = '<span class="phase">Scan</span><h3>Loading…</h3>';
    if (res && res.stack) showStack(res.stack, res.status);
    else fetch('/api/scan/status?appId=' + encodeURIComponent(appId), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j.ok || !j.stack) { box.innerHTML = '<h3>No scan yet</h3><div class="sub">' + esc3(j.error || 'Press Scan first.') + '</div>'; return; }
      if (j.status === 'scanning') { showRun(j); timer = setInterval(poll, 600); } else if (j.status === 'done') showRun(j); else showStack(j.stack, j.status);
    }).catch(function (err) { box.innerHTML = '<h3>Could not load the scan</h3><div class="sub">' + esc3(String(err)) + '</div>'; });
  }
  window.fcOpenScanReview = openScanReview;

  // Scan application (File menu): run phase 1 for the app open in this Studio, then show the stack for approval.
  async function scanCurrentApp() {
    var id = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || '';
    if (!id || id === (window.FC_SELF_APP || '')) { toast('Craftlas is the Studio itself. Open a linked app to scan it.', 'amber'); return; }
    try {
      var r = await fetch('/api/scan/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: id }) });
      var j = await r.json().catch(function () { return {}; });
      if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
      openScanReview(id, j);
    } catch (err) { toast('Scan: ' + String((err && err.message) || err), 'amber'); }
  }
  // ---- Review (inside Play): walk the scanned screens and components and approve, flag or remove each one ----
  (function () {
    var FILTER = 'all', ITEMS = [], APP = '', WALK = -1;
    function css() {
      if (document.getElementById('fcRvCss')) return;
      var c = document.createElement('style'); c.id = 'fcRvCss';
      c.textContent = '#fcRvBtn{height:30px;padding:0 11px;border-radius:8px;border:1px solid rgba(245,158,11,.45);background:rgba(245,158,11,.12);color:#fcd34d;font:600 11.5px Inter,sans-serif;cursor:pointer;margin-left:8px;}' +
        '#fcRvBtn:hover{background:rgba(245,158,11,.22);}' +
        '#fcRvPanel{position:fixed;top:64px;right:16px;bottom:16px;width:400px;z-index:30000;display:flex;flex-direction:column;background:#14161f;border:1px solid rgba(148,163,184,.18);border-radius:14px;box-shadow:0 30px 80px rgba(0,0,0,.7);font:500 12px Inter,sans-serif;color:#e2e8f0;}' +
        '#fcRvPanel .hd{padding:14px 14px 10px;border-bottom:1px solid rgba(255,255,255,.07);}#fcRvPanel h3{margin:0;font:650 14px Inter,sans-serif;}' +
        '#fcRvPanel .prog{color:#94a3b8;font-size:11.5px;margin-top:4px;}#fcRvPanel .bar{height:5px;border-radius:3px;background:rgba(255,255,255,.07);margin-top:8px;overflow:hidden;}#fcRvPanel .bar i{display:block;height:100%;background:#34d399;}' +
        '#fcRvPanel .tabs{display:flex;gap:6px;margin-top:10px;}#fcRvPanel .tab{padding:5px 9px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#94a3b8;cursor:pointer;font-size:11px;font-weight:600;}#fcRvPanel .tab.on{border-color:#818cf8;color:#fff;background:rgba(99,102,241,.18);}' +
        '#fcRvPanel .list{flex:1;overflow:auto;padding:6px;}' +
        '#fcRvPanel .it{padding:9px 10px;border-radius:9px;border:1px solid rgba(255,255,255,.06);margin-bottom:6px;background:#0a0c12;}' +
        '#fcRvPanel .nm{font-weight:600;color:#f1f5f9;word-break:break-word;}#fcRvPanel .meta{color:#64748b;font-size:10.5px;margin-top:2px;}' +
        '#fcRvPanel .st{display:inline-block;font-size:10px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;padding:2px 6px;border-radius:5px;margin-left:6px;}' +
        '#fcRvPanel .st.unreviewed{background:rgba(148,163,184,.14);color:#94a3b8;}#fcRvPanel .st.approved{background:rgba(52,211,153,.16);color:#6ee7b7;}#fcRvPanel .st.flagged{background:rgba(245,158,11,.16);color:#fcd34d;}#fcRvPanel .st.removed{background:rgba(248,113,113,.14);color:#fca5a5;}' +
        '#fcRvPanel .acts{display:flex;gap:6px;margin-top:8px;}#fcRvPanel .acts button{height:26px;padding:0 9px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#cbd5e1;cursor:pointer;font-size:11px;font-weight:600;}' +
        '#fcRvPanel .acts button.ok:hover{border-color:#34d399;color:#6ee7b7;}#fcRvPanel .acts button.fl:hover{border-color:#f59e0b;color:#fcd34d;}#fcRvPanel .acts button.rm:hover{border-color:#f87171;color:#fca5a5;}' +
        'body.fc-rv-open #protoPlayOverlay{right:432px !important;width:auto !important;}' +
        '#protoPlayOverlay .pp-topbar .pp-right{flex-wrap:nowrap;min-width:0;}' +
        '#fcRvBtn{margin-left:0;margin-right:2px;flex:none;}' +
        'body.fc-rv-open #protoPlayOverlay .pp-topbar .pp-right .pp-btn{font-size:0 !important;gap:0 !important;padding:0 8px !important;min-width:32px;justify-content:center;}' +
        'body.fc-rv-open #protoPlayOverlay .pp-topbar .pp-right .pp-btn svg{margin:0 !important;}' +
        'body.fc-rv-open #protoPlayOverlay .pp-topbar .pp-center{min-width:0;overflow:hidden;}' +
        '#fcShotLayer{position:absolute;inset:0;z-index:80;cursor:crosshair;background:rgba(2,6,23,.25);}' +
        '#fcShotLayer .box{position:absolute;border:2px solid #22d3ee;background:rgba(34,211,238,.12);}' +
        '#fcShotLayer .tip{position:absolute;left:50%;top:10px;transform:translateX(-50%);background:#0b0f17;color:#e2e8f0;border:1px solid rgba(34,211,238,.5);border-radius:8px;padding:5px 10px;font:600 11.5px Inter,sans-serif;pointer-events:none;}' +
        '#fcRvPanel .ft{padding:10px 14px;border-top:1px solid rgba(255,255,255,.07);display:flex;justify-content:space-between;align-items:center;}#fcRvPanel .ft button{height:30px;padding:0 12px;border-radius:8px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#cbd5e1;cursor:pointer;font-weight:600;}';
      document.head.appendChild(c);
    }
    function appId() { return (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || ''; }
    function load() {
      APP = appId();
      return fetch('/api/scan/review?appId=' + encodeURIComponent(APP), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (j) {
        ITEMS = (j && j.ok) ? j.items : []; return ITEMS;
      }).catch(function () { ITEMS = []; });
    }
    function setStatus(name, status) {
      var it = ITEMS.filter(function (x) { return x.name === name; })[0]; if (it) it.status = status;
      render();
      return fetch('/api/scan/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, name: name, status: status }) })
        .then(function (r) { return r.json(); }).then(function (j) { if (!j.ok) throw new Error(j.error); })
        .catch(function (err) { if (typeof toast === 'function') toast('Could not save review: ' + err.message, 'amber'); load().then(render); });
    }
    function esc4(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    function render() {
      var p = document.getElementById('fcRvPanel'); if (!p) return;
      var sc = ITEMS.filter(function (x) { return x.kind === 'screen'; }), cp = ITEMS.filter(function (x) { return x.kind === 'component'; });
      var done = ITEMS.filter(function (x) { return x.status === 'approved' || x.status === 'removed'; }).length;
      var pct = ITEMS.length ? Math.round(done / ITEMS.length * 100) : 0;
      var shown = ITEMS.filter(function (x) { return FILTER === 'all' || (FILTER === 'open' ? x.status === 'unreviewed' : x.status === FILTER); });
      var rows = shown.map(function (x) {
        var label = { unreviewed: 'Unreviewed', approved: 'Approved', flagged: 'Flagged', removed: 'Removed' }[x.status];
        return '<div class="it"><div class="nm">' + esc4(x.name) + '<span class="st ' + x.status + '">' + label + '</span></div>' +
          '<div class="meta">' + (x.kind === 'screen' ? 'Screen' : 'Component') + ' · ' + esc4(x.confidence) + (x.uses != null ? ' · ' + x.uses + '×' : '') + '</div>' +
          (x.note ? '<div class="meta" style="color:#fcd34d;margin-top:4px;">Note: ' + esc4(x.note) + '</div>' : '') +
          '<div class="acts"><button class="ok" data-s="approved" data-n="' + esc4(x.name) + '">✓ Approve</button><button class="fl" data-s="flagged" data-n="' + esc4(x.name) + '">⚑ Flag</button><button class="rm" data-s="removed" data-n="' + esc4(x.name) + '">✕ Remove</button>' +
          (x.status !== 'unreviewed' ? '<button data-s="unreviewed" data-n="' + esc4(x.name) + '">Undo</button>' : '') + '</div></div>';
      }).join('');
      if (WALK >= 0) { renderWalk(); return; }
      p.innerHTML = '<div class="hd"><h3>Review the scan</h3><div class="prog">' + done + ' of ' + ITEMS.length + ' decided · ' + sc.length + ' screens, ' + cp.length + ' components</div><div class="bar"><i style="width:' + pct + '%"></i></div>' +
        '<button id="fcWkStart" style="margin-top:10px;width:100%;height:34px;border-radius:9px;border:1px solid #818cf8;background:#4f46e5;color:#fff;font:600 12px Inter,sans-serif;cursor:pointer;">▶ Walk through the app, screen by screen</button>' +
        '<div class="tabs">' + [['all', 'All'], ['open', 'Unreviewed'], ['flagged', 'Flagged'], ['approved', 'Approved']].map(function (t) { return '<span class="tab' + (FILTER === t[0] ? ' on' : '') + '" data-f="' + t[0] + '">' + t[1] + '</span>'; }).join('') + '</div></div>' +
        '<div class="list">' + (rows || '<div class="meta" style="padding:14px">Nothing here. Run a scan first, or change the filter.</div>') + '</div>' +
        '<div class="ft"><span class="meta">Decisions are saved for this app</span><button id="fcRvClose">Close</button></div>';
      p.querySelectorAll('.tab').forEach(function (t) { t.onclick = function () { FILTER = t.getAttribute('data-f'); render(); }; });
      p.querySelectorAll('.acts button').forEach(function (b) { b.onclick = function () { setStatus(b.getAttribute('data-n'), b.getAttribute('data-s')); }; });
      document.getElementById('fcRvClose').onclick = closePanel;
      var ws = document.getElementById('fcWkStart');
      if (ws) ws.onclick = function () { var list = screens(); var first = list.findIndex(function (x) { return x.status === 'unreviewed'; }); WALK = first >= 0 ? first : 0; renderWalk(); };
    }
    function closePanel() { WALK = -1; document.body.classList.remove('fc-rv-open'); var p = document.getElementById('fcRvPanel'); if (p) p.remove(); try { window.dispatchEvent(new Event('resize')); } catch (_) { } }

    // ---- Walkthrough: one screen at a time, shown in Play, with what the scan left out and a box for what's missing ----
    function screens() { return ITEMS.filter(function (x) { return x.kind === 'screen'; }); }
    function frameIdFor(name) {
      var sel = document.getElementById('ppScreenSelect'); if (!sel) return 0;
      var o = [].slice.call(sel.options).filter(function (op) { return op.textContent.replace(/^[^A-Za-z]+/, '').split(' · Unreviewed')[0].trim() === name; })[0];
      return o ? Number(o.value) : 0;
    }
    // In-app screenshot: capture the screen shown in Play (rendered by the wireframe engine), whole or a dragged region
    function startShot(upload) {
      var wrap = document.getElementById('ppCanvasWrap'), sel = document.getElementById('ppScreenSelect');
      if (!wrap || !playOpen() || !sel || !sel.value) { if (typeof toast === 'function') toast('Open a screen in Play first.', 'amber'); return; }
      var old = document.getElementById('fcShotLayer'); if (old) old.remove();
      var L = document.createElement('div'); L.id = 'fcShotLayer';
      L.innerHTML = '<div class="tip">Drag a box to capture part of the screen, or click for the whole screen. Esc cancels.</div>';
      wrap.appendChild(L);
      var r0 = wrap.getBoundingClientRect(), start = null, box = null;
      function frac(e) { return { x: Math.max(0, Math.min(1, (e.clientX - r0.left) / r0.width)), y: Math.max(0, Math.min(1, (e.clientY - r0.top) / r0.height)) }; }
      function done() { L.remove(); document.removeEventListener('keydown', esc, true); }
      function esc(e) { if (e.key === 'Escape') { e.preventDefault(); done(); } }
      document.addEventListener('keydown', esc, true);
      L.addEventListener('mousedown', function (e) { e.preventDefault(); e.stopPropagation(); start = frac(e); box = document.createElement('div'); box.className = 'box'; L.appendChild(box); });
      L.addEventListener('mousemove', function (e) {
        if (!start) return; var p = frac(e);
        box.style.left = (Math.min(start.x, p.x) * 100) + '%'; box.style.top = (Math.min(start.y, p.y) * 100) + '%';
        box.style.width = (Math.abs(p.x - start.x) * 100) + '%'; box.style.height = (Math.abs(p.y - start.y) * 100) + '%';
      });
      L.addEventListener('mouseup', function (e) {
        e.stopPropagation(); if (!start) return;
        var p = frac(e), x0 = Math.min(start.x, p.x), y0 = Math.min(start.y, p.y), w = Math.abs(p.x - start.x), h = Math.abs(p.y - start.y);
        if (w < 0.02 || h < 0.02) { x0 = 0; y0 = 0; w = 1; h = 1; }          // a click captures the whole screen
        done();
        var img = new Image();
        img.onload = function () {
          var c = document.createElement('canvas'), sx = Math.round(x0 * img.naturalWidth), sy = Math.round(y0 * img.naturalHeight);
          c.width = Math.max(1, Math.round(w * img.naturalWidth)); c.height = Math.max(1, Math.round(h * img.naturalHeight));
          c.getContext('2d').drawImage(img, sx, sy, c.width, c.height, 0, 0, c.width, c.height);
          c.toBlob(function (blob) { if (blob) upload([new File([blob], 'screenshot.png', { type: 'image/png' })]); }, 'image/png');
        };
        img.onerror = function () { if (typeof toast === 'function') toast('Could not render the screen for the screenshot.', 'amber'); };
        img.src = '/api/canvas.png?rev=shot' + Date.now() + '&isolate=' + encodeURIComponent(sel.value);
      });
    }
    function playOpen() { var ov = document.getElementById('protoPlayOverlay'); return !!(ov && ov.classList.contains('open')); }
    function showScreen(name) {
      var tries = 0;
      if (!playOpen() && typeof window.openProtoPlayer === 'function') window.openProtoPlayer();
      (function attempt() {
        var fid = frameIdFor(name);
        if (playOpen() && fid && typeof window.protoJumpToFrame === 'function') {
          if (typeof window.setProtoMode === 'function') window.setProtoMode('play');   // render it like the Play button: interactive, full size
          window.protoJumpToFrame(fid);
          return;
        }
        if (tries++ < 25) setTimeout(attempt, 200);
        else if (typeof toast === 'function') toast('Could not open ' + name + ' in Play.', 'amber');
      })();
    }
    function saveNote(name, status) {
      var ta = document.getElementById('fcRvNote'), note = ta ? ta.value : '';
      var it = ITEMS.filter(function (x) { return x.name === name; })[0]; if (it) { it.note = note; if (status) it.status = status; }
      return fetch('/api/scan/review', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ appId: APP, name: name, status: status || (it && it.status) || 'unreviewed', note: note }) })
        .then(function (r) { return r.json(); }).then(function (j) { if (!j.ok) throw new Error(j.error); })
        .catch(function (err) { if (typeof toast === 'function') toast('Could not save: ' + err.message, 'amber'); });
    }
    function renderWalk() {
      var p = document.getElementById('fcRvPanel'); if (!p) return;
      var list = screens(); if (!list.length) { WALK = -1; render(); return; }
      if (WALK >= list.length) WALK = list.length - 1;
      var it = list[WALK];
      var done = list.filter(function (x) { return x.status === 'approved' || x.status === 'flagged'; }).length;
      var known = String(it.scanNotes || '').split(/(?<=[.;])\s+/).filter(function (t) { return t.trim().length > 3; });
      p.innerHTML = '<div class="hd"><h3>Walk through the app</h3><div class="prog">Screen ' + (WALK + 1) + ' of ' + list.length + ' · ' + done + ' checked</div>' +
        '<div class="bar"><i style="width:' + Math.round(done / list.length * 100) + '%"></i></div></div>' +
        '<div class="list">' +
          '<div class="it"><div class="nm">' + esc4(it.name) + '<span class="st ' + it.status + '">' + ({ unreviewed: 'Unchecked', approved: 'Complete', flagged: 'Needs work', removed: 'Removed' }[it.status]) + '</span></div>' +
          '<div class="meta">' + esc4(it.source || '') + ' · ' + esc4(it.confidence || '') + ' confidence</div></div>' +
          (known.length ? '<div class="it"><div class="meta" style="color:#fcd34d;font-weight:600;margin-bottom:4px;">The scan says it left out or guessed:</div>' +
            known.map(function (k) { return '<div class="meta" style="color:#cbd5e1;margin-top:3px;">• ' + esc4(k) + '</div>'; }).join('') + '</div>' : '') +
          '<div class="it"><div class="meta" style="color:#e2e8f0;font-weight:600;margin-bottom:6px;">What is missing or wrong on this screen?</div>' +
            '<textarea id="fcRvNote" rows="6" style="width:100%;box-sizing:border-box;border-radius:8px;border:1px solid rgba(255,255,255,.12);background:#06080d;color:#f1f5f9;padding:8px;font:500 12px Inter,sans-serif;resize:vertical;" placeholder="e.g. Search bar missing in the header. Channel rows need the progress bar. Actions menu items not drawn.">' + esc4(it.note || '') + '</textarea>' +
            '<div class="meta" style="margin-top:4px;">Click through the screen in Play to check it. Notes save when you move on.</div></div>' +
          '<div class="it" id="fcRvDrop" style="border-style:dashed;"><div class="meta" style="color:#e2e8f0;font-weight:600;margin-bottom:6px;">Screenshots of the real app</div>' +
            '<div id="fcRvThumbs" style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px;">' +
              (it.images || []).map(function (f) { var u = '/api/scan/review-image?appId=' + encodeURIComponent(APP) + '&file=' + encodeURIComponent(f);
                return '<a href="' + u + '" target="_blank" title="Open full size"><img src="' + u + '" style="width:84px;height:56px;object-fit:cover;border-radius:6px;border:1px solid rgba(255,255,255,.15);"></a>'; }).join('') +
            '</div>' +
            '<div style="display:flex;gap:6px;flex-wrap:wrap;">' +
            '<label style="display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 10px;border-radius:7px;border:1px solid rgba(129,140,248,.45);background:rgba(99,102,241,.14);color:#c7d2fe;cursor:pointer;font-size:11px;font-weight:600;">＋ Add images<input type="file" id="fcRvFile" accept="image/png,image/jpeg,image/webp,image/gif" multiple style="display:none"></label>' +
            '<button type="button" id="fcRvShot" title="Capture the screen shown in Play: drag a box, or click once for the whole screen" style="display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 10px;border-radius:7px;border:1px solid rgba(34,211,238,.5);background:rgba(34,211,238,.12);color:#a5f3fc;cursor:pointer;font-size:11px;font-weight:600;">📸 Screenshot</button></div>' +
            '<div class="meta" style="margin-top:6px;">Or drop images here, or paste a screenshot (Ctrl+V).</div></div>' +
        '</div>' +
        '<div class="ft" style="flex-wrap:wrap;gap:6px;">' +
          '<button id="fcWkPrev"' + (WALK === 0 ? ' disabled' : '') + '>‹ Back</button>' +
          '<span style="display:flex;gap:6px;"><button id="fcWkWork" style="border-color:rgba(245,158,11,.5);color:#fcd34d;">⚑ Needs work</button>' +
          '<button id="fcWkOk" style="border-color:rgba(52,211,153,.5);color:#6ee7b7;">✓ Complete</button></span>' +
          '<button id="fcWkNext">' + (WALK === list.length - 1 ? 'Finish' : 'Next ›') + '</button>' +
          '<button id="fcWkExit" style="width:100%;">Back to the list</button></div>';
      showScreen(it.name);
      function go(delta, status) {
        saveNote(it.name, status).then(function () {
          if (delta > 0 && WALK === list.length - 1) { WALK = -1; FILTER = 'all'; render(); if (typeof toast === 'function') toast('Walkthrough finished. Screens marked Needs work keep your notes.', 'success'); return; }
          WALK = Math.max(0, Math.min(list.length - 1, WALK + delta)); renderWalk();
        });
      }
      document.getElementById('fcWkPrev').onclick = function () { go(-1); };
      document.getElementById('fcWkNext').onclick = function () { go(1); };
      document.getElementById('fcWkOk').onclick = function () { go(1, 'approved'); };
      document.getElementById('fcWkWork').onclick = function () { go(1, 'flagged'); };
      document.getElementById('fcWkExit').onclick = function () { saveNote(it.name).then(function () { WALK = -1; render(); }); };
      function upload(files) {
        [].slice.call(files || []).filter(function (f) { return /^image\//.test(f.type); }).forEach(function (f) {
          if (f.size > 8 * 1024 * 1024) { if (typeof toast === 'function') toast(f.name + ' is over 8 MB.', 'amber'); return; }
          var rd = new FileReader();
          rd.onload = function () {
            fetch('/api/scan/review-image', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, name: it.name, dataUrl: rd.result }) })
              .then(function (r) { return r.json(); }).then(function (j) {
                if (!j.ok) throw new Error(j.error);
                it.images = j.images;
                var ta = document.getElementById('fcRvNote'); var keep = ta ? ta.value : null;
                renderWalk(); if (keep != null) { var t2 = document.getElementById('fcRvNote'); if (t2) t2.value = keep; }
                if (typeof toast === 'function') toast('Image attached to ' + it.name, 'success');
              }).catch(function (err) { if (typeof toast === 'function') toast('Upload failed: ' + err.message, 'amber'); });
          };
          rd.readAsDataURL(f);
        });
      }
      document.getElementById('fcRvFile').onchange = function () { upload(this.files); this.value = ''; };
      document.getElementById('fcRvShot').onclick = function () { startShot(upload); };
      var dz = document.getElementById('fcRvPanel');
      dz.ondragover = function (e) { e.preventDefault(); document.getElementById('fcRvDrop').style.borderColor = '#818cf8'; };
      dz.ondragleave = function () { var d0 = document.getElementById('fcRvDrop'); if (d0) d0.style.borderColor = ''; };
      dz.ondrop = function (e) { e.preventDefault(); upload(e.dataTransfer && e.dataTransfer.files); };
      window.__fcRvUpload = upload;   // a screenshot pasted anywhere while walking goes to this screen
      if (!window.__fcRvPasteHooked) {
        window.__fcRvPasteHooked = true;
        document.addEventListener('paste', function (e) {
          if (WALK < 0 || !document.getElementById('fcRvPanel') || typeof window.__fcRvUpload !== 'function') return;
          var fl = (e.clipboardData && e.clipboardData.files) || [];
          if (fl.length) { e.preventDefault(); window.__fcRvUpload(fl); }
        }, true);
      }
    }
    function openPanel() {
      css(); closePanel();
      var p = document.createElement('div'); p.id = 'fcRvPanel'; document.body.appendChild(p);
      document.body.classList.add('fc-rv-open');               // Play makes room for the panel instead of hiding under it
      setTimeout(function () { try { window.dispatchEvent(new Event('resize')); } catch (_) { } }, 50);
      p.innerHTML = '<div class="hd"><h3>Review the scan</h3><div class="prog">Loading…</div></div>';
      load().then(render);
    }
    function mount() {
      var ov = document.getElementById('protoPlayOverlay'); if (!ov) return;
      var top = ov.querySelector('.pp-topbar .pp-right') || ov.querySelector('.pp-topbar'); if (!top) return;
      var ex = document.getElementById('fcRvBtn');
      if (ex) { if (ex.parentNode !== top) top.insertBefore(ex, top.firstChild); return; }
      css();
      var b = document.createElement('button'); b.id = 'fcRvBtn'; b.type = 'button'; b.textContent = '✓ Review';
      b.title = 'Review every scanned screen and component: approve, flag or remove';
      b.onclick = function (e) { e.stopPropagation(); openPanel(); };
      top.insertBefore(b, top.firstChild);
    }
    var RV_WALKTHROUGH = false;                                // walkthrough retired: review by prompting AI in Interact/Edit Live
    if (RV_WALKTHROUGH) setInterval(mount, 1000);
  })();
  // ---- Device picker for scanned apps: only authorized devices; each layout is generated once and saved ----
  (function () {
    var APPID = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || '';
    var info = null, busy = false;
    function esc5(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    function load() {
      return fetch('/api/scan/devices?appId=' + encodeURIComponent(APPID), { cache: 'no-store' }).then(function (r) { return r.json(); })
        .then(function (j) { info = j && j.ok ? j : null; return info; }).catch(function () { info = null; return null; });
    }
    function closeModal() { var b = document.getElementById('viewportModalBackdrop'); if (b) b.classList.remove('open'); }
    function render(grid) {
      if (!info) return;
      var tag = { ready: ['Saved', '#6ee7b7'], queued: ['Queued', '#fcd34d'], 'not-generated': ['Not generated', '#94a3b8'] };
      grid.setAttribute('data-fc-devices', '1');
      grid.innerHTML = '<div style="grid-column:1/-1;color:#94a3b8;font:500 11.5px Inter,sans-serif;line-height:1.5;margin-bottom:6px;">This app was scanned at its own size. Only these devices are authorized. Each device\'s layout is generated once with AI (uses tokens) and saved in the wireframe; after that, switching is free.</div>' +
        info.devices.map(function (d) {
          var t = tag[d.status] || tag['not-generated'];
          var maxSide = 26, iw = d.w >= d.h ? maxSide : Math.max(11, Math.round(d.w / d.h * maxSide)), ih = d.h > d.w ? maxSide : Math.max(11, Math.round(d.h / d.w * maxSide));
          return '<button type="button" class="vp-card" data-fc-dev="' + esc5(d.id) + '"><span class="vp-frame-ico" style="width:' + iw + 'px;height:' + ih + 'px;"></span>' +
            '<span class="vp-card-info"><span class="vp-card-name">' + esc5(d.label) + '</span><span class="vp-card-dims">' + d.w + '×' + d.h + ' · <b style="color:' + t[1] + '">' + t[0] + '</b></span></span></button>';
        }).join('');
      // scanned apps: no orientation flips, aspect ratios or custom sizes — those would resize (crop) the fixed layouts
      var hideSec = function (el) { var sec = el && el.parentNode; if (sec) sec.style.display = 'none'; };
      hideSec(document.getElementById('vpRatiosRow'));
      hideSec(document.getElementById('vpCustomW') && document.getElementById('vpCustomW').closest('.vp-custom-row'));
      var ob = document.querySelector('#viewportModalBackdrop .vp-orient-bar'); if (ob) ob.style.display = 'none';
      var tt = grid.parentNode && grid.parentNode.querySelector('.vp-sec-title'); if (tt) tt.textContent = 'Authorized devices';
    }
    document.addEventListener('click', function (e) {
      var b = e.target && e.target.closest && e.target.closest('#vpDevicesGrid [data-fc-dev]'); if (!b || !info || busy) return;
      e.preventDefault(); e.stopPropagation();
      var d = info.devices.filter(function (x) { return x.id === b.getAttribute('data-fc-dev'); })[0]; if (!d) return;
      if (d.status === 'ready') { closeModal(); if (typeof selectPage === 'function') selectPage(d.pageId); toast('Showing the ' + d.label + ' layout', 'success'); return; }
      if (d.status === 'queued') { toast(d.label + ' is queued. Ask the AI to generate queued device layouts.', 'info'); return; }
      if (!confirm('Generate the ' + d.label + ' layout (' + d.w + '×' + d.h + ')?\n\nThis is an AI layout pass over the app\'s code and uses tokens (the first full scan of a large app used about 15% of a weekly allowance). It is done once and saved in the wireframe.')) return;
      busy = true;
      fetch('/api/scan/device-request', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APPID, deviceId: d.id }) })
        .then(function (r) { return r.json(); }).then(function (j) { if (!j.ok) throw new Error(j.error); toast(j.note, 'success'); return load(); })
        .then(function () { var g = document.getElementById('vpDevicesGrid'); if (g) render(g); })
        .catch(function (err) { toast('Could not queue: ' + err.message, 'amber'); })
        .then(function () { busy = false; });
    }, true);
    // whenever the Studio renders its device grid, swap in the authorized devices (scanned apps only)
    var mo = new MutationObserver(function () {
      var g = document.getElementById('vpDevicesGrid'); if (!g || !g.children.length || g.querySelector('[data-fc-dev]')) return;
      if (info) render(g); else load().then(function () { var g2 = document.getElementById('vpDevicesGrid'); if (g2 && info) render(g2); });
    });
    (function watch() { var g = document.getElementById('vpDevicesGrid'); if (!g) return setTimeout(watch, 800); mo.observe(g, { childList: true }); })();
    if (APPID && APPID !== (window.FC_SELF_APP || '')) load();
  })();
  window.fcOpenImportDialog = openImportDialog;
  // Opened from the hub's Tools → Code → Wireframe link (#code-to-wireframe): start at Import application
  (function () {
    function fromHash() {
      if (!/^#(code-to-wireframe|plugin=code-to-wireframe)$/i.test(location.hash || '')) return;
      try { history.replaceState(null, '', location.pathname + location.search); } catch (_) { }
      setTimeout(openImportDialog, 400);
    }
    fromHash();
    window.addEventListener('hashchange', fromHash);
  })();

  installFileMenu();
  setInterval(installFileMenu, 1500);
  window.fcOpenNewAppPicker = openPicker;
})();

/* ---- Scan progress pill in the header: visible while a scan of this app runs, even with the dialog hidden ---- */
(function () {
  var APPID = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) || '';
  if (!APPID) return;
  var pill = null, busyMs = 4000;
  function ensure() {
    if (pill && document.body.contains(pill)) return pill;
    pill = document.createElement('button'); pill.id = 'fcScanPill'; pill.type = 'button';
    pill.title = 'Scan in progress — click to open it';
    pill.style.cssText = 'display:none;align-items:center;gap:8px;height:30px;padding:0 12px;margin:0 6px;border-radius:999px;border:1px solid rgba(99,102,241,.5);background:#141826;color:#c7d2fe;font:600 11.5px Inter,sans-serif;cursor:pointer;white-space:nowrap';
    pill.innerHTML = '<span class="t">Scanning</span><span style="width:90px;height:6px;border-radius:99px;background:#1e2330;overflow:hidden;display:inline-block"><span class="b" style="display:block;height:100%;width:0;background:linear-gradient(90deg,#6366f1,#2dd4bf);transition:width .5s"></span></span><span class="p" style="font-family:monospace">0%</span>';
    pill.onclick = function () { if (typeof window.fcOpenScanReview === 'function') window.fcOpenScanReview(APPID); };
    var host = document.querySelector('body > header .hdr-right') || document.querySelector('body > header') || document.body;
    host.insertBefore(pill, host.firstChild);
    return pill;
  }
  function tick() {
    fetch('/api/scan/status?appId=' + encodeURIComponent(APPID), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (j) {
      var el = ensure();
      var running = j && j.ok && j.status === 'scanning';
      el.style.display = running && !document.getElementById('fcScanDlg') ? 'inline-flex' : 'none';
      if (running) {
        var p = window.fcScanProgress ? window.fcScanProgress(j) : { pct: 0 };
        el.querySelector('.b').style.width = p.pct + '%';
        el.querySelector('.p').textContent = p.pct + '%';
        el.querySelector('.t').textContent = (j.deep ? 'Deep scan' : 'Scanning') + (p.label ? ' · ' + p.label : '') + (p.eta ? ' · ' + p.eta : '');
      }
      busyMs = running ? 3000 : 15000;
    }).catch(function () { busyMs = 15000; }).then(function () { setTimeout(tick, busyMs); });
  }
  setTimeout(tick, 2500);
})();
