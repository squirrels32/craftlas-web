#!/usr/bin/env python3
"""
Central Studio proxy (Play bundles/renders for every app Studio) + the Studio of the app named by the
"proxyAppId" setting in apps_manifest.json (default: the first pinned app).
  - HTTPS: https://<hostDomain>:<proxyHttpsPort>/   - HTTP: http://<hostIp>:<proxyHttpPort>/
Attached to the shared MCP engine (setting server.engineMcpUrl).
Shares the Fold 8 Multi-Touch + Component Isolation + Zero-Clutter HUD UI with
`app_wireframe_runtime.py` while keeping the shared engine untouched.
"""
import base64
import html
import http.server
import json
import os
import socketserver
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_wireframe_runtime import (  # noqa: E402
    MANIFEST_PATH,
    TREE_INSPECT_FIELDS,
    UI_BUILD_VERSION,
    build_studio_html,
    compute_render_bounds,
    get_shared_viewport_epoch,
    handle_console_http_route,
    handle_gemini_http_route,
    resolve_effective_viewport,
)

from host_config import ENGINE_MCP_URL as MCP_URL, OUTPUT_DIR, PROXY_HTTPS_PORT, PROXY_HTTP_PORT  # noqa: E402
_ENGINE_PORT = int(MCP_URL.rsplit(":", 1)[1].split("/")[0])
DOC_TARGET_SUBSTR = "Complete Application Wireframes"
EVENTS_LOG = Path("/tmp/figcraft_live_events.json")
FRAME_INDEX_PATH = OUTPUT_DIR / "frame-index.json"
from host_config import TLS_CERT, TLS_KEY, HOST_DOMAIN, HOST_IP  # noqa: E402
HTTPS_PORT = int(os.environ.get("FIGCRAFT_LIVE_HTTPS_PORT") or PROXY_HTTPS_PORT)
HTTP_PORT = int(os.environ.get("FIGCRAFT_LIVE_HTTP_PORT", "8082"))

_rpc_lock = threading.Lock()
_req_id = 1000

_state_cache: dict | None = None
_state_cache_ts: float = 0.0
_cached_png: bytes = b""
_cached_png_rev: str = ""
_iso_png_cache: dict[str, bytes] = {}
_cached_bounds: dict = {"minX": 0, "minY": 0, "width": 1, "height": 1}


def load_proxy_cfg() -> dict:
    """The app this proxy also hosts a Studio for: setting "proxyAppId", else the first pinned app, else the first app."""
    try:
        manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
        apps = manifest.get("apps") or {}
        cfg = apps.get(manifest.get("proxyAppId") or "") or next((a for a in apps.values() if a.get("pinned")), None) \
            or next(iter(apps.values()), None)
        if cfg:
            return cfg
    except Exception:
        pass
    return {"id": "", "slug": "studio", "displayName": "Studio", "documentName": "Complete Application Wireframes",
            "collabPort": 47900, "frameworkLabel": "Application Wireframes", "directory": str(Path.home())}


_PCFG = load_proxy_cfg()
_PDIR = str(_PCFG.get("directory") or Path.home())
TRANSITIONS_MD_PATH = Path(_PDIR) / "wireframes" / "TRANSITIONS.md"
PROJECT_FIGCRAFT = Path(_PDIR) / "wireframes" / f"{_PCFG.get('slug') or 'studio'}-complete-wireframe.figcraft"
PUBLIC_FIGCRAFT = OUTPUT_DIR / f"{_PCFG.get('slug') or 'studio'}-complete-wireframe.figcraft"


STUDIO_HTML_BYTES = build_studio_html(load_proxy_cfg()).encode("utf-8")


def mcp_call(name: str, arguments: dict | None = None):
    global _req_id
    with _rpc_lock:
        _req_id += 1
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": _req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }).encode("utf-8")
        req = urllib.request.Request(
            MCP_URL,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(str(payload["error"]))
        return payload["result"]


def mcp_json(name: str, arguments: dict | None = None):
    res = mcp_call(name, arguments)
    for item in res.get("content", []):
        if item.get("type") == "text":
            return json.loads(item["text"])
    return {}


def find_target_doc_id() -> int | None:
    """The proxy app's document in the shared engine; reopens its .figcraft if the engine restarted without it."""
    want = str(_PCFG.get("documentName") or DOC_TARGET_SUBSTR)
    docs = mcp_json("run_command", {"command": "doc.list", "params": {}}) or []
    for d in docs:
        if d.get("name", "") == want or (want == DOC_TARGET_SUBSTR and DOC_TARGET_SUBSTR in d.get("name", "")):
            return d["id"]
    if PROJECT_FIGCRAFT.is_file():
        try:
            mcp_json("open_file", {"path": str(PROJECT_FIGCRAFT)})
            for d in mcp_json("run_command", {"command": "doc.list", "params": {}}) or []:
                if d.get("name", "") == want:
                    return d["id"]
        except Exception:
            pass
    for d in docs:
        if DOC_TARGET_SUBSTR in d.get("name", ""):
            return d["id"]
    return docs[-1]["id"] if docs else None


def load_frame_index() -> dict:
    if FRAME_INDEX_PATH.exists():
        try:
            return json.loads(FRAME_INDEX_PATH.read_text("utf-8"))
        except Exception:
            return {}
    return {}


def resolve_transitions_for_node(doc_id: int, node: dict | None, frame_index: dict) -> list[dict]:
    if not node:
        return []
    out = []
    for inter in node.get("interactions") or []:
        trig = (inter.get("trigger") or {}).get("type", "onClick")
        for act in inter.get("actions") or []:
            atype = act.get("type", "navigate")
            dest_id = act.get("dest")
            target_info = frame_index.get(str(dest_id)) if dest_id else None
            if dest_id and not target_info:
                try:
                    dn = mcp_json("get_node", {"document": doc_id, "id": dest_id, "depth": 0})
                    target_info = {"id": dest_id, "name": dn.get("name", f"#{dest_id}"), "pageId": None, "pageName": ""}
                except Exception:
                    target_info = {"id": dest_id, "name": f"Frame #{dest_id}", "pageId": None, "pageName": ""}
            out.append({
                "trigger": trig,
                "actionType": atype,
                "destId": dest_id,
                "destName": target_info["name"] if target_info else None,
                "destPageId": target_info.get("pageId") if target_info else None,
                "destPageName": target_info.get("pageName") if target_info else None,
            })
    return out


def compute_page_bounds(children: list[dict]) -> dict:
    return compute_render_bounds(children)


def read_live_state(force: bool = False) -> dict:
    global _cached_bounds, _state_cache, _state_cache_ts
    now = time.time()
    if not force and _state_cache is not None and (now - _state_cache_ts) < 1.2:
        return _state_cache

    doc_id = find_target_doc_id()
    if doc_id is None:
        return {"ok": False, "building": False}

    insp = mcp_json(
        "inspect_document",
        {
            "document": doc_id,
            "depth": 14,
            "fields": TREE_INSPECT_FIELDS,
        },
    )

    peers = mcp_json("run_command", {"document": doc_id, "command": "collab.peers", "params": {}})
    pages_cmd = mcp_json("run_command", {"document": doc_id, "command": "page.list", "params": {}})

    active_page_id = insp.get("currentPage")
    active_page_tree = next((p for p in insp.get("pages", []) if p.get("id") == active_page_id), {})
    page_bounds = compute_page_bounds(active_page_tree.get("children", []))
    _cached_bounds = page_bounds

    selection_ids = insp.get("selection") or []
    selected_node = None
    selected_code = None
    selected_transitions = []
    frame_index = load_frame_index()
    if selection_ids:
        try:
            selected_node = mcp_json("get_node", {"document": doc_id, "id": selection_ids[0], "depth": 4, "fields": TREE_INSPECT_FIELDS})
            selected_transitions = resolve_transitions_for_node(doc_id, selected_node, frame_index)
            code_res = mcp_json(
                "run_command",
                {"document": doc_id, "command": "inspect.code", "params": {"id": selection_ids[0], "language": "react"}},
            )
            selected_code = code_res.get("code")
        except Exception:
            pass

    events = []
    if EVENTS_LOG.exists():
        try:
            events = json.loads(EVENTS_LOG.read_text("utf-8"))[-25:]
        except Exception:
            events = []

    undo_list = insp.get("history", {}).get("undo", [])
    vp_ep = get_shared_viewport_epoch(_ENGINE_PORT)
    rev_token = f"{doc_id}:{active_page_id}:{len(undo_list)}_v{vp_ep}:{selection_ids[0] if selection_ids else 0}"
    page_children = active_page_tree.get("children", [])

    st = {
        "ok": True,
        "building": False,
        "appId": _PCFG.get("id") or "",
        "displayName": _PCFG.get("displayName") or "Studio",
        "documentId": doc_id,
        "documentName": insp.get("name") or _PCFG.get("documentName") or "Complete Application Wireframes",
        "currentPage": active_page_id,
        "pages": pages_cmd,
        "pageTree": page_children,
        "pageBounds": page_bounds,
        "activeViewport": resolve_effective_viewport(_ENGINE_PORT, page_children),
        "selection": selection_ids,
        "selectedNode": selected_node,
        "selectedTransitions": selected_transitions,
        "selectedCode": selected_code,
        "undoCount": len(undo_list),
        "collab": {
            "status": peers.get("status"),
            "address": peers.get("address") or f"{HOST_IP}:{_PCFG.get('collabPort') or 47900}",
            "editCode": (peers.get("share") or {}).get("editCode") or peers.get("code"),
            "viewCode": (peers.get("share") or {}).get("viewCode"),
            "editLink": (peers.get("share") or {}).get("editLink") or peers.get("link"),
            "viewLink": (peers.get("share") or {}).get("viewLink"),
            "wsUrl": peers.get("url"),
            "chat": peers.get("chat") or "",
            "peersCount": len(peers.get("peers") or []),
        },
        "events": list(reversed(events)),
        "rev": rev_token,
        "uiVer": UI_BUILD_VERSION,
    }
    _state_cache = st
    _state_cache_ts = time.time()
    return st


def render_live_png(rev_hint: str, isolate_id: int = 0) -> bytes:
    global _cached_png, _cached_png_rev
    render_key = ":".join(rev_hint.split(":")[:3]) if rev_hint else ""
    doc_id = find_target_doc_id()
    if doc_id is None:
        return b""

    if isolate_id > 0:
        iso_key = f"{render_key}:iso:{isolate_id}"
        if render_key and iso_key in _iso_png_cache:
            return _iso_png_cache[iso_key]
        res = mcp_call("screenshot", {"document": doc_id, "ids": [isolate_id], "maxSize": 4096, "scale": 3})
        for item in res.get("content", []):
            if item.get("type") == "image" and item.get("data"):
                png = base64.b64decode(item["data"])
                if len(_iso_png_cache) >= 36:
                    oldest = next(iter(_iso_png_cache))
                    _iso_png_cache.pop(oldest, None)
                if render_key:
                    _iso_png_cache[iso_key] = png
                return png
        return b""

    if render_key and render_key == _cached_png_rev and _cached_png:
        return _cached_png
    res = mcp_call("screenshot", {"document": doc_id, "maxSize": 4096, "scale": 2})
    for item in res.get("content", []):
        if item.get("type") == "image" and item.get("data"):
            png = base64.b64decode(item["data"])
            _cached_png = png
            _cached_png_rev = render_key
            return png
    return _cached_png


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LiveViewerHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if content_type.startswith("text/html"):
            self.send_header("Accept-CH", "Sec-CH-UA-Model, Sec-CH-UA-Platform, Sec-CH-UA-Form-Factors, Sec-CH-UA-Mobile")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if handle_console_http_route(self, "OPTIONS", parsed, qs, _PDIR):
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if handle_gemini_http_route(self, "GET", parsed, qs, render_live_png):
            return
        if handle_console_http_route(self, "GET", parsed, qs, _PDIR):
            return
        if parsed.path in ("/", "/index.html"):
            self._send_bytes(200, "text/html; charset=utf-8", build_studio_html(load_proxy_cfg()).encode("utf-8"))
            return
        if parsed.path == "/transitions":
            md = TRANSITIONS_MD_PATH.read_text("utf-8") if TRANSITIONS_MD_PATH.exists() else "# Transitions Guide"
            page = (
                "<!doctype html><html><head><meta charset='utf-8'/><title>Transitions Guide</title>"
                "<style>body{background:#12151a;color:#e8eaed;font-family:Inter,system-ui,sans-serif;max-width:1080px;margin:0 auto;padding:32px;line-height:1.55}"
                "pre{background:#1b2029;border:1px solid #2e3646;padding:18px;border-radius:10px;white-space:pre-wrap;font-size:13px}</style></head>"
                f"<body><h2 style='color:#ffd33d;margin-top:0'>Complete Screen &amp; Button Transitions Reference</h2><pre>{html.escape(md)}</pre></body></html>"
            )
            self._send_bytes(200, "text/html; charset=utf-8", page.encode("utf-8"))
            return
        if parsed.path == "/api/state":
            try:
                force = qs.get("force", ["0"])[0] == "1"
                data = read_live_state(force=force)
                self._send_bytes(200, "application/json; charset=utf-8", json.dumps(data).encode("utf-8"))
            except Exception as exc:
                self._send_bytes(500, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))
            return
        if parsed.path == "/api/node-subtree":
            nid = int(qs.get("id", ["0"])[0])
            doc_id = find_target_doc_id()
            if doc_id is None or nid <= 0:
                self._send_bytes(400, "application/json", b'{"ok":false}')
                return
            try:
                sub = mcp_json(
                    "get_node",
                    {
                        "document": doc_id,
                        "id": nid,
                        "depth": 10,
                        "fields": TREE_INSPECT_FIELDS,
                    },
                )
                self._send_bytes(200, "application/json; charset=utf-8", json.dumps({"ok": True, "node": sub}).encode("utf-8"))
            except Exception as exc:
                self._send_bytes(500, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))
            return
        if parsed.path == "/api/canvas.png":
            rev = qs.get("rev", [""])[0]
            iso_raw = qs.get("isolate", ["0"])[0]
            isolate_id = int(iso_raw) if iso_raw.isdigit() else 0
            try:
                png = render_live_png(rev, isolate_id=isolate_id)
                self._send_bytes(200, "image/png", png)
            except Exception as exc:
                self._send_bytes(500, "text/plain", str(exc).encode("utf-8"))
            return
        self._send_bytes(404, "text/plain", b"Not Found")

    def do_POST(self) -> None:
        global _state_cache_ts, _cached_png_rev
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if handle_gemini_http_route(self, "POST", parsed, qs, render_live_png):
            return
        if handle_console_http_route(self, "POST", parsed, qs, _PDIR):
            if parsed.path in ("/api/viewport/apply", "/api/proto/mutate"):
                _state_cache_ts = 0.0
                _cached_png_rev = ""
                _iso_png_cache.clear()
            return
        doc_id = find_target_doc_id()

        try:
            if parsed.path == "/api/select-page" and doc_id is not None:
                page_id = int(qs.get("id", ["1"])[0])
                mcp_call("run_command", {"document": doc_id, "command": "page.select", "params": {"id": page_id}})
                mcp_call("select", {"document": doc_id, "ids": []})
            elif parsed.path == "/api/select-node" and doc_id is not None:
                node_id = int(qs.get("id", ["0"])[0])
                mcp_call("select", {"document": doc_id, "ids": [node_id] if node_id > 0 else []})
            elif parsed.path == "/api/hit" and doc_id is not None:
                x = float(qs.get("x", ["0"])[0])
                y = float(qs.get("y", ["0"])[0])
                st = read_live_state(force=False)

                def _hit_deepest(nodes: list) -> int | None:
                    for n in reversed(nodes or []):
                        if n.get("visible") is False:
                            continue
                        ab = n.get("absoluteBounds") or {}
                        w, h = ab.get("width", 0), ab.get("height", 0)
                        if w and h and ab["x"] <= x <= ab["x"] + w and ab["y"] <= y <= ab["y"] + h:
                            child_hit = _hit_deepest(n.get("children") or [])
                            return child_hit if child_hit is not None else n.get("id")
                    return None

                hit_id = _hit_deepest(st.get("pageTree") or [])
                mcp_call("select", {"document": doc_id, "ids": [hit_id] if hit_id else []})
            elif parsed.path == "/api/undo" and doc_id is not None:
                mcp_call("undo", {"document": doc_id})
            elif parsed.path == "/api/redo" and doc_id is not None:
                mcp_call("redo", {"document": doc_id})
            elif parsed.path == "/api/save" and doc_id is not None:
                mcp_call("save_file", {"document": doc_id, "path": str(PROJECT_FIGCRAFT)})
                mcp_call("save_file", {"document": doc_id, "path": str(PUBLIC_FIGCRAFT)})
            else:
                self._send_bytes(404, "application/json", b'{"ok":false}')
                return

            _state_cache_ts = 0.0
            self._send_bytes(200, "application/json", b'{"ok":true}')
        except Exception as exc:
            self._send_bytes(500, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))


def main() -> None:
    http_srv = ThreadedHTTPServer(("0.0.0.0", HTTP_PORT), LiveViewerHandler)
    threading.Thread(target=http_srv.serve_forever, daemon=True).start()
    sys.stderr.write(f"[figcraft-live] HTTP listening on http://0.0.0.0:{HTTP_PORT}/\n")

    if os.path.exists(TLS_CERT) and os.path.exists(TLS_KEY):
        https_srv = ThreadedHTTPServer(("0.0.0.0", HTTPS_PORT), LiveViewerHandler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=TLS_CERT, keyfile=TLS_KEY)
        https_srv.socket = ctx.wrap_socket(https_srv.socket, server_side=True)
        threading.Thread(target=https_srv.serve_forever, daemon=True).start()
        sys.stderr.write(f"[figcraft-live] HTTPS listening on https://{HOST_DOMAIN}:{HTTPS_PORT}/\n")

    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
