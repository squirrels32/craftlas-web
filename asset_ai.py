#!/usr/bin/env python3
"""FigCraft Studio: AI asset spawner for the Workbench.
Turns a plain-language request ("a primary button with an arrow icon", "app icon for a flashcards app", "login card")
into EITHER a validated tree of real FigCraft layers (frames / text / shapes with Auto Layout) OR a generated picture.
Nothing here touches the document; the Studio builds the validated plan inside the Workbench."""
from __future__ import annotations

import base64
import json
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

PLAN_MODELS = ("gemini-3.5-flash", "gemini-2.5-flash", "gemini-flash-latest")
MAX_NODES = 80
MAX_DEPTH = 7
HEX = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")

PLAN_GUIDE = """You design UI assets for FigCraft Studio (a Figma-like tool). Decide what to build for the user's request and answer with ONE JSON object only.

Two kinds of answer:
1) {"kind":"layout","name":"Primary Button","root":<node>}  -- editable UI built from real layers. Use this for buttons, cards, inputs, navbars, list rows, dialogs, forms, badges, headers, tiles, whole small screens.
2) {"kind":"image","name":"App icon","prompt":"<detailed image-generation prompt>","aspect":"1:1"}  -- a picture: illustrations, photos, app icons, logos, hero/backdrop art, textures. aspect is one of 1:1, 16:9, 4:3, 9:16.

A <node> is: {"type":"frame|rectangle|ellipse|text|line","name":"...","width":n,"height":n,"x":n,"y":n,
 "fill":"#RRGGBB"|null,"stroke":"#RRGGBB"|null,"strokeWeight":n,"radius":n,"opacity":0..1,
 "text":"...","fontSize":n,"bold":true|false,"textColor":"#RRGGBB" (text nodes use "fill" for their colour),
 "layout":"horizontal"|"vertical"|null,"gap":n,"padding":n,"mainAlign":"min|center|max|spaceBetween","crossAlign":"min|center|max",
 "children":[<node>...]}
Rules:
- Frames may contain children; other types may not. Use Auto Layout ("layout","gap","padding") for buttons, cards, rows, forms and any group whose children should flow; then OMIT x/y on the children.
- Without Auto Layout give x/y relative to the parent frame.
- Real, specific copy (no lorem ipsum). Sensible sizes in px: TV UI is large (button 280x64), mobile UI normal (button 160x48, card 320x...).
- Colours: honour any palette given in the context; otherwise a coherent dark UI (#0F141F background, #1A2334 surfaces, #818CF8 accent, #F1F5F9 text).
- At most 60 layers, nested at most 6 deep. Round corners with "radius". Keep text short.
- Never include links, external URLs, or code. Output JSON only, no commentary."""


def _key() -> str:
    try:
        from ai_asset_gen import get_configured_gemini_key
        return get_configured_gemini_key() or ""
    except Exception:
        return ""


def _gemini_json(prompt: str, key: str, images: list | None = None, system: str | None = None) -> dict:
    parts = []
    for im in (images or [])[:2]:
        d = str((im or {}).get("data") or "")
        if "," in d[:80]:
            d = d.split(",", 1)[1]
        if len(d) > 100:
            parts.append({"inline_data": {"mime_type": str((im or {}).get("mime") or "image/jpeg"), "data": d}})
    parts.append({"text": prompt})
    last: Exception | None = None
    for model in PLAN_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        body = json.dumps({
            "systemInstruction": {"parts": [{"text": system or PLAN_GUIDE}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": 6000, "responseMimeType": "application/json"},
        }).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            txt = "".join(p.get("text", "") for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])).strip()
            txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
            return json.loads(txt)
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (400, 401, 403):
                break
        except Exception as exc:
            last = exc
    raise RuntimeError("the AI could not plan that asset (" + str(last)[:120] + ")")


def _num(v, lo, hi, default):
    try:
        f = float(v)
        return max(lo, min(hi, f))
    except Exception:
        return default


def _col(v):
    return v if isinstance(v, str) and HEX.match(v) else None


def clean_node(n, depth=0, counter=None):
    """Validate and normalise one node of the plan; unknown fields are dropped, numbers clamped."""
    counter = counter if counter is not None else [0]
    if not isinstance(n, dict) or depth > MAX_DEPTH or counter[0] >= MAX_NODES:
        return None
    t = str(n.get("type") or "").lower()
    if t not in ("frame", "rectangle", "ellipse", "text", "line"):
        return None
    counter[0] += 1
    out = {"type": t, "name": str(n.get("name") or t.title())[:60]}
    out["width"] = _num(n.get("width"), 1, 4000, 120 if t != "line" else 100)
    out["height"] = _num(n.get("height"), 1, 4000, 40) if t != "line" else 0
    if n.get("x") is not None and n.get("y") is not None:
        out["x"] = _num(n.get("x"), -4000, 4000, 0); out["y"] = _num(n.get("y"), -4000, 4000, 0)
    for k in ("fill", "stroke"):
        c = _col(n.get(k))
        if c:
            out[k] = c
    if n.get("strokeWeight") is not None:
        out["strokeWeight"] = _num(n.get("strokeWeight"), 0, 40, 1)
    if n.get("radius") is not None:
        out["radius"] = _num(n.get("radius"), 0, 999, 0)
    if n.get("opacity") is not None:
        out["opacity"] = _num(n.get("opacity"), 0, 1, 1)
    if t == "text":
        out["text"] = str(n.get("text") or "Text")[:200]
        out["fontSize"] = _num(n.get("fontSize"), 8, 160, 16)
        out["bold"] = bool(n.get("bold"))
        c = _col(n.get("textColor"))
        if c and not out.get("fill"):
            out["fill"] = c
    if t == "frame":
        lay = str(n.get("layout") or "").lower()
        if lay in ("horizontal", "vertical"):
            out["layout"] = lay
            out["gap"] = _num(n.get("gap"), 0, 400, 8)
            pad = n.get("padding")
            if isinstance(pad, (list, tuple)) and len(pad) == 4:
                out["padding"] = [_num(p, 0, 400, 0) for p in pad]
            else:
                out["padding"] = _num(pad, 0, 400, 0)
            for k in ("mainAlign", "crossAlign"):
                v = str(n.get(k) or "")
                if v in ("min", "center", "max", "spaceBetween"):
                    out[k] = v
        kids = []
        for c in (n.get("children") or []):
            cn = clean_node(c, depth + 1, counter)
            if cn:
                kids.append(cn)
        if kids:
            out["children"] = kids
    return out


def plan_asset(prompt: str, mode: str = "auto", context: dict | None = None, images: list | None = None) -> dict:
    prompt = (prompt or "").strip()[:900]
    if not prompt:
        raise RuntimeError("describe the asset you want first")
    key = _key()
    if not key:
        raise RuntimeError("the AI asset generator needs a Gemini API key (GEMINI_API_KEY) on the server")
    mode = mode if mode in ("auto", "layout", "image") else "auto"
    ctx = ""
    if isinstance(context, dict) and context:
        ctx = "\nContext: " + ", ".join(f"{k}={v}" for k, v in context.items() if v not in (None, "", []))
    force = {"layout": "\nThe user wants EDITABLE LAYERS (kind=layout).", "image": "\nThe user wants a PICTURE (kind=image).", "auto": ""}[mode]
    plan = _gemini_json("Request: " + prompt + ctx + force, key, images)
    kind = str(plan.get("kind") or ("image" if mode == "image" else "layout"))
    name = str(plan.get("name") or prompt[:40])[:60]
    if kind == "image":
        aspect = plan.get("aspect") if plan.get("aspect") in ("1:1", "16:9", "4:3", "9:16") else "1:1"
        ip = str(plan.get("prompt") or prompt)[:1200]
        png = generate_image(ip, aspect, key)
        return {"ok": True, "kind": "image", "name": name, "aspect": aspect, "data": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}
    root = clean_node(plan.get("root") or plan)
    if not root:
        raise RuntimeError("the AI returned a plan I could not use; try rephrasing")
    count = [0]
    def _cnt(n):
        count[0] += 1
        for c in n.get("children") or []:
            _cnt(c)
    _cnt(root)
    return {"ok": True, "kind": "layout", "name": name, "root": root, "layers": count[0]}


def generate_image(prompt: str, aspect: str, key: str) -> bytes:
    from ai_asset_gen import _generate_via_gemini_rest
    tmp = Path(tempfile.mkdtemp(prefix="wbai_")) / "raw.png"
    try:
        _generate_via_gemini_rest(key, prompt, aspect, tmp)
        return tmp.read_bytes()
    finally:
        try:
            tmp.unlink(); tmp.parent.rmdir()
        except Exception:
            pass


EDIT_GUIDE = """You are the per-layer AI of FigCraft Studio's Workbench. The user clicked the AI button on ONE specific layer (the TARGET) and tells you what to do with it: modify it, restyle it, move it anywhere, add things to it, remove it, or replace it. Answer with ONE JSON object only:
{"say":"one short sentence describing what you did","ops":[ ... ]}
Each op is one of (ids are numbers taken ONLY from the TARGET tree or the LAYERS list):
{"op":"set","id":N,"props":{"name":s,"fill":"#RRGGBB"|"none","stroke":"#RRGGBB"|"none","strokeWeight":n,"cornerRadius":n,"opacity":0..1,"width":n,"height":n,"x":n,"y":n,"visible":bool,"text":s,"fontSize":n,"fontStyle":"Bold"|"Regular","layout":"horizontal"|"vertical"|"none","gap":n,"padding":n}}   (x/y are relative to the layer's parent)
{"op":"move_into","id":N,"parent":P,"x":n,"y":n}   (reparent into another frame/layer P, then place at x,y inside it)
{"op":"add","parent":P,"node":<node>}   (build a new layer tree inside P; <node> as: {"type":"frame|rectangle|ellipse|text|line","name":s,"width":n,"height":n,"x":n,"y":n,"fill":"#RRGGBB","stroke":..,"strokeWeight":n,"radius":n,"text":s,"fontSize":n,"bold":bool,"layout":"horizontal|vertical","gap":n,"padding":n,"mainAlign":..,"crossAlign":..,"children":[<node>]}; omit x/y for children of auto-layout frames)
{"op":"delete","id":N}
Rules: prefer the smallest change that does what was asked. "Go anywhere" = use x/y or move_into with the LAYERS list (each has id, name, parent, x, y, w, h in the parent's coordinates). Never touch ids that are not listed. Keep colours coherent with the TARGET's existing palette unless told otherwise. If the request is impossible or unclear, return {"say":"<why / what to clarify>","ops":[]}. JSON only."""


def plan_edit(prompt: str, target: dict, layers: list, images: list | None = None) -> dict:
    prompt = (prompt or "").strip()[:900]
    if not prompt:
        raise RuntimeError("tell the AI what to do with this layer")
    key = _key()
    if not key:
        raise RuntimeError("the AI needs a Gemini API key (GEMINI_API_KEY) on the server")
    text = "TARGET (the layer whose AI button was clicked):\n" + json.dumps(target)[:9000] + "\n\nLAYERS in the Workbench (id, name, parent, x, y, w, h):\n" + json.dumps(layers)[:6000] + "\n\nRequest: " + prompt
    plan = _gemini_json(text, key, images, EDIT_GUIDE)
    ops = []
    for o in (plan.get("ops") or [])[:30]:
        if isinstance(o, dict) and o.get("op") in ("set", "move_into", "add", "delete"):
            if o["op"] == "add":
                node = clean_node(o.get("node"))
                if not node:
                    continue
                o = {"op": "add", "parent": o.get("parent"), "node": node}
            ops.append(o)
    return {"ok": True, "say": str(plan.get("say") or "")[:240], "ops": ops}
