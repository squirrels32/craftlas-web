/* Workbench Inspector: the right-hand Design / Prototype panel shown while the Workbench is active (FigCraft style).
   Reads a layer with /api/proto/node-props and writes through the Workbench-only wb_tool op, so it can never touch layers outside the Workbench. */
(function () {
  'use strict';
  if (window.__fcWbInspector) return;
  window.__fcWbInspector = true;
  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : 'expo-ui';
  var PORT = Number(location.port) || 8445;
  var BASE = location.protocol + '//' + location.hostname + ':' + (location.protocol === 'http:' ? (window.FC_PROXY_HTTP_PORT || 8082) : (window.FC_PROXY_HTTPS_PORT || 8445));
  var st = { id: 0, node: null, tab: 'design', hidden: false, lock: false, busy: false, key: '', sec: {} };

  function esc(v) { return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  function num(v, d) { var n = parseFloat(v); return isFinite(n) ? n : (d == null ? 0 : d); }
  function r2(v) { return Math.round(num(v) * 100) / 100; }
  function toast(m, k) { try { if (typeof showStudioToast === 'function') showStudioToast(m, k || 'info'); } catch (_) { } }
  function active() { return Boolean(window.__fcWbActive); }
  function sectionId() { return (window.__fcWbSectionId || 0); }
  function sel() { var n = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null; return (n && Number(n.id) !== Number(sectionId())) ? n : null; }

  var css = document.createElement('style');
  css.textContent =
    '#fcWbInsp{position:fixed;z-index:9100;top:58px;right:10px;bottom:10px;width:300px;display:none;flex-direction:column;background:#2c2c2c;border:1px solid #3d3d3d;border-radius:12px;box-shadow:0 14px 44px rgba(0,0,0,.6);color:#e6e6e6;font:12px Inter,system-ui,sans-serif;overflow:hidden;}' +
    '#fcWbInsp.open{display:flex;}body.fc-wb-active #fcDesignPanel{display:none !important;}' +
    '#fcWbInsp .tabs{display:flex;align-items:center;gap:4px;padding:10px 12px;border-bottom:1px solid #3d3d3d;flex-shrink:0;}' +
    '#fcWbInsp .tabs button{background:transparent;border:0;color:#a8a8a8;font:600 12px Inter,sans-serif;padding:6px 10px;border-radius:7px;cursor:pointer;}#fcWbInsp .tabs button.on{background:#3d3d3d;color:#fff;}' +
    '#fcWbInsp .tabs .sp{flex:1;}#fcWbInsp .tabs .x{color:#8a8a8a;}' +
    '#fcWbInsp .body{flex:1;overflow-y:auto;overscroll-behavior:contain;}' +
    '#fcWbInsp .hd{display:flex;align-items:center;gap:8px;padding:11px 14px;border-bottom:1px solid #3d3d3d;}' +
    '#fcWbInsp .hd input{flex:1;min-width:0;background:transparent;border:1px solid transparent;border-radius:6px;color:#fff;font:700 13px Inter,sans-serif;padding:3px 5px;}#fcWbInsp .hd input:hover,#fcWbInsp .hd input:focus{border-color:#4a4a4a;background:#232323;outline:none;}' +
    '#fcWbInsp .hd .ty{color:#8a8a8a;font-size:10px;}' +
    '#fcWbInsp section{padding:10px 14px 12px;border-bottom:1px solid #3d3d3d;}#fcWbInsp section h5{margin:0 0 8px;font:700 12px Inter,sans-serif;color:#f2f2f2;display:flex;align-items:center;justify-content:space-between;}' +
    '#fcWbInsp section h5 .add{color:#b5b5b5;cursor:pointer;font-size:16px;line-height:1;padding:0 4px;background:none;border:0;}#fcWbInsp section h5 .add:hover{color:#fff;}' +
    '#fcWbInsp .lbl{color:#a0a0a0;font-size:11px;margin:6px 0 4px;}' +
    '#fcWbInsp .row{display:grid;grid-template-columns:1fr 1fr;gap:6px;}#fcWbInsp .row3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;}' +
    '#fcWbInsp .f{display:flex;align-items:center;gap:6px;background:#383838;border:1px solid transparent;border-radius:6px;padding:0 8px;height:28px;min-width:0;}#fcWbInsp .f:focus-within{border-color:#10d98f;}' +
    '#fcWbInsp .f>span{color:#9a9a9a;font-size:11px;font-weight:600;flex-shrink:0;}' +
    '#fcWbInsp input[type=text],#fcWbInsp input[type=number],#fcWbInsp select{background:transparent;border:0;color:#f0f0f0;font:12px "JetBrains Mono",ui-monospace,monospace;width:100%;min-width:0;outline:none;padding:0;}#fcWbInsp select option{background:#2c2c2c;}' +
    '#fcWbInsp .icons{display:flex;background:#383838;border-radius:6px;height:28px;overflow:hidden;}#fcWbInsp .icons button,#fcWbInsp .ib{flex:1;background:transparent;border:0;color:#c8c8c8;cursor:pointer;font-size:13px;}#fcWbInsp .icons button:hover,#fcWbInsp .ib:hover{background:#474747;color:#fff;}' +
    '#fcWbInsp .ib{background:#383838;border-radius:6px;height:28px;}#fcWbInsp .ib.on{background:#10d98f;color:#05281c;}' +
    '#fcWbInsp .item{display:flex;align-items:center;gap:6px;margin-bottom:6px;}#fcWbInsp .item .f{flex:1;}#fcWbInsp .sw{width:24px;height:24px;border-radius:5px;border:1px solid #555;padding:0;background:none;cursor:pointer;flex-shrink:0;}' +
    '#fcWbInsp .del{background:none;border:0;color:#9a9a9a;cursor:pointer;font-size:15px;padding:0 4px;}#fcWbInsp .del:hover{color:#ff6b6b;}' +
    '#fcWbInsp .mut{color:#8a8a8a;font-size:11.5px;line-height:1.5;}' +
    '#fcWbInsp .btn{height:30px;padding:0 12px;border-radius:7px;border:1px solid #4a4a4a;background:#383838;color:#f0f0f0;cursor:pointer;font:600 12px Inter,sans-serif;width:100%;margin-top:6px;}#fcWbInsp .btn:hover{background:#474747;}' +
    '#fcWbInsp .lnk{display:flex;gap:8px;align-items:center;padding:7px 9px;border-radius:8px;background:#383838;margin-bottom:6px;font-size:11.5px;}#fcWbInsp .lnk b{color:#10d98f;}' +
    '#fcWbInsp .seg{display:flex;background:#383838;border-radius:6px;overflow:hidden;}#fcWbInsp .seg button{flex:1;height:26px;background:transparent;border:0;color:#b0b0b0;cursor:pointer;font-size:11px;}#fcWbInsp .seg button.on{background:#10d98f;color:#05281c;font-weight:700;}';
  document.head.appendChild(css);

  var panel = document.createElement('aside'); panel.id = 'fcWbInsp';
  panel.innerHTML = '<div class="tabs"><button data-tab="design" class="on">Design</button><button data-tab="proto">Prototype</button><span class="sp"></span><button class="x" data-close="1" title="Hide this panel (Props brings it back)">✕</button></div><div class="body" id="wbiBody"></div>';
  document.body.appendChild(panel);
  ['mousedown', 'mouseup', 'click', 'dblclick', 'pointerdown', 'pointerup', 'wheel', 'keydown', 'keyup', 'contextmenu', 'copy', 'paste'].forEach(function (ev) { panel.addEventListener(ev, function (e) { e.stopPropagation(); }, false); });
  var body = panel.querySelector('#wbiBody');

  // ---- data ----
  function loadAssetsForLink() {
    if (st.assetsBusy || (st.assets && Date.now() - (st.assetsAt || 0) < 6000)) return;
    st.assetsBusy = true;
    fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, studioPort: PORT, op: 'wb_tool', action: 'assets' }) })
      .then(function (r) { return r.json(); }).then(function (d) { var sig0 = st.assets ? JSON.stringify([((st.assets.variables || {}).variables || []).length, (st.assets.styles || []).length]) : ''; st.assets = d; st.assetsAt = Date.now(); var sig1 = JSON.stringify([((d.variables || {}).variables || []).length, (d.styles || []).length]); if (sig0 !== sig1 && st.node && st.tab === 'design' && !panel.contains(document.activeElement)) render(); }).catch(function () { }).then(function () { st.assetsBusy = false; });
  }
  async function load(id, quiet) {
    loadAssetsForLink();
    try {
      var r = await fetch(BASE + '/api/proto/node-props?appId=' + encodeURIComponent(APP) + '&studioPort=' + PORT + '&id=' + encodeURIComponent(id) + '&_=' + Date.now(), { cache: 'no-store' });
      var d = await r.json(); if (id !== st.id) return;
      if (!d || !d.ok || !d.node) return;
      st.node = d.node;
      var ae = document.activeElement; if (quiet && ae && panel.contains(ae) && /^(INPUT|SELECT)$/.test(ae.tagName)) return;
      render();
    } catch (_) { }
  }
  async function wb(payload, label) {
    if (st.busy) return; st.busy = true;
    try {
      var res = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ appId: APP, studioPort: PORT, op: 'wb_tool' }, payload)) });
      var d = await res.json().catch(function () { return {}; });
      if (!res.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + res.status));
      if (d.note) toast(d.note, 'info');
      try { if (typeof pollState === 'function') pollState(true); } catch (_) { }
      try { if (typeof window.__fcRenderWorkbenchNow === 'function') window.__fcRenderWorkbenchNow(); } catch (_) { }
    } catch (err) {
      var m = String((err && err.message) || err); var mm = m.match(/"message"\s*:\s*"([^"]+)"/) || m.match(/parameters[^:]*:\s*(.+)$/i); toast('✕ ' + (mm ? mm[1] : m).slice(0, 150), 'error');
    } finally { st.busy = false; if (st.id) load(st.id, false); }
  }
  function setP(props) { wb({ action: 'set', nodeId: st.id, props: props }); }
  function cmd(command, params) { wb({ action: 'command', nodeId: st.id, command: command, params: params || {} }); }

  // ---- render ----
  function field(label, id, val, o) { o = o || {}; return '<label class="f"><span>' + label + '</span><input id="' + id + '" type="' + (o.type || 'number') + '" value="' + esc(val) + '"' + (o.step ? ' step="' + o.step + '"' : '') + (o.min != null ? ' min="' + o.min + '"' : '') + '></label>'; }
  function select(label, id, val, opts) { return '<label class="f"><span>' + label + '</span><select id="' + id + '">' + opts.map(function (o) { var v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o; return '<option value="' + v + '"' + (String(v) === String(val) ? ' selected' : '') + '>' + t + '</option>'; }).join('') + '</select></label>'; }
  function hex6(c) { c = String(c || ''); return /^#[0-9a-fA-F]{6}/.test(c) ? c.slice(0, 7) : '#000000'; }
  function solid(f) { return f && f.type === 'solid' ? (f.color || '#000000') : null; }
  function offXY(o) { if (Array.isArray(o)) return [num(o[0]), num(o[1])]; if (o && typeof o === 'object') return [num(o.x), num(o.y)]; return [0, 0]; }
  function render() {
    var n = st.node; if (!n) return;
    if (st.tab === 'proto') { body.innerHTML = protoHtml(n); bindProto(); return; }
    var lay = n.layout || {}, mode = lay.mode && lay.mode !== 'none' ? lay.mode : '', isText = n.type === 'TEXT', isCont = /^(FRAME|COMPONENT|INSTANCE|SECTION)$/.test(n.type || ''), pad = Array.isArray(lay.padding) ? lay.padding : [0, 0, 0, 0];
    var ab = n.absoluteBounds || {}, cn = n.constraints || {};
    var h = '<div class="hd"><input id="wbiName" type="text" value="' + esc(n.name || '') + '" spellcheck="false"><span class="ty">' + esc(n.type || '') + '</span><button class="ib" style="flex:0 0 auto;width:28px" data-insai="1" title="AI: tell the AI what to do with this layer">\u2728</button><button class="ib" style="flex:0 0 auto;width:28px" data-comp="create" title="Create component (Ctrl+Alt+K)">\u25c7</button><button class="ib" style="flex:0 0 auto;width:28px" data-comp="variant" title="Add variant">\uff0b</button></div>';
    h += '<section><h5>Position</h5><div class="lbl">Alignment</div><div class="row"><div class="icons">' + [['left', '⇤'], ['hcenter', '↔'], ['right', '⇥']].map(function (a) { return '<button data-al="' + a[0] + '" title="Align ' + a[0] + '">' + a[1] + '</button>'; }).join('') + '</div><div class="icons">' + [['top', '⤒'], ['vcenter', '↕'], ['bottom', '⤓']].map(function (a) { return '<button data-al="' + a[0] + '" title="Align ' + a[0] + '">' + a[1] + '</button>'; }).join('') + '</div></div>' +
      '<div class="lbl">Position</div><div class="row">' + field('X', 'wbiX', r2(n.x != null ? n.x : ab.x)) + field('Y', 'wbiY', r2(n.y != null ? n.y : ab.y)) + '</div>' +
      '<div class="lbl">Rotation</div><div class="row">' + field('∠', 'wbiRot', r2(n.rotation || 0) + '°', { type: 'text' }) + '<div class="icons"><button data-rot90="1" title="Rotate 90°">↻</button><button data-flip="H" title="Flip horizontal">⇆</button><button data-flip="V" title="Flip vertical">⇅</button></div></div>' +
      '<div class="lbl">Constraints</div><div class="row">' + select('', 'wbiCH', cn.horizontal || 'left', [['left', 'Left'], ['right', 'Right'], ['leftRight', 'Left & Right'], ['center', 'Center'], ['scale', 'Scale']]) + select('', 'wbiCV', cn.vertical || 'top', [['top', 'Top'], ['bottom', 'Bottom'], ['topBottom', 'Top & Bottom'], ['center', 'Center'], ['scale', 'Scale']]) + '</div></section>';
    h += '<section><h5>Layout</h5><div class="lbl">Dimensions</div><div class="row" style="grid-template-columns:1fr 1fr 32px">' + field('W', 'wbiW', r2(n.width != null ? n.width : ab.width), { min: 0 }) + field('H', 'wbiH', r2(n.height != null ? n.height : ab.height), { min: 0 }) + '<button class="ib' + (st.lock ? ' on' : '') + '" data-lock="1" title="Keep proportions">⛓</button></div>' +
      '<div class="row" style="margin-top:6px">' + select('↔', 'wbiSH', sizeShown(n, 'h'), ['fixed', 'hug', 'fill']) + select('↕', 'wbiSV', sizeShown(n, 'v'), ['fixed', 'hug', 'fill']) + '</div>';
    if (isCont) {
      h += '<div class="lbl">Auto layout</div><div class="seg" id="wbiDir">' + [['', 'None'], ['horizontal', '→ Row'], ['vertical', '↓ Column']].map(function (o) { return '<button data-dir="' + o[0] + '" class="' + (mode === o[0] ? 'on' : '') + '">' + o[1] + '</button>'; }).join('') + '</div>';
      if (mode) h += '<div class="row" style="margin-top:6px">' + field('Gap', 'wbiGap', r2(lay.gap || 0), { min: 0 }) + field('Pad', 'wbiPad', r2(pad[0] || 0), { min: 0 }) + '</div>';
      h += '<label class="mut" style="display:flex;gap:6px;align-items:center;margin-top:8px"><input type="checkbox" id="wbiClip"' + (n.clip ? ' checked' : '') + '> Clip content</label>';
    }
    h += '</section>';
    h += '<section><h5>Appearance</h5><div class="row">' + field('◐', 'wbiOp', Math.round((n.opacity == null ? 1 : n.opacity) * 100) + '%', { type: 'text' }) + field('◜', 'wbiRad', Array.isArray(n.cornerRadius) ? n.cornerRadius.join(', ') : (n.cornerRadius || 0), { type: 'text' }) + '</div>' +
      '<div class="row" style="margin-top:6px">' + select('Blend', 'wbiBl', n.blend || 'normal', ['normal', 'multiply', 'screen', 'overlay', 'darken', 'lighten', 'difference']) + '<label class="mut" style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="wbiVis"' + (n.visible === false ? '' : ' checked') + '> Visible</label></div></section>';
    if (isText) h += '<section><h5>Text</h5><label class="f" style="height:auto;padding:6px 8px"><textarea id="wbiChars" style="width:100%;height:54px;background:transparent;border:0;color:#f0f0f0;font:12px Inter,sans-serif;outline:none;resize:vertical">' + esc(n.characters || '') + '</textarea></label><div class="row3" style="margin-top:6px">' + field('Aa', 'wbiFF', n.fontFamily || '', { type: 'text' }) + field('px', 'wbiFS', r2(n.fontSize || 0), { min: 1 }) + select('', 'wbiTA', n.textAlign || 'left', ['left', 'center', 'right', 'justified']) + '</div></section>';
    var fills = n.fills || [];
    var vOpts = '', sOpts = '';
    if (st.assets) { ((st.assets.variables || {}).variables || []).filter(function (x) { return x.resolvedType === 'color'; }).forEach(function (x) { vOpts += '<option value="v:' + esc(x.id) + '">' + esc(x.name) + '</option>'; }); (st.assets.styles || []).filter(function (x) { return x.type === 'paint'; }).forEach(function (x) { sOpts += '<option value="s:' + esc(x.id) + '">' + esc(x.name) + '</option>'; }); }
    var linkSel = (vOpts || sOpts) ? '<select id="wbiLink" title="Link this fill to a colour variable or style" style="max-width:120px;background:#383838;border:0;border-radius:5px;color:#c8c8c8;font:600 10.5px Inter,sans-serif;height:22px;padding:0 4px"><option value="">Link\u2026</option>' + (vOpts ? '<optgroup label="Variables">' + vOpts + '</optgroup>' : '') + (sOpts ? '<optgroup label="Styles">' + sOpts + '</optgroup>' : '') + '<option value="detach">\u2715 Detach</option></select>' : '';
    h += '<section><h5>Fill<span style="display:inline-flex;gap:6px;align-items:center">' + linkSel + '<button class="add" data-addfill="1" title="Add fill">+</button></span></h5>' + (fills.length ? fills.map(function (f, i) { var c = solid(f); return c == null ? '<div class="item"><span class="mut">' + esc(f.type || 'paint') + '</span><button class="del" data-fdel="' + i + '">−</button></div>' : '<div class="item"><input type="color" class="sw" data-fcol="' + i + '" value="' + hex6(c) + '"><label class="f"><input type="text" data-fhex="' + i + '" value="' + esc(String(c).replace('#', '')) + '" spellcheck="false"></label><button class="del" data-fdel="' + i + '" title="Remove">−</button></div>'; }).join('') : '<div class="mut">No fill</div>') + '</section>';
    var sk = (n.strokes || [])[0], sc = solid(sk);
    h += '<section><h5>Stroke' + (sk ? '' : '<button class="add" data-addstroke="1" title="Add stroke">+</button>') + '</h5>' + (sk ? '<div class="item"><input type="color" class="sw" id="wbiSKc" value="' + hex6(sc) + '"><label class="f"><input type="text" id="wbiSKh" value="' + esc(String(sc || '').replace('#', '')) + '" spellcheck="false"></label><button class="del" id="wbiSKd" title="Remove">−</button></div><div class="row">' + select('', 'wbiSKa', n.strokeAlign || 'inside', ['inside', 'center', 'outside']) + field('≡', 'wbiSKw', r2(n.strokeWeight || 0), { min: 0, step: 0.5 }) + '</div>' : '<div class="mut">No stroke</div>') + '</section>';
    var fx = n.effects || [];
    h += '<section><h5>Effects<button class="add" data-addfx="1" title="Add drop shadow">+</button></h5>' + (fx.length ? fx.map(function (e, i) { var o = offXY(e.offset); return '<div class="item" style="flex-wrap:wrap"><span class="mut" style="flex:1">' + esc(e.type) + ' · blur ' + r2(e.radius || 0) + ' · ' + o[0] + ',' + o[1] + '</span><button class="del" data-edel="' + i + '" title="Remove">−</button></div>'; }).join('') : '<div class="mut">No effects</div>') + '</section>';
    var ex = n.exports || [];
    h += '<section><h5>Export<button class="add" data-addex="1" title="Add an export setting to this layer">+</button></h5>' + ex.map(function (e, i) { var sz = e.size && e.size.value != null ? (e.size.by === 'scale' ? e.size.value + 'x' : e.size.value + (e.size.by === 'width' ? 'w' : 'h')) : '1x'; var fm = String(e.format || 'png').toLowerCase(); return '<div class="item"><span class="mut" style="flex:1">' + sz + (e.suffix ? ' · ' + esc(e.suffix) : '') + ' · ' + esc(fm.toUpperCase()) + '</span><button class="del" style="color:#10d98f" data-exrun="' + i + '" data-xs="' + esc(sz) + '" data-xf="' + esc(fm) + '" title="Download this export">↓</button><button class="del" data-exdel="' + i + '" title="Remove">−</button></div>'; }).join('') +
      '<div class="row" style="margin-top:6px">' + select('', 'wbiXF', 'png', [['png', 'PNG'], ['jpg', 'JPG'], ['svg', 'SVG'], ['webp', 'WEBP'], ['pdf', 'PDF'], ['xml', 'Android XML']]) + select('', 'wbiXS', '2', [['1', '1x'], ['2', '2x'], ['3', '3x'], ['4', '4x']]) + '</div><button class="btn" data-export="1">Export ' + esc((n.name || 'layer').slice(0, 22)) + '</button></section>';
    h += '<section id="wbiCode"><h5>Code<button class="add" data-copycss="1" title="Copy CSS" style="font-size:11px;font-weight:600">Copy</button></h5><pre style="margin:0;padding:9px;border-radius:8px;background:#232323;color:#e6e6e6;font:11px/1.5 \'JetBrains Mono\',monospace;white-space:pre-wrap;user-select:text">' + esc(cssOf(n)) + '</pre></section>';
    body.innerHTML = h; bindDesign();
    var cb = body.querySelector('[data-copycss]'); if (cb) cb.addEventListener('click', function () { try { navigator.clipboard.writeText(cssOf(n)); toast('CSS copied', 'success'); } catch (_) { } });
  }
  function cssOf(n) {
    var ab = n.absoluteBounds || {}, fill = ''; try { var f0 = (n.fills || []).filter(function (f) { return f && f.type === 'solid'; })[0]; if (f0) fill = String(f0.color).toUpperCase(); } catch (_) { }
    var c = ['/* ' + (n.name || 'Layer') + ' */', 'width: ' + Math.round(n.width != null ? n.width : (ab.width || 0)) + 'px;', 'height: ' + Math.round(n.height != null ? n.height : (ab.height || 0)) + 'px;'];
    if (fill && n.type !== 'TEXT') c.push('background: ' + fill + ';'); if (fill && n.type === 'TEXT') c.push('color: ' + fill + ';');
    if (typeof n.cornerRadius === 'number' && n.cornerRadius) c.push('border-radius: ' + n.cornerRadius + 'px;');
    if (n.opacity != null && n.opacity < 1) c.push('opacity: ' + r2(n.opacity) + ';');
    if (n.fontSize) c.push('font-size: ' + n.fontSize + 'px;'); if (n.fontFamily) c.push('font-family: ' + n.fontFamily + ';');
    return c.join('\n');
  }
  window.fcWbInspectorShowCode = function () { st.hidden = false; sync(); if (st.tab !== 'design') { st.tab = 'design'; render(); } setTimeout(function () { var el = body.querySelector('#wbiCode'); if (el) el.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, 120); };
  function multiIds() { return ((window.__fcWbMulti && window.__fcWbMulti.ids) || []).slice(); }
  function multiHtml(ids) {
    var al = function (arr) { return '<div class="icons">' + arr.map(function (a) { return '<button data-mal="' + a[0] + '" title="' + a[2] + '">' + a[1] + '</button>'; }).join('') + '</div>'; };
    return '<div class="hd"><b style="flex:1;font-size:13px">' + ids.length + ' layers selected</b></div>' +
      '<section><h5>Align</h5><div class="row">' + al([['left', '\u21e4', 'Align left'], ['hcenter', '\u2194', 'Align horizontal centres'], ['right', '\u21e5', 'Align right']]) + al([['top', '\u2912', 'Align top'], ['vcenter', '\u2195', 'Align vertical centres'], ['bottom', '\u2913', 'Align bottom']]) + '</div>' +
      '<div class="lbl">Distribute</div><div class="row"><button class="btn" style="margin:0" data-dist="h"' + (ids.length < 3 ? ' disabled' : '') + ' title="Equal horizontal gaps (3+ layers)">\u2194 Horizontal</button><button class="btn" style="margin:0" data-dist="v"' + (ids.length < 3 ? ' disabled' : '') + ' title="Equal vertical gaps (3+ layers)">\u2195 Vertical</button></div>' +
      '<div class="lbl">Arrange</div><div class="row"><button class="btn" style="margin:0" data-mcmd="group">Group</button><button class="btn" style="margin:0" data-mcmd="tidy">Tidy up</button></div>' +
      '<div class="row" style="margin-top:6px"><button class="btn" style="margin:0" data-mcmd="dup">Duplicate</button><button class="btn" style="margin:0;color:#fca5a5" data-mcmd="del">Delete</button></div></section>' +
      '<section><div class="mut">Shift-click or drag a box to select more layers. Ctrl+G groups, Ctrl+D duplicates, Delete removes, arrows nudge (Shift = 10).</div></section>';
  }
  function bindMulti(ids) {
    Array.prototype.forEach.call(body.querySelectorAll('[data-mal]'), function (b) { b.addEventListener('click', function () { wb({ action: 'align', nodeIds: ids, mode: b.getAttribute('data-mal') }); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-dist]'), function (b) { b.addEventListener('click', function () { wb({ action: 'distribute', nodeIds: ids, axis: b.getAttribute('data-dist') }); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-mcmd]'), function (b) { b.addEventListener('click', function () {
      var c = b.getAttribute('data-mcmd');
      if (c === 'group') wb({ action: 'group', nodeIds: ids }); else if (c === 'dup') wb({ action: 'duplicate', nodeIds: ids });
      else if (c === 'del') { if (window.__fcWbMulti) window.__fcWbMulti.set([]); wb({ action: 'delete', nodeIds: ids }); }
      else if (c === 'tidy') wb({ action: 'command', nodeIds: ids, command: 'arrange.tidy', params: {} });
    }); });
  }
  // "Fill" outside an Auto Layout parent is stored as fixed size + pinned to both edges: show it as Fill so the dropdown matches what you did
  function sizeShown(n, axis) {
    var sz = n.sizing || {}, cn = n.constraints || {}, cur = (axis === 'h' ? sz.horizontal : sz.vertical) || 'fixed';
    if (cur === 'fixed' && ((axis === 'h' && cn.horizontal === 'leftRight') || (axis === 'v' && cn.vertical === 'topBottom'))) return 'fill';
    return cur;
  }
  function protoHtml(n) {
    var it = n.interactions || [];
    return '<div class="hd"><input id="wbiName" type="text" value="' + esc(n.name || '') + '" spellcheck="false"><span class="ty">' + esc(n.type || '') + '</span></div><section><h5>Interactions</h5>' +
      (it.length ? it.map(function (x, i) { var a = (x.actions || [])[0] || {}; var dn = a.dest ? destName(a.dest) : ''; return '<div class="lnk"><span><b>' + esc((x.trigger || {}).type || 'onClick') + '</b> → ' + esc(a.type || '') + (dn ? ' · ' + esc(dn) : '') + '</span><span style="flex:1"></span><button class="del" data-idel="' + i + '" title="Remove">−</button></div>'; }).join('') : '<div class="mut">No interactions on this layer.</div>') +
      '<div class="mut" style="margin-top:8px">Use the ↗ Prototype button on the bottom bar: click this layer, then the layer it should go to. Links can only point at layers inside the Workbench.</div></section>';
  }
  function destName(id) { try { var tree = latestPageTree || []; var n = (typeof findNodeById === 'function') ? findNodeById(tree, Number(id)) : null; return n ? String(n.name).replace(/^WB\s*·\s*/, '') : ('#' + id); } catch (_) { return '#' + id; } }
  function bindProto() {
    var nm = body.querySelector('#wbiName'); if (nm) nm.addEventListener('change', function () { if (this.value.trim()) setP({ name: this.value.trim() }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-idel]'), function (b) { b.addEventListener('click', function () { cmd('proto.interaction.remove', { id: st.id, index: Number(b.getAttribute('data-idel')) }); }); });
  }
  function on(id, fn) { var el = body.querySelector('#' + id); if (el) el.addEventListener('change', fn); }
  function bindDesign() {
    var n = st.node;
    on('wbiName', function () { if (this.value.trim()) setP({ name: this.value.trim() }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-al]'), function (b) { b.addEventListener('click', function () { wb({ action: 'align', nodeId: st.id, mode: b.getAttribute('data-al') }); }); });
    on('wbiX', function () { setP({ x: num(this.value) }); }); on('wbiY', function () { setP({ y: num(this.value) }); });
    on('wbiRot', function () { setP({ rotation: num(this.value) }); });
    var r9 = body.querySelector('[data-rot90]'); if (r9) r9.addEventListener('click', function () { setP({ rotation: (num(n.rotation) + 90) % 360 }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-flip]'), function (b) { b.addEventListener('click', function () { cmd(b.getAttribute('data-flip') === 'H' ? 'object.flipH' : 'object.flipV'); }); });
    on('wbiCH', function () { setP({ constraints: { horizontal: this.value, vertical: (body.querySelector('#wbiCV') || {}).value || 'top' } }); });
    on('wbiCV', function () { setP({ constraints: { horizontal: (body.querySelector('#wbiCH') || {}).value || 'left', vertical: this.value } }); });
    var aiB = body.querySelector('[data-insai]'); if (aiB) aiB.addEventListener('click', function () { var nm0 = body.querySelector('#wbiName'); if (window.fcWbAiFor) window.fcWbAiFor(st.id, nm0 ? nm0.value : '', aiB); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-comp]'), function (b) { b.addEventListener('click', function () { wb({ action: 'component', nodeId: st.id, mode: b.getAttribute('data-comp') }); }); });
    var lk = body.querySelector('[data-lock]'); if (lk) lk.addEventListener('click', function () { st.lock = !st.lock; lk.classList.toggle('on', st.lock); });
    on('wbiW', function () { var w = Math.max(0, num(this.value)), ow = num(n.width), oh = num(n.height); var p = { width: w }; if (st.lock && ow > 0) p.height = r2(oh * w / ow); setP(p); });
    on('wbiH', function () { var h = Math.max(0, num(this.value)), ow = num(n.width), oh = num(n.height); var p = { height: h }; if (st.lock && oh > 0) p.width = r2(ow * h / oh); setP(p); });
    on('wbiSH', function () { var p = { sizingH: this.value }; var cn = n.constraints || {}; if (this.value !== 'fill' && cn.horizontal === 'leftRight') p.constraints = { horizontal: 'left', vertical: cn.vertical || 'top' }; setP(p); });
    on('wbiSV', function () { var p = { sizingV: this.value }; var cn = n.constraints || {}; if (this.value !== 'fill' && cn.vertical === 'topBottom') p.constraints = { horizontal: cn.horizontal || 'left', vertical: 'top' }; setP(p); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-dir]'), function (b) { b.addEventListener('click', function () { var d = b.getAttribute('data-dir'); wb({ action: 'layout', nodeId: st.id, mode: d || 'remove' }); }); });
    on('wbiGap', function () { wb({ action: 'layout', nodeId: st.id, mode: '', gap: num(this.value) }); }); on('wbiPad', function () { wb({ action: 'layout', nodeId: st.id, mode: '', padding: num(this.value) }); });
    on('wbiClip', function () { setP({ clip: this.checked }); });
    on('wbiOp', function () { setP({ opacity: Math.min(100, Math.max(0, num(this.value, 100))) / 100 }); });
    on('wbiRad', function () { var parts = String(this.value).split(/[ ,]+/).filter(Boolean).map(num); setP({ cornerRadius: parts.length === 4 ? parts : (parts[0] || 0) }); });
    on('wbiLink', function () {
      var v = this.value; if (!v) return; this.value = '';
      var body2 = { action: 'gcommand', nodeIds: [st.id] };
      if (v === 'detach') Object.assign(body2, { command: 'style.detach', params: { which: 'fill' } });
      else if (v.indexOf('v:') === 0) Object.assign(body2, { command: 'variable.bind', params: { field: 'fill', variable: v.slice(2) } });
      else Object.assign(body2, { command: 'style.apply', params: { style: v.slice(2), target: 'fill' } });
      wb(body2);
    });
    on('wbiBl', function () { setP({ blend: this.value }); }); on('wbiVis', function () { setP({ visible: this.checked }); });
    on('wbiChars', function () { setP({ characters: this.value }); }); on('wbiFF', function () { setP({ fontFamily: this.value }); }); on('wbiFS', function () { setP({ fontSize: num(this.value, 14) }); }); on('wbiTA', function () { setP({ textAlign: this.value }); });
    var fills = (n.fills || []).slice();
    function setFills(arr) { setP({ fills: arr }); }
    Array.prototype.forEach.call(body.querySelectorAll('[data-fcol]'), function (el) { el.addEventListener('change', function () { var i = Number(el.getAttribute('data-fcol')); var a = fills.slice(); a[i] = Object.assign({}, a[i], { type: 'solid', color: el.value }); setFills(a); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-fhex]'), function (el) { el.addEventListener('change', function () { var i = Number(el.getAttribute('data-fhex')); var v = el.value.trim().replace(/^#?/, '#'); if (!/^#[0-9a-fA-F]{6,8}$/.test(v)) { toast('Use a hex colour, e.g. 1E1E1E', 'amber'); return; } var a = fills.slice(); a[i] = Object.assign({}, a[i], { type: 'solid', color: v }); setFills(a); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-fdel]'), function (el) { el.addEventListener('click', function () { var a = fills.slice(); a.splice(Number(el.getAttribute('data-fdel')), 1); setFills(a); }); });
    var af = body.querySelector('[data-addfill]'); if (af) af.addEventListener('click', function () { setFills(fills.concat([{ type: 'solid', color: '#D9D9D9' }])); });
    var as = body.querySelector('[data-addstroke]'); if (as) as.addEventListener('click', function () { setP({ stroke: '#000000', strokeWeight: 1 }); });
    on('wbiSKc', function () { setP({ stroke: this.value }); }); on('wbiSKh', function () { var v = this.value.trim().replace(/^#?/, '#'); if (/^#[0-9a-fA-F]{6}$/.test(v)) setP({ stroke: v }); });
    var sd = body.querySelector('#wbiSKd'); if (sd) sd.addEventListener('click', function () { setP({ stroke: 'none' }); });
    on('wbiSKa', function () { setP({ strokeAlign: this.value }); }); on('wbiSKw', function () { setP({ strokeWeight: Math.max(0, num(this.value)) }); });
    var fx = (n.effects || []).slice();
    var afx = body.querySelector('[data-addfx]'); if (afx) afx.addEventListener('click', function () { setP({ effects: fx.concat([{ type: 'dropShadow', color: '#00000040', offset: [0, 4], radius: 8, spread: 0 }]) }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-edel]'), function (el) { el.addEventListener('click', function () { var a = fx.slice(); a.splice(Number(el.getAttribute('data-edel')), 1); setP({ effects: a }); }); });
    var aex = body.querySelector('[data-addex]'); if (aex) aex.addEventListener('click', function () { cmd('export.add', { setting: { size: '2x', format: 'png' } }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-exdel]'), function (el) { el.addEventListener('click', function () { cmd('export.remove', { index: Number(el.getAttribute('data-exdel')) }); }); });
    var xb = body.querySelector('[data-export]'); if (xb) xb.addEventListener('click', function () { exportAny(n, (body.querySelector('#wbiXF') || {}).value || 'png', Number((body.querySelector('#wbiXS') || {}).value) || 2); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-exrun]'), function (b) { b.addEventListener('click', function () { var sz = b.getAttribute('data-xs') || '1x'; exportAny(n, b.getAttribute('data-xf') || 'png', /x$/.test(sz) ? Number(sz) || 1 : 2); }); });
  }
  async function exportAny(n, fmt, scale) {                                 // the engine renders the file (PNG, JPG, SVG, WEBP, PDF or an Android vector XML) and the browser downloads it
    try {
      var r = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, studioPort: PORT, op: 'wb_tool', action: 'export', nodeId: n.id, format: fmt, scale: scale }) });
      var d = await r.json(); if (!d || d.ok === false) throw new Error((d && d.error) || 'export failed');
      var bin = atob(d.data), bytes = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([bytes], { type: d.mime })); a.download = String(n.name || 'layer').replace(/[^\w.-]+/g, '_') + (scale > 1 && /png|jpg|webp|pdf/.test(fmt) ? '@' + scale + 'x' : '') + '.' + d.ext; document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 600);
      toast('Exported ' + a.download, 'success');
    } catch (err) { toast('✕ Export failed: ' + String((err && err.message) || err).slice(0, 120), 'error'); }
  }
  panel.querySelector('.tabs').addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('button'); if (!b) return;
    if (b.hasAttribute('data-close')) { st.hidden = true; sync(); return; }
    st.tab = b.getAttribute('data-tab') || 'design'; Array.prototype.forEach.call(panel.querySelectorAll('.tabs [data-tab]'), function (x) { x.classList.toggle('on', x.getAttribute('data-tab') === st.tab); }); render();
  });
  window.fcWbInspectorToggle = function () { st.hidden = !st.hidden; sync(); };
  // ---- visibility + selection tracking ----
  var lastRev = null;
  function sync() {
    var n = sel(), mids = multiIds(), isMulti = mids.length > 1, show = active() && (n || isMulti) && !st.hidden;
    panel.classList.toggle('open', Boolean(show));
    if (!show) return;
    if (isMulti) { var mk = 'M:' + mids.join(','); if (st.mkey !== mk) { st.mkey = mk; st.id = 0; st.node = null; body.innerHTML = multiHtml(mids); bindMulti(mids); } return; }
    st.mkey = ''; loadAssetsForLink();
    if (Number(n.id) !== st.id) { st.id = Number(n.id); st.node = null; body.innerHTML = '<div class="mut" style="padding:14px">Loading…</div>'; load(st.id, false); lastRev = null; return; }
    var rev = (typeof latestRev !== 'undefined') ? latestRev : null; if (rev !== lastRev) { lastRev = rev; if (!st.busy) load(st.id, true); }
  }
  setInterval(function () { if (!active()) st.hidden = false; sync(); }, 350);
})();
