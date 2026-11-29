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
