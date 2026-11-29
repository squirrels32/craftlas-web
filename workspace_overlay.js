/* Workspace: a compact panel that floats in the top-left of the canvas (#stage), leaving the canvas and the left panel in view.
 * Pressing the first footer tab (#leftTabBar > .tb[data-t="layers"]) opens it and puts the Workbench away.
 * Step 1 (this file): the surface itself, listing this document's pages and the current page's top-level screens.
 * Later it becomes the home for every asset / page made with a wireframe attached (the whole MCP flow). */
(function () {
  if (window.__fcWireframeInit) return;
  window.__fcWireframeInit = true;

  var pages = [], currentPage = null, lastSig = '', pollTimer = null;

  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function nodeName(n) {
    try { if (typeof cleanNodeName === 'function') return cleanNodeName(n); } catch (_) { }
    return String((n && (n.name || n.characters)) || ('#' + (n && n.id)));
  }

  function ensureStyles() {
    if (document.getElementById('fcWireframeCss')) return;
    var st = document.createElement('style');
    st.id = 'fcWireframeCss';
    st.textContent =
      '#fcWireframe{position:absolute;top:16px;left:16px;width:min(460px,calc(100% - 32px));max-height:min(640px,calc(100% - 40px));z-index:60;display:none;flex-direction:column;overflow:hidden;border:1px solid rgba(255,255,255,.1);border-radius:12px;box-shadow:0 18px 48px rgba(0,0,0,.55);background:#0b0e14;color:#e2e8f0;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:default;}' +
      'body.fc-workspace-open #fcWireframe{display:flex;}' +
      /* the Workbench goes away while the Workspace is up */
      'body.fc-workspace-open #fcWsPanel,body.fc-workspace-open #fcWsAdd{display:none !important;}' +
      '#fcWireframe .ws-head{display:flex;align-items:center;gap:10px;padding:11px 14px 11px 18px;border-bottom:1px solid rgba(255,255,255,.08);background:#12141d;flex-shrink:0;cursor:move;user-select:none;touch-action:none;}' +
      '#fcWireframe .ws-head.dragging{cursor:grabbing;background:#161a26;}#fcWireframe .ws-head button{cursor:pointer;}' +
      '#fcWireframe .ws-title{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#c7d2fe;}' +
      '#fcWireframe .ws-sub{font-size:12px;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;flex:1 1 auto;}' +
      '#fcWireframe .ws-close{flex-shrink:0;height:28px;padding:0 11px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font-size:11.5px;font-weight:600;cursor:pointer;}' +
      '#fcWireframe .ws-close:hover{background:rgba(255,255,255,.09);}' +
      '#fcWireframe .ws-body{flex:1 1 auto;min-height:0;overflow-y:auto;padding:16px 18px 18px;' +
        /* its own canvas: the same dot grid as #stage, a shade brighter */
        'background-color:#121620;background-image:radial-gradient(rgba(148,163,184,.22) 1.25px,transparent 1.25px);background-size:24px 24px;background-position:0 0;background-attachment:local;}' +
      '#fcWireframe .ws-x{flex-shrink:0;margin-left:auto;width:26px;height:26px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font-size:16px;line-height:1;cursor:pointer;}' +
      '#fcWireframe .ws-x:hover{background:rgba(255,255,255,.1);color:#fff;}' +
      '#fcWireframe .wf-grip{position:absolute;right:0;bottom:0;width:18px;height:18px;cursor:nwse-resize;touch-action:none;z-index:2;' +
        'background:linear-gradient(135deg,transparent 50%,rgba(148,163,184,.45) 50%,rgba(148,163,184,.45) 58%,transparent 58%,transparent 70%,rgba(148,163,184,.45) 70%,rgba(148,163,184,.45) 78%,transparent 78%);}' +
      '#fcWireframe .wf-grip:hover{background-color:rgba(129,140,248,.12);border-top-left-radius:6px;}' +
      '#fcWireframe.resizing{user-select:none;}' +
      '#fcWireframe .wf-import{display:flex;flex-direction:column;gap:10px;}' +
      '#fcWireframe .wf-drop{display:flex;flex-direction:column;align-items:center;gap:6px;padding:22px 16px 18px;border:1.5px dashed rgba(129,140,248,.45);border-radius:12px;background:rgba(129,140,248,.05);text-align:center;cursor:pointer;transition:background .15s ease,border-color .15s ease;outline:0;}' +
      '#fcWireframe .wf-drop:hover,#fcWireframe .wf-drop:focus-visible{background:rgba(129,140,248,.1);border-color:rgba(129,140,248,.7);}' +
      '#fcWireframe .wf-drop.over{background:rgba(129,140,248,.18);border-color:#818cf8;border-style:solid;}' +
      '#fcWireframe .wf-drop-ic{color:#a5b4fc;}' +
      '#fcWireframe .wf-drop-t{font-size:14px;font-weight:700;color:#e2e8f0;}' +
      '#fcWireframe .wf-drop-s{font-size:12px;color:#94a3b8;}#fcWireframe .wf-drop-s b{color:#cbd5e1;font-weight:600;}' +
      '#fcWireframe .wf-drop-btns{display:flex;gap:8px;margin-top:6px;}' +
      '#fcWireframe .wf-btn{display:inline-flex;align-items:center;height:28px;padding:0 12px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font:600 11.5px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcWireframe .wf-btn:hover{background:rgba(255,255,255,.1);}' +
      '#fcWireframe .wf-or{display:flex;align-items:center;gap:10px;color:#475569;font-size:11px;text-transform:uppercase;letter-spacing:.08em;}#fcWireframe .wf-or::before,#fcWireframe .wf-or::after{content:"";flex:1;height:1px;background:rgba(255,255,255,.08);}' +
      '#fcWireframe .wf-url{display:flex;gap:6px;}' +
      '#fcWireframe .wf-url input{flex:1 1 auto;min-width:0;height:30px;box-sizing:border-box;padding:0 10px;border-radius:8px;border:1px solid rgba(255,255,255,.12);background:#0b0e14;color:#e2e8f0;font:12px "JetBrains Mono",ui-monospace,monospace;outline:0;}' +
      '#fcWireframe .wf-url input:focus{border-color:#818cf8;}' +
      '#fcWireframe .wf-picked{display:flex;flex-direction:column;gap:6px;padding:10px 12px;border-radius:10px;border:1px solid rgba(129,140,248,.4);background:#12141d;}' +
      '#fcWireframe .wf-picked[hidden]{display:none;}' +
      '#fcWireframe .wf-picked-top{display:flex;align-items:center;gap:8px;min-width:0;}' +
      '#fcWireframe .wf-picked-kind{flex-shrink:0;font:600 9.5px "JetBrains Mono",ui-monospace,monospace;text-transform:uppercase;letter-spacing:.06em;padding:1px 6px;border-radius:999px;border:1px solid rgba(129,140,248,.5);color:#c7d2fe;}' +
      '#fcWireframe .wf-picked-name{flex:1 1 auto;min-width:0;font-size:12.5px;font-weight:600;color:#e2e8f0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcWireframe .wf-x{flex-shrink:0;width:24px;height:24px;border-radius:6px;border:1px solid rgba(148,163,184,.3);background:transparent;color:#94a3b8;cursor:pointer;line-height:1;}' +
      '#fcWireframe .wf-picked-meta{font-size:11.5px;color:#94a3b8;}#fcWireframe .wf-picked-meta b{color:#c7d2fe;}' +
      '#fcWireframe .wf-start{align-self:flex-start;height:30px;padding:0 14px;border-radius:8px;border:1px solid #818cf8;background:rgba(129,140,248,.2);color:#e0e7ff;font:700 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcWireframe .wf-start:disabled{opacity:.5;cursor:not-allowed;}' +
      '#fcWireframe .wf-note{font-size:11px;color:#64748b;}' +
      '#fcWireframe .wf-sec{margin-top:4px;font-size:10.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#64748b;}' +
      '#fcWireframe .wf-plats{display:flex;flex-wrap:wrap;gap:6px;}' +
      '#fcWireframe .wf-plat{padding:4px 10px;border-radius:999px;border:1px solid rgba(255,255,255,.1);color:#94a3b8;font-size:11.5px;font-weight:600;}' +
      '#fcWireframe .wf-plat.on{border-color:#818cf8;background:rgba(129,140,248,.16);color:#e0e7ff;}' +
      '#fcWireframe .wf-steps{margin:0;padding:0;list-style:none;counter-reset:wf;display:flex;flex-direction:column;gap:8px;}' +
      '#fcWireframe .wf-steps li{counter-increment:wf;display:grid;grid-template-columns:22px 1fr;column-gap:8px;row-gap:1px;font-size:12px;}' +
      '#fcWireframe .wf-steps li::before{content:counter(wf);grid-row:span 2;width:20px;height:20px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:rgba(129,140,248,.16);color:#c7d2fe;font:700 11px Inter,sans-serif;}' +
      '#fcWireframe .wf-steps b{color:#e2e8f0;font-weight:600;}#fcWireframe .wf-steps span{color:#94a3b8;line-height:1.4;}' +
      '#fcWireframe .wf-doc{margin-top:14px;border-top:1px solid rgba(255,255,255,.08);padding-top:10px;}' +
      '#fcWireframe .wf-doc > summary{cursor:pointer;font-size:11.5px;font-weight:600;color:#94a3b8;list-style:none;}#fcWireframe .wf-doc > summary::-webkit-details-marker{display:none;}' +
      '#fcWireframe .wf-doc > summary::before{content:"▸ ";color:#64748b;}#fcWireframe .wf-doc[open] > summary::before{content:"▾ ";}' +
      '#fcWireframe .wf-doc > div{margin-top:10px;}' +
      '#fcWireframe .ws-sec{font-size:10.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#64748b;margin:0 0 9px;}' +
      '#fcWireframe .ws-pages{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:22px;}' +
      '#fcWireframe .ws-page{height:30px;padding:0 12px;border-radius:999px;border:1px solid rgba(255,255,255,.1);background:rgba(255,255,255,.03);color:#cbd5e1;font-size:12px;font-weight:600;cursor:pointer;}' +
      '#fcWireframe .ws-page:hover{background:rgba(255,255,255,.08);}' +
      '#fcWireframe .ws-page.on{border-color:#818cf8;background:rgba(129,140,248,.14);color:#c7d2fe;}' +
      '#fcWireframe .ws-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px;}' +
      '#fcWireframe .ws-card{display:flex;flex-direction:column;gap:6px;text-align:left;padding:13px 14px;border-radius:10px;border:1px solid rgba(255,255,255,.08);background:#12141d;color:inherit;cursor:pointer;font:inherit;min-width:0;}' +
      '#fcWireframe .ws-card:hover{border-color:rgba(129,140,248,.55);background:#151822;}' +
      '#fcWireframe .ws-card .nm{font-size:12.5px;font-weight:600;color:#e2e8f0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}' +
      '#fcWireframe .ws-card .mt{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:10.5px;color:#64748b;}' +
      '#fcWireframe .ws-empty{padding:26px 16px;border-radius:10px;border:1px dashed rgba(148,163,184,.22);color:#94a3b8;font-size:12px;line-height:1.5;text-align:center;}';
    document.head.appendChild(st);
  }

  function ensureEl() {
    var el = document.getElementById('fcWireframe');
    if (el) return el;
    var stage = document.getElementById('stage');
    if (!stage) return null;
    ensureStyles();
    el = document.createElement('div');
    el.id = 'fcWireframe';
    el.setAttribute('data-no-close-drawer', '1');   // clicks in here are not "clicks on the empty canvas": keep the left panel open
    el.innerHTML =
      '<div class="ws-head"><span class="ws-title">Wireframe</span><span class="ws-sub" id="fcWireframeSub"></span>' +
      '<button type="button" class="ws-x" id="fcWireframeClose" title="Close" aria-label="Close">×</button></div>' +
      '<div class="ws-body" id="fcWireframeBody"></div>' +
      '<div class="wf-grip" id="fcWireframeGrip" title="Drag to resize"></div>';
    stage.appendChild(el);
    // the canvas underneath listens for pan / zoom / tap on #stage: keep those from firing through the Workspace
    ['pointerdown', 'pointermove', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchmove', 'touchend', 'wheel', 'click', 'dblclick', 'contextmenu'].forEach(function (t) {
      el.addEventListener(t, function (e) { e.stopPropagation(); }, { passive: true });
    });
    el.addEventListener('click', onClick);
    enableDrag(el, stage);
    wireImport(el);
    enableResize(el, stage);
    return el;
  }

  // Move the Workspace by dragging its header. Position is kept inside the canvas and remembered.
  var POS_KEY = 'fc_workspace_pos_v1';
  function clampPos(el, stage, x, y) {
    var sw = stage.clientWidth, sh = stage.clientHeight, w = el.offsetWidth, h = el.offsetHeight;
    return { x: Math.max(0, Math.min(x, Math.max(0, sw - Math.min(w, 120)))), y: Math.max(0, Math.min(y, Math.max(0, sh - 44))) };
  }
  function applyPos(el, stage, pos) {
    if (!pos) return;
    var c = clampPos(el, stage, pos.x, pos.y);
    el.style.left = c.x + 'px'; el.style.top = c.y + 'px';
  }
  function restorePos(el, stage) {
    try { var p = JSON.parse(localStorage.getItem(POS_KEY) || 'null'); if (p && isFinite(p.x) && isFinite(p.y)) applyPos(el, stage, p); } catch (_) { }
  }
  function enableDrag(el, stage) {
    var head = el.querySelector('.ws-head');
    if (!head) return;
    head.addEventListener('pointerdown', function (e) {
      if (e.button !== 0 || (e.target.closest && e.target.closest('button, a, input, select'))) return;
      e.preventDefault();
      var sx = e.clientX, sy = e.clientY, ox = el.offsetLeft, oy = el.offsetTop, last = { x: ox, y: oy };
      head.setPointerCapture(e.pointerId);
      head.classList.add('dragging');
      function move(ev) {
        last = clampPos(el, stage, ox + ev.clientX - sx, oy + ev.clientY - sy);
        el.style.left = last.x + 'px'; el.style.top = last.y + 'px';
      }
      function up() {
        head.removeEventListener('pointermove', move); head.removeEventListener('pointerup', up); head.removeEventListener('pointercancel', up);
        head.classList.remove('dragging');
        try { localStorage.setItem(POS_KEY, JSON.stringify(last)); } catch (_) { }
      }
      head.addEventListener('pointermove', move); head.addEventListener('pointerup', up); head.addEventListener('pointercancel', up);
    });
    // keep it reachable when the window or canvas gets smaller
    window.addEventListener('resize', function () { if (el.style.left) applyPos(el, stage, { x: el.offsetLeft, y: el.offsetTop }); });
  }

  // Resize from the bottom-right corner. Size is kept inside the canvas and remembered.
  var SIZE_KEY = 'fc_workspace_size_v1', MIN_W = 320, MIN_H = 240;
  function applySize(el, stage, sz) {
    if (!sz) return;
    var maxW = Math.max(MIN_W, stage.clientWidth - el.offsetLeft), maxH = Math.max(MIN_H, stage.clientHeight - el.offsetTop);
    var w = Math.max(MIN_W, Math.min(sz.w, maxW)), h = Math.max(MIN_H, Math.min(sz.h, maxH));
    el.style.width = w + 'px'; el.style.height = h + 'px'; el.style.maxWidth = 'none'; el.style.maxHeight = 'none';
    return { w: w, h: h };
  }
  function restoreSize(el, stage) {
    try { var z = JSON.parse(localStorage.getItem(SIZE_KEY) || 'null'); if (z && isFinite(z.w) && isFinite(z.h)) applySize(el, stage, z); } catch (_) { }
  }
  function enableResize(el, stage) {
    var grip = el.querySelector('#fcWireframeGrip');
    if (!grip) return;
    grip.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      var sx = e.clientX, sy = e.clientY, ow = el.offsetWidth, oh = el.offsetHeight, last = { w: ow, h: oh };
      grip.setPointerCapture(e.pointerId);
      el.classList.add('resizing');
      function size(ev) { last = applySize(el, stage, { w: ow + ev.clientX - sx, h: oh + ev.clientY - sy }) || last; }
      function up() {
        grip.removeEventListener('pointermove', size); grip.removeEventListener('pointerup', up); grip.removeEventListener('pointercancel', up);
        el.classList.remove('resizing');
        try { localStorage.setItem(SIZE_KEY, JSON.stringify(last)); } catch (_) { }
      }
      grip.addEventListener('pointermove', size); grip.addEventListener('pointerup', up); grip.addEventListener('pointercancel', up);
    });
    grip.addEventListener('dblclick', function () {           // double-click the grip: back to the default size
      el.style.width = el.style.height = el.style.maxWidth = el.style.maxHeight = '';
      try { localStorage.removeItem(SIZE_KEY); } catch (_) { }
    });
    window.addEventListener('resize', function () { if (el.style.height) applySize(el, stage, { w: el.offsetWidth, h: el.offsetHeight }); });
  }

  function topScreens() {
    var tree = [];
    try { if (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) tree = latestPageTree; } catch (_) { }
    var wbSec = Number(window.__fcWbSectionId) || 0;   // the Workbench section is scratch space, not a screen
    return tree.filter(function (n) { return n && n.id != null && Number(n.id) !== wbSec; });
  }

  function render() {
    var body = document.getElementById('fcWireframeDoc');
    if (!body) return;
    var screens = topScreens();
    var sig = JSON.stringify([currentPage, pages.map(function (p) { return [p.id, p.name]; }), screens.map(function (n) { return [n.id, n.name]; })]);
    if (sig === lastSig) return;
    lastSig = sig;
    var sub = document.getElementById('fcWireframeSub');
    if (sub) sub.textContent = 'Map an app into a wireframe';
    var sum = document.getElementById('wfDocSum');
    if (sum) sum.textContent = 'This document · ' + pages.length + (pages.length === 1 ? ' page' : ' pages') + ' · ' + screens.length + (screens.length === 1 ? ' screen' : ' screens') + ' on this page';
    var h = '';
    if (pages.length) {
      h += '<div class="ws-sec">Pages</div><div class="ws-pages">' + pages.map(function (p) {
        return '<button type="button" class="ws-page' + (p.id === currentPage ? ' on' : '') + '" data-page="' + esc(p.id) + '">' + esc(p.name || p.id) + '</button>';
      }).join('') + '</div>';
    }
    h += '<div class="ws-sec">Screens on this page</div>';
    if (!screens.length) {
      h += '<div class="ws-empty">Nothing on this page yet.</div>';
    } else {
      h += '<div class="ws-grid">' + screens.map(function (n) {
        var b = n.absoluteBounds || {}, w = Math.round(b.width || n.width || 0), ht = Math.round(b.height || n.height || 0);
        return '<button type="button" class="ws-card" data-node="' + esc(n.id) + '" title="Open on the canvas"><span class="nm">' + esc(nodeName(n)) + '</span>' +
          '<span class="mt">' + esc(String(n.type || 'LAYER').toLowerCase()) + (w && ht ? ' · ' + w + '×' + ht : '') + '</span></button>';
      }).join('') + '</div>';
    }
    body.innerHTML = h;
  }

  async function loadPages() {
    try {
      var res = await fetch('/api/state', { cache: 'no-store' });
      var st = await res.json();
      pages = Array.isArray(st.pages) ? st.pages : [];
      currentPage = st.currentPage != null ? st.currentPage : null;
    } catch (_) { }
    render();
  }

  // ---- import area (front end only: nothing is uploaded yet) ----
  function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n > 1024 ? Math.round(n / 1024) + ' KB' : n + ' B'; }
  function guessFromName(name) {
    var n = String(name || '').toLowerCase();
    if (/\.(apk|aab)$/.test(n)) return 'Android';
    if (/\.(ipa|app)$/.test(n)) return 'iOS';
    if (/\.(exe|dmg)$/.test(n)) return 'Desktop';
    return '';
  }
  function guessFromPaths(paths) {
    var has = function (re) { return paths.some(function (p) { return re.test(p); }); };
    if (has(/(^|\/)pubspec\.yaml$/)) return 'Flutter';
    if (has(/(^|\/)app\.json$/) && has(/(^|\/)package\.json$/) || has(/(^|\/)node_modules\/react-native\//) || has(/(^|\/)metro\.config\.js$/)) return 'React Native';
    if (has(/(^|\/)(build\.gradle|build\.gradle\.kts|AndroidManifest\.xml)$/)) return 'Android';
    if (has(/\.xcodeproj\//) || has(/(^|\/)Podfile$/) || has(/\.swift$/)) return 'iOS';
    if (has(/(^|\/)(index\.html|vite\.config\.[jt]s|next\.config\.[jt]s|package\.json)$/)) return 'Web';
    return '';
  }
  function showPicked(info) {
    var box = document.getElementById('wfPicked');
    if (!box) return;
    Array.prototype.forEach.call(document.querySelectorAll('#fcWireframe .wf-plat'), function (x) { x.classList.toggle('on', x.getAttribute('data-plat') === info.platform); });
    box.hidden = false;
    box.innerHTML =
      '<div class="wf-picked-top"><span class="wf-picked-kind">' + esc(info.kind) + '</span><span class="wf-picked-name" title="' + esc(info.name) + '">' + esc(info.name) + '</span>' +
      '<button type="button" class="wf-x" data-wf="clear" aria-label="Remove">×</button></div>' +
      '<div class="wf-picked-meta">' + esc(info.meta) + ' · ' + (info.platform ? 'looks like <b>' + esc(info.platform) + '</b>' : 'platform detected on import') + '</div>' +
      '<button type="button" class="wf-start" disabled title="The import engine is not connected yet">Start import</button>' +
      '<div class="wf-note">Import is not connected yet. Nothing has been uploaded.</div>';
  }
  function pickFiles(files, isFolder) {
    if (!files || !files.length) return;
    if (isFolder || files.length > 1) {
      var paths = Array.prototype.map.call(files, function (f) { return f.webkitRelativePath || f.name; });
      var root = (paths[0] || '').split('/')[0] || 'Folder';
      var total = 0; Array.prototype.forEach.call(files, function (f) { total += f.size || 0; });
      showPicked({ kind: 'Folder', name: root, meta: files.length + ' files · ' + fmtSize(total), platform: guessFromPaths(paths) });
    } else {
      var f = files[0];
      showPicked({ kind: 'File', name: f.name, meta: fmtSize(f.size || 0), platform: guessFromName(f.name) });
    }
  }
  function pickUrl(raw) {
    var v = String(raw || '').trim();
    if (!v) return;
    var u = null; try { u = new URL(/^https?:\/\//i.test(v) ? v : 'https://' + v); } catch (_) { }
    if (!u) return;
    var isRepo = /(^|\.)(github|gitlab|bitbucket)\.(com|org)$/i.test(u.hostname) || /\.git$/i.test(u.pathname);
    showPicked({ kind: isRepo ? 'Repository' : 'Website', name: u.href, meta: u.hostname, platform: isRepo ? '' : 'Web' });
  }
  function wireImport(el) {
    if (!el.querySelector('#wfDrop')) return;   // the import area is not in the body right now
    var drop = el.querySelector('#wfDrop'), file = el.querySelector('#wfFile'), folder = el.querySelector('#wfFolder'), url = el.querySelector('#wfUrl');
    el.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-wf]');
      if (!b) return;
      var k = b.getAttribute('data-wf');
      if (k === 'file') { e.preventDefault(); file.click(); }
      else if (k === 'folder') { e.preventDefault(); folder.click(); }
      else if (k === 'url') pickUrl(url.value);
      else if (k === 'clear') {
        var box = el.querySelector('#wfPicked'); box.hidden = true; box.innerHTML = '';
        file.value = ''; folder.value = ''; url.value = '';
        Array.prototype.forEach.call(el.querySelectorAll('.wf-plat.on'), function (x) { x.classList.remove('on'); });
      }
    });
    drop.addEventListener('click', function (e) { if (e.target === drop || !e.target.closest('[data-wf]')) { e.preventDefault(); file.click(); } });
    drop.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); file.click(); } });
    file.addEventListener('change', function () { pickFiles(file.files, false); });
    folder.addEventListener('change', function () { pickFiles(folder.files, true); });
    url.addEventListener('keydown', function (e) { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); pickUrl(url.value); } });
    ['dragenter', 'dragover'].forEach(function (t) { drop.addEventListener(t, function (e) { e.preventDefault(); e.stopPropagation(); drop.classList.add('over'); }); });
    ['dragleave', 'dragend'].forEach(function (t) { drop.addEventListener(t, function (e) { if (!drop.contains(e.relatedTarget)) drop.classList.remove('over'); }); });
    drop.addEventListener('drop', function (e) {
      e.preventDefault(); e.stopPropagation(); drop.classList.remove('over');
      var dt = e.dataTransfer; if (!dt) return;
      var item = dt.items && dt.items[0], entry = item && item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
      if (entry && entry.isDirectory) showPicked({ kind: 'Folder', name: entry.name, meta: 'dropped folder', platform: '' });
      else pickFiles(dt.files, false);
    });
  }

  function isOpen() { return document.body.classList.contains('fc-workspace-open'); }
  function open() {
    if (!ensureEl()) return;
    document.body.classList.add('fc-workspace-open');
    restorePos(document.getElementById('fcWireframe'), document.getElementById('stage'));
    restoreSize(document.getElementById('fcWireframe'), document.getElementById('stage'));
    lastSig = '';
    render();
    loadPages();
    if (!pollTimer) pollTimer = setInterval(function () { if (isOpen()) loadPages(); }, 2500);
  }
  function close() {
    document.body.classList.remove('fc-workspace-open');
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }
  window.fcWireframeOpen = open;
  window.fcWireframeClose = close;

  async function onClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('#fcWireframeClose')) { close(); return; }
    var pg = t.closest('.ws-page');
    if (pg) {
      var pid = pg.getAttribute('data-page');
      if (String(pid) === String(currentPage)) return;
      try { if (typeof selectPage === 'function') await selectPage(isNaN(Number(pid)) ? pid : Number(pid)); } catch (_) { }
      loadPages();
      return;
    }
    var card = t.closest('.ws-card');
    if (card) {
      var id = Number(card.getAttribute('data-node'));
      close();
      try { if (typeof selectLayer === 'function') await selectLayer(id, true); } catch (_) { }
    }
  }

  // The footer tabs: none of them opens the Wireframe window any more.
  // Only real presses count (the Workbench script also clicks these tabs itself when it switches automatically).
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!ev.isTrusted || !t || !t.closest) return;
    var tb = t.closest('#leftTabBar .tb');
    if (!tb) return;
    close();   // the footer tabs no longer open the Wireframe window (the Layer Tree tab just shows the Layer Tree); any tab press puts it away
  }, true);
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && isOpen()) close();
  });
})();
