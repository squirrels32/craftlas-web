#!/usr/bin/env python3
"""
Master Orchestrator — 20 TB Google Drive Self-Healing Time Machine & APK Rollback Vault.

Backed by `/root/gdrive-media` (`rclone-gdrive-media.service`).
Provides:
  1. Immortal Brain, State, SQLite & Wireframe Time-Machine Snapshots:
     `/root/gdrive-media/orchestrator-backups/snapshots/` + `index.json`
  2. 1-Tap Per-Application APK Rollback Vault:
     `/root/gdrive-media/apk-releases/<app_id>/` + `releases.json`

CLI Usage:
  orchestrator-vault status [--app <app_id>] [--auto-sync]
  orchestrator-vault snapshot [--reason manual|nightly|pre-promote] [--label "..."] [--keep 30]
  orchestrator-vault restore <snapshot_id> [--scope wireframes|threads|full]
  orchestrator-vault sync-apks [--app <app_id>]
  orchestrator-vault archive-apk <app_id> <apk_path> [--version <ver>] [--code <num>] [--notes "..."]
  orchestrator-vault rollback-apk <app_id> <release_id>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

GDRIVE_MOUNT = Path("/root/gdrive-media")
BACKUP_ROOT = GDRIVE_MOUNT / "orchestrator-backups"
SNAPSHOTS_DIR = BACKUP_ROOT / "snapshots"
SNAPSHOT_INDEX = BACKUP_ROOT / "index.json"
APK_VAULT_ROOT = GDRIVE_MOUNT / "apk-releases"

MANIFEST_PATH = Path(__import__("os").environ.get("FIGCRAFT_MANIFEST") or Path(__file__).with_name("apps_manifest.json"))
OUTPUT_DIR = Path("/root/output")
FIGCRAFT_PUB_DIR = OUTPUT_DIR / "figcraft"
SVCMON_DATA_DIR = Path("/root/service-monitor/data")
AGY_DIR = Path("/root/.gemini/antigravity-cli")
FLASHCARDS_DB = Path("/root/flashcards/flashcards.db")

# Canonical live APK deployment map for 1-tap archive & rollback
APK_TARGETS: dict[str, dict] = {
    "orchestrator_android": {
        "displayName": "Master Orchestrator",
        "packageId": "com.hextech.orchestrator",
        "projectDir": "/root/projects/orchestrator_android",
        "primaryApk": "/root/output/MasterOrchestrator.apk",
        "mirrorApks": [
            "/root/projects/orchestrator_android/MasterOrchestrator.apk",
        ],
        "fallbackCandidates": [
            "/root/projects/orchestrator_android/app/build/outputs/apk/release/app-release.apk",
            "/root/projects/orchestrator_android/app/build/outputs/apk/debug/app-debug.apk",
        ],
    },
    "figcraft_android": {
        "displayName": "FigCraft Studio",
        "packageId": "com.hextech.figcraft",
        "projectDir": "/root/projects/figcraft_android",
        "primaryApk": "/root/output/FigCraftStudio.apk",
        "mirrorApks": [
            "/root/projects/figcraft_android/FigCraftStudio.apk",
        ],
        "versionJson": "/root/output/figcraft-studio-version.json",
        "fallbackCandidates": [
            "/root/projects/figcraft_android/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "hextech-shield-tv-dev": {
        "displayName": "Hextech Shield TV Dev",
        "packageId": "com.hextech.shield.iptv.dev",
        "projectDir": "/root/projects/hextech-shield-tv-dev",
        "primaryApk": "/root/output/HextechShieldTV-Dev.apk",
        "mirrorApks": [
            "/root/output/figcraft/HextechShieldTV-Dev.apk",
            "/var/www/shield-dev/HextechShieldTV-Dev.apk",
        ],
        "versionJson": "/root/output/hextech_shield_dev_version.json",
        "renderShieldPortal": True,
        "fallbackCandidates": [
            "/root/projects/hextech-shield-tv-dev/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "hextech-shield-tv": {
        "displayName": "Hextech Shield TV (Master)",
        "packageId": "com.hextech.shield.iptv",
        "projectDir": "/root/hextech-shield-tv",
        "primaryApk": "/root/output/HextechShieldTV.apk",
        "mirrorApks": [],
        "versionJson": "/root/output/hextech_shield_version.json",
        "renderShieldPortal": True,
        "fallbackCandidates": [
            "/root/hextech-shield-tv/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "hextech_android": {
        "displayName": "Hextech Stream",
        "packageId": "com.hextech.stream",
        "projectDir": "/root/projects/hextech_android",
        "primaryApk": "/root/output/HextechStream.apk",
        "mirrorApks": [
            "/root/projects/hextech_android/HextechStream.apk",
        ],
        "fallbackCandidates": [
            "/root/projects/hextech_android/app/build/outputs/apk/release/app-release.apk",
        ],
    },
    "vsc_ide": {
        "displayName": "BYOS Studio",
        "packageId": "com.hextech.vscide",
        "projectDir": "/root/projects/vsc_ide",
        "primaryApk": "/root/output/BYOSStudio.apk",
        "mirrorApks": [
            "/root/output/CodeServerApp.apk",
        ],
        "fallbackCandidates": [
            "/root/projects/vsc_ide/app/build/outputs/apk/release/app-release.apk",
        ],
    },
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_gdrive_mounted(auto_start: bool = True) -> dict:
    mounted = os.path.ismount(str(GDRIVE_MOUNT))
    if not mounted and auto_start:
        subprocess.run(["/usr/bin/systemctl", "start", "rclone-gdrive-media.service"], check=False, timeout=12)
        for _ in range(16):
            if os.path.ismount(str(GDRIVE_MOUNT)):
                mounted = True
                break
            time.sleep(0.35)

    total_bytes = 0
    free_bytes = 0
    used_bytes = 0
    if mounted:
        try:
            st = os.statvfs(str(GDRIVE_MOUNT))
            total_bytes = st.f_frsize * st.f_blocks
            free_bytes = st.f_frsize * st.f_bavail
            used_bytes = max(0, total_bytes - free_bytes)
        except Exception:
            pass

    return {
        "mounted": mounted,
        "mountPoint": str(GDRIVE_MOUNT),
        "service": "rclone-gdrive-media.service",
        "totalBytes": total_bytes,
        "usedBytes": used_bytes,
        "freeBytes": free_bytes,
    }


def _safe_read_json(p: Path, default):
    try:
        if p.is_file():
            return json.loads(p.read_text("utf-8"))
    except Exception:
        pass
    return default


def _safe_write_json(p: Path, payload) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    # Write directly (atomic rename across rclone FUSE can occasionally lag; write_text is reliable on VFS full cache)
    tmp = p.parent / f".{p.name}.tmp.{os.getpid()}"
    data = json.dumps(payload, indent=2) + "\n"
    try:
        tmp.write_text(data, "utf-8")
        os.replace(str(tmp), str(p))
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        p.write_text(data, "utf-8")


def _file_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _sqlite_safe_backup(src_db: Path, dst_db: Path) -> bool:
    if not src_db.is_file():
        return False
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    try:
        src_conn = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True, timeout=10.0)
        dst_conn = sqlite3.connect(str(dst_db), timeout=10.0)
        with dst_conn:
            src_conn.backup(dst_conn)
        dst_conn.close()
        src_conn.close()
        return True
    except Exception:
        shutil.copy2(src_db, dst_db)
        return True


def _parse_gradle_version(project_dir: str, version_json: str | None = None) -> tuple[str, int]:
    if version_json:
        vj = _safe_read_json(Path(version_json), {})
        vn = str(vj.get("version_name") or vj.get("versionName") or "").strip()
        vc = int(vj.get("version_code") or vj.get("versionCode") or 0)
        if vn:
            return vn, vc

    pdir = Path(project_dir)
    for rel in ("app/build.gradle.kts", "app/build.gradle"):
        bf = pdir / rel
        if bf.is_file():
            txt = bf.read_text("utf-8", errors="ignore")
            m_name = re.search(r'versionName\s*=?\s*["\']([^"\']+)["\']', txt)
            m_code = re.search(r'versionCode\s*=?\s*(\d+)', txt)
            vname = m_name.group(1).strip() if m_name else "1.0.0"
            vcode = int(m_code.group(1)) if m_code else 1
            if project_dir.endswith("-dev") and not vname.endswith("-dev"):
                vname = f"{vname}-dev"
            return vname, vcode
    return "1.0.0", 1


def _slugify(val: str, fallback: str = "snap") -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (val or "").strip()).strip("-").lower()
    return s[:40] if s else fallback


def create_snapshot(reason: str = "manual", label: str = "", keep: int = 30) -> dict:
    mnt = ensure_gdrive_mounted(auto_start=True)
    if not mnt["mounted"]:
        raise RuntimeError("Google Drive (/root/gdrive-media) is not mounted. Check rclone-gdrive-media.service.")

    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc)
    ts_slug = ts.strftime("%Y%m%d_%H%M%S")
    reason_slug = _slugify(reason, "manual")
    snap_id = f"snap_{ts_slug}_{reason_slug}"
    archive_name = f"{snap_id}.tar.gz"
    final_tar = SNAPSHOTS_DIR / archive_name

    counts = {
        "figcraftFiles": 0,
        "brainConversations": 0,
        "sqliteDbs": 0,
        "svcmonFiles": 0,
    }

    with tempfile.TemporaryDirectory(prefix="orch_snap_") as tmp_root_str:
        stage = Path(tmp_root_str) / snap_id
        stage.mkdir(parents=True, exist_ok=True)

        # 1. Service Monitor / Master Orchestrator state (/root/service-monitor/data & .env metadata)
        sm_dst = stage / "service_monitor_data"
        if SVCMON_DATA_DIR.is_dir():
            shutil.copytree(
                SVCMON_DATA_DIR,
                sm_dst,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("*.tmp", "sessions.json"),
            )
            counts["svcmonFiles"] = sum(1 for _ in sm_dst.rglob("*") if _.is_file())

        # 2. Antigravity Brain (SQLite summary DB + settings + conversation transcripts & markdown artifacts)
        agy_dst = stage / "antigravity"
        agy_dst.mkdir(parents=True, exist_ok=True)
        if (AGY_DIR / "settings.json").is_file():
            shutil.copy2(AGY_DIR / "settings.json", agy_dst / "settings.json")
        if _sqlite_safe_backup(AGY_DIR / "conversation_summaries.db", agy_dst / "conversation_summaries.db"):
            counts["sqliteDbs"] += 1

        brain_src = AGY_DIR / "brain"
        brain_dst = agy_dst / "brain"
        if brain_src.is_dir():
            for conv_dir in sorted(brain_src.iterdir()):
                if not conv_dir.is_dir():
                    continue
                copied_any = False
                c_out = brain_dst / conv_dir.name
                # Copy markdown/json artifacts at root of brain/<cid>/
                for item in conv_dir.iterdir():
                    if item.is_file() and item.suffix.lower() in (".md", ".json", ".png", ".jpg", ".webp") and item.stat().st_size < 12 * 1024 * 1024:
                        c_out.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, c_out / item.name)
                        copied_any = True
                # Copy compact transcript.jsonl (skip huge step logs/temp files)
                tr_file = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
                if tr_file.is_file() and tr_file.stat().st_size < 25 * 1024 * 1024:
                    tr_dst = c_out / ".system_generated" / "logs"
                    tr_dst.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(tr_file, tr_dst / "transcript.jsonl")
                    copied_any = True
                if copied_any:
                    counts["brainConversations"] += 1

        # 3. All 7 Application .figcraft Wireframes + O(1) Layer Registries + Manifest
        wf_dst = stage / "wireframes"
        wf_pub_dst = wf_dst / "public_output_figcraft"
        wf_pub_dst.mkdir(parents=True, exist_ok=True)
        if MANIFEST_PATH.is_file():
            shutil.copy2(MANIFEST_PATH, wf_dst / "apps_manifest.json")
        if FIGCRAFT_PUB_DIR.is_dir():
            for f in FIGCRAFT_PUB_DIR.iterdir():
                if f.is_file() and f.suffix.lower() in (".figcraft", ".json", ".pdf"):
                    shutil.copy2(f, wf_pub_dst / f.name)
                    if f.suffix.lower() == ".figcraft":
                        counts["figcraftFiles"] += 1

        manifest = _safe_read_json(MANIFEST_PATH, {})
        for app_id, cfg in (manifest.get("apps") or {}).items():
            proj_wf = Path(cfg.get("directory") or "") / "wireframes"
            if proj_wf.is_dir():
                app_wf_dst = wf_dst / "projects" / app_id
                app_wf_dst.mkdir(parents=True, exist_ok=True)
                for wf_item in proj_wf.iterdir():
                    if wf_item.is_file() and wf_item.suffix.lower() in (".figcraft", ".json", ".md", ".py"):
                        shutil.copy2(wf_item, app_wf_dst / wf_item.name)

        # 4. Application SQLite Databases (Flashcards Leitner DB + Hextech non-secret state)
        db_dst = stage / "app_databases"
        if _sqlite_safe_backup(FLASHCARDS_DB, db_dst / "flashcards" / "flashcards.db"):
            counts["sqliteDbs"] += 1

        meta = {
            "id": snap_id,
            "archive": archive_name,
            "createdAt": ts.isoformat(),
            "reason": reason,
            "label": label.strip() or f"{reason.replace('-', ' ').title()} Snapshot",
            "counts": counts,
        }
        (stage / "snapshot_meta.json").write_text(json.dumps(meta, indent=2) + "\n", "utf-8")

        local_tar = Path(tmp_root_str) / archive_name
        with tarfile.open(local_tar, "w:gz", compresslevel=5) as tf:
            tf.add(stage, arcname=snap_id)

        sha = _file_sha256(local_tar)
        sz = local_tar.stat().st_size
        shutil.copy2(local_tar, final_tar)

    entry = {
        "id": snap_id,
        "archive": archive_name,
        "gdrivePath": str(final_tar),
        "createdAt": ts.isoformat(),
        "reason": reason,
        "label": label.strip() or f"{reason.replace('-', ' ').title()} Snapshot",
        "sizeBytes": sz,
        "sha256": sha,
        "counts": counts,
    }

    idx = _safe_read_json(SNAPSHOT_INDEX, {"snapshots": []})
    snaps = [s for s in (idx.get("snapshots") or []) if s.get("id") != snap_id]
    snaps.insert(0, entry)

    # Prune oldest snapshots beyond `keep`
    if keep > 0 and len(snaps) > keep:
        to_prune = snaps[keep:]
        snaps = snaps[:keep]
        for old in to_prune:
            try:
                op = SNAPSHOTS_DIR / str(old.get("archive") or "")
                if op.is_file():
                    op.unlink()
            except Exception:
                pass

    idx["updatedAt"] = now_iso()
    idx["snapshots"] = snaps
    _safe_write_json(SNAPSHOT_INDEX, idx)
    return {"ok": True, "snapshot": entry, "totalSnapshots": len(snaps)}


def restore_snapshot(snapshot_id: str, scope: str = "wireframes") -> dict:
    mnt = ensure_gdrive_mounted(auto_start=True)
    if not mnt["mounted"]:
        raise RuntimeError("Google Drive (/root/gdrive-media) is not mounted.")

    scope = (scope or "wireframes").strip().lower()
    if scope not in ("wireframes", "threads", "full"):
        raise ValueError("scope must be one of: wireframes, threads, full")

    idx = _safe_read_json(SNAPSHOT_INDEX, {"snapshots": []})
    match = next((s for s in (idx.get("snapshots") or []) if s.get("id") == snapshot_id), None)
    tar_path = Path(match["gdrivePath"]) if match and match.get("gdrivePath") else (SNAPSHOTS_DIR / f"{snapshot_id}.tar.gz")
    if not tar_path.is_file():
        raise FileNotFoundError(f"Snapshot archive not found on Google Drive: {tar_path}")

    # Always create a safety snapshot before restoring state/full
    pre_snap = create_snapshot(reason="pre-restore", label=f"Auto safety point before restoring {snapshot_id} ({scope})")

    restored_items: list[str] = []
    manifest = _safe_read_json(MANIFEST_PATH, {})
    apps_cfg = manifest.get("apps") or {}

    with tempfile.TemporaryDirectory(prefix="orch_restore_") as tmp_str:
        tmp_dir = Path(tmp_str)
        with tarfile.open(tar_path, "r:gz") as tf:
            # Guard against path traversal
            for member in tf.getmembers():
                resolved = (tmp_dir / member.name).resolve()
                if not str(resolved).startswith(str(tmp_dir.resolve())):
                    raise RuntimeError(f"Unsafe tar member blocked: {member.name}")
            tf.extractall(tmp_dir)

        extracted_roots = [d for d in tmp_dir.iterdir() if d.is_dir()]
        if not extracted_roots:
            raise RuntimeError("Snapshot archive was empty.")
        stage = extracted_roots[0]

        if scope in ("wireframes", "full"):
            wf_pub = stage / "wireframes" / "public_output_figcraft"
            if wf_pub.is_dir():
                FIGCRAFT_PUB_DIR.mkdir(parents=True, exist_ok=True)
                for f in wf_pub.iterdir():
                    if f.is_file():
                        shutil.copy2(f, FIGCRAFT_PUB_DIR / f.name)
                        restored_items.append(f"/root/output/figcraft/{f.name}")
            wf_projs = stage / "wireframes" / "projects"
            if wf_projs.is_dir():
                for app_dir in wf_projs.iterdir():
                    if not app_dir.is_dir():
                        continue
                    cfg = apps_cfg.get(app_dir.name)
                    if not cfg or not cfg.get("directory"):
                        continue
                    dest_wf = Path(cfg["directory"]) / "wireframes"
                    dest_wf.mkdir(parents=True, exist_ok=True)
                    for wf_f in app_dir.iterdir():
                        if wf_f.is_file():
                            shutil.copy2(wf_f, dest_wf / wf_f.name)
                            restored_items.append(str(dest_wf / wf_f.name))

        if scope in ("threads", "full"):
            sm_src = stage / "service_monitor_data"
            if sm_src.is_dir():
                SVCMON_DATA_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copytree(sm_src, SVCMON_DATA_DIR, dirs_exist_ok=True)
                restored_items.append("/root/service-monitor/data/*")

            agy_src = stage / "antigravity"
            if (agy_src / "conversation_summaries.db").is_file():
                _sqlite_safe_backup(agy_src / "conversation_summaries.db", AGY_DIR / "conversation_summaries.db")
                restored_items.append("conversation_summaries.db")
            if (agy_src / "brain").is_dir():
                shutil.copytree(agy_src / "brain", AGY_DIR / "brain", dirs_exist_ok=True)
                restored_items.append("antigravity/brain/*")

        if scope == "full":
            fc_db_src = stage / "app_databases" / "flashcards" / "flashcards.db"
            if fc_db_src.is_file() and FLASHCARDS_DB.parent.is_dir():
                _sqlite_safe_backup(fc_db_src, FLASHCARDS_DB)
                restored_items.append("/root/flashcards/flashcards.db")

    return {
        "ok": True,
        "restoredSnapshotId": snapshot_id,
        "scope": scope,
        "safetySnapshotId": pre_snap["snapshot"]["id"],
        "restoredCount": len(restored_items),
        "restoredItemsSample": restored_items[:20],
    }


def archive_apk(
    app_id: str,
    apk_path: str | None = None,
    version_name: str = "",
    version_code: int = 0,
    notes: str = "",
) -> dict:
    mnt = ensure_gdrive_mounted(auto_start=True)
    if not mnt["mounted"]:
        raise RuntimeError("Google Drive (/root/gdrive-media) is not mounted.")

    target = APK_TARGETS.get(app_id)
    if not target:
        raise ValueError(f"App '{app_id}' is not an Android APK target.")

    src_path = Path(apk_path) if apk_path else Path(target["primaryApk"])
    if not src_path.is_file():
        for cand in target.get("fallbackCandidates") or []:
            if Path(cand).is_file():
                src_path = Path(cand)
                break
    if not src_path.is_file():
        return {"ok": False, "skipped": True, "reason": f"No built APK found for {app_id}"}

    sha = _file_sha256(src_path)
    app_vault_dir = APK_VAULT_ROOT / app_id
    rel_json_path = app_vault_dir / "releases.json"
    rel_doc = _safe_read_json(rel_json_path, {"appId": app_id, "releases": []})
    releases: list[dict] = rel_doc.get("releases") or []

    existing = next((r for r in releases if r.get("sha256") == sha and Path(r.get("gdrivePath") or "").is_file()), None)
    if existing:
        return {"ok": True, "alreadyArchived": True, "release": existing, "totalReleases": len(releases)}

    det_vname, det_vcode = _parse_gradle_version(target["projectDir"], target.get("versionJson"))
    vname = version_name.strip() or det_vname
    vcode = int(version_code) if version_code else det_vcode

    st = src_path.stat()
    built_dt = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
    built_tag = built_dt.strftime("%Y%m%d_%H%M")
    base_stem = Path(target["primaryApk"]).stem
    clean_ver = re.sub(r"[^a-zA-Z0-9._-]+", "_", vname)
    sha8 = sha[:8]
    release_id = f"rel_{built_tag}_{sha8}"
    archived_filename = f"{base_stem}-v{clean_ver}-c{vcode}-{built_tag}-{sha8}.apk"

    app_vault_dir.mkdir(parents=True, exist_ok=True)
    dst_apk = app_vault_dir / archived_filename
    shutil.copy2(src_path, dst_apk)

    if not notes.strip() and target.get("versionJson"):
        vj = _safe_read_json(Path(target["versionJson"]), {})
        notes = str(vj.get("notes") or "").strip()

    rel_entry = {
        "releaseId": release_id,
        "appId": app_id,
        "displayName": target["displayName"],
        "packageId": target["packageId"],
        "filename": archived_filename,
        "gdrivePath": str(dst_apk),
        "versionName": vname,
        "versionCode": vcode,
        "sizeBytes": st.st_size,
        "sha256": sha,
        "builtAt": built_dt.isoformat(),
        "archivedAt": now_iso(),
        "notes": notes.strip() or f"Archived {base_stem}.apk (v{vname})",
    }

    releases.insert(0, rel_entry)
    # Keep up to 25 historical APKs per app on Google Drive
    if len(releases) > 25:
        for old_r in releases[25:]:
            try:
                op = Path(old_r.get("gdrivePath") or "")
                if op.is_file():
                    op.unlink()
            except Exception:
                pass
        releases = releases[:25]

    rel_doc["appId"] = app_id
    rel_doc["updatedAt"] = now_iso()
    rel_doc["releases"] = releases
    _safe_write_json(rel_json_path, rel_doc)
    return {"ok": True, "alreadyArchived": False, "release": rel_entry, "totalReleases": len(releases)}


def sync_all_apks(only_app_id: str = "") -> dict:
    results = {}
    targets = [only_app_id] if only_app_id and only_app_id in APK_TARGETS else list(APK_TARGETS.keys())
    newly_archived = 0
    for aid in targets:
        res = archive_apk(aid)
        results[aid] = res
        if res.get("ok") and not res.get("alreadyArchived"):
            newly_archived += 1
    return {"ok": True, "newlyArchived": newly_archived, "results": results}


def rollback_apk(app_id: str, release_id: str) -> dict:
    mnt = ensure_gdrive_mounted(auto_start=True)
    if not mnt["mounted"]:
        raise RuntimeError("Google Drive (/root/gdrive-media) is not mounted.")

    target = APK_TARGETS.get(app_id)
    if not target:
        raise ValueError(f"Unknown Android APK app_id: {app_id}")

    rel_json_path = APK_VAULT_ROOT / app_id / "releases.json"
    rel_doc = _safe_read_json(rel_json_path, {"releases": []})
    releases = rel_doc.get("releases") or []
    chosen = next((r for r in releases if r.get("releaseId") == release_id), None)
    if not chosen:
        raise FileNotFoundError(f"Release '{release_id}' not found in APK vault for {app_id}.")

    vault_apk = Path(chosen["gdrivePath"])
    if not vault_apk.is_file():
        raise FileNotFoundError(f"Archived APK missing on Google Drive: {vault_apk}")

    # Ensure current live APK is archived first so rollback is 100% reversible
    primary_apk = Path(target["primaryApk"])
    if primary_apk.is_file():
        archive_apk(app_id, str(primary_apk), notes="Auto-archived before rollback")

    primary_apk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(vault_apk, primary_apk)
    os.chmod(primary_apk, 0o644)

    updated_paths = [str(primary_apk)]
    for mirror_str in target.get("mirrorApks") or []:
        mp = Path(mirror_str)
        if mp.parent.is_dir():
            shutil.copy2(vault_apk, mp)
            os.chmod(mp, 0o644)
            updated_paths.append(str(mp))

    if target.get("versionJson"):
        vj_path = Path(target["versionJson"])
        vj = _safe_read_json(vj_path, {})
        vj["version_name"] = chosen.get("versionName") or vj.get("version_name") or "1.0.0"
        vj["version_code"] = int(chosen.get("versionCode") or vj.get("version_code") or 1)
        vj["git_sha"] = str(chosen.get("sha256") or "")[:8]
        vj["notes"] = f"[Rolled back via APK Vault] {chosen.get('notes') or chosen.get('filename')}"
        _safe_write_json(vj_path, vj)

    if target.get("renderShieldPortal") and Path("/usr/local/bin/shield-tv-ctl").is_file():
        subprocess.run(["/usr/local/bin/shield-tv-ctl", "render-portal"], check=False, timeout=10)

    return {
        "ok": True,
        "appId": app_id,
        "activatedRelease": chosen,
        "updatedLivePaths": updated_paths,
    }


def get_vault_status(app_id: str = "", auto_sync: bool = True) -> dict:
    mnt = ensure_gdrive_mounted(auto_start=False)
    if not mnt["mounted"]:
        return {
            "ok": True,
            "mount": mnt,
            "snapshots": [],
            "apksByApp": {},
            "totalVaultBytes": 0,
        }

    if auto_sync:
        try:
            sync_all_apks(only_app_id=app_id)
        except Exception:
            pass

    snap_doc = _safe_read_json(SNAPSHOT_INDEX, {"snapshots": []})
    snapshots = snap_doc.get("snapshots") or []

    apks_by_app: dict[str, dict] = {}
    target_keys = [app_id] if app_id and app_id in APK_TARGETS else list(APK_TARGETS.keys())
    apk_bytes_total = 0

    for aid in APK_TARGETS.keys():
        rel_doc = _safe_read_json(APK_VAULT_ROOT / aid / "releases.json", {"releases": []})
        rels = rel_doc.get("releases") or []
        for r in rels:
            apk_bytes_total += int(r.get("sizeBytes") or 0)
        if aid in target_keys:
            live_p = Path(APK_TARGETS[aid]["primaryApk"])
            live_sha = _file_sha256(live_p) if live_p.is_file() else ""
            apks_by_app[aid] = {
                "appId": aid,
                "displayName": APK_TARGETS[aid]["displayName"],
                "primaryApk": str(live_p),
                "activeSha256": live_sha,
                "releases": [
                    {**r, "isActiveLive": bool(live_sha and r.get("sha256") == live_sha)}
                    for r in rels
                ],
            }

    snap_bytes_total = sum(int(s.get("sizeBytes") or 0) for s in snapshots)
    return {
        "ok": True,
        "mount": mnt,
        "backupRoot": str(BACKUP_ROOT),
        "apkVaultRoot": str(APK_VAULT_ROOT),
        "totalSnapshotBytes": snap_bytes_total,
        "totalApkVaultBytes": apk_bytes_total,
        "totalVaultBytes": snap_bytes_total + apk_bytes_total,
        "snapshots": snapshots,
        "apksByApp": apks_by_app,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Master Orchestrator 20TB Google Drive Time Machine & APK Vault")
    sub = parser.add_subparsers(dest="cmd")

    p_st = sub.add_parser("status")
    p_st.add_argument("--app", default="")
    p_st.add_argument("--no-auto-sync", action="store_true")

    p_sn = sub.add_parser("snapshot")
    p_sn.add_argument("--reason", default="manual")
    p_sn.add_argument("--label", default="")
    p_sn.add_argument("--keep", type=int, default=30)

    p_rs = sub.add_parser("restore")
    p_rs.add_argument("snapshot_id")
    p_rs.add_argument("--scope", default="wireframes")

    p_sy = sub.add_parser("sync-apks")
    p_sy.add_argument("--app", default="")

    p_ar = sub.add_parser("archive-apk")
    p_ar.add_argument("app_id")
    p_ar.add_argument("apk_path", nargs="?", default="")
    p_ar.add_argument("--version", default="")
    p_ar.add_argument("--code", type=int, default=0)
    p_ar.add_argument("--notes", default="")

    p_rb = sub.add_parser("rollback-apk")
    p_rb.add_argument("app_id")
    p_rb.add_argument("release_id")

    args = parser.parse_args()
    cmd = args.cmd or "status"

    try:
        if cmd == "status":
            out = get_vault_status(app_id=args.app, auto_sync=not args.no_auto_sync)
        elif cmd == "snapshot":
            out = create_snapshot(reason=args.reason, label=args.label, keep=args.keep)
        elif cmd == "restore":
            out = restore_snapshot(args.snapshot_id, scope=args.scope)
        elif cmd == "sync-apks":
            out = sync_all_apks(only_app_id=args.app)
        elif cmd == "archive-apk":
            out = archive_apk(args.app_id, args.apk_path or None, args.version, args.code, args.notes)
        elif cmd == "rollback-apk":
            out = rollback_apk(args.app_id, args.release_id)
        else:
            parser.print_help()
            return 1
        print(json.dumps(out, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
