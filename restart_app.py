#!/usr/bin/env python3
"""
Per-Application Restart & Staleness Inspector for FigCraft Studio Ecosystem.

Provides:
  1. Real-time restart-required detection across all 7 applications:
     - FigCraft Live Wireframe Studio daemon (`figcraft-wireframe@<app>.service` / `figcraft-live-view`)
     - Paired Application Backend / Web / Preview service (`systemd` / `pm2`)
     - Android APK build & device version metadata (`versionCode`, source-vs-APK staleness, download URL)
  2. Safe per-application restart (`studio`, `service`, or `both`):
     - Always saves `.figcraft` via `POST /save` before restarting any `figcraft-wireframe@` daemon
     - Preserves and re-applies any active custom viewport preset after daemon restart
     - Never restarts protected `figcraft-mcp.service` (`:8788` Relofy collab) unless `confirm_protected=True`

CLI Usage:
  python3 /opt/figcraft-mcp/restart_app.py --status
  python3 /opt/figcraft-mcp/restart_app.py <app_id> [--target studio|service|both]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MANIFEST_PATH = Path(__import__("os").environ.get("FIGCRAFT_MANIFEST") or Path(__file__).with_name("apps_manifest.json"))
RUNTIME_PY_PATH = Path("/opt/figcraft-mcp/app_wireframe_runtime.py")
TV_BUILDERS_PY_PATH = Path("/opt/figcraft-mcp/tv_wireframe_builders.py")
OUTPUT_DIR = Path("/root/output")

APP_RUNTIME_TARGETS = {
    "hextech-shield-tv-dev": {
        "services": [{"manager": "systemd", "unit": "hextech-dev.service", "label": "Hextech Dev Backend (:8766/:8443)", "watchDir": "/root/projects/hextech_tv"}],
        "androidPkg": "com.hextech.shield.iptv.dev",
        "apkCandidates": [
            "/root/output/HextechShieldTV-Dev.apk",
            "/root/projects/hextech-shield-tv-dev/app/build/outputs/apk/release/app-release.apk",
            "/root/projects/hextech-shield-tv-dev/app/build/outputs/apk/debug/app-debug.apk",
        ],
        "versionJson": "/root/output/hextech_shield_dev_version.json",
    },
    "figcraft_android": {
        "services": [{"manager": "pm2", "unit": "figcraft-live-view", "label": "FigCraft Central Proxy (:8445)", "watchDir": "/opt/figcraft-mcp"}],
        "androidPkg": "com.hextech.figcraft",
        "apkCandidates": [
            "/root/output/FigCraftStudio.apk",
            "/root/projects/figcraft_android/FigCraftStudio.apk",
        ],
        "versionJson": "/root/output/figcraft-studio-version.json",
    },
    "orchestrator_android": {
        "services": [{"manager": "systemd", "unit": "service-monitor.service", "label": "Master Orchestrator (:8780)", "watchDir": "/root/service-monitor", "detachedRestart": True}],
        "androidPkg": "com.hextech.orchestrator",
        "apkCandidates": [
            "/root/output/MasterOrchestrator.apk",
            "/root/projects/orchestrator_android/MasterOrchestrator.apk",
            "/root/projects/orchestrator_android/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "flashcards": {
        "services": [{"manager": "systemd", "unit": "flashcards.service", "label": "Flashcards Web App (:8000)", "watchDir": "/root/flashcards"}],
    },
    "hextech_android": {
        "services": [{"manager": "systemd", "unit": "hextech.service", "label": "Hextech Stream Server", "watchDir": "/root/hextech_tv"}],
        "androidPkg": "com.hextech.stream",
        "apkCandidates": [
            "/root/output/HextechStream.apk",
            "/root/projects/hextech_android/HextechStream.apk",
            "/root/projects/hextech_android/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "vsc_ide": {
        "services": [{"manager": "systemd", "unit": "code-server@root.service", "label": "BYOS / Code-Server IDE", "watchDir": "/root/projects/vsc_ide"}],
    },
    "expo-ui": {
        "services": [{"manager": "pm2", "unit": "relofy-android-preview", "label": "Relofy Preview Server", "watchDir": "/root/projects/expo-ui"}],
    },
}


def _read_boot_time_sec() -> float:
    try:
        for ln in Path("/proc/stat").read_text("utf-8").splitlines():
            if ln.startswith("btime "):
                return float(ln.split()[1])
    except Exception:
        pass
    return 0.0


def _pid_start_epoch(pid: int | None) -> float:
    if not pid or pid <= 0:
        return 0.0
    try:
        btime = _read_boot_time_sec()
        clk = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        raw = Path(f"/proc/{int(pid)}/stat").read_text("utf-8")
        idx = raw.rfind(")")
        if idx == -1 or btime <= 0 or clk <= 0:
            return 0.0
        fields = raw[idx + 2:].split()
        start_ticks = float(fields[19])
        return btime + (start_ticks / float(clk))
    except Exception:
        return 0.0


def _latest_source_mtime(root_dir: str, exts: tuple[str, ...], max_depth: int = 5) -> tuple[float, str]:
    best_t = 0.0
    best_p = ""
    base = Path(root_dir)
    if not base.is_dir():
        return 0.0, ""
    skip = {".git", ".gradle", ".kotlin", "build", "node_modules", "__pycache__", "uploads", "wireframes", "data"}

    def _walk(cur: Path, depth: int) -> None:
        nonlocal best_t, best_p
        if depth > max_depth:
            return
        try:
            for entry in os.scandir(cur):
                if entry.name in skip or entry.name.startswith("."):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    _walk(Path(entry.path), depth + 1)
                elif entry.is_file(follow_symlinks=False) and entry.name.lower().endswith(exts):
                    st = entry.stat(follow_symlinks=False)
                    if st.st_mtime > best_t:
                        best_t = st.st_mtime
                        best_p = entry.name
        except Exception:
            pass

    _walk(base, 0)
    return best_t, best_p


def _http_get_json(url: str, timeout: float = 0.85) -> dict | None:
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if 200 <= resp.status < 300:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    return None


def _get_pm2_map() -> dict[str, dict]:
    out: dict[str, dict] = {}
    try:
        proc = subprocess.run(
            ["/usr/local/bin/pm2", "jlist"],
            capture_output=True,
            text=True,
            timeout=4.0,
            env={**os.environ, "PM2_HOME": "/root/.pm2"},
        )
        raw = proc.stdout or ""
        idx = raw.find("[")
        if idx >= 0:
            for item in json.loads(raw[idx:]):
                name = item.get("name")
                env = item.get("pm2_env") or {}
                pid = int(item.get("pid") or 0)
                up_ms = float(env.get("pm_uptime") or 0)
                out[str(name)] = {
                    "online": env.get("status") == "online" and pid > 0,
                    "pid": pid if pid > 0 else None,
                    "startEpoch": (up_ms / 1000.0) if up_ms > 0 else _pid_start_epoch(pid),
                }
    except Exception:
        pass
    return out


def _get_systemd_unit_info(unit: str) -> dict:
    try:
        proc = subprocess.run(
            ["/usr/bin/systemctl", "show", unit, "--property=ActiveState,MainPID", "--no-pager"],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        kv = {}
        for ln in (proc.stdout or "").splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                kv[k.strip()] = v.strip()
        pid = int(kv.get("MainPID") or 0)
        online = kv.get("ActiveState") == "active" and pid > 0
        return {
            "online": online,
            "pid": pid if pid > 0 else None,
            "startEpoch": _pid_start_epoch(pid) if online else 0.0,
        }
    except Exception:
        return {"online": False, "pid": None, "startEpoch": 0.0}


def _read_expected_ui_version() -> str:
    try:
        txt = RUNTIME_PY_PATH.read_text("utf-8")
        m = re.search(r'^UI_BUILD_VERSION\s*=\s*"([^"]+)"', txt, re.MULTILINE)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def _inspect_android_apk_info(app_cfg: dict, extra: dict, dl_https_base: str) -> dict | None:
    pkg = extra.get("androidPkg")
    if not pkg:
        return None
    pdir = Path(app_cfg["directory"])
    build_file = pdir / "app" / "build.gradle.kts"
    if not build_file.exists():
        build_file = pdir / "app" / "build.gradle"

    ver_name = "1.0.0"
    ver_code = 1
    if build_file.exists():
        btxt = build_file.read_text("utf-8")
        mn = re.search(r'versionName\s*=?\s*"([^"]+)"', btxt)
        mc = re.search(r"versionCode\s*=?\s*(\d+)", btxt)
        if mn:
            ver_name = mn.group(1)
        if mc:
            ver_code = int(mc.group(1))

    apk_path: Path | None = None
    apk_mtime = 0.0
    for cand in (extra.get("apkCandidates") or []):
        cp = Path(cand)
        if cp.is_file():
            st = cp.stat()
            if st.st_mtime > apk_mtime:
                apk_mtime = st.st_mtime
                apk_path = cp

    dl_url = None
    vj = extra.get("versionJson")
    if vj and Path(vj).is_file():
        try:
            vdata = json.loads(Path(vj).read_text("utf-8"))
            dl_url = vdata.get("httpsDownloadUrl") or vdata.get("downloadUrl")
            if vdata.get("versionCode"):
                ver_code = max(ver_code, int(vdata["versionCode"]))
            if vdata.get("versionName"):
                ver_name = str(vdata["versionName"])
        except Exception:
            pass
    if not dl_url and apk_path is not None and apk_path.parent == OUTPUT_DIR:
        dl_url = f"{dl_https_base}/{apk_path.name}"

    src_mtime, newest_src = _latest_source_mtime(str(pdir / "app" / "src"), (".kt", ".java", ".xml"))
    rebuild_req = bool(apk_mtime > 0 and src_mtime > (apk_mtime + 3.0))
    return {
        "packageId": pkg,
        "serverVersionName": ver_name,
        "serverVersionCode": ver_code,
        "apkPath": str(apk_path) if apk_path else None,
        "apkMtime": apk_mtime,
        "apkDownloadUrl": dl_url,
        "apkRebuildRequired": rebuild_req,
        "apkRebuildReason": f"App source ({newest_src}) changed since last APK build" if rebuild_req else None,
    }


def get_all_restart_statuses(expected_ui_ver: str | None = None) -> dict:
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    dl_https = manifest.get("downloadHttpsBase") or "https://" + manifest.get("hostDomain", "localhost") + ":8789/download"
    exp_ver = expected_ui_ver or _read_expected_ui_version()
    runtime_mtime = RUNTIME_PY_PATH.stat().st_mtime if RUNTIME_PY_PATH.exists() else 0.0
    pm2_map = _get_pm2_map()

    apps_out: dict[str, dict] = {}
    restart_needed_ids: list[str] = []

    for app_id, cfg in (manifest.get("apps") or {}).items():
        extra = APP_RUNTIME_TARGETS.get(app_id, {})
        mcp_port = int(cfg["mcpPort"])
        http_port = int(cfg["httpPort"])
        https_port = int(cfg["httpsPort"])
        managed_on_demand = bool(cfg.get("managedOnDemand"))

        health = _http_get_json(f"http://127.0.0.1:{mcp_port}/health", timeout=0.65)
        studio_online = bool(health and health.get("status") == "ok")
        studio_pid = int(health.get("pid") or 0) if health else 0
        running_ui_ver = (health or {}).get("runtimeVersion")

        if studio_online and not running_ui_ver:
            st_json = _http_get_json(f"http://127.0.0.1:{http_port}/api/state", timeout=0.75)
            if st_json:
                running_ui_ver = st_json.get("uiVer")

        studio_req_restart = False
        studio_reason = None
        if managed_on_demand and studio_online:
            # Find Python parent daemon PID from systemd so we check Python start time cleanly
            unit_info = _get_systemd_unit_info(cfg["systemdUnit"])
            daemon_start = unit_info.get("startEpoch") or _pid_start_epoch(studio_pid)
            if exp_ver and running_ui_ver != exp_ver:
                studio_req_restart = True
                studio_reason = f"Studio daemon running older engine ({running_ui_ver or 'legacy'} → {exp_ver})"
            elif daemon_start > 0 and runtime_mtime > (daemon_start + 3.0):
                studio_req_restart = True
                studio_reason = "app_wireframe_runtime.py updated since Studio daemon started"
        elif app_id == "expo-ui":
            viewer_info = pm2_map.get("figcraft-live-view") or {}
            studio_online = studio_online and bool(viewer_info.get("online"))
            v_start = float(viewer_info.get("startEpoch") or 0.0)
            if viewer_info.get("online") and v_start > 0 and runtime_mtime > (v_start + 3.0):
                studio_req_restart = True
                studio_reason = "Live viewer runtime updated since figcraft-live-view started"

        svc_statuses = []
        service_req_restart = False
        service_reason = None
        for svc in (extra.get("services") or []):
            mgr = svc["manager"]
            unit = svc["unit"]
            info = pm2_map.get(unit, {"online": False, "pid": None, "startEpoch": 0.0}) if mgr == "pm2" else _get_systemd_unit_info(unit)
            s_req = False
            s_rsn = None
            if info.get("online") and info.get("startEpoch", 0) > 0 and svc.get("watchDir"):
                src_t, newest_f = _latest_source_mtime(svc["watchDir"], (".py", ".js", ".ts", ".tsx"))
                if src_t > (info["startEpoch"] + 3.0):
                    s_req = True
                    s_rsn = f"{svc['label']} code ({newest_f}) modified since start"
                    service_req_restart = True
                    service_reason = s_rsn
            svc_statuses.append({
                "manager": mgr,
                "unit": unit,
                "label": svc["label"],
                "online": bool(info.get("online")),
                "pid": info.get("pid"),
                "requiresRestart": s_req,
                "reason": s_rsn,
            })

        apk_info = _inspect_android_apk_info(cfg, extra, dl_https)
        apk_rebuild_req = bool(apk_info and apk_info.get("apkRebuildRequired"))

        any_req = studio_req_restart or service_req_restart or apk_rebuild_req
        if any_req:
            restart_needed_ids.append(app_id)

        reasons = [r for r in (studio_reason, service_reason, apk_info.get("apkRebuildReason") if apk_info else None) if r]

        apps_out[app_id] = {
            "id": app_id,
            "displayName": cfg["displayName"],
            "httpsPort": https_port,
            "httpPort": http_port,
            "mcpPort": mcp_port,
            "studioHttpsUrl": f"https://{manifest.get('hostDomain', 'localhost')}:{https_port}/",
            "studioHttpUrl": f"http://{manifest.get('hostIp', '127.0.0.1')}:{http_port}/",
            "studioOnline": studio_online,
            "runningUiVer": running_ui_ver,
            "expectedUiVer": exp_ver,
            "studioRequiresRestart": studio_req_restart,
            "studioRestartReason": studio_reason,
            "serviceRequiresRestart": service_req_restart,
            "serviceRestartReason": service_reason,
            "services": svc_statuses,
            "apk": apk_info,
            "requiresRestart": any_req,
            "reasons": reasons,
        }

    return {
        "ok": True,
        "expectedUiVer": exp_ver,
        "restartRequiredIds": restart_needed_ids,
        "apps": apps_out,
    }


def _wait_mcp_health(mcp_port: int, timeout_sec: float = 9.5) -> dict | None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        h = _http_get_json(f"http://127.0.0.1:{mcp_port}/health", timeout=0.6)
        if h and h.get("status") == "ok":
            return h
        time.sleep(0.25)
    return None


def restart_application(app_id: str, target: str = "both", confirm_protected: bool = False) -> dict:
    if app_id == "hextech-shield-tv":
        app_id = "hextech-shield-tv-dev"
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    apps = manifest.get("apps") or {}
    if app_id not in apps:
        raise ValueError(f"Unknown application id: {app_id}")

    cfg = apps[app_id]
    extra = APP_RUNTIME_TARGETS.get(app_id, {})
    target = (target or "both").lower().strip()
    restarted: list[str] = []
    warnings: list[str] = []
    self_restart_unit: str | None = None

    mcp_port = int(cfg["mcpPort"])
    http_port = int(cfg["httpPort"])

    # 1. Restart Studio Daemon / Viewer
    if target in ("studio", "both", "auto"):
        if cfg.get("managedOnDemand"):
            # Preserve active viewport preset if one was applied
            prior_vp = None
            st_before = _http_get_json(f"http://127.0.0.1:{http_port}/api/state", timeout=0.8)
            if st_before and isinstance(st_before.get("activeViewport"), dict):
                prior_vp = st_before["activeViewport"]

            # Save .figcraft cleanly before restarting
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{mcp_port}/save", data=b"{}", method="POST")
                urllib.request.urlopen(req, timeout=4.0).read()
            except Exception:
                pass

            # A studio asked to restart its own unit cannot run `systemctl restart` inline: systemd
            # SIGTERMs the whole cgroup (including that child systemctl) and the request dies mid-flight.
            # Defer it to a transient timer outside the cgroup, after the reply has been sent.
            if _get_systemd_unit_info(cfg["systemdUnit"]).get("pid") == os.getpid():
                self_restart_unit = cfg["systemdUnit"]
            else:
                subprocess.run(["/usr/bin/systemctl", "restart", cfg["systemdUnit"]], check=True, timeout=18.0)
                h = _wait_mcp_health(mcp_port, timeout_sec=10.0)
                restarted.append(cfg["systemdUnit"])

            if not self_restart_unit and prior_vp and prior_vp.get("width") and prior_vp.get("height"):
                try:
                    vp_body = json.dumps({
                        "appId": app_id,
                        "studioPort": int(cfg["httpsPort"]),
                        "presetId": prior_vp.get("id") or "custom",
                        "label": prior_vp.get("label") or f"{prior_vp['width']}×{prior_vp['height']}",
                        "width": int(prior_vp["width"]),
                        "height": int(prior_vp["height"]),
                        "expandTall": bool(prior_vp.get("expandTall")),
                    }).encode("utf-8")
                    vp_req = urllib.request.Request(
                        f"http://127.0.0.1:{http_port}/api/viewport/apply",
                        data=vp_body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(vp_req, timeout=12.0).read()
                except Exception as vp_exc:
                    warnings.append(f"Viewport restore note: {vp_exc}")
        elif app_id == "expo-ui":
            # Restart PM2 viewer safely without dropping protected :8788 multiplayer collab session
            subprocess.run(
                ["/usr/local/bin/pm2", "restart", "figcraft-live-view"],
                check=True,
                timeout=12.0,
                env={**os.environ, "PM2_HOME": "/root/.pm2"},
            )
            restarted.append("pm2:figcraft-live-view")
            if confirm_protected:
                subprocess.run(["/usr/bin/systemctl", "restart", cfg["systemdUnit"]], check=True, timeout=15.0)
                _wait_mcp_health(mcp_port, timeout_sec=8.0)
                restarted.append(cfg["systemdUnit"])
            else:
                warnings.append("Protected figcraft-mcp.service (:8788) kept alive to preserve live join codes; restarted figcraft-live-view (:8445).")

    # 2. Restart Paired Application Backend / Preview Service(s)
    if target in ("service", "both"):
        for svc in (extra.get("services") or []):
            mgr = svc["manager"]
            unit = svc["unit"]
            if f"{mgr}:{unit}" in restarted or unit in restarted:
                continue
            if svc.get("detachedRestart"):
                subprocess.Popen(
                    ["/bin/bash", "-lc", f"sleep 0.5 && /usr/bin/systemctl restart {unit}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                restarted.append(f"{unit} (scheduled)")
            elif mgr == "pm2":
                subprocess.run(
                    ["/usr/local/bin/pm2", "restart", unit],
                    check=True,
                    timeout=14.0,
                    env={**os.environ, "PM2_HOME": "/root/.pm2"},
                )
                restarted.append(f"pm2:{unit}")
            else:
                info = _get_systemd_unit_info(unit)
                if info.get("online") or target == "service":
                    subprocess.run(["/usr/bin/systemctl", "restart", unit], check=True, timeout=16.0)
                    restarted.append(unit)

    if self_restart_unit:
        subprocess.run(
            ["/usr/bin/systemd-run", "--collect", "--quiet", "--on-active=1",
             "/usr/bin/systemctl", "restart", self_restart_unit],
            check=True,
            timeout=8.0,
        )
        restarted.append(f"{self_restart_unit} (scheduled)")

    updated = get_all_restart_statuses().get("apps", {}).get(app_id)
    return {
        "ok": True,
        "id": app_id,
        "target": target,
        "restarted": restarted,
        "warnings": warnings,
        "status": updated,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect or restart FigCraft Studio & target applications")
    parser.add_argument("app_id", nargs="?", help="Application ID (e.g. hextech-shield-tv, flashcards, figcraft_android)")
    parser.add_argument("--status", action="store_true", help="Show restart-required & live status for all apps")
    parser.add_argument("--target", choices=["studio", "service", "both"], default="both", help="What to restart")
    parser.add_argument("--confirm-protected", action="store_true", help="Also restart protected figcraft-mcp.service for expo-ui")
    args = parser.parse_args()

    if args.status or not args.app_id:
        print(json.dumps(get_all_restart_statuses(), indent=2))
        return

    res = restart_application(args.app_id, target=args.target, confirm_protected=args.confirm_protected)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
