/* Retired: the floating Workshop window (#fcWsPanel) has been removed.
 * The Workbench tab (#leftTabBar) now works on the main canvas (#stage) instead.
 * The previous version is kept in git history / /tmp/wstest/workshop_float.retired.js.
 * This stub stays only so a running Studio that still includes this file loads nothing. */
(function () {
  try {
    var p = document.getElementById('fcWsPanel'); if (p) p.remove();
    var a = document.getElementById('fcWsAdd'); if (a) a.remove();
    localStorage.removeItem('fc_workshop_state_v1');   // it would otherwise re-open the window
  } catch (_) { }
})();
