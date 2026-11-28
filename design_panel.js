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

  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : 'expo-ui';
  if (APP === 'hextech-shield-tv') APP = 'hextech-shield-tv-dev';
  var PORT = Number(location.port) || 8445;
  var BASE = location.protocol === 'http:' ? 'http://152.53.242.150:8082' : 'https://aminra.xyz:8445';
  var READONLY = APP === 'figcraft_android'; // Craftlas never edits its own layouts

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
    if (target.closest('#leftSidebar, #rightSidebar, header, .fp-header, #protoPlayOverlay, #fcWbTools, #fcWbHelp, #fcWbGen, #fcWbInsp, #fcWbSelect, .quick-sel-pill, .restore-dock-btn, .zen-restore-btn, .stage-left-drawer-fab, .stage-right-drawer-fab, [data-no-close-drawer]')) return;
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

/* "Workbench" button beside the canvas status HUD (top right): opens the Workbench, same as the Workbench tab. */
(function () {
  if (window.__fcWbHudButtonV1) return;
  window.__fcWbHudButtonV1 = true;
  var btn = null;
  function ensure() {
    var hud = document.getElementById('hudMode');
    if (!hud || !hud.parentElement) return;
    if (btn && btn.isConnected) return;
    btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'fcWbHudBtn';
    btn.textContent = 'Workbench';
    btn.title = 'Open the Workbench';
    btn.style.cssText = 'position:relative;z-index:60;pointer-events:auto;margin-left:8px;height:24px;padding:0 10px;border-radius:7px;border:1px solid rgba(129,140,248,0.45);background:rgba(99,102,241,0.16);color:#c7d2fe;font:600 11px Inter,system-ui,sans-serif;cursor:pointer;white-space:nowrap;';
    btn.onclick = function (e) {
      e.preventDefault(); e.stopPropagation();
      var tab = document.querySelector('#leftTabBar .tb[data-t="unsynced"]');
      if (typeof toggleDrawer === 'function' && document.getElementById('leftSidebar') && document.getElementById('leftSidebar').classList.contains('collapsed')) toggleDrawer('left', true);
      if (tab) tab.click();
    };
    hud.parentElement.appendChild(btn);
    hud.parentElement.style.pointerEvents = 'auto';
  }
  setInterval(function () {
    ensure();
    if (btn) btn.style.display = window.__fcWbActive ? 'none' : '';
  }, 600);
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
      t.style.cssText = 'position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:100000;background:#181b26;border:1px solid rgba(255,255,255,0.12);color:#f1f5f9;padding:8px 16px;border-radius:999px;font:500 12px Inter,system-ui,sans-serif;box-shadow:0 12px 30px rgba(0,0,0,.5);opacity:0;transition:opacity .2s';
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

  /* ---------- File menu (hamburger) ---------- */
  var ITEMS = [
    { label: 'New', run: function () { openPicker(); } },
    { label: 'Import application', run: function () { toast('Import application is not built yet'); } },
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

  installFileMenu();
  setInterval(installFileMenu, 1500);
  window.fcOpenNewAppPicker = openPicker;
})();
