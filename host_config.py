"""Server identity for Craftlas, from settings — never hard-coded in the code.

Order: environment variables → the local apps manifest (hostDomain / hostIp / downloadHttpsBase / proxy ports) → safe defaults.
"""
import json
import os
import socket
from pathlib import Path

_MAN_PATH = Path(os.environ.get("FIGCRAFT_MANIFEST") or Path(__file__).with_name("apps_manifest.json"))
try:
    _M = json.loads(_MAN_PATH.read_text("utf-8"))
except Exception:
    _M = {}

HOST_DOMAIN = os.environ.get("FIGCRAFT_HOST_DOMAIN") or _M.get("hostDomain") or socket.getfqdn()
HOST_IP = os.environ.get("FIGCRAFT_HOST_IP") or _M.get("hostIp") or "127.0.0.1"
TLS_CERT = os.environ.get("FIGCRAFT_TLS_CERT") or f"/etc/letsencrypt/live/{HOST_DOMAIN}/fullchain.pem"
TLS_KEY = os.environ.get("FIGCRAFT_TLS_KEY") or f"/etc/letsencrypt/live/{HOST_DOMAIN}/privkey.pem"
DOWNLOAD_HTTPS_BASE = (_M.get("downloadHttpsBase") or f"https://{HOST_DOMAIN}:8789/download").rstrip("/")
PROXY_HTTPS_PORT = int(_M.get("proxyHttpsPort") or 8445)
PROXY_HTTP_PORT = int(_M.get("proxyHttpPort") or 8082)

# ---- Paths & integrations (settings "server" block in apps_manifest.json; env vars win) ----
import shutil as _sh
_S = _M.get("server") or {}
_HERE = Path(__file__).resolve().parent
OUTPUT_DIR = Path(os.environ.get("FIGCRAFT_OUTPUT_DIR") or _S.get("outputDir") or (_HERE / "data" / "output"))
WORKSPACE_ROOTS = [str(x) for x in (_S.get("workspaceRoots") or [str(Path.home())])]
FIGCRAFT_CLI = os.environ.get("FIGCRAFT_CLI") or _S.get("cliPath") or _sh.which("figcraft-cli") or "figcraft-cli"
PM2_BIN = _S.get("pm2Path") or _sh.which("pm2") or "pm2"
PM2_HOME = _S.get("pm2Home") or str(Path.home() / ".pm2")
ENGINE_MCP_URL = os.environ.get("FIGCRAFT_ENGINE_MCP") or _S.get("engineMcpUrl") or "http://127.0.0.1:8788/mcp"
# AI backend the Studio forwards chats to (optional): {"url": "http://127.0.0.1:PORT", "envFile": "...", "user": "...", "password": "..."}
AI_BACKEND = _S.get("aiBackend") or {}
CONSOLE_EXTRA_DIRS = _S.get("consoleExtraDirs") or []   # [{"id","label","dir"}] extra folders shown in the console picker
# The Studio's own app id in the manifest (its own wireframe is read-only from inside the Studio).
SELF_APP_ID = os.environ.get("FIGCRAFT_SELF_APP_ID") or _M.get("selfAppId") or "craftlas"
