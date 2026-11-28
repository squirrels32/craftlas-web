/* Floating Workshop window: a movable, resizable asset workbench that sits over the canvas.
 * Step 1 (this file): launcher button, drag by title bar, resize from the corner, close.
 * The asset tools are not moved here yet; the body is a placeholder. */
(function () {
  if (window.__fcWorkshopInit) return;
  window.__fcWorkshopInit = true;

  var KEY = 'fc_workshop_rect_v1';
  var STATE_KEY = 'fc_workshop_state_v1';
  function loadState() {
    try { var v = JSON.parse(localStorage.getItem(STATE_KEY) || 'null'); if (v && v.wb) { v.wb = v.wb.slice(0, 1); return v; } } catch (_) {}
    return { wb: [], active: null };
  }
  function saveState(st) { try { localStorage.setItem(STATE_KEY, JSON.stringify(st)); } catch (_) {} }
  window.fcWsState = loadState();
  function activeWb(st) { return st.wb.filter(function (w) { return w.id === st.active; })[0] || st.wb[0] || null; }

  // Called by the Layers panel's "New workbench" button.
  window.fcWsNewWorkbench = function () {
    var st = loadState();
    if (!st.wb.length) {
      st.wb.push({ id: 'wb-' + Date.now(), name: 'Workbench 01', assets: [] });
    }
    st.active = st.wb[0].id;
    saveState(st); window.fcWsState = st;
    openPanel();
    renderBody();
    renderTree();
  };

  function esc(t) { var d = document.createElement('div'); d.textContent = String(t); return d.innerHTML; }

  // Body: the assets of the active workbench, with an input to add one.
  function renderBody() {
    var body = document.getElementById('fcWsBody');
    if (!body) return;
    var st = loadState(); var w = activeWb(st);
    if (!w) { body.innerHTML = 'Make the assets for this app here.'; return; }
    var rows = w.assets.map(function (a) {
      return '<div class="fcws-asset">◇ ' + esc(a.name) + '</div>';
    }).join('');
    body.innerHTML = rows;
  }

  // Layers panel: replaces the empty state with a tree of the workbench's assets.
  function renderTree() {
    var host = document.getElementById('fcWbLayers');
    var old = document.getElementById('fcWsTree');
    var st = loadState();
    if (host && !st.wb.length) {
      // No workbenches left: show the empty state with the New workbench button again.
      if (old) old.remove();
      if (!document.getElementById('fcWbEmpty')) {
        var em = document.createElement('div');
        em.id = 'fcWbEmpty';
        em.innerHTML = '<div class="fcwe-ico"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/></svg></div>' +
          '<div class="fcwe-t">No workbench active</div>' +
          '<div class="fcwe-d">Create a workbench to organize frames, screens, and interactive flows.</div>' +
          '<button type="button" id="fcWbNewBtn" class="fcwe-btn">+ New workbench <kbd>⌘W</kbd></button>';
        host.appendChild(em);
        var nb2 = document.getElementById('fcWbNewBtn');
        if (nb2) nb2.onclick = function () { if (typeof window.fcWsNewWorkbench === 'function') window.fcWsNewWorkbench(); };
      }
      return;
    }
    if (!host) { if (old) old.remove(); return; }
    var empty = document.getElementById('fcWbEmpty');
    if (empty) empty.remove();
    var html = st.wb.map(function (w) {
      return '<div class="fcws-tree-hd" data-wb="' + esc(w.id) + '">' + (w.id === st.active ? '▾ ' : '▸ ') + esc(w.name) + ' <span>' + w.assets.length + '</span><button type="button" class="fcws-tree-del" data-del="wb" title="Delete workbench">✕</button></div>' +
        w.assets.map(function (a) { return '<div class="fcws-tree-row" data-asset="' + esc(a.id) + '">◇ ' + esc(a.name) + '<button type="button" class="fcws-tree-del" data-del="asset" title="Delete asset">✕</button></div>'; }).join('');
    }).join('') +
      '';
    if (!old) {
      old = document.createElement('div');
      old.id = 'fcWsTree';
      host.appendChild(old);
    }
    if (old.innerHTML !== html) old.innerHTML = html;
    old.onclick = function (e) {
      var del = e.target.closest && e.target.closest('.fcws-tree-del');
      if (del) {
        e.stopPropagation();
        var s4 = loadState();
        var owner = del.closest('[data-asset]');
        if (del.getAttribute('data-del') === 'asset' && owner) {
          var aid = owner.getAttribute('data-asset');
          s4.wb.forEach(function (w) { w.assets = w.assets.filter(function (a) { return a.id !== aid; }); });
        } else {
          s4.wb = [];
          s4.active = null;
          var pnl = document.getElementById('fcWsPanel'); if (pnl) pnl.remove();
        }
        saveState(s4); window.fcWsState = s4;
        renderBody(); renderTree();
        return;
      }
      if (e.target.closest && e.target.closest('#fcWsTreeAdd')) { window.fcWsNewWorkbench(); return; }
      var hd = e.target.closest && e.target.closest('.fcws-tree-hd');
      if (hd) {
        var s3 = loadState(); s3.active = hd.getAttribute('data-wb'); saveState(s3); window.fcWsState = s3;
        renderBody(); renderTree(); return;
      }
      var row = e.target.closest && e.target.closest('.fcws-tree-row');
      if (row && !document.getElementById('fcWsPanel')) openPanel();
    };
  }

  var MIN_W = 300, MIN_H = 220;

  function canvasBox() {
    var c = document.getElementById('canvasWrap') || document.getElementById('canvas') || document.body;
    var r = c.getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  }

  function loadRect() {
    try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (_) { return null; }
  }
  function saveRect(r) {
    try { localStorage.setItem(KEY, JSON.stringify(r)); } catch (_) {}
  }

  function ensureStyles() {
    if (document.getElementById('fcWsStyle')) return;
    var st = document.createElement('style');
    st.id = 'fcWsStyle';
    st.textContent =
      '#fcWsAdd{display:block;width:calc(100% - 8px);margin:6px 4px;height:32px;padding:0 12px;border-radius:8px;' +
      'border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.04);color:#cbd5e1;font:600 11px "JetBrains Mono",ui-monospace,monospace;' +
      'letter-spacing:.06em;text-transform:uppercase;cursor:pointer;text-align:left;}' +
      '#fcWsAdd:hover{background:rgba(255,255,255,.09);}' +
      '#fcWsPanel{position:fixed;z-index:9001;display:flex;flex-direction:column;min-width:' + MIN_W + 'px;min-height:' + MIN_H + 'px;' +
      'background:#111520;border:1px solid rgba(255,255,255,.12);border-radius:14px;box-shadow:0 18px 48px rgba(0,0,0,.55);overflow:hidden;}' +
      '#fcWsHead{display:flex;align-items:center;gap:10px;height:40px;padding:0 10px 0 14px;background:#161b28;border-bottom:1px solid rgba(255,255,255,.08);cursor:move;user-select:none;}' +
      '#fcWsTitle{flex:0 0 auto;font:700 11px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:#cbd5e1;}' +
      '#fcWsAi{height:26px;min-width:34px;padding:0 9px;border-radius:7px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.04);color:#cbd5e1;font:700 11px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.06em;cursor:pointer;}' +
      '#fcWsAi:hover{background:rgba(255,255,255,.09);}' +
      '#fcWsClose{margin-left:auto;width:28px;height:28px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:transparent;color:#cbd5e1;font-size:16px;cursor:pointer;}' +
      '#fcWsClose:hover{background:rgba(255,255,255,.08);}' +
      '#fcWsBody{flex:1;overflow:auto;padding:14px;color:#94a3b8;font:500 12px Inter,system-ui,sans-serif;}' +
      '#fcWsBody .fcws-wbname{font:700 11px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;color:#cbd5e1;margin-bottom:10px;}' +
      '#fcWsBody .fcws-asset{padding:7px 9px;border-radius:7px;background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.07);color:#e2e8f0;margin-bottom:6px;}' +
      '#fcWsBody .fcws-empty{color:#64748b;margin-bottom:10px;}' +
      '#fcWsBody .fcws-addform{display:flex;gap:6px;margin-top:10px;}' +
      '#fcWsBody .fcws-addform input{flex:1;min-width:0;height:30px;padding:0 9px;border-radius:7px;background:#0d0f15;border:1px solid rgba(255,255,255,.1);color:#e2e8f0;font:500 12px Inter,system-ui,sans-serif;outline:none;}' +
      '#fcWsBody .fcws-addform button{height:30px;padding:0 12px;border-radius:7px;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.12);color:#cbd5e1;font:600 11px Inter,system-ui,sans-serif;cursor:pointer;}' +
      '#fcWsTree{padding:4px 2px;}' +
      '#fcWsTree .fcws-tree-hd{display:flex;align-items:center;justify-content:space-between;height:28px;padding:0 8px;font:700 11px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.05em;text-transform:uppercase;color:#cbd5e1;}' +
      '#fcWsTree .fcws-tree-hd{cursor:pointer;}' +
      '#fcWsTree .fcws-tree-del{margin-left:auto;width:20px;height:20px;border-radius:5px;border:0;background:transparent;color:#64748b;font:500 11px Inter,system-ui,sans-serif;cursor:pointer;}' +
      '#fcWsTree .fcws-tree-del:hover{background:rgba(248,113,113,.15);color:#fca5a5;}' +
      '#fcWsTree .fcws-tree-row{display:flex;align-items:center;}' +
      '#fcWsTree .fcws-tree-row .fcws-tree-del{margin-left:auto;}' +
      '#fcWsTree .fcws-tree-hd span{color:#64748b;font-weight:500;}' +
      '#fcWsTree .fcws-tree-add{display:block;width:calc(100% - 8px);margin:8px 4px 4px;height:30px;border-radius:8px;background:rgba(129,140,248,.10);border:1px solid rgba(129,140,248,.35);color:#c7d2fe;font:600 11px Inter,system-ui,sans-serif;cursor:pointer;}' +
      '#fcWsTree .fcws-tree-add:hover{background:rgba(129,140,248,.18);}' +
      '#fcWsTree .fcws-tree-row{height:28px;line-height:28px;padding:0 8px 0 22px;font:500 12px Inter,system-ui,sans-serif;color:#cbd5e1;cursor:pointer;border-radius:6px;}' +
      '#fcWsTree .fcws-tree-row:hover{background:rgba(255,255,255,.05);}' +
      '#fcWsGrip{position:absolute;right:0;bottom:0;width:18px;height:18px;cursor:nwse-resize;' +
      'background:linear-gradient(135deg,transparent 50%,rgba(255,255,255,.25) 50%,rgba(255,255,255,.25) 60%,transparent 60%,transparent 75%,rgba(255,255,255,.25) 75%);}';
    document.head.appendChild(st);
  }

  // The Add button lives inside the Workbench's Layers list (#fcWbLayers), not on the canvas.
  function showAdd(show) {
    // The #fcWsAdd button is removed: never create it, and delete it if it is on the page.
    var old = document.getElementById('fcWsAdd');
    if (old) old.remove();
    return;
    var b = document.getElementById('fcWsAdd');
    var host = document.getElementById('fcWbLayers');
    if (!show) { if (b) b.remove(); return; }
    if (!host) { if (b) b.remove(); return; }
    if (!b) {
      b = document.createElement('button');
      b.type = 'button';
      b.id = 'fcWsAdd';
      b.textContent = '＋ Add Workbench';
      b.title = 'Open the Workshop to make assets for the app';
      b.onclick = openPanel;
    }
    if (b.parentNode !== host) host.insertBefore(b, host.firstChild);
  }

  function defaultRect() {
    var box = canvasBox();
    var w = Math.min(460, Math.max(MIN_W, box.width - 40));
    var h = Math.min(560, Math.max(MIN_H, box.height - 40));
    return { x: Math.max(8, box.left + (box.width - w) / 2), y: Math.max(8, box.top + (box.height - h) / 2), w: w, h: h };
  }

  function applyRect(p, r) {
    p.style.left = r.x + 'px';
    p.style.top = r.y + 'px';
    p.style.width = r.w + 'px';
    p.style.height = r.h + 'px';
  }

  function clampRect(r) {
    var vw = window.innerWidth, vh = window.innerHeight;
    r.w = Math.max(MIN_W, Math.min(r.w, vw - 16));
    r.h = Math.max(MIN_H, Math.min(r.h, vh - 16));
    r.x = Math.max(8, Math.min(r.x, vw - r.w - 8));
    r.y = Math.max(8, Math.min(r.y, vh - 40));
    return r;
  }

  function openPanel() {
    if (document.getElementById('fcWsPanel')) return;
    ensureStyles();
    var p = document.createElement('div');
    p.id = 'fcWsPanel';
    p.innerHTML =
      '<div id="fcWsHead"><span id="fcWsTitle">⚒ Workshop</span><button type="button" id="fcWsAi" title="Open Claude">AI</button><button type="button" id="fcWsClose" title="Close">×</button></div>' +
      '<div id="fcWsBody">Make the assets for this app here.</div>' +
      '<div id="fcWsGrip" title="Drag to resize"></div>';
    document.body.appendChild(p);
    renderBody();
    var r = clampRect(loadRect() || defaultRect());
    applyRect(p, r);
    showAdd(false);

    document.getElementById('fcWsAi').onclick = function () {
      if (typeof window.toggleGeminiDrawer === 'function') window.toggleGeminiDrawer(true);
    };

    document.getElementById('fcWsClose').onclick = function () {
      p.remove();
      showAdd(true);
    };

    // Move: drag the title bar.
    var head = document.getElementById('fcWsHead');
    head.addEventListener('pointerdown', function (e) {
      if (e.target.id === 'fcWsClose') return;
      var sx = e.clientX, sy = e.clientY, ox = r.x, oy = r.y;
      head.setPointerCapture(e.pointerId);
      function move(ev) {
        r.x = ox + ev.clientX - sx;
        r.y = oy + ev.clientY - sy;
        clampRect(r);
        applyRect(p, r);
      }
      function up() {
        head.removeEventListener('pointermove', move);
        head.removeEventListener('pointerup', up);
        saveRect(r);
      }
      head.addEventListener('pointermove', move);
      head.addEventListener('pointerup', up);
    });

    // Resize: drag the bottom-right grip.
    var grip = document.getElementById('fcWsGrip');
    grip.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      var sx = e.clientX, sy = e.clientY, ow = r.w, oh = r.h;
      grip.setPointerCapture(e.pointerId);
      function size(ev) {
        r.w = ow + ev.clientX - sx;
        r.h = oh + ev.clientY - sy;
        clampRect(r);
        applyRect(p, r);
      }
      function up() {
        grip.removeEventListener('pointermove', size);
        grip.removeEventListener('pointerup', up);
        saveRect(r);
      }
      grip.addEventListener('pointermove', size);
      grip.addEventListener('pointerup', up);
    });
  }

  window.fcWsOpen = function () { openPanel(); };

  function boot() {
    ensureStyles();
    showAdd(!document.getElementById('fcWsPanel'));
    renderTree();
    setInterval(function () {
      renderTree();
      if (loadState().wb.length && !document.getElementById('fcWsPanel')) { renderBody(); openPanel(); }
    }, 1000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
