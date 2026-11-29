/* Notes: a floating, movable, resizable window for free-form notes.
 * The toggle sits on the right side of the top header (body > header .hdr-right).
 * Notes are kept per application and saved as you type, in two places:
 *   - this browser (localStorage), written on every keystroke so nothing is lost on refresh / exit;
 *   - the server (/api/notes -> /root/output/figcraft/notes/<app>.md), so they follow you across devices
 *     and the agents working on this server can read them. */
(function () {
  if (window.__fcNotesInit) return;
  window.__fcNotesInit = true;

  var APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : 'studio';
  var TEXT_KEY = 'fc_notes_text_v1:' + APP;
  var DIRTY_KEY = 'fc_notes_dirty_v1:' + APP;   // '1' while this browser holds edits the server has not confirmed
  var BACKUP_KEY = 'fc_notes_backup_v1:' + APP;  // this browser's text from just before a server copy replaced it
  var RECT_KEY = 'fc_notes_rect_v1';
  var OPEN_KEY = 'fc_notes_open_v1';
  var MIN_W = 260, MIN_H = 180;

  function get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); return true; } catch (_) { return false; } }

  // ---- server copy ----
  var pushTimer = null, pushing = false;
  function setStatus(t) { var e = document.getElementById('fcNotesStatus'); if (e) e.textContent = t; }
  function body() { return JSON.stringify({ app: APP, text: get(TEXT_KEY) || '' }); }
  async function push() {
    pushTimer = null;
    if (pushing) { schedulePush(300); return; }
    pushing = true;
    var sent = get(TEXT_KEY) || '';
    try {
      var res = await fetch('/api/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ app: APP, text: sent }), keepalive: sent.length < 60000 });
      var d = await res.json();
      if (!d || !d.ok) throw new Error('save failed');
      if ((get(TEXT_KEY) || '') === sent) { set(DIRTY_KEY, '0'); setStatus('Saved'); }
      else schedulePush(300);                       // typed more while this was in flight
    } catch (_) {
      setStatus('Saved in this browser · server not reached, retrying');
      schedulePush(5000);
    } finally { pushing = false; }
  }
  function schedulePush(ms) { if (pushTimer) clearTimeout(pushTimer); pushTimer = setTimeout(push, ms); }
  // Leaving the page: hand any unconfirmed edits to the browser to deliver even after the page is gone.
  function beaconIfDirty() {
    if (get(DIRTY_KEY) !== '1') return;
    var b = body();
    if (pushTimer) { clearTimeout(pushTimer); pushTimer = null; }
    try {
      if (navigator.sendBeacon && navigator.sendBeacon('/api/notes', new Blob([b], { type: 'text/plain' }))) return;
    } catch (_) { }
    try { fetch('/api/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: b, keepalive: true }).catch(function () { }); } catch (_) { }
  }
  // On load: unconfirmed local edits (or notes written before the server copy existed) go up; otherwise the server copy comes down.
  async function syncFromServer() {
    try {
      var res = await fetch('/api/notes?app=' + encodeURIComponent(APP), { cache: 'no-store' });
      var d = await res.json();
      if (!d || !d.ok) return;
      var local = get(TEXT_KEY) || '', remote = String(d.text || '');
      if (local === remote) { set(DIRTY_KEY, '0'); return; }
      // Upload when this browser has unconfirmed edits, or when the server has never had a notes file at all.
      // (A file that exists but is empty is a real state: the notes were cleared, and that wins.)
      var neverSaved = !(Number(d.updatedAt) > 0);
      if (get(DIRTY_KEY) === '1' || (neverSaved && !remote && local)) { set(DIRTY_KEY, '1'); push(); return; }
      // The server copy is taking over: never throw this browser's text away, keep it so it can be brought back.
      if (local) set(BACKUP_KEY, local);
      set(TEXT_KEY, remote);
      var ta = document.getElementById('fcNotesText');
      if (ta && ta.value !== remote) { ta.value = remote; setStatus('Updated from server'); }
      syncUndo();
    } catch (_) { }
  }

  // ---- Names tab: your own names for elements (CSS selector -> name) ----
  // Kept in this browser and on the server next to the notes (/root/output/figcraft/notes/<app>.names.md, JSON),
  // so the agents working on this server use the same vocabulary.
  var NAMES_KEY = 'fc_names_v1:' + APP, NAMES_DIRTY_KEY = 'fc_names_dirty_v1:' + APP, TAB_KEY = 'fc_notes_tab_v1';
  var NAMES_APP = APP + '.names';
  var editing = -1, namesPushTimer = null;
  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function parseNames(t) {
    try { var a = JSON.parse(t || '[]'); if (Array.isArray(a)) return a.filter(function (x) { return x && typeof x.selector === 'string' && typeof x.name === 'string'; }).map(function (x) { return { name: x.name, selector: x.selector }; }); } catch (_) { }
    return [];
  }
  function loadNames() { return parseNames(get(NAMES_KEY)); }
  function namesJson(list) { return JSON.stringify(list, null, 2); }
  async function pushNames() {
    namesPushTimer = null;
    var sent = get(NAMES_KEY) || '[]';
    try {
      var res = await fetch('/api/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ app: NAMES_APP, text: sent }), keepalive: sent.length < 60000 });
      var d = await res.json();
      if (!d || !d.ok) throw new Error('save failed');
      if ((get(NAMES_KEY) || '[]') === sent) set(NAMES_DIRTY_KEY, '0'); else namesPushTimer = setTimeout(pushNames, 300);
    } catch (_) { namesPushTimer = setTimeout(pushNames, 5000); }
  }
  function saveNames(list) {
    set(NAMES_KEY, namesJson(list)); set(NAMES_DIRTY_KEY, '1');
    if (namesPushTimer) clearTimeout(namesPushTimer);
    pushNames();
  }
  async function syncNamesFromServer() {
    try {
      var res = await fetch('/api/notes?app=' + encodeURIComponent(NAMES_APP), { cache: 'no-store' });
      var d = await res.json();
      if (!d || !d.ok) return;
      var local = get(NAMES_KEY) || '', remote = String(d.text || '');
      if (local === remote) { set(NAMES_DIRTY_KEY, '0'); return; }
      if (get(NAMES_DIRTY_KEY) === '1' || (!parseNames(remote).length && parseNames(local).length)) { set(NAMES_DIRTY_KEY, '1'); pushNames(); return; }
      if (!remote) return;
      set(NAMES_KEY, namesJson(parseNames(remote)));
      if (editing < 0) renderNames();
    } catch (_) { }
  }
  function checkSelector(sel) {
    try { return { ok: true, count: document.querySelectorAll(sel).length }; } catch (_) { return { ok: false, count: 0 }; }
  }
  // Pressing a name: point at the element it stands for.
  function flashElement(entry) {
    var el = null;
    try { el = document.querySelector(entry.selector); } catch (_) { }
    var r = el ? el.getBoundingClientRect() : null;
    if (!el || (!r.width && !r.height)) {
      try { if (typeof showStudioToast === 'function') showStudioToast('"' + entry.name + '" (' + entry.selector + ') is not on screen right now', 'amber'); } catch (_) { }
      return false;
    }
    Array.prototype.forEach.call(document.querySelectorAll('.fc-name-flash'), function (x) { x.remove(); });
    var f = document.createElement('div');
    f.className = 'fc-name-flash';
    f.style.left = (r.left - 3) + 'px'; f.style.top = (r.top - 3) + 'px'; f.style.width = (r.width + 2) + 'px'; f.style.height = (r.height + 2) + 'px';
    var lab = document.createElement('span'); lab.textContent = entry.name;
    if (r.top < 26) { lab.style.top = 'auto'; lab.style.bottom = '-22px'; }
    f.appendChild(lab);
    document.body.appendChild(f);
    setTimeout(function () { f.style.opacity = '0'; }, 1400);
    setTimeout(function () { f.remove(); }, 1800);
    return true;
  }
  // ---- element picker: point at something on the page and click to bring its selector into the form ----
  // The selector is built the way the browser's "Copy selector" does it: the nearest id, then the path down from it.
  function cssEsc(v) { try { return CSS.escape(v); } catch (_) { return String(v).replace(/[^A-Za-z0-9_-]/g, '\\$&'); } }
  function idIsUnique(el) { try { return Boolean(el.id) && document.querySelectorAll('#' + cssEsc(el.id)).length === 1; } catch (_) { return false; } }
  function selectorFor(el) {
    if (!el || el.nodeType !== 1) return '';
    var parts = [], cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.documentElement) {
      if (idIsUnique(cur)) { parts.unshift('#' + cssEsc(cur.id)); break; }
      if (cur === document.body) { parts.unshift('body'); break; }
      var tag = cur.tagName.toLowerCase(), par = cur.parentElement, step = tag;
      if (par) {
        var sibs = Array.prototype.filter.call(par.children, function (c) { return c.tagName === cur.tagName; });
        if (sibs.length > 1) {
          var cls = Array.prototype.filter.call(cur.classList, function (c) { return /^[A-Za-z_][\w-]*$/.test(c); });
          var withCls = cls.length ? tag + '.' + cls.join('.') : '';
          var uniqueByClass = withCls && Array.prototype.filter.call(par.children, function (c) { try { return c.matches(withCls); } catch (_) { return false; } }).length === 1;
          step = uniqueByClass ? withCls : tag + ':nth-child(' + (Array.prototype.indexOf.call(par.children, cur) + 1) + ')';
        }
      }
      parts.unshift(step);
      cur = par;
    }
    var sel = parts.join(' > ');
    try { if (document.querySelector(sel) === el) return sel; } catch (_) { }
    // fall back to a strict position path, which always points at exactly this element
    parts = []; cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.body && cur !== document.documentElement) {
      if (idIsUnique(cur)) { parts.unshift('#' + cssEsc(cur.id)); return parts.join(' > '); }
      parts.unshift(cur.tagName.toLowerCase() + ':nth-child(' + (Array.prototype.indexOf.call(cur.parentElement.children, cur) + 1) + ')');
      cur = cur.parentElement;
    }
    parts.unshift('body');
    return parts.join(' > ');
  }
  var pick = null;   // { form, box, tag, el } while picking
  var PICK_EVENTS = ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'dblclick', 'contextmenu', 'touchstart', 'touchend'];
  function pickTarget(e) {
    var el = document.elementFromPoint(e.clientX, e.clientY);
    if (el && (el.id === 'fcPickBox' || el.id === 'fcPickTag')) el = null;
    return el;
  }
  function pickMove(e) {
    if (!pick) return;
    var el = pickTarget(e);
    pick.el = el;
    if (!el) { pick.box.style.display = 'none'; pick.tag.style.display = 'none'; return; }
    var r = el.getBoundingClientRect();
    pick.box.style.display = 'block';
    pick.box.style.left = r.left + 'px'; pick.box.style.top = r.top + 'px'; pick.box.style.width = Math.max(0, r.width - 4) + 'px'; pick.box.style.height = Math.max(0, r.height - 4) + 'px';
    pick.tag.textContent = selectorFor(el);
    pick.tag.style.display = 'block';
    var ty = r.top - 24; if (ty < 4) ty = Math.min(window.innerHeight - 24, r.bottom + 4);
    pick.tag.style.left = Math.max(4, Math.min(r.left, window.innerWidth - 60)) + 'px'; pick.tag.style.top = ty + 'px';
  }
  // While picking, nothing on the page may react to the pointer: the click only chooses the element.
  function pickSwallow(e) {
    if (!pick) return;
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    if (e.type !== 'click') return;
    var el = pickTarget(e) || pick.el, form = pick.form;
    var onPickBtn = el && el.closest && el.closest('[data-act="pick"], [data-gact="pick"]');
    stopPick();
    if (!el || onPickBtn) return;                       // pressing the picker button again just cancels
    var inp = form && form.isConnected ? form.querySelector('[data-f="selector"]') : null;
    if (!inp) return;
    inp.value = selectorFor(el);
    var box = inp.closest('.nm-form, .gr-head') || form;
    var err = box.querySelector('.nm-err'); if (err) err.style.display = 'none';
    var nm = box.querySelector('[data-f="name"], [data-f="gname"], [data-f="grename"]');
    if (box.classList && box.classList.contains('gr-addrow')) fillKnownName(box);
    if (nm) nm.focus();
    flashElement({ name: inp.value, selector: inp.value });
  }
  function pickKey(e) { if (pick && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); stopPick(); } }
  function startPick(form) {
    if (pick) { stopPick(); return; }
    ensureStyles();
    var box = document.createElement('div'); box.id = 'fcPickBox';
    var tag = document.createElement('div'); tag.id = 'fcPickTag';
    document.body.appendChild(box); document.body.appendChild(tag);
    pick = { form: form, box: box, tag: tag, el: null };
    document.documentElement.classList.add('fc-picking');
    var b = form.querySelector('[data-act="pick"], [data-gact="pick"]'); if (b) b.classList.add('on');
    window.addEventListener('pointermove', pickMove, true);
    window.addEventListener('mousemove', pickMove, true);
    PICK_EVENTS.forEach(function (t) { window.addEventListener(t, pickSwallow, { capture: true, passive: false }); });
    window.addEventListener('keydown', pickKey, true);
    try { if (typeof showStudioToast === 'function') showStudioToast('Point at an element and click to grab its selector. Esc cancels.', 'info'); } catch (_) { }
  }
  function stopPick() {
    if (!pick) return;
    pick.box.remove(); pick.tag.remove();
    document.documentElement.classList.remove('fc-picking');
    Array.prototype.forEach.call(document.querySelectorAll('#fcNotesPanel .pick.on'), function (b) { b.classList.remove('on'); });
    window.removeEventListener('pointermove', pickMove, true);
    window.removeEventListener('mousemove', pickMove, true);
    PICK_EVENTS.forEach(function (t) { window.removeEventListener(t, pickSwallow, { capture: true }); });
    window.removeEventListener('keydown', pickKey, true);
    pick = null;
  }

  function formHtml(entry, isEdit) {
    return '<div class="nm-form" data-form="' + (isEdit ? 'edit' : 'add') + '">' +
      '<input class="sel" data-f="selector" placeholder="Selector, e.g. #stage" spellcheck="false" autocapitalize="off" autocomplete="off" value="' + esc(entry ? entry.selector : '') + '"/>' +
      '<input data-f="name" placeholder="Your name for it" autocomplete="off" value="' + esc(entry ? entry.name : '') + '"/>' +
      '<button type="button" class="nm-b pick" data-act="pick" title="Pick an element on the page: point at it and click to bring its selector in" aria-label="Pick an element on the page"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/></svg></button>' +
      '<button type="button" class="nm-b ok" data-act="ok">OK</button>' +
      (isEdit ? '<button type="button" class="nm-b" data-act="cancel">Cancel</button><button type="button" class="nm-b del" data-act="delete">Delete</button>' : '') +
      '<span class="nm-err" style="display:none"></span></div>';
  }
  function renderNames() {
    var pane = document.getElementById('fcNamesPane');
    if (!pane) return;
    var list = loadNames();
    if (editing >= list.length) editing = -1;
    var h = editing < 0 ? formHtml(null, false) : '';
    if (!list.length) h += '<div class="nm-empty">No names yet. Put in a selector, give it a name and press OK. It becomes a button; press the button to point at the element.</div>';
    list.forEach(function (e, i) {
      if (i === editing) { h += formHtml(e, true); return; }
      h += '<div class="nm-row"><button type="button" class="nm-go" data-go="' + i + '" title="Show where this is">' + esc(e.name) + '</button>' +
        '<span class="nm-sel" title="' + esc(e.selector) + '">' + esc(e.selector) + '</span>' +
        '<button type="button" class="nm-b" data-edit="' + i + '">Edit</button></div>';
    });
    pane.innerHTML = h;
  }
  function submitForm(form) {
    var sel = form.querySelector('[data-f="selector"]').value.trim(), name = form.querySelector('[data-f="name"]').value.trim();
    var err = form.querySelector('.nm-err');
    function fail(m) { err.textContent = m; err.style.display = ''; }
    if (!sel) return fail('Put in a selector.');
    if (!name) return fail('Give it a name.');
    if (!checkSelector(sel).ok) return fail('That is not a valid selector.');
    var list = loadNames(), isEdit = form.getAttribute('data-form') === 'edit';
    var clash = list.some(function (e, i) { return e.name.toLowerCase() === name.toLowerCase() && !(isEdit && i === editing); });
    if (clash) return fail('You already use the name "' + name + '".');
    if (isEdit) list[editing] = { name: name, selector: sel }; else list.push({ name: name, selector: sel });
    editing = -1;
    saveNames(list);
    renderNames();
  }
  function onNamesClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var go = t.closest('[data-go]');
    if (go) { var en = loadNames()[Number(go.getAttribute('data-go'))]; if (en) flashElement(en); return; }
    var ed = t.closest('[data-edit]');
    if (ed) { editing = Number(ed.getAttribute('data-edit')); renderNames(); var f = document.querySelector('#fcNamesPane .nm-form [data-f="name"]'); if (f) f.focus(); return; }
    var act = t.closest('[data-act]');
    if (!act) return;
    var form = act.closest('.nm-form'), a = act.getAttribute('data-act');
    if (a === 'pick') startPick(form);
    else if (a === 'ok') submitForm(form);
    else if (a === 'cancel') { editing = -1; renderNames(); }
    else if (a === 'delete') {
      var list = loadNames(), gone = list[editing];
      var lockedBy = gone && loadGroups().filter(function (g) { return isAnchor(g, gone.name); }).map(function (g) { return g.name; });
      if (lockedBy && lockedBy.length) { window.alert('"' + gone.name + '" is the element for the group' + (lockedBy.length > 1 ? 's ' : ' ') + lockedBy.join(', ') + ', so it cannot be deleted. Unlink it there first.'); return; }
      if (!gone || !window.confirm('Delete the name "' + gone.name + '"?')) return;
      list.splice(editing, 1); editing = -1; saveNames(list); renderNames();
    }
  }
  function setTab(t) {
    var p = document.getElementById('fcNotesPanel');
    if (!p) return;
    t = (t === 'names' || t === 'groups') ? t : 'notes';
    p.setAttribute('data-tab', t); set(TAB_KEY, t);
    // the groups pane hangs off the eName tab: eName stays underlined while it is open, and the icon lights up
    Array.prototype.forEach.call(p.querySelectorAll('#fcNotesTabs button[data-tab]'), function (b) { b.classList.toggle('on', b.getAttribute('data-tab') === (t === 'groups' ? 'names' : t)); });
    var gt = document.getElementById('fcGroupsToggle');
    if (gt) { gt.classList.toggle('active', t === 'groups'); gt.setAttribute('aria-pressed', t === 'groups' ? 'true' : 'false'); }
    if (t === 'names') renderNames();
    if (t === 'groups') renderGroups();
  }
  window.fcNotesOpenNames = function () { openPanel(); setTab('names'); };

  // ---- Groups tab: named groups of eNames ----
  // Stored like the names: this browser + the server (/root/output/figcraft/notes/<app>.groups.md, JSON [{name, members:[eName names]}]).
  var GROUPS_KEY = 'fc_groups_v1:' + APP, GROUPS_DIRTY_KEY = 'fc_groups_dirty_v1:' + APP;
  var GROUPS_APP = APP + '.groups';
  var groupsPushTimer = null, renamingGroup = -1;
  function parseGroups(t) {
    try {
      var a = JSON.parse(t || '[]');
      if (Array.isArray(a)) return a.filter(function (g) { return g && typeof g.name === 'string'; }).map(function (g) {
        var o = { name: g.name, members: Array.isArray(g.members) ? g.members.filter(function (m) { return typeof m === 'string'; }) : [] };
        if (typeof g.selector === 'string' && g.selector.trim()) o.selector = g.selector.trim();
        if (typeof g.anchor === 'string' && g.anchor.trim()) o.anchor = g.anchor.trim();
        return o;
      });
    } catch (_) { }
    return [];
  }
  function loadGroups() { return parseGroups(get(GROUPS_KEY)); }
  async function pushGroups() {
    groupsPushTimer = null;
    var sent = get(GROUPS_KEY) || '[]';
    try {
      var res = await fetch('/api/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ app: GROUPS_APP, text: sent }), keepalive: sent.length < 60000 });
      var d = await res.json();
      if (!d || !d.ok) throw new Error('save failed');
      if ((get(GROUPS_KEY) || '[]') === sent) set(GROUPS_DIRTY_KEY, '0'); else groupsPushTimer = setTimeout(pushGroups, 300);
    } catch (_) { groupsPushTimer = setTimeout(pushGroups, 5000); }
  }
  function saveGroups(list) {
    set(GROUPS_KEY, JSON.stringify(list, null, 2)); set(GROUPS_DIRTY_KEY, '1');
    if (groupsPushTimer) clearTimeout(groupsPushTimer);
    pushGroups();
  }
  async function syncGroupsFromServer() {
    try {
      var res = await fetch('/api/notes?app=' + encodeURIComponent(GROUPS_APP), { cache: 'no-store' });
      var d = await res.json();
      if (!d || !d.ok) return;
      var local = get(GROUPS_KEY) || '', remote = String(d.text || '');
      if (local === remote) { set(GROUPS_DIRTY_KEY, '0'); return; }
      var neverSaved = !(Number(d.updatedAt) > 0);
      if (get(GROUPS_DIRTY_KEY) === '1' || (neverSaved && parseGroups(local).length)) { set(GROUPS_DIRTY_KEY, '1'); pushGroups(); return; }
      set(GROUPS_KEY, JSON.stringify(parseGroups(remote), null, 2));
      var p = document.getElementById('fcNotesPanel');
      if (p && p.getAttribute('data-tab') === 'groups' && renamingGroup < 0) renderGroups();
    } catch (_) { }
  }
  // The element a group stands for: its anchor member's eName if one is assigned, otherwise its own selector.
  function groupTarget(g, names) {
    if (g.anchor) {
      var en = (names || loadNames()).filter(function (n) { return n.name.toLowerCase() === g.anchor.toLowerCase(); })[0];
      if (en) return { name: en.name, selector: en.selector, anchored: true };
    }
    return g.selector ? { name: g.name, selector: g.selector, anchored: false } : null;
  }
  function isAnchor(g, member) { return Boolean(g.anchor) && g.anchor.toLowerCase() === String(member).toLowerCase(); }
  var assigningGroup = -1;   // index of the group whose element is being chosen from its members
  function stopAssign() { if (assigningGroup >= 0) { assigningGroup = -1; renderGroups(); } }
  // Esc cancels assigning wherever the focus is
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && assigningGroup >= 0) { e.preventDefault(); e.stopPropagation(); stopAssign(); } }, true);
  function renderGroups() {
    hoverHide(); window.__fcGroupsHoverReset();
    var pane = document.getElementById('fcGroupsPane');
    if (!pane) return;
    var groups = loadGroups(), names = loadNames();
    var byName = {}; names.forEach(function (n, i) { byName[n.name.toLowerCase()] = i; });
    var h = '<div class="nm-form"><input data-f="gname" placeholder="New group name" autocomplete="off"/>' +
      '<input class="sel" data-f="selector" placeholder="Its element (selector)" spellcheck="false" autocapitalize="off" autocomplete="off"/>' +
      '<button type="button" class="nm-b up" data-gact="parent" title="Go up to the parent of the element in the selector box" aria-label="Select the parent element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V6"/><path d="m6 11 6-6 6 6"/><path d="M5 21h14" opacity=".55"/></svg></button><button type="button" class="nm-b up" data-gact="child" title="Go down to a child of the element in the selector box (back the way you came up, else its first child)" aria-label="Select a child element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v13"/><path d="m6 13 6 6 6-6"/><path d="M5 3h14" opacity=".55"/></svg></button><button type="button" class="nm-b pick" data-gact="pick" title="Pick the element on the page that this group stands for" aria-label="Pick an element on the page"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/></svg></button><button type="button" class="nm-b ok" data-gact="add">Add group</button><span class="nm-err" style="display:none"></span></div>';
    if (!groups.length) h += '<div class="nm-empty">No groups yet. Name a group and press Add group, then add eNames to it.</div>';
    groups.forEach(function (g, gi) {
      var isOpen = openGroups()[g.name.toLowerCase()] === 1;   // only open when you toggled it open
      h += '<div class="gr-card' + (isOpen || gi === assigningGroup ? ' open' : '') + (gi === assigningGroup ? ' assigning' : '') + '" data-g="' + gi + '">' + (gi === renamingGroup ? '<div class="gr-head editing">' :
        '<div class="gr-head" data-gact="toggle" role="button" tabindex="0" aria-expanded="' + (isOpen ? 'true' : 'false') + '" title="' + (isOpen ? 'Hide' : 'Show') + ' the eNames in this group">');
      if (gi === renamingGroup) {
        h += '<input data-f="grename" value="' + esc(g.name) + '" autocomplete="off"/>' +
          '<input class="sel" data-f="selector" placeholder="Its element (selector)" spellcheck="false" autocapitalize="off" autocomplete="off" value="' + esc((groupTarget(g, names) || {}).selector || '') + '"/>' +
          '<button type="button" class="nm-b up" data-gact="parent" title="Go up to the parent of the element in the selector box" aria-label="Select the parent element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V6"/><path d="m6 11 6-6 6 6"/><path d="M5 21h14" opacity=".55"/></svg></button><button type="button" class="nm-b up" data-gact="child" title="Go down to a child of the element in the selector box (back the way you came up, else its first child)" aria-label="Select a child element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v13"/><path d="m6 13 6 6 6-6"/><path d="M5 3h14" opacity=".55"/></svg></button><button type="button" class="nm-b pick" data-gact="pick" title="Pick the element on the page that this group stands for" aria-label="Pick an element on the page"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/></svg></button><span class="nm-err" style="display:none"></span><button type="button" class="nm-b ok" data-gact="rename-ok">OK</button><button type="button" class="nm-b" data-gact="rename-cancel">Cancel</button><button type="button" class="nm-b del" data-gact="delete">Delete</button>';
      } else {
        h += '<svg class="gr-caret" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg><span class="gr-name">' + esc(g.name) + '</span><span class="gr-n">' + g.members.length + '</span>' +
          (function () {
            var tgt = groupTarget(g, names);
            if (gi === assigningGroup) return '<button type="button" class="gr-target none assigning" data-gact="assign" title="Click again (or Esc) to cancel">choose a member…</button>';
            if (tgt) return '<button type="button" class="gr-target' + (tgt.anchored ? ' anchored' : '') + '" data-gact="copysel" title="' + esc(tgt.selector) + ' · hover to see it, click to copy">' + (tgt.anchored ? '<span class="gr-pin">◆</span>' : '') + esc(tgt.anchored ? tgt.name : tgt.selector) + '</button>';
            return '<button type="button" class="gr-target none" data-gact="assign" title="Assign one of this group\'s eNames as the element it stands for">no element</button>';
          })() +
          '<button type="button" class="nm-b" data-gact="rename">Edit</button>' +
          '<button type="button" class="nm-b del gr-del" data-gact="delete" title="Delete this group" aria-label="Delete this group"><svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg></button>';
      }
      h += '</div><div class="gr-members">';
      if (gi === assigningGroup) h += '<div class="gr-assign-hint">' + (g.members.length ? 'Click the eName this group stands for. Esc cancels.' : 'Add an eName to this group first, then assign it.') + '</div>';
      g.members.forEach(function (m, mi) {
        var idx = byName[m.toLowerCase()], known = idx !== undefined, anc = isAnchor(g, m);
        var tip = gi === assigningGroup ? 'Assign as this group\'s element' : (known ? esc(names[idx].selector) + ' · click to copy' : '');
        h += '<span class="gr-chip' + (known ? '' : ' missing') + (anc ? ' anchor' : '') + '"' + (known ? '' : ' title="No eName with this name any more"') + '>' +
          '<button type="button" class="gr-go" ' + (known ? 'data-go="' + idx + '" data-m="' + mi + '" title="' + tip + '"' : 'disabled') + '>' + (anc ? '<span class="gr-pin">◆</span>' : '') + esc(m) + '</button>' +
          (anc ? '<button type="button" class="gr-x locked" data-gact="locked" title="This eName is the group\'s element, so it cannot be removed. Unlink it in Edit first." aria-label="' + esc(m) + ' is locked as the group element">' +
                 '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg></button>'
               : '<button type="button" class="gr-x" data-gact="remove" data-m="' + mi + '" title="Remove from group" aria-label="Remove ' + esc(m) + ' from group">×</button>') + '</span>';
      });
      // add a member by pointing at it on the page (or typing a selector), like the new-group form
      h += '<div class="nm-form gr-addrow">' +
        '<input class="sel" data-f="selector" placeholder="Add an element (selector)" spellcheck="false" autocapitalize="off" autocomplete="off"/>' +
        '<input data-f="name" placeholder="eName (if new)" autocomplete="off"/>' +
        '<button type="button" class="nm-b up" data-gact="parent" title="Go up to the parent of the element in the selector box" aria-label="Select the parent element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V6"/><path d="m6 11 6-6 6 6"/><path d="M5 21h14" opacity=".55"/></svg></button><button type="button" class="nm-b up" data-gact="child" title="Go down to a child of the element in the selector box (back the way you came up, else its first child)" aria-label="Select a child element"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v13"/><path d="m6 13 6 6 6-6"/><path d="M5 3h14" opacity=".55"/></svg></button><button type="button" class="nm-b pick" data-gact="pick" title="Pick the element on the page that this group stands for" aria-label="Pick an element on the page"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/></svg></button>' +
        '<button type="button" class="nm-b ok" data-gact="addmember-go">Add</button><span class="nm-err" style="display:none"></span></div>';
      h += '</div></div>';
    });
    pane.innerHTML = h;
  }
  var OPEN_GROUPS_KEY = 'fc_groups_open_v1:' + APP;
  function openGroups() { try { var o = JSON.parse(get(OPEN_GROUPS_KEY) || '{}'); return (o && typeof o === 'object') ? o : {}; } catch (_) { return {}; } }
  function toggleGroup(card) {
    var g = loadGroups()[Number(card.getAttribute('data-g'))];
    if (!g) return;
    var o = openGroups(), k = g.name.toLowerCase(), now = o[k] !== 1;
    if (now) o[k] = 1; else delete o[k];
    set(OPEN_GROUPS_KEY, JSON.stringify(o));
    card.classList.toggle('open', now);
    var hd = card.querySelector('.gr-head');
    if (hd) { hd.setAttribute('aria-expanded', now ? 'true' : 'false'); hd.title = (now ? 'Hide' : 'Show') + ' the eNames in this group'; }
    if (!now) hoverHide();
  }
  function groupErr(msg) { var e = document.querySelector('#fcGroupsPane .nm-form .nm-err'); if (e) { e.textContent = msg; e.style.display = msg ? '' : 'none'; } }
  function groupSelectorFrom(box, errFn) {
    var f = box && box.querySelector('[data-f="selector"]');
    var v = f ? (f.value || '').trim() : '';
    if (v && !checkSelector(v).ok) { errFn('That is not a valid selector.'); return null; }
    return v;
  }
  // "Up" button: replace the selector with its element's parent, and show it.
  function fillKnownName(row) {
    var selIn = row.querySelector('[data-f="selector"]'), nameIn = row.querySelector('[data-f="name"]');
    if (!selIn || !nameIn) return;
    var el = null; try { el = document.querySelector(selIn.value); } catch (_) { }
    var hit = el && loadNames().filter(function (n) { try { return document.querySelector(n.selector) === el; } catch (_) { return false; } })[0];
    nameIn.value = hit ? hit.name : '';
    nameIn.placeholder = hit ? 'eName' : 'eName (new element)';
  }
  function selectParent(box) {
    var inp = box && box.querySelector('[data-f="selector"]');
    if (!inp) return;
    var errEl = box.querySelector('.nm-err');
    function say(m) { if (errEl) { errEl.textContent = m; errEl.style.display = m ? '' : 'none'; } }
    var v = (inp.value || '').trim();
    if (!v) return say('Put in a selector (or pick an element) first.');
    var el = null;
    try { el = document.querySelector(v); } catch (_) { return say('That is not a valid selector.'); }
    if (!el) return say('Nothing on the page matches that selector right now.');
    var par = el.parentElement;
    if (!par || par === document.body || par === document.documentElement) return say('That element has no parent inside the page.');
    (inp.__fcUpTrail = inp.__fcUpTrail || []).push(el);   // remember where we came from, for the down button
    inp.value = selectorFor(par);
    if (box.classList.contains('gr-addrow')) fillKnownName(box);
    say('');
    hoverHide();
    flashElement({ name: 'parent', selector: inp.value });
  }
  // "Down" button: the exact opposite of "up". Goes back down the way you came up; otherwise to the first child element.
  function selectChild(box) {
    var inp = box && box.querySelector('[data-f="selector"]');
    if (!inp) return;
    var errEl = box.querySelector('.nm-err');
    function say(m) { if (errEl) { errEl.textContent = m; errEl.style.display = m ? '' : 'none'; } }
    var v = (inp.value || '').trim();
    if (!v) return say('Put in a selector (or pick an element) first.');
    var el = null;
    try { el = document.querySelector(v); } catch (_) { return say('That is not a valid selector.'); }
    if (!el) return say('Nothing on the page matches that selector right now.');
    var trail = inp.__fcUpTrail || [], child = null;
    while (trail.length) {                                    // only trust the trail while it still lines up with this element
      var last = trail.pop();
      if (last && last.isConnected && last.parentElement === el) { child = last; break; }
      trail.length = 0;
    }
    if (!child) child = Array.prototype.filter.call(el.children, function (c) { return !/^(SCRIPT|STYLE|TEMPLATE|LINK|META)$/.test(c.tagName); })[0] || null;
    if (!child) return say('That element has no child elements.');
    inp.value = selectorFor(child);
    if (box.classList.contains('gr-addrow')) fillKnownName(box);
    say('');
    hoverHide();
    flashElement({ name: 'child', selector: inp.value });
  }
  // In-app confirmation modal (instead of the browser's confirm box). Resolves true on OK, false on Cancel / Esc / backdrop.
  function fcConfirm(o) {
    return new Promise(function (resolve) {
      ensureStyles();
      var prev = document.getElementById('fcConfirm'); if (prev) prev.remove();
      var wrap = document.createElement('div');
      wrap.id = 'fcConfirm';
      wrap.setAttribute('data-no-close-drawer', '1');
      wrap.innerHTML = '<div class="fcc-box" role="alertdialog" aria-modal="true" aria-labelledby="fccTitle" aria-describedby="fccMsg">' +
        '<div class="fcc-title" id="fccTitle">' + esc(o.title || 'Are you sure?') + '</div>' +
        '<div class="fcc-msg" id="fccMsg">' + esc(o.message || '') + '</div>' +
        '<div class="fcc-actions"><button type="button" class="fcc-cancel">Cancel</button>' +
        '<button type="button" class="fcc-ok' + (o.danger ? ' danger' : '') + '">' + esc(o.ok || 'OK') + '</button></div></div>';
      document.body.appendChild(wrap);
      var done = false;
      function finish(v) {
        if (done) return; done = true;
        document.removeEventListener('keydown', onKey, true);
        wrap.remove(); resolve(v);
      }
      function onKey(e) {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
        else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); finish(true); }
        else e.stopPropagation();
      }
      document.addEventListener('keydown', onKey, true);
      wrap.addEventListener('pointerdown', function (e) { e.stopPropagation(); if (e.target === wrap) finish(false); });
      wrap.querySelector('.fcc-cancel').onclick = function () { finish(false); };
      wrap.querySelector('.fcc-ok').onclick = function () { finish(true); };
      setTimeout(function () { var b = wrap.querySelector('.fcc-cancel'); if (b) b.focus(); }, 0);   // Cancel has focus, so a stray Space does not delete
    });
  }
  // Add a member to group gi from its add row: an element that already has an eName joins under that eName;
  // a new element needs a name and becomes a new eName as well.
  function addMemberFromRow(row, gi) {
    if (!row) return;
    var selIn = row.querySelector('[data-f="selector"]'), nameIn = row.querySelector('[data-f="name"]'), errEl = row.querySelector('.nm-err');
    function say(m) { errEl.textContent = m; errEl.style.display = m ? '' : 'none'; }
    var sel = (selIn.value || '').trim(), nm = (nameIn.value || '').trim();
    if (!sel) return say('Point at an element (crosshair) or type a selector.');
    var el = null;
    try { el = document.querySelector(sel); } catch (_) { return say('That is not a valid selector.'); }
    var groups = loadGroups(), g = groups[gi], names = loadNames();
    if (!g) return;
    var match = null;                                         // an eName that already points at this element (or uses this exact selector)
    names.forEach(function (n) {
      if (match) return;
      if (n.selector === sel) { match = n; return; }
      if (el) { try { if (document.querySelector(n.selector) === el) match = n; } catch (_) { } }
    });
    if (match && nm && nm.toLowerCase() !== match.name.toLowerCase()) return say('That element is already the eName "' + match.name + '". Clear the name box to add it as that.');
    var memberName;
    if (match) memberName = match.name;
    else {
      if (!el) return say('Nothing on the page matches that selector right now.');
      if (!nm) { say('New element: give it an eName.'); nameIn.focus(); return; }
      if (names.some(function (n) { return n.name.toLowerCase() === nm.toLowerCase(); })) return say('You already use the eName "' + nm + '" for another element.');
      names.push({ name: nm, selector: sel }); saveNames(names);
      memberName = nm;
    }
    if (g.members.some(function (m) { return m.toLowerCase() === memberName.toLowerCase(); })) return say('"' + memberName + '" is already in this group.');
    g.members.push(memberName); saveGroups(groups); renderGroups();
    try { if (typeof showStudioToast === 'function') showStudioToast('Added "' + memberName + '" to ' + g.name, 'success'); } catch (_) { }
    var again = document.querySelector('#fcGroupsPane .gr-card[data-g="' + gi + '"] .gr-addrow [data-f="selector"]'); if (again) again.focus();
  }
  function addGroup(inp) {
    var name = (inp.value || '').trim();
    if (!name) return groupErr('Give the group a name.');
    var groups = loadGroups();
    if (groups.some(function (g) { return g.name.toLowerCase() === name.toLowerCase(); })) return groupErr('You already have a group called "' + name + '".');
    var gsel = groupSelectorFrom(inp.closest('.nm-form'), groupErr);
    if (gsel === null) return;
    groups.push(gsel ? { name: name, selector: gsel, members: [] } : { name: name, members: [] });
    saveGroups(groups); renderGroups();
    var f = document.querySelector('#fcGroupsPane [data-f="gname"]'); if (f) f.focus();
  }
  function onGroupsClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var go = t.closest('[data-go]');
    if (go) {
      var gc = go.closest('.gr-card'), ggi = gc ? Number(gc.getAttribute('data-g')) : -1;
      if (ggi >= 0 && ggi === assigningGroup) {                 // assigning: this member becomes the group's element
        var gs = loadGroups(), gg = gs[ggi], mem = gg && gg.members[Number(go.getAttribute('data-m'))];
        if (gg && mem) {
          gg.anchor = mem; delete gg.selector;
          assigningGroup = -1; saveGroups(gs); renderGroups();
          try { if (typeof showStudioToast === 'function') showStudioToast('"' + mem + '" is now the element for ' + gg.name, 'success'); } catch (_) { }
        }
        return;
      }
      var en = loadNames()[Number(go.getAttribute('data-go'))]; if (en) copySelector(en, go); return;
    }
    var act = t.closest('[data-gact]');
    if (!act || act.tagName === 'SELECT') return;
    if (act.getAttribute('data-gact') === 'assign') {
      var ac = act.closest('.gr-card'), agi = Number(ac.getAttribute('data-g'));
      assigningGroup = assigningGroup === agi ? -1 : agi;
      renderGroups();
      return;
    }
    if (act.getAttribute('data-gact') === 'locked') {
      try { if (typeof showStudioToast === 'function') showStudioToast('This eName is the group\'s element, so it cannot be removed. Unlink it in Edit first.', 'amber'); } catch (_) { }
      return;
    }
    var a = act.getAttribute('data-gact');
    if (a === 'toggle') { var c0 = act.closest('.gr-card'); if (c0) toggleGroup(c0); return; }
    if (a === 'add') { addGroup(document.querySelector('#fcGroupsPane [data-f="gname"]')); return; }
    if (a === 'pick') { startPick(act.closest('.nm-form, .gr-head')); return; }
    if (a === 'parent') { selectParent(act.closest('.nm-form, .gr-head')); return; }
    if (a === 'child') { selectChild(act.closest('.nm-form, .gr-head')); return; }
    var card = act.closest('.gr-card'); if (!card) return;
    var gi = Number(card.getAttribute('data-g')), groups = loadGroups(), g = groups[gi];
    if (!g) return;
    if (a === 'copysel') { var tg0 = groupTarget(g); if (tg0) copySelector(tg0, act); return; }
    if (a === 'addmember-go') { addMemberFromRow(act.closest('.gr-addrow'), gi); return; }
    if (a === 'remove') {
      var mi0 = Number(act.getAttribute('data-m'));
      if (isAnchor(g, g.members[mi0])) return;                  // the group's element cannot be removed
      g.members.splice(mi0, 1); saveGroups(groups); renderGroups();
    }
    else if (a === 'show') { showGroup(g); }
    else if (a === 'rename') { renamingGroup = gi; renderGroups(); var r = document.querySelector('#fcGroupsPane [data-f="grename"]'); if (r) { r.focus(); r.select(); } }
    else if (a === 'rename-cancel') { renamingGroup = -1; renderGroups(); }
    else if (a === 'rename-ok') {
      var nn = (card.querySelector('[data-f="grename"]').value || '').trim();
      if (!nn) return;
      if (groups.some(function (x, i) { return i !== gi && x.name.toLowerCase() === nn.toLowerCase(); })) { window.alert('You already have a group called "' + nn + '".'); return; }
      var og = openGroups(); if (og[g.name.toLowerCase()] === 1) { delete og[g.name.toLowerCase()]; og[nn.toLowerCase()] = 1; set(OPEN_GROUPS_KEY, JSON.stringify(og)); }
      var head = card.querySelector('.gr-head');
      var esel = groupSelectorFrom(head, function (m) { var e = head.querySelector('.nm-err'); if (e) { e.textContent = m; e.style.display = ''; } });
      if (esel === null) return;
      var cur = groupTarget(g);
      if (cur && cur.anchored && esel === cur.selector) { /* unchanged: keep the assigned member */ }
      else { delete g.anchor; if (esel) g.selector = esel; else delete g.selector; }
      g.name = nn; renamingGroup = -1; saveGroups(groups); renderGroups();
    }
    else if (a === 'delete') {
      var gname = g.name;
      fcConfirm({
        title: 'Delete group?',
        message: 'The group "' + gname + '" will be deleted. Its eNames stay in the eName tab.',
        ok: 'Delete', danger: true
      }).then(function (yes) {
        if (!yes) return;
        var gs = loadGroups(), at = -1;
        gs.forEach(function (x, i) { if (at < 0 && x.name === gname) at = i; });   // find it again: the list may have changed meanwhile
        if (at < 0) return;
        gs.splice(at, 1); renamingGroup = -1; assigningGroup = -1;
        var og = openGroups(); delete og[gname.toLowerCase()]; set(OPEN_GROUPS_KEY, JSON.stringify(og));
        saveGroups(gs); renderGroups();
        try { if (typeof showStudioToast === 'function') showStudioToast('Deleted group "' + gname + '"', 'success'); } catch (_) { }
      });
    }
  }
  function onGroupsChange(e) {
    var sel = e.target;
    if (!sel.matches || !sel.matches('select[data-gact="addmember"]') || !sel.value) return;
    var gi = Number(sel.closest('.gr-card').getAttribute('data-g')), groups = loadGroups();
    if (!groups[gi]) return;
    groups[gi].members.push(sel.value);
    saveGroups(groups); renderGroups();
  }
  // ---- member chips: hover shows the element, click copies its selector ----
  var hoverBox = null;
  function hoverShow(en) {
    hoverHide();
    var el = null; try { el = document.querySelector(en.selector); } catch (_) { }
    var r = el && el.getBoundingClientRect();
    if (!r || (!r.width && !r.height)) return;
    hoverBox = document.createElement('div');
    hoverBox.className = 'fc-name-flash fc-hover-hl';
    hoverBox.style.left = (r.left - 3) + 'px'; hoverBox.style.top = (r.top - 3) + 'px'; hoverBox.style.width = (r.width + 2) + 'px'; hoverBox.style.height = (r.height + 2) + 'px';
    var lab = document.createElement('span'); lab.textContent = en.name; if (r.top < 26) { lab.style.top = 'auto'; lab.style.bottom = '-22px'; }
    hoverBox.appendChild(lab);
    document.body.appendChild(hoverBox);
  }
  function hoverHide() { if (hoverBox) { hoverBox.remove(); hoverBox = null; } }
  window.__fcGroupsHoverReset = function () { };   // replaced by the panel once it is open
  async function copySelector(en, btn) {
    var ok = false;
    try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(en.selector); ok = true; } } catch (_) { }
    if (!ok) {   // older / non-secure contexts
      try {
        var ta = document.createElement('textarea'); ta.value = en.selector; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select(); ok = document.execCommand('copy'); ta.remove();
      } catch (_) { }
    }
    try { if (typeof showStudioToast === 'function') showStudioToast(ok ? 'Copied ' + en.selector : 'Could not copy ' + en.selector, ok ? 'success' : 'amber'); } catch (_) { }
    if (btn && ok) { btn.classList.add('copied'); setTimeout(function () { btn.classList.remove('copied'); }, 900); }
  }
  function memberFromEvent(e) {
    var t = e.target && e.target.closest ? e.target : null;
    var go = t && t.closest('#fcGroupsPane .gr-go[data-go]');
    if (go) return { btn: go, en: loadNames()[Number(go.getAttribute('data-go'))] };
    var tg = t && t.closest('#fcGroupsPane .gr-target[data-gact="copysel"]');     // the group's own element
    if (tg) { var g = loadGroups()[Number(tg.closest('.gr-card').getAttribute('data-g'))]; return { btn: tg, en: g ? groupTarget(g) : null }; }
    return null;
  }

  // Highlight every element in a group at once.
  function showGroup(g) {
    var names = loadNames(), shown = 0;
    Array.prototype.forEach.call(document.querySelectorAll('.fc-name-flash'), function (x) { x.remove(); });
    g.members.forEach(function (m) {
      var en = names.filter(function (n) { return n.name.toLowerCase() === m.toLowerCase(); })[0];
      if (!en) return;
      var el = null; try { el = document.querySelector(en.selector); } catch (_) { }
      var r = el && el.getBoundingClientRect();
      if (!r || (!r.width && !r.height)) return;
      var f = document.createElement('div');
      f.className = 'fc-name-flash multi';
      f.style.left = (r.left - 3) + 'px'; f.style.top = (r.top - 3) + 'px'; f.style.width = (r.width + 2) + 'px'; f.style.height = (r.height + 2) + 'px';
      var lab = document.createElement('span'); lab.textContent = en.name; if (r.top < 26) { lab.style.top = 'auto'; lab.style.bottom = '-22px'; }
      f.appendChild(lab); document.body.appendChild(f); shown++;
      setTimeout(function () { f.style.opacity = '0'; }, 1800);
      setTimeout(function () { f.remove(); }, 2200);
    });
    if (!shown) { try { if (typeof showStudioToast === 'function') showStudioToast('None of the eNames in "' + g.name + '" are on screen right now', 'amber'); } catch (_) { } }
  }
  function syncUndo() {
    var u = document.getElementById('fcNotesUndo');
    if (u) u.style.display = get(BACKUP_KEY) ? '' : 'none';
  }
  function restoreBackup() {
    var bk = get(BACKUP_KEY), ta = document.getElementById('fcNotesText');
    if (!bk || !ta) return;
    set(BACKUP_KEY, ta.value);          // swap, so pressing it again goes back
    ta.value = bk;
    set(TEXT_KEY, bk); set(DIRTY_KEY, '1');
    setStatus('Saving…'); schedulePush(100);
    syncUndo();
  }

  function ensureStyles() {
    if (document.getElementById('fcNotesCss')) return;
    var st = document.createElement('style');
    st.id = 'fcNotesCss';
    st.textContent =
      'body > header #fcNotesBtn.on{border-color:#fbbf24 !important;background:rgba(245,158,11,.16) !important;color:#fde68a !important;}' +
      '#fcNotesBtn svg{width:16px;height:16px;}' +
      '#fcNotesBtn.fc-notes-in-play{width:32px;min-width:32px;height:30px;padding:0;justify-content:center;display:inline-flex;align-items:center;}' +
      '#fcNotesBtn.fc-notes-in-play.on{border-color:#fbbf24 !important;background:rgba(245,158,11,.16) !important;color:#fde68a !important;}' +
      '#fcNotesPanel{position:fixed;z-index:9002;display:flex;flex-direction:column;min-width:' + MIN_W + 'px;min-height:' + MIN_H + 'px;' +
      'background:#0b0e14;color:#e2e8f0;border:1px solid rgba(255,255,255,.12);border-radius:12px;box-shadow:0 18px 48px rgba(0,0,0,.6);overflow:hidden;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;}' +
      '#fcNotesHead{display:flex;align-items:center;gap:8px;padding:9px 10px 9px 14px;background:#12141d;border-bottom:1px solid rgba(255,255,255,.08);cursor:move;user-select:none;touch-action:none;flex-shrink:0;}' +
      '#fcNotesTitle{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#fde68a;}' +
      '#fcNotesStatus{flex:1 1 auto;min-width:0;font-size:11px;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcNotesClose{flex-shrink:0;width:26px;height:26px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font-size:15px;line-height:1;cursor:pointer;}' +
      '#fcNotesClose:hover{background:rgba(255,255,255,.1);}' +
      '#fcNotesUndo{flex-shrink:0;height:26px;padding:0 9px;border-radius:7px;border:1px solid rgba(251,191,36,.45);background:rgba(245,158,11,.12);color:#fde68a;font-size:11px;font-weight:600;cursor:pointer;}' +
      '#fcNotesText{flex:1 1 auto;min-height:0;width:100%;box-sizing:border-box;resize:none;border:0;outline:0;padding:12px 14px 18px;background:#0b0e14;color:#e2e8f0;font:13px/1.55 Inter,-apple-system,BlinkMacSystemFont,sans-serif;}' +
      '#fcNotesText::placeholder{color:#475569;}' +
      '#fcNotesTabs{display:flex;flex-shrink:0;background:#12141d;border-bottom:1px solid rgba(255,255,255,.08);}' +
      '#fcNotesTabs button{flex:0 0 auto;padding:8px 14px;border:0;border-bottom:2px solid transparent;background:transparent;color:#94a3b8;font:600 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcNotesTabs button.on{color:#fde68a;border-bottom-color:#fbbf24;}' +
      /* the groups icon sits right of the eName tab, only while eName is the active tab */
      '#fcNotesTabs #fcGroupsToggle{display:none;align-items:center;justify-content:center;align-self:center;width:24px;height:24px;margin:0 8px 0 auto;padding:0;border:1px solid rgba(148,163,184,.3);border-radius:6px;background:rgba(255,255,255,.04);color:#94a3b8;cursor:pointer;}' +
      '#fcNotesTabs #fcGroupsToggle:hover{background:rgba(255,255,255,.1);color:#cbd5e1;}' +
      '#fcNotesTabs #fcGroupsToggle.active{border-color:#fbbf24;background:rgba(245,158,11,.22);color:#fde68a;}' +
      '#fcNotesPanel[data-tab="names"] #fcNotesTabs #fcGroupsToggle,#fcNotesPanel[data-tab="groups"] #fcNotesTabs #fcGroupsToggle{display:inline-flex;}' +
      '#fcNotesPanel:not([data-tab="groups"]) #fcGroupsPane{display:none;}#fcNotesPanel[data-tab="groups"] #fcNotesText,#fcNotesPanel[data-tab="groups"] #fcNamesPane{display:none;}' +
      '#fcGroupsPane{flex:1 1 auto;min-height:0;overflow-y:auto;padding:7px 9px 15px;display:flex;flex-direction:column;gap:5px;}' +
      '#fcGroupsPane > *{zoom:.729;flex-shrink:0;}' +
      '#fcGroupsPane .nm-form{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:8px;border:1px solid rgba(255,255,255,.08);border-radius:9px;background:#12141d;}' +
      '#fcGroupsPane input{flex:1 1 80px;min-width:0;height:28px;box-sizing:border-box;padding:0 8px;border-radius:7px;border:1px solid rgba(255,255,255,.12);background:#0b0e14;color:#e2e8f0;font:12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;outline:0;}' +
      '#fcGroupsPane input:focus{border-color:#fbbf24;}' +
      '#fcGroupsPane .nm-b{flex-shrink:0;height:28px;padding:0 10px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font:600 11.5px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcGroupsPane .nm-b:hover{background:rgba(255,255,255,.1);}' +
      '#fcGroupsPane .nm-b.ok{border-color:#fbbf24;background:rgba(245,158,11,.16);color:#fde68a;}' +
      '#fcGroupsPane .nm-b.del{border-color:rgba(248,113,113,.45);color:#fca5a5;}' +
      '#fcGroupsPane .nm-err{flex:1 1 100%;font-size:11px;color:#fca5a5;}' +
      '#fcGroupsPane .nm-empty{padding:16px 10px;border:1px dashed rgba(148,163,184,.22);border-radius:9px;color:#94a3b8;font-size:12px;line-height:1.5;text-align:center;}' +
      '#fcGroupsPane .gr-card{display:flex;flex-direction:column;gap:8px;padding:9px 10px;border:1px solid rgba(255,255,255,.08);border-radius:9px;background:#12141d;}' +
      '#fcGroupsPane .gr-head{display:flex;align-items:center;gap:8px;min-width:0;cursor:pointer;user-select:none;border-radius:6px;outline:0;}' +
      '#fcGroupsPane .gr-head:focus-visible{box-shadow:0 0 0 2px rgba(251,191,36,.6);}' +
      '#fcGroupsPane .gr-caret{flex-shrink:0;color:#94a3b8;transition:transform .15s ease;}' +
      '#fcGroupsPane .gr-card.open .gr-caret{transform:rotate(90deg);color:#fde68a;}' +
      '#fcGroupsPane .gr-card:not(.open) .gr-members{display:none;}' +
      '#fcGroupsPane .gr-card:not(.open){gap:0;}' +
      '#fcGroupsPane .gr-card:not(.open):hover{border-color:rgba(251,191,36,.3);}' +
      '#fcGroupsPane .gr-name{flex:0 1 auto;min-width:0;font:700 13px Inter,-apple-system,BlinkMacSystemFont,sans-serif;color:#fde68a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcGroupsPane input.sel{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:11.5px;}' +
      '#fcGroupsPane .gr-del{display:inline-flex;align-items:center;justify-content:center;padding:0 8px;}' +
      '#fcGroupsPane .gr-del:hover{background:rgba(248,113,113,.16);}' +
      '#fcConfirm{position:fixed;inset:0;z-index:2147483100;display:flex;align-items:center;justify-content:center;background:rgba(2,6,12,.62);font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;}' +
      '#fcConfirm .fcc-box{width:min(360px,calc(100vw - 32px));padding:18px 18px 14px;border-radius:12px;border:1px solid rgba(255,255,255,.12);background:#12141d;box-shadow:0 24px 60px rgba(0,0,0,.65);color:#e2e8f0;}' +
      '#fcConfirm .fcc-title{font-size:14px;font-weight:700;margin-bottom:6px;}' +
      '#fcConfirm .fcc-msg{font-size:12.5px;line-height:1.5;color:#94a3b8;margin-bottom:16px;}' +
      '#fcConfirm .fcc-actions{display:flex;justify-content:flex-end;gap:8px;}' +
      '#fcConfirm button{height:30px;padding:0 14px;border-radius:8px;font:600 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcConfirm .fcc-cancel{border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;}' +
      '#fcConfirm .fcc-cancel:hover{background:rgba(255,255,255,.1);}' +
      '#fcConfirm .fcc-ok{border:1px solid #fbbf24;background:rgba(245,158,11,.2);color:#fde68a;}' +
      '#fcConfirm .fcc-ok.danger{border-color:rgba(248,113,113,.7);background:rgba(239,68,68,.22);color:#fecaca;}' +
      '#fcConfirm .fcc-ok.danger:hover{background:rgba(239,68,68,.34);}' +
      '#fcConfirm button:focus-visible{outline:2px solid #fbbf24;outline-offset:2px;}' +
      '#fcGroupsPane .gr-addrow{padding:6px;gap:5px;margin-top:2px;border-style:dashed;}' +
      '#fcGroupsPane .gr-addrow input[data-f="name"]{flex:0 1 90px;}' +
      '#fcGroupsPane .gr-card.assigning .gr-addrow{display:none;}' +
      '#fcGroupsPane .nm-b.up{display:inline-flex;align-items:center;justify-content:center;padding:0 8px;border-color:rgba(167,139,250,.5);color:#c4b5fd;}' +
      '#fcGroupsPane .nm-b.up:hover{background:rgba(167,139,250,.18);}' +
      '#fcGroupsPane .nm-b.pick{display:inline-flex;align-items:center;justify-content:center;padding:0 8px;border-color:rgba(56,189,248,.5);color:#7dd3fc;}' +
      '#fcGroupsPane .nm-b.pick.on{background:rgba(56,189,248,.25);border-color:#38bdf8;color:#e0f2fe;}' +
      '#fcGroupsPane .gr-head.editing{flex-wrap:wrap;cursor:default;}' +
      '#fcGroupsPane .gr-target{flex:0 1 auto;min-width:0;max-width:45%;height:24px;padding:0 8px;border-radius:6px;border:1px solid rgba(56,189,248,.4);background:rgba(56,189,248,.08);color:#7dd3fc;font:11px "JetBrains Mono",ui-monospace,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer;}' +
      '#fcGroupsPane .gr-target:hover{background:rgba(56,189,248,.2);}' +
      '#fcGroupsPane .gr-target.copied{background:rgba(52,211,153,.25);border-color:rgba(52,211,153,.6);color:#a7f3d0;}' +
      '#fcGroupsPane .gr-target.none{display:inline-flex;align-items:center;border-style:dashed;border-color:rgba(148,163,184,.35);background:transparent;color:#64748b;cursor:pointer;}' +
      '#fcGroupsPane .gr-target.none:hover{border-color:rgba(251,191,36,.6);color:#fde68a;}' +
      '#fcGroupsPane .gr-target.assigning{border-style:solid;border-color:#fbbf24;background:rgba(245,158,11,.18);color:#fde68a;animation:fcAssignPulse 1.1s ease-in-out infinite;}' +
      '#fcGroupsPane .gr-target.lit{box-shadow:0 0 0 2px rgba(251,191,36,.55);background:rgba(245,158,11,.26);color:#fff7d6;}' +
      '#fcGroupsPane .gr-card:has(.gr-target[data-gact="copysel"]):hover{border-color:rgba(251,191,36,.45);}' +
      '#fcGroupsPane .gr-target.anchored{border-color:rgba(251,191,36,.55);background:rgba(245,158,11,.12);color:#fde68a;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-weight:600;}' +
      '#fcGroupsPane .gr-pin{margin-right:5px;font-size:9px;color:#fbbf24;}' +
      '#fcGroupsPane .gr-card.assigning{border-color:rgba(251,191,36,.55);box-shadow:0 0 0 1px rgba(251,191,36,.25) inset;}' +
      '#fcGroupsPane .gr-card.assigning .gr-chip:not(.missing){border-color:#fbbf24;animation:fcAssignPulse 1.1s ease-in-out infinite;cursor:pointer;}' +
      '#fcGroupsPane .gr-card.assigning .gr-chip:not(.missing):hover{background:rgba(245,158,11,.25);}' +
      '#fcGroupsPane .gr-card.assigning .gr-x{display:none;}' +
      '#fcGroupsPane .gr-assign-hint{flex:1 1 100%;font-size:11.5px;color:#fde68a;}' +
      '#fcGroupsPane .gr-chip.anchor{border-color:rgba(251,191,36,.6);background:rgba(245,158,11,.12);}' +
      '#fcGroupsPane .gr-chip.anchor .gr-go{color:#fde68a;}' +
      '#fcGroupsPane .gr-x.locked{display:inline-flex;align-items:center;color:#fbbf24;cursor:not-allowed;border-left-color:rgba(251,191,36,.35);}' +
      '#fcGroupsPane .gr-x.locked:hover{background:transparent;color:#fbbf24;}' +
      '@keyframes fcAssignPulse{0%,100%{box-shadow:0 0 0 0 rgba(251,191,36,0);}50%{box-shadow:0 0 0 3px rgba(251,191,36,.35);}}' +
      '#fcGroupsPane .gr-n{flex:1 1 auto;font:600 11px "JetBrains Mono",ui-monospace,monospace;color:#64748b;}' +
      '#fcGroupsPane .gr-members{display:flex;flex-direction:column;gap:5px;align-items:stretch;}' +   /* members stacked one per row */
      '#fcGroupsPane .gr-chip{display:flex;width:100%;box-sizing:border-box;align-items:stretch;height:28px;border-radius:8px;border:1px solid rgba(129,140,248,.5);background:rgba(129,140,248,.14);overflow:hidden;}' +
      '#fcGroupsPane .gr-chip.missing{border-color:rgba(248,113,113,.45);background:rgba(248,113,113,.08);}' +
      '#fcGroupsPane .gr-go{flex:1 1 auto;min-width:0;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;border:0;background:transparent;color:#c7d2fe;font:600 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;padding:0 10px;cursor:pointer;}' +
      '#fcGroupsPane .gr-members .gr-add{align-self:flex-start;}' +
      '#fcGroupsPane .gr-members .gr-chip{width:auto;max-width:100%;align-self:flex-start;}#fcGroupsPane .gr-members .gr-chip .gr-go{flex:0 1 auto;}' +   /* every member: only as wide as its text + its button */
      '#fcGroupsPane .gr-chip.missing .gr-go{color:#fca5a5;text-decoration:line-through;cursor:default;}' +
      '#fcGroupsPane .gr-go:hover:not([disabled]){background:rgba(129,140,248,.22);}' +
      '#fcGroupsPane .gr-go.copied{background:rgba(52,211,153,.25);color:#a7f3d0;}' +
      '.fc-name-flash.fc-hover-hl{box-shadow:none;}' +
      '#fcGroupsPane .gr-x{border:0;border-left:1px solid rgba(129,140,248,.3);background:transparent;color:#94a3b8;font-size:14px;line-height:1;padding:0 8px;cursor:pointer;}' +
      '#fcGroupsPane .gr-x:hover{color:#fca5a5;background:rgba(248,113,113,.12);}' +
      '#fcGroupsPane .gr-add{height:28px;border-radius:8px;border:1px dashed rgba(148,163,184,.4);background:#0b0e14;color:#cbd5e1;font:600 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;padding:0 8px;cursor:pointer;}' +
      '#fcGroupsPane .gr-hint{font-size:11.5px;color:#64748b;}' +
      '#fcNotesPanel[data-tab="names"] #fcNotesText,#fcNotesPanel[data-tab="notes"] #fcNamesPane{display:none;}' +
      '#fcNamesPane{flex:1 1 auto;min-height:0;overflow-y:auto;padding:7px 9px 15px;display:flex;flex-direction:column;gap:5px;}' +
      '#fcNamesPane > *{zoom:.729;flex-shrink:0;}' +   /* everything in the eName tab at 72.9% (three 10% steps) */
      '#fcNamesPane .nm-form{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:8px;border:1px solid rgba(255,255,255,.08);border-radius:9px;background:#12141d;}' +
      '#fcNamesPane input{flex:1 1 80px;min-width:0;height:28px;box-sizing:border-box;padding:0 8px;border-radius:7px;border:1px solid rgba(255,255,255,.12);background:#0b0e14;color:#e2e8f0;font:12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;outline:0;}' +
      '#fcNamesPane input.sel{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:11.5px;}' +
      '#fcNamesPane input:focus{border-color:#fbbf24;}' +
      '#fcNamesPane .nm-b{flex-shrink:0;height:28px;padding:0 10px;border-radius:7px;border:1px solid rgba(148,163,184,.3);background:rgba(255,255,255,.04);color:#cbd5e1;font:600 11.5px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;}' +
      '#fcNamesPane .nm-b:hover{background:rgba(255,255,255,.1);}' +
      '#fcNamesPane .nm-b.pick{display:inline-flex;align-items:center;justify-content:center;padding:0 8px;border-color:rgba(56,189,248,.5);color:#7dd3fc;}' +
      '#fcNamesPane .nm-b.pick.on{background:rgba(56,189,248,.25);border-color:#38bdf8;color:#e0f2fe;}' +
      'html.fc-picking,html.fc-picking *{cursor:crosshair !important;}' +
      '#fcPickBox{position:fixed;z-index:2147483001;pointer-events:none;border:2px solid #38bdf8;border-radius:4px;background:rgba(56,189,248,.16);display:none;}' +
      '#fcPickTag{position:fixed;z-index:2147483002;pointer-events:none;max-width:70vw;padding:3px 8px;border-radius:5px;background:#0ea5e9;color:#04121c;font:600 11px "JetBrains Mono",ui-monospace,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:none;}' +
      '#fcNamesPane .nm-b.ok{border-color:#fbbf24;background:rgba(245,158,11,.16);color:#fde68a;}' +
      '#fcNamesPane .nm-b.del{border-color:rgba(248,113,113,.45);color:#fca5a5;}' +
      '#fcNamesPane .nm-err{flex:1 1 100%;font-size:11px;color:#fca5a5;}' +
      '#fcNamesPane .nm-row{display:flex;align-items:center;gap:8px;min-width:0;}' +
      '#fcNamesPane .nm-go{flex:0 1 auto;max-width:55%;height:30px;padding:0 12px;border-radius:8px;border:1px solid rgba(129,140,248,.5);background:rgba(129,140,248,.14);color:#c7d2fe;font:600 12px Inter,-apple-system,BlinkMacSystemFont,sans-serif;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcNamesPane .nm-go:hover{background:rgba(129,140,248,.26);}' +
      '#fcNamesPane .nm-sel{flex:1 1 auto;min-width:0;font:11px "JetBrains Mono",ui-monospace,monospace;color:#64748b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '#fcNamesPane .nm-empty{padding:16px 10px;border:1px dashed rgba(148,163,184,.22);border-radius:9px;color:#94a3b8;font-size:12px;line-height:1.5;text-align:center;}' +
      '.fc-name-flash{position:fixed;z-index:2147483000;pointer-events:none;border:2px solid #fbbf24;border-radius:6px;background:rgba(251,191,36,.14);box-shadow:0 0 0 4000px rgba(0,0,0,.28);transition:opacity .35s ease;}' +
      '.fc-name-flash span{position:absolute;left:-2px;top:-22px;padding:2px 7px;border-radius:5px;background:#fbbf24;color:#1c1917;font:700 11px Inter,-apple-system,BlinkMacSystemFont,sans-serif;white-space:nowrap;}' +
      '#fcNotesGrip{position:absolute;right:0;bottom:0;width:18px;height:18px;cursor:nwse-resize;touch-action:none;' +
      'background:linear-gradient(135deg,transparent 50%,rgba(148,163,184,.45) 50%,rgba(148,163,184,.45) 58%,transparent 58%,transparent 70%,rgba(148,163,184,.45) 70%,rgba(148,163,184,.45) 78%,transparent 78%);}';
    document.head.appendChild(st);
  }

  function defaultRect() {
    var w = 360, h = 420;
    return { x: Math.max(8, window.innerWidth - w - 24), y: 72, w: w, h: h };
  }
  function loadRect() { try { var r = JSON.parse(get(RECT_KEY) || 'null'); if (r && isFinite(r.x) && isFinite(r.y) && isFinite(r.w) && isFinite(r.h)) return r; } catch (_) { } return null; }
  function clampRect(r) {
    var vw = window.innerWidth, vh = window.innerHeight;
    r.w = Math.max(MIN_W, Math.min(r.w, vw - 16));
    r.h = Math.max(MIN_H, Math.min(r.h, vh - 16));
    r.x = Math.max(8 - r.w + 80, Math.min(r.x, vw - 80));   // always leave part of the title bar reachable
    r.y = Math.max(8, Math.min(r.y, vh - 40));
    return r;
  }
  function applyRect(p, r) { p.style.left = r.x + 'px'; p.style.top = r.y + 'px'; p.style.width = r.w + 'px'; p.style.height = r.h + 'px'; }

  function syncBtn() {
    var b = document.getElementById('fcNotesBtn');
    if (b) b.classList.toggle('on', Boolean(document.getElementById('fcNotesPanel')));
  }

  function openPanel() {
    if (document.getElementById('fcNotesPanel')) return;
    ensureStyles();
    var p = document.createElement('div');
    p.id = 'fcNotesPanel';
    p.setAttribute('data-no-close-drawer', '1');
    p.innerHTML =
      '<div id="fcNotesHead"><span id="fcNotesTitle">Notes</span><span id="fcNotesStatus"></span><button type="button" id="fcNotesUndo" title="This browser\'s notes were replaced by the copy saved on the server. Press to swap back." style="display:none">Previous version</button><button type="button" id="fcNotesClose" title="Close notes" aria-label="Close notes">×</button></div>' +
      '<div id="fcNotesTabs"><button type="button" data-tab="notes">Notes</button><button type="button" data-tab="names">eName</button>' +
        '<button type="button" id="fcGroupsToggle" title="Groups of eNames" aria-label="Groups of eNames" aria-pressed="false"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/></svg></button>' +
        '</div>' +
      '<textarea id="fcNotesText" spellcheck="true" placeholder="Write notes here. They are saved as you type."></textarea>' +
      '<div id="fcNamesPane"></div>' +
      '<div id="fcGroupsPane"></div>' +
      '<div id="fcNotesGrip" title="Drag to resize"></div>';
    document.body.appendChild(p);
    var r = clampRect(loadRect() || defaultRect());
    applyRect(p, r);

    var ta = document.getElementById('fcNotesText');
    var status = document.getElementById('fcNotesStatus');
    ta.value = get(TEXT_KEY) || '';
    // Write on every keystroke (no delay), so a refresh, a closed tab or a killed app can never lose the last words.
    function save() {
      if ((get(TEXT_KEY) || '') === ta.value && get(DIRTY_KEY) !== '1') return;
      var ok = set(TEXT_KEY, ta.value);
      set(DIRTY_KEY, '1');
      status.textContent = ok ? 'Saving…' : 'Saving to server…';
      schedulePush(400);
    }
    ta.addEventListener('input', save);
    ta.addEventListener('change', save);
    ta.addEventListener('blur', save);
    // typing in the notes must not trigger the studio's keyboard shortcuts
    ['keydown', 'keyup', 'keypress'].forEach(function (t) { ta.addEventListener(t, function (e) { e.stopPropagation(); }); });
    p.__flush = save;

    document.getElementById('fcNotesClose').onclick = closePanel;
    document.getElementById('fcNotesUndo').onclick = restoreBackup;
    syncUndo();

    var pane = document.getElementById('fcNamesPane');
    pane.addEventListener('click', onNamesClick);
    pane.addEventListener('keydown', function (e) {
      e.stopPropagation();
      var form = e.target.closest && e.target.closest('.nm-form');
      if (!form) return;
      if (e.key === 'Enter') { e.preventDefault(); submitForm(form); }
      else if (e.key === 'Escape' && form.getAttribute('data-form') === 'edit') { editing = -1; renderNames(); }
    });
    ['keyup', 'keypress'].forEach(function (t) { pane.addEventListener(t, function (e) { e.stopPropagation(); }); });
    document.getElementById('fcNotesTabs').addEventListener('click', function (e) {
      if (e.target.closest('#fcGroupsToggle')) { setTab(p.getAttribute('data-tab') === 'groups' ? 'names' : 'groups'); return; }
      var b = e.target.closest('button[data-tab]'); if (b) setTab(b.getAttribute('data-tab'));
    });
    var gp = document.getElementById('fcGroupsPane');
    gp.addEventListener('click', onGroupsClick);
    gp.addEventListener('change', onGroupsChange);
    // Hover: a member chip shows that member; anywhere else on a group card shows the group's own (anchored) element.
    var hoverKey = '';
    window.__fcGroupsHoverReset = function () { hoverKey = ''; };
    function litChip(card) {
      Array.prototype.forEach.call(document.querySelectorAll('#fcGroupsPane .gr-target.lit'), function (x) { if (!card || !card.contains(x)) x.classList.remove('lit'); });
      var c = card && card.querySelector('.gr-head .gr-target[data-gact="copysel"]'); if (c) c.classList.add('lit');
    }
    function hoverAt(el) {
      var m = memberFromEvent({ target: el });
      var card = el && el.closest ? el.closest('#fcGroupsPane .gr-card') : null;
      var en = null, key = '';
      if (m && m.en) { en = m.en; key = 'm:' + en.selector; }
      else if (card && assigningGroup < 0) {
        var g = loadGroups()[Number(card.getAttribute('data-g'))], tgt = g && groupTarget(g);
        if (tgt) { en = tgt; key = 'g:' + card.getAttribute('data-g') + ':' + tgt.selector; }
      }
      litChip(card && key.charAt(0) === 'g' ? card : null);
      if (key === hoverKey) return;
      hoverKey = key;
      if (en) hoverShow(en); else hoverHide();
    }
    gp.addEventListener('mouseover', function (e) { hoverAt(e.target); });
    gp.addEventListener('mouseleave', function () { hoverKey = ''; litChip(null); hoverHide(); });
    gp.addEventListener('focusin', function (e) { var m = memberFromEvent(e); if (m && m.en) hoverShow(m.en); });
    gp.addEventListener('focusout', hoverHide);
    gp.addEventListener('keydown', function (e) {
      e.stopPropagation();
      if (e.key === 'Escape' && assigningGroup >= 0) { e.preventDefault(); stopAssign(); return; }
      if (e.key === 'Enter' && e.target.closest && e.target.closest('.gr-addrow')) { e.preventDefault(); var ar = e.target.closest('.gr-addrow'); addMemberFromRow(ar, Number(ar.closest('.gr-card').getAttribute('data-g'))); }
      else if (e.key === 'Enter' && e.target.matches && e.target.matches('#fcGroupsPane > .nm-form [data-f="gname"], #fcGroupsPane > .nm-form [data-f="selector"]')) { e.preventDefault(); addGroup(e.target.closest('.nm-form').querySelector('[data-f="gname"]')); }
      else if (e.key === 'Enter' && e.target.closest && e.target.closest('.gr-head.editing')) { e.preventDefault(); var okb = e.target.closest('.gr-head').querySelector('[data-gact="rename-ok"]'); if (okb) okb.click(); }
      else if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('.gr-head[data-gact="toggle"]')) { e.preventDefault(); toggleGroup(e.target.closest('.gr-card')); }
    });
    ['keyup', 'keypress'].forEach(function (t) { gp.addEventListener(t, function (e) { e.stopPropagation(); }); });
    editing = -1;
    setTab(get(TAB_KEY) || 'notes');

    var head = document.getElementById('fcNotesHead');
    head.addEventListener('pointerdown', function (e) {
      if (e.target.id === 'fcNotesClose' || e.target.id === 'fcNotesUndo') return;
      var sx = e.clientX, sy = e.clientY, ox = r.x, oy = r.y;
      head.setPointerCapture(e.pointerId);
      function move(ev) { r.x = ox + ev.clientX - sx; r.y = oy + ev.clientY - sy; clampRect(r); applyRect(p, r); }
      function up() { head.removeEventListener('pointermove', move); head.removeEventListener('pointerup', up); set(RECT_KEY, JSON.stringify(r)); }
      head.addEventListener('pointermove', move);
      head.addEventListener('pointerup', up);
    });
    var grip = document.getElementById('fcNotesGrip');
    grip.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      var sx = e.clientX, sy = e.clientY, ow = r.w, oh = r.h;
      grip.setPointerCapture(e.pointerId);
      function size(ev) { r.w = ow + ev.clientX - sx; r.h = oh + ev.clientY - sy; clampRect(r); applyRect(p, r); }
      function up() { grip.removeEventListener('pointermove', size); grip.removeEventListener('pointerup', up); set(RECT_KEY, JSON.stringify(r)); }
      grip.addEventListener('pointermove', size);
      grip.addEventListener('pointerup', up);
    });

    set(OPEN_KEY, '1');
    syncBtn();
    setTimeout(function () { try { if (p.getAttribute('data-tab') === 'notes') ta.focus(); } catch (_) { } }, 0);
  }

  function closePanel() {
    var p = document.getElementById('fcNotesPanel');
    if (!p) return;
    stopPick();
    if (p.__flush) p.__flush();
    p.remove();
    set(OPEN_KEY, '0');
    syncBtn();
  }

  window.fcNotesToggle = function () { if (document.getElementById('fcNotesPanel')) closePanel(); else openPanel(); };

  // While Play is open the Studio header is covered, so the Notes button moves into Play's top bar next to ✓ Review.
  function placeBtn(b) {
    var ov = document.getElementById('protoPlayOverlay');
    var playRight = ov && ov.classList.contains('open') ? ov.querySelector('.pp-topbar .pp-right') : null;
    if (playRight) {
      var rv = document.getElementById('fcRvBtn');
      var after = rv && rv.parentNode === playRight ? rv.nextSibling : playRight.firstChild;
      if (b.parentNode !== playRight || b.previousSibling !== rv) playRight.insertBefore(b, after);
      b.classList.add('pp-btn', 'pp-icon-btn', 'fc-notes-in-play');
      return;
    }
    var right = document.querySelector('body > header .hdr-right');
    if (!right) return;
    b.classList.remove('pp-btn', 'pp-icon-btn', 'fc-notes-in-play');
    if (b.parentNode !== right) right.insertBefore(b, right.querySelector('.more-wrap') || null);
  }
  function ensureBtn() {
    var existing = document.getElementById('fcNotesBtn');
    if (existing) { placeBtn(existing); return; }
    var right = document.querySelector('body > header .hdr-right');
    if (!right) return;
    ensureStyles();
    var b = document.createElement('button');
    b.type = 'button';
    b.id = 'fcNotesBtn';
    b.className = 'icon-btn square-btn';
    b.title = 'Notes';
    b.setAttribute('aria-label', 'Notes');
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3h10l4 4v14H5z"/><path d="M15 3v4h4"/><path d="M8.5 12h7M8.5 16h5"/></svg>';
    b.onclick = function (e) { e.stopPropagation(); window.fcNotesToggle(); };
    var more = right.querySelector('.more-wrap');   // sit just left of the ⋯ menu, at the right end of the header
    right.insertBefore(b, more || null);
    syncBtn();
    placeBtn(b);
  }

  // Belt and braces: also write when the page is being left or hidden (mobile browsers and app shells often skip beforeunload).
  function flushNow() { var p = document.getElementById('fcNotesPanel'); if (p && p.__flush) p.__flush(); beaconIfDirty(); }
  window.addEventListener('beforeunload', flushNow);
  window.addEventListener('pagehide', flushNow);
  document.addEventListener('visibilitychange', function () { if (document.hidden) flushNow(); });
  window.addEventListener('resize', function () {
    var p = document.getElementById('fcNotesPanel');
    if (!p) return;
    var b = p.getBoundingClientRect();
    applyRect(p, clampRect({ x: b.left, y: b.top, w: b.width, h: b.height }));
  });

  function boot() {
    ensureBtn();
    setInterval(ensureBtn, 500);    // the header is rebuilt by other scripts; Play opening/closing moves the button
    if (get(OPEN_KEY) === '1') openPanel();
    // Opened from the hub's Tools → eName Inspector link (#ename): go straight to the eName tab
    function openFromHash() {
      if (!/^#(ename|plugin=ename-inspector)$/i.test(location.hash || '')) return;
      openPanel(); setTab('names');
      try { history.replaceState(null, '', location.pathname + location.search); } catch (_) { }
    }
    openFromHash();
    window.addEventListener('hashchange', openFromHash);
    syncFromServer();
    syncNamesFromServer();
    syncGroupsFromServer();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
