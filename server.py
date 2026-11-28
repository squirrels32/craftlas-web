#!/usr/bin/env python3
"""
FigCraft Persistent MCP Server (Streamable HTTP on 127.0.0.1:8788)
& Read-Only Public Wireframe Download Server (HTTPS :8789 / HTTP :8790).
"""
import hashlib
import html
import http.server
import json
import mimetypes
import os
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

FIGCRAFT_CLI = "/usr/local/bin/figcraft-cli"
MCP_HOST = "127.0.0.1"
MCP_PORT = 8788

DOWNLOAD_DIR = Path("/root/output/figcraft").resolve()
HTTPS_PORT = 8789
HTTP_PORT = 8790
TLS_CERT = "/etc/letsencrypt/live/aminra.xyz/fullchain.pem"
TLS_KEY = "/etc/letsencrypt/live/aminra.xyz/privkey.pem"


class PersistentFigCraftEngine:
    """Manages a persistent `figcraft-cli mcp` subprocess and serializes JSON-RPC calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._initialized = False
        self._session_id = "figcraft-persistent-session-1"
        self._ensure_started()

    def _ensure_started(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        self._proc = subprocess.Popen(
            [FIGCRAFT_CLI, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=str(DOWNLOAD_DIR),
        )
        # Drain stderr asynchronously so pipe never blocks
        threading.Thread(target=self._drain_stderr, args=(self._proc,), daemon=True).start()
        # Perform initial handshake for persistent engine readiness
        init_req = {
            "jsonrpc": "2.0",
            "id": "__boot_init__",
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "figcraft-http-daemon", "version": "0.18.1"},
            },
        }
        self._proc.stdin.write(json.dumps(init_req) + "\n")
        self._proc.stdin.flush()
        _ = self._proc.stdout.readline()
        self._proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self._proc.stdin.flush()
        self._initialized = True

    @staticmethod
    def _drain_stderr(proc: subprocess.Popen) -> None:
        try:
            assert proc.stderr is not None
            for line in proc.stderr:
                sys.stderr.write(f"[figcraft-cli] {line}")
        except Exception:
            pass

    def rpc(self, payload):
        with self._lock:
            self._ensure_started()
            assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None

            def dispatch_one(msg: dict):
                method = msg.get("method", "")
                msg_id = msg.get("id")
                # Reply directly to repeated MCP client initialize handshakes on the persistent session
                if method == "initialize" and msg_id is not None:
                    proto = msg.get("params", {}).get("protocolVersion", "2025-03-26")
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {
                            "protocolVersion": proto,
                            "capabilities": {"tools": {"listChanged": False}},
                            "serverInfo": {"name": "figcraft", "version": "0.18.1"},
                        },
                    }
                if msg_id is None:
                    # Notification (no response frame emitted by stdio server)
                    self._proc.stdin.write(json.dumps(msg) + "\n")
                    self._proc.stdin.flush()
                    return None
                self._proc.stdin.write(json.dumps(msg) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
                if not line:
                    self._proc = None
                    raise RuntimeError("figcraft-cli mcp closed stdout unexpectedly")
                return json.loads(line)

            if isinstance(payload, list):
                results = []
                for item in payload:
                    res = dispatch_one(item)
                    if res is not None:
                        results.append(res)
                return results if results else None
            elif isinstance(payload, dict):
                return dispatch_one(payload)
            else:
                raise ValueError("Invalid JSON-RPC payload")


ENGINE = PersistentFigCraftEngine()


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class MCPRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[mcp-http] {self.address_string()} - {fmt % args}\n")

    def _send_json(self, status: int, obj) -> None:
        body = json.dumps(obj).encode("utf-8") if obj is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Mcp-Session-Id", ENGINE._session_id)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/health", "/"):
            self._send_json(
                200,
                {
                    "status": "ok",
                    "server": "figcraft-mcp",
                    "version": "0.18.1",
                    "transport": "streamable-http",
                    "endpoint": f"http://{MCP_HOST}:{MCP_PORT}/mcp",
                    "pid": ENGINE._proc.pid if ENGINE._proc else None,
                },
            )
            return
        if parsed.path == "/mcp":
            # Streamable HTTP spec: return 405 if server doesn't push unsolicited SSE stream on GET
            self.send_response(405)
            self.send_header("Allow", "POST, DELETE")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(404, {"error": "Not found"})

    def do_DELETE(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/mcp":
            self._send_json(404, {"error": "Use POST /mcp"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            response = ENGINE.rpc(payload)
            if response is None:
                self.send_response(202)
                self.send_header("Mcp-Session-Id", ENGINE._session_id)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._send_json(200, response)
        except Exception as exc:
            self._send_json(
                500,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(exc)}},
            )


class DownloadRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[download] {self.address_string()} - {fmt % args}\n")

    def _serve_index(self) -> None:
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(
            [p for p in DOWNLOAD_DIR.iterdir() if p.is_file() and not p.name.startswith(".")],
            key=lambda p: (0 if p.suffix == ".figcraft" else (1 if p.suffix == ".pdf" else 2), p.name),
        )
        rows = []
        previews = []
        for f in files:
            size_kb = f.stat().st_size / 1024.0
            size_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb / 1024.0:.2f} MB"
            sha = hashlib.sha256(f.read_bytes()).hexdigest()[:16]
            href = f"/download/{urllib.parse.quote(f.name)}"
            badge = "FIGCRAFT SOURCE" if f.suffix == ".figcraft" else f.suffix.upper().lstrip(".")
            rows.append(
                f"""<div class="file-card">
                  <div>
                    <span class="badge">{html.escape(badge)}</span>
                    <div class="fname">{html.escape(f.name)}</div>
                    <div class="meta">{size_str} &middot; SHA-256: <code>{sha}&hellip;</code></div>
                  </div>
                  <a class="btn" href="{href}">Download</a>
                </div>"""
            )
            if f.suffix == ".png":
                previews.append(
                    f"""<div class="preview-card">
                      <div class="pname">{html.escape(f.name)}</div>
                      <a href="{href}?inline=1" target="_blank"><img src="{href}?inline=1" alt="{html.escape(f.name)}" loading="lazy"/></a>
                    </div>"""
                )

        page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Relofy — FigCraft Wireframes</title>
  <style>
    body {{ margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #1e2228; color: #f4f4f6; padding: 32px 20px; }}
    .wrap {{ max-width: 960px; margin: 0 auto; }}
    h1 {{ color: #ffd33d; margin: 0 0 6px; font-size: 28px; }}
    p.sub {{ color: #9e9eaa; margin: 0 0 24px; }}
    .file-card {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; background: #25292e; border: 1px solid #3e454f; border-radius: 14px; padding: 16px 20px; margin-bottom: 12px; }}
    .badge {{ display: inline-block; font-size: 11px; font-weight: 700; color: #1e2228; background: #ffd33d; border-radius: 999px; padding: 2px 8px; margin-bottom: 6px; }}
    .fname {{ font-size: 16px; font-weight: 700; color: #fff; }}
    .meta {{ font-size: 12px; color: #9e9eaa; margin-top: 4px; }}
    .btn {{ background: #ffd33d; color: #1a1c1f; text-decoration: none; font-weight: 700; padding: 10px 20px; border-radius: 999px; white-space: nowrap; }}
    h2 {{ color: #fff; font-size: 18px; margin: 32px 0 14px; }}
    .preview-card {{ background: #25292e; border: 1px solid #3e454f; border-radius: 14px; padding: 14px; margin-bottom: 18px; }}
    .pname {{ font-size: 13px; color: #ffd33d; font-weight: 600; margin-bottom: 10px; }}
    .preview-card img {{ width: 100%; height: auto; border-radius: 8px; display: block; }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Relofy Application Wireframes (FigCraft)</h1>
    <p class="sub">Generated via FigCraft v0.18.1 MCP Server &middot; Native <code>.figcraft</code> archive + PDF &amp; PNG exports</p>
    {''.join(rows) if rows else '<p>No files generated yet.</p>'}
    {'<h2>Canvas Page Previews</h2>' + ''.join(previews) if previews else ''}
  </div>
</body>
</html>""".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(page)

    def _handle_get_or_head(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path in ("/", "/index.html", "/download", "/download/"):
            self._serve_index()
            return
        rel = parsed.path
        if rel.startswith("/download/"):
            rel = rel[len("/download/"):]
        else:
            rel = rel.lstrip("/")
        fname = os.path.basename(urllib.parse.unquote(rel))
        target = (DOWNLOAD_DIR / fname).resolve()
        if not fname or target.parent != DOWNLOAD_DIR or not target.is_file():
            msg = b"File not found"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(msg)
            return

        data = target.read_bytes()
        if target.suffix == ".figcraft":
            ctype = "application/octet-stream"
        else:
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"

        inline = qs.get("inline", ["0"])[0] == "1" and target.suffix in (".png", ".pdf", ".svg", ".jpg", ".webp")
        disp = "inline" if inline else f'attachment; filename="{target.name}"'

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", disp)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self) -> None:
        self._handle_get_or_head()

    def do_HEAD(self) -> None:
        self._handle_get_or_head()


def main() -> None:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    mcp_srv = ThreadedHTTPServer((MCP_HOST, MCP_PORT), MCPRequestHandler)
    threading.Thread(target=mcp_srv.serve_forever, daemon=True).start()
    sys.stderr.write(f"[figcraft-daemon] MCP Streamable HTTP listening on http://{MCP_HOST}:{MCP_PORT}/mcp\n")

    http_srv = ThreadedHTTPServer(("0.0.0.0", HTTP_PORT), DownloadRequestHandler)
    threading.Thread(target=http_srv.serve_forever, daemon=True).start()
    sys.stderr.write(f"[figcraft-daemon] Download HTTP server listening on http://0.0.0.0:{HTTP_PORT}/\n")

    if os.path.exists(TLS_CERT) and os.path.exists(TLS_KEY):
        https_srv = ThreadedHTTPServer(("0.0.0.0", HTTPS_PORT), DownloadRequestHandler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=TLS_CERT, keyfile=TLS_KEY)
        https_srv.socket = ctx.wrap_socket(https_srv.socket, server_side=True)
        threading.Thread(target=https_srv.serve_forever, daemon=True).start()
        sys.stderr.write(f"[figcraft-daemon] Download HTTPS server listening on https://0.0.0.0:{HTTPS_PORT}/\n")

    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
