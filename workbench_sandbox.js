/* Workbench sandbox (v1) — click a Workbench item to get an editable COPY parked far to the right on the same canvas.
   Edit the copy freely (selection, Props, Layer Tree all work), then press "Sync changes" to write it back to the original in place. */
(function () {
  if (window.__fcWbSandboxV1) return;
  window.__fcWbSandboxV1 = true;

  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : 'expo-ui';
  if (APP === 'hextech-shield-tv') APP = 'hextech-shield-tv-dev';
  var PORT = Number(location.port) || 8445;
  var BASE = location.protocol + '//' + location.hostname + ':' + (location.protocol === 'http:' ? (window.FC_PROXY_HTTP_PORT || 8082) : (window.FC_PROXY_HTTPS_PORT || 8445));

  var S = { sandboxes: {}, creations: {}, tool: 'move', busy: false, sig: '', opening: {}, chrome: {}, copyTrees: {}, stagingOpen: false, stgSig: '' };

  function toast(msg, kind) { try { if (typeof showStudioToast === 'function') showStudioToast(msg, kind || 'info'); } catch (_) { } }
  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  // apply any server response that carries Workbench state (sandboxes, section id, scaffolding ids, item list)
  function applyWbResponse(data) {
    if (!data) return;
    if (data.sandboxes) S.sandboxes = data.sandboxes;
    if (data.creations) S.creations = data.creations;
    if (typeof data.sectionId === 'number') S.sectionId = data.sectionId;
    if (typeof data.sectionPage === 'string') S.sectionPage = data.sectionPage;
    if (typeof data.sectionTitleId === 'number') S.sectionTitleId = data.sectionTitleId;
    if (data.sandboxes || typeof data.sectionId === 'number') {
      var chromeIds = {};
      if (S.sectionId) chromeIds[String(S.sectionId)] = 1;
      if (S.sectionTitleId) chromeIds[String(S.sectionTitleId)] = 1;
      Object.keys(S.sandboxes || {}).forEach(function (k) { var c = S.sandboxes[k] && S.sandboxes[k].captionId; if (c) chromeIds[String(c)] = 1; });
      S.chrome = chromeIds;
    }
    if (Array.isArray(data.workbenchItems) && typeof window.updateUnsyncedBaselineMeta === 'function') { try { window.updateUnsyncedBaselineMeta(data); } catch (_) { } }
  }
  window.fcWorkbenchRefresh = function (d) {
    if (d && (d.sandboxes || typeof d.sectionId === 'number')) { applyWbResponse(d); try { updateCopyIds(); render(); } catch (_) { } }
    else { loadState(); }
  };

  async function api(op, extra) {
    var res = await fetch(BASE + '/api/proto/mutate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ appId: APP, studioPort: PORT, op: op }, extra || {}))
    });
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok || data.ok === false && !data.errors) throw new Error(data.error || ('HTTP ' + res.status));
    applyWbResponse(data);
    return data;
  }

  function nodeName(id) {
    try {
      var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
      var n = (typeof findNodeById === 'function') ? findNodeById(tree, Number(id)) : null;
      if (!n) { var c = (window.__fcWbNodeCache || {})[id]; n = c && c.node; }
      return n ? String(n.name || ('#' + id)).replace(/^WB\s*·\s*/, '') : ('#' + id);
    } catch (_) { return '#' + id; }
  }
  // Show a copy ALONE on a clean canvas: use the studio's Isolate mode on the copy's root (Full Page / ← leaves it).
  async function showCopy(rootId, selectId) {
    rootId = Number(rootId);
    selectId = Number(selectId) || rootId;
    var sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
    // Already inside the Workbench: choosing an asset in the panel just SELECTS it on the Workbench canvas (never leaves the Workbench)
    try {
      var isoNow = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? Number(isolatedRootNode.id) : 0;
      if (isoNow && S.sectionId && isoNow === Number(S.sectionId)) {
        if (typeof selectLayer === 'function') await selectLayer(selectId, false);
        return;
      }
    } catch (_) { }
    try {
      // 1) make sure the copy's root is the base of the isolation stack
      var base = wbBase();
      var rootIsBase = base >= 0 && Number(isolationStack[base].nodeId) === rootId;
      if (!rootIsBase) {
        hardExit();                                   // leave whatever was isolated before (this is a deliberate jump, not "Full Page")
        if (typeof pollState === 'function') await pollState(true);
        await sleep(200);
        if (typeof isolateNodeById === 'function') await isolateNodeById(rootId); else { goTo(rootId); return; }
        base = wbBase();
        if (base < 0) base = 0;
      }
      if (selectId === rootId) { if (isolationStack.length - 1 > base) window.jumpToIsolationLevel(base); return; }   // top row = back to the item's top layer

      // 2) show ONLY the asset you picked: isolate it (through its ancestors, so ← walks back up one level at a time).
      //    Isolate mode draws just that layer, so its parent and siblings are not on the canvas at all.
      var rootNode = isolationStack[base] && isolationStack[base].node;
      var chain = (rootNode && typeof findNodeChainById === 'function') ? findNodeChainById([rootNode], selectId) : null;
      if (!chain || !chain.length) { await sleep(350); goTo(selectId); return; }
      var common = 0;                                  // how much of the chain is already on the isolation stack
      for (var i = 0; i < chain.length && base + i < isolationStack.length; i++) {
        if (Number(isolationStack[base + i].nodeId) === Number(chain[i].id)) common = i + 1; else break;
      }
      if (isolationStack.length - 1 > base + common - 1) window.jumpToIsolationLevel(base + common - 1);   // step back up to the shared ancestor
      for (var k = common; k < chain.length; k++) {
        await sleep(120);
        if (typeof isolateNodeById === 'function') await isolateNodeById(Number(chain[k].id));
      }
    } catch (_) { goTo(selectId || rootId); }
  }
  // a deliberate full exit of whatever is isolated (the Workbench's own rules are bypassed on purpose)
  function hardExit() {
    var was = allowExit; allowExit = true;
    try {
      var fn = (orig && orig.exitAllIsolations) || window.exitAllIsolations;
      if (typeof isolationStack !== 'undefined' && isolationStack.length && typeof fn === 'function') fn();
    } catch (_) { }
    allowExit = was;
  }
  function goTo(id) { try { if (typeof selectLayer === 'function') return selectLayer(Number(id), true); } catch (_) { } }
  function refreshUi() {
    try { if (typeof pollState === 'function') pollState(true); } catch (_) { }
    try { if (typeof window.refreshLeftLayerTreeNow === 'function') window.refreshLeftLayerTreeNow(true); } catch (_) { }
    try { if (typeof window.__fcRenderWorkbenchNow === 'function') window.__fcRenderWorkbenchNow(); } catch (_) { }
  }

  async function openCopy(origId) {
    var out = await api('workbench_open', { nodeId: Number(origId) });
    refreshUi();
    return out;
  }
  async function syncCopy(copyId) {
    if (S.busy) return;
    S.busy = true; render();
    try {
      var out = await api('workbench_sync', { copyId: Number(copyId) });
      if (out.unsynced && typeof window.updateUnsyncedBaselineMeta === 'function') { try { window.updateUnsyncedBaselineMeta(out.unsynced); } catch (_) { } }
      refreshUi();
      var bits = [out.updated + ' updated', out.added + ' added', out.deleted + ' removed'];
      if (out.errors && out.errors.length) toast('Synced with ' + out.errors.length + ' failed step(s): ' + bits.join(' · '), 'amber');
      else toast('✓ Synced "' + nodeName(out.origRoot) + '" — ' + bits.join(' · '), 'success');
    } catch (err) {
      toast('✕ Sync failed: ' + String((err && err.message) || err).slice(0, 160), 'error');
    } finally { S.busy = false; render(); }
  }
  async function discardCopy(copyId) {
    if (S.busy) return;
    if (!window.confirm('Discard this Workbench copy and all edits made to it? The original is not touched.')) return;
    S.busy = true; render();
    try { await api('workbench_discard', { copyId: Number(copyId) }); refreshUi(); toast('Workbench copy discarded', 'info'); }
    catch (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 160), 'error'); }
    finally { S.busy = false; render(); }
  }

  // ---- row click: open (or reuse) the sandbox copy of the row's top-level Workbench asset and zoom to it ----
  function topRowOf(row) {
    var node = row.closest('.ls-tree-node');
    var top = node, cur = node;
    while (cur && cur.parentElement && !cur.parentElement.classList.contains('uns-body')) {
      cur = cur.parentElement.closest ? cur.parentElement.closest('.ls-tree-node') : null;
      if (cur) top = cur;
    }
    return top ? top.querySelector(':scope > .layer-item') : row;
  }
  // the sandbox copy that CONTAINS this layer (the copy root itself or any layer inside it), if any
  function sandboxContaining(id) {
    id = Number(id);
    for (var k in S.sandboxes) {
      if (Number(k) === id) return { copyId: Number(k), map: S.sandboxes[k].map || {} };
      var m = S.sandboxes[k].map || {};
      for (var o in m) if (Number(m[o]) === id) return { copyId: Number(k), map: m };
    }
    return null;
  }
  function sandboxFor(origRoot) {
    for (var k in S.sandboxes) if (Number(S.sandboxes[k].origRoot) === Number(origRoot)) return { copyId: Number(k), map: S.sandboxes[k].map || {} };
    return null;
  }
  document.addEventListener('click', async function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var rm = t.closest('#leftUnsyncedSection .uns-rm');
    if (rm) { ev.preventDefault(); ev.stopImmediatePropagation(); removeItem(Number(rm.getAttribute('data-rm'))); return; }
    if (t.closest('#leftUnsyncedSection [data-toggle-id]')) return; // chevrons keep their normal expand/collapse
    var row = t.closest('#leftUnsyncedSection .layer-item[data-node-id]');
    if (!row || ev.altKey) return;
    var uid = Number(row.getAttribute('data-node-id') || 0);
    if (!uid) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    var top = topRowOf(row);
    var rootUid = Number((top && top.getAttribute('data-node-id')) || uid);
    try {
      // a row that is already INSIDE a sandbox copy: just navigate within that copy, never copy it again
      var inside = sandboxContaining(rootUid) || sandboxContaining(uid);
      if (inside) { await showCopy(inside.copyId, uid === rootUid ? inside.copyId : uid); render(); return; }
      var sbx = sandboxFor(rootUid);
      if (!sbx) {
        // one open per asset at a time: rapid taps share the same request instead of each creating a copy
        var pend = S.opening[rootUid] || (S.opening[rootUid] = openCopy(rootUid).then(function (o) { delete S.opening[rootUid]; return o; }, function (e) { delete S.opening[rootUid]; throw e; }));
        var out = await pend;
        sbx = { copyId: out.copyId, map: out.map || ((S.sandboxes[String(out.copyId)] || {}).map) || {} };
      }
      var target = uid === rootUid ? sbx.copyId : (sbx.map[String(uid)] || sbx.copyId);
      await showCopy(sbx.copyId, target);
      render();
    } catch (err) {
      toast('✕ ' + String((err && err.message) || err).slice(0, 160), 'error');
    }
  }, true);

  async function removeItem(origId) {
    var sbx = sandboxFor(origId);
    if (sbx && !window.confirm('This asset has a sandbox copy. Remove it from the Workbench and delete the copy? (The original is untouched.)')) return;
    try {
      if (sbx) await api('workbench_discard', { copyId: sbx.copyId });
      var out = await api('workbench_items', { action: 'remove', nodeId: Number(origId) });
      if (out && typeof window.updateUnsyncedBaselineMeta === 'function') window.updateUnsyncedBaselineMeta(out);
      refreshUi();
    } catch (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 160), 'error'); }
  }

  // expanding/collapsing a Workbench row should repaint the Workbench list too
  (function () {
    var orig = window.toggleMainLayerFold;
    if (typeof orig !== 'function' || orig.__wbWrapped) return;
    var w = async function () {
      var r = await orig.apply(this, arguments);
      try { if (typeof window.__fcRenderWorkbenchNow === 'function') window.__fcRenderWorkbenchNow(); } catch (_) { }
      return r;
    };
    w.__wbWrapped = true;
    window.toggleMainLayerFold = w;
  })();

  // ---- strip above the Workbench list: one row per open copy ----
  var css = document.createElement('style');
  css.textContent =
    '#fcWbStrip{display:none;flex-direction:column;gap:2px;padding:8px 10px 2px;background:#0d1017;flex-shrink:0;}' +
    '#fcWbStrip.has{display:flex;}' +
    '#fcWbStrip .wbs-t{font-size:10px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#64748b;padding:0 4px 4px;}' +
    '#fcWbStrip .wbs-row{display:flex;align-items:center;gap:6px;padding:6px 8px;border-radius:8px;border:1px solid rgba(129,140,248,.35);background:rgba(99,102,241,.14);box-shadow:inset 2px 0 0 #818cf8;}' +
    '#fcWbStrip .wbs-nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;font-weight:500;color:#f1f5f9;cursor:pointer;}' +
    '#fcWbStrip .wbs-nm:hover{color:#fff;}' +
    '#fcWbStrip button{flex-shrink:0;height:22px;padding:0 8px;border-radius:5px;border:1px solid transparent;background:rgba(255,255,255,.05);color:#94a3b8;font-size:10.5px;font-weight:600;cursor:pointer;transition:background .12s ease,color .12s ease,border-color .12s ease;}' +
    '#fcWbStrip button:hover{background:rgba(255,255,255,.1);color:#e2e8f0;}' +
    '#fcWbStrip button.sync{background:rgba(52,211,153,.11);border-color:rgba(52,211,153,.25);color:#6ee7b7;}' +
    '#fcWbStrip button.sync:hover{background:rgba(52,211,153,.22);}' +
    '#fcWbStrip button.del:hover{background:rgba(248,113,113,.14);color:#fca5a5;}' +
    '#fcWbStrip button[disabled]{opacity:.5;cursor:default;}';
  document.head.appendChild(css);

  function render() {
    var sec = document.getElementById('leftUnsyncedSection');
    if (!sec) return;
    var strip = document.getElementById('fcWbStrip');
    if (!strip) {
      strip = document.createElement('div');
      strip.id = 'fcWbStrip';
      var hdr = sec.querySelector('.uns-hdr');
      if (hdr && hdr.nextSibling) sec.insertBefore(strip, hdr.nextSibling); else sec.appendChild(strip);
      strip.addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('[data-act]');
        if (!b || b.disabled) return;
        e.stopPropagation();
        var id = b.getAttribute('data-id');
        var act = b.getAttribute('data-act');
        if (act === 'toggle') { S.stripOpen = !S.stripOpen; try { localStorage.setItem('fcWbStripOpen', S.stripOpen ? '1' : '0'); } catch (_) { } S.sig = ''; render(); }
        else if (act === 'stage') toggleStage(id); else if (act === 'discard') discardCopy(id); else if (act === 'go') showCopy(id, id);
      });
      strip.addEventListener('change', function (e) { var sel = e.target; if (!sel || !sel.getAttribute || !sel.getAttribute('data-dest')) return; var cid = sel.getAttribute('data-dest'), dest = Number(sel.value) || 0; if (S.creations[cid]) S.creations[cid].dest = dest; api('wb_tool', { action: 'setdest', id: Number(cid), dest: dest }).then(function () { toast(dest ? 'It will be added inside that screen when you sync.' : 'It will be added to the right of the screens when you sync.', 'info'); }).catch(function (err) { toast('\u2715 ' + String((err && err.message) || err).slice(0, 120), 'error'); }); });
    }
    S.stripOpen = true;                                   // the "Copies" tab is the toggle now
    if (S.screens === undefined && !S.screensBusy) { S.screensBusy = true; api('wb_tool', { action: 'screens' }).then(function (d) { S.screens = (d && d.screens) || []; S.sig = ''; render(); }).catch(function () { S.screens = []; }).then(function () { S.screensBusy = false; }); }
    var ids = Object.keys(S.sandboxes).concat(Object.keys(S.creations || {}));
    var sig = (S.stripOpen ? 1 : 0) + '#' + ids.map(function (k) { return k + ':' + labelOf(k) + ':' + (entOf(k).staged ? 1 : 0); }).join('|') + '|' + (S.busy ? 1 : 0) + '|' + (S.screens || []).length + '|' + ids.map(function (k) { return (S.creations[k] || {}).dest || 0; }).join(',');
    if (sig === S.sig) return;
    S.sig = sig;
    strip.classList.toggle('has', ids.length > 0);
    var nStaged = ids.filter(function (k) { return entOf(k).staged; }).length;
    strip.innerHTML = ids.length ? ('<div class="wbs-t" style="cursor:default">Queue a copy or new layer to sync it into the wireframe</div></div>' + (!S.stripOpen ? '' : ids.map(function (k) {
      var dis = S.busy ? ' disabled' : '';
      var isCopy = Boolean(S.sandboxes[k]);
      return '<div class="wbs-row"><span class="wbs-nm" data-act="go" data-id="' + k + '" title="' + (isCopy ? 'Show this copy on its own clean canvas' : 'A layer you built in the Workbench') + '">' + (isCopy ? '⚒ ' : '✚ ') + esc(labelOf(k)) + '</span>' +
        '<button type="button" class="stg' + (entOf(k).staged ? ' on' : '') + '" data-act="stage" data-id="' + k + '"' + dis + ' title="' + (entOf(k).staged ? 'Staged: it will be pushed into the wireframe from Staging. Click to unstage.' : 'Stage this copy: add it to the group you plan to push into the wireframe') + '">' + (entOf(k).staged ? '✓ Staged' : '＋ Stage') + '</button>' +
        '<button type="button" class="del" data-act="discard" data-id="' + k + '"' + dis + ' title="Throw this copy away (the original is untouched)">✕</button>' +
        (isCopy ? '' : '<select class="wbs-dest" data-dest="' + k + '" title="Where this new layer goes when you sync it"><option value="0">\u2192 Right of the screens</option>' + (S.screens || []).map(function (sc) { return '<option value="' + sc.id + '"' + (Number((S.creations[k] || {}).dest) === Number(sc.id) ? ' selected' : '') + '>\u2192 into ' + esc(String(sc.name).slice(0, 34)) + '</option>'; }).join('') + '</select>') +
        '</div>';
    }).join(''))) : '';
  }

  // =====================  STAGING  =====================
  // The group of copies you plan to push into the wireframe. Stage a copy when it's ready, then sync them all from here.
  function stagedIds() { return Object.keys(S.sandboxes).concat(Object.keys(S.creations || {})).filter(function (k) { var e = S.sandboxes[k] || (S.creations || {})[k]; return e && e.staged; }); }
  function entOf(id) { return S.sandboxes[id] || (S.creations || {})[id] || null; }
  function labelOf(k) { return S.sandboxes[k] ? nodeName(S.sandboxes[k].origRoot) : ((S.creations[k] && S.creations[k].name) || nodeName(k)); }
  async function toggleStage(id) {
    var ent = entOf(id); if (!ent) return;
    var want = !ent.staged;
    ent.staged = want; S.sig = ''; S.stgSig = ''; render(); renderStaging();               // instant feedback
    try { await api('workbench_stage', { copyId: Number(id), staged: want }); }
    catch (err) { ent.staged = !want; toast('✕ ' + String((err && err.message) || err).slice(0, 140), 'error'); }
    S.sig = ''; S.stgSig = ''; render(); renderStaging();
  }
  async function syncAllStaged() {
    var ids = stagedIds();
    if (!ids.length || S.busy) return;
    var upd = 0, add = 0, del = 0, bad = 0;
    for (var i = 0; i < ids.length; i++) {
      S.busy = true; S.sig = ''; S.stgSig = ''; render();
      try {
        var out = await api(S.creations[ids[i]] ? 'workbench_sync_creation' : 'workbench_sync', { copyId: Number(ids[i]) });
        upd += out.updated || 0; add += out.added || 0; del += out.deleted || 0; bad += (out.errors || []).length;
        if (out.unsynced && typeof window.updateUnsyncedBaselineMeta === 'function') { try { window.updateUnsyncedBaselineMeta(out.unsynced); } catch (_) { } }
      } catch (err) { bad++; toast('✕ Sync failed: ' + String((err && err.message) || err).slice(0, 120), 'error'); }
    }
    S.busy = false; S.sig = ''; S.stgSig = ''; refreshUi(); render();
    toast((bad ? 'Synced with ' + bad + ' failed step(s): ' : '✓ Staged copies synced into the wireframe: ') + upd + ' updated · ' + add + ' added · ' + del + ' removed', bad ? 'amber' : 'success');
  }
  function renderStaging() {
    var sec = document.getElementById('leftUnsyncedSection');
    if (!sec) return;
    sec.classList.toggle('wb-staging', S.stagingOpen);
    var btn = document.getElementById('fcStagingBtn');
    var ids = stagedIds();
    if (btn) { btn.classList.toggle('on', S.stagingOpen); var nEl = btn.querySelector('.n'); if (nEl && nEl.textContent !== String(ids.length)) nEl.textContent = String(ids.length); btn.classList.toggle('has', ids.length > 0); }
    var view = document.getElementById('fcWbStaging');
    if (!view) {
      view = document.createElement('div'); view.id = 'fcWbStaging';
      var hdr = sec.querySelector('.uns-hdr');
      if (hdr && hdr.nextSibling) sec.insertBefore(view, hdr.nextSibling); else sec.appendChild(view);
      view.addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('[data-act]');
        if (!b || b.disabled) return;
        e.stopPropagation();
        var id = b.getAttribute('data-id'), act = b.getAttribute('data-act');
        if (act === 'unstage') toggleStage(id); else if (act === 'go') showCopy(id, id); else if (act === 'syncall') syncAllStaged(); else if (act === 'close') { S.stagingOpen = false; S.stgSig = ''; renderStaging(); }
      });
    }
    var sig = (S.stagingOpen ? 1 : 0) + '|' + ids.map(function (k) { return k + ':' + labelOf(k); }).join('|') + '|' + (S.busy ? 1 : 0);
    if (sig === S.stgSig) return;
    S.stgSig = sig;
    var dis = S.busy ? ' disabled' : '';
    view.innerHTML =
      '<div class="stg-hd"><span class="stg-title">Staging</span><span class="stg-count">' + ids.length + '</span><button type="button" class="stg-x" data-act="close" title="Back to the Workbench list">← Workbench</button></div>' +
      '<div class="stg-sub">Copies you plan to push into the wireframe. Nothing changes in your real screens until you press <b>Sync all</b>.</div>' +
      (ids.length ? ids.map(function (k) {
        return '<div class="stg-row"><span class="stg-nm" data-act="go" data-id="' + k + '" title="Show this on its own clean canvas">' + (S.sandboxes[k] ? '⚒ ' : '✚ ') + esc(labelOf(k)) + '</span>' +
          '<button type="button" class="del" data-act="unstage" data-id="' + k + '"' + dis + ' title="Remove from staging (the copy stays in the Workbench)">✕</button></div>';
      }).join('') : '<div class="stg-empty">Nothing staged yet.<br>In the Workbench, press <b>＋ Stage</b> on a copy when it is ready.</div>') +
      '<button type="button" class="stg-all" data-act="syncall"' + (ids.length && !S.busy ? '' : ' disabled') + '>' + (S.busy ? 'Syncing…' : '⇪ Sync all staged (' + ids.length + ') into the wireframe') + '</button>';
  }
  function ensureStagingBtn() {
    // Staging button removed: never create it, and delete it if it is already on the page.
    var old = document.getElementById('fcStagingBtn');
    if (old) old.remove();
    return;
    var right = document.querySelector('#leftSidebarFooter .ls-footer-right');
    if (!right || document.getElementById('fcStagingBtn')) return;
    var b = document.createElement('button');
    b.type = 'button'; b.id = 'fcStagingBtn'; b.className = 'fc-staging-btn';
    b.title = 'Staging: the copies you plan to push into the wireframe';
    b.innerHTML = '<span>Staging</span><span class="n">0</span>';
    b.addEventListener('click', function (e) {
      e.preventDefault(); e.stopPropagation();
      gotoTab('unsynced');                                   // staging lives in the Workbench panel
      S.stagingOpen = !S.stagingOpen; S.stgSig = ''; renderStaging();
    });
    var clear = right.querySelector('#btnLeftClearFocus');
    right.insertBefore(b, clear || null);                    // right next to the ✕
  }
  // "Copy context": on the Workbench tab it replaces the ✕ — it brings the assets of the currently active Copied Context into the Workbench
  async function copyContextToWorkbench(ctxId) {
    if (S.busy) return;
    var ctxs = [];
    try { ctxs = (typeof window.fcContexts === 'function') ? window.fcContexts() : []; } catch (_) { }
    var ctx = null;
    for (var ci = 0; ci < ctxs.length; ci++) if (ctxs[ci].id === ctxId) ctx = ctxs[ci];
    var items = ctx ? ctx.items : [];
    var ids = [];
    items.forEach(function (it) { if (it && it.checked === false) return; var n = Number(it && (it.nodeId || it.id)) || 0; if (n && ids.indexOf(n) < 0) ids.push(n); });
    if (!ids.length) { toast(items.length ? 'No assets are ticked in "' + (ctx && ctx.name) + '". Tick the ones you want to copy.' : '"' + ((ctx && ctx.name) || 'That context') + '" is empty. Ctrl+Click assets on the canvas to add them first.', 'amber'); return; }
    S.busy = true; S.sig = ''; render();
    try {
      var out = await api('send_to_workbench', { nodeIds: ids });
      if (out && typeof window.updateUnsyncedBaselineMeta === 'function') { try { window.updateUnsyncedBaselineMeta(out); } catch (_) { } }
      refreshUi();
      var bad = (out && out.copyErrors || []).length;
      toast('\u2713 Copied "' + ctx.name + '" (' + ids.length + ' asset' + (ids.length === 1 ? '' : 's') + ') into the Workbench' + (bad ? ' (' + bad + ' could not be copied)' : ''), bad ? 'amber' : 'success');
      setTimeout(function () { goToWorkbenchTopLayer(true); }, 500);     // show them all on the Workbench canvas
    } catch (err) { toast('\u2715 ' + String((err && err.message) || err).slice(0, 140), 'error'); }
    finally { S.busy = false; S.sig = ''; render(); }
  }
  // "Copy context" asks WHICH context to bring over, then copies that context's (ticked) assets into the Workbench
  function closeCtxPicker() { var p = document.getElementById('fcCtxPicker'); if (p && p.parentNode) p.parentNode.removeChild(p); }
  function showCtxPicker(anchor) {
    if (document.getElementById('fcCtxPicker')) { closeCtxPicker(); return; }
    var ctxs = [];
    try { ctxs = (typeof window.fcContexts === 'function') ? window.fcContexts() : []; } catch (_) { }
    var pop = document.createElement('div');
    pop.id = 'fcCtxPicker';
    pop.innerHTML = '<div class="cp-hd">Copy which context into the Workbench?</div>' +
      (ctxs.length ? ctxs.map(function (c) {
        var sel = c.items.filter(function (x) { return x.checked !== false; }).length;
        return '<button type="button" class="cp-row' + (c.items.length ? '' : ' is-empty') + '" data-ctx="' + esc(c.id) + '"' + (c.items.length ? '' : ' disabled') + '>' +
          '<span class="cp-nm">' + esc(c.name) + (c.active ? '<i>active</i>' : '') + '</span>' +
          '<span class="cp-ct">' + (c.items.length ? (sel + ' of ' + c.items.length + ' selected') : 'empty') + '</span></button>';
      }).join('') : '<div class="cp-none">There are no contexts yet. Ctrl+Click assets on the canvas to start one.</div>');
    document.body.appendChild(pop);
    var r = anchor.getBoundingClientRect();
    var pw = pop.offsetWidth || 260;
    pop.style.left = Math.max(8, Math.min(window.innerWidth - pw - 8, r.right - pw)) + 'px';
    pop.style.top = (r.bottom + 6) + 'px';
    pop.addEventListener('click', function (e) {
      var row = e.target.closest ? e.target.closest('.cp-row[data-ctx]') : null;
      if (!row || row.disabled) return;
      e.preventDefault(); e.stopPropagation();
      var id = row.getAttribute('data-ctx');
      closeCtxPicker();
      copyContextToWorkbench(id);
    });
    setTimeout(function () {
      var off = function (e) {
        if (e.type === 'keydown' && e.key !== 'Escape') return;
        if (e.type !== 'keydown' && e.target && e.target.closest && (e.target.closest('#fcCtxPicker') || e.target.closest('.uns-copyctx'))) return;
        closeCtxPicker(); document.removeEventListener('mousedown', off, true); document.removeEventListener('keydown', off, true);
      };
      document.addEventListener('mousedown', off, true); document.addEventListener('keydown', off, true);
    }, 0);
  }
  function ensureCopyCtxBtn() {
    var old = document.getElementById('fcCopyCtxBtn'); if (old && old.parentNode) old.parentNode.removeChild(old);
    return;   // superseded by the Workbench header's Copy context button
    var right = document.querySelector('#leftSidebarFooter .ls-footer-right');
    if (!right || document.getElementById('fcCopyCtxBtn')) return;
    var b = document.createElement('button');
    b.type = 'button'; b.id = 'fcCopyCtxBtn'; b.className = 'fc-copyctx-btn';
    b.title = 'Copy context'; b.setAttribute('aria-label', 'Copy context');
    b.innerHTML = '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="8" height="8" rx="1.6"/><path d="M10.5 3.5v-.4A1.6 1.6 0 0 0 8.9 1.5H3.1A1.6 1.6 0 0 0 1.5 3.1v5.8a1.6 1.6 0 0 0 1.6 1.6h.4"/></svg>';
    b.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); copyContextToWorkbench(); });
    var clear = right.querySelector('#btnLeftClearFocus');
    right.insertBefore(b, clear || null);
  }
  var ccss = document.createElement('style');
  ccss.textContent =
    '#fcCopyCtxBtn{display:none;align-items:center;justify-content:center;width:28px;height:28px;border-radius:8px;border:1px solid rgba(129,140,248,.4);background:rgba(99,102,241,.14);color:#c7d2fe;cursor:pointer;padding:0;}' +
    '#fcCopyCtxBtn:hover{background:rgba(99,102,241,.3);color:#fff;}' +
    '#leftSidebar[data-tab="unsynced"] #fcCopyCtxBtn{display:inline-flex;}' +
    '#leftSidebar[data-tab="unsynced"] #btnLeftClearFocus{display:none !important;}';
  document.head.appendChild(ccss);
  var stcss = document.createElement('style');
  stcss.textContent =
    '#fcStagingBtn{display:none !important;align-items:center;gap:6px;height:26px;padding:0 9px;margin-right:6px;border-radius:7px;border:1px solid rgba(52,211,153,.4);background:rgba(16,185,129,.10);color:#6ee7b7;font:700 10.5px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.05em;text-transform:uppercase;cursor:pointer;white-space:nowrap;}' +
    '#leftSidebar[data-tab="unsynced"] #fcStagingBtn{display:inline-flex;}' +
    '#fcStagingBtn:hover{background:rgba(16,185,129,.22);}' +
    '#fcStagingBtn.on{background:rgba(16,185,129,.34);border-color:#34d399;color:#ecfdf5;}' +
    '#fcStagingBtn .n{min-width:16px;padding:0 5px;border-radius:999px;background:rgba(255,255,255,.08);font-size:10px;line-height:16px;text-align:center;}' +
    '#fcStagingBtn.has .n{background:#34d399;color:#052e1f;}' +
    '#fcWbStaging{display:none;flex-direction:column;gap:6px;padding:10px;flex:1 1 auto;min-height:0;overflow-y:auto;background:#0d1017;}' +
    '#leftUnsyncedSection.wb-staging #fcWbStaging{display:flex;}' +
    '#leftUnsyncedSection.wb-staging .uns-body,#leftUnsyncedSection.wb-staging #fcWbStrip{display:none !important;}' +
    '#fcWbStaging .stg-hd{display:flex;align-items:center;gap:8px;}' +
    '#fcWbStaging .stg-title{font-size:12px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:#6ee7b7;}' +
    '#fcWbStaging .stg-count{font:700 11px "JetBrains Mono",ui-monospace,monospace;padding:1px 7px;border-radius:999px;background:rgba(52,211,153,.16);border:1px solid rgba(52,211,153,.35);color:#a7f3d0;}' +
    '#fcWbStaging .stg-x{margin-left:auto;height:24px;padding:0 8px;border-radius:6px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.05);color:#94a3b8;font-size:11px;font-weight:600;cursor:pointer;}' +
    '#fcWbStaging .stg-x:hover{color:#e2e8f0;background:rgba(255,255,255,.1);}' +
    '#fcWbStaging .stg-sub{font-size:11px;line-height:1.45;color:#94a3b8;padding:0 2px 4px;}' +
    '#fcWbStaging .stg-row{display:flex;align-items:center;gap:6px;padding:7px 9px;border-radius:8px;border:1px solid rgba(52,211,153,.35);background:rgba(16,185,129,.10);box-shadow:inset 2px 0 0 #34d399;}' +
    '#fcWbStaging .stg-nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;font-weight:500;color:#ecfdf5;cursor:pointer;}' +
    '#fcWbStaging .del{flex-shrink:0;height:22px;padding:0 8px;border-radius:5px;border:1px solid transparent;background:rgba(255,255,255,.05);color:#94a3b8;font-size:10.5px;font-weight:600;cursor:pointer;}' +
    '#fcWbStaging .del:hover{background:rgba(248,113,113,.14);color:#fca5a5;}' +
    '#fcWbStaging .stg-empty{padding:18px 10px;text-align:center;font-size:12px;line-height:1.5;color:#94a3b8;border:1px dashed rgba(148,163,184,.25);border-radius:8px;}' +
    '#fcWbStaging .stg-all{margin-top:6px;height:34px;border-radius:8px;border:1px solid rgba(52,211,153,.55);background:rgba(16,185,129,.2);color:#d1fae5;font-size:12px;font-weight:700;cursor:pointer;}' +
    '#fcWbStaging .stg-all:hover:not([disabled]){background:rgba(16,185,129,.34);}' +
    '#fcWbStaging .stg-all[disabled]{opacity:.45;cursor:default;}' +
    '#fcWbStrip button.stg{background:rgba(255,255,255,.05);border-color:rgba(255,255,255,.14);color:#cbd5e1;}' +
    '#fcWbStrip button.stg:hover{background:rgba(16,185,129,.2);color:#6ee7b7;}' +
    '#fcWbStrip button.stg.on{background:rgba(52,211,153,.22);border-color:rgba(52,211,153,.6);color:#6ee7b7;}' +
    // the Workbench list is about the copies, not sync state: no yellow UNSYNCED / NEW badges or tinted rows in it
    '#leftUnsyncedSection .fc-sess-badge,#leftUnsyncedSection .fc-sess-desc-dot{display:none !important;}' +
    '#leftSidebar #leftUnsyncedSection .layer-item.ls-layer-row.is-session-added,#leftSidebar #leftUnsyncedSection .layer-item.ls-layer-row.is-session-modified,#leftSidebar #leftUnsyncedSection .layer-item.ls-layer-row.has-session-descendant{background:transparent !important;border-color:transparent !important;box-shadow:none !important;}';
  document.head.appendChild(stcss);

  // ---- keep window.__fcWbCopyIds = every layer inside a sandbox copy (so they never count as unsynced changes) ----
  function updateCopyIds() {
    var ids = {}, n = 0;
    window.__fcWbSectionId = Number(S.sectionId) || 0;
    var orig = {}; for (var sk in S.sandboxes) { var o = S.sandboxes[sk] && S.sandboxes[sk].origRoot; if (o) orig[String(o)] = Number(sk); } window.__fcWbHasCopy = orig;
    try {
      var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
      if (S.sectionId) {
        var secNode = (typeof findNodeById === 'function') ? findNodeById(tree, Number(S.sectionId)) : null;
        ids[String(S.sectionId)] = 1; n++;
        (function walkSec(x) { if (!x) return; if (x.id) { ids[String(x.id)] = 1; n++; } (x.children || []).forEach(walkSec); })(secNode);
      }
      Object.keys(S.sandboxes).forEach(function (cid) {
        var root = (typeof findNodeById === 'function') ? findNodeById(tree, Number(cid)) : null;
        ids[cid] = 1; n++;
        (function walk(x) { if (!x) return; if (x.id) { ids[String(x.id)] = 1; n++; } (x.children || []).forEach(walk); })(root);
        var m = S.sandboxes[cid].map || {};
        Object.keys(m).forEach(function (k) { ids[String(m[k])] = 1; });
      });
      // pages mode: on a workbench page every layer on it is a Workbench layer
      if (window.__fcWbOnPage) (function walkPg(ns) { (ns || []).forEach(function (x) { if (x && x.id) { ids[String(x.id)] = 1; n++; walkPg(x.children); } }); })(tree);
    } catch (_) { }
    var prev = window.__fcWbCopyIds || {};
    var changed = Object.keys(ids).length !== Object.keys(prev).length || Object.keys(ids).some(function (k) { return !prev[k]; });
    window.__fcWbCopyIds = ids;
    if (changed) { try { if (typeof window.__fcRenderWorkbenchNow === 'function') window.__fcRenderWorkbenchNow(); } catch (_) { } }
  }

  // ---- trash: clear the Workbench ----
  async function clearWorkbench() {
    if (S.busy) return;
    var copies = Object.keys(S.sandboxes);
    var count = (window.__fcWbItems || []).length;
    if (!count && !copies.length) { toast('The Workbench is already empty', 'info'); return; }
    var msg = 'Clear the Workbench?\n\n• ' + count + ' asset' + (count === 1 ? '' : 's') + ' will be removed from the list.\n' +
      (copies.length ? '• ' + copies.length + ' sandbox cop' + (copies.length === 1 ? 'y' : 'ies') + ' will be deleted (originals are untouched).\n' : '') +
      '\nNo original layers are deleted or changed.';
    if (!window.confirm(msg)) return;
    S.busy = true; render();
    try {
      for (var i = 0; i < copies.length; i++) { try { await api('workbench_discard', { copyId: Number(copies[i]) }); } catch (_) { } }
      S.sandboxes = {};
      window.__fcWbCopyIds = {};
      var out = await api('workbench_items', { action: 'clear' });
      window.__fcWbItems = [];
      if (out && typeof window.updateUnsyncedBaselineMeta === 'function') { try { window.updateUnsyncedBaselineMeta(out); } catch (_) { } }
      refreshUi();
      toast('🗑 Workbench cleared', 'success');
    } catch (err) {
      toast('✕ Could not clear: ' + String((err && err.message) || err).slice(0, 160), 'error');
    } finally { S.busy = false; S.sig = ''; render(); }
  }
  function ensureTrash() {
    var hdr = document.querySelector('#leftUnsyncedSection .uns-hdr');
    if (!hdr) return;
    var oldT = hdr.querySelector('.uns-trash'); if (oldT && oldT.parentNode) oldT.parentNode.removeChild(oldT);   // the old Clear button is replaced
    if (hdr.querySelector('.uns-copyctx')) return;
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'uns-copyctx'; b.title = 'Copy context'; b.setAttribute('aria-label', 'Copy context');
    b.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="8" height="8" rx="1.75"/><path d="M3.5 10.5h-.75A1.25 1.25 0 0 1 1.5 9.25v-6.5A1.25 1.25 0 0 1 2.75 1.5h6.5a1.25 1.25 0 0 1 1.25 1.25v.75"/></svg>';
    ['mousedown', 'touchend'].forEach(function (ev) { b.addEventListener(ev, function (e) { e.stopPropagation(); }); });
    b.addEventListener('click', function (e) { e.stopPropagation(); e.preventDefault(); showCtxPicker(b); });
    var caret = hdr.querySelector('.uns-caret');
    hdr.insertBefore(b, caret || null);
    var ai = document.createElement('button');
    ai.type = 'button'; ai.className = 'uns-aigen'; ai.title = 'AI: describe any asset and it appears in the Workbench'; ai.setAttribute('aria-label', 'AI asset generator'); ai.textContent = '\u2728';
    ['mousedown', 'touchend'].forEach(function (ev) { ai.addEventListener(ev, function (e) { e.stopPropagation(); }); });
    ai.addEventListener('click', function (e) { e.stopPropagation(); e.preventDefault(); toggleGen(ai); });
    hdr.insertBefore(ai, b);
  }
  // ---- AI asset generator: describe an asset; it becomes real layers (or a picture) inside the Workbench ----
  var genBusy = false;
  function closeGen() { var g = document.getElementById('fcWbGen'); if (g && g.parentNode) g.parentNode.removeChild(g); }
  function toggleGen(anchor, target) {
    if (document.getElementById('fcWbGen')) { var was = document.getElementById('fcWbGen').getAttribute('data-target') || ''; closeGen(); if (!target || was === String(target.id)) return; }
    var g = document.createElement('div'); g.id = 'fcWbGen'; if (target) g.setAttribute('data-target', String(target.id));
    if (target) {
      g.innerHTML = '<div class="gh"><b>\u2728 AI for this layer</b><span>It knows exactly which layer this is.</span><button type="button" data-x title="Close">\u2715</button></div><div class="tg">\u2192 <b>' + esc(target.name || 'Layer') + '</b><i>#' + esc(String(target.id)) + '</i></div>' +
        '<textarea rows="3" maxlength="600" placeholder="e.g. make it blue with rounder corners, move it into Frame 1, put a play icon inside, make it twice as wide, delete it\u2026"></textarea>' +
        '<div class="chips">' + ['Make it bigger', 'Round the corners', 'Change colour to blue', 'Add a label'].map(function (c) { return '<button type="button" data-chip="' + c + '">' + c + '</button>'; }).join('') + '</div><div class="gs"></div><button type="button" class="go" data-go>Do it</button>';
    } else
    g.innerHTML = '<div class="gh"><b>\u2728 Create with AI</b><span>Describe any asset. It is built inside the Workbench.</span><button type="button" data-x title="Close">\u2715</button></div>' +
      '<textarea rows="3" maxlength="600" placeholder="e.g. a primary button that says Start Watching with a play icon, a login card, a navbar with 4 tabs, an app icon for a flashcards app, a hero image of a basketball arena\u2026"></textarea>' +
      '<div class="chips">' + ['Primary button', 'Login card', 'Navbar with 4 tabs', 'List item with thumbnail', 'App icon', 'Hero image'].map(function (c) { return '<button type="button" data-chip="' + c + '">' + c + '</button>'; }).join('') + '</div>' +
      '<div class="gm"><label><input type="radio" name="fcgm" value="auto" checked> Auto</label><label><input type="radio" name="fcgm" value="layout"> Editable layers</label><label><input type="radio" name="fcgm" value="image"> Picture</label></div>' +
      '<label class="gx"><input type="checkbox" data-match checked> Match the selected layer\u2019s colours and size</label><div class="gs"></div><button type="button" class="go" data-go>Create</button>';
    document.body.appendChild(g);
    var r = anchor.getBoundingClientRect(); g.style.left = Math.max(8, r.left - 10) + 'px'; g.style.top = (r.bottom + 8) + 'px';
    ['mousedown', 'keydown', 'keyup', 'wheel'].forEach(function (ev) { g.addEventListener(ev, function (e) { e.stopPropagation(); }); });
    var ta = g.querySelector('textarea'), st = g.querySelector('.gs');
    g.addEventListener('click', function (e) {
      var t = e.target; if (!t.closest) return;
      if (t.closest('[data-x]')) { closeGen(); return; }
      var ch = t.closest('[data-chip]'); if (ch) { ta.value = ch.getAttribute('data-chip'); ta.focus(); return; }
      if (t.closest('[data-go]')) runGen(g, ta, st, target);
    });
    ta.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeGen(); if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) runGen(g, ta, st, target); });
    setTimeout(function () { ta.focus(); }, 40);
  }
  window.fcWbAiFor = function (id, name, anchor) { id = Number(id); if (!id) return; toggleGen(anchor || document.body, { id: id, name: name }); };
  async function runGen(g, ta, st, target) {
    var prompt = ta.value.trim(); if (!prompt || genBusy) { if (!prompt) st.textContent = 'Describe what you want first.'; return; }
    genBusy = true; var go = g.querySelector('[data-go]'); go.disabled = true; go.textContent = 'Working\u2026';
    if (target) {
      st.className = 'gs'; st.textContent = 'The AI is working on "' + (target.name || 'it') + '"\u2026';
      try {
        var er = await api('wb_tool', { action: 'aiedit', targetId: target.id, prompt: prompt });
        refreshUi(); toast(er.changes ? '\u2713 ' + (er.say || 'Done') : (er.say || 'Nothing to change'), er.changes ? 'success' : 'info'); closeGen();
      } catch (err) { st.className = 'gs err'; st.textContent = '\u2715 ' + String((err && err.message) || err).slice(0, 220); go.disabled = false; go.textContent = 'Do it'; }
      finally { genBusy = false; }
      return;
    }
    go.textContent = 'Designing\u2026'; st.className = 'gs'; st.textContent = 'The AI is designing it (10\u201340 seconds)\u2026';
    try {
      var mode = (g.querySelector('input[name="fcgm"]:checked') || {}).value || 'auto';
      var ctx = { app: APP, theme: 'dark UI' };
      if (g.querySelector('[data-match]').checked) {
        var n = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode && Number(currentSelectedNode.id) !== Number(S.sectionId)) ? currentSelectedNode : null;
        if (n) { try { var rr = await fetch('/api/node-subtree?id=' + encodeURIComponent(n.id), { cache: 'no-store' }); var dd = await rr.json(); var nn = (dd && dd.node) || n; var cols = []; (function walk(x, d) { if (!x || d > 3) return; (x.fills || []).forEach(function (f) { if (f && f.type === 'solid' && cols.indexOf(f.color) < 0 && cols.length < 6) cols.push(f.color); }); (x.children || []).forEach(function (c) { walk(c, d + 1); }); })(nn, 0); ctx.matchLayer = nn.name; ctx.matchColours = cols.join(' '); ctx.matchSize = Math.round((nn.absoluteBounds || {}).width || 0) + 'x' + Math.round((nn.absoluteBounds || {}).height || 0); } catch (_) { } }
      }
      var res = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, studioPort: PORT, op: 'wb_ai_plan', prompt: prompt, mode: mode, context: ctx }) });
      var plan = await res.json(); if (!plan || plan.ok === false) throw new Error((plan && plan.error) || 'the AI could not make that');
      st.textContent = plan.kind === 'image' ? 'Placing the picture\u2026' : 'Building ' + plan.layers + ' layers\u2026';
      var out = plan.kind === 'image'
        ? await api('wb_tool', { action: 'image', data: plan.data, name: plan.name, width: plan.aspect === '16:9' ? 480 : plan.aspect === '4:3' ? 400 : plan.aspect === '9:16' ? 220 : 300, height: plan.aspect === '16:9' ? 270 : plan.aspect === '4:3' ? 300 : plan.aspect === '9:16' ? 390 : 300 })
        : await api('wb_tool', { action: 'build', root: plan.root, name: plan.name });
      refreshUi();
      if (out && out.nodeId) { setTimeout(function () { try { window.__fcUnifiedBypass = true; Promise.resolve(selectLayer(out.nodeId, false)).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; }); } catch (_) { } }, 700); }
      toast('\u2713 Created "' + (plan.name || 'asset') + '"' + (plan.kind === 'layout' ? ' (' + (out.layers || plan.layers) + ' layers)' : ''), 'success');
      closeGen();
    } catch (err) { st.className = 'gs err'; st.textContent = '\u2715 ' + String((err && err.message) || err).slice(0, 220); go.disabled = false; go.textContent = 'Create'; }
    finally { genBusy = false; }
  }
  var tcss = document.createElement('style');
  tcss.textContent =
    '#leftUnsyncedSection .uns-hdr .uns-copyctx{margin-left:auto;margin-right:6px;width:28px;height:28px;border-radius:8px;border:1px solid rgba(129,140,248,.4);background:rgba(99,102,241,.14);color:#c7d2fe;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;padding:0;transition:background .12s ease,color .12s ease;}' +
    '#leftUnsyncedSection .uns-hdr .uns-copyctx:hover{background:rgba(99,102,241,.32);color:#fff;}' +
    '#leftSidebar[data-tab="unsynced"] #leftUnsyncedSection .uns-hdr .uns-copyctx svg{display:block !important;}' +
    '#fcCtxPicker{position:fixed;z-index:10060;min-width:250px;max-width:320px;padding:8px;border-radius:12px;background:#111319;border:1px solid rgba(129,140,248,.4);box-shadow:0 24px 64px rgba(0,0,0,.85);display:flex;flex-direction:column;gap:5px;font-family:Inter,system-ui,sans-serif;}' +
    '#fcCtxPicker .cp-hd{padding:4px 6px 6px;font-size:11px;font-weight:600;color:#a5b4fc;letter-spacing:.02em;}' +
    '#fcCtxPicker .cp-row{display:flex;align-items:center;justify-content:space-between;gap:10px;height:38px;padding:0 10px;border-radius:9px;border:1px solid rgba(255,255,255,.07);background:#141722;color:#e2e8f0;cursor:pointer;text-align:left;transition:background .12s,border-color .12s;}' +
    '#fcCtxPicker .cp-row:hover:not(:disabled){background:rgba(99,102,241,.16);border-color:rgba(129,140,248,.45);}' +
    '#fcCtxPicker .cp-row.is-empty{opacity:.45;cursor:default;}' +
    '#fcCtxPicker .cp-nm{font-size:12.5px;font-weight:600;color:#fff;display:inline-flex;align-items:center;gap:7px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}' +
    '#fcCtxPicker .cp-nm i{font-style:normal;font:600 9px "JetBrains Mono",ui-monospace,monospace;color:#a5b4fc;background:rgba(129,140,248,.18);border-radius:999px;padding:1px 6px;text-transform:uppercase;letter-spacing:.05em;}' +
    '#fcCtxPicker .cp-ct{font:500 10.5px "JetBrains Mono",ui-monospace,monospace;color:#64748b;white-space:nowrap;}' +
    '#fcCtxPicker .cp-none{padding:10px;font-size:11.5px;color:#94a3b8;line-height:1.45;}';
  document.head.appendChild(tcss);
  var gcss = document.createElement('style');
  gcss.textContent = '#leftUnsyncedSection .uns-hdr .uns-aigen{margin-left:auto;margin-right:6px;width:28px;height:28px;border-radius:8px;border:1px solid rgba(167,139,250,.5);background:rgba(124,58,237,.18);color:#ddd6fe;cursor:pointer;padding:0;font-size:14px;line-height:1;}#leftUnsyncedSection .uns-hdr .uns-aigen:hover{background:rgba(124,58,237,.4);color:#fff;}#leftUnsyncedSection .uns-hdr .uns-aigen+.uns-copyctx{margin-left:0;}' +
    '#fcWbGen{position:fixed;z-index:10070;width:340px;max-width:calc(100vw - 20px);padding:12px;border-radius:14px;background:rgba(24,24,28,.99);border:1px solid rgba(167,139,250,.5);box-shadow:0 24px 64px rgba(0,0,0,.8);font:500 12.5px Inter,system-ui,sans-serif;color:#e4e4e7;display:flex;flex-direction:column;gap:9px;}' +
    '#fcWbGen .gh{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;}#fcWbGen .gh b{font-size:13px;color:#ddd6fe;}#fcWbGen .gh span{flex:1;color:#71717a;font-size:11px;min-width:120px;}#fcWbGen .gh button{height:22px;width:22px;border-radius:6px;border:1px solid rgba(255,255,255,.12);background:transparent;color:#a1a1aa;cursor:pointer;padding:0;}' +
    '#fcWbGen textarea{width:100%;box-sizing:border-box;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0d0f15;color:#f4f4f5;padding:9px 11px;font:500 13px/1.45 Inter,sans-serif;resize:vertical;outline:none;}#fcWbGen textarea:focus{border-color:#a78bfa;}' +
    '#fcWbGen .chips{display:flex;flex-wrap:wrap;gap:5px;}#fcWbGen .chips button{padding:4px 9px;border-radius:999px;border:1px solid rgba(167,139,250,.35);background:rgba(124,58,237,.12);color:#ddd6fe;cursor:pointer;font:500 11px Inter,sans-serif;}#fcWbGen .chips button:hover{background:rgba(124,58,237,.28);}' +
    '#fcWbGen .gm{display:flex;gap:12px;color:#a1a1aa;font-size:11.5px;}#fcWbGen .gm label,#fcWbGen .gx{display:flex;align-items:center;gap:5px;cursor:pointer;}#fcWbGen .gx{color:#a1a1aa;font-size:11.5px;}' +
    '#fcWbGen .gs{min-height:16px;color:#a1a1aa;font-size:11.5px;}#fcWbGen .gs.err{color:#fca5a5;}#fcWbGen .go{height:34px;border-radius:9px;border:0;background:#7c3aed;color:#fff;font:700 13px Inter,sans-serif;cursor:pointer;}#fcWbGen .go[disabled]{opacity:.6;cursor:default;}';
  document.head.appendChild(gcss);

  // ---- "WORKBENCH ACTIVE": true while the layer you are isolated on / have selected lives inside a sandbox copy ----
  // Sets body.fc-wb-active, window.__fcWbActive and fires a 'fc-workbench-change' event, so later Workbench-only rules can key off it.
  var acss = document.createElement('style');
  acss.textContent =
    '.fc-wb-chip{display:none;align-items:center;gap:6px;padding:2px 9px;border-radius:999px;background:rgba(16,185,129,.14);border:1px solid rgba(52,211,153,.5);color:#6ee7b7;font-family:"JetBrains Mono",ui-monospace,monospace;font-size:10px;font-weight:700;letter-spacing:.06em;white-space:nowrap;}' +
    '.fc-wb-chip::before{content:"";width:6px;height:6px;border-radius:50%;background:#34d399;box-shadow:0 0 8px rgba(52,211,153,.9);animation:fcWbPulse 1.8s ease-in-out infinite;}' +
    '@keyframes fcWbPulse{0%,100%{opacity:.55}50%{opacity:1}}' +
    'body.fc-wb-active .fc-wb-chip{display:inline-flex;}' +
    'body.fc-wb-active #leftUnsyncedSection .uns-dot{background:#34d399 !important;box-shadow:0 0 8px rgba(52,211,153,.8) !important;}' +
    '#leftUnsyncedSection .uns-hl .fc-wb-chip{margin-left:4px;}' +
    // Workbench rule: no "Full Page" while the Workbench is active. The breadcrumb's first crumb becomes the
    // "⚒ Workbench" button (back to the Workbench item's top layer); the other Full Page buttons are hidden.
    'body.fc-wb-active [onclick*="exitAllIsolations"]:not(.iso-crumb):not(.ls-iso-crumb):not(.iso-mod-crumb){display:none !important;}' +
    'body.fc-wb-active .iso-crumb[onclick*="exitAllIsolations"],body.fc-wb-active .ls-iso-crumb[onclick*="exitAllIsolations"],body.fc-wb-active .iso-mod-crumb[onclick*="exitAllIsolations"]{font-size:0 !important;padding:0 !important;height:26px;min-width:0;border-radius:7px !important;background:rgba(16,185,129,.12) !important;border:1px solid rgba(52,211,153,.45) !important;cursor:pointer;display:inline-flex !important;align-items:center;justify-content:center;flex-shrink:0;}' +
    'body.fc-wb-active .iso-crumb[onclick*="exitAllIsolations"]::after,body.fc-wb-active .ls-iso-crumb[onclick*="exitAllIsolations"]::after,body.fc-wb-active .iso-mod-crumb[onclick*="exitAllIsolations"]::after{content:"⚒  Workbench";padding:0 9px;color:#6ee7b7;font:700 10.5px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.05em;white-space:nowrap;}' +
    'body.fc-wb-active .iso-crumb[onclick*="exitAllIsolations"]:hover,body.fc-wb-active .ls-iso-crumb[onclick*="exitAllIsolations"]:hover,body.fc-wb-active .iso-mod-crumb[onclick*="exitAllIsolations"]:hover{background:rgba(16,185,129,.26) !important;}' +
    // one header only: while in the Workbench the top breadcrumb row is gone; ← lives in the WORKBENCH header
    'body.fc-wb-active #leftIsoCrumbRow{display:none !important;}' +
    '#leftUnsyncedSection .uns-back{display:none;align-items:center;justify-content:center;width:26px;height:26px;flex-shrink:0;border-radius:7px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.06);color:#e2e8f0;font-size:15px;line-height:1;cursor:pointer;padding:0;margin-right:2px;}' +
    '#leftUnsyncedSection .uns-back:hover{background:rgba(255,255,255,.12);}' +
    '#leftUnsyncedSection .uns-back.at-top{opacity:.4;}' +
    'body.fc-wb-active #leftUnsyncedSection .uns-back{display:inline-flex;}' +
    'body.fc-wb-active #leftUnsyncedSection .uns-hdr .uns-dot{display:none !important;}' +
    'body.fc-wb-active #leftUnsyncedSection .uns-hdr .uns-title{color:#6ee7b7 !important;background:none !important;-webkit-text-fill-color:#6ee7b7 !important;animation:none !important;cursor:pointer;}' +
    '.fc-wb-chip.fc-wb-exit{cursor:pointer;pointer-events:auto;}.fc-wb-chip.fc-wb-exit:hover{background:rgba(16,185,129,.28);}';
  document.head.appendChild(acss);

  function computeActive() {
    var ids = window.__fcWbCopyIds || {};
    var iso = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? Number(isolatedRootNode.id) : 0;
    var sel = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? Number(currentSelectedNode.id) : 0;
    if (window.__fcWbOnPage) return { copyId: 'page', map: {} };      // pages mode: a workbench page is the Workbench
    if (!iso || !ids[String(iso)]) return null;
    return sandboxContaining(iso) || { copyId: 0, map: {} };
  }
  function ensureChips() {
    var hl = document.querySelector('#leftUnsyncedSection .uns-hl');
    if (hl) {
      var oldChip = hl.querySelector('.fc-wb-chip'); if (oldChip) oldChip.remove();       // the header pill is gone
      if (!hl.querySelector('.uns-back')) {                                              // ← lives here while in the Workbench
        var bk = document.createElement('button');
        bk.type = 'button'; bk.className = 'uns-back'; bk.textContent = '←';
        bk.title = 'Back one level (stays inside this Workbench item)'; bk.setAttribute('aria-label', 'Back');
        bk.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); if (typeof window.stepBackIsolation === 'function') window.stepBackIsolation(); });
        hl.insertBefore(bk, hl.firstChild);
      }
      var bkEl = hl.querySelector('.uns-back');
      if (bkEl) { var top = false; try { top = Boolean(window.__fcWbActive) && wbBase() >= 0 && atTop(); } catch (_) { } bkEl.classList.toggle('at-top', top); }
    }
    var hm = document.getElementById('hudMode');
    if (hm && hm.parentNode && !hm.parentNode.querySelector('.fc-wb-chip')) {
      var sep = document.createElement('span'); sep.style.color = '#475569'; sep.textContent = '|'; sep.className = 'fc-wb-chip-sep'; sep.style.display = 'none';
      var c2 = document.createElement('span'); c2.className = 'fc-wb-chip fc-wb-exit'; c2.textContent = '⚒ WORKBENCH ACTIVE  ✕';
      c2.title = 'Leave the Workbench and return to the full page';
      c2.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); exitWorkbench(); });
      hm.parentNode.appendChild(sep); hm.parentNode.appendChild(c2);
    }
    if (document.body.classList.contains('fc-wb-active')) {
      Array.prototype.forEach.call(document.querySelectorAll('.iso-crumb[onclick*="exitAllIsolations"],.ls-iso-crumb[onclick*="exitAllIsolations"],.iso-mod-crumb[onclick*="exitAllIsolations"]'), function (b) {
        if (b.title !== 'Back to the top layer of this Workbench item') b.title = 'Back to the top layer of this Workbench item';
      });
    }
    var sp = document.querySelector('.fc-wb-chip-sep'); if (sp) sp.style.display = document.body.classList.contains('fc-wb-active') ? '' : 'none';
  }
  // ---- full subtree of each sandbox copy, so hovering a Workbench row can always find (and outline) its counterpart ----
  function findIn(node, id) {
    if (!node) return null;
    if (Number(node.id) === Number(id)) return node;
    var ch = node.children || [];
    for (var i = 0; i < ch.length; i++) { var r = findIn(ch[i], id); if (r) return r; }
    return null;
  }
  function ensureCopyTree(copyKey) {
    var rev = (typeof latestRev !== 'undefined') ? String(latestRev) : '';
    var c = S.copyTrees[copyKey];
    if (c && (c.loading || c.rev === rev)) return c.promise || Promise.resolve(c.node);
    var entry = { rev: rev, loading: true, node: c ? c.node : null };
    entry.promise = fetch('/api/node-subtree?id=' + encodeURIComponent(copyKey), { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (d) { entry.node = (d && d.ok && d.node) ? d.node : entry.node; entry.loading = false; return entry.node; })
      .catch(function () { entry.loading = false; return entry.node; });
    S.copyTrees[copyKey] = entry;
    return entry.promise;
  }
  // ---- Workbench bottom panel (replaces the Studio's action dock): the FigCraft tool bar + builder tools. Only while the Workbench is active. ----
  (function () {
    var FAM = {
      move: [['move', 'Move', 'V'], ['scale', 'Scale', 'K']],
      frame: [['frame', 'Frame', 'F'], ['section', 'Section', 'Shift+S'], ['slice', 'Slice', 'S']],
      shape: [['rectangle', 'Rectangle', 'R'], ['line', 'Line', 'L'], ['arrow', 'Arrow', 'Shift+L'], ['ellipse', 'Ellipse', 'O'], ['polygon', 'Polygon', ''], ['star', 'Star', ''], ['image', 'Image…', 'Shift+I']],
      pen: [['pen', 'Pen', 'P'], ['pencil', 'Pencil', 'Shift+P']]
    };
    var ICON = { move: '↖', scale: '⤢', frame: '#', section: '▣', slice: '✂', rectangle: '□', line: '╱', arrow: '↗', ellipse: '◯', polygon: '⬠', star: '☆', image: '🖼', pen: '✒', pencil: '✎', text: 'T', comment: '💬' };
    var KEYS = { v: 'move', k: 'scale', f: 'frame', s: 'slice', r: 'rectangle', l: 'line', o: 'ellipse', p: 'pen', t: 'text', c: 'comment' };
    var G = { move: 'move', frame: 'frame', shape: 'rectangle', pen: 'pen' };         // current tool of each family
    var RECT_KINDS = { frame: 1, section: 1, slice: 1, rectangle: 1, ellipse: 1, polygon: 1, star: 1 };
    var ALIGN = [['left', '⇤', 'Align left'], ['hcenter', '↔', 'Align horizontal centres'], ['right', '⇥', 'Align right'], ['top', '⤒', 'Align top'], ['vcenter', '↕', 'Align vertical centres'], ['bottom', '⤓', 'Align bottom']];
    var draw = null, busy = false, penPts = null, mode = 'design', linkSrc = 0;
    function active() { return Boolean(window.__fcWbActive); }
    function typing(e) { var t = e.target; return Boolean(t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)); }
    function selNode() { var n = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null; return (n && Number(n.id) !== Number(S.sectionId)) ? n : null; }
    function secBounds() { if (window.__fcWbOnPage) return { x: -1e7, y: -1e7, width: 2e7, height: 2e7 }; var n = (typeof isolatedRootNode !== 'undefined') ? isolatedRootNode : null; return (n && S.sectionId && Number(n.id) === Number(S.sectionId)) ? n.absoluteBounds : null; }
    function pagePt(cx, cy) {
      var img = document.getElementById('canvasImg'); if (!img || !img.naturalWidth || typeof window.getActiveBounds !== 'function') return null;
      var r = img.getBoundingClientRect(); var cb = window.getActiveBounds(); if (!cb || !cb.width || r.width < 2) return null;
      return { x: cb.minX + (cx - r.left) / r.width * cb.width, y: cb.minY + (cy - r.top) / r.height * cb.height, kx: cb.width / r.width, ky: cb.height / r.height, cb: cb, img: img, r: r };
    }
    function famOf(t) { for (var f in FAM) for (var i = 0; i < FAM[f].length; i++) if (FAM[f][i][0] === t) return f; return ''; }
    function setTool(t) { S.tool = t; var f = famOf(t); if (f) G[f] = t; penPts = null; linkSrc = 0; closeMenus(); paint(); }
    function paint() {
      var bar = document.getElementById('fcWbTools'); if (!bar) return;
      Object.keys(G).forEach(function (f) {
        var b = bar.querySelector('[data-fam="' + f + '"]'); if (!b) return;
        b.querySelector('.ic').textContent = ICON[G[f]];
        b.classList.toggle('on', famOf(S.tool) === f && mode === 'design'); b.title = FAM[f].map(function (x) { return x[1] + (x[2] ? ' (' + x[2] + ')' : ''); }).join(' / ');
      });
      Array.prototype.forEach.call(bar.querySelectorAll('[data-tool]'), function (b) { b.classList.toggle('on', b.getAttribute('data-tool') === S.tool); });
      Array.prototype.forEach.call(bar.querySelectorAll('[data-mode]'), function (b) { b.classList.toggle('on', b.getAttribute('data-mode') === mode); });
      var st = document.getElementById('stage'); if (st) st.classList.toggle('fc-wb-drawing', active() && (S.tool !== 'move' && S.tool !== 'scale' || mode === 'prototype'));
      var dp = document.getElementById('fcWbDev'); if (dp) dp.style.display = 'none';
    }
    // ---- images: file picker, drag-and-drop and paste all place the picture inside the Workbench ----
    function stageCentre() { var st = document.getElementById('stage'); var r = st.getBoundingClientRect(); var ins = document.getElementById('fcWbInsp'); var rw = r.width - ((ins && ins.classList.contains('open')) ? 310 : 0); return pagePt(r.left + rw / 2, r.top + r.height / 2); }
    function placeImageFile(file, cx, cy) {
      if (!file || !/^image\//.test(file.type)) { toast('That is not an image file.', 'amber'); return; }
      var rd = new FileReader();
      rd.onload = async function () {
        var pt = (cx != null) ? pagePt(cx, cy) : stageCentre(); var sb = secBounds(); if (!pt) return;
        var x = pt.x, y = pt.y; if (sb && (x < sb.x || y < sb.y || x > sb.x + sb.width || y > sb.y + sb.height)) { x = sb.x + 40; y = sb.y + 40; }
        var out = await act({ action: 'image', x: x, y: y, data: rd.result, name: (file.name || 'Image').replace(/\.[a-z0-9]+$/i, '') }, 'Image placed');
        if (out && out.nodeId) setTimeout(function () { try { window.__fcUnifiedBypass = true; Promise.resolve(selectLayer(out.nodeId, false)).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; }); } catch (_) { } }, 500);
      };
      rd.readAsDataURL(file);
    }
    function pickImage() { var inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'image/*'; inp.style.display = 'none'; document.body.appendChild(inp); inp.addEventListener('change', function () { if (inp.files && inp.files[0]) placeImageFile(inp.files[0]); setTimeout(function () { inp.remove(); }, 1000); }); inp.click(); }
    window.__fcWbPlaceImage = placeImageFile;
    document.addEventListener('dragover', function (e) { if (active() && e.target.closest && e.target.closest('#stage') && e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0) e.preventDefault(); }, true);
    document.addEventListener('drop', function (e) { if (!active() || !e.target.closest || !e.target.closest('#stage') || !e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return; e.preventDefault(); e.stopPropagation(); placeImageFile(e.dataTransfer.files[0], e.clientX, e.clientY); }, true);
    document.addEventListener('paste', function (e) { if (!active() || typing(e) || (e.target.closest && e.target.closest('#fcWbHelp'))) return; var items = (e.clipboardData && e.clipboardData.items) || []; for (var i = 0; i < items.length; i++) if (items[i].kind === 'file' && /^image\//.test(items[i].type)) { e.preventDefault(); placeImageFile(items[i].getAsFile()); return; } }, true);
    function closeMenus() { var m = document.getElementById('fcWbMenu'); if (m && m.parentNode) m.parentNode.removeChild(m); }
    function openMenu(fam, anchor) {
      var had = document.getElementById('fcWbMenu'); closeMenus(); if (had && had.getAttribute('data-fam') === fam) return;
      var m = document.createElement('div'); m.id = 'fcWbMenu'; m.setAttribute('data-fam', fam);
      m.innerHTML = FAM[fam].map(function (x) { return '<button type="button" data-pick="' + x[0] + '"><span class="ic">' + ICON[x[0]] + '</span><span class="nm">' + x[1] + '</span><span class="kb">' + x[2] + '</span></button>'; }).join('');
      document.body.appendChild(m);
      var r = anchor.getBoundingClientRect(); m.style.left = Math.max(8, r.left) + 'px'; m.style.bottom = (window.innerHeight - r.top + 6) + 'px';
      m.addEventListener('mousedown', function (e) { e.stopPropagation(); });
      m.addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('[data-pick]'); if (!b) return; e.preventDefault(); e.stopPropagation(); if (b.getAttribute('data-pick') === 'image') { closeMenus(); pickImage(); return; } mode = 'design'; setTool(b.getAttribute('data-pick')); });
    }
    async function act(payload, okMsg) {
      if (busy) return; busy = true;
      try { var out = await api('wb_tool', payload); refreshUi(); if (okMsg) toast(okMsg, 'success'); return out; }
      catch (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 160), 'error'); }
      finally { busy = false; }
    }
    window.__fcWbAct = act;
    function needSel() { var n = selNode(); if (!n) toast('Select a layer in the Workbench first.', 'amber'); return n; }
    var doLayout = function (m) { var n = needSel(); if (n) act({ action: 'layout', nodeId: n.id, mode: m }, m === 'remove' ? 'Auto Layout removed' : 'Auto Layout added'); };
    var doComponent = function (m) { var n = needSel(); if (n) act({ action: 'component', nodeId: n.id, mode: m }, m === 'variant' ? 'Variant added' : 'Turned into a component'); };
    var doAlign = function (m) { var n = needSel(); if (n) act({ action: 'align', nodeId: n.id, mode: m }); };
    // ---- the bar ----
    function ensureBar() {
      if (document.getElementById('fcWbTools')) return;
      var bar = document.createElement('div'); bar.id = 'fcWbTools';
      function grp(f) { return '<span class="g"><button type="button" class="mainb" data-fam="' + f + '"><span class="ic"></span></button><button type="button" class="car" data-car="' + f + '" title="More tools">▾</button></span>'; }
      bar.innerHTML =
        '<div class="row">' + grp('move') + grp('frame') + grp('shape') + grp('pen') +
        '<span class="g"><button type="button" class="mainb" data-tool="text" title="Text (T)"><span class="ic">T</span></button></span>' +
        '<span class="g"><button type="button" class="mainb" data-tool="comment" title="Comment (C)"><span class="ic">💬</span></button></span>' +
        '<span class="g"><button type="button" class="mainb" data-act="actions" title="Actions: search every command (Ctrl+/)"><span class="ic">⚡</span></button></span>' +
        '<i class="sep"></i>' +
        '<span class="g modes"><button type="button" data-mode="draw" title="Draw: freehand pencil">✎</button><button type="button" data-mode="design" title="Design">#</button><button type="button" data-mode="prototype" title="Prototype: click a layer, then the layer it should go to">↗</button><button type="button" data-mode="dev" title="Dev mode: size, position and CSS of the selected layer">&lt;/&gt;</button></span><span class="g"><button type="button" class="mainb" data-misc="parent" title="Select the parent layer"><span class="ic">\u21b0</span></button></span><i class="sep"></i><span class="g"><button type="button" class="mainb ai" data-act="help" title="Ask the Studio guide: how do I...? (Ctrl+Shift+/)"><span class="ic">\u2728</span></button></span></div>' +
        '';
      bar.addEventListener('mousedown', function (e) { e.stopPropagation(); });
      bar.addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('button'); if (!b) return;
        e.preventDefault(); e.stopPropagation();
        if (b.hasAttribute('data-car')) { openMenu(b.getAttribute('data-car'), b.parentNode); return; }
        if (b.hasAttribute('data-fam')) { mode = 'design'; setTool(G[b.getAttribute('data-fam')]); return; }
        if (b.hasAttribute('data-tool')) { mode = 'design'; setTool(b.getAttribute('data-tool')); return; }
        if (b.hasAttribute('data-mode')) { var m = b.getAttribute('data-mode'); mode = (mode === m && m !== 'design') ? 'design' : m; if (mode === 'draw') { setTool('pencil'); mode = 'draw'; } else if (mode === 'design' || mode === 'dev') { if (S.tool === 'pencil' && m !== 'draw') setTool('move'); } if (mode === 'prototype') setTool('move'); linkSrc = 0; paint(); if (mode === 'dev') devRefresh(); return; }
        if (b.getAttribute('data-act') === 'actions') { openActions(); return; }
        if (b.getAttribute('data-act') === 'help') { openHelp(); return; }
        if (b.hasAttribute('data-lay')) doLayout(b.getAttribute('data-lay'));
        else if (b.hasAttribute('data-comp')) doComponent(b.getAttribute('data-comp'));
        else if (b.hasAttribute('data-al')) doAlign(b.getAttribute('data-al'));
        else if (b.getAttribute('data-misc') === 'props') { if (window.fcWbInspectorToggle) window.fcWbInspectorToggle(); }
        else if (b.getAttribute('data-misc') === 'parent') { try { if (typeof window.targetParentComponent === 'function') window.targetParentComponent(e); } catch (_) { } }
      });
      bar.addEventListener('change', function (e) {
        var i = e.target; if (!i || !i.getAttribute || !i.getAttribute('data-num')) return;
        var n = needSel(); if (!n) return; var p = { action: 'layout', nodeId: n.id, mode: '' }; p[i.getAttribute('data-num')] = Number(i.value) || 0; act(p);
      });
      document.body.appendChild(bar);
      var css = document.createElement('style');
      css.textContent = '#fcWbTools{position:fixed;z-index:10040;bottom:18px;display:none;flex-direction:column;gap:5px;padding:7px 9px;border-radius:14px;background:rgba(30,30,32,.97);border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 40px rgba(0,0,0,.65);font:600 11px Inter,system-ui,sans-serif;color:#d4d4d8;max-width:calc(100vw - 380px);}' +
        '#fcWbTools .row{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}#fcWbTools .row.sub{border-top:1px solid rgba(255,255,255,.08);padding-top:5px;gap:4px;}' +
        '#fcWbTools .g{display:inline-flex;align-items:center;}#fcWbTools .g.modes{background:rgba(0,0,0,.28);border-radius:10px;padding:3px;gap:2px;}' +
        '#fcWbTools button{height:32px;min-width:30px;padding:0 9px;border-radius:9px;border:1px solid transparent;background:transparent;color:#d4d4d8;cursor:pointer;font:600 11px Inter,system-ui,sans-serif;white-space:nowrap;}' +
        '#fcWbTools .mainb{font-size:15px;min-width:34px;padding:0 8px;}#fcWbTools .car{min-width:16px;width:16px;padding:0;font-size:9px;color:#a1a1aa;margin-left:-2px;}' +
        '#fcWbTools button:hover{background:rgba(255,255,255,.09);color:#fff;}#fcWbTools .mainb.on,#fcWbTools .modes button.on{background:#10d98f;color:#06231a;border-color:#10d98f;}' +
        '#fcWbTools .modes button{height:28px;min-width:30px;font-size:13px;}#fcWbTools .sub button{height:28px;}' +
        '#fcWbTools .sep{width:1px;height:20px;background:rgba(255,255,255,.14);margin:0 4px;}' +
        '#fcWbTools label{display:inline-flex;align-items:center;gap:3px;color:#a1a1aa;font-size:10px;}#fcWbTools input{width:42px;height:24px;border-radius:6px;border:1px solid rgba(255,255,255,.14);background:#0d0f15;color:#e2e8f0;font:600 11px "JetBrains Mono",monospace;padding:0 4px;}' +
        '#stage.fc-wb-drawing{cursor:crosshair !important;}body.fc-wb-active #quickSelHud,body.fc-wb-active .quick-sel-pill{display:none !important;}' +
        '#fcWbMenu{position:fixed;z-index:10050;min-width:190px;padding:5px;border-radius:12px;background:rgba(30,30,32,.98);border:1px solid rgba(255,255,255,.14);box-shadow:0 14px 40px rgba(0,0,0,.65);display:flex;flex-direction:column;}' +
        '#fcWbMenu button{display:flex;align-items:center;gap:9px;height:32px;padding:0 10px;border:0;border-radius:8px;background:transparent;color:#e4e4e7;cursor:pointer;font:500 12px Inter,system-ui,sans-serif;text-align:left;}#fcWbMenu button:hover{background:rgba(16,217,143,.18);}#fcWbMenu .ic{width:18px;text-align:center;}#fcWbMenu .nm{flex:1;}#fcWbMenu .kb{color:#71717a;font-size:10.5px;}' +
        '#fcWbActions{position:fixed;z-index:10060;width:420px;max-width:calc(100vw - 40px);padding:8px;border-radius:14px;background:rgba(30,30,32,.99);border:1px solid rgba(255,255,255,.16);box-shadow:0 24px 64px rgba(0,0,0,.8);}' +
        '#fcWbActions input{width:100%;height:34px;border-radius:9px;border:1px solid rgba(255,255,255,.16);background:#0d0f15;color:#f4f4f5;padding:0 10px;font:500 13px Inter,system-ui,sans-serif;box-sizing:border-box;}' +
        '#fcWbActions .res{max-height:300px;overflow:auto;margin-top:6px;display:flex;flex-direction:column;gap:2px;}#fcWbActions .res button{display:flex;gap:10px;align-items:baseline;padding:6px 9px;border:0;border-radius:8px;background:transparent;color:#e4e4e7;cursor:pointer;text-align:left;font:500 12px Inter,system-ui,sans-serif;}#fcWbActions .res button:hover{background:rgba(16,217,143,.18);}#fcWbActions .res b{font:600 11px "JetBrains Mono",monospace;color:#10d98f;white-space:nowrap;}#fcWbActions .res span{color:#a1a1aa;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}' +
        '#fcWbDev{position:fixed;z-index:10030;right:14px;top:110px;width:300px;max-height:calc(100vh - 260px);overflow:auto;padding:12px;border-radius:12px;background:rgba(30,30,32,.97);border:1px solid rgba(255,255,255,.14);box-shadow:0 14px 40px rgba(0,0,0,.6);color:#d4d4d8;font:500 11.5px Inter,system-ui,sans-serif;display:none;}' +
        '#fcWbDev h4{margin:0 0 8px;font:700 12px Inter,sans-serif;color:#fff;}#fcWbDev .kv{display:grid;grid-template-columns:70px 1fr;gap:4px 8px;margin-bottom:8px;}#fcWbDev .kv span:nth-child(odd){color:#a1a1aa;}' +
        '#fcWbDev pre{margin:0 0 8px;padding:8px;border-radius:8px;background:#0d0f15;color:#e4e4e7;font:500 11px "JetBrains Mono",monospace;white-space:pre-wrap;user-select:text;}#fcWbDev button{height:26px;padding:0 10px;border-radius:7px;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.06);color:#e4e4e7;cursor:pointer;font:600 11px Inter,sans-serif;}';
      var hcss = document.createElement('style');
      hcss.textContent = '#fcWbTools .ai .ic{color:#c4b5fd;}#fcWbHelp{position:fixed;z-index:10065;width:400px;max-width:calc(100vw - 24px);height:440px;max-height:calc(100vh - 120px);display:flex;flex-direction:column;border-radius:16px;background:rgba(24,24,28,.99);border:1px solid rgba(167,139,250,.45);box-shadow:0 24px 64px rgba(0,0,0,.8);font:500 12.5px Inter,system-ui,sans-serif;color:#e4e4e7;overflow:hidden;}' +
        '#fcWbHelp .hd{display:flex;align-items:center;gap:8px;padding:11px 14px;border-bottom:1px solid rgba(255,255,255,.08);}#fcWbHelp .hd b{font-size:13px;color:#ddd6fe;}#fcWbHelp .hd .sub{flex:1;color:#71717a;font-size:11px;}#fcWbHelp .hd button{height:24px;padding:0 9px;border-radius:7px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.05);color:#a1a1aa;cursor:pointer;font:600 11px Inter,sans-serif;}' +
        '#fcWbHelp .msgs{flex:1;overflow-y:auto;padding:12px 14px;display:flex;flex-direction:column;gap:9px;}#fcWbHelp .m{padding:9px 12px;border-radius:12px;line-height:1.5;max-width:92%;}#fcWbHelp .m.u{align-self:flex-end;background:rgba(124,58,237,.3);color:#f5f3ff;}#fcWbHelp .m.a{align-self:flex-start;background:rgba(255,255,255,.06);}' +
        '#fcWbHelp .m code{background:rgba(0,0,0,.35);padding:1px 5px;border-radius:5px;font:500 11.5px "JetBrains Mono",monospace;}#fcWbHelp .m pre{margin:6px 0;padding:8px;border-radius:8px;background:rgba(0,0,0,.4);white-space:pre-wrap;font:500 11.5px "JetBrains Mono",monospace;}' +
        '#fcWbHelp .intro{color:#a1a1aa;text-align:center;margin:20px 0 6px;}#fcWbHelp .chips{display:flex;flex-direction:column;gap:6px;}#fcWbHelp .chips button{padding:8px 11px;border-radius:10px;border:1px solid rgba(167,139,250,.35);background:rgba(124,58,237,.12);color:#ddd6fe;cursor:pointer;text-align:left;font:500 12px Inter,sans-serif;}#fcWbHelp .chips button:hover{background:rgba(124,58,237,.25);}' +
        '#fcWbHelp .thumbs{gap:8px;padding:8px 12px 0;flex-wrap:wrap;}#fcWbHelp .th{position:relative;width:58px;height:44px;border-radius:8px;overflow:hidden;border:1px solid rgba(255,255,255,.18);}#fcWbHelp .th img{width:100%;height:100%;object-fit:cover;}#fcWbHelp .th button{position:absolute;top:1px;right:1px;width:16px;height:16px;border-radius:50%;border:0;background:rgba(0,0,0,.7);color:#fff;font-size:9px;cursor:pointer;padding:0;}#fcWbHelp .pics{display:flex;gap:5px;flex-wrap:wrap;margin-bottom:6px;}#fcWbHelp .pics img{max-width:160px;max-height:100px;border-radius:7px;border:1px solid rgba(255,255,255,.2);}' +
        '#fcWbHelp form .ic{height:34px;width:34px;padding:0;border-radius:9px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);color:#d4d4d8;cursor:pointer;font-size:15px;}#fcWbHelp form .ic:hover{background:rgba(167,139,250,.2);}' +
        '#fcWbHelp form{display:flex;gap:6px;padding:10px 12px;border-top:1px solid rgba(255,255,255,.08);}#fcWbHelp form input{flex:1;height:34px;border-radius:9px;border:1px solid rgba(255,255,255,.14);background:#0d0f15;color:#f4f4f5;padding:0 11px;font:500 13px Inter,sans-serif;outline:none;}#fcWbHelp form input:focus{border-color:#a78bfa;}#fcWbHelp form button.go{height:34px;padding:0 14px;border-radius:9px;border:0;background:#7c3aed;color:#fff;font:700 12px Inter,sans-serif;cursor:pointer;}';
      document.head.appendChild(hcss);
      document.head.appendChild(css);
      var dev = document.createElement('div'); dev.id = 'fcWbDev'; dev.style.display = 'none'; document.body.appendChild(dev);
      dev.addEventListener('mousedown', function (e) { e.stopPropagation(); });
      dev.addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('[data-copycss]'); if (b) { try { navigator.clipboard.writeText(dev.querySelector('pre').textContent); toast('CSS copied', 'success'); } catch (_) { } } });
    }
    // ---- Dev mode: size / position / CSS of the selected layer ----
    var devKey = '';
    async function devRefresh() {
      if (window.fcWbInspectorShowCode) { window.fcWbInspectorShowCode(); } return;                // the Code section now lives in the Design panel on the right
      var dev = document.getElementById('fcWbDev'); if (!dev || mode !== 'dev') return;
      var n = selNode(); if (!n) { dev.innerHTML = '<h4>Dev mode</h4><div style="color:#a1a1aa">Select a layer in the Workbench to see its size, position and CSS.</div>'; return; }
      var key = n.id + ':' + (typeof latestRev !== 'undefined' ? latestRev : ''); if (key === devKey) return; devKey = key;
      var full = n; try { var r = await fetch('/api/node-subtree?id=' + encodeURIComponent(n.id), { cache: 'no-store' }); var d = await r.json(); if (d && d.ok && d.node) full = d.node; } catch (_) { }
      var ab = full.absoluteBounds || n.absoluteBounds || {}; var sb = secBounds() || { x: 0, y: 0 };
      var fill = ''; try { var f0 = (full.fills || []).filter(function (f) { return f && f.type === 'solid'; })[0]; if (f0) fill = String(f0.color).toUpperCase(); } catch (_) { }
      var css = ['/* ' + (full.name || 'Layer') + ' */', 'width: ' + Math.round(ab.width || 0) + 'px;', 'height: ' + Math.round(ab.height || 0) + 'px;'];
      if (fill && full.type !== 'TEXT') css.push('background: ' + fill + ';'); if (fill && full.type === 'TEXT') css.push('color: ' + fill + ';');
      if (typeof full.cornerRadius === 'number' && full.cornerRadius) css.push('border-radius: ' + full.cornerRadius + 'px;');
      if (full.fontSize) css.push('font-size: ' + full.fontSize + 'px;'); if (full.fontFamily) css.push('font-family: ' + full.fontFamily + ';');
      var rows = [['Type', full.type], ['Width', Math.round(ab.width || 0)], ['Height', Math.round(ab.height || 0)], ['Left', Math.round((ab.x || 0) - sb.x)], ['Top', Math.round((ab.y || 0) - sb.y)], ['Fill', fill || '—']];
      dev.innerHTML = '<h4>' + esc(full.name || 'Layer') + '</h4><div class="kv">' + rows.map(function (x) { return '<span>' + x[0] + '</span><span>' + esc(x[1]) + '</span>'; }).join('') + '</div><pre>' + esc(css.join('\n')) + '</pre><button type="button" data-copycss="1">Copy CSS</button>';
    }
    // ---- Actions (⚡): search every engine command that is safe inside the Workbench ----
    function closeActions() { var a = document.getElementById('fcWbActions'); if (a && a.parentNode) a.parentNode.removeChild(a); }
    function openActions() {
      if (document.getElementById('fcWbActions')) { closeActions(); return; }
      var a = document.createElement('div'); a.id = 'fcWbActions';
      a.innerHTML = '<input type="text" placeholder="Search actions, e.g. flatten, align, outline stroke…" autofocus><div class="res"></div>';
      document.body.appendChild(a);
      var bar = document.getElementById('fcWbTools'); var br = bar.getBoundingClientRect();
      a.style.left = Math.max(10, br.left) + 'px'; a.style.bottom = (window.innerHeight - br.top + 8) + 'px';
      var inp = a.querySelector('input'), res = a.querySelector('.res'), timer = 0;
      function search() {
        api('wb_tool', { action: 'commands', query: inp.value.trim() }).then(function (d) {
          var list = (d && d.commands) || [];
          res.innerHTML = list.length ? list.map(function (c) { return '<button type="button" data-cmd="' + esc(c.id) + '"><b>' + esc(c.id) + '</b><span>' + esc(c.label) + '</span></button>'; }).join('') : '<div style="padding:8px;color:#a1a1aa">No matching actions.</div>';
        }).catch(function () { });
      }
      inp.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(search, 180); });
      inp.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeActions(); e.stopPropagation(); });
      a.addEventListener('mousedown', function (e) { e.stopPropagation(); });
      a.addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('[data-cmd]'); if (!b) return;
        var n = needSel(); if (!n) return;
        closeActions(); act({ action: 'command', nodeId: n.id, command: b.getAttribute('data-cmd') }, b.getAttribute('data-cmd') + ' applied');
      });
      search(); setTimeout(function () { inp.focus(); }, 30);
    }
    // ---- Studio guide: a small chat for "how do I use FigCraft Studio?" questions (it explains; it never edits anything) ----
    var helpImgs = [];
    function shrinkImage(file, cb) {
      var rd = new FileReader();
      rd.onload = function () { var im = new Image(); im.onload = function () { var mx = 1400, k = Math.min(1, mx / Math.max(im.width, im.height)), c = document.createElement('canvas'); c.width = Math.round(im.width * k); c.height = Math.round(im.height * k); c.getContext('2d').drawImage(im, 0, 0, c.width, c.height); cb(c.toDataURL('image/jpeg', 0.82)); }; im.onerror = function () { toast('Could not read that image.', 'amber'); }; im.src = rd.result; };
      rd.readAsDataURL(file);
    }
    function addHelpImage(file) { if (!file || !/^image\//.test(file.type)) return; if (helpImgs.length >= 3) { toast('You can attach up to 3 screenshots.', 'amber'); return; } shrinkImage(file, function (url) { helpImgs.push(url); renderThumbs(); }); }
    function renderThumbs() { var a = document.getElementById('fcWbHelp'); if (!a) return; var t = a.querySelector('.thumbs'); t.style.display = helpImgs.length ? 'flex' : 'none'; t.innerHTML = helpImgs.map(function (u, i) { return '<span class="th"><img src="' + u + '"><button type="button" data-rmimg="' + i + '" title="Remove">\u2715</button></span>'; }).join(''); }
    async function captureCanvas() {
      try { var id = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? isolatedRootNode.id : 0; var r = await fetch('/api/canvas.png?rev=help' + Date.now() + (id ? '&isolate=' + encodeURIComponent(id) : '')); if (!r.ok) throw new Error('render failed'); var b = await r.blob(); addHelpImage(new File([b], 'canvas.png', { type: 'image/png' })); toast('Canvas view attached', 'info'); }
      catch (err) { toast('\u2715 Could not capture the canvas.', 'error'); }
    }
    var helpHist = []; try { helpHist = JSON.parse(localStorage.getItem('fcWbHelpHist') || '[]').slice(-20); } catch (_) { }
    function md(t) {
      var h = esc(t).replace(/```([\s\S]*?)```/g, '<pre>$1</pre>').replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|\n)[*-] (.+)/g, '$1\u2022 $2');
      return h.replace(/\n/g, '<br>');
    }
    function renderHelp() {
      var a = document.getElementById('fcWbHelp'); if (!a) return; var box = a.querySelector('.msgs');
      box.innerHTML = helpHist.length ? helpHist.map(function (m) { return '<div class="m ' + (m.role === 'user' ? 'u' : 'a') + '">' + ((m.imgs && m.imgs.length) ? '<div class="pics">' + m.imgs.map(function (u) { return '<img src="' + u + '">'; }).join('') + '</div>' : '') + (m.role === 'user' ? esc(m.text) : md(m.text)) + '</div>'; }).join('') :
        '<div class="intro">Hi! Ask me how to do anything in FigCraft Studio.</div><div class="chips">' + ['How do I select several layers?', 'How do I sync my changes to the wireframe?', 'How do I make a component?', 'What are the keyboard shortcuts?'].map(function (q) { return '<button type="button" data-q="' + esc(q) + '">' + esc(q) + '</button>'; }).join('') + '</div>';
      box.scrollTop = box.scrollHeight;
    }
    async function askHelp(q) {
      q = String(q || '').trim(); if (!q && !helpImgs.length) return;
      var a = document.getElementById('fcWbHelp'); var inp = a.querySelector('input'); inp.value = '';
      var sendImgs = helpImgs.slice(); helpImgs = []; renderThumbs();
      var hist = helpHist.slice(-8).map(function (m) { return { role: m.role, text: m.text }; }); helpHist.push({ role: 'user', text: q || '(screenshot)', imgs: sendImgs }); helpHist.push({ role: 'ai', text: '\u2026', pending: true }); renderHelp();
      var ctx = { inWorkbench: active(), tool: S.tool, selectedLayers: (window.__fcWbMulti && window.__fcWbMulti.ids.length) || 0, targets: window.fcWbTour ? window.fcWbTour.targets() : undefined };
      try {
        var res = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, studioPort: PORT, op: 'help_ask', question: q, history: hist, context: ctx, images: sendImgs.map(function (u) { return { mime: 'image/jpeg', data: u }; }) }) });
        var d = await res.json(); helpHist.pop(); var tour = d && d.ok && d.steps && d.steps.length && window.fcWbTour; helpHist.push({ role: 'ai', text: d && d.ok ? d.answer + (tour ? '\n\n\u25b6 Follow the highlighted steps on screen.' : '') : ('Sorry, I could not answer that. ' + ((d && d.error) || '')) }); if (tour) setTimeout(function () { closeHelp(); window.fcWbTour.start(d.steps); }, 700);
      } catch (err) { helpHist.pop(); helpHist.push({ role: 'ai', text: 'Sorry, I could not reach the assistant. ' + String((err && err.message) || err) }); }
      try { localStorage.setItem('fcWbHelpHist', JSON.stringify(helpHist.slice(-20).map(function (m) { return { role: m.role, text: m.text }; }))); } catch (_) { }
      renderHelp();
    }
    function closeHelp() { var a = document.getElementById('fcWbHelp'); if (a && a.parentNode) a.parentNode.removeChild(a); }
    function openHelp() {
      if (document.getElementById('fcWbHelp')) { closeHelp(); return; }
      var a = document.createElement('div'); a.id = 'fcWbHelp';
      a.innerHTML = '<div class="hd"><b>\u2728 Studio guide</b><span class="sub">ask how to use FigCraft Studio</span><button type="button" data-clear title="Clear the conversation">Clear</button><button type="button" data-x title="Close">\u2715</button></div><div class="msgs"></div><div class="thumbs" style="display:none"></div><form><button type="button" class="ic" data-attach title="Attach a screenshot or image">\ud83d\udcce</button><button type="button" class="ic" data-capture title="Attach what the canvas shows right now">\ud83d\udcf7</button><input type="text" placeholder="Ask a question\u2026 (paste or drop a screenshot)" maxlength="400" autocomplete="off"><button type="submit" class="go">Ask</button></form>';
      document.body.appendChild(a);
      var bar = document.getElementById('fcWbTools'), br = bar.getBoundingClientRect(), aw = a.offsetWidth || 400;
      a.style.left = Math.max(10, Math.min(window.innerWidth - aw - 10, br.right - aw)) + 'px'; a.style.bottom = (window.innerHeight - br.top + 8) + 'px';
      ['mousedown', 'keydown', 'keyup', 'wheel'].forEach(function (ev) { a.addEventListener(ev, function (e) { e.stopPropagation(); }); });
      a.addEventListener('click', function (e) { var t = e.target; if (t.closest('[data-x]')) closeHelp(); else if (t.closest('[data-clear]')) { helpHist = []; try { localStorage.removeItem('fcWbHelpHist'); } catch (_) { } renderHelp(); } else { var q = t.closest('[data-q]'); if (q) askHelp(q.getAttribute('data-q')); else if (t.closest('[data-attach]')) { var fi = document.createElement('input'); fi.type = 'file'; fi.accept = 'image/*'; fi.multiple = true; fi.style.display = 'none'; document.body.appendChild(fi); fi.addEventListener('change', function () { Array.prototype.forEach.call(fi.files || [], addHelpImage); setTimeout(function () { fi.remove(); }, 800); }); fi.click(); } else if (t.closest('[data-capture]')) captureCanvas(); else { var rm = t.closest('[data-rmimg]'); if (rm) { helpImgs.splice(Number(rm.getAttribute('data-rmimg')), 1); renderThumbs(); } } } });
      a.addEventListener('paste', function (e) { var items = (e.clipboardData && e.clipboardData.items) || []; var got = false; for (var i = 0; i < items.length; i++) if (items[i].kind === 'file' && /^image\//.test(items[i].type)) { addHelpImage(items[i].getAsFile()); got = true; } if (got) { e.preventDefault(); e.stopPropagation(); } }, true);
      a.addEventListener('dragover', function (e) { e.preventDefault(); }); a.addEventListener('drop', function (e) { e.preventDefault(); e.stopPropagation(); Array.prototype.forEach.call((e.dataTransfer && e.dataTransfer.files) || [], addHelpImage); });
      a.querySelector('form').addEventListener('submit', function (e) { e.preventDefault(); askHelp(a.querySelector('input').value); });
      a.querySelector('input').addEventListener('keydown', function (e) { if (e.key === 'Escape') closeHelp(); });
      renderHelp(); renderThumbs(); setTimeout(function () { a.querySelector('input').focus(); }, 40);
    }
    window.fcWbOpenHelp = openHelp;
    function place() {
      ensureBar(); var bar = document.getElementById('fcWbTools'); if (!bar) return;
      if (!active()) { bar.style.display = 'none'; closeMenus(); closeActions(); closeHelp(); if (S.tool !== 'move' || mode !== 'design') { S.tool = 'move'; mode = 'design'; } var dv = document.getElementById('fcWbDev'); if (dv) dv.style.display = 'none'; return; }
      var st = document.getElementById('stage'); var r = st ? st.getBoundingClientRect() : null;
      bar.style.display = 'flex';
      if (r) { var w = bar.offsetWidth || 700; var ins = document.getElementById('fcWbInsp'); var rw = r.width - ((ins && ins.classList.contains('open')) ? 316 : 0); bar.style.left = Math.max(8, r.left + (rw - w) / 2) + 'px'; bar.style.maxWidth = Math.max(420, rw - 24) + 'px'; }
      var n = selNode(), ly = n && n.layout;
      Array.prototype.forEach.call(bar.querySelectorAll('[data-num]'), function (i) {
        if (document.activeElement === i) return;
        var v = ly && typeof ly === 'object' ? ly[i.getAttribute('data-num')] : null; if (Array.isArray(v)) v = v[0];
        i.value = (v === null || v === undefined || typeof v === 'object') ? '' : v;
      });
      paint();
    }
    setInterval(place, 300);
    // ---- drawing on the Workbench canvas ----
    function overlay() {
      var l = document.getElementById('fcWbDraw'); if (l) return l;
      var sb = document.getElementById('selBox'); var host = sb && sb.parentNode; if (!host) return null;
      l = document.createElement('div'); l.id = 'fcWbDraw'; l.style.cssText = 'position:absolute;display:none;pointer-events:none;border:2px solid #10d98f;background:rgba(16,217,143,.10);z-index:46;box-sizing:border-box;';
      host.appendChild(l); return l;
    }
    function lineOverlay() {
      var l = document.getElementById('fcWbDrawLn'); if (l) return l;
      var sb = document.getElementById('selBox'); var host = sb && sb.parentNode; if (!host) return null;
      l = document.createElement('div'); l.id = 'fcWbDrawLn'; l.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none;z-index:46;';
      l.innerHTML = '<svg style="position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible"><polyline fill="none" stroke="#10d98f" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points=""/></svg>';
      host.appendChild(l); return l;
    }
    function nat(p, x, y) { return [((x - p.cb.minX) * p.img.naturalWidth / p.cb.width), ((y - p.cb.minY) * p.img.naturalHeight / p.cb.height)]; }
    function drawPoly(pts) { var l = lineOverlay(); if (!l) return; var p = pagePt(0, 0); if (!p) return; l.querySelector('polyline').setAttribute('points', pts.map(function (q) { var n = nat(p, q[0], q[1]); return n[0] + ',' + n[1]; }).join(' ')); }
    function nodesInside(list, out) { (list || []).forEach(function (n) { if (!n) return; out.push(n); nodesInside(n.children, out); }); }
    function containerAt(pt) {
      var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
      var sec = window.__fcWbOnPage ? { children: tree } : ((typeof findNodeById === 'function') ? findNodeById(tree, Number(S.sectionId)) : null);
      var best = null, bestA = Infinity;
      (sec && sec.children || []).forEach(function (top) {
        var full = top;
        if (S.sandboxes[String(top.id)] && S.copyTrees[String(top.id)] && S.copyTrees[String(top.id)].node) full = S.copyTrees[String(top.id)].node;
        var all = []; nodesInside([full], all);
        all.forEach(function (n) {
          var b = n.absoluteBounds; if (!b || isChrome(n.id) || (n.type !== 'FRAME' && n.type !== 'COMPONENT')) return;
          if (pt.x >= b.x && pt.x <= b.x + b.width && pt.y >= b.y && pt.y <= b.y + b.height && b.width * b.height < bestA) { best = n; bestA = b.width * b.height; }
        });
      });
      return best ? Number(best.id) : 0;
    }
    function hitLayer(pt) {                                                               // deepest known layer under a point (for Prototype links)
      var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
      var sec = window.__fcWbOnPage ? { children: tree } : ((typeof findNodeById === 'function') ? findNodeById(tree, Number(S.sectionId)) : null), best = null, bestA = Infinity;
      (sec && sec.children || []).forEach(function (top) {
        var full = (S.sandboxes[String(top.id)] && S.copyTrees[String(top.id)] && S.copyTrees[String(top.id)].node) || top, all = []; nodesInside([full], all);
        all.forEach(function (n) { var b = n.absoluteBounds; if (!b || isChrome(n.id)) return; if (pt.x >= b.x && pt.x <= b.x + b.width && pt.y >= b.y && pt.y <= b.y + b.height && b.width * b.height < bestA) { best = n; bestA = b.width * b.height; } });
      });
      return best;
    }
    async function finishCreate(payload) {
      setTool('move'); mode = 'design';
      var out = await act(payload);
      if (out && out.nodeId) setTimeout(async function () {
        try { if (typeof pollState === 'function') await pollState(true); window.__fcUnifiedBypass = true; if (typeof selectLayer === 'function') await selectLayer(out.nodeId, false); } catch (_) { }
        finally { window.__fcUnifiedBypass = false; }
      }, 350);
    }
    function stageMouseDown(ev) {
      if (ev.button !== 0 || !active()) return false;
      var st = document.getElementById('stage'); if (!st || !ev.target.closest || !ev.target.closest('#stage') || ev.target.closest('#fcWbTools, #fcWbMenu, #fcWbActions, #fcWbDev, .fc-wb-rh, button, input')) return false;
      return true;
    }
    document.addEventListener('mousedown', function (ev) {
      if (!stageMouseDown(ev)) return;
      var t = S.tool;
      var needsPick = (mode === 'prototype');
      if (!needsPick && (t === 'move' || t === 'scale') && mode !== 'draw') return;
      var sb = secBounds(), p = pagePt(ev.clientX, ev.clientY); if (!sb || !p) return;
      ev.preventDefault(); ev.stopPropagation(); ev.stopImmediatePropagation();
      if (p.x < sb.x || p.y < sb.y || p.x > sb.x + sb.width || p.y > sb.y + sb.height) { toast('Work inside the Workbench frame.', 'amber'); return; }
      if (needsPick) {                                                                     // Prototype: source, then destination
        var hit = hitLayer(p); if (!hit) { toast('Click a layer.', 'amber'); return; }
        if (!linkSrc) { linkSrc = Number(hit.id); toast('Now click the layer it should go to.', 'info'); }
        else if (Number(hit.id) === linkSrc) { linkSrc = 0; }
        else { var src = linkSrc; linkSrc = 0; act({ action: 'link', nodeId: src, dest: Number(hit.id) }, 'Link added: click → ' + (hit.name || 'layer')); }
        return;
      }
      if (t === 'pen') {                                                                   // Pen: each click adds a point; Enter / double-click finishes
        penPts = penPts || []; penPts.push([p.x, p.y]); drawPoly(penPts);
        if (ev.detail >= 2 && penPts.length >= 2) { var pts = penPts.slice(0, -1); penPts = null; drawPoly([]); finishCreate({ action: 'create', kind: 'vector', points: pts, parentId: containerAt(p) }); }
        return;
      }
      if (t === 'comment') { var tx = window.prompt('Comment', ''); if (tx) act({ action: 'comment', x: p.x, y: p.y, text: tx }, 'Comment added'); setTool('move'); return; }
      draw = { x0: ev.clientX, y0: ev.clientY, p0: p, tool: (mode === 'draw' ? 'pencil' : t), pts: [[p.x, p.y]] };
    }, true);
    window.addEventListener('mousemove', function (e) {
      if (!draw) return;
      var p = pagePt(e.clientX, e.clientY); if (!p) return;
      if (draw.tool === 'pencil') { var lp = draw.pts[draw.pts.length - 1]; if (Math.hypot(p.x - lp[0], p.y - lp[1]) > 3 * p.kx) { draw.pts.push([p.x, p.y]); drawPoly(draw.pts); } return; }
      if (draw.tool === 'text') return;
      var g = overlay(); if (!g) return;
      if (draw.tool === 'line' || draw.tool === 'arrow') { drawPoly([[draw.p0.x, draw.p0.y], [p.x, p.y]]); return; }
      var x = Math.min(draw.p0.x, p.x), y = Math.min(draw.p0.y, p.y), w = Math.abs(p.x - draw.p0.x), h = Math.abs(p.y - draw.p0.y);
      var kx = p.img.naturalWidth / p.cb.width, ky = p.img.naturalHeight / p.cb.height;
      g.style.display = 'block'; g.style.left = ((x - p.cb.minX) * kx) + 'px'; g.style.top = ((y - p.cb.minY) * ky) + 'px'; g.style.width = (w * kx) + 'px'; g.style.height = (h * ky) + 'px';
      g.style.borderRadius = draw.tool === 'ellipse' ? '50%' : '0';
    }, true);
    window.addEventListener('mouseup', async function (e) {
      if (!draw) return;
      var d = draw; draw = null;
      var g = document.getElementById('fcWbDraw'); if (g) g.style.display = 'none'; drawPoly([]);
      var p = pagePt(e.clientX, e.clientY) || d.p0;
      var tiny = Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 5;
      var parent = containerAt(d.p0);
      if (d.tool === 'pencil') { if (d.pts.length >= 2) finishCreate({ action: 'create', kind: 'vector', points: d.pts, parentId: parent }); return; }
      if (d.tool === 'line' || d.tool === 'arrow') {
        var dx = p.x - d.p0.x, dy = p.y - d.p0.y; if (tiny) { dx = 160; dy = 0; }
        finishCreate({ action: 'create', kind: d.tool, x: d.p0.x, y: d.p0.y, length: Math.hypot(dx, dy), rotation: Math.atan2(dy, dx) * 180 / Math.PI, parentId: parent }); return;
      }
      var x = Math.min(d.p0.x, p.x), y = Math.min(d.p0.y, p.y), w = Math.abs(p.x - d.p0.x), h = Math.abs(p.y - d.p0.y);
      if (tiny) { x = d.p0.x; y = d.p0.y; w = d.tool === 'frame' ? 200 : 120; h = d.tool === 'frame' ? 150 : 94; }
      var payload = { action: 'create', kind: d.tool, x: x, y: y, width: w, height: h, parentId: parent };
      if (d.tool === 'text') { var t = window.prompt('Text', 'Text'); if (t === null) return; payload.text = t; }
      finishCreate(payload);
    }, true);
    document.addEventListener('keydown', function (e) {                                  // Pen: Enter finishes, Esc cancels
      if (!active() || typing(e)) return;
      if (S.tool === 'pen' && penPts && penPts.length) {
        if (e.key === 'Enter' && penPts.length >= 2) { var pts = penPts; penPts = null; drawPoly([]); finishCreate({ action: 'create', kind: 'vector', points: pts, parentId: 0 }); e.preventDefault(); e.stopImmediatePropagation(); return; }
        if (e.key === 'Escape') { penPts = null; drawPoly([]); e.preventDefault(); e.stopImmediatePropagation(); return; }
      }
    }, true);
    // ---- shortcuts ----
    document.addEventListener('keydown', function (e) {
      if (!active() || typing(e)) return;
      var k = (e.key || '').toLowerCase(), hit = true;
      if (!e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && KEYS[k]) { mode = 'design'; setTool(KEYS[k]); }
      else if (e.shiftKey && !e.ctrlKey && !e.altKey && k === 's') { mode = 'design'; setTool('section'); }
      else if (e.shiftKey && !e.ctrlKey && !e.altKey && k === 'l') { mode = 'design'; setTool('arrow'); }
      else if (e.shiftKey && !e.ctrlKey && !e.altKey && k === 'p') { mode = 'design'; setTool('pencil'); }
      else if (e.shiftKey && !e.ctrlKey && !e.altKey && k === 'i') pickImage();
      else if ((e.ctrlKey || e.metaKey) && e.shiftKey && k === '/') openHelp();
      else if ((e.ctrlKey || e.metaKey) && k === '/') openActions();
      else if (k === 'escape' && document.getElementById('fcWbHelp')) closeHelp();
      else if (k === 'escape' && (S.tool !== 'move' || mode !== 'design')) { mode = 'design'; setTool('move'); }
      else if (e.shiftKey && !e.altKey && !e.ctrlKey && k === 'a') { var n = selNode(); doLayout(n && n.layout && n.layout.mode && n.layout.mode !== 'none' ? 'remove' : 'horizontal'); }
      else if (e.altKey && e.shiftKey && k === 'a') doLayout('remove');
      else if ((e.ctrlKey || e.metaKey) && e.altKey && k === 'k') doComponent('create');
      else hit = false;
      if (hit) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); }
    }, true);
    document.addEventListener('mousedown', function (e) { if (!e.target.closest || !e.target.closest('#fcWbMenu, #fcWbTools')) closeMenus(); }, true);
    window.__fcWbTool = function () { return S.tool; };
  })();
  // ---- multi-selection model, shared by the canvas, the layer list and the right panel ----
  var M = window.__fcWbMulti = { ids: [], rev: 0, ghost: null };
  M.has = function (id) { return M.ids.indexOf(Number(id)) >= 0; };
  M.set = function (arr) { var u = []; (arr || []).forEach(function (x) { x = Number(x); if (x && u.indexOf(x) < 0) u.push(x); }); M.ids = u; M.rev++; };
  M.toggle = function (id) { id = Number(id); var i = M.ids.indexOf(id); if (i >= 0) M.ids.splice(i, 1); else M.ids.push(id); M.rev++; };

  // ---- Workbench canvas: select (shift-click / drag-box multi-select), move, scale, resize handles, smart guides, spacing labels, keyboard ----
  (function () {
    var drag = null, marq = null, rz = null, spaceDown = false;
    function stageEl() { return document.getElementById('stage'); }
    function pagePoint(cx, cy) {
      var img = document.getElementById('canvasImg');
      if (!img || !img.naturalWidth || typeof window.getActiveBounds !== 'function') return null;
      var r = img.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return null;
      var cb = window.getActiveBounds(); if (!cb || !cb.width) return null;
      return { x: cb.minX + (cx - r.left) / r.width * cb.width, y: cb.minY + (cy - r.top) / r.height * cb.height, kx: cb.width / r.width, ky: cb.height / r.height, f: r.width / img.naturalWidth, cb: cb, img: img };
    }
    function inside(b, p) { return Boolean(b && p.x >= b.x && p.x <= b.x + b.width && p.y >= b.y && p.y <= b.y + b.height); }
    function liveTree() { return (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : []; }
    function nodeById(id) {
      id = Number(id); var n = (typeof findNodeById === 'function') ? findNodeById(liveTree(), id) : null; if (n && n.absoluteBounds) return n;
      for (var k in S.copyTrees) { var f = S.copyTrees[k] && S.copyTrees[k].node ? findIn(S.copyTrees[k].node, id) : null; if (f) return f; }
      return n;
    }
    function primary() { var n = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null; return (n && Number(n.id) !== Number(S.sectionId) && !isChrome(n.id)) ? n : null; }
    function members() { return M.ids.map(nodeById).filter(function (n) { return n && n.absoluteBounds; }); }
    function union(ns) {
      var x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
      ns.forEach(function (n) { var b = n.absoluteBounds; x1 = Math.min(x1, b.x); y1 = Math.min(y1, b.y); x2 = Math.max(x2, b.x + b.width); y2 = Math.max(y2, b.y + b.height); });
      return { x: x1, y: y1, width: x2 - x1, height: y2 - y1 };
    }
    function secRoot() { var iso = (typeof isolatedRootNode !== 'undefined') ? isolatedRootNode : null; if (!iso && window.__fcWbOnPage) return { id: -1, children: liveTree() }; if (!iso) return null; var live = (typeof findNodeById === 'function') ? findNodeById(liveTree(), Number(iso.id)) : null; return live || iso; }
    function selectOnly(t) {
      M.set([t.id]);
      try {
        var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(liveTree(), t.id) || [t]) : [t];
        window.__fcUnifiedBypass = true;      // select WITHOUT the Studio's "selecting a layer isolates it": the Workbench stays on screen
        Promise.resolve(typeof applyInstantNodeSelection === 'function' ? applyInstantNodeSelection(t, chain) : null).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; });
      } catch (_) { window.__fcUnifiedBypass = false; }
    }
    function selectMany(ids) {
      M.set(ids); var last = ids.length ? nodeById(ids[ids.length - 1]) : null;
      try {
        window.__fcUnifiedBypass = true;
        Promise.resolve(typeof applyInstantNodeSelection === 'function' ? applyInstantNodeSelection(last, last ? [last] : []) : null).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; });
      } catch (_) { window.__fcUnifiedBypass = false; }
    }
    window.__fcWbSelectMany = selectMany;
    function pickTarget(p, preferMembers) {
      var root = secRoot(); if (!root) return null;
      if (preferMembers) { var ms = members(); for (var j = ms.length - 1; j >= 0; j--) if (inside(ms[j].absoluteBounds, p)) return ms[j]; }
      var pr = primary();
      if (pr && Number(pr.id) !== Number(root.id) && inside(pr.absoluteBounds, p)) return pr;               // already-selected layer under the pointer
      var kids = root.children || [];
      for (var i = kids.length - 1; i >= 0; i--) { var k = kids[i]; if (k && k.visible !== false && !isChrome(k.id) && inside(k.absoluteBounds, p)) return k; }
      return null;
    }
    // ---- smart guides + spacing ----
    function candidatesFor(nodes) {
      var ex = {}; nodes.forEach(function (n) { ex[Number(n.id)] = 1; });
      var first = nodes[0], chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(liveTree(), first.id) || []) : [];
      var parent = chain.length > 1 ? chain[chain.length - 2] : secRoot();
      var live = (parent && typeof findNodeById === 'function') ? (findNodeById(liveTree(), Number(parent.id)) || parent) : parent;
      var sibs = []; ((live && live.children) || []).forEach(function (k) { if (k && k.absoluteBounds && k.visible !== false && !ex[Number(k.id)] && !isChrome(k.id)) sibs.push(k.absoluteBounds); });
      return { sibs: sibs, parent: (live && live.absoluteBounds && !isChrome(live.id)) ? live.absoluteBounds : null };
    }
    function vOverlap(a, b) { return a.y < b.y + b.height && a.y + a.height > b.y; }
    function hOverlap(a, b) { return a.x < b.x + b.width && a.x + a.width > b.x; }
    function snapMove(d) {
      var b = d.base, tx = 6 * d.kx, ty = 6 * d.ky, all = d.cands.sibs.slice(); if (d.cands.parent) all.push(d.cands.parent);
      var mx = [b.x + d.dx, b.x + d.dx + b.width / 2, b.x + d.dx + b.width], my = [b.y + d.dy, b.y + d.dy + b.height / 2, b.y + d.dy + b.height];
      var bestX = null, bestY = null;
      all.forEach(function (c) {
        var cx = [c.x, c.x + c.width / 2, c.x + c.width], cy = [c.y, c.y + c.height / 2, c.y + c.height];
        mx.forEach(function (m) { cx.forEach(function (v) { var diff = v - m; if (Math.abs(diff) <= tx && (!bestX || Math.abs(diff) < Math.abs(bestX.diff))) bestX = { diff: diff }; }); });
        my.forEach(function (m) { cy.forEach(function (v) { var diff = v - m; if (Math.abs(diff) <= ty && (!bestY || Math.abs(diff) < Math.abs(bestY.diff))) bestY = { diff: diff }; }); });
      });
      // equal spacing: centre between two neighbours, or repeat a gap that already exists between two other layers
      var cur = { x: b.x + d.dx, y: b.y + d.dy, width: b.width, height: b.height }, sibs = d.cands.sibs, eq = false;
      if (!bestX) {
        var L = null, R = null;
        sibs.forEach(function (c) { if (!vOverlap(c, cur)) return; if (c.x + c.width <= cur.x && (!L || c.x + c.width > L.x + L.width)) L = c; if (c.x >= cur.x + cur.width && (!R || c.x < R.x)) R = c; });
        var cand = [];
        if (L && R) cand.push((L.x + L.width + R.x - cur.width) / 2);
        sibs.forEach(function (A) { sibs.forEach(function (B) { if (A === B || !vOverlap(A, B) || A.x + A.width > B.x) return; var g = B.x - (A.x + A.width); if (g < 1) return; if (L) cand.push(L.x + L.width + g); if (R) cand.push(R.x - g - cur.width); }); });
        var best = null; cand.forEach(function (t) { var diff = t - cur.x; if (Math.abs(diff) <= tx && (!best || Math.abs(diff) < Math.abs(best.diff))) best = { diff: diff }; });
        if (best) { bestX = best; eq = true; }
      }
      if (!bestY) {
        var T = null, B2 = null;
        sibs.forEach(function (c) { if (!hOverlap(c, cur)) return; if (c.y + c.height <= cur.y && (!T || c.y + c.height > T.y + T.height)) T = c; if (c.y >= cur.y + cur.height && (!B2 || c.y < B2.y)) B2 = c; });
        var cand2 = [];
        if (T && B2) cand2.push((T.y + T.height + B2.y - cur.height) / 2);
        sibs.forEach(function (A) { sibs.forEach(function (B3) { if (A === B3 || !hOverlap(A, B3) || A.y + A.height > B3.y) return; var g = B3.y - (A.y + A.height); if (g < 1) return; if (T) cand2.push(T.y + T.height + g); if (B2) cand2.push(B2.y - g - cur.height); }); });
        var best2 = null; cand2.forEach(function (t) { var diff = t - cur.y; if (Math.abs(diff) <= ty && (!best2 || Math.abs(diff) < Math.abs(best2.diff))) best2 = { diff: diff }; });
        if (best2) { bestY = best2; eq = true; }
      }
      var dx = d.dx + (bestX ? bestX.diff : 0), dy = d.dy + (bestY ? bestY.diff : 0);
      var nb = { x: b.x + dx, y: b.y + dy, width: b.width, height: b.height }, guides = [];
      all.forEach(function (c) {
        var cx = [c.x, c.x + c.width / 2, c.x + c.width], cy = [c.y, c.y + c.height / 2, c.y + c.height];
        var nx = [nb.x, nb.x + nb.width / 2, nb.x + nb.width], ny = [nb.y, nb.y + nb.height / 2, nb.y + nb.height];
        if (bestX) cx.forEach(function (v) { nx.forEach(function (m) { if (Math.abs(v - m) < 0.6) guides.push({ axis: 'x', at: v, from: Math.min(c.y, nb.y), to: Math.max(c.y + c.height, nb.y + nb.height) }); }); });
        if (bestY) cy.forEach(function (v) { ny.forEach(function (m) { if (Math.abs(v - m) < 0.6) guides.push({ axis: 'y', at: v, from: Math.min(c.x, nb.x), to: Math.max(c.x + c.width, nb.x + nb.width) }); }); });
      });
      // distance labels to the nearest neighbour on each side
      var Ln = null, Rn = null, Tn = null, Bn = null;
      sibs.forEach(function (c) {
        if (vOverlap(c, nb)) { if (c.x + c.width <= nb.x && (!Ln || c.x + c.width > Ln.x + Ln.width)) Ln = c; if (c.x >= nb.x + nb.width && (!Rn || c.x < Rn.x)) Rn = c; }
        if (hOverlap(c, nb)) { if (c.y + c.height <= nb.y && (!Tn || c.y + c.height > Tn.y + Tn.height)) Tn = c; if (c.y >= nb.y + nb.height && (!Bn || c.y < Bn.y)) Bn = c; }
      });
      function mid(a1, a2, b1, b2) { var lo = Math.max(a1, b1), hi = Math.min(a2, b2); return (lo + hi) / 2; }
      if (Ln) guides.push({ gap: 'x', x1: Ln.x + Ln.width, x2: nb.x, at: mid(Ln.y, Ln.y + Ln.height, nb.y, nb.y + nb.height), v: nb.x - (Ln.x + Ln.width), eq: eq });
      if (Rn) guides.push({ gap: 'x', x1: nb.x + nb.width, x2: Rn.x, at: mid(Rn.y, Rn.y + Rn.height, nb.y, nb.y + nb.height), v: Rn.x - (nb.x + nb.width), eq: eq });
      if (Tn) guides.push({ gap: 'y', y1: Tn.y + Tn.height, y2: nb.y, at: mid(Tn.x, Tn.x + Tn.width, nb.x, nb.x + nb.width), v: nb.y - (Tn.y + Tn.height), eq: eq });
      if (Bn) guides.push({ gap: 'y', y1: nb.y + nb.height, y2: Bn.y, at: mid(Bn.x, Bn.x + Bn.width, nb.x, nb.x + nb.width), v: Bn.y - (nb.y + nb.height), eq: eq });
      return { dx: dx, dy: dy, guides: guides };
    }
    function layerEl(id, z) {
      var l = document.getElementById(id); if (l) return l;
      var sb = document.getElementById('selBox'); var host = sb && sb.parentNode; if (!host) return null;
      l = document.createElement('div'); l.id = id; l.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;pointer-events:none;z-index:' + z + ';'; host.appendChild(l); return l;
    }
    function drawGuides(list) {
      var l = layerEl('fcSnapGuides', 40); if (!l) return;
      if (!list || !list.length) { l.innerHTML = ''; return; }
      var p = pagePoint(0, 0); if (!p) return; var cb = p.cb, f = p.f || 1, thick = Math.max(1, 1 / f);
      var kx = p.img.naturalWidth / cb.width, ky = p.img.naturalHeight / cb.height, seen = {}, html = '', fs = 10 / f;
      function badge(x, y, t, eq) { return '<b style="position:absolute;left:' + x + 'px;top:' + y + 'px;transform:translate(-50%,-50%);background:' + (eq ? '#ff2d6f' : '#ff4d6d') + ';color:#fff;font:700 ' + fs + 'px Inter,sans-serif;padding:' + (1 / f) + 'px ' + (5 / f) + 'px;border-radius:' + (4 / f) + 'px;white-space:nowrap">' + t + '</b>'; }
      list.forEach(function (g) {
        if (g.gap === 'x') { var y = (g.at - cb.minY) * ky, x1 = (g.x1 - cb.minX) * kx, x2 = (g.x2 - cb.minX) * kx; html += '<i style="position:absolute;background:#ff4d6d;left:' + x1 + 'px;top:' + (y - thick / 2) + 'px;width:' + Math.max(0, x2 - x1) + 'px;height:' + thick + 'px"></i><i style="position:absolute;background:#ff4d6d;left:' + (x1 - thick / 2) + 'px;top:' + (y - 4 / f) + 'px;width:' + thick + 'px;height:' + (8 / f) + 'px"></i><i style="position:absolute;background:#ff4d6d;left:' + (x2 - thick / 2) + 'px;top:' + (y - 4 / f) + 'px;width:' + thick + 'px;height:' + (8 / f) + 'px"></i>' + badge((x1 + x2) / 2, y - 9 / f, Math.round(g.v), g.eq); return; }
        if (g.gap === 'y') { var x = (g.at - cb.minX) * kx, y1 = (g.y1 - cb.minY) * ky, y2 = (g.y2 - cb.minY) * ky; html += '<i style="position:absolute;background:#ff4d6d;top:' + y1 + 'px;left:' + (x - thick / 2) + 'px;height:' + Math.max(0, y2 - y1) + 'px;width:' + thick + 'px"></i><i style="position:absolute;background:#ff4d6d;top:' + (y1 - thick / 2) + 'px;left:' + (x - 4 / f) + 'px;height:' + thick + 'px;width:' + (8 / f) + 'px"></i><i style="position:absolute;background:#ff4d6d;top:' + (y2 - thick / 2) + 'px;left:' + (x - 4 / f) + 'px;height:' + thick + 'px;width:' + (8 / f) + 'px"></i>' + badge(x + 14 / f, (y1 + y2) / 2, Math.round(g.v), g.eq); return; }
        var key = g.axis + ':' + Math.round(g.at * 10); if (seen[key]) return; seen[key] = 1;
        if (g.axis === 'x') html += '<i style="position:absolute;background:#ff4d6d;left:' + ((g.at - cb.minX) * kx - thick / 2) + 'px;top:' + ((g.from - cb.minY) * ky) + 'px;width:' + thick + 'px;height:' + ((g.to - g.from) * ky) + 'px"></i>';
        else html += '<i style="position:absolute;background:#ff4d6d;top:' + ((g.at - cb.minY) * ky - thick / 2) + 'px;left:' + ((g.from - cb.minX) * kx) + 'px;height:' + thick + 'px;width:' + ((g.to - g.from) * kx) + 'px"></i>';
      });
      l.innerHTML = html;
    }
    // ---- overlays: multi-selection boxes, drag-box, resize handles ----
    var HANDLES = [['nw', 0, 0], ['n', .5, 0], ['ne', 1, 0], ['e', 1, .5], ['se', 1, 1], ['s', .5, 1], ['sw', 0, 1], ['w', 0, .5]];
    var CUR = { nw: 'nwse-resize', se: 'nwse-resize', ne: 'nesw-resize', sw: 'nesw-resize', n: 'ns-resize', s: 'ns-resize', e: 'ew-resize', w: 'ew-resize' };
    function renderOverlays() {
      var multi = layerEl('fcWbMulti', 44), rzl = layerEl('fcWbRz', 47); if (!multi || !rzl) return;
      var on = Boolean(window.__fcWbActive && S.sectionId), p = on ? pagePoint(0, 0) : null;
      var secIso = on && typeof isolatedRootNode !== 'undefined' && isolatedRootNode && Number(isolatedRootNode.id) === Number(S.sectionId);
      if (!p || !secIso) { multi.innerHTML = ''; rzl.innerHTML = ''; return; }
      var ms = members(); var cb = p.cb, kx = p.img.naturalWidth / cb.width, ky = p.img.naturalHeight / cb.height, f = p.f || 1;
      var g = M.ghost || { dx: 0, dy: 0 }, html = '';
      if (ms.length > 1) {
        ms.forEach(function (n) { var b = n.absoluteBounds; html += '<i style="position:absolute;border:' + (1.5 / f) + 'px solid #818cf8;box-sizing:border-box;left:' + ((b.x + g.dx - cb.minX) * kx) + 'px;top:' + ((b.y + g.dy - cb.minY) * ky) + 'px;width:' + (b.width * kx) + 'px;height:' + (b.height * ky) + 'px"></i>'; });
        var u = union(ms); html += '<i style="position:absolute;border:' + (1 / f) + 'px dashed #a5b4fc;box-sizing:border-box;left:' + ((u.x + g.dx - cb.minX) * kx) + 'px;top:' + ((u.y + g.dy - cb.minY) * ky) + 'px;width:' + (u.width * kx) + 'px;height:' + (u.height * ky) + 'px"></i>';
        html += '<b style="position:absolute;left:' + ((u.x + g.dx - cb.minX) * kx) + 'px;top:' + ((u.y + u.height + g.dy - cb.minY) * ky + 6 / f) + 'px;background:#6366f1;color:#fff;font:700 ' + (10 / f) + 'px Inter,sans-serif;padding:' + (1 / f) + 'px ' + (6 / f) + 'px;border-radius:' + (4 / f) + 'px">' + ms.length + ' layers · ' + Math.round(u.width) + ' × ' + Math.round(u.height) + '</b>';
      }
      multi.innerHTML = html;
      // resize handles around a single selected layer
      var rh = '';
      if (ms.length === 1 && !drag && !marq) {
        var b = ms[0].absoluteBounds, hs = 9 / f;
        HANDLES.forEach(function (h) { rh += '<div class="fc-wb-rz" data-dir="' + h[0] + '" style="position:absolute;pointer-events:auto;cursor:' + CUR[h[0]] + ';width:' + hs + 'px;height:' + hs + 'px;left:' + ((b.x + b.width * h[1] - cb.minX) * kx - hs / 2) + 'px;top:' + ((b.y + b.height * h[2] - cb.minY) * ky - hs / 2) + 'px;background:#fff;border:' + (1.5 / f) + 'px solid #4f7bff;box-sizing:border-box;border-radius:' + (2 / f) + 'px"></div>'; });
      }
      if (rzl.getAttribute('data-sig') !== rh.length + ':' + (ms[0] ? Math.round(ms[0].absoluteBounds.x + ms[0].absoluteBounds.width) : 0) + ':' + p.f.toFixed(3) + ':' + (ms.length === 1 && ms[0].absoluteBounds ? Math.round(ms[0].absoluteBounds.y + ms[0].absoluteBounds.height) : 0)) {
        rzl.innerHTML = rh; rzl.setAttribute('data-sig', rh.length + ':' + (ms[0] ? Math.round(ms[0].absoluteBounds.x + ms[0].absoluteBounds.width) : 0) + ':' + p.f.toFixed(3) + ':' + (ms.length === 1 && ms[0].absoluteBounds ? Math.round(ms[0].absoluteBounds.y + ms[0].absoluteBounds.height) : 0));
      }
    }
    function ghostRect(b, label) {
      var l = layerEl('fcWbGhost', 46); if (!l) return; if (!b) { l.innerHTML = ''; return; }
      var p = pagePoint(0, 0); if (!p) return; var cb = p.cb, kx = p.img.naturalWidth / cb.width, ky = p.img.naturalHeight / cb.height, f = p.f || 1;
      l.innerHTML = '<i style="position:absolute;border:' + (1.5 / f) + 'px dashed #4f7bff;background:rgba(79,123,255,.08);box-sizing:border-box;left:' + ((b.x - cb.minX) * kx) + 'px;top:' + ((b.y - cb.minY) * ky) + 'px;width:' + (b.width * kx) + 'px;height:' + (b.height * ky) + 'px"></i>' + (label ? '<b style="position:absolute;left:' + ((b.x + b.width / 2 - cb.minX) * kx) + 'px;top:' + ((b.y + b.height - cb.minY) * ky + 10 / f) + 'px;transform:translateX(-50%);background:#4f7bff;color:#fff;font:700 ' + (10 / f) + 'px Inter,sans-serif;padding:' + (1 / f) + 'px ' + (6 / f) + 'px;border-radius:' + (4 / f) + 'px;white-space:nowrap">' + label + '</b>' : '');
    }
    setInterval(function () {                                                // keep the multi model in step with whatever else changes the selection
      try {
        if (!window.__fcWbActive) { if (M.ids.length) M.set([]); return; }
        var pr = primary();
        if (!pr) { if (M.ids.length && !drag && !marq) M.set([]); }
        else if (!M.has(pr.id)) M.set([pr.id]);
        renderOverlays();
      } catch (_) { }
    }, 160);
    // ---- keyboard ----
    function typing(e) { var t = e.target; return Boolean(t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)); }
    document.addEventListener('keydown', function (e) { if (e.code === 'Space' && !typing(e)) { spaceDown = true; if (window.__fcWbActive) e.preventDefault(); } }, true);
    document.addEventListener('keyup', function (e) { if (e.code === 'Space') spaceDown = false; }, true);
    window.addEventListener('blur', function () { spaceDown = false; });
    function act(p, m) { return window.__fcWbAct ? window.__fcWbAct(p, m) : null; }
    async function doUndoRedo(op) {
      try { var res = await fetch(BASE + '/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ appId: APP, studioPort: PORT, op: op, isolateRootId: S.sectionId || 0 }) }); await res.json().catch(function () { }); refreshUi(); toast(op === 'undo' ? '↶ Undid the last change' : '↷ Redid the change', 'info'); }
      catch (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 100), 'error'); }
    }
    document.addEventListener('keydown', function (e) {
      if (!window.__fcWbActive || typing(e)) return;
      var k = (e.key || '').toLowerCase(), mod = e.ctrlKey || e.metaKey, hit = true, ids = M.ids.slice();
      if (mod && !e.shiftKey && k === 'z') doUndoRedo('undo');
      else if (mod && (k === 'y' || (e.shiftKey && k === 'z'))) doUndoRedo('redo');
      else if (mod && k === 'a') { var root = secRoot(); selectMany(((root && root.children) || []).filter(function (n) { return n && !isChrome(n.id) && n.visible !== false; }).map(function (n) { return n.id; })); }
      else if (mod && !e.shiftKey && k === 'd') { if (ids.length) act({ action: 'duplicate', nodeIds: ids }, 'Duplicated'); }
      else if (mod && !e.shiftKey && k === 'g') { if (ids.length) act({ action: 'group', nodeIds: ids }, 'Grouped'); }
      else if (mod && e.shiftKey && k === 'g') { if (ids.length) act({ action: 'ungroup', nodeIds: ids }, 'Ungrouped'); }
      else if ((k === 'delete' || k === 'backspace') && !mod) { if (ids.length) { M.set([]); act({ action: 'delete', nodeIds: ids }, ids.length > 1 ? 'Deleted ' + ids.length + ' layers' : 'Deleted'); } }
      else if (k.indexOf('arrow') === 0 && !mod) { if (ids.length) { var st = e.shiftKey ? 10 : 1; act({ action: 'move', nodeIds: ids, dx: k === 'arrowleft' ? -st : k === 'arrowright' ? st : 0, dy: k === 'arrowup' ? -st : k === 'arrowdown' ? st : 0 }); } }
      else hit = false;
      if (hit) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); }
    }, true);
    // ---- mouse ----
    document.addEventListener('mousedown', function (ev) {                    // middle mouse pans (the stage only pans on a left press, so hand it a left press)
      if (ev.button !== 1 || !window.__fcWbActive || ev.__wbSynth) return;
      var st = stageEl(); if (!st || !ev.target || !ev.target.closest || !ev.target.closest('#stage')) return;
      ev.preventDefault(); ev.stopPropagation(); ev.stopImmediatePropagation();
      var synth = new MouseEvent('mousedown', { bubbles: true, cancelable: true, clientX: ev.clientX, clientY: ev.clientY, button: 0, buttons: 1 }); synth.__wbSynth = true; (ev.target || st).dispatchEvent(synth);
    }, true);
    document.addEventListener('mousedown', function (ev) {
      if (ev.button !== 0 || !window.__fcWbActive) return;
      var st = stageEl(); if (!st || !ev.target || !ev.target.closest || !ev.target.closest('#stage')) return;
      var rzh = ev.target.closest('.fc-wb-rz');
      if (!rzh && ev.target.closest('.fc-wb-rh, .sel-resize-zone, .quick-sel-pill, .restore-dock-btn, .canvas-pagination-bar, .web-status-pill, button, input, textarea, #fcCtxMenu')) return;
      if (ev.__wbSynth || spaceDown) return;
      var tl = window.__fcWbTool ? window.__fcWbTool() : 'move'; if (tl !== 'move' && tl !== 'scale') return;
      var p = pagePoint(ev.clientX, ev.clientY); if (!p) return;
      ev.preventDefault(); ev.stopPropagation(); ev.stopImmediatePropagation();                       // Figma mode: left-click never pans the canvas
      if (rzh) {                                                                                       // grab a resize handle
        var ms0 = members(); if (ms0.length !== 1) return;
        rz = { dir: rzh.getAttribute('data-dir'), b0: Object.assign({}, ms0[0].absoluteBounds), x0: ev.clientX, y0: ev.clientY, kx: p.kx, ky: p.ky, node: ms0[0], moved: false }; return;
      }
      var multiNow = M.ids.length > 1, mem = multiNow ? members() : [];
      var t = pickTarget(p, multiNow);
      if (!t || !t.absoluteBounds) { marq = { x0: ev.clientX, y0: ev.clientY, p0: p, shift: ev.shiftKey, moved: false }; return; }   // empty space: drag-box (a plain click clears the selection)
      if (ev.shiftKey || ev.ctrlKey || ev.metaKey) {                                                   // add / remove from the selection
        if (!M.ids.length && primary()) M.set([primary().id]);
        M.toggle(t.id);
        if (M.ids.length) { var lastN = nodeById(M.ids[M.ids.length - 1]); try { window.__fcUnifiedBypass = true; Promise.resolve(applyInstantNodeSelection(lastN, [lastN])).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; }); } catch (_) { window.__fcUnifiedBypass = false; } }
        else { try { applyInstantNodeSelection(null, []); } catch (_) { } }
        return;
      }
      var group = (multiNow && M.has(t.id)) ? mem : null;
      if (!group) { selectOnly(t); group = [t]; }
      var base = union(group);
      drag = { nodes: group, node: t, x0: ev.clientX, y0: ev.clientY, kx: p.kx, ky: p.ky, moved: false, base: base, cands: candidatesFor(group), scale: tl === 'scale' };
    }, true);
    window.addEventListener('mousemove', function (ev) {
      if (rz) {
        var dx = (ev.clientX - rz.x0) * rz.kx, dy = (ev.clientY - rz.y0) * rz.ky, b = rz.b0, d = rz.dir, x = b.x, y = b.y, w = b.width, h = b.height;
        if (d.indexOf('e') >= 0) w = b.width + dx; if (d.indexOf('s') >= 0) h = b.height + dy;
        if (d.indexOf('w') >= 0) { w = b.width - dx; x = b.x + dx; } if (d.indexOf('n') >= 0) { h = b.height - dy; y = b.y + dy; }
        if (ev.shiftKey && b.width > 0 && b.height > 0) { var r = b.width / b.height; if (d.length === 2) { if (Math.abs(w - b.width) / b.width > Math.abs(h - b.height) / b.height) h = w / r; else w = h * r; } else if (d === 'e' || d === 'w') h = w / r; else w = h * r; if (d.indexOf('w') >= 0) x = b.x + b.width - w; if (d.indexOf('n') >= 0) y = b.y + b.height - h; }
        if (ev.altKey) { x = b.x + b.width / 2 - w / 2; y = b.y + b.height / 2 - h / 2; }
        if (w < 4) { if (d.indexOf('w') >= 0) x = b.x + b.width - 4; w = 4; } if (h < 4) { if (d.indexOf('n') >= 0) y = b.y + b.height - 4; h = 4; }
        rz.moved = rz.moved || Math.hypot(ev.clientX - rz.x0, ev.clientY - rz.y0) > 3; rz.box = { x: x, y: y, width: w, height: h };
        ghostRect(rz.box, Math.round(w) + ' × ' + Math.round(h)); return;
      }
      if (marq) {
        if (!marq.moved && Math.hypot(ev.clientX - marq.x0, ev.clientY - marq.y0) < 4) return; marq.moved = true;
        var p = pagePoint(ev.clientX, ev.clientY); if (!p) return;
        ghostRect({ x: Math.min(marq.p0.x, p.x), y: Math.min(marq.p0.y, p.y), width: Math.abs(p.x - marq.p0.x), height: Math.abs(p.y - marq.p0.y) }, ''); return;
      }
      if (!drag) return;
      var ddx = ev.clientX - drag.x0, ddy = ev.clientY - drag.y0;
      if (!drag.moved && Math.hypot(ddx, ddy) < 4) return;
      drag.moved = true; drag.dx = ddx * drag.kx; drag.dy = ddy * drag.ky;
      if (drag.scale) {
        if (drag.nodes.length > 1) return;
        drag.factor = Math.max(0.05, 1 + drag.dx / Math.max(1, drag.base.width));
        var gb = drag.base; ghostRect({ x: gb.x, y: gb.y, width: gb.width * drag.factor, height: gb.height * drag.factor }, Math.round(gb.width * drag.factor) + ' × ' + Math.round(gb.height * drag.factor)); return;
      }
      var snapped = (ev.ctrlKey || ev.metaKey) ? null : snapMove(drag);                                // hold Ctrl to move freely
      if (snapped) { drag.dx = snapped.dx; drag.dy = snapped.dy; }
      drawGuides(snapped ? snapped.guides : []);
      M.ghost = { dx: drag.dx, dy: drag.dy };
      if (drag.nodes.length === 1) {
        var bb = drag.base, ghost = Object.assign({}, drag.node, { absoluteBounds: { x: bb.x + drag.dx, y: bb.y + drag.dy, width: bb.width, height: bb.height } });
        try { if (typeof window.renderSelectionOverlay === 'function') window.renderSelectionOverlay(ghost); } catch (_) { }
      } else renderOverlays();
    }, true);
    window.addEventListener('mouseup', async function (ev) {
      if (rz) {
        var r0 = rz; rz = null; ghostRect(null);
        if (!r0.moved || !r0.box) return;
        await act({ action: 'resize', nodeId: r0.node.id, x: r0.box.x, y: r0.box.y, width: r0.box.width, height: r0.box.height }); return;
      }
      if (marq) {
        var m0 = marq; marq = null; ghostRect(null);
        if (!m0.moved) { if (!m0.shift) { M.set([]); try { window.__fcUnifiedBypass = true; await applyInstantNodeSelection(null, []); } catch (_) { } finally { window.__fcUnifiedBypass = false; } } return; }
        var p2 = pagePoint(ev.clientX, ev.clientY) || m0.p0;
        var box = { x: Math.min(m0.p0.x, p2.x), y: Math.min(m0.p0.y, p2.y), width: Math.abs(p2.x - m0.p0.x), height: Math.abs(p2.y - m0.p0.y) };
        var root = secRoot(), hit = [];
        ((root && root.children) || []).forEach(function (n) { var b = n && n.absoluteBounds; if (!b || isChrome(n.id) || n.visible === false) return; if (b.x < box.x + box.width && b.x + b.width > box.x && b.y < box.y + box.height && b.y + b.height > box.y) hit.push(Number(n.id)); });
        var ids = m0.shift ? M.ids.concat(hit.filter(function (i) { return !M.has(i); })) : hit;
        if (ids.length) selectMany(ids); else if (!m0.shift) { M.set([]); try { window.__fcUnifiedBypass = true; await applyInstantNodeSelection(null, []); } catch (_) { } finally { window.__fcUnifiedBypass = false; } }
        return;
      }
      if (!drag) return;
      var d = drag; drag = null; drawGuides([]); ghostRect(null); M.ghost = null;
      if (!d.moved) return;
      if (d.scale) { try { if (d.nodes.length === 1) await act({ action: 'scale', nodeId: d.node.id, factor: d.factor || 1 }, ''); else toast('Scale works on one layer at a time.', 'amber'); } catch (_) { } return; }
      ev.preventDefault(); ev.stopPropagation();
      try {
        if (d.nodes.length > 1 || window.__fcWbOnPage) { await act({ action: 'move', nodeIds: d.nodes.map(function (n) { return n.id; }), dx: d.dx, dy: d.dy }); }
        else { window.__fcUnifiedBypass = true; try { if (typeof window.fcCanvasMoveByDelta === 'function') await window.fcCanvasMoveByDelta(d.node.id, d.dx, d.dy, ''); } finally { window.__fcUnifiedBypass = false; } refreshUi(); }
      } catch (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 120), 'error'); }
    }, true);
  })();
  // ---- stretch the Workbench: handles on its right edge, bottom edge and bottom-right corner (shown while you are inside it) ----
  (function () {
    var rh = null;                                           // active resize drag
    var CURS = { e: 'ew-resize', s: 'ns-resize', se: 'nwse-resize' };
    function secIso() { return Boolean(window.__fcWbActive && S.sectionId && typeof isolatedRootNode !== 'undefined' && isolatedRootNode && Number(isolatedRootNode.id) === Number(S.sectionId)); }
    function layer() {
      var l = document.getElementById('fcWbResize');
      if (l) return l;
      var sb = document.getElementById('selBox'); var host = sb && sb.parentNode; if (!host) return null;
      l = document.createElement('div'); l.id = 'fcWbResize';
      l.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;z-index:45;';
      ['e', 's', 'se'].forEach(function (k) {
        var h = document.createElement('div'); h.className = 'fc-wb-rh'; h.setAttribute('data-h', k); h.title = 'Drag to stretch the Workbench';
        h.style.cssText = 'position:absolute;pointer-events:auto;cursor:' + CURS[k] + ';';
        h.addEventListener('mousedown', function (e) { if (e.button !== 0) return; e.preventDefault(); e.stopPropagation(); begin(e, k); });
        l.appendChild(h);
      });
      var g = document.createElement('div'); g.className = 'fc-wb-rg'; g.style.cssText = 'position:absolute;display:none;pointer-events:none;border:2px dashed #818cf8;background:rgba(129,140,248,.08);box-sizing:border-box;';
      l.appendChild(g);
      host.appendChild(l);
      return l;
    }
    function geom() {
      var img = document.getElementById('canvasImg'); var cb = (typeof window.getActiveBounds === 'function') ? window.getActiveBounds() : null;
      var iso = (typeof isolatedRootNode !== 'undefined') ? isolatedRootNode : null;
      if (!img || !cb || !cb.width || !img.naturalWidth || !iso || !iso.absoluteBounds) return null;
      var r = img.getBoundingClientRect(); if (r.width < 2) return null;
      var f = r.width / img.naturalWidth;
      return { img: img, cb: cb, ab: iso.absoluteBounds, f: f, kx: img.naturalWidth / cb.width, ky: img.naturalHeight / cb.height, pxPerPageX: cb.width / r.width, pxPerPageY: cb.height / r.height };
    }
    function place() {
      var l = document.getElementById('fcWbResize');
      if (!secIso()) { if (l) l.style.display = 'none'; return; }
      l = layer(); if (!l) return;
      var g = geom(); if (!g) { l.style.display = 'none'; return; }
      l.style.display = 'block';
      var t = 18 / g.f;                                       // ~18 screen px grab zone, INSIDE the frame edge so it is never clipped
      var x = (g.ab.x - g.cb.minX) * g.kx, y = (g.ab.y - g.cb.minY) * g.ky, w = g.ab.width * g.kx, h = g.ab.height * g.ky;
      var E = l.querySelector('[data-h="e"]'), Sx = l.querySelector('[data-h="s"]'), C = l.querySelector('[data-h="se"]');
      E.style.left = (x + w - t) + 'px'; E.style.top = y + 'px'; E.style.width = t + 'px'; E.style.height = h + 'px';
      Sx.style.left = x + 'px'; Sx.style.top = (y + h - t) + 'px'; Sx.style.width = w + 'px'; Sx.style.height = t + 'px';
      C.style.left = (x + w - 2 * t) + 'px'; C.style.top = (y + h - 2 * t) + 'px'; C.style.width = (2 * t) + 'px'; C.style.height = (2 * t) + 'px';
      // visible grips (Figma-style squares): middle of the right edge, middle of the bottom edge, bottom-right corner
      var m = 12 / g.f, bw = Math.max(1, 1.5 / g.f);
      var spots = { e: [x + w - m - 3 / g.f, y + h / 2 - m / 2], s: [x + w / 2 - m / 2, y + h - m - 3 / g.f], se: [x + w - m - 3 / g.f, y + h - m - 3 / g.f] };
      ['e', 's', 'se'].forEach(function (k) {
        var mk = l.querySelector('.fc-wb-rm[data-m="' + k + '"]');
        if (!mk) { mk = document.createElement('i'); mk.className = 'fc-wb-rm'; mk.setAttribute('data-m', k); mk.style.cssText = 'position:absolute;pointer-events:none;background:#818cf8;box-sizing:border-box;'; l.appendChild(mk); }
        mk.style.left = spots[k][0] + 'px'; mk.style.top = spots[k][1] + 'px'; mk.style.width = m + 'px'; mk.style.height = m + 'px';
        mk.style.border = bw + 'px solid #fff'; mk.style.borderRadius = (2 / g.f) + 'px';
      });
    }
    function begin(e, k) {
      var g = geom(); if (!g) return;
      rh = { k: k, x0: e.clientX, y0: e.clientY, w0: g.ab.width, h0: g.ab.height, g: g, w: g.ab.width, h: g.ab.height };
    }
    window.addEventListener('mousemove', function (e) {
      if (!rh) return;
      var dx = (e.clientX - rh.x0) * rh.g.pxPerPageX, dy = (e.clientY - rh.y0) * rh.g.pxPerPageY;
      rh.w = Math.max(200, rh.k === 's' ? rh.w0 : rh.w0 + dx);
      rh.h = Math.max(200, rh.k === 'e' ? rh.h0 : rh.h0 + dy);
      var l = layer(); var gh = l && l.querySelector('.fc-wb-rg'); if (!gh) return;
      var gg = rh.g;
      gh.style.display = 'block';
      gh.style.left = ((gg.ab.x - gg.cb.minX) * gg.kx) + 'px'; gh.style.top = ((gg.ab.y - gg.cb.minY) * gg.ky) + 'px';
      gh.style.width = (rh.w * gg.kx) + 'px'; gh.style.height = (rh.h * gg.ky) + 'px';
    }, true);
    window.addEventListener('mouseup', async function () {
      if (!rh) return;
      var d = rh; rh = null;
      var l = document.getElementById('fcWbResize'); var gh = l && l.querySelector('.fc-wb-rg'); if (gh) gh.style.display = 'none';
      if (Math.abs(d.w - d.w0) < 1 && Math.abs(d.h - d.h0) < 1) return;
      try { await api('workbench_resize', { width: Math.round(d.w), height: Math.round(d.h) }); refreshUi(); toast('Workbench stretched to ' + Math.round(d.w) + ' \u00d7 ' + Math.round(d.h), 'info'); }
      catch (err) { toast('\u2715 ' + String((err && err.message) || err).slice(0, 120), 'error'); }
    }, true);
    setInterval(place, 250);
  })();
  // ---- Left panel views: Layers (FigCraft-style tree) | Assets (components, styles) | Variables — switched from the Workbench header ----
  (function () {
    var ICON = { FRAME: '#', SECTION: '▣', COMPONENT: '◇', COMPONENT_SET: '❖', INSTANCE: '◈', TEXT: 'T', RECTANGLE: '▢', ELLIPSE: '◯', VECTOR: '✒', LINE: '╱', ARROW: '↗', GROUP: '▣', POLYGON: '⬠', STAR: '☆', SLICE: '✂' };
    var view = 'layers', q = '', fold = {}, lastSig = '', assets = null, assetsAt = 0, assetsBusy = false;
    function isActiveTab() { var sb = document.getElementById('leftSidebar'); return Boolean(sb && sb.getAttribute('data-tab') === 'unsynced'); }
    function clean(n) { return String((n && n.name) || '').replace(/^WB\s*·\s*/, ''); }
    function selId() { var n = (typeof currentSelectedNode !== 'undefined') ? currentSelectedNode : null; return n ? Number(n.id) : 0; }
    function liveTree() { return (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : []; }
    function roots() {
      var sec = (typeof findNodeById === 'function') ? findNodeById(liveTree(), Number(S.sectionId)) : null, out = [];
      ((sec && sec.children) || []).forEach(function (top) {
        var c = S.copyTrees[String(top.id)]; out.push((c && c.node) ? c.node : top);
      });
      return out;
    }
    function allIds(nodes, o) { (nodes || []).forEach(function (n) { o.push(n); allIds(n.children, o); }); return o; }
    function ensureFrame() {
      var sec = document.getElementById('leftUnsyncedSection'); if (!sec || document.getElementById('fcWbViews')) return;
      var strip = document.getElementById('fcWbStrip'), hdr = sec.querySelector('.uns-hdr');
      var vw = document.createElement('div'); vw.id = 'fcWbViews';
      vw.innerHTML = [['layers', 'Layers'], ['assets', 'Assets'], ['vars', 'Variables'], ['copies', 'Copies']].map(function (v) { return '<button type="button" data-view="' + v[0] + '">' + v[1] + (v[0] === 'copies' ? '<i class="cn"></i>' : '') + '</button>'; }).join('');
      vw.addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('[data-view]'); if (!b) return; e.stopPropagation(); view = b.getAttribute('data-view'); lastSig = ''; assetsAt = 0; paint(); });
      if (hdr && hdr.nextSibling) sec.insertBefore(vw, hdr.nextSibling); else sec.appendChild(vw);
      ['fcWbLayers', 'fcWbAssets', 'fcWbVars'].forEach(function (id) { var d = document.createElement('div'); d.id = id; d.className = 'wbv'; (strip && strip.parentNode ? strip.parentNode : sec).insertBefore(d, strip ? strip.nextSibling : null); });
      var L = document.getElementById('fcWbLayers');
      // ---- drag layers onto other layers to nest them, or between rows to reorder ----
      (function () {
        var drag = null, ghost = null, line = null, justDragged = false, CONT = ['FRAME', 'GROUP', 'COMPONENT', 'COMPONENT_SET', 'SECTION', 'BOOLEAN_OPERATION'];
        function index() {
          var m = {}; (function walk(list, par, depth) { (list || []).forEach(function (n, i) { m[String(n.id)] = { n: n, par: par, i: i, depth: depth, cont: CONT.indexOf(String(n.type || '').toUpperCase()) >= 0 }; walk(n.children, n, depth + 1); }); })(roots(), null, 0);
          return m;
        }
        function inside(m, anc, id) { var cur = m[String(id)]; while (cur) { if (Number(cur.n.id) === Number(anc)) return true; cur = cur.par ? m[String(cur.par.id)] : null; } return false; }
        function clear() { if (ghost) ghost.remove(); if (line) line.remove(); ghost = line = null; Array.prototype.forEach.call(document.querySelectorAll('#fcWbLayers .dnd-into'), function (r) { r.classList.remove('dnd-into'); }); }
        function target(e) {
          var m = index(), el = document.elementFromPoint(e.clientX, e.clientY), row = el && el.closest && el.closest('#fcWbLayers .wbl-row');
          if (!row) return null; var tid = String(row.getAttribute('data-id')), t = m[tid], d = m[String(drag.id)]; if (!t || !d) return null;
          if (Number(tid) === Number(drag.id) || inside(m, drag.id, tid)) return { bad: true, row: row };
          var r = row.getBoundingClientRect(), f = (e.clientY - r.top) / r.height;
          if (t.cont && f > .28 && f < .72) return { row: row, mode: 'into', parent: Number(tid), index: (t.n.children || []).length };
          if (t.depth === 0) return d.depth === 0 ? { bad: true, row: row } : { row: row, mode: f < .5 ? 'before' : 'after', parent: 0, index: undefined };     // nesting level 0 means the Workbench itself
          var idx = t.i + (f < .5 ? 0 : 1); if (d.par && t.par && Number(d.par.id) === Number(t.par.id) && d.i < idx) idx -= 1;
          return { row: row, mode: f < .5 ? 'before' : 'after', parent: Number(t.par.id), index: idx };
        }
        L.addEventListener('mousedown', function (e) {
          if (e.button !== 0 || !e.target.closest) return; if (e.target.closest('button,input,[data-chev]')) return;
          var row = e.target.closest('.wbl-row'); if (!row) return; var id = Number(row.getAttribute('data-id')); var m = index(), d = m[String(id)];
          if (!d || S.sandboxes[String(id)]) return;              // copies stay where they are; drag what is inside them
          drag = { id: id, x: e.clientX, y: e.clientY, on: false, name: clean(d.n) };
        });
        document.addEventListener('mousemove', function (e) {
          if (!drag) return;
          if (!drag.on) { if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) < 6) return; drag.on = true; ghost = document.createElement('div'); ghost.id = 'fcWbDragGhost'; ghost.textContent = drag.name; document.body.appendChild(ghost); line = document.createElement('div'); line.id = 'fcWbDropLine'; document.body.appendChild(line); }
          ghost.style.left = (e.clientX + 12) + 'px'; ghost.style.top = (e.clientY + 6) + 'px';
          Array.prototype.forEach.call(document.querySelectorAll('#fcWbLayers .dnd-into'), function (r) { r.classList.remove('dnd-into'); }); line.style.display = 'none';
          var tg = target(e); drag.tg = tg && !tg.bad ? tg : null; if (!tg || tg.bad) return;
          var r = tg.row.getBoundingClientRect();
          if (tg.mode === 'into') tg.row.classList.add('dnd-into');
          else { line.style.display = 'block'; line.style.left = r.left + 'px'; line.style.width = r.width + 'px'; line.style.top = ((tg.mode === 'before' ? r.top : r.bottom) - 1) + 'px'; }
        });
        document.addEventListener('mouseup', function () {
          if (!drag) return; var d = drag; drag = null; var was = d.on; clear(); if (!was) return;
          justDragged = true; setTimeout(function () { justDragged = false; }, 60);
          if (!d.tg) return;
          var body = { action: 'reparent', nodeId: d.id, parent: d.tg.parent }; if (d.tg.index !== undefined) body.index = d.tg.index;
          api('wb_tool', body).then(function () { toast('\u2713 Moved "' + d.name + '"', 'success'); lastSig = ''; refreshUi(); }).catch(function (err) { toast('\u2715 ' + String((err && err.message) || err).slice(0, 140), 'error'); });
        });
        L.addEventListener('click', function (e) { if (justDragged) { e.stopPropagation(); e.preventDefault(); } }, true);
        var dcss = document.createElement('style'); dcss.textContent = '#fcWbDragGhost{position:fixed;z-index:10090;pointer-events:none;padding:4px 10px;border-radius:7px;background:#4f46e5;color:#fff;font:600 11.5px Inter,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.6);opacity:.95;}#fcWbDropLine{position:fixed;z-index:10089;height:3px;border-radius:2px;background:#818cf8;box-shadow:0 0 8px #818cf8;pointer-events:none;display:none;}#fcWbLayers .wbl-row.dnd-into{outline:2px solid #818cf8;outline-offset:-2px;background:rgba(129,140,248,.25);}#fcWbLayers .wbl-row{user-select:none;}'; document.head.appendChild(dcss);
      })();
      L.addEventListener('click', function (e) {
        var t = e.target; if (!t.closest) return;
        var ch = t.closest('[data-chev]'); if (ch) { var id = ch.getAttribute('data-chev'); fold[id] = fold[id] === 'open' ? 'closed' : 'open'; lastSig = ''; renderLayers(); return; }
        var aib = t.closest('[data-ai]'); if (aib) { e.stopPropagation(); window.fcWbAiFor(aib.getAttribute('data-ai'), aib.getAttribute('data-ainame'), aib); return; }
        var sg = t.closest('[data-stage]'); if (sg) { e.stopPropagation(); toggleStage(sg.getAttribute('data-stage')); return; }
        var dl = t.closest('[data-del]'); if (dl) { e.stopPropagation(); discardCopy(dl.getAttribute('data-del')); return; }
        var eye = t.closest('[data-eye]'); if (eye) { setProp(eye.getAttribute('data-eye'), { visible: eye.getAttribute('data-vis') === '0' }); return; }
        var lk = t.closest('[data-lock]'); if (lk) { setProp(lk.getAttribute('data-lock'), { locked: lk.getAttribute('data-lk') !== '1' }); return; }
        var row = t.closest('[data-id]'); if (!row) return;
        var rid = Number(row.getAttribute('data-id'));
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          if (!M.ids.length && selId()) M.set([selId()]);
          M.toggle(rid); lastSig = '';
          var last = M.ids.length ? M.ids[M.ids.length - 1] : 0;
          if (last) { if (typeof window.__fcWbSelectMany === 'function') window.__fcWbSelectMany(M.ids.slice()); } else { try { applyInstantNodeSelection(null, []); } catch (_) { } }
          renderLayers(); return;
        }
        select(rid);
      });
      L.addEventListener('input', function (e) { if (e.target && e.target.id === 'wblQ') { q = e.target.value.trim().toLowerCase(); lastSig = ''; renderLayers(); } });
      L.addEventListener('mouseover', function (e) { var row = e.target.closest && e.target.closest('[data-id]'); if (!row) return; var id = Number(row.getAttribute('data-id')); var n = findDeep(id); if (n && n.absoluteBounds && typeof window.renderHoverHighlightOverlay === 'function') window.renderHoverHighlightOverlay(n); });
      L.addEventListener('mouseout', function (e) { var row = e.target.closest && e.target.closest('[data-id]'); if (!row) return; if (e.relatedTarget && row.contains(e.relatedTarget)) return; try { window.renderHoverHighlightOverlay(null); } catch (_) { } });
      document.getElementById('fcWbAssets').addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('[data-place]'); if (!b) return; e.stopPropagation();
        api('wb_tool', { action: 'place', componentId: Number(b.getAttribute('data-place')), x: 60 + Math.round(Math.random() * 200), y: 60 + Math.round(Math.random() * 120) }).then(function () { refreshUi(); toast('Instance placed in the Workbench', 'success'); }).catch(function (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 140), 'error'); });
      });
      var css = document.createElement('style');
      css.textContent = '#fcWbViews{display:flex;gap:4px;padding:8px 12px 4px;}#fcWbViews button{flex:1;height:28px;border-radius:8px;border:1px solid rgba(255,255,255,.08);background:rgba(255,255,255,.03);color:#94a3b8;font:600 11px Inter,sans-serif;cursor:pointer;}#fcWbViews button.on{background:rgba(129,140,248,.2);border-color:rgba(129,140,248,.5);color:#e0e7ff;}' +
        '#leftSidebar[data-tab="unsynced"] #leftUnsyncedSection .uns-body,#leftUnsyncedSection .uns-body{display:none !important;}#leftUnsyncedSection.wb-staging #fcWbViews,#leftUnsyncedSection.wb-staging .wbv{display:none !important;}' +
        '.wbv{display:none;flex-direction:column;flex:1 1 auto;min-height:0;overflow-y:auto;padding:4px 8px 10px;}.wbv.on{display:flex;}' +
        '#fcWbLayers .srch{margin:4px 4px 6px;height:28px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:#0d0f15;color:#e2e8f0;padding:0 9px;font:500 12px Inter,sans-serif;outline:none;}#fcWbLayers .srch:focus{border-color:#818cf8;}' +
        '.wbl-row{display:flex;align-items:center;gap:6px;height:30px;padding-right:6px;border-radius:7px;color:#e2e8f0;cursor:pointer;font:500 12.5px Inter,sans-serif;}.wbl-row:hover{background:rgba(255,255,255,.06);}.wbl-row.sel{background:rgba(129,140,248,.22);color:#fff;}' +
        '.wbl-row .chev{width:14px;text-align:center;color:#8b93a7;font-size:9px;flex-shrink:0;}.wbl-row .ti{width:16px;text-align:center;color:#a5b4fc;font-size:12px;flex-shrink:0;}.wbl-row .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}' +
        '.wbl-row .acts{display:flex;gap:2px;opacity:0;}.wbl-row:hover .acts,.wbl-row .acts.keep{opacity:1;}.wbl-row .acts button{width:22px;height:22px;border:0;border-radius:5px;background:transparent;color:#94a3b8;cursor:pointer;font-size:12px;padding:0;}.wbl-row .acts button:hover{background:rgba(255,255,255,.1);color:#fff;}' +
        '.wbl-row.off .nm,.wbl-row.off .ti{opacity:.4;}.wbs-h{margin:10px 4px 6px;font:700 10.5px Inter,sans-serif;letter-spacing:.07em;text-transform:uppercase;color:#7c8aa5;}' +
        '.wba-row{display:flex;align-items:center;gap:8px;height:34px;padding:0 8px;border-radius:8px;background:rgba(255,255,255,.03);margin-bottom:4px;color:#e2e8f0;font:500 12.5px Inter,sans-serif;}.wba-row .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}.wba-row .meta{color:#7c8aa5;font:500 10.5px "JetBrains Mono",monospace;}.wba-row button{height:24px;padding:0 10px;border-radius:6px;border:1px solid rgba(129,140,248,.4);background:rgba(99,102,241,.15);color:#c7d2fe;cursor:pointer;font:600 11px Inter,sans-serif;}' +
        '.wba-empty{padding:10px;border-radius:8px;border:1px dashed rgba(148,163,184,.25);color:#94a3b8;font:500 11.5px/1.5 Inter,sans-serif;}';
      document.head.appendChild(css);
      var css2 = document.createElement('style');
      css2.textContent =
        '#leftUnsyncedSection .uns-hdr{padding:10px 14px !important;}' +
        '#fcWbViews{gap:0;padding:0 12px;border-bottom:1px solid rgba(255,255,255,.07);}#fcWbViews button{flex:1;height:34px;border:0;border-bottom:2px solid transparent;border-radius:0;background:transparent;color:#7c8aa5;font:600 12px Inter,sans-serif;letter-spacing:.01em;}#fcWbViews button:hover{color:#cbd5e1;}#fcWbViews button.on{background:transparent;border-bottom-color:#818cf8;color:#fff;}' +
        '#fcWbStrip{padding:6px 10px 0;gap:3px;border-bottom:1px solid rgba(255,255,255,.05);}#fcWbStrip .wbs-t{display:flex;align-items:center;gap:7px;cursor:pointer;padding:5px 4px;border-radius:6px;color:#7c8aa5;font-size:10.5px;}#fcWbStrip .wbs-t:hover{background:rgba(255,255,255,.04);color:#cbd5e1;}' +
        '#fcWbStrip .wbs-t .car{font-size:9px;width:10px;}#fcWbStrip .wbs-t .n{margin-left:auto;padding:1px 7px;border-radius:999px;background:rgba(255,255,255,.07);color:#cbd5e1;font-size:10px;}#fcWbStrip .wbs-t .n+.n{margin-left:0;}#fcWbStrip .wbs-t .n.g{background:rgba(52,211,153,.18);color:#6ee7b7;}' +
        '#fcWbStrip .wbs-row{padding:3px 8px;gap:5px;border-radius:7px;border:1px solid rgba(255,255,255,.07);background:rgba(255,255,255,.03);box-shadow:inset 2px 0 0 rgba(129,140,248,.7);}#fcWbStrip .wbs-nm{font-size:11.5px;}#fcWbStrip button{height:20px;padding:0 7px;font-size:10px;}' +
        '#fcWbLayers{padding:6px 6px 10px;scrollbar-width:thin;scrollbar-color:rgba(255,255,255,.14) transparent;}' +
        '#fcWbEmpty{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;min-height:300px;padding:24px 20px;}' +
        '#fcWbEmpty .fcwe-ico{width:44px;height:44px;border-radius:12px;background:rgba(129,140,248,.08);border:1px dashed rgba(129,140,248,.35);display:flex;align-items:center;justify-content:center;color:#818cf8;margin-bottom:14px;}' +
        '#fcWbEmpty .fcwe-t{font:600 13px Inter,system-ui,sans-serif;color:#f1f5f9;}' +
        '#fcWbEmpty .fcwe-d{font:500 11.5px/1.5 Inter,system-ui,sans-serif;color:#94a3b8;margin-top:6px;max-width:230px;}' +
        '#fcWbEmpty .fcwe-btn{margin-top:16px;display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:8px;background:rgba(129,140,248,.10);border:1px solid rgba(129,140,248,.35);color:#c7d2fe;font:600 12px Inter,system-ui,sans-serif;cursor:pointer;}' +
        '#fcWbEmpty .fcwe-btn:hover{background:rgba(129,140,248,.18);}' +
        '#fcWbEmpty .fcwe-btn kbd{font:500 10px "JetBrains Mono",ui-monospace,monospace;padding:1px 5px;border-radius:4px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.08);color:#a5b4fc;}' +
        '#fcWbLayers .srch{height:30px;margin:2px 4px 8px;padding:0 10px 0 30px;border-radius:9px;border:1px solid rgba(255,255,255,.08);background:#0d0f15 url("data:image/svg+xml;utf8,<svg xmlns=%27http://www.w3.org/2000/svg%27 width=%2714%27 height=%2714%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27%2364748b%27 stroke-width=%272.2%27 stroke-linecap=%27round%27><circle cx=%2711%27 cy=%2711%27 r=%277%27/><path d=%27M21 21l-4.3-4.3%27/></svg>") no-repeat 10px center;}' +
        '.wbl-row{height:28px;gap:5px;border-radius:6px;font:500 12px Inter,sans-serif;color:#cbd5e1;}.wbl-row.sel{background:rgba(129,140,248,.24);box-shadow:inset 2px 0 0 #818cf8;color:#fff;}' +
        '.wbl-row .nm{font-weight:500;}.wbl-row[style*="padding-left:6px"]{margin-top:4px;background:rgba(255,255,255,.035);}.wbl-row[style*="padding-left:6px"] .nm{font-weight:600;color:#f1f5f9;}.wbl-row[style*="padding-left:6px"].sel{background:rgba(129,140,248,.24);}' +
        '.wbl-row .ti{font-size:11px;opacity:.9;}.wbl-row .tag{flex-shrink:0;font:700 9px Inter,sans-serif;letter-spacing:.05em;text-transform:uppercase;padding:1px 6px;border-radius:999px;}.wbl-row .tag.cp{background:rgba(129,140,248,.18);color:#c7d2fe;}.wbl-row .tag.nw{background:rgba(52,211,153,.16);color:#6ee7b7;}' +
        '.wbl-row .stg,.wbl-row .dl{flex-shrink:0;height:20px;border-radius:6px;border:1px solid rgba(255,255,255,.1);background:rgba(255,255,255,.05);color:#a5b0c4;cursor:pointer;font:600 10px Inter,sans-serif;padding:0 8px;opacity:0;transition:opacity .12s;}.wbl-row .dl{width:20px;padding:0;}' +
        '.wbl-row .rai{flex-shrink:0;width:20px;height:20px;border-radius:6px;border:1px solid rgba(167,139,250,.35);background:rgba(124,58,237,.14);color:#ddd6fe;cursor:pointer;font-size:10px;padding:0;line-height:1;opacity:.75;}.wbl-row .rai:hover,.wbl-row.sel .rai{opacity:1;background:rgba(124,58,237,.45);color:#fff;}#fcWbGen .tg{display:flex;align-items:center;gap:6px;padding:6px 9px;border-radius:8px;background:rgba(124,58,237,.16);border:1px solid rgba(167,139,250,.4);font:600 11.5px Inter,sans-serif;color:#ddd6fe;}#fcWbGen .tg i{font:600 10px "JetBrains Mono",monospace;color:#a78bfa;font-style:normal;}.wbl-row:hover .stg,.wbl-row:hover .dl,.wbl-row .stg.on{opacity:1;}.wbl-row .stg:hover{background:rgba(16,185,129,.2);color:#6ee7b7;}.wbl-row .stg.on{background:rgba(52,211,153,.2);border-color:rgba(52,211,153,.55);color:#6ee7b7;}.wbl-row .dl:hover{background:rgba(248,113,113,.18);color:#fca5a5;}';
      document.head.appendChild(css2);
      var css3 = document.createElement('style');
      css3.textContent = '#fcWbStrip{display:none !important;}#leftUnsyncedSection.wbv-copies #fcWbStrip.has{display:flex !important;flex:1 1 auto;min-height:0;overflow-y:auto;padding:10px;gap:5px;}#leftUnsyncedSection.wbv-copies #fcWbStrip .wbs-t{font-size:11px;color:#7c8aa5;padding:0 2px 6px;}' +
        '#fcWbViews button .cn{font-style:normal;margin-left:6px;padding:1px 6px;border-radius:999px;background:rgba(255,255,255,.08);color:#cbd5e1;font-size:10px;font-weight:700;}#fcWbViews button.on .cn{background:rgba(129,140,248,.3);color:#fff;}' +
        '#leftUnsyncedSection.wbv-copies #fcWbStrip .wbs-row{padding:6px 9px;}#leftUnsyncedSection.wbv-copies #fcWbStrip button{height:24px;padding:0 9px;font-size:10.5px;}';
      document.head.appendChild(css3);
      var css4 = document.createElement('style');
      css4.textContent = '.wbs-h{display:flex;align-items:center;gap:8px;}.wbs-add{margin-left:auto;display:inline-flex;gap:4px;text-transform:none;letter-spacing:0;}.wbs-add button,.wbc-h button{height:22px;padding:0 8px;border-radius:6px;border:1px solid rgba(129,140,248,.4);background:rgba(99,102,241,.14);color:#c7d2fe;font:600 10.5px Inter,sans-serif;cursor:pointer;}' +
        '.wba-row .x,.wbc-h .x{width:22px;padding:0;border-color:rgba(255,255,255,.1);background:transparent;color:#94a3b8;}.wba-row .x:hover,.wbc-h .x:hover{color:#fca5a5;}.wbc{margin-bottom:10px;padding:6px;border-radius:10px;background:rgba(255,255,255,.025);border:1px solid rgba(255,255,255,.06);}.wbc-h{display:flex;align-items:center;gap:6px;padding:2px 2px 6px;font:600 12px Inter,sans-serif;color:#e2e8f0;}.wbc-h .sp{flex:1;}' +
        '.wba-row .vc{width:26px;height:22px;padding:0;border:1px solid rgba(255,255,255,.2);border-radius:5px;background:none;cursor:pointer;}.wba-row .vt{width:90px;height:22px;border-radius:5px;border:1px solid rgba(255,255,255,.14);background:#0d0f15;color:#e2e8f0;padding:0 6px;font:500 11px "JetBrains Mono",monospace;}';
      document.head.appendChild(css4);
      var css5 = document.createElement('style'); css5.textContent = '#fcWbStrip .wbs-row{flex-wrap:wrap;}#fcWbStrip .wbs-dest{flex:1 0 100%;height:24px;margin-top:3px;border-radius:6px;border:1px solid rgba(255,255,255,.12);background:#0d0f15;color:#cbd5e1;font:500 11px Inter,sans-serif;padding:0 6px;}'; document.head.appendChild(css5);
    }
    function findDeep(id) { var all = allIds(roots(), []); for (var i = 0; i < all.length; i++) if (Number(all[i].id) === Number(id)) return all[i]; return null; }
    function select(id) {
      window.__fcUnifiedBypass = true;
      Promise.resolve(typeof selectLayer === 'function' ? selectLayer(id, false) : null).then(function () { window.__fcUnifiedBypass = false; }, function () { window.__fcUnifiedBypass = false; });
    }
    function setProp(id, props) { api('wb_tool', { action: 'set', nodeId: Number(id), props: props }).then(function () { refreshUi(); }).catch(function (err) { toast('✕ ' + String((err && err.message) || err).slice(0, 140), 'error'); }); }
    function paint() {
      var vw = document.getElementById('fcWbViews'); if (!vw) return;
      Array.prototype.forEach.call(vw.querySelectorAll('[data-view]'), function (b) { b.classList.toggle('on', b.getAttribute('data-view') === view); });
      document.getElementById('fcWbLayers').classList.toggle('on', view === 'layers'); document.getElementById('fcWbAssets').classList.toggle('on', view === 'assets'); document.getElementById('fcWbVars').classList.toggle('on', view === 'vars');
      var sc = document.getElementById('leftUnsyncedSection'); if (sc) sc.classList.toggle('wbv-copies', view === 'copies');
      if (view === 'layers') renderLayers(); else if (view === 'copies') { S.sig = ''; render(); } else loadAssets(true);
    }
    function rowHtml(n, depth, kids, openIt, selected) {
      var off = n.visible === false, lk = Boolean(n.locked), id = n.id;
      var ent = depth === 0 ? entOf(String(id)) : null, isCopy = Boolean(S.sandboxes[String(id)]);
      var rootBits = ent ? ('<span class="tag ' + (isCopy ? 'cp' : 'nw') + '">' + (isCopy ? 'copy' : 'new') + '</span>') : '';
      var rootActs = ent ? ('<button type="button" class="stg' + (ent.staged ? ' on' : '') + '" data-stage="' + id + '" title="' + (ent.staged ? 'Staged — click to unstage' : 'Stage: queue this for syncing into the wireframe') + '">' + (ent.staged ? '✓ Staged' : '＋ Stage') + '</button><button type="button" class="dl" data-del="' + id + '" title="' + (isCopy ? 'Throw this copy away (the original is untouched)' : 'Delete this layer') + '">✕</button>') : '';
      return '<div class="wbl-row' + (selected ? ' sel' : '') + (off ? ' off' : '') + '" data-id="' + id + '" style="padding-left:' + (6 + depth * 14) + 'px"><span class="chev"' + (kids ? ' data-chev="' + id + '"' : '') + '>' + (kids ? (openIt ? '▾' : '▸') : '') + '</span><span class="ti">' + (ICON[n.type] || '▫') + '</span><span class="nm">' + esc(clean(n)) + '</span>' + rootBits + rootActs + '<button type="button" class="rai" data-ai="' + id + '" data-ainame="' + esc(clean(n)) + '" title="AI: tell the AI what to do with &quot;' + esc(clean(n)) + '&quot; (change it, move it anywhere, add to it)">\u2728</button>' +
        '<span class="acts' + ((off || lk) ? ' keep' : '') + '"><button type="button" data-lock="' + id + '" data-lk="' + (lk ? 1 : 0) + '" title="' + (lk ? 'Unlock' : 'Lock') + '">' + (lk ? '🔒' : '🔓') + '</button><button type="button" data-eye="' + id + '" data-vis="' + (off ? 0 : 1) + '" title="' + (off ? 'Show' : 'Hide') + '">' + (off ? '◌' : '👁') + '</button></span></div>';
    }
    function renderLayers() {
      var el = document.getElementById('fcWbLayers'); if (!el) return;
      var rs = roots(), sid = selId();
      var sig = rs.map(function (r) { return r.id + ':' + clean(r) + ':' + (r.children || []).length; }).join('|') + '#' + sid + '#' + M.ids.join(',') + '#' + q + '#' + JSON.stringify(fold) + '#' + stagedIds().join(',') + '#' + ((typeof latestRev !== 'undefined') ? latestRev : '');
      if (sig === lastSig && el.querySelector('.srch')) return; lastSig = sig;
      var keep = document.activeElement && document.activeElement.id === 'wblQ';
      var out = [];
      function walk(n, depth) {
        var kids = (n.children || []).length > 0;
        var match = !q || clean(n).toLowerCase().indexOf(q) >= 0;
        var sub = [], any = false;
        if (kids) { var saved = out.length; (n.children || []).forEach(function (c) { if (walk(c, depth + 1)) any = true; }); sub = out.splice(saved); }
        if (!(match || any)) return false;
        var st = fold[n.id], openIt = q ? true : (st ? st === 'open' : depth === 0);
        out.push(rowHtml(n, depth, kids, openIt, Number(n.id) === sid || M.has(n.id)));
        if (openIt) Array.prototype.push.apply(out, sub);
        return true;
      }
      rs.forEach(function (r) { walk(r, 0); });
      el.innerHTML = '<input id="wblQ" class="srch" type="text" placeholder="Search layers" value="' + esc(q) + '" spellcheck="false">' + (out.length ? out.join('') : '<div id="fcWbEmpty"><div class="fcwe-ico"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/></svg></div>'+ '<div class="fcwe-t">Workbench is empty</div>'+ '<div class="fcwe-d">Add a workbench to start making assets on the canvas, or send an existing asset here with the 🛠 button on a Layer Tree row.</div>'+ '<button type="button" id="fcWbNewBtn" class="fcwe-btn">+ New workbench</button></div>');
      var nb = document.getElementById('fcWbNewBtn'); if (nb) nb.onclick = function () { if (typeof window.fcAssetWindowOpen === 'function') window.fcAssetWindowOpen(); else if (typeof window.fcWbNewWorkbench === 'function') window.fcWbNewWorkbench(nb); };
      if (keep) { var i = document.getElementById('wblQ'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }
    }
    function loadAssets(force) {
      if (assetsBusy || (!force && Date.now() - assetsAt < 4000)) { renderAssets(); return; }
      assetsBusy = true;
      api('wb_tool', { action: 'assets' }).then(function (d) { assets = d; assetsAt = Date.now(); }).catch(function () { }).then(function () { assetsBusy = false; renderAssets(); });
      renderAssets();
    }
    // ---- helpers for the Assets / Variables editors ----
    function hexOf(c) { if (!c || typeof c !== 'object') return '#000000'; var h = function (v) { return ('0' + Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16)).slice(-2); }; return '#' + h(c.r) + h(c.g) + h(c.b); }
    function gcmd(command, params, nodeIds, msg) {
      return api('wb_tool', { action: 'gcommand', command: command, params: params || {}, nodeIds: nodeIds || [] })
        .then(function (d) { assetsAt = 0; loadAssets(true); if (msg) toast(msg, 'success'); return d; })
        .catch(function (err) { toast('✕ ' + String((err && err.message) || err).replace(/^.*parameters[^:]*:\s*/i, '').slice(0, 150), 'error'); });
    }
    function selIdsNow() { return (M.ids && M.ids.length) ? M.ids.slice() : (selId() ? [selId()] : []); }
    function renderAssets() {
      var a = document.getElementById('fcWbAssets'), v = document.getElementById('fcWbVars'); if (!a || !v) return;
      if (!assets) { a.innerHTML = v.innerHTML = '<div class="wba-empty">Loading…</div>'; return; }
      var cs = assets.components || [], st = assets.styles || [], vars = assets.variables || {}, vv = vars.variables || [], cols = vars.collections || [];
      var focus = document.activeElement && (document.activeElement.closest && (document.activeElement.closest('#fcWbVars') || document.activeElement.closest('#fcWbAssets')));
      if (focus && document.activeElement.tagName === 'INPUT' && document.activeElement.type !== 'color') return;          // do not rebuild while someone is typing
      a.innerHTML = '<div class="wbs-h">Local components</div>' + (cs.length ? cs.map(function (c) { return '<div class="wba-row"><span class="ti" style="color:#a5b4fc">◇</span><span class="nm">' + esc(c.name) + '</span><span class="meta">' + (c.instances || 0) + ' inst.</span><button type="button" data-place="' + c.id + '">Place</button></div>'; }).join('') : '<div class="wba-empty">No components yet. Select a frame and press ◇ in the right panel (or Ctrl+Alt+K).</div>') +
        '<div class="wbs-h">Local styles <span class="wbs-add"><button type="button" data-newstyle="paint" title="New colour style from the selected layer">+ Colour</button><button type="button" data-newstyle="text" title="New text style from the selected layer">+ Text</button><button type="button" data-newstyle="effect" title="New effect style from the selected layer">+ Effect</button></span></div>' +
        (st.length ? st.map(function (x) { return '<div class="wba-row" data-style="' + esc(x.id) + '"><span class="ti" style="color:#fbbf24">' + (x.type === 'text' ? 'T' : x.type === 'effect' ? '✨' : '●') + '</span><span class="nm">' + esc(x.name || x.id) + '</span><span class="meta">' + esc(x.type || '') + '</span><button type="button" data-applystyle="' + esc(x.id) + '" title="Apply to the selected layer(s)">Apply</button><button type="button" class="x" data-delstyle="' + esc(x.id) + '" title="Delete this style">✕</button></div>'; }).join('') : '<div class="wba-empty">No styles yet. Select a layer and press + Colour / + Text / + Effect.</div>');
      v.innerHTML = '<div class="wbs-h">Collections <span class="wbs-add"><button type="button" data-newcol="1">+ Collection</button></span></div>' +
        (cols.length ? cols.map(function (c) {
          var mine = vv.filter(function (x) { return x.collection === c.id; }), m0 = (c.modes && c.modes[0] && c.modes[0].id) || '';
          return '<div class="wbc" data-col="' + esc(c.id) + '"><div class="wbc-h"><b>' + esc(c.name || c.id) + '</b><span class="meta">' + ((c.modes || []).length || 1) + ' mode' + (((c.modes || []).length || 1) > 1 ? 's' : '') + '</span><span class="sp"></span><button type="button" data-addvar="' + esc(c.id) + '" title="Add a variable">+ Variable</button><button type="button" class="x" data-rencol="' + esc(c.id) + '" title="Rename">✎</button><button type="button" class="x" data-delcol="' + esc(c.id) + '" title="Delete this collection and its variables">✕</button></div>' +
            (mine.length ? mine.map(function (x) {
              var val = (x.values || {})[m0] || {}, ty = x.resolvedType || val.type || 'string', vl = val.value;
              var ed = ty === 'color' ? '<input type="color" class="vc" data-setvar="' + esc(x.id) + '" data-vmode="' + esc(m0) + '" data-vty="color" value="' + hexOf(vl) + '"><span class="meta">' + hexOf(vl) + '</span>'
                : ty === 'boolean' ? '<input type="checkbox" data-setvar="' + esc(x.id) + '" data-vmode="' + esc(m0) + '" data-vty="boolean"' + (vl ? ' checked' : '') + '>'
                : '<input type="text" class="vt" data-setvar="' + esc(x.id) + '" data-vmode="' + esc(m0) + '" data-vty="' + esc(ty) + '" value="' + esc(vl == null ? '' : (typeof vl === 'object' ? JSON.stringify(vl) : vl)) + '">';
              return '<div class="wba-row"><span class="meta" style="width:44px">' + esc(ty) + '</span><span class="nm">' + esc(x.name) + '</span>' + ed + '<button type="button" class="x" data-delvar="' + esc(x.id) + '" title="Delete">✕</button></div>';
            }).join('') : '<div class="wba-empty" style="margin:4px 0">No variables in this collection yet.</div>') + '</div>';
        }).join('') : '<div class="wba-empty">No variable collections yet. Press + Collection to make one (for example "Brand colours").</div>');
    }
    function wireAssets() {
      var a = document.getElementById('fcWbAssets'), v = document.getElementById('fcWbVars'); if (!a || !v || a.__wired) return; a.__wired = true;
      a.addEventListener('click', function (e) {
        var t = e.target; if (!t.closest) return;
        var ns = t.closest('[data-newstyle]'); if (ns) { var ids = selIdsNow(); if (!ids.length) { toast('Select a layer in the Workbench first.', 'amber'); return; } var nm = window.prompt('Name for the new ' + ns.getAttribute('data-newstyle') + ' style', ''); if (nm) gcmd('style.create', { type: ns.getAttribute('data-newstyle'), name: nm, from: ids[0] }, [], 'Style "' + nm + '" created'); return; }
        var ap = t.closest('[data-applystyle]'); if (ap) { var ids2 = selIdsNow(); if (!ids2.length) { toast('Select a layer in the Workbench first.', 'amber'); return; } var sty = (assets.styles || []).filter(function (x) { return x.id === ap.getAttribute('data-applystyle'); })[0]; gcmd('style.apply', Object.assign({ style: ap.getAttribute('data-applystyle') }, sty && sty.type === 'paint' ? { target: 'fill' } : {}), ids2, 'Style applied'); return; }
        var dl = t.closest('[data-delstyle]'); if (dl) { if (window.confirm('Delete this style? Layers using it keep their look.')) gcmd('style.delete', { style: dl.getAttribute('data-delstyle') }, [], 'Style deleted'); return; }
      });
      v.addEventListener('click', function (e) {
        var t = e.target; if (!t.closest) return;
        if (t.closest('[data-newcol]')) { var nm = window.prompt('Collection name', 'Brand colours'); if (nm) gcmd('variable.createCollection', { name: nm, modes: ['Default'] }, [], 'Collection "' + nm + '" created'); return; }
        var av = t.closest('[data-addvar]'); if (av) {
          var cid = av.getAttribute('data-addvar'), name = window.prompt('Variable name', 'primary'); if (!name) return;
          var ty = (window.prompt('Type: color, number, string or boolean', 'color') || '').trim().toLowerCase(); if (['color', 'number', 'string', 'boolean'].indexOf(ty) < 0) { toast('Type must be color, number, string or boolean.', 'amber'); return; }
          var def = ty === 'color' ? '#818cf8' : ty === 'number' ? '0' : ty === 'boolean' ? 'true' : ''; var raw = window.prompt('Value', def); if (raw === null) return;
          var value = ty === 'number' ? Number(raw) || 0 : ty === 'boolean' ? /^(true|1|yes)$/i.test(raw) : raw;
          gcmd('variable.create', { collection: cid, name: name, type: ty, value: value }, [], 'Variable "' + name + '" added'); return;
        }
        var rc = t.closest('[data-rencol]'); if (rc) { var n2 = window.prompt('New name for this collection', ''); if (n2) gcmd('variable.renameCollection', { collection: rc.getAttribute('data-rencol'), name: n2 }, [], 'Renamed'); return; }
        var dc = t.closest('[data-delcol]'); if (dc) { if (window.confirm('Delete this collection and every variable in it? Layers bound to them keep their current values.')) gcmd('variable.deleteCollection', { collection: dc.getAttribute('data-delcol') }, [], 'Collection deleted'); return; }
        var dv = t.closest('[data-delvar]'); if (dv) { gcmd('variable.delete', { variable: dv.getAttribute('data-delvar') }, [], 'Variable deleted'); return; }
      });
      v.addEventListener('change', function (e) {
        var el = e.target; if (!el || !el.getAttribute || !el.getAttribute('data-setvar')) return;
        var ty = el.getAttribute('data-vty'), val = ty === 'boolean' ? el.checked : ty === 'number' ? Number(el.value) || 0 : el.value;
        gcmd('variable.set', { variable: el.getAttribute('data-setvar'), mode: el.getAttribute('data-vmode') || undefined, value: val }, [], null);
      });
    }
    setInterval(function () {
      try {
        if (!isActiveTab()) return; ensureFrame(); if (!document.getElementById('fcWbViews')) return; wireAssets();
        if (!document.querySelector('#fcWbViews .on')) paint();
        var cn = document.querySelector('#fcWbViews [data-view="copies"] .cn');
        if (cn) { var tot = Object.keys(S.sandboxes).length + Object.keys(S.creations || {}).length, stg = stagedIds().length; var t = tot ? (stg ? tot + ' \u00b7 ' + stg + '\u2713' : String(tot)) : ''; if (cn.textContent !== t) cn.textContent = t; cn.style.display = tot ? '' : 'none'; }
        if (view === 'layers') renderLayers(); else if (view === 'assets' || view === 'vars') { if (Date.now() - assetsAt > 4000) loadAssets(false); }
      } catch (_) { }
    }, 500);
  })();
  var wbHoverRow = null;
  var hdrCss = document.createElement('style');
  hdrCss.textContent = 'body.fc-wb-active .sel-resize-zone{display:none !important;}body.fc-wb-active > header{display:none !important;}body.fc-wb-active #fcWbInsp{top:10px !important;}';   // inside the Workbench the top header is out of the way
  document.head.appendChild(hdrCss);
  var figCss = document.createElement('style');
  figCss.textContent = 'body.fc-wb-active #stage{cursor:default;} body.fc-wb-active #stage.dragging{cursor:grabbing;}';
  document.head.appendChild(figCss);
  // Hover on the Workbench panel's rows: outline that layer on the copy. Delegated (works even when the list is re-rendered
  // under the pointer) and driven by the cached full copy tree, which is preloaded while the Workbench tab is open.
  function wbCopyKeyFor(id) { var sc = sandboxContaining(id); return sc ? String(sc.copyId) : ''; }
  function wbOutline(tn, row) {
    if (tn && tn.absoluteBounds && typeof window.renderHoverHighlightOverlay === 'function') {
      window.renderHoverHighlightOverlay(tn);
      if (row && row.classList) row.classList.add('hover-preview');
      return true;
    }
    return false;
  }
  document.addEventListener('mouseover', function (ev) {
    var t = ev.target; if (!t || !t.closest) return;
    var row = t.closest('#leftUnsyncedSection .uns-body .layer-item[data-node-id]');
    if (!row) return;
    var id = Number(row.getAttribute('data-node-id')) || 0;
    var key = id ? wbCopyKeyFor(id) : '';
    if (!key) return;
    wbHoverRow = row; wbHoverId = id;
    var cached = S.copyTrees[key] && S.copyTrees[key].node;
    if (!wbOutline(findIn(cached, id), row)) {
      ensureCopyTree(key).then(function (tree) { if (wbHoverId === id) wbOutline(findIn(tree, id), row); });
    }
  }, true);
  document.addEventListener('mouseout', function (ev) {
    var t = ev.target; if (!t || !t.closest) return;
    var row = t.closest('#leftUnsyncedSection .uns-body .layer-item[data-node-id]');
    if (!row) return;
    var to = ev.relatedTarget;
    if (to && to.closest && to.closest('#leftUnsyncedSection .uns-body .layer-item[data-node-id]') === row) return;   // still inside the same row
    if (Number(row.getAttribute('data-node-id')) === wbHoverId) { wbHoverId = 0; wbHoverRow = null; }
    if (row.classList) row.classList.remove('hover-preview');
    try { if (typeof window.renderHoverHighlightOverlay === 'function') window.renderHoverHighlightOverlay(null); } catch (_) { }
  }, true);
  var wbHoverId = 0;
  // keep every copy's full tree warm while the Workbench tab is open so the first hover already has something to outline
  setInterval(function () {
    try {
      var sb = document.getElementById('leftSidebar');
      if (!sb || sb.getAttribute('data-tab') !== 'unsynced') return;
      for (var k in S.sandboxes) ensureCopyTree(k);
      for (var k2 in (S.creations || {})) ensureCopyTree(k2);
    } catch (_) { }
  }, 1500);

  // ---- Workbench navigation rules: while active, the page's navigation stays inside the Workbench item ----
  var allowExit = false;
  var orig = {};
  function wbBase() {  // index in the isolation stack of the sandbox copy's root (the top of the Workbench item), or -1
    try {
      if (typeof isolationStack === 'undefined') return -1;
      for (var i = 0; i < isolationStack.length; i++) { var nid = String(isolationStack[i].nodeId); if (S.sandboxes[nid] || (S.sectionId && Number(nid) === Number(S.sectionId))) return i; }
    } catch (_) { }
    return -1;
  }
  function inWb() { return Boolean(window.__fcWbActive) && !allowExit && wbBase() >= 0; }
  function atTop() { return isolationStack.length - 1 <= wbBase(); }
  // Back to the top layer of the Workbench item: the same view you get when you first click the item to enter it.
  function goWorkbenchTop() {
    var base = wbBase();
    if (base < 0) return;
    var copyId = Number(isolationStack[base].nodeId);
    try { if (!atTop() && typeof window.jumpToIsolationLevel === 'function') window.jumpToIsolationLevel(base); } catch (_) { }
    setTimeout(function () {
      try { if (typeof selectLayer === 'function') selectLayer(copyId, false); } catch (_) { }
      try {
        if (typeof loadIsolatedOrFullImage === 'function' && typeof isolatedRootNode !== 'undefined' && isolatedRootNode) {
          loadIsolatedOrFullImage(isolatedRootNode, null, function () { try { if (typeof renderSelectionOverlay === 'function') renderSelectionOverlay(currentSelectedNode); } catch (_) { } });
        }
      } catch (_) { }
    }, 150);
  }
  window.fcWorkbenchTop = goWorkbenchTop;
  function exitWorkbench() {
    allowExit = true;
    try { if (typeof orig.exitAllIsolations === 'function') orig.exitAllIsolations(); else if (typeof window.exitAllIsolations === 'function') window.exitAllIsolations(); } finally { allowExit = false; }
    setTimeout(syncActive, 50);
  }
  window.fcExitWorkbench = exitWorkbench;
  // The Workbench's own scaffolding (the WORKBENCH section, its title and the captions) is not a layer you work on:
  // while the Workbench is active it can't be highlighted, selected or isolated. Only the copies and their layers can.
  var allowChrome = false;
  function isChrome(id) { return Boolean(S.chrome && S.chrome[String(Number(id))]); }
  var wrappers = {
    exitAllIsolations: function (prev) { return function () {
      if (!inWb()) return prev.apply(this, arguments);
      goWorkbenchTop();                                                    // "up to the top" = the Workbench item's top layer, never Full Page
    }; },
    stepBackIsolation: function (prev) { return function () {
      if (!inWb() || !atTop()) return prev.apply(this, arguments);         // deeper than the item's root: normal one-level back
      toast('Already at the top of this Workbench item.', 'info');
      return false;
    }; },
    jumpToIsolationLevel: function (prev) { return function (idx) {
      if (inWb() && idx < wbBase()) idx = wbBase();                        // never jump out past the Workbench item
      return prev.apply(this, [idx].concat([].slice.call(arguments, 1)));
    }; },
    previewPanelComponent: function (prev) { return function (nodeId, rowEl) {
      // Hovering a row in the Workbench panel while inside the Workbench: outline that item's counterpart in the COPY only
      var id = Number(nodeId) || 0;
      try {
        if (id && window.__fcWbActive && rowEl && rowEl.closest && rowEl.closest('#leftUnsyncedSection')) {
          var base = wbBase();
          var copyKey = base >= 0 ? String(isolationStack[base].nodeId) : '';
          var sb = copyKey && S.sandboxes[copyKey];
          var mapped = sb && sb.map ? Number(sb.map[String(id)]) : 0;
          if (!mapped) { for (var k in S.sandboxes) { var m = S.sandboxes[k].map || {}; if (m[String(id)]) { mapped = Number(m[String(id)]); copyKey = k; break; } } }
          if (!mapped) { var insd = sandboxContaining(id); if (insd) { mapped = id; copyKey = String(insd.copyId); } }   // the row IS a copy layer
          if (mapped) {
            wbHoverRow = rowEl;
            var cached = S.copyTrees[copyKey] && S.copyTrees[copyKey].node;
            var tn = findIn(cached, mapped);
            if (tn && tn.absoluteBounds && typeof window.renderHoverHighlightOverlay === 'function') {
              window.renderHoverHighlightOverlay(tn);
              if (rowEl.classList) rowEl.classList.add('hover-preview');
              ensureCopyTree(copyKey);                                  // keep it fresh for next time
              return;
            }
            // not loaded yet: fetch the copy's full tree, then outline it if the pointer is still on this row
            ensureCopyTree(copyKey).then(function (tree) {
              if (wbHoverRow !== rowEl) return;
              var n2 = findIn(tree, mapped);
              if (n2 && n2.absoluteBounds && typeof window.renderHoverHighlightOverlay === 'function') {
                window.renderHoverHighlightOverlay(n2);
                if (rowEl.classList) rowEl.classList.add('hover-preview');
              }
            });
            id = mapped;                                                 // meanwhile let the page try with the copy's id
          }
        }
      } catch (_) { }
      return prev.call(this, id, rowEl);
    }; },
    clearPanelComponentPreview: function (prev) { return function (rowEl) {
      if (!rowEl || rowEl === wbHoverRow) wbHoverRow = null;
      return prev.apply(this, arguments);
    }; },
    targetParentComponent: function (prev) { return function (ev) {
      if (inWb() && atTop()) {
        var iso = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? Number(isolatedRootNode.id) : 0;
        var sel = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? Number(currentSelectedNode.id) : 0;
        if (!sel || sel === iso || isChrome(sel)) { if (ev && ev.stopPropagation) ev.stopPropagation(); toast('Already at the top of this Workbench item.', 'info'); return; }
      }
      return prev.apply(this, arguments);
    }; },
    fcAbbrevName: function (prev) { return function (n) {
      // a sandbox copy is named "WB · <original name>": abbreviate the original's name (TWHT), not the prefix (WTWH)
      if (n && typeof n.name === 'string' && /^WB\s*\u00b7\s*/.test(n.name)) {
        var c = Object.assign({}, n, { name: n.name.replace(/^WB\s*\u00b7\s*/, '') });
        return prev.call(this, c);
      }
      return prev.apply(this, arguments);
    }; },
    toggleMainLayerFold: function (prev) { return function (nid, expanded, ev) {
      if (Number(S.sectionId) && Number(nid) === Number(S.sectionId)) {   // the Workbench row never expands in the Layer Tree
        if (ev) { try { ev.preventDefault(); ev.stopPropagation(); } catch (_) { } }
        return Promise.resolve();
      }
      return prev.apply(this, arguments);
    }; },
    // the Studio's own one-layer Delete / arrow-nudge / duplicate would race the Workbench's multi-layer versions: switch them off while in the Workbench
    fcCanvasDeleteSelected: function (prev) { return function () { if (window.__fcWbActive) return; return prev.apply(this, arguments); }; },
    fcCanvasNudgeSelected: function (prev) { return function () { if (window.__fcWbActive) return; return prev.apply(this, arguments); }; },
    fcCanvasDuplicateSelected: function (prev) { return function () { if (window.__fcWbActive) return; return prev.apply(this, arguments); }; },
    // Inside the Workbench the camera never jumps when you select something: you pan and zoom yourself
    focusNodeBounds: function (prev) { return function () {
      if (window.__fcWbActive) return;
      return prev.apply(this, arguments);
    }; },
    renderSelectionOverlay: function (prev) { return function (node) {
      // Focused on the Workbench itself: no glowing selection box or corner handles around it
      if (node && isChrome(node.id)) {
        var b = document.getElementById('selBox');
        if (b) b.style.display = 'none';
        return;
      }
      return prev.apply(this, arguments);
    }; },
    // ---- the Workbench itself is not highlightable / selectable / isolatable while you are in it ----
    renderHoverHighlightOverlay: function (prev) { return function (node) {
      if (window.__fcWbActive && node && isChrome(node.id)) node = null;
      return prev.call(this, node);
    }; },
    applyInstantNodeSelection: function (prev) { return function (node) {
      if (window.__fcWbActive && !allowChrome && node && isChrome(node.id)) return Promise.resolve();
      return prev.apply(this, arguments);
    }; },
    selectLayer: function (prev) { return function (id) {
      if (window.__fcWbActive && !allowChrome && id && isChrome(id)) return Promise.resolve();
      return prev.apply(this, arguments);
    }; },
    isolateNode: function (prev) { return function (node) {
      if (!allowChrome && node && isChrome(node.id) && Number(node.id) !== Number(S.sectionId)) return Promise.resolve();   // the Workbench section itself can be entered; other scaffolding can't
      return prev.apply(this, arguments);
    }; },
    isolateNodeById: function (prev) { return function (id) {
      if (!allowChrome && id && isChrome(id) && Number(id) !== Number(S.sectionId)) return Promise.resolve();
      return prev.apply(this, arguments);
    }; }
  };
  function installNav() {
    Object.keys(wrappers).forEach(function (name) {
      var cur = window[name];
      if (typeof cur === 'function' && !cur.__wbWrap) {
        if (!orig[name]) orig[name] = cur;                  // the page's own original (used for deliberate exits)
        var w = wrappers[name](cur);                         // each wrapper keeps its own reference to what it wraps
        w.__wbWrap = true;
        window[name] = w;
      }
    });
  }

  var lastActiveKey = '';
  var redirecting = false;
  function syncActive() {
    try {
      var isoNode = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? Number(isolatedRootNode.id) : 0;
      if (isoNode && isChrome(isoNode) && Number(isoNode) !== Number(S.sectionId) && !allowChrome && !redirecting) {
        redirecting = true;
        var first = Object.keys(S.sandboxes)[0];
        Promise.resolve(first ? showCopy(first, first) : hardExit()).then(function () { redirecting = false; }, function () { redirecting = false; });
      }
    } catch (_) { redirecting = false; }
    var act = computeActive();
    var key = act ? String(act.copyId || 'ws') : '';
    if (key !== lastActiveKey) {
      lastActiveKey = key;
      var wasActive = Boolean(window.__fcWbActive);
      window.__fcWbActive = Boolean(act);
      setTimeout(function () { try { window.dispatchEvent(new Event('resize')); if (Boolean(act) && typeof fitToStage === 'function') fitToStage(); } catch (_) { } }, 120);   // the top header hides/shows: let the canvas use the new room
      if (act && !wasActive && !window.__fcWbHintShown) { window.__fcWbHintShown = true; toast('Workbench: drag assets to move them. Hold Space or use the middle mouse button to pan, scroll to zoom.', 'info'); }
      if (act && !wasActive) {                       // entered the Workbench: show the Workbench tab in the footer
        var ct = currentTab();
        if (ct && ct !== 'unsynced') { autoPrevTab = ct; gotoTab('unsynced'); }
      } else if (!act && wasActive) {                // left it: go back to the tab we came from
        if (autoPrevTab && currentTab() === 'unsynced') gotoTab(autoPrevTab);
        autoPrevTab = '';
      }
      document.body.classList.toggle('fc-wb-active', Boolean(act));
      var origRoot = 0;
      if (act && act.copyId && S.sandboxes[String(act.copyId)]) origRoot = Number(S.sandboxes[String(act.copyId)].origRoot) || 0;
      window.__fcWbActiveInfo = act ? { copyId: act.copyId, origRoot: origRoot } : null;
      try { window.dispatchEvent(new CustomEvent('fc-workbench-change', { detail: { active: Boolean(act), copyId: act ? act.copyId : 0, origRoot: origRoot } })); } catch (_) { }
    }
    ensureChips();
  }
  window.fcWorkbenchActive = function () { return Boolean(window.__fcWbActive); };

  // ---- footer tabs (Layer Tree | Workbench | Context): drive the real tab buttons ----
  function currentTab() { var a = document.querySelector('#leftTabBar .tb.active'); return a ? a.getAttribute('data-t') : ''; }
  var tabNavSuppress = false;   // true while WE click a tab (automatic switches must not trigger the tab's own navigation)
  function gotoTab(t) {
    var b = document.querySelector('#leftTabBar .tb[data-t="' + t + '"]');
    if (b && !b.classList.contains('active')) { tabNavSuppress = true; try { b.click(); } finally { tabNavSuppress = false; } }
  }
  var autoPrevTab = '';   // the tab we left when entering the Workbench, so leaving it can return there

  // ---- click the Workbench header → take me to the Workbench on the canvas ----
  // (the ▲ arrow still collapses the panel, and 🗑 still clears it)
  // The TOP layer of the Workbench = the WORKBENCH section on the main canvas, with every copy (every parent item you sent) inside it.
  async function goToWorkbenchTopLayer(quiet) {
    if (window.__fcWbPagesMode) return;
    var secId = Number(S.sectionId) || 0;
    var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
    var secNode = (secId && typeof findNodeById === 'function') ? findNodeById(tree, secId) : null;
    if (!secNode && secId && S.sectionPage && typeof selectPage === 'function') {        // the Workbench lives on another page of this app: go there first
      try {
        await selectPage(S.sectionPage); await new Promise(function (r) { setTimeout(r, 400); });
        tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
        secNode = findNodeById(tree, secId);
      } catch (_) { }
    }
    if (!secNode) { if (!quiet) toast('The Workbench is empty. Click an asset in the list to open its copy.', 'info'); return; }
    try {
      autoPrevTab = '';                                        // you asked for the Workbench on purpose: the footer must stay on the Workbench tab
      hardExit();                                              // leave any isolation (a real screen or a copy): the Workbench lives on the main canvas
      if (typeof pollState === 'function') await pollState(true);
      await new Promise(function (r) { setTimeout(r, 200); });
      allowChrome = true;
      try {
        if (typeof isolateNodeById === 'function') await isolateNodeById(secId);        // go INSIDE the Workbench: its copies fill the canvas and are edited like any other layer
        else if (typeof selectLayer === 'function') await selectLayer(secId, true);
      } finally { allowChrome = false; }
    } catch (_) { allowChrome = false; goTo(secId); }
  }
  // "+ New workbench": create a blank artboard inside the Workbench on the canvas (this also creates the Workbench
  // itself the first time), then take the canvas into it so you can draw assets with the Workbench tools.
  window.fcWbNewWorkbench = async function (btn) {
    if (btn) { btn.disabled = true; btn.textContent = 'Creating…'; }
    try {
      var n = Object.keys(S.creations || {}).length + 1;
      var out = await api('wb_tool', { action: 'create', kind: 'frame', x: 0, y: 0, width: 390, height: 844 });
      if (out && out.nodeId) {
        try { await api('wb_tool', { action: 'set', nodeId: out.nodeId, props: { name: 'Workbench ' + (n < 10 ? '0' + n : n) } }); } catch (_) { }
      }
      if (typeof pollState === 'function') await pollState(true);
      try { updateCopyIds(); render(); } catch (_) { }
      toast('✓ New workbench ready: draw your assets on the canvas', 'success');
      await goToWorkbenchTopLayer(true);
    } catch (err) {
      var msg = String((err && err.message) || err || 'failed');
      toast(/Master Orchestrator/i.test(msg)
        ? 'This studio is Craftlas itself, which is locked against editing its own document. Open another app\'s studio to make assets.'
        : 'Could not create a workbench: ' + msg, 'amber');
    } finally {
      if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = '+ New workbench'; }
    }
  };
  async function goToWorkbench() {
    // already inside a Workbench item: the header means "top of the item" (the Workbench rules keep you in here)
    if (window.__fcWbActive && wbBase() >= 0) { goWorkbenchTop(); return; }
    return goToWorkbenchTopLayer(false);
  }
  // Pressing the Workbench tab in the panel footer takes you to the top layer of the Workbench (the tab itself still switches normally)
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    if (!t.closest('#leftTabBar .tb[data-t="unsynced"]')) return;
    if (tabNavSuppress || window.__fcWbPagesMode) return;     // pages mode: asset_window.js opens the workbench page instead
    setTimeout(function () { goToWorkbenchTopLayer(true); }, 60);
  }, true);

  // The Layer Tree tab is for the main canvas only. Pressing it while you are in the Workbench LEAVES the Workbench:
  // back to the main canvas, nothing selected, and the tree lists the canvas's own assets (the Workbench stays a single link row).
  // "In the Workbench" = isolated inside a copy, OR focused on the Workbench section / any layer inside it
  function selectedInWorkbench() {
    try {
      var sel = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? Number(currentSelectedNode.id) : 0;
      return Boolean(sel && (window.__fcWbCopyIds || {})[String(sel)]);
    } catch (_) { return false; }
  }
  function inWorkbenchNow() { try { return Boolean(window.__fcWbActive) || wbBase() >= 0 || selectedInWorkbench(); } catch (_) { return false; } }
  // Zoom to the MAIN canvas's top layer: every main screen in view (the Workbench area out to the right is left out)
  function focusMainCanvas() {
    try {
      var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
      var sec = Number(S.sectionId) || 0, x0 = 1e18, y0 = 1e18, x1 = -1e18, y1 = -1e18, n = 0;
      tree.forEach(function (nd) {
        if (!nd || Number(nd.id) === sec || !nd.absoluteBounds) return;
        var b = nd.absoluteBounds;
        x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height); n++;
      });
      if (!n) return;
      var pseudo = { id: -1, name: 'Main canvas', type: 'FRAME', absoluteBounds: { x: x0, y: y0, width: x1 - x0, height: y1 - y0 } };
      var fn = window.focusNodeBounds || (typeof focusNodeBounds === 'function' ? focusNodeBounds : null);
      if (fn) fn(pseudo, true);
    } catch (_) { }
  }
  function leaveWorkbenchToMainCanvas() {
    var wasIsolated = false;
    try { wasIsolated = (typeof isolationStack !== 'undefined' && isolationStack.length > 0); } catch (_) { }
    hardExit();                                                       // leave every isolation level
    setTimeout(function () {
      try { if (typeof applyInstantNodeSelection === 'function') applyInstantNodeSelection(null, []); } catch (_) { }   // nothing selected
      try { if (typeof window.refreshLeftLayerTreeNow === 'function') window.refreshLeftLayerTreeNow(true); } catch (_) { }
      try { autoPrevTab = ''; syncActive(); } catch (_) { }
      setTimeout(focusMainCanvas, wasIsolated ? 350 : 60);            // after the full-page image is back, focus the main screens
    }, 150);
  }
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    if (!t.closest('#leftTabBar .tb[data-t="layers"]')) return;
    if (tabNavSuppress || window.__fcWbPagesMode) return;
    if (inWorkbenchNow()) leaveWorkbenchToMainCanvas();               // the tab itself still switches normally right after
  }, true);

  // Clicking the Workbench row in the Layer Tree: switch the footer to the Workbench tab AND go there on the canvas
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var row = t.closest('#layerTree .layer-item[data-node-id]');
    if (!row) return;
    var sec = Number(S.sectionId) || 0;
    if (!sec || Number(row.getAttribute('data-node-id')) !== sec) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    gotoTab('unsynced');
    goToWorkbench();
  }, true);
  document.addEventListener('dblclick', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var row = t.closest('#layerTree .layer-item[data-node-id]');
    if (row && Number(S.sectionId) && Number(row.getAttribute('data-node-id')) === Number(S.sectionId)) { ev.preventDefault(); ev.stopImmediatePropagation(); }
  }, true);
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var hdr = t.closest('#leftUnsyncedSection .uns-hdr');
    if (!hdr) return;
    if (t.closest('.uns-caret') || t.closest('.uns-copyctx') || t.closest('.uns-aigen') || t.closest('.uns-trash') || t.closest('.uns-back')) return;   // collapse arrow, trash and back keep their own jobs
    ev.preventDefault(); ev.stopImmediatePropagation();
    goToWorkbench();
  }, true);
  (function () {
    var hs = document.createElement('style');
    hs.textContent = '#leftUnsyncedSection .uns-hdr{cursor:pointer;}#leftUnsyncedSection .uns-hdr:hover .uns-title{filter:brightness(1.25);}';
    document.head.appendChild(hs);
  })();
  function retitleHeader() {
    var hdr = document.querySelector('#leftUnsyncedSection .uns-hdr');
    var want = 'Click to go to the Workbench on the canvas. Use the arrow to collapse this panel.';
    if (hdr && hdr.title !== want) hdr.title = want;
    var car = document.querySelector('#leftUnsyncedSection .uns-caret');
    if (car && car.title !== 'Collapse / expand this panel') car.title = 'Collapse / expand this panel';
  }

  // ---- the Workbench section in the Layer Tree: unique colour + Workbench logo + a real name instead of "Frame" ----
  var LOGO = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="9" width="20" height="3" rx="1"/><path d="M4.5 12v9M19.5 12v9"/><path d="M4.5 16.5h15" opacity=".6"/><path d="M5 9V5.5h4V9"/><path d="M7 5.5V4"/><path d="m14 9 1.2-4.2 3.3.9L17.3 9"/><path d="M16.3 6.2 17 4" opacity=".7"/></svg>';
  var lcss = document.createElement('style');
  lcss.textContent =
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-row{background:linear-gradient(90deg,rgba(16,185,129,.20),rgba(16,185,129,.05)) !important;border-color:rgba(52,211,153,.55) !important;box-shadow:inset 3px 0 0 #34d399,0 0 14px -6px rgba(52,211,153,.6) !important;}' +
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-row.sel{background:linear-gradient(90deg,rgba(16,185,129,.32),rgba(16,185,129,.10)) !important;}' +
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-row .ls-layer-name{color:#a7f3d0 !important;font-weight:700 !important;font-family:inherit !important;letter-spacing:.02em;}' +
    '.ls-tree-node:has(> .layer-item.fc-wb-row) > .ls-tree-children-wrap{display:none !important;}' +
    '.ls-tree-node:has(> .layer-item.fc-wb-row){display:none !important;}' +   /* the Workbench lives in its own tab and window, not in the Layer Tree */
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-row{cursor:pointer;}' +
    '.fc-wb-logo{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;flex-shrink:0;border-radius:6px;background:rgba(16,185,129,.2);border:1px solid rgba(52,211,153,.55);color:#6ee7b7;}' +
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-row .fc-rowq,#leftSidebar .layer-item.ls-layer-row.fc-wb-in .fc-rowq{display:none !important;}' +
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-in{box-shadow:inset 2px 0 0 rgba(52,211,153,.55) !important;}' +
    '#leftSidebar .layer-item.ls-layer-row.fc-wb-in .ls-layer-name{color:#86efac !important;}';
  document.head.appendChild(lcss);

  function decorateLayerTree() {
    var tree = document.getElementById('layerTree');
    if (!tree) return;
    var sec = Number(S.sectionId) || 0;
    var scratch = window.__fcWbCopyIds || {};
    Array.prototype.forEach.call(tree.querySelectorAll('.layer-item[data-node-id]'), function (row) {
      var id = Number(row.getAttribute('data-node-id') || 0);
      if (!id) return;
      var isSec = sec && id === sec;
      if (isSec) {
        if (!row.classList.contains('fc-wb-row')) row.classList.add('fc-wb-row');
        var nm = row.querySelector('.ls-layer-name');
        if (nm && nm.textContent !== 'Workbench') nm.textContent = 'Workbench';
        var main = row.querySelector('.ls-row-main');
        if (main && !main.querySelector('.fc-wb-logo')) {
          var logo = document.createElement('span'); logo.className = 'fc-wb-logo'; logo.title = 'Workbench: scratch copies live here'; logo.innerHTML = LOGO;
          var chev = main.querySelector('.ls-chevron-btn, .ls-chevron-spacer');
          if (chev && chev.nextSibling) main.insertBefore(logo, chev.nextSibling); else main.insertBefore(logo, main.firstChild);
        }
        row.title = 'Click to go to the Workbench';
        // not expandable in the Layer Tree: no arrow, no children (its copies are reached from the Workbench panel)
        var chevB = row.querySelector('.ls-chevron-btn');
        if (chevB) { var spc = document.createElement('span'); spc.className = 'ls-chevron-spacer'; chevB.parentNode.replaceChild(spc, chevB); }
        var tnode = row.closest('.ls-tree-node');
        var kids = tnode ? tnode.querySelector(':scope > .ls-tree-children-wrap') : null;
        if (kids && kids.style.display !== 'none') kids.style.display = 'none';
      } else if (scratch[String(id)]) {
        if (!row.classList.contains('fc-wb-in')) row.classList.add('fc-wb-in');
      }
    });
  }
  var ltObs = null, ltObsEl = null;
  function watchLayerTree() {
    var tree = document.getElementById('layerTree');
    if (!tree) return;
    if (tree !== ltObsEl) {                      // (re)attach if the element was replaced
      if (ltObs) ltObs.disconnect();
      ltObsEl = tree;
      ltObs = new MutationObserver(function () { decorateLayerTree(); });   // runs before the next paint, so no flicker
      ltObs.observe(tree, { childList: true, subtree: true });
    }
    decorateLayerTree();
  }

  async function loadState() {
    try { await api('workbench_list'); } catch (_) { /* read-only app or offline */ }
    render();
  }
  loadState();
  setInterval(function () { updateCopyIds(); ensureTrash(); render(); installNav(); syncActive(); retitleHeader(); watchLayerTree(); ensureStagingBtn(); renderStaging();
    try { if (window.__fcWbActive && wbBase() >= 0) ensureCopyTree(String(isolationStack[wbBase()].nodeId)); } catch (_) { }
  }, 400);
  setInterval(loadState, 15000);
})();
