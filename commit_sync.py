"""Commit wireframe changes to the app, screen by screen.

The baseline is the app's layout spec (`<repo>/wireframes/scan-wireframe.json`), which describes the app's code.
`changed_screens` diffs each native screen in the live wireframe against it; `accept_screen` writes the live screen back
into the spec once the code has been updated (= that screen is "committed" and no longer shows as changed).
"""
from __future__ import annotations

import json
import shutil
import time
import urllib.request
from pathlib import Path

NATIVE_PAGE = "Scan · Screens"
TOL = 1.5


def _cfg_folder(app_id: str):
    from repo_import import _linked_folder
    return _linked_folder(app_id)


def _clean(name: str) -> str:
    return str(name or "").split(" · Unreviewed")[0].strip()


def _engine(cfg):
    from repo_scan import Engine
    port = int(cfg.get("mcpPort") or 0)
    from repo_scan import resolve_doc
    eng = Engine(port)
    wf = Path(cfg.get("directory") or ".") / "wireframes" / f"{cfg.get('slug') or cfg.get('id')}-complete-wireframe.figcraft"
    return eng, resolve_doc(port, str(wf), eng)


def _live_screens(cfg) -> dict:
    eng, doc = _engine(cfg)
    d = eng.tool("inspect_document", {"document": doc, "allPages": True, "depth": 30, "maxBytes": 40_000_000})
    for pg in d.get("pages") or []:
        if pg.get("name") == NATIVE_PAGE:
            return {_clean(c.get("name")): c for c in pg.get("children") or []}
    return {}


def _fill_hex(n):
    for f in n.get("fills") or []:
        if isinstance(f, dict) and f.get("type") == "solid" and f.get("visible", True) is not False:
            return str(f.get("color") or "")[:7].upper()
    return ""


def _flat_live(top: dict) -> dict:
    """name#k -> props, positions relative to the screen. Instance inner layers that repeat the instance's name are skipped."""
    out, seen = {}, {}
    ox = float((top.get("absoluteBounds") or {}).get("x") or 0)
    oy = float((top.get("absoluteBounds") or {}).get("y") or 0)

    def walk(n, parent_name):
        for c in n.get("children") or []:
            if c.get("visible") is False:
                continue
            nm = _clean(c.get("name"))
            if nm and nm != parent_name:
                b = c.get("absoluteBounds") or {}
                k = seen.get(nm, 0); seen[nm] = k + 1
                out[f"{nm}#{k}"] = {
                    "name": nm, "type": str(c.get("type") or "").lower(),
                    "x": round(float(b.get("x") or 0) - ox, 1), "y": round(float(b.get("y") or 0) - oy, 1),
                    "w": round(float(b.get("width") or 0), 1), "h": round(float(b.get("height") or 0), 1),
                    "text": c.get("characters") if c.get("type") == "TEXT" else None,
                    "fill": _fill_hex(c), "id": c.get("id"),
                }
            walk(c, nm)
    walk(top, _clean(top.get("name")))
    return out


def _flat_spec(screen: dict) -> dict:
    out, seen = {}, {}

    def walk(n, ax, ay):
        for c in n.get("children") or []:
            nm = _clean(c.get("name"))
            x = ax + float(c.get("x") or 0); y = ay + float(c.get("y") or 0)
            if nm:
                k = seen.get(nm, 0); seen[nm] = k + 1
                out[f"{nm}#{k}"] = {
                    "name": nm, "type": c.get("type") or "frame", "x": round(x, 1), "y": round(y, 1),
                    "w": round(float(c.get("w") or c.get("width") or 0), 1), "h": round(float(c.get("h") or c.get("height") or 0), 1),
                    "text": c.get("text"), "fill": str(c.get("fill") or c.get("color") or "")[:7].upper(),
                }
            walk(c, x, y)
    walk(screen, 0.0, 0.0)
    return out


def _diff(spec_flat: dict, live_flat: dict) -> list:
    ch = []
    for k, lv in live_flat.items():
        sp = spec_flat.get(k)
        if not sp:
            ch.append({"kind": "added", "name": lv["name"], "detail": f"{lv['type']} at {lv['x']:.0f},{lv['y']:.0f} size {lv['w']:.0f}×{lv['h']:.0f}" + (f' text "{lv["text"]}"' if lv.get("text") else ""), "id": lv.get("id")})
            continue
        parts = []
        if abs(sp["x"] - lv["x"]) > TOL or abs(sp["y"] - lv["y"]) > TOL:
            parts.append(f"moved {sp['x']:.0f},{sp['y']:.0f} → {lv['x']:.0f},{lv['y']:.0f}")
        if lv["type"] != "text" and ((sp["w"] and abs(sp["w"] - lv["w"]) > TOL) or (sp["h"] and abs(sp["h"] - lv["h"]) > TOL)):
            parts.append(f"size {sp['w']:.0f}×{sp['h']:.0f} → {lv['w']:.0f}×{lv['h']:.0f}")
        if sp.get("text") is not None and lv.get("text") is not None and str(sp["text"]) != str(lv["text"]):
            parts.append(f'text "{sp["text"]}" → "{lv["text"]}"')
        if sp.get("fill") and lv.get("fill") and sp["fill"] != lv["fill"] and sp["type"] != "text":
            parts.append(f"fill {sp['fill']} → {lv['fill']}")
        if parts:
            ch.append({"kind": "changed", "name": lv["name"], "detail": "; ".join(parts), "id": lv.get("id")})
    for k, sp in spec_flat.items():
        if k not in live_flat:
            ch.append({"kind": "removed", "name": sp["name"], "detail": f"{sp['type']} at {sp['x']:.0f},{sp['y']:.0f}"})
    return ch


def _baseline_path(folder: Path) -> Path:
    return folder / "wireframes" / "commit-baseline.json"


def init_baseline(app_id: str, from_spec: list | None = None) -> dict:
    """Snapshot every native screen as 'what the app code has'. Screens in from_spec use the code spec instead
    (for screens already edited before the baseline existed)."""
    cfg, folder = _cfg_folder(app_id)
    spec = json.loads((folder / "wireframes" / "scan-wireframe.json").read_text("utf-8"))
    by_spec = {_clean(sc.get("name")): sc for sc in spec.get("screens") or []}
    live = _live_screens(cfg)
    base = {}
    for nm, top in live.items():
        if from_spec and nm in from_spec and nm in by_spec:
            sc = by_spec[nm]
            base[nm] = {"w": float(sc.get("width") or 0), "h": float(sc.get("height") or 0), "flat": _flat_spec(sc)}
        else:
            base[nm] = {"w": float(top.get("width") or 0), "h": float(top.get("height") or 0), "flat": _flat_live(top)}
    _baseline_path(folder).write_text(json.dumps(base), "utf-8")
    return {"screens": len(base)}


def changed_screens(app_id: str) -> dict:
    cfg, folder = _cfg_folder(app_id)
    spec_p = folder / "wireframes" / "scan-wireframe.json"
    spec = json.loads(spec_p.read_text("utf-8"))
    bp = _baseline_path(folder)
    if not bp.is_file():
        init_baseline(app_id)
    base = json.loads(bp.read_text("utf-8"))
    live = _live_screens(cfg)
    out = []
    for sc in spec.get("screens") or []:
        nm = _clean(sc.get("name"))
        top = live.get(nm)
        if not top or nm not in base:
            continue
        ch = _diff(base[nm]["flat"], _flat_live(top))
        sw, sh = float(base[nm].get("w") or 0), float(base[nm].get("h") or 0)
        lw, lh = float(top.get("width") or 0), float(top.get("height") or 0)
        if sw and (abs(sw - lw) > TOL or abs(sh - lh) > TOL):
            ch.insert(0, {"kind": "changed", "name": nm, "detail": f"screen size {sw:.0f}×{sh:.0f} → {lw:.0f}×{lh:.0f}"})
        if ch:
            out.append({"screen": nm, "frameId": top.get("id"), "source": sc.get("source") or "", "changes": ch})
    return {"id": app_id, "repo": str(folder), "screens": out}


def _to_spec(n: dict, ox: float, oy: float, parent_name: str) -> dict | None:
    t = str(n.get("type") or "").upper()
    b = n.get("absoluteBounds") or {}
    x, y = float(b.get("x") or 0), float(b.get("y") or 0)
    nm = _clean(n.get("name"))
    kids = []
    for c in n.get("children") or []:
        if c.get("visible") is False:
            continue
        if _clean(c.get("name")) == nm and str(c.get("type")).upper() != "TEXT":     # instance inner layer: flatten
            for g in c.get("children") or []:
                s = _to_spec(g, x, y, nm)
                if s: kids.append(s)
            continue
        s = _to_spec(c, x, y, nm)
        if s: kids.append(s)
    node = {"type": {"TEXT": "text", "RECTANGLE": "rect", "ELLIPSE": "ellipse"}.get(t, "frame"), "name": nm,
            "x": round(x - ox, 1), "y": round(y - oy, 1), "w": round(float(b.get("width") or 0), 1), "h": round(float(b.get("height") or 0), 1)}
    f = _fill_hex(n)
    if node["type"] == "text":
        node["text"] = n.get("characters") or ""
        if n.get("fontSize"): node["fontSize"] = n.get("fontSize")
        if f: node["color"] = f
    else:
        if f: node["fill"] = f
        if n.get("cornerRadius"): node["radius"] = n.get("cornerRadius")
    if kids:
        node["children"] = kids
    return node


def accept_screen(app_id: str, screen: str, force: bool = False) -> dict:
    """Mark one screen as committed: its live layout becomes the new baseline in the spec.
    Refused unless verify_screen confirms the app code was updated (force=True overrides, logged)."""
    if not force:
        v = verify_screen(app_id, screen)
        if not v["ok"]:
            raise ValueError("Not approved: " + " ".join(v["reasons"]))
    cfg, folder = _cfg_folder(app_id)
    spec_p = folder / "wireframes" / "scan-wireframe.json"
    spec = json.loads(spec_p.read_text("utf-8"))
    top = _live_screens(cfg).get(_clean(screen))
    if not top:
        raise ValueError(f'Screen "{screen}" not found in the wireframe.')
    bk = folder / "wireframes" / "backups"; bk.mkdir(exist_ok=True)
    shutil.copy2(spec_p, bk / f"scan-wireframe.{time.strftime('%Y%m%d-%H%M%S')}.json")
    b = top.get("absoluteBounds") or {}
    new = _to_spec(top, float(b.get("x") or 0), float(b.get("y") or 0), "")
    for i, sc in enumerate(spec.get("screens") or []):
        if _clean(sc.get("name")) == _clean(screen):
            keep = {k: sc[k] for k in ("name", "source", "confidence", "notes") if k in sc}
            spec["screens"][i] = {**keep, "width": new["w"], "height": new["h"], "fill": new.get("fill") or sc.get("fill"),
                                  "children": new.get("children") or [], "committedAt": int(time.time() * 1000)}
            break
    else:
        raise ValueError(f'Screen "{screen}" is not in the spec.')
    spec_p.write_text(json.dumps(spec, indent=1), "utf-8")
    bp = _baseline_path(folder)
    base = json.loads(bp.read_text("utf-8")) if bp.is_file() else {}
    base[_clean(screen)] = {"w": float(top.get("width") or 0), "h": float(top.get("height") or 0), "flat": _flat_live(top)}
    bp.write_text(json.dumps(base), "utf-8")
    log_p = folder / "wireframes" / "commits.json"
    log = json.loads(log_p.read_text("utf-8")) if log_p.is_file() else []
    log.append({"screen": _clean(screen), "at": int(time.time() * 1000), "forced": bool(force)})
    log_p.write_text(json.dumps(log[-500:], indent=1), "utf-8")
    return {"id": app_id, "screen": _clean(screen), "ok": True}


# ---- Git: commit the app's code changes from the Commit window ----
_SECRET_HINTS = (".env", "credentials", "secret", ".keystore", ".jks", "local.properties", "google-services.json")


def _git(folder: Path, *args, check=True):
    import subprocess
    r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=60)
    if check and r.returncode != 0:
        raise ValueError((r.stderr or r.stdout or "git failed").strip()[:400])
    return r.stdout


def git_status(app_id: str) -> dict:
    _cfg, folder = _cfg_folder(app_id)
    if not (folder / ".git").exists():
        return {"id": app_id, "isRepo": False, "files": []}
    files = []
    for line in _git(folder, "status", "--porcelain=v1", "-uall").splitlines():
        if len(line) < 4:
            continue
        st, path = line[:2], line[3:].split(" -> ")[-1].strip('"')
        stat = ""
        files.append({"path": path, "status": st.strip() or "M",
                      "secret": any(h in path.lower() for h in _SECRET_HINTS)})
    nums = {}
    for line in _git(folder, "diff", "HEAD", "--numstat", check=False).splitlines():
        p = line.split("\t")
        if len(p) == 3:
            nums[p[2]] = f"+{p[0]} −{p[1]}"
    for f in files:
        f["lines"] = nums.get(f["path"], "new" if f["status"] == "??" else "")
    branch = _git(folder, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    last = _git(folder, "log", "-1", "--format=%h %s", check=False).strip()
    upstream = _git(folder, "rev-parse", "--abbrev-ref", "@{u}", check=False).strip()
    ahead = 0
    unpushed = []
    if upstream:
        try:
            ahead = int(_git(folder, "rev-list", "--count", "@{u}..HEAD", check=False).strip() or 0)
        except ValueError:
            ahead = 0
        unpushed = [l for l in _git(folder, "log", "@{u}..HEAD", "--format=%h %s", check=False).splitlines() if l][:20]
    remote = (_git(folder, "remote", check=False).split() or [""])[0]
    return {"id": app_id, "isRepo": True, "branch": branch, "last": last, "files": files,
            "upstream": upstream, "ahead": ahead, "unpushed": unpushed, "remote": remote}


def git_push(app_id: str) -> dict:
    _cfg, folder = _cfg_folder(app_id)
    branch = _git(folder, "rev-parse", "--abbrev-ref", "HEAD").strip()
    upstream = _git(folder, "rev-parse", "--abbrev-ref", "@{u}", check=False).strip()
    if upstream:
        out = _git(folder, "push")
    else:
        remote = (_git(folder, "remote", check=False).split() or [""])[0]
        if not remote:
            raise ValueError("This repo has no remote to push to.")
        out = _git(folder, "push", "-u", remote, branch)
    return {"id": app_id, "pushed": branch, "output": out[-400:]}


def git_diff(app_id: str, path: str) -> dict:
    _cfg, folder = _cfg_folder(app_id)
    if ".." in path or path.startswith("/"):
        raise ValueError("Bad path")
    out = _git(folder, "diff", "HEAD", "--", path, check=False)
    if not out and (folder / path).is_file():
        out = "(new file)\n" + (folder / path).read_text("utf-8", errors="replace")[:20000]
    return {"path": path, "diff": out[:60000]}


def git_commit(app_id: str, message: str, paths: list) -> dict:
    _cfg, folder = _cfg_folder(app_id)
    message = (message or "").strip()
    if not message:
        raise ValueError("Write a commit message first.")
    paths = [p for p in (paths or []) if p and ".." not in p and not p.startswith("/")]
    if not paths:
        raise ValueError("Pick at least one file to commit.")
    bad = [p for p in paths if any(h in p.lower() for h in _SECRET_HINTS)]
    if bad:
        raise ValueError("These look like secrets and were not committed: " + ", ".join(bad))
    _git(folder, "add", "--", *paths)
    _git(folder, "commit", "-m", message, "--", *paths)
    return {"id": app_id, "commit": _git(folder, "log", "-1", "--format=%h %s").strip()}


# ---- Release: bump version → commit → push → build & publish (runs in the background) ----
import re as _re
import subprocess as _sp
import threading as _th

_RELEASE_CMDS: dict = {}   # per-app release commands live in the apps manifest ("releaseCommand")


def _release_file(folder: Path) -> Path:
    return folder / "wireframes" / "release-status.json"


def _gradle(folder: Path) -> Path:
    for p in (folder / "app" / "build.gradle.kts", folder / "app" / "build.gradle"):
        if p.is_file():
            return p
    raise ValueError("No app/build.gradle(.kts) found: releases are only set up for Android apps so far.")


def release_info(app_id: str) -> dict:
    cfg, folder = _cfg_folder(app_id)
    txt = _gradle(folder).read_text("utf-8")
    code = int((_re.search(r"versionCode\s*=?\s*(\d+)", txt) or [0, 0])[1])
    name = (_re.search(r'versionName\s*=?\s*"([^"]+)"', txt) or [0, "?"])[1]
    st = {}
    rf = _release_file(folder)
    if rf.is_file():
        try:
            st = json.loads(rf.read_text("utf-8"))
        except Exception:
            st = {}
    return {"id": app_id, "versionCode": code, "versionName": name,
            "canRelease": bool(cfg.get("releaseCommand") or _RELEASE_CMDS.get(app_id)), "status": st}


def _next_name(name: str, part: str) -> str:
    m = _re.match(r"^(\d+)\.(\d+)\.(\d+)(.*)$", name)
    if not m:
        return name
    a, b, c = int(m[1]), int(m[2]), int(m[3])
    if part == "major": a, b, c = a + 1, 0, 0
    elif part == "minor": b, c = b + 1, 0
    else: c += 1
    return f"{a}.{b}.{c}{m[4]}"


def release_start(app_id: str, notes: str, part: str = "patch") -> dict:
    cfg, folder = _cfg_folder(app_id)
    cmd = cfg.get("releaseCommand") or _RELEASE_CMDS.get(app_id)
    if not cmd:
        raise ValueError("No release/build command is set up for this app.")
    rf = _release_file(folder)
    cur = release_info(app_id)
    if (cur.get("status") or {}).get("state") == "building":
        raise ValueError("A release is already building.")
    notes = (notes or "").strip() or "Update"
    gp = _gradle(folder)
    txt = gp.read_text("utf-8")
    new_code = cur["versionCode"] + 1
    new_name = _next_name(cur["versionName"], part)
    txt = _re.sub(r"(versionCode\s*=?\s*)\d+", lambda m: f"{m[1]}{new_code}", txt, count=1)
    txt = _re.sub(r'(versionName\s*=?\s*")[^"]+(")', lambda m: f"{m[1]}{new_name}{m[2]}", txt, count=1)
    gp.write_text(txt, "utf-8")
    rel = str(gp.relative_to(folder))
    _git(folder, "commit", "-m", f"chore: release {new_name} ({new_code}) — {notes}", "--", rel)
    pushed = True
    try:
        git_push(app_id)
    except Exception:
        pushed = False
    state = {"state": "building", "versionName": new_name, "versionCode": new_code, "notes": notes,
             "pushed": pushed, "startedAt": int(time.time() * 1000)}
    rf.write_text(json.dumps(state, indent=1), "utf-8")

    def run():
        log = folder / "wireframes" / "release-build.log"
        try:
            log.write_text("", "utf-8")
            with open(log, "w") as fh:
                # run outside the Studio service's CPU/RAM caps (65% CPU / 512 MB made a 44 s build take many minutes)
                r = _sp.run(["systemd-run", "--wait", "--collect", "--quiet", "--pipe", f"--working-directory={folder}",
                             f"--unit=app-release-{app_id}-{new_code}", *cmd, f"{new_name}: {notes}"],
                            cwd=str(folder), stdin=_sp.DEVNULL, stdout=fh, stderr=_sp.STDOUT, timeout=3600)
            out = log.read_text("utf-8", errors="replace")
            url = (_re.findall(r'"portalUrl":\s*"([^"]+)"', out) or [""])[-1]
            apk = (_re.findall(r'"directApkUrl":\s*"([^"]+)"', out) or [""])[-1]
            state.update({"state": "done" if r.returncode == 0 else "failed", "exit": r.returncode,
                          "portalUrl": url, "apkUrl": apk, "tail": out[-1500:], "finishedAt": int(time.time() * 1000)})
        except Exception as exc:
            state.update({"state": "failed", "error": str(exc), "finishedAt": int(time.time() * 1000)})
        rf.write_text(json.dumps(state, indent=1), "utf-8")
    _th.Thread(target=run, daemon=True).start()
    return {"id": app_id, **state}


# ---- Verify the AI really implemented a screen's changes before it can be approved ----
_SRC_EXT = (".kt", ".java", ".xml", ".tsx", ".ts", ".jsx", ".js", ".dart", ".swift")


def _apply_marks(folder: Path) -> Path:
    return folder / "wireframes" / "commit-apply-marks.json"


def _code_fingerprint(folder: Path) -> str:
    import hashlib
    head = _git(folder, "rev-parse", "HEAD", check=False).strip()
    diff = _git(folder, "diff", "HEAD", check=False)
    return head + ":" + hashlib.sha1(diff.encode("utf-8", "replace")).hexdigest()


def mark_applied(app_id: str, screen: str) -> dict:
    """Called when a screen is sent to the AI: remember the code state so we can tell later if anything changed."""
    _cfg, folder = _cfg_folder(app_id)
    p = _apply_marks(folder)
    marks = json.loads(p.read_text("utf-8")) if p.is_file() else {}
    marks[_clean(screen)] = {"fp": _code_fingerprint(folder), "at": int(time.time() * 1000)}
    p.write_text(json.dumps(marks, indent=1), "utf-8")
    return {"id": app_id, "screen": _clean(screen), "marked": True}


def _expected_texts(changes: list) -> list:
    import re
    out = []
    for c in changes:
        det = c.get("detail") or ""
        vals = []
        if c.get("kind") == "added":
            m = re.search(r'text "([^"]*)"', det)
            if m: vals.append(m.group(1))
        elif c.get("kind") == "changed":
            m = re.search(r'text "[^"]*" → "([^"]*)"', det)
            if m: vals.append(m.group(1))
        for v in vals:
            core = re.sub(r"^[^\w]+", "", v).strip()
            if len(core) >= 2 and core not in out:
                out.append(core)
    return out


def verify_screen(app_id: str, screen: str) -> dict:
    _cfg, folder = _cfg_folder(app_id)
    ch = next((s for s in changed_screens(app_id)["screens"] if s["screen"] == _clean(screen)), None)
    changes = (ch or {}).get("changes") or []
    texts = _expected_texts(changes)
    found, missing = [], []
    for t in texts:
        hit = _git(folder, "grep", "-l", "-F", "--", t, check=False).strip().splitlines()
        hit = [h for h in hit if h.endswith(_SRC_EXT) and not h.startswith("wireframes/")]
        (found if hit else missing).append({"text": t, "files": hit[:3]})
    marks = json.loads(_apply_marks(folder).read_text("utf-8")) if _apply_marks(folder).is_file() else {}
    mk = marks.get(_clean(screen))
    code_changed = bool(mk) and mk.get("fp") != _code_fingerprint(folder)
    ok = (not missing) and (code_changed or (bool(texts) and not mk))
    reasons = []
    if missing:
        reasons.append("New text not found in the app source: " + ", ".join(f'"{m["text"]}"' for m in missing))
    if mk and not code_changed:
        reasons.append("The app code has not changed since this screen was sent to the AI.")
    if not mk and not texts:
        reasons.append("This screen was never sent to the AI, and there is no new text to check in the code.")
    return {"id": app_id, "screen": _clean(screen), "ok": ok, "codeChanged": code_changed, "sentToAi": bool(mk),
            "found": found, "missing": missing, "reasons": reasons}
