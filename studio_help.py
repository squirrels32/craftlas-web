#!/usr/bin/env python3
"""FigCraft Studio help assistant: answers general "how do I use the Studio?" questions with Gemini (text only, never edits anything)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

HELP_MODELS = ("gemini-3.5-flash", "gemini-2.5-flash", "gemini-flash-latest")

HELP_GUIDE = """You are the built-in help assistant of FigCraft Studio, a design tool that runs in a browser or the Android app and sits on the real FigCraft engine.
Answer questions about HOW TO USE the Studio. Be concise and practical (short steps, exact button names and shortcuts). If you are not sure, say so instead of guessing.
You cannot click buttons or change the design; you only explain. Do not invent features that are not listed below.

## Big picture
- Each app has its own Studio and its own FigCraft document (switch apps from the Apps menu in the top header).
- Real screens live on the main canvas. The WORKBENCH is a safe sandbox section on the same canvas: copies of assets and new layers live there, nothing is live until you Stage and Sync.
- Layer Tree / Workbench / Context are the three tabs at the bottom of the left panel.

## Getting things into the Workbench
- Layer Tree: alt-click or right-click an asset, or press the tool/box buttons on the focused row, to send it to the Workbench; a sandbox COPY is made immediately.
- Context tab: Ctrl+Click assets on the canvas to collect them in a Context (tabs let you keep several). In the Workbench header press the Copy context button (two squares) to pick a context; its ticked assets are copied into the Workbench.
- Copies never keep prototype links that point outside the Workbench.

## Entering and leaving
- Press the Workbench tab (or click the Workbench on the canvas) to go inside: the canvas shows only the Workbench, the top header is hidden, and the bottom bar becomes the Workbench tool bar.
- Press the Layer Tree tab to leave. The header comes back.

## Canvas (inside the Workbench)
- Left-click selects, left-drag moves. Shift-click or Ctrl-click adds/removes layers; drag on empty space to draw a selection box. Click empty space to clear.
- Pan: hold Space and drag, or drag with the middle mouse button. Scroll to zoom. Nothing zooms automatically when you select.
- Dragging snaps to neighbours (pink guides), shows distances, and snaps to equal spacing. Hold Ctrl while dragging to move freely.
- Resize: drag the 8 handles of a selected layer (Shift = keep proportions, Alt = from centre). Stretch the Workbench itself by dragging its right edge, bottom edge or bottom-right corner grips.
- Keyboard: Delete removes, Ctrl+Z / Ctrl+Y undo/redo, Ctrl+A select all, Ctrl+G group, Ctrl+Shift+G ungroup, Ctrl+D duplicate, arrows nudge (Shift = 10), Esc returns to the Move tool.

## Bottom tool bar
Move/Scale (V, K) | Frame/Section/Slice (F, Shift+S, S) | Shapes: Rectangle R, Line L, Arrow Shift+L, Ellipse O, Polygon, Star, Image Shift+I | Pen P (click points, Enter or double-click to finish) / Pencil Shift+P (freehand) | Text T | Comment C | Actions (lightning, Ctrl+/) searches commands that are safe inside the Workbench | modes: Draw (pencil), Design, Prototype (click a layer then the layer it should go to), Dev (shows the Code section) | Parent button selects the parent layer.
- Images: Shape menu > Image, or drag a file onto the canvas, or paste an image.
- Shift+A adds Auto Layout, Alt+Shift+A removes it, Ctrl+Alt+K makes a component.

## Right panel (Design / Prototype)
Shows when a layer is selected. Design: Position (alignment buttons, X/Y, rotation, flip, constraints), Layout (width/height with a proportion lock, hug/fill, Auto Layout None/Row/Column, gap, padding, clip), Appearance (opacity, radius, blend, visible), Text, Fill (add colours; Link... binds a variable or style), Stroke, Effects, Export (PNG, JPG, SVG, WEBP, PDF, Android XML at 1x-4x), Code (CSS). The two small buttons next to the name create a component and add a variant. With several layers selected it shows Align, Distribute (needs 3+), Group, Tidy up, Duplicate, Delete. Prototype tab lists a layer's links.

## Left panel inside the Workbench
- Layers: tree with type icons, search, eye (hide) and lock. Top-level rows are tagged COPY or NEW and have Stage and a delete button on hover.
- Assets: local components (Place drops an instance) and local styles (+ Colour/Text/Effect from the selected layer, Apply, delete).
- Variables: collections and variables (create, edit values, delete).
- Copies: every copy and new layer with Stage. For a new layer choose where it goes when synced: to the right of the screens, or into a chosen screen.

## Create with AI
- The sparkle button in the Workbench panel header (left of the Copy context button) opens Create with AI. Describe any asset (button, card, navbar, form, icon, hero image...). Choose Auto, Editable layers (real frames, text and shapes with Auto Layout) or Picture (a generated image). Optionally tick Match the selected layer's colours and size. The result appears in the Workbench as a NEW layer you can edit, stage and sync. One Ctrl+Z removes it.

## Stage and Sync
- Stage queues a copy or new layer. The Staging button (footer, next to the Workbench tab) lists what is queued; Sync all staged pushes it into the wireframe.
- A synced copy updates its original (styles, sizes, positions, layer order, added or deleted layers, turning a frame into a component). A new layer is added to the real page (or into the screen you chose). Original prototype links are never overwritten.
- The Studio only tracks and syncs the wireframe. Writing the real app's code is a separate step.

## Other tips
- Clear the Workbench by deleting copies with the X on a row.
- The Studio's undo is one shared history, so Undo can undo the last change even if it was made elsewhere.
- Touch use inside the Workbench is not available yet.
- If something looks stale, reload the page.
"""


TOUR_RULES = """

GUIDED TOURS: reply ONLY with JSON {"answer": "<short markdown answer>", "steps": [{"target": "<id>", "text": "<instruction, max 12 words>", "action": "click|type|see"}]}.
For how-to questions about clicking something in the UI, give 2-8 steps; each step lights up one thing the user must click (action click), type into (type), or just look at (see). Steps must follow the real click order (e.g. open a tool's menu arrow first, THEN pick the entry from the menu that just opened). Use ONLY these target ids (or "" if nothing fits). For pure knowledge questions, use "steps": [].
Valid targets:
"""


def _call(model: str, key: str, contents: list[dict], system: str, as_json: bool = False) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": dict({"temperature": 0.3, "maxOutputTokens": 1400}, **({"responseMimeType": "application/json"} if as_json else {})),
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("the assistant returned no answer")
    return text


def ask(question: str, history: list | None = None, context: dict | None = None, images: list | None = None) -> dict:
    question = (question or "").strip()[:1200]
    pics = []
    for im in (images or [])[:3]:                      # screenshots the user attached (base64, no data: prefix needed)
        try:
            mime = str((im or {}).get("mime") or "image/png")
            data = str((im or {}).get("data") or "")
            if "," in data[:80]:
                data = data.split(",", 1)[1]
            if mime.startswith("image/") and 100 < len(data) < 6_000_000:
                pics.append({"inline_data": {"mime_type": mime, "data": data}})
        except Exception:
            pass
    if not question and pics:
        question = "What is in this screenshot, and how does it relate to using FigCraft Studio?"
    if not question:
        raise RuntimeError("ask a question first")
    try:
        from ai_asset_gen import get_configured_gemini_key
        key = get_configured_gemini_key()
    except Exception:
        key = ""
    if not key:
        raise RuntimeError("the help assistant needs a Gemini API key (GEMINI_API_KEY) on the server")
    contents: list[dict] = []
    for m in (history or [])[-8:]:
        role = "model" if str((m or {}).get("role")) in ("model", "assistant", "ai") else "user"
        txt = str((m or {}).get("text") or "")[:1500]
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})
    ctx = ""
    targets: list = []
    if isinstance(context, dict) and context:
        context = dict(context)
        targets = [t for t in (context.pop("targets", None) or []) if isinstance(t, dict) and t.get("id")][:200]
    if isinstance(context, dict) and context:
        ctx = "\n(Current Studio state: " + ", ".join(f"{k}={v}" for k, v in context.items() if v not in (None, "")) + ")"
    contents.append({"role": "user", "parts": pics + [{"text": question + ctx + (("\n(The user attached %d screenshot(s) of their Studio screen; use them to answer.)" % len(pics)) if pics else "")}]})
    last: Exception | None = None
    system = HELP_GUIDE
    ids = {str(t["id"]) for t in targets}
    if targets:
        system += TOUR_RULES + "\n".join(f"- {t['id']}: {str(t.get('label') or '')[:110]}" for t in targets)
    for model in HELP_MODELS:
        try:
            raw = _call(model, key, contents, system, as_json=bool(targets))
            if targets:
                try:
                    obj = json.loads(raw)
                    steps = []
                    for st in (obj.get("steps") or [])[:8]:
                        tid = str((st or {}).get("target") or "")
                        txt = str((st or {}).get("text") or "").strip()
                        if txt:
                            steps.append({"target": tid if tid in ids else "", "text": txt[:160], "action": st.get("action") if st.get("action") in ("click", "type", "see") else "click"})
                    return {"ok": True, "answer": str(obj.get("answer") or "").strip() or raw, "steps": steps, "model": model}
                except Exception:
                    pass
            return {"ok": True, "answer": raw, "model": model}
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (400, 401, 403):
                break
        except Exception as exc:
            last = exc
    raise RuntimeError("the help assistant is unavailable right now (" + str(last)[:120] + ")")
