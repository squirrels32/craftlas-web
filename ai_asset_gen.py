#!/usr/bin/env python3
"""
FigCraft Studio — Native AI Asset Generator (Imagen / Gemini Image / Google AI Ultra).

Generates custom App Icons (1:1), 16:9 Android TV Backdrops, 4:3 Hero Cards, and 9:16 Posters/Splashes,
dropping them SIMULTANEOUSLY into:
  1. The live `.figcraft` frame or selected layer (`image.place` via HTTP MCP)
  2. The target application's real codebase asset directory:
     - Kotlin/Android (`app/src/main/res/drawable-nodpi/<slug>.png` -> `R.drawable.<slug>`)
     - React Native / Expo (`assets/generated/<slug>.png` -> `require('@/assets/generated/<slug>.png')`)
     - Python Web (`static/generated/<slug>.png` -> `/static/generated/<slug>.png`)
  3. Optional backup vault copy (`<vault>/orchestrator-backups/generated-assets/`)

Dual-Engine Support:
  - Engine A (Fast REST ~3s): Uses `GEMINI_API_KEY` ($40/mo Google AI Ultra Developer Credits) via Imagen 4 / Gemini Flash Image REST API when set.
  - Engine B (Zero-Setup Google AI Ultra Native ~9s): Automatically falls back to `/root/.local/bin/agy` invoking the built-in `image-generator` subagent (`gemini-4-hydrogen`) included in Google AI Ultra!
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from host_config import OUTPUT_DIR, AI_BACKEND, _S as _SRV  # noqa: E402
FIGCRAFT_ENV_PATH = Path(__file__).with_name(".env")
SVCMON_ENV_PATH = Path(AI_BACKEND.get("envFile") or "/nonexistent")
PUBLIC_ASSETS_DIR = OUTPUT_DIR / "assets"
_VAULT_MOUNT = str((_SRV.get("vault") or {}).get("mount") or "")
GDRIVE_ASSETS_DIR = Path(_VAULT_MOUNT or "/nonexistent") / "orchestrator-backups" / "generated-assets"
AGY_BIN = str(_SRV.get("imageAgentBin") or __import__("shutil").which("agy") or "agy")
_AGENT_DIR = str((_SRV.get("vault") or {}).get("agentDir") or "")

ASSET_PRESETS: dict[str, dict] = {
    "icon": {
        "label": "App / UI Icon (1:1)",
        "aspectRatio": "1:1",
        "exportSize": (512, 512),
        "figWidth": 72,
        "figHeight": 72,
        "tvFigWidth": 96,
        "tvFigHeight": 96,
        "cornerRadius": 16,
        "autoFillWidth": False,
        "styleSuffix": "Clean high-contrast dark-mode UI icon graphic, centered subject, crisp vector/3D polish, no stray text or watermarks.",
    },
    "backdrop": {
        "label": "TV / Hero Backdrop (16:9)",
        "aspectRatio": "16:9",
        "exportSize": (1280, 720),
        "figWidth": 342,
        "figHeight": 192,
        "tvFigWidth": 640,
        "tvFigHeight": 360,
        "cornerRadius": 14,
        "autoFillWidth": True,
        "styleSuffix": "Cinematic 16:9 widescreen UI hero backdrop artwork, rich atmospheric lighting, clean composition suitable behind UI overlays, no text or watermarks.",
    },
    "hero": {
        "label": "Card / Feature Illustration (4:3)",
        "aspectRatio": "4:3",
        "exportSize": (1024, 768),
        "figWidth": 320,
        "figHeight": 210,
        "tvFigWidth": 440,
        "tvFigHeight": 300,
        "cornerRadius": 14,
        "autoFillWidth": True,
        "styleSuffix": "Modern product UI hero card illustration, sleek dark-mode friendly aesthetic, crisp focal point, no text or watermarks.",
    },
    "poster": {
        "label": "Poster / Mobile Splash (9:16)",
        "aspectRatio": "9:16",
        "exportSize": (720, 1280),
        "figWidth": 180,
        "figHeight": 320,
        "tvFigWidth": 220,
        "tvFigHeight": 390,
        "cornerRadius": 12,
        "autoFillWidth": False,
        "styleSuffix": "Vertical 9:16 media poster / mobile splash artwork, dramatic lighting, high detail, no text or watermarks.",
    },
}


def _read_env_key(p: Path) -> str:
    try:
        if p.is_file():
            for raw in p.read_text("utf-8").splitlines():
                ln = raw.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                k, v = ln.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in ("GEMINI_API_KEY", "GOOGLE_API_KEY") and len(v) > 12:
                    return v
    except Exception:
        pass
    return ""


def get_configured_gemini_key() -> str:
    env_k = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if len(env_k) > 12:
        return env_k
    for p in (FIGCRAFT_ENV_PATH, SVCMON_ENV_PATH):
        k = _read_env_key(p)
        if k:
            return k
    return ""


def get_ai_asset_engine_status() -> dict:
    key = get_configured_gemini_key()
    has_key = bool(key)
    masked = f"••••{key[-4:]}" if len(key) >= 4 else ""
    return {
        "ok": True,
        "hasApiKey": has_key,
        "maskedKey": masked,
        "activeEngine": "imagen_rest" if has_key else "ultra_antigravity",
        "engineLabel": f"⚡ Imagen REST ({masked})" if has_key else "✦ Google AI Ultra Native (Zero-Setup)",
        "presets": {k: {"label": v["label"], "aspectRatio": v["aspectRatio"]} for k, v in ASSET_PRESETS.items()},
    }


def save_gemini_api_key(raw_key: str) -> dict:
    clean = (raw_key or "").strip()
    lines = []
    if FIGCRAFT_ENV_PATH.is_file():
        for ln in FIGCRAFT_ENV_PATH.read_text("utf-8").splitlines():
            if not ln.strip().startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                lines.append(ln)
    if clean:
        lines.append(f'GEMINI_API_KEY="{clean}"')
    FIGCRAFT_ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIGCRAFT_ENV_PATH.write_text("\n".join(lines).strip() + "\n", "utf-8")
    os.chmod(FIGCRAFT_ENV_PATH, 0o600)
    return get_ai_asset_engine_status()


def sanitize_asset_slug(raw_name: str, prompt: str, preset: str) -> str:
    base = (raw_name or "").strip().lower()
    if not base:
        words = re.findall(r"[a-z0-9]+", (prompt or "").lower())
        stop = {"a", "an", "the", "for", "with", "and", "in", "on", "of", "to", "dark", "mode"}
        picked = [w for w in words if w not in stop][:4]
        base = f"ai_{preset}_{'_'.join(picked) if picked else int(time.time())}"
    base = re.sub(r"\.(png|jpg|jpeg|webp)$", "", base)
    base = re.sub(r"[^a-z0-9_]+", "_", base).strip("_")
    if not base or not base[0].isalpha():
        base = f"ai_{base}" if base else f"ai_{preset}_{int(time.time())}"
    return base[:48]


def _generate_via_gemini_rest(api_key: str, full_prompt: str, aspect_ratio: str, out_raw_path: Path) -> str:
    # 1. Primary 2026 Gemini Native Image REST models (verified live on Paid Tier 1)
    for gem_model in ("gemini-3.1-flash-image", "gemini-3-pro-image", "gemini-2.5-flash-image"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": f"Generate a {aspect_ratio} aspect ratio image: {full_prompt}"}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for cand in data.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    inline = part.get("inlineData") or {}
                    if inline.get("data"):
                        out_raw_path.write_bytes(base64.b64decode(inline["data"]))
                        return f"rest:{gem_model}"
        except Exception:
            continue

    raise RuntimeError("Direct Gemini Image REST API did not return an image; falling back to Ultra native.")


def _generate_via_ultra_agy(full_prompt: str, aspect_ratio: str, slug: str, out_raw_path: Path) -> str:
    """Zero-setup generation via Google AI Ultra's built-in Antigravity `image-generator` subagent."""
    work_dir = Path(tempfile.mkdtemp(prefix="fc_ai_asset_"))
    try:
        orch_prompt = (
            f"Call invoke_subagent once with TypeName='image-generator', Role='UI Asset Generator', "
            f"and Prompt='Call generate_image ONCE (do not regenerate) with AspectRatio=\"{aspect_ratio}\", "
            f"ImageName=\"{slug}\", and Prompt={json.dumps(full_prompt)}. Then immediately send_message back ONLY "
            f"the exact absolute saved file path and nothing else.' "
            f"Wait for the subagent's reply and output ONLY the exact absolute file path on a single line."
        )
        proc = subprocess.run(
            [
                AGY_BIN,
                "--dangerously-skip-permissions",
                "--disable-slash-commands",
                "--effort",
                "low",
                "-p",
                orch_prompt,
                "--output-format",
                "json",
            ],
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            timeout=95,
            env={
                **os.environ,
                "HOME": str(Path.home()),
                "PATH": str(Path.home() / ".local" / "bin") + ":" + os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                "NO_COLOR": "1",
            },
        )
        raw_out = (proc.stdout or "").strip()
        resp_txt = raw_out
        cid = ""
        idx = raw_out.find("{")
        if idx != -1:
            try:
                j = json.loads(raw_out[idx:])
                resp_txt = str(j.get("response") or "")
                cid = str(j.get("conversation_id") or "")
            except Exception:
                pass

        # Locate the generated image path from response text or brain/<cid>/
        m = re.search(r"(/root/\.gemini/antigravity-cli/brain/[^\s\"'`<>]+\.(?:jpg|jpeg|png|webp))", resp_txt)
        found_path = Path(m.group(1)) if m else None

        if (not found_path or not found_path.is_file()) and cid:
            bdir = Path(_AGENT_DIR or "/nonexistent") / "brain" / cid
            if bdir.is_dir():
                imgs = sorted(
                    [p for p in bdir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")],
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if imgs:
                    found_path = imgs[0]

        if not found_path or not found_path.is_file():
            raise RuntimeError(f"Ultra image-generator did not produce an image file ({proc.stderr[:180] or resp_txt[:180]})")

        shutil.copy2(found_path, out_raw_path)
        return "ultra:gemini-4-hydrogen"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _export_cropped_png(raw_img_path: Path, dst_png: Path, target_wh: tuple[int, int]) -> None:
    tw, th = target_wh
    with Image.open(raw_img_path) as im:
        im = im.convert("RGBA")
        sw, sh = im.size
        target_ratio = tw / float(th)
        src_ratio = sw / float(sh)
        if abs(src_ratio - target_ratio) > 0.03:
            if src_ratio > target_ratio:
                new_w = int(sh * target_ratio)
                left = max(0, (sw - new_w) // 2)
                im = im.crop((left, 0, left + new_w, sh))
            else:
                new_h = int(sw / target_ratio)
                top = max(0, (sh - new_h) // 2)
                im = im.crop((0, top, sw, top + new_h))
        im = im.resize((tw, th), Image.Resampling.LANCZOS)
        dst_png.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst_png, format="PNG", optimize=True)


def _sync_asset_to_app_codebase(cfg: dict, slug: str, png_path: Path) -> dict:
    app_id = str(cfg.get("id") or "app")
    proj_dir = Path(cfg.get("directory") or "")
    lang = str(cfg.get("codeLanguage") or "").lower()

    if not proj_dir.is_dir():
        return {"synced": False, "reason": "Project directory not found"}

    if lang == "kotlin" or (proj_dir / "app" / "src" / "main").is_dir():
        dest_dir = proj_dir / "app" / "src" / "main" / "res" / "drawable-nodpi"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / f"{slug}.png"
        shutil.copy2(png_path, dest_file)
        return {
            "synced": True,
            "codePath": str(dest_file),
            "codeRef": f"R.drawable.{slug}",
            "framework": "Android Drawable (nodpi)",
        }

    if lang == "react":
        dest_dir = proj_dir / "assets" / "generated"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / f"{slug}.png"
        shutil.copy2(png_path, dest_file)
        return {
            "synced": True,
            "codePath": str(dest_file),
            "codeRef": f"require('@/assets/generated/{slug}.png')",
            "framework": "Expo / React Native Asset",
        }

    dest_dir = proj_dir / "static" / "generated"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / f"{slug}.png"
    shutil.copy2(png_path, dest_file)
    return {
        "synced": True,
        "codePath": str(dest_file),
        "codeRef": f"/static/generated/{slug}.png",
        "framework": "Web Static Asset",
    }


def generate_ui_asset(
    cfg: dict,
    prompt: str,
    preset: str = "icon",
    asset_name: str = "",
    sync_to_code: bool = True,
) -> dict:
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise ValueError("Please enter a visual description for the asset.")

    preset_key = preset.strip().lower() if preset else "icon"
    if preset_key not in ASSET_PRESETS:
        preset_key = "icon"
    spec = ASSET_PRESETS[preset_key]

    app_id = str(cfg.get("id") or "app")
    slug = sanitize_asset_slug(asset_name, clean_prompt, preset_key)
    full_prompt = f"{clean_prompt}. {spec['styleSuffix']}"

    with tempfile.TemporaryDirectory(prefix="fc_gen_raw_") as tmp_s:
        raw_path = Path(tmp_s) / "raw_gen_img"
        api_key = get_configured_gemini_key()
        engine_used = ""
        if api_key:
            try:
                engine_used = _generate_via_gemini_rest(api_key, full_prompt, spec["aspectRatio"], raw_path)
            except Exception:
                engine_used = ""
        if not engine_used or not raw_path.is_file():
            engine_used = _generate_via_ultra_agy(full_prompt, spec["aspectRatio"], slug, raw_path)

        pub_png = PUBLIC_ASSETS_DIR / app_id / f"{slug}.png"
        _export_cropped_png(raw_path, pub_png, spec["exportSize"])

    # Mirror into 20 TB Google Drive backup folder if mounted
    gdrive_copy = None
    try:
        if _VAULT_MOUNT and os.path.ismount(_VAULT_MOUNT):
            gd_path = GDRIVE_ASSETS_DIR / app_id / f"{slug}.png"
            gd_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pub_png, gd_path)
            gdrive_copy = str(gd_path)
    except Exception:
        pass

    code_sync = _sync_asset_to_app_codebase(cfg, slug, pub_png) if sync_to_code else {"synced": False}

    return {
        "ok": True,
        "appId": app_id,
        "preset": preset_key,
        "slug": slug,
        "engineUsed": engine_used,
        "publicPngPath": str(pub_png),
        "gdriveBackupPath": gdrive_copy,
        "exportWidth": spec["exportSize"][0],
        "exportHeight": spec["exportSize"][1],
        "spec": spec,
        "codebase": code_sync,
    }
