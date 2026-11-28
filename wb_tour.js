/* Workbench guided tours: the Studio guide (✨) can light up exactly what to click, step by step, and move on as the user clicks through. */
(function () {
  'use strict';
  if (window.fcWbTour) return;
  var Q = function (s) { return function () { return document.querySelector(s); }; };
  var T = {};
  function add(id, label, fn) { T[id] = { label: label, find: typeof fn === 'string' ? Q(fn) : fn }; }
  // bottom tool bar
  add('tool.move', 'Move tool (V) on the bottom bar', '#fcWbTools [data-fam="move"]'); add('tool.move.menu', 'arrow next to the Move tool (Move / Scale)', '#fcWbTools [data-car="move"]');
  add('tool.frame', 'Frame tool (F) on the bottom bar', '#fcWbTools [data-fam="frame"]'); add('tool.frame.menu', 'arrow next to the Frame tool (Frame / Section / Slice)', '#fcWbTools [data-car="frame"]');
  add('tool.shape', 'Shape tool (R) on the bottom bar', '#fcWbTools [data-fam="shape"]'); add('tool.shape.menu', 'arrow next to the Shape tool (Rectangle, Line, Arrow, Ellipse, Polygon, Star, Image)', '#fcWbTools [data-car="shape"]');
  add('tool.pen', 'Pen tool (P) on the bottom bar', '#fcWbTools [data-fam="pen"]'); add('tool.pen.menu', 'arrow next to the Pen tool (Pen / Pencil)', '#fcWbTools [data-car="pen"]');
  add('tool.text', 'Text tool (T) on the bottom bar', '#fcWbTools [data-tool="text"]'); add('tool.comment', 'Comment tool (C) on the bottom bar', '#fcWbTools [data-tool="comment"]');
  add('actions', 'lightning Actions button (search commands) on the bottom bar', '#fcWbTools [data-act="actions"]');
  add('mode.draw', 'Draw (pencil) mode button on the bottom bar', '#fcWbTools [data-mode="draw"]'); add('mode.design', 'Design (#) mode button on the bottom bar', '#fcWbTools [data-mode="design"]');
  add('mode.prototype', 'Prototype (arrow) mode button: click a layer then the layer it should link to', '#fcWbTools [data-mode="prototype"]'); add('mode.dev', 'Dev mode (</>) button: jumps to the Code section', '#fcWbTools [data-mode="dev"]');
  add('parent', 'Parent button on the bottom bar (selects the parent layer)', '#fcWbTools [data-misc="parent"]'); add('help', 'sparkle Studio guide button on the bottom bar', '#fcWbTools [data-act="help"]');
  ['frame:Frame', 'section:Section', 'slice:Slice', 'rectangle:Rectangle', 'line:Line', 'arrow:Arrow', 'ellipse:Ellipse', 'polygon:Polygon', 'star:Star', 'image:Image', 'pen:Pen', 'pencil:Pencil', 'move:Move', 'scale:Scale'].forEach(function (x) { var p = x.split(':'); add('menu.' + p[0], p[1] + ' entry in the tool menu that just opened', '#fcWbMenu [data-pick="' + p[0] + '"]'); });
  // left panel
  add('tab.workbench', 'Workbench tab at the bottom of the left panel', '#leftTabBar .tb[data-t="unsynced"]'); add('tab.layertree', 'Layer Tree tab at the bottom of the left panel (leaves the Workbench)', '#leftTabBar .tb[data-t="layers"]'); add('tab.context', 'Context tab at the bottom of the left panel', '#leftTabBar .tb[data-t="context"]');
  add('view.layers', 'Layers tab at the top of the Workbench panel', '#fcWbViews [data-view="layers"]'); add('view.assets', 'Assets tab at the top of the Workbench panel', '#fcWbViews [data-view="assets"]'); add('view.variables', 'Variables tab at the top of the Workbench panel', '#fcWbViews [data-view="vars"]'); add('view.copies', 'Copies tab at the top of the Workbench panel (stage copies and new layers)', '#fcWbViews [data-view="copies"]');
  add('layers.search', 'Search box in the Layers list', '#wblQ'); add('layers.list', 'layer list in the Workbench panel', '#fcWbLayers');
  add('ai.generate', 'sparkle Create with AI button in the Workbench panel header', '.uns-aigen'); add('copy.context', 'Copy context button in the Workbench panel header', '.uns-copyctx'); add('staging', 'Staging button in the left panel footer', '#fcStagingBtn');
  add('stage.button', 'a Stage button (hover a top-level layer row, or open the Copies tab)', function () { return document.querySelector('#fcWbStrip .stg') || document.querySelector('#fcWbLayers .wbl-row .stg'); });
  add('staging.syncall', 'Sync all staged button inside the Staging view', '#fcWbStaging .stg-all');
  add('assets.newstyle', 'New style buttons (+ Colour / + Text / + Effect) in the Assets tab', '#fcWbAssets .wbs-add'); add('vars.newcollection', '+ Collection button in the Variables tab', '#fcWbVars [data-newcol]');
  // right panel
  var I = '#fcWbInsp ';
  add('insp.name', 'layer name field at the top of the right panel', I + '#wbiName'); add('insp.component', 'create component button next to the layer name', I + '[data-comp="create"]'); add('insp.variant', 'add variant button next to the layer name', I + '[data-comp="variant"]');
  add('insp.align', 'alignment buttons in the right panel', function () { var b = document.querySelector(I + '[data-al="left"]'); return b && b.closest('.row'); });
  ['left', 'hcenter', 'right', 'top', 'vcenter', 'bottom'].forEach(function (m) { add('insp.align.' + m, 'align ' + m + ' button in the right panel', I + '[data-al="' + m + '"]'); });
  add('insp.x', 'X position field', I + '#wbiX'); add('insp.y', 'Y position field', I + '#wbiY'); add('insp.rotation', 'rotation field', I + '#wbiRot'); add('insp.constraints', 'constraints dropdowns', I + '#wbiCH');
  add('insp.width', 'W (width) field', I + '#wbiW'); add('insp.height', 'H (height) field', I + '#wbiH'); add('insp.size.h', 'width sizing dropdown (fixed / hug / fill)', I + '#wbiSH'); add('insp.size.v', 'height sizing dropdown (fixed / hug / fill)', I + '#wbiSV');
  add('insp.autolayout', 'Auto layout None / Row / Column switch', I + '#wbiDir'); add('insp.autolayout.row', 'Auto layout Row button', I + '[data-dir="horizontal"]'); add('insp.autolayout.column', 'Auto layout Column button', I + '[data-dir="vertical"]');
  add('insp.gap', 'Auto layout gap field', I + '#wbiGap'); add('insp.padding', 'Auto layout padding field', I + '#wbiPad'); add('insp.opacity', 'opacity field', I + '#wbiOp'); add('insp.radius', 'corner radius field', I + '#wbiRad');
  add('insp.fill.add', 'plus button of the Fill section', I + '[data-addfill]'); add('insp.fill.link', 'Link dropdown of the Fill section (variables and styles)', I + '#wbiLink'); add('insp.stroke.add', 'plus button of the Stroke section', I + '[data-addstroke]'); add('insp.effects.add', 'plus button of the Effects section', I + '[data-addfx]');
  add('insp.export', 'Export button at the bottom of the right panel', I + '[data-export]'); add('insp.code', 'Code section of the right panel', I + '#wbiCode');
  add('insp.distribute.h', 'Distribute horizontal button (with 3+ layers selected)', I + '[data-dist="h"]'); add('insp.group', 'Group button (with several layers selected)', I + '[data-mcmd="group"]');
  // canvas
  function nodeRect(n) {
    var img = document.getElementById('canvasImg'); if (!n || !n.absoluteBounds || !img || !img.naturalWidth || typeof window.getActiveBounds !== 'function') return null;
    var r = img.getBoundingClientRect(), cb = window.getActiveBounds(), b = n.absoluteBounds; if (!cb || !cb.width) return null;
    var x = r.left + (b.x - cb.minX) / cb.width * r.width, y = r.top + (b.y - cb.minY) / cb.height * r.height;
    return { left: x, top: y, width: b.width / cb.width * r.width, height: b.height / cb.height * r.height, right: x + b.width / cb.width * r.width, bottom: y + b.height / cb.height * r.height, virtual: true };
  }
  add('canvas.selected', 'the layer that is currently selected on the canvas', function () { var n = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null; return n && Number(n.id) !== Number(window.__fcWbSectionId) ? nodeRect(n) : null; });
  add('canvas.workbench', 'the Workbench canvas area', function () { var n = (typeof isolatedRootNode !== 'undefined') ? isolatedRootNode : null; return n ? nodeRect(n) : null; });
  add('canvas.resize.se', 'bottom-right resize handle of the selected layer', '#fcWbRz [data-dir="se"]'); add('canvas.stretch.grip', 'bottom-right grip that stretches the Workbench itself', '#fcWbResize [data-h="se"]');

  var S = { steps: [], i: 0, ring: null, bub: null, pill: null, raf: 0, wait: 0, since: 0, advanceT: 0 };
  function rectOf(id) {
    var d = T[id]; if (!d) return null; var el; try { el = d.find(); } catch (_) { el = null; } if (!el) return null;
    if (el.virtual) return { rect: el, el: null };
    var r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return null; var cs = getComputedStyle(el); if (cs.display === 'none' || cs.visibility === 'hidden') return null;
    return { rect: r, el: el };
  }
  function css() {
    if (document.getElementById('fcTourCss')) return; var c = document.createElement('style'); c.id = 'fcTourCss';
    c.textContent = '@keyframes fcTourPulse{0%,100%{box-shadow:0 0 0 100vmax rgba(5,8,15,.5),0 0 0 3px #facc15,0 0 22px 6px rgba(250,204,21,.55)}50%{box-shadow:0 0 0 100vmax rgba(5,8,15,.5),0 0 0 3px #fde047,0 0 34px 12px rgba(250,204,21,.85)}}' +
      '#fcTourRing{position:fixed;z-index:10080;pointer-events:none;border-radius:10px;animation:fcTourPulse 1.4s ease-in-out infinite;transition:left .25s,top .25s,width .25s,height .25s;display:none;}' +
      '#fcTourBub{position:fixed;z-index:10082;width:290px;max-width:calc(100vw - 20px);padding:12px 14px;border-radius:14px;background:#18181b;border:1px solid #facc15;box-shadow:0 18px 48px rgba(0,0,0,.7);color:#f4f4f5;font:500 13px/1.45 Inter,system-ui,sans-serif;display:none;}' +
      '#fcTourBub .n{font:700 10.5px "JetBrains Mono",monospace;color:#facc15;letter-spacing:.06em;margin-bottom:4px;text-transform:uppercase;}#fcTourBub .t{font-size:13.5px;font-weight:600;}#fcTourBub .w{margin-top:6px;color:#a1a1aa;font-size:11.5px;}' +
      '#fcTourBub .b{display:flex;gap:6px;margin-top:10px;justify-content:flex-end;}#fcTourBub button{height:26px;padding:0 11px;border-radius:7px;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.06);color:#e4e4e7;cursor:pointer;font:600 11.5px Inter,sans-serif;}#fcTourBub button.p{background:#facc15;border-color:#facc15;color:#1a1500;}' +
      '#fcTourPill{position:fixed;z-index:10079;left:50%;top:12px;transform:translateX(-50%);display:none;align-items:center;gap:10px;padding:6px 8px 6px 14px;border-radius:999px;background:#18181b;border:1px solid #facc15;color:#fde68a;font:700 11.5px Inter,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.6);}#fcTourPill button{height:22px;padding:0 10px;border-radius:999px;border:0;background:#facc15;color:#1a1500;font:700 11px Inter,sans-serif;cursor:pointer;}';
    document.head.appendChild(c);
  }
  function build() {
    css(); if (S.ring) return;
    S.ring = document.createElement('div'); S.ring.id = 'fcTourRing'; document.body.appendChild(S.ring);
    S.bub = document.createElement('div'); S.bub.id = 'fcTourBub'; document.body.appendChild(S.bub);
    S.pill = document.createElement('div'); S.pill.id = 'fcTourPill'; document.body.appendChild(S.pill);
    ['mousedown', 'click'].forEach(function (ev) { S.bub.addEventListener(ev, function (e) { e.stopPropagation(); }); S.pill.addEventListener(ev, function (e) { e.stopPropagation(); }); });
    S.bub.addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('button'); if (!b) return; if (b.hasAttribute('data-next')) goto(S.i + 1); else if (b.hasAttribute('data-back')) goto(S.i - 1); else if (b.hasAttribute('data-stop')) stop(); });
    S.pill.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('[data-stop]')) stop(); });
  }
  function place(rect) {
    var ring = S.ring, bub = S.bub, pad = 6;
    if (rect) { ring.style.display = 'block'; ring.style.left = (rect.left - pad) + 'px'; ring.style.top = (rect.top - pad) + 'px'; ring.style.width = (rect.width + pad * 2) + 'px'; ring.style.height = (rect.height + pad * 2) + 'px'; }
    else ring.style.display = 'none';
    var bw = bub.offsetWidth || 290, bh = bub.offsetHeight || 120, vw = window.innerWidth, vh = window.innerHeight, x, y;
    if (!rect) { x = vw / 2 - bw / 2; y = vh / 2 - bh / 2; }
    else {
      var below = rect.bottom + 16, above = rect.top - bh - 16, right = rect.right + 16, left = rect.left - bw - 16;
      if (below + bh < vh - 8) { y = below; x = rect.left + rect.width / 2 - bw / 2; }
      else if (above > 8) { y = above; x = rect.left + rect.width / 2 - bw / 2; }
      else if (right + bw < vw - 8) { x = right; y = rect.top; } else { x = Math.max(8, left); y = rect.top; }
    }
    bub.style.left = Math.max(8, Math.min(vw - bw - 8, x)) + 'px'; bub.style.top = Math.max(8, Math.min(vh - bh - 8, y)) + 'px';
  }
  function render() {
    var st = S.steps[S.i]; if (!st) return;
    var hit = rectOf(st.target), waiting = !hit && (Date.now() - S.since) < 5000;
    S.bub.style.display = 'block';
    var sig = S.i + ':' + (hit ? 1 : 0) + ':' + (waiting ? 1 : 0);
    if (S.sig !== sig) {
      S.sig = sig;
      S.bub.innerHTML = '<div class="n">Step ' + (S.i + 1) + ' of ' + S.steps.length + '</div><div class="t">' + String(st.text || '').replace(/[<>&]/g, function (c) { return { '<': '&lt;', '>': '&gt;', '&': '&amp;' }[c]; }) + '</div>' + (waiting ? '<div class="w">Looking for it\u2026</div>' : (hit ? '' : '<div class="w">' + (T[st.target] ? 'It is not on screen right now. Do the step, then press Next.' : 'Follow the instruction, then press Next.') + '</div>')) +
        '<div class="b">' + (S.i > 0 ? '<button data-back>Back</button>' : '') + '<button data-stop>Stop</button><button class="p" data-next>' + (S.i === S.steps.length - 1 ? 'Finish' : 'Next') + '</button></div>';
    }
    place(hit ? hit.rect : null);
    S.pill.style.display = 'flex'; S.pill.innerHTML = '<span>Guiding \u2014 step ' + (S.i + 1) + ' of ' + S.steps.length + '</span><button data-stop>Stop</button>';
  }
  function loop() { if (!S.steps.length) return; try { render(); } catch (_) { } S.raf = requestAnimationFrame(loop); }
  function goto(i) {
    if (i >= S.steps.length) { stop(true); return; } if (i < 0) i = 0;
    S.i = i; S.since = Date.now(); S.sig = '';
  }
  function stop(done) {
    S.steps = []; cancelAnimationFrame(S.raf); S.raf = 0;
    [S.ring, S.bub, S.pill].forEach(function (e) { if (e) e.style.display = 'none'; });
    try { if (done && typeof showStudioToast === 'function') showStudioToast('\u2713 That\u2019s it! Ask the guide again any time.', 'success'); } catch (_) { }
  }
  // the user clicks the highlighted thing: let the click happen, then move to the next step
  document.addEventListener('click', function (e) {
    if (!S.steps.length) return; var st = S.steps[S.i]; if (!st || (st.action || 'click') !== 'click') return;
    if (e.target.closest && e.target.closest('#fcTourBub, #fcTourPill')) return;
    var hit = rectOf(st.target); if (!hit) return;
    var inside = hit.el ? (hit.el === e.target || (hit.el.contains && hit.el.contains(e.target))) : (e.clientX >= hit.rect.left && e.clientX <= hit.rect.right && e.clientY >= hit.rect.top && e.clientY <= hit.rect.bottom);
    if (inside) { var idx = S.i; clearTimeout(S.advanceT); S.advanceT = setTimeout(function () { if (S.i === idx && S.steps.length) goto(idx + 1); }, 450); }
  }, true);
  document.addEventListener('change', function (e) {                            // "type" steps: move on when the highlighted field is changed
    if (!S.steps.length) return; var st = S.steps[S.i]; if (!st || st.action !== 'type') return; var hit = rectOf(st.target); if (!hit || !hit.el) return;
    if (hit.el === e.target || (hit.el.contains && hit.el.contains(e.target))) { var idx = S.i; setTimeout(function () { if (S.i === idx && S.steps.length) goto(idx + 1); }, 450); }
  }, true);
  document.addEventListener('keydown', function (e) { if (S.steps.length && e.key === 'Escape') stop(); }, true);
  window.fcWbTour = {
    targets: function () { return Object.keys(T).map(function (k) { return { id: k, label: T[k].label }; }); },
    start: function (steps) {
      var clean = (steps || []).filter(function (s) { return s && s.text; }).slice(0, 10).map(function (s) { return { target: String(s.target || ''), text: String(s.text).slice(0, 160), action: ['click', 'type', 'see'].indexOf(s.action) >= 0 ? s.action : 'click' }; });
      if (!clean.length) return false; build(); S.steps = clean; S.i = 0; S.since = Date.now(); S.sig = ''; cancelAnimationFrame(S.raf); loop(); return true;
    },
    stop: stop, active: function () { return S.steps.length > 0; }
  };
})();
