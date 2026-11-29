"""Link an existing local folder as a FigCraft app: registers it in apps_manifest.json with free ports,
a systemd unit name and a blank wireframe. It does not scan the code (that is the next step)."""
import json, os, re, socket, time, zipfile, io
from pathlib import Path

MANIFEST_PATH = Path(__import__("os").environ.get("FIGCRAFT_MANIFEST") or Path(__file__).with_name("apps_manifest.json"))
from host_config import OUTPUT_DIR, WORKSPACE_ROOTS  # noqa: E402
PUBLIC_DIR = OUTPUT_DIR
BACKUP_DIR = OUTPUT_DIR / "backups"
ALLOWED_ROOTS = tuple(r.rstrip("/") + "/" for r in WORKSPACE_ROOTS)


def _blank_figcraft(doc_name: str) -> bytes:
    page = 4294967297
    doc = {"format": "figcraft", "version": 1, "imageIndex": [], "name": doc_name, "pages": [page],
           "nodes": {str(page): {"id": page, "name": "Page 1", "type": "page",
                                 "background": {"r": 0.043137256, "g": 0.05882353, "b": 0.09019608, "a": 1.0},
                                 "flows": [], "prototype": {"device": "None", "background": {"r": 0.11764706, "g": 0.11764706, "b": 0.11764706, "a": 1.0}, "rotation": "portrait"},
                                 "children": [], "width": 0.0, "height": 0.0}},
           "next_id": 4294967298, "styles": [], "variables": {"collections": [], "variables": []},
           "current_page": page, "document_colors": [], "comments": []}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("document.json", json.dumps(doc))
    return b.getvalue()


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _next_port(start: int, taken: set) -> int:
    p = start
    while p in taken or not _port_free(p):
        p += 1
    return p


def _detect_language(folder: Path) -> str:
    pkg = folder / "package.json"
    if pkg.is_file():
        try:
            deps = json.loads(pkg.read_text("utf-8"))
            alld = {**(deps.get("dependencies") or {}), **(deps.get("devDependencies") or {})}
            if "react-native" in alld or "expo" in alld:
                return "react"
        except Exception:
            pass
        return "javascript"
    if (folder / "build.gradle").is_file() or (folder / "build.gradle.kts").is_file():
        return "kotlin"
    if (folder / "pubspec.yaml").is_file():
        return "dart"
    return "other"


def install_agent_guide(wf_dir: Path) -> None:
    """Write the generic, platform-agnostic wireframe agent guide into <repo>/wireframes/AGENTS.md (kept up to date)."""
    tpl = Path(__file__).with_name("templates") / "WIREFRAMES_AGENTS.md"
    if tpl.is_file():
        (wf_dir / "AGENTS.md").write_text(tpl.read_text("utf-8"), "utf-8")


def import_local_repo(name: str, path: str) -> dict:
    name = (name or "").strip()
    if not name or len(name) > 60:
        raise ValueError("Give the app a name (up to 60 characters).")
    app_id = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")[:40]
    if not app_id:
        raise ValueError("The name needs at least one letter or number.")
    folder = Path(path or "").expanduser()
    if not folder.is_absolute():
        raise ValueError("Give the full path, starting with /.")
    real = os.path.realpath(str(folder))
    if not real.startswith(ALLOWED_ROOTS):
        raise ValueError("Only folders under /root or /home can be linked.")
    if not os.path.isdir(real):
        raise ValueError(f"No folder at {real}.")
    if not os.access(real, os.R_OK):
        raise ValueError(f"Cannot read {real}.")

    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    apps = manifest.get("apps") or {}
    if app_id in apps:
        raise ValueError(f'An app called "{app_id}" is already linked.')
    for cfg in apps.values():
        if os.path.realpath(cfg.get("directory") or "/nonexistent") == real:
            raise ValueError(f"That folder is already linked as {cfg.get('displayName') or cfg.get('id')}.")

    used = set()
    for cfg in apps.values():
        for k in ("mcpPort", "httpsPort", "httpPort", "collabPort"):
            if cfg.get(k):
                used.add(int(cfg[k]))
    mcp = _next_port(8817, used); used.add(mcp)
    https = _next_port(8457, used); used.add(https)
    http = _next_port(8097, used); used.add(http)
    collab = _next_port(47907, used); used.add(collab)

    lang = _detect_language(Path(real))
    doc_name = f"{name} — Complete Application Wireframes"
    wf = Path(real) / "wireframes"
    wf.mkdir(exist_ok=True)
    install_agent_guide(wf)
    slug = app_id
    fig = wf / f"{slug}-complete-wireframe.figcraft"
    if not fig.exists():
        fig.write_bytes(_blank_figcraft(doc_name))

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    (BACKUP_DIR / f"apps_manifest.before-link-{app_id}.{int(time.time())}.json").write_text(MANIFEST_PATH.read_text("utf-8"), "utf-8")
    apps[app_id] = {
        "id": app_id, "manager": "app", "displayName": name, "slug": slug, "directory": real,
        "documentName": doc_name, "mcpPort": mcp, "collabPort": collab, "httpsPort": https, "httpPort": http,
        "systemdUnit": f"figcraft-wireframe@{app_id}.service", "codeLanguage": lang,
        "frameworkLabel": "Linked folder", "managedOnDemand": True,
    }
    manifest["apps"] = apps
    tmp = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2), "utf-8")
    os.replace(tmp, MANIFEST_PATH)
    return {"id": app_id, "directory": real, "language": lang, "ports": {"mcp": mcp, "https": https, "http": http, "collab": collab},
            "wireframe": str(fig)}


SKIP_DIRS = {"node_modules", ".git", ".gradle", "build", "dist", ".next", "__pycache__", ".idea", ".venv", "venv"}
PROJECT_MARKERS = ["package.json", "build.gradle.kts", "build.gradle", "pubspec.yaml", "pyproject.toml", "Cargo.toml", "go.mod", "app/build.gradle.kts", "app/build.gradle"]


def browse_dirs(path: str) -> dict:
    """Folders inside `path` for the manual folder picker. Only /root and /home, folders only."""
    target = os.path.realpath(path or WORKSPACE_ROOTS[0])
    if not target.startswith(ALLOWED_ROOTS) and target + "/" not in ALLOWED_ROOTS:
        raise ValueError("Browsing is limited to /root and /home.")
    if not os.path.isdir(target):
        raise ValueError(f"No folder at {target}.")
    entries = []
    try:
        names = sorted(os.listdir(target), key=str.lower)
    except PermissionError:
        raise ValueError(f"Cannot read {target}.")
    for n in names:
        if n.startswith(".") or n in SKIP_DIRS:
            continue
        full = os.path.join(target, n)
        if not os.path.isdir(full) or os.path.islink(full):
            continue
        markers = [m for m in PROJECT_MARKERS if os.path.exists(os.path.join(full, m))]
        entries.append({"name": n, "path": full, "isProject": bool(markers), "markers": markers[:3],
                        "isGit": os.path.isdir(os.path.join(full, ".git"))})
        if len(entries) >= 500:
            break
    parent = os.path.dirname(target)
    if target in tuple(r.rstrip("/") for r in WORKSPACE_ROOTS):
        parent = None
    return {"path": target, "parent": parent, "entries": entries}


def _linked_folder(app_id: str):
    apps = (json.loads(MANIFEST_PATH.read_text("utf-8")).get("apps") or {})
    cfg = apps.get(app_id)
    if not cfg:
        raise ValueError(f'"{app_id}" is not linked. Import the app first.')
    folder = Path(cfg.get("directory") or "")
    if not folder.is_dir():
        raise ValueError(f"The folder for {app_id} is missing: {folder}")
    return cfg, folder


def request_scan(app_id: str) -> dict:
    """Phase 1 of a scan: detect the stack and wait for approval. Nothing else is scanned yet."""
    from repo_scan import detect_stack
    cfg, folder = _linked_folder(app_id)
    wf = folder / "wireframes"
    wf.mkdir(exist_ok=True)
    stack = detect_stack(str(folder))
    req = {"appId": app_id, "requestedAt": stack["generatedAt"], "phase": "stack", "status": "awaiting-stack-approval", "stack": stack}
    (wf / "scan-request.json").write_text(json.dumps(req, indent=2), "utf-8")
    return {"id": app_id, "phase": "stack", "status": req["status"], "stack": stack,
            "note": "Stack detected. Confirm it to continue."}


def approve_stack(app_id: str, deep: bool = False) -> dict:
    """The user confirmed the stack: store it on the app's manifest entry and mark phase 1 approved."""
    cfg, folder = _linked_folder(app_id)
    req_path = folder / "wireframes" / "scan-request.json"
    if not req_path.is_file():
        raise ValueError("Run Scan first.")
    req = json.loads(req_path.read_text("utf-8"))
    if req.get("status") in ("stack-approved", "done", "failed") and "stack" in (json.loads(MANIFEST_PATH.read_text("utf-8"))["apps"].get(app_id) or {}):
        return _start_screens(app_id, deep)  # already approved earlier: just run the screens scan
    if req.get("status") != "awaiting-stack-approval":
        raise ValueError("There is no stack waiting for approval.")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    (BACKUP_DIR / f"apps_manifest.before-stack-approve-{app_id}.{int(time.time())}.json").write_text(MANIFEST_PATH.read_text("utf-8"), "utf-8")
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    manifest["apps"][app_id]["stack"] = req["stack"]
    tmp = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2), "utf-8")
    os.replace(tmp, MANIFEST_PATH)
    req["status"] = "stack-approved"
    req["approvedAt"] = int(time.time() * 1000)
    req_path.write_text(json.dumps(req, indent=2), "utf-8")
    return _start_screens(app_id, deep)


def _start_screens(app_id: str, deep: bool) -> dict:
    """Normal scans run inline; a deep scan (headless render of every screen + tap probing) runs in the background."""
    if not deep:
        return scan_screens(app_id)
    import threading
    threading.Thread(target=scan_screens, args=(app_id, True), daemon=True).start()
    return {"id": app_id, "status": "scanning", "deep": True,
            "note": "Deep scan started: every screen is rendered and each button is tapped to find where it goes."}


def _ensure_engine(cfg: dict) -> int:
    """Start the app's engine if it isn't running, and return its MCP port once it answers."""
    import subprocess, urllib.request
    port = int(cfg.get("mcpPort") or 0)
    unit = cfg.get("systemdUnit") or ""
    if unit and subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode != 0:
        subprocess.run(["systemctl", "start", unit], check=False, timeout=120)
    for _ in range(120):
        try:
            if json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3)).get("status") == "ok":
                return port
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"The engine did not start on port {port}.")


def scan_screens(app_id: str, deep: bool = False) -> dict:
    """Phase 2: scan the screens and components from the code and write them into the app's wireframe (all Unreviewed).
    If <repo>/wireframes/scan-wireframe.json exists (a drawn layout spec), the screens are drawn from it; otherwise
    each screen and component is an empty placeholder frame."""
    from repo_scan import scan_code, apply_draft, apply_spec
    cfg, folder = _linked_folder(app_id)
    wf = folder / "wireframes"
    req_path = wf / "scan-request.json"
    req = json.loads(req_path.read_text("utf-8"))
    steps = []

    def say(step, text):
        steps.append({"step": step, "text": text, "at": int(time.time() * 1000)})
        req.update({"phase": "screens", "status": "scanning", "step": step, "stepText": text, "steps": steps[-60:], "deep": bool(deep)})
        req_path.write_text(json.dumps(req, indent=2), "utf-8")

    try:
        say("reading", "Reading the source code")
        if deep:
            from deep_scan import deep_scan
            ds = deep_scan(app_id, say)
            draft = ds["draft"]
            # the deep spec has one frame per rendered route; keep the draft's screen list in step with it
            say("sorting", f"Rendered {ds['screens']} screens, {ds['pressables']} tappable controls"
                + (f", {ds['skipped']} dynamic routes skipped (set webPreview.routeParams)" if ds["skipped"] else ""))
        else:
            draft = scan_code(str(folder))
        (wf / "scan-draft.json").write_text(json.dumps(draft, indent=2), "utf-8")
        say("sorting", f"Found {draft['counts']['screens']} screen functions and {draft['counts']['components']} component functions")
        say("engine", "Starting the app's wireframe engine")
        port = _ensure_engine(cfg)
        target = str(wf / f"{cfg.get('slug') or app_id}-complete-wireframe.figcraft")
        spec_path = wf / "scan-wireframe.json"
        if spec_path.is_file():
            spec = json.loads(spec_path.read_text("utf-8"))
            uses = {x["name"]: x["uses"] for x in draft["components"] + draft["screens"]}
            res = apply_spec(port, target, spec, uses, say)
            counts = {"screens": len(spec.get("screens") or []), "components": len(spec.get("components") or []),
                      "lowConfidence": sum(1 for x in (spec.get("screens") or []) + (spec.get("components") or []) if x.get("confidence") == "low"),
                      "layers": res["nodes"], "instances": res.get("instances", 0), "mains": res.get("mains", 0), "links": res.get("links", 0), "drawn": True}
        else:
            say("screens", "Writing placeholder frames (no drawn layout for this app yet)")
            res = apply_draft(port, 0, target, draft)
            counts = {**draft["counts"], "drawn": False}
        req.update({"phase": "screens", "status": "done", "step": "done", "finishedAt": int(time.time() * 1000), "counts": counts,
                    "screensPage": res["screensPage"], "componentsPage": res["componentsPage"], "drawErrors": res.get("errors") or []})
        req["stepText"] = "Done"
        req_path.write_text(json.dumps(req, indent=2), "utf-8")
    except Exception as exc:
        req.update({"status": "failed", "step": "failed", "stepText": str(exc)[:300]})
        req_path.write_text(json.dumps(req, indent=2), "utf-8")
        raise
    kind = "drawn from the code" if counts.get("drawn") else "as placeholders"
    return {"id": app_id, "status": "done", "counts": counts,
            "note": f"Scan done: {counts['screens']} screens and {counts['components']} components {kind}, all Unreviewed ({counts['lowConfidence']} low confidence)."}


def scan_status(app_id: str) -> dict:
    cfg, folder = _linked_folder(app_id)
    req_path = folder / "wireframes" / "scan-request.json"
    if not req_path.is_file():
        return {"id": app_id, "status": "none"}
    return {"id": app_id, **json.loads(req_path.read_text("utf-8"))}


REVIEW_STATUSES = ("unreviewed", "approved", "flagged", "removed")


def review_get(app_id: str) -> dict:
    """Review decisions for the scanned screens and components: {name: status}. Missing names are unreviewed."""
    cfg, folder = _linked_folder(app_id)
    # review what is on the canvas: the drawn layout if there is one, else the scan's draft list
    spec_path = folder / "wireframes" / "scan-wireframe.json"
    draft_path = folder / "wireframes" / "scan-draft.json"
    items = []
    if spec_path.is_file():
        d = json.loads(spec_path.read_text("utf-8"))
        items = [{"name": x["name"], "kind": "screen", "confidence": x.get("confidence"), "scanNotes": x.get("notes") or "", "source": x.get("source")} for x in d.get("screens", [])] + \
                [{"name": x["name"], "kind": "component", "confidence": x.get("confidence"), "scanNotes": x.get("notes") or "", "source": x.get("source")} for x in d.get("components", [])]
    elif draft_path.is_file():
        d = json.loads(draft_path.read_text("utf-8"))
        items = [{"name": x["name"], "kind": "screen", "confidence": x.get("confidence")} for x in d.get("screens", [])] + \
                [{"name": x["name"], "kind": "component", "confidence": x.get("confidence"), "uses": x.get("uses")} for x in d.get("components", [])]
    rv_path = folder / "wireframes" / "review.json"
    stored = json.loads(rv_path.read_text("utf-8")) if rv_path.is_file() else {}
    for it in items:
        it["status"] = stored.get(it["name"], {}).get("status", "unreviewed")
        it["note"] = stored.get(it["name"], {}).get("note", "")
        it["images"] = stored.get(it["name"], {}).get("images", [])
    return {"id": app_id, "items": items}


def review_set(app_id: str, name: str, status: str, note=None) -> dict:
    if status not in REVIEW_STATUSES:
        raise ValueError("Unknown review status.")
    cfg, folder = _linked_folder(app_id)
    rv_path = folder / "wireframes" / "review.json"
    stored = json.loads(rv_path.read_text("utf-8")) if rv_path.is_file() else {}
    prev_note = (stored.get(name) or {}).get("note", "")
    note = prev_note if note is None else str(note)[:4000]
    if status == "unreviewed" and not note and not (stored.get(name) or {}).get("images"):
        stored.pop(name, None)
    else:
        stored[name] = {"status": status, "note": note, "images": (stored.get(name) or {}).get("images", []), "at": int(time.time() * 1000)}
    rv_path.write_text(json.dumps(stored, indent=2), "utf-8")
    return {"id": app_id, "name": name, "status": status}


_IMG_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


def review_add_image(app_id: str, name: str, data_url: str) -> dict:
    """Attach a screenshot to a reviewed screen. Saved under <repo>/wireframes/review-images/."""
    import base64, hashlib
    cfg, folder = _linked_folder(app_id)
    m = re.match(r"^data:(image/[a-z+]+);base64,(.+)$", data_url or "", re.S)
    if not m or m.group(1) not in _IMG_TYPES:
        raise ValueError("Only PNG, JPEG, WebP or GIF images can be attached.")
    raw = base64.b64decode(m.group(2), validate=False)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Images must be under 8 MB.")
    img_dir = folder / "wireframes" / "review-images"
    img_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{re.sub(r'[^A-Za-z0-9_-]+', '-', name)[:60]}-{int(time.time() * 1000)}-{hashlib.sha1(raw).hexdigest()[:8]}.{_IMG_TYPES[m.group(1)]}"
    (img_dir / fname).write_bytes(raw)
    rv_path = folder / "wireframes" / "review.json"
    stored = json.loads(rv_path.read_text("utf-8")) if rv_path.is_file() else {}
    ent = stored.get(name) or {"status": "unreviewed", "note": ""}
    ent.setdefault("images", []).append(fname)
    ent["at"] = int(time.time() * 1000)
    stored[name] = ent
    rv_path.write_text(json.dumps(stored, indent=2), "utf-8")
    return {"id": app_id, "name": name, "file": fname, "images": ent["images"]}


def review_image_bytes(app_id: str, fname: str):
    cfg, folder = _linked_folder(app_id)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", fname or "") or ".." in fname:
        raise ValueError("Bad file name.")
    p = folder / "wireframes" / "review-images" / fname
    if not p.is_file():
        raise ValueError("No such image.")
    ext = p.suffix.lower().lstrip(".")
    return p.read_bytes(), {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}.get(ext, "application/octet-stream")


# ---- Authorized device layouts: each device's layout is drawn once (AI cost) and saved as its own page ----
DEFAULT_DEVICES = [
    {"id": "galaxy-s25", "label": "Samsung Galaxy S25", "w": 360, "h": 780},
    {"id": "galaxy-s25-ultra", "label": "Samsung Galaxy S25 Ultra", "w": 412, "h": 891},
    {"id": "fold8-cover-portrait", "label": "Galaxy Z Fold8 Cover Portrait", "w": 416, "h": 657},
    {"id": "fold8-cover-landscape", "label": "Galaxy Z Fold8 Cover Landscape", "w": 657, "h": 416},
    {"id": "fold8-inner-portrait", "label": "Galaxy Z Fold8 Inner Portrait", "w": 880, "h": 1166},
    {"id": "fold8-inner-landscape", "label": "Galaxy Z Fold8 Inner Landscape", "w": 1166, "h": 880},
]


def _native_size(cfg: dict, folder: Path):
    spec_p = folder / "wireframes" / "scan-wireframe.json"
    if spec_p.is_file():
        try:
            sc = (json.loads(spec_p.read_text("utf-8")).get("screens") or [{}])[0]
            return int(sc.get("width") or 1280), int(sc.get("height") or 720)
        except Exception:
            pass
    return 1280, 720


def devices_get(app_id: str) -> dict:
    """Devices this app may preview, and whether each one's layout already exists in the wireframe."""
    from repo_scan import Engine
    cfg, folder = _linked_folder(app_id)
    nw, nh = _native_size(cfg, folder)
    devs = [{"id": "native", "label": f"Native ({nw}×{nh})", "w": nw, "h": nh, "page": "Scan · Screens"}]
    for dv in (cfg.get("devices") or DEFAULT_DEVICES):
        devs.append({**dv, "page": f"Scan · Screens · {dv['label']}"})
    req_p = folder / "wireframes" / "device-requests.json"
    reqs = json.loads(req_p.read_text("utf-8")) if req_p.is_file() else {}
    pages = {}
    try:
        port = int(cfg.get("mcpPort") or 0)
        eng = Engine(port)
        from repo_scan import resolve_doc
        doc = resolve_doc(port, str(folder / "wireframes" / f"{cfg.get('slug') or app_id}-complete-wireframe.figcraft"), eng)
        pages = {p["name"]: int(p["id"]) for p in eng.cmd(doc, "page.list")}
    except Exception:
        pass
    for dv in devs:
        dv["pageId"] = pages.get(dv["page"])
        dv["status"] = "ready" if dv["pageId"] else ("queued" if dv["id"] in reqs else "not-generated")
    return {"id": app_id, "devices": devs}


def device_request(app_id: str, device_id: str) -> dict:
    """Queue a layout for an authorized device (drawn once by the AI, then saved as its own page)."""
    cfg, folder = _linked_folder(app_id)
    allowed = {d["id"]: d for d in (cfg.get("devices") or DEFAULT_DEVICES)}
    if device_id not in allowed:
        raise ValueError("That device is not authorized for this app.")
    req_p = folder / "wireframes" / "device-requests.json"
    reqs = json.loads(req_p.read_text("utf-8")) if req_p.is_file() else {}
    reqs[device_id] = {**allowed[device_id], "requestedAt": int(time.time() * 1000), "status": "queued"}
    req_p.write_text(json.dumps(reqs, indent=2), "utf-8")
    return {"id": app_id, "device": device_id, "status": "queued",
            "note": f"{allowed[device_id]['label']} layout queued. It is drawn once and saved; ask the AI to generate queued device layouts."}


# ---- Integrate AI: per-app provider + key (Gemini or Claude). Keys stay on the server and are never sent back. ----
AI_PROVIDERS = {"gemini": "Gemini", "claude": "Claude"}
_AI_KEYS = Path(__file__).with_name(".ai-keys.json")


def _ai_load() -> dict:
    try:
        return json.loads(_AI_KEYS.read_text("utf-8"))
    except Exception:
        return {}


def ai_config_get(app_id: str) -> dict:
    c = _ai_load().get(app_id or "_default") or {}
    prov = c.get("provider") if c.get("provider") in AI_PROVIDERS else "gemini"
    key = c.get("key") or ""
    return {"id": app_id, "provider": prov, "label": AI_PROVIDERS[prov], "hasKey": bool(key),
            "keyHint": ("…" + key[-4:]) if len(key) >= 8 else "", "providers": AI_PROVIDERS}


def ai_config_set(app_id: str, provider: str, key: str | None) -> dict:
    if provider not in AI_PROVIDERS:
        raise ValueError("Only Gemini and Claude are allowed for now.")
    key = (key or "").strip()
    if key and provider == "claude" and not key.startswith("sk-ant-"):
        raise ValueError("That doesn't look like a Claude key (it should start with sk-ant-).")
    if key and provider == "gemini" and not key.startswith("AIza"):
        raise ValueError("That doesn't look like a Gemini key (it should start with AIza).")
    allc = _ai_load()
    cur = allc.get(app_id or "_default") or {}
    keep = cur.get("key") if (not key and cur.get("provider") == provider) else ""
    allc[app_id or "_default"] = {"provider": provider, "key": key or keep, "updatedAt": int(time.time() * 1000)}
    import os
    fd = os.open(str(_AI_KEYS), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(allc, f, indent=2)
    os.chmod(_AI_KEYS, 0o600)
    return ai_config_get(app_id)


# ---- Toolchain installs offered by the stack check (each runs as its own systemd job, logged) ----
INSTALL_ACTIONS = {
    # Node: installs the newest release of the required major next to the system Node (/usr/local/bin wins on PATH;
    # services that pin /usr/bin/node keep their version).
    "node": {"label": "Install newer Node.js", "cmd": lambda folder, need: ["bash", "-lc",
             f"set -e; command -v n >/dev/null || npm install -g n; n {(need.split('.')[0] or 'lts') if need else 'lts'}; hash -r; /usr/local/bin/node -v"]},
    "deps": {"label": "Install dependencies", "cmd": lambda folder, need: ["bash", "-lc",
             f"set -e; cd '{folder}'; if [ -f bun.lockb ] || [ -f bun.lock ]; then bun install; elif [ -f yarn.lock ]; then yarn install; "
             f"elif [ -f pnpm-lock.yaml ]; then pnpm install; else npm install; fi"]},
    "pm-bun": {"label": "Install bun", "cmd": lambda folder, need: ["bash", "-lc", "npm install -g bun && bun --version"]},
    "pm-yarn": {"label": "Install yarn", "cmd": lambda folder, need: ["bash", "-lc", "npm install -g yarn && yarn --version"]},
    "pm-pnpm": {"label": "Install pnpm", "cmd": lambda folder, need: ["bash", "-lc", "npm install -g pnpm && pnpm --version"]},
}


def _install_state(folder: Path) -> Path:
    return folder / "wireframes" / "toolchain-install.json"


def install_start(app_id: str, action: str) -> dict:
    import subprocess
    from repo_scan import detect_stack
    cfg, folder = _linked_folder(app_id)
    if action not in INSTALL_ACTIONS:
        raise ValueError("Unknown install action.")
    st_p = _install_state(folder)
    st = json.loads(st_p.read_text("utf-8")) if st_p.is_file() else {}
    cur = st.get(action) or {}
    if cur.get("state") == "running" and subprocess.run(["systemctl", "is-active", "--quiet", cur.get("unit", "")]).returncode == 0:
        raise ValueError("That install is already running.")
    need = ""
    for c in detect_stack(str(folder)).get("compat") or []:
        if c.get("install") == action:
            need = str(c.get("required") or "")
    unit = f"app-install-{app_id}-{action}-{int(time.time())}"
    log = folder / "wireframes" / f"toolchain-{action}.log"
    (folder / "wireframes").mkdir(exist_ok=True)
    subprocess.run(["systemd-run", "--collect", "--quiet", f"--unit={unit}", f"--working-directory={folder}",
                    "-p", f"StandardOutput=file:{log}", "-p", f"StandardError=file:{log}",
                    *INSTALL_ACTIONS[action]["cmd"](str(folder), need)], check=True, timeout=30)
    st[action] = {"state": "running", "unit": unit, "log": str(log), "startedAt": int(time.time() * 1000)}
    st_p.write_text(json.dumps(st, indent=1), "utf-8")
    return {"id": app_id, "action": action, **st[action]}


def install_status(app_id: str) -> dict:
    import subprocess
    cfg, folder = _linked_folder(app_id)
    st_p = _install_state(folder)
    st = json.loads(st_p.read_text("utf-8")) if st_p.is_file() else {}
    changed = False
    for a, j in st.items():
        if j.get("state") == "running" and subprocess.run(["systemctl", "is-active", "--quiet", j.get("unit", "")]).returncode != 0:
            res = subprocess.run(["systemctl", "show", j["unit"], "-p", "Result", "--value"], capture_output=True, text=True).stdout.strip()
            j["state"] = "failed" if res and res != "success" else "done"
            changed = True
        try:
            j["tail"] = Path(j["log"]).read_text("utf-8", errors="replace")[-1200:]
        except Exception:
            j["tail"] = ""
    if changed:
        st_p.write_text(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "tail"} for k, v in st.items()}, indent=1), "utf-8")
    return {"id": app_id, "installs": st}
