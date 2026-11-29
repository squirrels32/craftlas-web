#!/usr/bin/env python3
"""
Figma-Style Interactive Prototype Player (`▶ Play`) + In-Player Live Editor (`✎ Edit Live`)
for FigCraft Studio (v13 — Zero-Per-Click-API Cached Bundle & Low-Resource Engine).

Mounted at `/api/proto/*` via `handle_console_http_route`:
  - GET  /api/proto/player.js   -> Injects `▶ Play` header/dock button + `#protoPlayOverlay` UI
  - GET  /api/proto/bundle      -> Returns ALL screens, normalized hotspots & editable layers in ONE cached JSON payload (0 per-click API calls!)
  - GET  /api/proto/manifest    -> Lists all screen & modal frames across all pages
  - GET  /api/proto/frame       -> Single-frame fallback
  - GET  /api/proto/render.png  -> Renders crisp @2x single-frame PNG with immutable browser + LRU RAM cache
  - POST /api/proto/mutate      -> Applies atomic live edits (text, colors, radius, links, undo/redo/save) & auto-saves .figcraft
"""
import base64
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

MANIFEST_PATH = Path(__import__("os").environ.get("FIGCRAFT_MANIFEST") or Path(__file__).with_name("apps_manifest.json"))
PUBLIC_DIR = Path("/root/output/figcraft")

_proto_png_cache: OrderedDict[tuple[int, int, str], bytes] = OrderedDict()
_proto_bundle_cache: OrderedDict[tuple[int, int, int, int], bytes] = OrderedDict()
_proto_epoch_by_port: dict[int, int] = {}

_SESSION_CHANGES_FILE = Path("/tmp/figcraft_session_changes.json")
_reg_baseline_cache: dict[str, tuple[float, int, int]] = {}


def _get_registry_baseline_max(cfg: dict) -> tuple[int, int]:
    """Return (max_node_id, max_epoch) from wireframes/layer-registry.json."""
    app_dir = str(cfg.get("directory") or "")
    if not app_dir:
        return 0, 0
    reg_p = Path(app_dir) / "wireframes" / "layer-registry.json"
    if not reg_p.is_file():
        return 0, 0
    try:
        mt = reg_p.stat().st_mtime
        cached = _reg_baseline_cache.get(app_dir)
        if cached and cached[0] == mt:
            return cached[1], cached[2]
        raw = json.loads(reg_p.read_text("utf-8"))
        max_id = 0

        def _scan(obj) -> None:
            nonlocal max_id
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if isinstance(v, int) and not isinstance(v, bool) and (k in ("id", "frameId", "nodeId", "pageId") or ":" in str(k)):
                        if v > max_id:
                            max_id = v
                    else:
                        _scan(v)
            elif isinstance(obj, list):
                for it in obj:
                    _scan(it)

        _scan(raw)
        max_ep = max_id >> 32
        _reg_baseline_cache[app_dir] = (mt, max_id, max_ep)
        return max_id, max_ep
    except Exception:
        return 0, 0


def _app_sync_state_path(cfg: dict) -> Path | None:
    app_dir = str(cfg.get("directory") or "")
    if not app_dir:
        return None
    wf_dir = Path(app_dir) / "wireframes"
    if wf_dir.is_dir():
        return wf_dir / "app-sync-state.json"
    return None


def _load_or_init_app_sync_state(cfg: dict) -> dict:
    """Persistently track which wireframe layers are synced to app code vs wireframe-only (unsynced)."""
    reg_max_id, reg_max_ep = _get_registry_baseline_max(cfg)
    st_path = _app_sync_state_path(cfg)
    if st_path and st_path.is_file():
        try:
            st = json.loads(st_path.read_text("utf-8"))
            if isinstance(st, dict) and "syncedBaselineMaxId" in st:
                st.setdefault("syncedBaselineEpoch", int(st.get("syncedBaselineMaxId") or 0) >> 32)
                st.setdefault("syncedNodeIds", [])
                st.setdefault("unsyncedEdits", {})
                return st
        except Exception:
            pass

    init_st = {
        "appId": cfg.get("id") or "",
        "syncedBaselineMaxId": int(reg_max_id),
        "syncedBaselineEpoch": int(reg_max_ep),
        "syncedNodeIds": [],
        "unsyncedEdits": {},
    }
    if st_path:
        try:
            st_path.write_text(json.dumps(init_st, indent=2), encoding="utf-8")
        except Exception:
            pass
    return init_st


def _save_app_sync_state(cfg: dict, st: dict) -> None:
    st_path = _app_sync_state_path(cfg)
    if st_path:
        try:
            st_path.write_text(json.dumps(st, indent=2), encoding="utf-8")
        except Exception:
            pass


def _record_session_change(
    app_id: str,
    doc_id: int,
    node_ids: list[int] | tuple[int, ...],
    status: str,
    delete_ids: list[int] | None = None,
    cfg: dict | None = None,
) -> dict[str, str]:
    eff_cfg = cfg or _resolve_target_app(app_id, 0)
    st = _load_or_init_app_sync_state(eff_cfg)
    edits: dict[str, str] = dict(st.get("unsyncedEdits") or {})
    synced_list: set[str] = {str(x) for x in (st.get("syncedNodeIds") or [])}
    # Layers that only exist inside a Workbench sandbox copy are never "unsynced app changes".
    wb_copy_ids: set[int] = set()
    for _ent in (st.get("workbenchSandboxes") or {}).values():
        for _cv in ((_ent or {}).get("map") or {}).values():
            try:
                wb_copy_ids.add(int(_cv))
            except Exception:
                pass
    for _ent2 in (st.get("workbenchSandboxes") or {}).values():
        if (_ent2 or {}).get("captionId"):
            wb_copy_ids.add(int(_ent2["captionId"]))
    wb_copy_ids.update(int(_k) for _k in (st.get("workbenchCreations") or {}))
    _wsec = st.get("workbenchSection") or {}
    for _k in ("id", "titleId"):
        if _wsec.get(_k):
            wb_copy_ids.add(int(_wsec[_k]))
    if wb_copy_ids:
        node_ids = [n for n in (node_ids or []) if int(n or 0) not in wb_copy_ids]

    for did in (delete_ids or []):
        if did:
            sk_d = str(int(did))
            edits.pop(sk_d, None)
            synced_list.discard(sk_d)

    for nid in (node_ids or []):
        if not nid or int(nid) <= 0:
            continue
        sk = str(int(nid))
        # Modifying a previously synced node in wireframe makes it unsynced again until applied to app!
        if status != "added":
            synced_list.discard(sk)
        prev = edits.get(sk)
        if prev == "added" and status != "added":
            continue
        edits[sk] = status

    st["unsyncedEdits"] = edits
    st["syncedNodeIds"] = sorted(synced_list)
    _save_app_sync_state(eff_cfg, st)
    return edits


def _mark_nodes_synced_to_app(cfg: dict, node_ids: list[int]) -> dict:
    st = _load_or_init_app_sync_state(cfg)
    edits: dict[str, str] = dict(st.get("unsyncedEdits") or {})
    synced_set: set[str] = {str(x) for x in (st.get("syncedNodeIds") or [])}
    for nid in (node_ids or []):
        if not nid or int(nid) <= 0:
            continue
        sk = str(int(nid))
        edits.pop(sk, None)
        synced_set.add(sk)
    st["unsyncedEdits"] = edits
    st["syncedNodeIds"] = sorted(synced_set)
    _save_app_sync_state(cfg, st)
    return st


def _collect_subtree_ids(node: dict | None) -> list[int]:
    out: list[int] = []

    def _w(n: dict | None) -> None:
        if not isinstance(n, dict):
            return
        if n.get("id"):
            out.append(int(n["id"]))
        for ch in (n.get("children") or []):
            _w(ch)

    _w(node)
    return out


def _compute_page_session_changes(app_id: str, doc_id: int, cfg: dict, nodes: list[dict] | None) -> dict[str, str]:
    st = _load_or_init_app_sync_state(cfg)
    max_id = int(st.get("syncedBaselineMaxId") or 0)
    max_ep = int(st.get("syncedBaselineEpoch") or 0)
    synced_set = {str(x) for x in (st.get("syncedNodeIds") or [])}
    result: dict[str, str] = {}
    for k, v in (st.get("unsyncedEdits") or {}).items():
        if isinstance(v, str) and v and str(k) not in synced_set:
            result[str(k)] = v

    def _scan_nodes(nlist: list[dict] | None) -> None:
        for n in (nlist or []):
            if not isinstance(n, dict) or not n.get("id"):
                continue
            nid = int(n["id"])
            sk = str(nid)
            if sk not in synced_set:
                is_wireframe_only = False
                if max_id > 0:
                    if max_ep > 0:
                        is_wireframe_only = (nid >> 32) > max_ep
                    else:
                        is_wireframe_only = nid > (max_id + 128)
                if is_wireframe_only:
                    result[sk] = "added"
            if n.get("children"):
                _scan_nodes(n["children"])

    _scan_nodes(nodes)
    return result


def _wb_item_meta(mcp_port: int, doc_id: int, st: dict) -> dict:
    """Name/type/child count for each Workbench item, so the page can always draw its row."""
    out: dict = {}
    for x in (st.get("workbenchItems") or []):
        try:
            i = int(x)
        except Exception:
            continue
        try:
            n = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": i, "depth": 0, "fields": ["name", "type"]})
            if isinstance(n, dict) and n.get("id"):
                out[str(i)] = {"id": i, "name": n.get("name"), "type": n.get("type"), "childCount": n.get("childCount") or 0}
            else:
                out[str(i)] = {"id": i, "missing": True}
        except Exception:
            out[str(i)] = {"id": i, "missing": True}
    return out


def _build_full_unsynced_state_payload(mcp_port: int, doc_id: int, cfg: dict) -> dict:
    st = _load_or_init_app_sync_state(cfg)
    all_nodes: list[dict] = []
    try:
        insp_all = _mcp_call_json(
            mcp_port,
            "inspect_document",
            {"document": doc_id, "allPages": True, "depth": 14, "fields": ["name", "type"]},
        )
        for pg in (insp_all.get("pages") or []):
            if str(pg.get("name") or "").startswith("WB \u00b7 "):
                continue                    # workbench pages are scratch work, never unsynced app changes
            all_nodes.extend(pg.get("children") or [])
    except Exception:
        pass
    unsynced_map = _compute_page_session_changes(str(cfg.get("id") or ""), doc_id, cfg, all_nodes)
    try:                                   # nothing inside the Workbench section is an "unsynced change": it is scratch work
        _secid = int((st.get("workbenchSection") or {}).get("id") or 0)
        if _secid and unsynced_map:
            _inside: set[str] = set()
            def _collect(n, on):
                if not isinstance(n, dict):
                    return
                on = on or (int(n.get("id") or 0) == _secid)
                if on and n.get("id"):
                    _inside.add(str(n["id"]))
                for c in n.get("children") or []:
                    _collect(c, on)
            for _n in all_nodes:
                _collect(_n, False)
            unsynced_map = {k: v for k, v in unsynced_map.items() if str(k) not in _inside}
    except Exception:
        pass
    return {
        "ok": True,
        "appId": cfg.get("id") or "",
        "syncedBaselineMaxId": int(st.get("syncedBaselineMaxId") or 0),
        "syncedBaselineEpoch": int(st.get("syncedBaselineEpoch") or 0),
        "syncedNodeIds": list(st.get("syncedNodeIds") or []),
        "sessionChanges": unsynced_map,
        "workbenchItems": [int(x) for x in (st.get("workbenchItems") or []) if str(x).lstrip("-").isdigit()],
        "workbenchNodes": _wb_item_meta(mcp_port, doc_id, st),
    }


def _mcp_call_raw(mcp_port: int, tool_name: str, arguments: dict) -> dict:
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": int(time.time() * 1000) % 1_000_000,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{mcp_port}/mcp",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=35) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "error" in payload:
        raise RuntimeError(str(payload["error"]))
    res = payload.get("result") or {}
    if res.get("isError"):
        raise RuntimeError(str(res))
    return res


def _mcp_call_json(mcp_port: int, tool_name: str, arguments: dict):
    res = _mcp_call_raw(mcp_port, tool_name, arguments)
    for item in (res.get("content") or []):
        if item.get("type") == "text":
            txt = item.get("text") or ""
            try:
                return json.loads(txt)
            except Exception:
                return txt
    return {}


def _resolve_target_app(app_id: str, studio_port: int) -> dict:
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    apps = manifest.get("apps") or {}
    if app_id == "hextech-shield-tv" and "hextech-shield-tv-dev" in apps:
        return apps["hextech-shield-tv-dev"]
    if app_id and app_id in apps:
        return apps[app_id]
    for cfg in apps.values():
        if studio_port and studio_port in (cfg.get("httpsPort"), cfg.get("httpPort")):
            return cfg
    return apps.get("expo-ui") or next(iter(apps.values()))


def _find_doc_id(mcp_port: int, doc_substr: str) -> int:
    docs = _mcp_call_json(mcp_port, "run_command", {"command": "doc.list", "params": {}})
    if isinstance(docs, list):
        for d in docs:
            if doc_substr and doc_substr in (d.get("name") or ""):
                return int(d["id"])
        if docs:
            return int(docs[-1]["id"])
    return 1


def _frame_sort_tuple(nm: str, x: float, y: float) -> tuple:
    m_scr = re.match(r"^(\d+)\.(\d+)([a-zA-Z]?)\b", nm)
    if m_scr:
        return (0, int(m_scr.group(1)), 0, int(m_scr.group(2)), m_scr.group(3).lower(), 0.0, 0.0)
    m_mod = re.match(r"^(\d+)\.M(\d+)([a-zA-Z]?)\b", nm, re.IGNORECASE)
    if m_mod:
        return (0, int(m_mod.group(1)), 1, int(m_mod.group(2)), m_mod.group(3).lower(), 0.0, 0.0)
    return (1, 0, 0, 0, "", round(y / 240.0), round(x))


def _extract_code(nm: str) -> str:
    m = re.match(r"^([0-9]+\.[A-Za-z0-9]+)\b", (nm or "").strip())
    return m.group(1) if m else ""


def _parse_first_click_interaction(node: dict) -> tuple[str | None, int | None, str]:
    for inter in (node.get("interactions") or []):
        trig = (inter.get("trigger") or {}).get("type", "onClick")
        if trig not in ("onClick", "onPress", "mouseDown", "mouseUp"):
            continue
        trans = (inter.get("transition") or {}).get("type", "instant")
        actions = list(inter.get("actions") or [])
        if not actions and inter.get("action"):
            actions = [inter["action"]]
        if not actions and inter.get("dest"):
            actions = [{"type": "navigate", "dest": inter["dest"]}]
        for act in actions:
            atype = act.get("type", "navigate")
            dest = act.get("dest")
            if atype in ("navigate", "openOverlay", "swapOverlay", "closeOverlay", "back"):
                return atype, (int(dest) if dest is not None else None), str(trans)
    return None, None, "instant"


def _parse_var_actions(node: dict) -> list:
    """setVariable actions on a click (e.g. a category row that selects itself and deselects the rest)."""
    out = []
    for inter in (node.get("interactions") or []):
        trig = (inter.get("trigger") or {}).get("type", "onClick")
        if trig not in ("onClick", "onPress", "mouseDown", "mouseUp"):
            continue
        acts = list(inter.get("actions") or []) or ([inter["action"]] if inter.get("action") else [])
        for act in acts:
            if act.get("type") == "setVariable" and act.get("variable") is not None:
                out.append({"variable": act.get("variable"), "value": act.get("value")})
    return out


def _first_paint_hex(paints) -> str:
    if not isinstance(paints, list):
        return ""
    for p in paints:
        if isinstance(p, dict) and p.get("visible", True) is not False:
            c = p.get("color")
            if isinstance(c, str) and c.startswith("#"):
                return c[:7]
    return ""


def _compute_node_bleed_margins(node: dict) -> tuple[float, float, float, float]:
    """Return (leftBleed, topBleed, rightBleed, bottomBleed) around node.absoluteBounds matching FigCraft screenshot renderer."""
    left_b = top_b = right_b = bottom_b = 0.0

    strokes = node.get("strokes") or []
    has_vis_stroke = any((s.get("visible") is not False) for s in strokes if isinstance(s, dict))
    sw = float(node.get("strokeWeight") or 0.0)
    if has_vis_stroke and sw > 0.0:
        align = str(node.get("strokeAlign") or "inside").lower()
        over = sw if align == "outside" else (0.5 * sw if align == "center" else 0.0)
        if over > 0.0:
            left_b = max(left_b, over)
            top_b = max(top_b, over)
            right_b = max(right_b, over)
            bottom_b = max(bottom_b, over)

    for eff in (node.get("effects") or []):
        if not isinstance(eff, dict) or eff.get("visible") is False:
            continue
        etype = str(eff.get("type") or "")
        if etype in ("dropShadow", "layerBlur"):
            rad = max(0.0, float(eff.get("radius") or 0.0))
            spread = float(eff.get("spread") or 0.0) if etype == "dropShadow" else 0.0
            bleed = max(0.0, 1.5 * rad + spread)
            ox = oy = 0.0
            if etype == "dropShadow":
                off = eff.get("offset")
                if isinstance(off, (list, tuple)) and len(off) >= 2:
                    ox = float(off[0] or 0.0)
                    oy = float(off[1] or 0.0)
                elif isinstance(off, dict):
                    ox = float(off.get("x") or 0.0)
                    oy = float(off.get("y") or 0.0)
            left_b = max(left_b, bleed - ox)
            right_b = max(right_b, bleed + ox)
            top_b = max(top_b, bleed - oy)
            bottom_b = max(bottom_b, bleed + oy)

    return left_b, top_b, right_b, bottom_b


def _compute_render_bounds(nodes: list[dict]) -> dict | None:
    """Compute exact rendered bounding box (including dropShadow, layerBlur & outer/center stroke bleed) across visible nodes."""
    xs: list[float] = []
    ys: list[float] = []
    x2s: list[float] = []
    y2s: list[float] = []

    def _walk_rb(nlist: list[dict] | None, clip_rect: tuple[float, float, float, float] | None) -> None:
        for n in (nlist or []):
            if not isinstance(n, dict) or n.get("visible") is False:
                continue
            ab = n.get("absoluteBounds")
            if ab and ab.get("width") is not None and ab.get("height") is not None:
                w = float(ab["width"])
                h = float(ab["height"])
                if w > 0.0 or h > 0.0:
                    x = float(ab["x"])
                    y = float(ab["y"])
                    lb, tb, rb, bb = _compute_node_bleed_margins(n)
                    nx1 = x - lb
                    ny1 = y - tb
                    nx2 = x + w + rb
                    ny2 = y + h + bb
                    if clip_rect is not None:
                        cx1, cy1, cx2, cy2 = clip_rect
                        nx1 = max(nx1, cx1)
                        ny1 = max(ny1, cy1)
                        nx2 = min(nx2, cx2)
                        ny2 = min(ny2, cy2)
                    if nx2 > nx1 and ny2 > ny1:
                        xs.append(nx1)
                        ys.append(ny1)
                        x2s.append(nx2)
                        y2s.append(ny2)

                    child_clip = clip_rect
                    if n.get("clip"):
                        geom = (x, y, x + w, y + h)
                        if child_clip is not None:
                            child_clip = (
                                max(child_clip[0], geom[0]),
                                max(child_clip[1], geom[1]),
                                min(child_clip[2], geom[2]),
                                min(child_clip[3], geom[3]),
                            )
                        else:
                            child_clip = geom
                    if n.get("children"):
                        _walk_rb(n["children"], child_clip)
                    continue
            if n.get("children"):
                _walk_rb(n["children"], clip_rect)

    _walk_rb(nodes, None)
    if not xs:
        return None
    min_x, min_y = min(xs), min(ys)
    max_x, max_y = max(x2s), max(y2s)
    return {
        "minX": min_x,
        "minY": min_y,
        "width": max(1.0, max_x - min_x),
        "height": max(1.0, max_y - min_y),
    }


def _extract_frame_data_from_node(node: dict, doc_id: int, undo_cnt: int, ep: int) -> dict:
    frame_id = int(node["id"])
    ab = node.get("absoluteBounds") or {}
    geom_x = float(ab.get("x") if ab.get("x") is not None else (node.get("x") or 0.0))
    geom_y = float(ab.get("y") if ab.get("y") is not None else (node.get("y") or 0.0))
    geom_w = max(1.0, float(ab.get("width") or node.get("width") or 390.0))
    geom_h = max(1.0, float(ab.get("height") or node.get("height") or 844.0))

    rb = _compute_render_bounds([node])
    if rb:
        fx = float(rb["minX"])
        fy = float(rb["minY"])
        fw = max(1.0, float(rb["width"]))
        fh = max(1.0, float(rb["height"]))
    else:
        fx, fy, fw, fh = geom_x, geom_y, geom_w, geom_h

    bleed_l = round(max(0.0, geom_x - fx), 2)
    bleed_t = round(max(0.0, geom_y - fy), 2)
    has_bleed = bool(bleed_l > 0.2 or bleed_t > 0.2 or (fw - geom_w) > 0.4 or (fh - geom_h) > 0.4)

    hotspots: list[dict] = []
    layers: list[dict] = []

    def _find_first_text_child(cur: dict) -> tuple[int | None, str]:
        for c in (cur.get("children") or []):
            if c.get("visible") is False:
                continue
            if c.get("type") == "TEXT" and c.get("characters") is not None:
                return int(c["id"]), str(c.get("characters") or "")
        for c in (cur.get("children") or []):
            if c.get("visible") is False:
                continue
            tid, tval = _find_first_text_child(c)
            if tid is not None:
                return tid, tval
        return None, ""

    def _norm_layout(val) -> str:
        if isinstance(val, str) and val in ("vertical", "horizontal", "grid"):
            return val
        if isinstance(val, dict):
            return str(val.get("mode") or val.get("type") or "vertical")
        return ""

    def _walk(cur: dict, depth: int, parent_id: int = 0, parent_layout: str = "", child_idx: int = 0, sibling_cnt: int = 1) -> None:
        if cur.get("visible") is False:
            return
        cab = cur.get("absoluteBounds") or {}
        cw = float(cab.get("width") or 0.0)
        ch_h = float(cab.get("height") or 0.0)
        rx = round(float(cab.get("x") if cab.get("x") is not None else fx) - fx, 2)
        ry = round(float(cab.get("y") if cab.get("y") is not None else fy) - fy, 2)
        rw = round(cw, 2)
        rh = round(ch_h, 2)

        atype, dest_id, trans = _parse_first_click_interaction(cur)
        var_acts = _parse_var_actions(cur)
        if not atype and var_acts:
            atype = "setVariable"
        nid = int(cur["id"])
        nm = (cur.get("name") or "").strip()
        ntype = cur.get("type") or "FRAME"
        cur_layout = _norm_layout(cur.get("layout"))

        if depth >= 1 and rw > 1 and rh > 1:
            child_tid, child_txt = (None, "")
            if ntype != "TEXT":
                child_tid, child_txt = _find_first_text_child(cur)

            disp_name = nm or (str(cur.get("characters") or "")[:28]) or (child_txt[:28] if child_txt else f"#{nid}")

            if atype:
                hotspots.append({
                    "id": nid,
                    "name": disp_name,
                    "label": child_txt[:36] if child_txt else disp_name,
                    "type": ntype,
                    "rx": rx,
                    "ry": ry,
                    "rw": rw,
                    "rh": rh,
                    "actionType": atype,
                    "destId": dest_id,
                    "transition": trans,
                    "varActions": var_acts,
                })

            cr = cur.get("cornerRadius")
            cr_num = round(float(cr), 1) if isinstance(cr, (int, float)) else 0
            fs = cur.get("fontSize")
            fs_num = round(float(fs), 1) if isinstance(fs, (int, float)) else 0

            layers.append({
                "id": nid,
                "parentId": parent_id,
                "parentLayout": parent_layout,
                "layout": cur_layout,
                "lay": ({k: (cur.get("layout") or {}).get(k) for k in ("gap", "padding", "mainAlign", "crossAlign", "wrap")} if isinstance(cur.get("layout"), dict) else {}),
                "childIndex": child_idx,
                "siblingCount": sibling_cnt,
                "depth": depth,
                "name": disp_name,
                "type": ntype,
                "x": round(float(cur.get("x") or 0.0), 1),
                "y": round(float(cur.get("y") or 0.0), 1),
                "rx": rx,
                "ry": ry,
                "rw": rw,
                "rh": rh,
                "characters": cur.get("characters") if ntype == "TEXT" else None,
                "childTextId": child_tid,
                "childText": child_txt if child_tid else None,
                "fillHex": _first_paint_hex(cur.get("fills")),
                "strokeHex": _first_paint_hex(cur.get("strokes")),
                "cornerRadius": cr_num,
                "fontSize": fs_num,
                "opacity": round(float(cur.get("opacity") if cur.get("opacity") is not None else 1.0), 2),
                "actionType": atype or "none",
                "destId": dest_id,
            })

        vis_children = [c for c in (cur.get("children") or []) if c.get("visible") is not False]
        scnt = len(vis_children)
        for idx_c, child in enumerate(vis_children):
            _walk(child, depth + 1, nid, cur_layout, idx_c, scnt)

    _walk(node, 0, 0, "", 0, 1)
    # Sort hotspots largest-area-first so nested inner pills/buttons always sit ON TOP in DOM stacking!
    hotspots.sort(key=lambda h: -(h["rw"] * h["rh"]))

    rev = f"{doc_id}:{frame_id}:u{undo_cnt}:e{ep}"
    return {
        "ok": True,
        "documentId": doc_id,
        "rev": rev,
        "frame": {
            "id": frame_id,
            "name": (node.get("name") or "").strip(),
            "code": _extract_code(node.get("name") or ""),
            "width": round(fw, 1),
            "height": round(fh, 1),
            "logicalWidth": round(geom_w, 1),
            "logicalHeight": round(geom_h, 1),
            "bleedLeft": bleed_l,
            "bleedTop": bleed_t,
            "hasRenderBleed": has_bleed,
            "fillHex": _first_paint_hex(node.get("fills")) or "#090b10",
        },
        "hotspots": hotspots,
        "layers": layers,
    }


def _build_bundle_bytes(mcp_port: int, doc_id: int, cfg: dict) -> bytes:
    insp_meta = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 0})
    undo_cnt = len(((insp_meta.get("history") or {}).get("undo")) or [])
    ep = _proto_epoch_by_port.get(mcp_port, 0)
    cache_key = (mcp_port, doc_id, undo_cnt, ep)

    if cache_key in _proto_bundle_cache:
        _proto_bundle_cache.move_to_end(cache_key)
        return _proto_bundle_cache[cache_key]

    insp = _mcp_call_json(
        mcp_port,
        "inspect_document",
        {
            "document": doc_id,
            "allPages": True,
            "depth": 1,
            "fields": ["name", "type", "x", "y", "width", "height", "absoluteBounds"],
        },
    )

    manifest_frames = []
    frames_by_id: dict[str, dict] = {}
    node_fields = [
        "name", "type", "visible", "clip", "opacity", "x", "y", "width", "height", "layout",
        "absoluteBounds", "fills", "strokes", "strokeWeight", "strokeAlign", "effects", "cornerRadius",
        "characters", "fontSize", "fontStyle", "interactions",
    ]

    for page in (insp.get("pages") or []):
        pname = (page.get("name") or "").strip()
        if pname.startswith("00"):
            continue
        pid = int(page["id"])
        raw_items = []
        for ch in (page.get("children") or []):
            if ch.get("type") != "FRAME":
                continue
            nm = (ch.get("name") or "").strip()
            ab = ch.get("absoluteBounds") or {}
            cx = float(ab.get("x") if ab.get("x") is not None else (ch.get("x") or 0))
            cy = float(ab.get("y") if ab.get("y") is not None else (ch.get("y") or 0))
            cw = float(ab.get("width") or ch.get("width") or 390)
            ch_h = float(ab.get("height") or ch.get("height") or 844)
            has_code = bool(re.match(r"^\d{2}\.[0-9A-Za-z]+\b", nm))
            if not has_code and cy <= 115 and ch_h <= 165:
                continue
            raw_items.append((cx, cy, cw, ch_h, ch))

        raw_items.sort(key=lambda t: _frame_sort_tuple(t[4].get("name") or "", t[0], t[1]))
        for cx, cy, cw, ch_h, ch in raw_items:
            nm = (ch.get("name") or "").strip()
            fid = int(ch["id"])
            is_mod = bool(re.search(r"^\d{2}\.M\d+\b|\bModal\b|\bOverlay\b|\bDrawer\b", nm, re.IGNORECASE))
            manifest_frames.append({
                "id": fid,
                "code": _extract_code(nm),
                "name": nm,
                "pageId": pid,
                "pageName": pname,
                "width": round(cw, 1),
                "height": round(ch_h, 1),
                "isModal": is_mod,
            })
            full_frame_node = _mcp_call_json(
                mcp_port,
                "get_node",
                {"document": doc_id, "id": fid, "depth": 14, "fields": node_fields},
            )
            if isinstance(full_frame_node, dict) and full_frame_node.get("id"):
                frames_by_id[str(fid)] = _extract_frame_data_from_node(full_frame_node, doc_id, undo_cnt, ep)

    slug = cfg.get("slug") or "app"
    payload = {
        "ok": True,
        "documentId": doc_id,
        "documentName": insp.get("name") or "",
        "rev": f"{doc_id}:u{undo_cnt}:e{ep}",
        "downloadUrl": f"/figcraft/{slug}-complete-wireframe.figcraft",
        "frames": manifest_frames,
        "framesById": frames_by_id,
    }
    encoded = json.dumps(payload).encode("utf-8")
    _proto_bundle_cache[cache_key] = encoded
    while len(_proto_bundle_cache) > 12:
        _proto_bundle_cache.popitem(last=False)
    return encoded


def _build_manifest(mcp_port: int, doc_id: int, cfg: dict) -> dict:
    raw = json.loads(_build_bundle_bytes(mcp_port, doc_id, cfg).decode("utf-8"))
    return {
        "ok": True,
        "documentId": raw["documentId"],
        "documentName": raw["documentName"],
        "rev": raw["rev"],
        "frames": raw["frames"],
    }


def _build_frame_payload(mcp_port: int, doc_id: int, frame_id: int, cfg: dict) -> dict:
    raw = json.loads(_build_bundle_bytes(mcp_port, doc_id, cfg).decode("utf-8"))
    found = (raw.get("framesById") or {}).get(str(frame_id))
    if found:
        return found
    node = _mcp_call_json(
        mcp_port,
        "get_node",
        {
            "document": doc_id,
            "id": frame_id,
            "depth": 12,
            "fields": [
                "name", "type", "visible", "clip", "opacity", "x", "y", "width", "height", "layout",
                "absoluteBounds", "fills", "strokes", "strokeWeight", "strokeAlign", "effects", "cornerRadius",
                "characters", "fontSize", "fontStyle", "interactions",
            ],
        },
    )
    ep = _proto_epoch_by_port.get(mcp_port, 0)
    return _extract_frame_data_from_node(node, doc_id, 0, ep)


def _render_frame_png(mcp_port: int, doc_id: int, frame_id: int, rev: str) -> bytes:
    cache_key = (mcp_port, frame_id, rev)
    if rev and cache_key in _proto_png_cache:
        _proto_png_cache.move_to_end(cache_key)
        return _proto_png_cache[cache_key]

    res = _mcp_call_raw(
        mcp_port,
        "screenshot",
        {"document": doc_id, "ids": [frame_id], "maxSize": 2400, "scale": 2},
    )
    for item in (res.get("content") or []):
        if item.get("type") == "image" and item.get("data"):
            png = base64.b64decode(item["data"])
            if rev:
                _proto_png_cache[cache_key] = png
                while len(_proto_png_cache) > 96:
                    _proto_png_cache.popitem(last=False)
            return png
    return b""


def _invalidate_port_cache(mcp_port: int) -> int:
    ep = _proto_epoch_by_port.get(mcp_port, 0) + 1
    _proto_epoch_by_port[mcp_port] = ep
    for k in [k for k in _proto_png_cache if k[0] == mcp_port]:
        _proto_png_cache.pop(k, None)
    for k in [k for k in _proto_bundle_cache if k[0] == mcp_port]:
        _proto_bundle_cache.pop(k, None)
    return ep


def _auto_save_figcraft(mcp_port: int, doc_id: int, cfg: dict) -> None:
    try:
        slug = cfg["slug"]
        proj_p = Path(cfg["directory"]) / "wireframes" / f"{slug}-complete-wireframe.figcraft"
        pub_p = PUBLIC_DIR / f"{slug}-complete-wireframe.figcraft"
        _mcp_call_raw(mcp_port, "save_file", {"document": doc_id, "path": str(proj_p)})
        if pub_p.parent.exists():
            _mcp_call_raw(mcp_port, "save_file", {"document": doc_id, "path": str(pub_p)})
    except Exception:
        pass


PROTO_PLAYER_JS = r"""(function(){
  if (window.__figcraftProtoPlayerV28) return;
  window.__figcraftProtoPlayerV12 = true;
  window.__figcraftProtoPlayerV13 = true;
  window.__figcraftProtoPlayerV14 = true;
  window.__figcraftProtoPlayerV15 = true;
  window.__figcraftProtoPlayerV16 = true;
  window.__figcraftProtoPlayerV17 = true;
  window.__figcraftProtoPlayerV18 = true;
  window.__figcraftProtoPlayerV19 = true;
  window.__figcraftProtoPlayerV20 = true;
  window.__figcraftProtoPlayerV21 = true;
  window.__figcraftProtoPlayerV22 = true;
  window.__figcraftProtoPlayerV23 = true;
  window.__figcraftProtoPlayerV24 = true;
  window.__figcraftProtoPlayerV25 = true;
  window.__figcraftProtoPlayerV26 = true;
  window.__figcraftProtoPlayerV27 = true;
  window.__figcraftProtoPlayerV28 = true;

  var PROXY_BASE = location.protocol + '//' + location.hostname + ':' + (location.protocol === 'http:' ? (window.FC_PROXY_HTTP_PORT || 8082) : (window.FC_PROXY_HTTPS_PORT || 8445));
  var PORT_MAP = {
    8445: 'expo-ui', 8082: 'expo-ui',
    8451: 'hextech-shield-tv-dev', 8091: 'hextech-shield-tv-dev',
    8452: 'orchestrator_android', 8092: 'orchestrator_android',
    8453: 'flashcards', 8093: 'flashcards',
    8454: 'hextech_android', 8094: 'hextech_android',
    8455: 'vsc_ide', 8095: 'vsc_ide',
    8456: 'figcraft_android', 8096: 'figcraft_android'
  };
  var CUR_PORT = Number(location.port) || 8445;
  var CUR_APP = (typeof STUDIO_APP_ID === 'string' && STUDIO_APP_ID) ? STUDIO_APP_ID : (PORT_MAP[CUR_PORT] || 'expo-ui');
  if (CUR_APP === 'hextech-shield-tv') CUR_APP = 'hextech-shield-tv-dev';
  var IS_SELF_FC = CUR_APP === 'figcraft_android';

  ['proto-player-css-v13', 'proto-player-css-v14', 'proto-player-css-v15', 'proto-player-css-v16', 'proto-player-css-v17', 'proto-player-css-v18', 'proto-player-css-v19', 'proto-player-css-v20', 'proto-player-css-v21'].forEach(function(cid) {
    var oldEl = document.getElementById(cid);
    if (oldEl) oldEl.remove();
  });
  if (!document.getElementById('proto-player-css-v22')) {
    var st = document.createElement('style');
    st.id = 'proto-player-css-v22';
    st.textContent = `
      .icon-btn.play-proto-btn, #btnProtoPlay {
        background: rgba(16, 185, 129, 0.14) !important;
        border: 1px solid rgba(52, 211, 153, 0.48) !important;
        color: #6ee7b7 !important;
        font-weight: 600 !important;
        box-shadow: 0 0 18px -4px rgba(16, 185, 129, 0.35) !important;
      }
      .icon-btn.play-proto-btn:hover, #btnProtoPlay:hover {
        background: rgba(16, 185, 129, 0.24) !important;
        border-color: #34d399 !important;
        color: #ecfdf5 !important;
      }
      body.proto-play-open #geminiDrawer.gemini-drawer,
      body.overlay-drawers.proto-play-open #geminiDrawer.gemini-drawer {
        position: fixed !important;
        top: 56px !important;
        right: 12px !important;
        bottom: calc(max(12px, env(safe-area-inset-bottom, 12px)) + var(--fc-vv-kb, 0px)) !important;
        max-height: calc(100dvh - 68px - var(--fc-vv-kb, 0px)) !important;
        width: min(440px, calc(100vw - 24px)) !important;
        border: 1px solid rgba(255, 255, 255, 0.14) !important;
        border-radius: 14px !important;
        box-shadow: 0 28px 72px rgba(0, 0, 0, 0.85), 0 0 0 1px rgba(139, 92, 246, 0.20) !important;
        z-index: 120 !important;
        overflow: visible !important;
      }
      body.proto-play-open #geminiDrawer.gemini-drawer.wide,
      body.overlay-drawers.proto-play-open #geminiDrawer.gemini-drawer.wide {
        width: min(600px, calc(100vw - 24px)) !important;
      }
      body.proto-play-open #geminiDrawer .gem-hdr {
        border-radius: 14px 14px 0 0 !important;
      }
      body.proto-play-open #geminiDrawer .gem-composer {
        border-radius: 0 0 14px 14px !important;
      }
      #protoPlayOverlay {
        display: none; position: fixed; inset: 0; z-index: 88;
        background: radial-gradient(circle at center, #0e131d 0%, #06080d 100%);
        flex-direction: column; overflow: hidden; color: #e2e8f0;
        font-family: 'Inter', system-ui, -apple-system, sans-serif;
      }
      #protoPlayOverlay.open { display: flex; }
      .pp-topbar {
        height: 50px; min-height: 50px; padding: 0 12px;
        background: rgba(13, 17, 23, 0.92); backdrop-filter: blur(20px);
        border-bottom: 1px solid rgba(255, 255, 255, 0.09);
        display: flex; align-items: center; justify-content: space-between; gap: 8px;
        z-index: 15;
      }
      .pp-left, .pp-center, .pp-right {
        display: flex; align-items: center; gap: 6px; min-width: 0;
      }
      .pp-gem-wrap {
        position: relative; display: inline-flex; align-items: center;
      }
      .pp-gem-menu {
        display: none; position: absolute; right: 0; top: calc(100% + 7px);
        width: min(296px, calc(100vw - 24px));
        background: rgba(19, 20, 30, 0.98);
        backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
        border: 1px solid rgba(167, 139, 250, 0.35);
        border-radius: 12px; padding: 6px; z-index: 130;
        box-shadow: 0 20px 48px rgba(0, 0, 0, 0.82), 0 0 0 1px rgba(255,255,255,0.05);
        flex-direction: column; gap: 4px;
      }
      .pp-gem-menu.open { display: flex; }
      .pp-gem-menu-hdr {
        padding: 4px 8px 5px; font-size: 10px; font-weight: 800;
        letter-spacing: 0.06em; text-transform: uppercase; color: #94a3b8;
        border-bottom: 1px solid rgba(255,255,255,0.07); margin-bottom: 2px;
      }
      .pp-gem-opt {
        width: 100%; border-radius: 9px; padding: 8px 10px; text-align: left;
        border: 1px solid rgba(255,255,255,0.07); background: rgba(255,255,255,0.03);
        color: #f1f5f9; cursor: pointer; display: flex; flex-direction: column; gap: 2px;
        transition: all 0.14s ease; font-family: inherit;
      }
      .pp-gem-opt.opt-wire:hover {
        background: rgba(139, 92, 246, 0.18); border-color: rgba(167, 139, 250, 0.55);
      }
      .pp-gem-opt.opt-app:hover {
        background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.55);
      }
      .pp-gem-opt-title {
        font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: space-between; gap: 6px;
      }
      .pp-gem-opt-desc {
        font-size: 10.5px; color: #94a3b8; line-height: 1.35; font-weight: 400;
      }
      .pp-gem-split-box {
        padding: 9px; border-radius: 10px;
        background: rgba(13, 17, 26, 0.85); border: 1px solid rgba(167, 139, 250, 0.24);
        display: flex; flex-direction: column; gap: 7px;
      }
      .pp-gem-wire-btn {
        height: 34px; border-radius: 8px; border: 1px solid rgba(167, 139, 250, 0.52);
        background: rgba(139, 92, 246, 0.18); color: #ede9fe;
        font-size: 11.5px; font-weight: 700; cursor: pointer;
        display: inline-flex; align-items: center; justify-content: center; gap: 5px;
      }
      .pp-gem-wire-btn:hover { background: rgba(139, 92, 246, 0.28); border-color: #c4b5fd; color: #fff; }
      .pp-gem-app-btn {
        height: 34px; border-radius: 8px; border: 1px solid rgba(251, 191, 36, 0.52);
        background: rgba(245, 158, 11, 0.16); color: #fef3c7;
        font-size: 11.5px; font-weight: 700; cursor: pointer;
        display: inline-flex; align-items: center; justify-content: center; gap: 5px;
      }
      .pp-gem-app-btn:hover { background: rgba(245, 158, 11, 0.28); border-color: #fcd34d; color: #fff; }
      .pp-reg-box {
        position: absolute; pointer-events: none; z-index: 4; border-radius: 4px;
      }
      .pp-reg-box.is-from {
        border: 2px dashed #a78bfa; background: rgba(139, 92, 246, 0.14);
        box-shadow: 0 0 12px rgba(139, 92, 246, 0.35);
      }
      .pp-reg-box.is-to {
        border: 2px solid #34d399; background: rgba(16, 185, 129, 0.14);
        box-shadow: 0 0 14px rgba(16, 185, 129, 0.42);
      }
      .pp-reg-tag {
        position: absolute; top: -17px; left: -1px; padding: 1px 5px; border-radius: 4px;
        font-family: monospace; font-size: 9.5px; font-weight: 800; white-space: nowrap;
      }
      .pp-reg-box.is-from .pp-reg-tag { background: #6d28d9; color: #f5f3ff; }
      .pp-reg-box.is-to .pp-reg-tag { background: #059669; color: #ecfdf5; }
      .pp-reg-top-btn {
        border-color: rgba(56, 189, 248, 0.42) !important;
        background: rgba(56, 189, 248, 0.12) !important;
        color: #bae6fd !important;
      }
      .pp-reg-top-btn.has-items {
        border-color: rgba(52, 211, 153, 0.58) !important;
        background: rgba(16, 185, 129, 0.18) !important;
        color: #a7f3d0 !important;
      }
      .pp-btn {
        height: 32px; padding: 0 10px; border-radius: 8px;
        border: 1px solid rgba(255, 255, 255, 0.10);
        background: rgba(255, 255, 255, 0.04); color: #cbd5e1;
        font-size: 12px; font-weight: 600; cursor: pointer;
        display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0;
        text-decoration: none;
      }
      .pp-btn:hover:not(:disabled) { background: rgba(255, 255, 255, 0.10); color: #fff; }
      .pp-btn:disabled { opacity: 0.38; cursor: default; }
      .pp-btn.active {
        background: rgba(56, 189, 248, 0.18); border-color: rgba(56, 189, 248, 0.55); color: #7dd3fc;
      }
      .pp-seg {
        display: inline-flex; padding: 3px; border-radius: 10px;
        background: rgba(9, 11, 16, 0.85); border: 1px solid rgba(255, 255, 255, 0.10); gap: 3px;
      }
      .pp-seg-btn {
        height: 26px; padding: 0 10px; border-radius: 7px; border: none;
        background: transparent; color: #94a3b8; font-size: 11.5px; font-weight: 700; cursor: pointer;
      }
      .pp-seg-btn.on-play {
        background: rgba(16, 185, 129, 0.22); color: #6ee7b7; box-shadow: inset 0 0 0 1px rgba(52,211,153,0.45);
      }
      .pp-seg-btn.on-edit {
        background: rgba(245, 158, 11, 0.24); color: #fde68a; box-shadow: inset 0 0 0 1px rgba(251,191,36,0.55);
      }
      .pp-select {
        height: 32px; max-width: min(280px, 36vw); border-radius: 8px;
        border: 1px solid rgba(255,255,255,0.12); background: #111622;
        color: #f1f5f9; font-size: 12px; font-weight: 600; padding: 0 8px; outline: none;
      }
      .pp-more-wrap { position: relative; display: none; }
      .pp-more-menu {
        display: none; position: absolute; right: 0; top: calc(100% + 7px); width: 238px;
        background: rgba(24, 27, 38, 0.99); border: 1px solid rgba(255,255,255,0.12); border-radius: 12px;
        padding: 6px; z-index: 131; box-shadow: 0 20px 48px rgba(0,0,0,0.85);
      }
      .pp-more-menu.open { display: block; }
      .pp-more-hdr { padding: 4px 8px; font: 700 10px Inter, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: #64748b; }
      .pp-more-item {
        width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 8px; height: 34px; padding: 0 9px;
        border: 0; border-radius: 8px; background: transparent; color: #e2e8f0; font: 600 12px Inter, sans-serif; cursor: pointer; text-align: left;
      }
      .pp-more-item:hover { background: rgba(255,255,255,0.07); }
      .pp-more-item.pp-more-reg { margin-top: 4px; background: rgba(20,184,166,0.08); border: 1px solid rgba(45,212,191,0.25); color: #99f6e4; }
      .pp-more-pill { font: 600 10px 'JetBrains Mono', monospace; padding: 2px 6px; border-radius: 5px; background: rgba(255,255,255,0.06); color: #94a3b8; }
      .pp-more-pill.on { background: rgba(56,189,248,0.2); color: #7dd3fc; }
      .pp-icon-btn { width: 32px; padding: 0; justify-content: center; }
      .pp-exit-btn:hover:not(:disabled) { background: rgba(239,68,68,0.2); }
      /* ===== Redesigned player header (matches the reference mock) ===== */
      #protoPlayOverlay .pp-topbar { background: #14161f; backdrop-filter: none; border-bottom: 1px solid rgba(255,255,255,0.08); user-select: none; padding: 8px 12px; gap: 10px; }
      #protoPlayOverlay .pp-topbar .pp-left { flex: 1 1 auto; max-width: 400px; }
      #protoPlayOverlay .pp-topbar .pp-right { gap: 6px; }
      #protoPlayOverlay .pp-topbar .pp-btn {
        box-sizing: border-box; height: 30px; padding: 0 9px; gap: 6px; border-radius: 8px; font-size: 12px; font-weight: 500; line-height: 1;
        background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); color: #cbd5e1; white-space: nowrap;
        transition: background-color .14s ease, border-color .14s ease, color .14s ease, transform .1s ease;
      }
      #protoPlayOverlay .pp-topbar .pp-btn:hover:not(:disabled) { background: rgba(255,255,255,0.085); border-color: rgba(255,255,255,0.15); color: #f8fafc; }
      #protoPlayOverlay .pp-topbar .pp-btn:active:not(:disabled) { transform: scale(0.97); }
      #protoPlayOverlay .pp-topbar .pp-icon-btn { width: 30px; padding: 0; justify-content: center; }
      .pp-ico { width: 14px; height: 14px; flex-shrink: 0; display: block; }
      .pp-ico-sm { width: 13px; height: 13px; display: inline-block; vertical-align: -2px; margin-right: 6px; color: #94a3b8; }
      .pp-chev { width: 11px; height: 11px; opacity: .85; }
      #protoPlayOverlay .pp-topbar .pp-exit-btn { background: rgba(239,68,68,0.08); border-color: rgba(239,68,68,0.24); color: #fca5a5; }
      #protoPlayOverlay .pp-topbar .pp-exit-btn:hover:not(:disabled) { background: rgba(239,68,68,0.18); border-color: rgba(239,68,68,0.42); color: #fecaca; }
      #protoPlayOverlay .pp-topbar .pp-reg-top-btn { background: rgba(20,184,166,0.09) !important; border-color: rgba(45,212,191,0.32) !important; color: #5eead4 !important; }
      #protoPlayOverlay .pp-topbar .pp-reg-top-btn:hover { background: rgba(20,184,166,0.16) !important; border-color: rgba(45,212,191,0.5) !important; color: #99f6e4 !important; }
      #protoPlayOverlay .pp-topbar .pp-reg-top-btn.has-items { background: rgba(16,185,129,0.18) !important; border-color: rgba(52,211,153,0.58) !important; color: #a7f3d0 !important; }
      #protoPlayOverlay .pp-topbar .pp-gem-btn { background: linear-gradient(135deg, rgba(139,92,246,0.28), rgba(99,102,241,0.26)); border-color: rgba(167,139,250,0.48); color: #ede9fe; font-weight: 600; box-shadow: 0 2px 10px rgba(124,58,237,0.18); }
      #protoPlayOverlay .pp-topbar .pp-gem-btn:hover:not(:disabled) { background: linear-gradient(135deg, rgba(139,92,246,0.38), rgba(99,102,241,0.35)); border-color: rgba(196,181,253,0.65); color: #fff; }
      .pp-gem-star { color: #ddd6fe; font-size: 12px; }
      .pp-seg { display: inline-flex; align-items: center; height: 30px; padding: 2px; border-radius: 8px; background: #0d0f15; border: 1px solid rgba(255,255,255,0.09); gap: 2px; }
      .pp-seg-btn { display: inline-flex; align-items: center; justify-content: center; gap: 5px; height: 24px; padding: 0 10px; border-radius: 6px; border: 1px solid transparent; background: transparent; color: #94a3b8; font-size: 11.5px; font-weight: 500; line-height: 1; white-space: nowrap; transition: all .15s ease; }
      .pp-seg-btn .pp-ico { width: 12px; height: 12px; }
      .pp-seg-btn:hover { color: #e2e8f0; background: rgba(255,255,255,0.04); }
      .pp-seg-btn.on-play { background: rgba(16,185,129,0.14); border-color: rgba(52,211,153,0.36); color: #6ee7b7; font-weight: 600; box-shadow: none; }
      .pp-seg-btn.on-edit { background: rgba(129,140,248,0.16); border-color: rgba(129,140,248,0.42); color: #c7d2fe; font-weight: 600; box-shadow: none; }
      .pp-seg-btn.active { background: rgba(56,189,248,0.14); border-color: rgba(56,189,248,0.35); color: #7dd3fc; font-weight: 600; }
      .pp-screen-wrap { position: relative; flex: 1 1 auto; min-width: 0; }
      .pp-screen-btn { box-sizing: border-box; width: 100%; height: 30px; display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 0 10px; border-radius: 8px; background: #0d0f15; border: 1px solid rgba(255,255,255,0.09); color: #f1f5f9; font-size: 12px; font-weight: 500; cursor: pointer; transition: border-color .15s ease, background-color .15s ease; }
      .pp-screen-btn:hover { background: #10131c; border-color: rgba(129,140,248,0.38); }
      .pp-screen-btn .pp-screen-l { display: flex; align-items: center; gap: 8px; min-width: 0; }
      .pp-screen-btn .pp-screen-l .pp-ico { color: #818cf8; }
      #ppScreenLabel { font-family: 'JetBrains Mono', ui-monospace, monospace; font-size: 11.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .pp-screen-menu { display: none; position: absolute; left: 0; top: calc(100% + 6px); min-width: 100%; width: max-content; max-width: min(520px, calc(100vw - 24px)); max-height: 62vh; overflow-y: auto; padding: 6px 0; border-radius: 12px; background: #181b26; border: 1px solid rgba(255,255,255,0.12); box-shadow: 0 20px 50px rgba(0,0,0,0.85); z-index: 132; }
      .pp-screen-menu.open { display: block; }
      .pp-screen-opt { width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 7px 12px; border: 0; background: transparent; color: #cbd5e1; font-size: 12px; text-align: left; cursor: pointer; }
      .pp-screen-opt:hover { background: rgba(255,255,255,0.06); }
      .pp-screen-opt.on { background: rgba(99,102,241,0.15); color: #c7d2fe; font-weight: 600; }
      .pp-screen-opt .n { font-family: 'JetBrains Mono', ui-monospace, monospace; font-size: 11.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .pp-screen-opt .t { font-size: 10px; color: #64748b; flex-shrink: 0; }
      .pp-screen-opt.on .t { color: #a5b4fc; }
      #protoPlayOverlay .pp-gem-menu { background: #181b26; border-color: rgba(167,139,250,0.28); }
      /* Folded: the header is a framed "double header" card, like the reference */
      #protoPlayOverlay.pp-folded .pp-topbar {
        margin: 8px 8px 0; border: 1px solid rgba(255,255,255,0.09); border-radius: 14px;
        background: #14161f; padding: 10px; gap: 8px 6px; box-shadow: 0 10px 28px rgba(0,0,0,0.5);
        border-bottom: 1px solid rgba(255,255,255,0.09);
      }
      #protoPlayOverlay.pp-folded .pp-seg { width: 100%; background: #0d0f15; }
      #protoPlayOverlay.pp-folded .pp-seg-btn { flex: 1 1 0; height: 26px; padding: 0 8px; font-size: 12px; }
      #protoPlayOverlay.pp-folded .pp-seg-btn.on-edit { background: rgba(129,140,248,0.16); border-color: rgba(129,140,248,0.5); }
      #protoPlayOverlay.pp-folded .pp-screen-btn { border-color: rgba(129,140,248,0.4); }
      /* Narrow / folded player (Galaxy Fold cover screen etc.): two tidy rows, extras live in the ⋯ menu */
      #protoPlayOverlay.pp-folded .pp-topbar {
        height: auto; min-height: 0; padding: 8px 10px; display: grid; gap: 8px 6px; align-items: center;
        grid-template-columns: 32px 32px minmax(0, 1fr) 32px 50px 32px;
      }
      #protoPlayOverlay.pp-folded .pp-left, #protoPlayOverlay.pp-folded .pp-center, #protoPlayOverlay.pp-folded .pp-right { display: contents; }
      #protoPlayOverlay.pp-folded .pp-hide-sm, #protoPlayOverlay.pp-folded .pp-desk { display: none !important; }
      #protoPlayOverlay.pp-folded .pp-more-wrap { display: block; grid-row: 2; grid-column: 6; }
      #protoPlayOverlay.pp-folded #ppBtnBack { grid-row: 1; grid-column: 1; }
      #protoPlayOverlay.pp-folded #ppBtnRestart { grid-row: 1; grid-column: 2; }
      #protoPlayOverlay.pp-folded #ppScreenWrap { grid-row: 1; grid-column: 3 / span 3; width: 100%; max-width: none; min-width: 0; }
      #protoPlayOverlay.pp-folded #ppBtnExit { grid-row: 1; grid-column: 6; }
      #protoPlayOverlay.pp-folded .pp-seg { grid-row: 2; grid-column: 1 / span 3; display: flex; }
      #protoPlayOverlay.pp-folded .pp-seg-btn { flex: 1 1 0; padding: 0 6px; white-space: nowrap; }
      #protoPlayOverlay.pp-folded #ppBtnUndo { grid-row: 2; grid-column: 4; }
      #protoPlayOverlay.pp-folded #ppTopGemWrap { grid-row: 2; grid-column: 5; }
      #protoPlayOverlay.pp-folded #ppTopGemBtn { width: 100%; justify-content: center; padding: 0; }
      #protoPlayOverlay.pp-folded .pp-gem-menu { right: -6px; }
      .pp-body {
        flex: 1; display: flex; min-height: 0; position: relative; overflow: hidden;
      }
      .pp-stage {
        flex: 1; display: flex; align-items: center; justify-content: center;
        padding: 18px; overflow: auto; position: relative;
        background-image: radial-gradient(rgba(148, 163, 184, 0.13) 1.25px, transparent 1.25px);
        background-size: 24px 24px;
      }
      .pp-device-shell {
        position: relative; background: #07090e;
        border: 3px solid #263147; border-radius: 22px;
        box-shadow: 0 30px 90px rgba(0,0,0,0.82), 0 0 0 1px rgba(255,255,255,0.08);
        overflow: hidden; flex-shrink: 0; transition: width 0.18s ease, height 0.18s ease;
      }
      .pp-device-shell.tv-shell { border-radius: 14px; border-width: 4px; }
      .pp-screen-scroll {
        width: 100%; height: 100%; overflow-y: auto; overflow-x: hidden; position: relative;
      }
      .pp-canvas-wrap {
        position: relative; width: 100%; user-select: none;
      }
      .pp-frame-img {
        display: block; width: 100%; height: auto; pointer-events: none;
        transition: opacity 0.12s ease;
      }
      .pp-hotspot {
        position: absolute; border-radius: 6px; cursor: pointer;
        border: 1.5px solid transparent; background: transparent;
        transition: background 0.12s ease, border-color 0.12s ease, box-shadow 0.12s ease, transform 0.08s ease;
      }
      .pp-hotspot:hover {
        background: rgba(217, 70, 239, 0.14); border-color: rgba(232, 121, 249, 0.88);
        box-shadow: 0 0 18px rgba(217, 70, 239, 0.48), inset 0 0 10px rgba(232, 121, 249, 0.18);
      }
      .pp-hotspot.pulsing {
        background: rgba(52, 211, 153, 0.28) !important;
        border-color: #34d399 !important;
        box-shadow: 0 0 16px rgba(52, 211, 153, 0.55);
      }
      .pp-show-hotspots .pp-hotspot, .pp-flash-hotspots .pp-hotspot {
        background: rgba(56, 189, 248, 0.15) !important;
        border-color: rgba(56, 189, 248, 0.85) !important;
        box-shadow: 0 0 10px rgba(56, 189, 248, 0.28);
      }
      .pp-bezel-toast {
        position: absolute; bottom: 16px; left: 50%; transform: translateX(-50%) translateY(8px);
        z-index: 12; pointer-events: none; opacity: 0;
        padding: 6px 14px; border-radius: 999px;
        background: rgba(13, 17, 25, 0.94); border: 1px solid rgba(52, 211, 153, 0.45);
        color: #6ee7b7; font-size: 11.5px; font-weight: 600; white-space: nowrap;
        box-shadow: 0 10px 28px rgba(0,0,0,0.72);
        transition: opacity 0.16s ease, transform 0.16s ease;
      }
      .pp-bezel-toast.show {
        opacity: 1; transform: translateX(-50%) translateY(0);
      }
      .pp-edit-hit {
        position: absolute; inset: 0; cursor: crosshair; z-index: 4;
      }
      .pp-edit-hover-box {
        position: absolute; pointer-events: none; z-index: 6;
        border: 2px solid #e879f9; background: rgba(217, 70, 239, 0.17);
        box-shadow: 0 0 0 1px rgba(8, 10, 18, 0.90), 0 0 22px rgba(217, 70, 239, 0.62), inset 0 0 14px rgba(232, 121, 249, 0.22);
        border-radius: 6px; display: none;
        transition: left 0.055s ease-out, top 0.055s ease-out, width 0.055s ease-out, height 0.055s ease-out;
      }
      #protoPlayOverlay:not(.edit-mode) .pp-edit-hover-box, #protoPlayOverlay:not(.edit-mode) #ppEditSelBox { display: none !important; }
      #ppEditHit { cursor: grab; }
      .pp-sel-head { display:flex; align-items:center; justify-content:space-between; gap:8px; }
      .pp-sel-name { font-weight:700; color:#fff; font-size:13px; word-break:break-word; }
      .pp-parent-btn { width:100%; height:30px; justify-content:flex-start; color:#c7d2fe !important; font-weight:600; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
      .pp-ask-ai-btn { width:100%; height:34px; justify-content:center; border-color:rgba(167,139,250,.55) !important; background:rgba(139,92,246,.16) !important; color:#ede9fe !important; font-weight:700; }
      .pp-ask-ai-btn:hover { background:rgba(139,92,246,.3) !important; }
      .pp-sel-kind { flex-shrink:0; font:600 10px Inter,sans-serif; letter-spacing:.05em; text-transform:uppercase; color:#94a3b8; background:rgba(148,163,184,.12); padding:2px 7px; border-radius:6px; }
      .pp-sel-tip { color:#64748b; font-size:11px; line-height:1.4; }
      .pp-act-strip.pp-act-2 { display:flex; gap:6px; }
      .pp-act-strip.pp-act-2 .pp-act-btn { flex:1; }
      .pp-sec { border:1px solid rgba(255,255,255,.08); border-radius:10px; background:rgba(255,255,255,.02); }
      .pp-sec > summary { list-style:none; cursor:pointer; display:flex; align-items:center; justify-content:space-between; padding:9px 11px; font:600 12px Inter,sans-serif; color:#e2e8f0; }
      .pp-sec > summary::-webkit-details-marker { display:none; }
      .pp-sec > summary::before { content:'▸'; color:#64748b; margin-right:8px; transition:transform .15s; }
      .pp-sec[open] > summary::before { transform:rotate(90deg); }
      .pp-sec > summary > span:first-child { flex:1; }
      .pp-sec-hint { color:#64748b; font-weight:500; font-size:11px; }
      .pp-sec-body { padding:0 11px 11px; display:flex; flex-direction:column; gap:8px; }
      body.pp-dragging, body.pp-dragging #ppEditHit { cursor: grabbing !important; }
      .pp-hover-tag {
        position: absolute; left: -1px; bottom: calc(100% + 5px);
        padding: 2px 8px; border-radius: 6px;
        background: rgba(16, 11, 28, 0.95); border: 1px solid rgba(232, 121, 249, 0.85);
        color: #fae8ff; font-family: 'JetBrains Mono', ui-monospace, monospace;
        font-size: 10.5px; font-weight: 700; line-height: 1.25;
        white-space: nowrap; max-width: 280px; overflow: hidden; text-overflow: ellipsis;
        box-shadow: 0 6px 16px rgba(0, 0, 0, 0.72), 0 0 12px rgba(217, 70, 239, 0.40);
        pointer-events: none;
      }
      .pp-edit-hover-box.tag-inside .pp-hover-tag {
        bottom: auto; top: 4px; left: 4px;
      }
      .pp-quick-layer-btn:hover {
        background: rgba(217, 70, 239, 0.18) !important;
        border-color: rgba(232, 121, 249, 0.75) !important;
        color: #fae8ff !important;
      }
      .pp-edit-sel-box {
        position: absolute; pointer-events: none; z-index: 7;
        border: 2px solid #fbbf24; background: rgba(245, 158, 11, 0.14);
        box-shadow: 0 0 0 1px rgba(9,11,16,0.9), 0 0 16px rgba(245, 158, 11, 0.45);
        border-radius: 4px; display: none;
      }
      .pp-edit-sel-box.pp-live-resizing {
        border-color: #38bdf8 !important;
        background: rgba(56, 189, 248, 0.20) !important;
        box-shadow: 0 0 0 1px rgba(6,10,18,0.95), 0 0 24px rgba(56, 189, 248, 0.72) !important;
      }
      .pp-resize-zone {
        position: absolute; pointer-events: auto; z-index: 8; touch-action: none;
      }
      .pp-resize-zone[data-dir="n"] { top: -7px; left: 8px; right: 8px; height: 14px; cursor: ns-resize; }
      .pp-resize-zone[data-dir="s"] { bottom: -7px; left: 8px; right: 8px; height: 14px; cursor: ns-resize; }
      .pp-resize-zone[data-dir="w"] { left: -7px; top: 8px; bottom: 8px; width: 14px; cursor: ew-resize; }
      .pp-resize-zone[data-dir="e"] { right: -7px; top: 8px; bottom: 8px; width: 14px; cursor: ew-resize; }
      .pp-resize-zone[data-dir="nw"] { top: -9px; left: -9px; width: 18px; height: 18px; cursor: nwse-resize; z-index: 9; }
      .pp-resize-zone[data-dir="ne"] { top: -9px; right: -9px; width: 18px; height: 18px; cursor: nesw-resize; z-index: 9; }
      .pp-resize-zone[data-dir="sw"] { bottom: -9px; left: -9px; width: 18px; height: 18px; cursor: nesw-resize; z-index: 9; }
      .pp-resize-zone[data-dir="se"] { bottom: -9px; right: -9px; width: 18px; height: 18px; cursor: nwse-resize; z-index: 9; }
      .pp-resize-zone.is-corner::after {
        content: ''; position: absolute; left: 50%; top: 50%; width: 8px; height: 8px;
        transform: translate(-50%, -50%); background: #fef3c7; border: 2px solid #d97706;
        border-radius: 2px; box-shadow: 0 1px 4px rgba(0,0,0,0.65); transition: transform 0.1s ease, background 0.1s ease;
      }
      .pp-resize-zone.is-edge::after {
        content: ''; position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%);
        background: rgba(251, 191, 36, 0.92); border-radius: 99px; opacity: 0; transition: opacity 0.12s ease;
      }
      .pp-resize-zone[data-dir="n"]::after, .pp-resize-zone[data-dir="s"]::after { width: 22px; height: 4px; }
      .pp-resize-zone[data-dir="e"]::after, .pp-resize-zone[data-dir="w"]::after { width: 4px; height: 22px; }
      .pp-resize-zone:hover::after, .pp-resize-zone.active-handle::after { opacity: 1; }
      .pp-resize-zone.is-corner:hover::after, .pp-resize-zone.is-corner.active-handle::after {
        transform: translate(-50%, -50%) scale(1.25); background: #ffffff; border-color: #0284c7;
      }
      .pp-resize-tag {
        display: none; position: absolute; left: 50%; bottom: calc(100% + 7px); transform: translateX(-50%);
        padding: 3px 8px; border-radius: 6px; background: rgba(8, 13, 23, 0.96);
        border: 1px solid rgba(56, 189, 248, 0.85); color: #e0f2fe;
        font-family: 'JetBrains Mono', ui-monospace, monospace; font-size: 10.5px; font-weight: 800;
        white-space: nowrap; pointer-events: none; z-index: 12;
        box-shadow: 0 6px 18px rgba(0,0,0,0.78), 0 0 12px rgba(56,189,248,0.45);
      }
      .pp-edit-sel-box.pp-live-resizing .pp-resize-tag { display: inline-block; }
      .pp-edit-sel-box.tag-inside .pp-resize-tag { bottom: auto; top: 6px; }
      .pp-modal-scrim {
        display: none; position: absolute; inset: 0; z-index: 8;
        background: rgba(4, 7, 13, 0.68); backdrop-filter: blur(3px);
        align-items: center; justify-content: center; padding: 14px;
      }
      .pp-modal-scrim.open { display: flex; }
      .pp-modal-scrim.pp-anchored { background: transparent; backdrop-filter: none; display: none; padding: 0; }
      .pp-modal-scrim.pp-anchored.open { display: block; }
      .pp-modal-scrim.pp-anchored .pp-modal-card { position: absolute; max-width: none; max-height: none; overflow: visible; border-radius: 10px; }
      .pp-modal-card {
        position: relative; max-width: 94%; max-height: 92%;
        border-radius: 14px; overflow: auto;
        box-shadow: 0 24px 64px rgba(0,0,0,0.85), 0 0 0 1px rgba(255,255,255,0.12);
      }
      .pp-modal-card.has-bleed {
        border-radius: 0;
        background: transparent;
        box-shadow: none;
      }
      .pp-inspector {
        width: 330px; background: rgba(15, 20, 30, 0.96); backdrop-filter: blur(24px);
        border-left: 1px solid rgba(251, 191, 36, 0.28);
        display: none; flex-direction: column; min-height: 0; flex-shrink: 0; z-index: 6;
      }
      #protoPlayOverlay.edit-mode .pp-inspector { display: flex; }
      .pp-ins-hdr {
        padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.08);
        display: flex; align-items: center; justify-content: space-between; gap: 8px;
        font-size: 12px; font-weight: 800; color: #fde68a; letter-spacing: 0.4px;
      }
      .pp-ins-body {
        flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 11px;
        font-size: 12px;
      }
      .pp-field { display: flex; flex-direction: column; gap: 4px; }
      .pp-lbl { font-size: 10.5px; font-weight: 700; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.5px; }
      .pp-inp, .pp-ta {
        width: 100%; border-radius: 8px; border: 1px solid #2b374e;
        background: #0a0e16; color: #f8fafc; font-size: 12.5px; padding: 7px 9px; outline: none;
        font-family: inherit;
      }
      .pp-inp:focus, .pp-ta:focus { border-color: #fbbf24; }
      .pp-row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
      .pp-color-row { display: flex; align-items: center; gap: 6px; }
      .pp-color-swatch {
        width: 32px; height: 32px; padding: 0; border: 1px solid #334155;
        border-radius: 7px; background: transparent; cursor: pointer; flex-shrink: 0;
      }
      .pp-apply-btn {
        height: 36px; border-radius: 9px; border: 1px solid #f59e0b;
        background: linear-gradient(180deg, rgba(245,158,11,0.32), rgba(217,119,6,0.24));
        color: #fef3c7; font-size: 12.5px; font-weight: 800; cursor: pointer;
      }
      .pp-apply-btn:hover { background: rgba(245,158,11,0.40); }
      .pp-gem-btn {
        height: 35px; border-radius: 9px; border: 1px solid rgba(192,132,252,0.50);
        background: rgba(168,85,247,0.18); color: #f3e8ff; font-size: 12px; font-weight: 700; cursor: pointer;
      }
      .pp-block-palette {
        border-radius: 10px;
        border: 1px solid rgba(52, 211, 153, 0.34);
        background: linear-gradient(180deg, rgba(16, 185, 129, 0.11), rgba(15, 23, 42, 0.72));
        padding: 9px;
        display: flex;
        flex-direction: column;
        gap: 7px;
      }
      .pp-block-hdr {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
      }
      .pp-place-pill {
        font-family: 'JetBrains Mono', ui-monospace, monospace;
        font-size: 10px;
        color: #a7f3d0;
        background: rgba(6, 78, 59, 0.48);
        border: 1px solid rgba(52, 211, 153, 0.38);
        border-radius: 6px;
        padding: 3px 7px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
      }
      .pp-place-mode-btn {
        border: 1px solid rgba(148, 163, 184, 0.35);
        background: rgba(15, 23, 42, 0.85);
        color: #fde68a;
        border-radius: 5px;
        font-size: 9.5px;
        font-weight: 700;
        padding: 1px 6px;
        cursor: pointer;
        flex-shrink: 0;
      }
      .pp-place-mode-btn:hover { border-color: #fbbf24; background: rgba(245, 158, 11, 0.22); }
      .pp-block-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 6px;
      }
      .pp-blk-btn {
        height: 33px;
        border-radius: 8px;
        border: 1px solid rgba(71, 85, 105, 0.65);
        background: rgba(15, 23, 42, 0.88);
        color: #e2e8f0;
        font-size: 11px;
        font-weight: 700;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        padding: 0 6px;
        white-space: nowrap;
        transition: all 0.12s ease;
      }
      .pp-blk-btn:hover:not(:disabled) {
        border-color: #34d399;
        background: rgba(16, 185, 129, 0.22);
        color: #ecfdf5;
        transform: translateY(-1px);
      }
      .pp-blk-btn:disabled { opacity: 0.45; cursor: wait; }
      .pp-blk-btn.is-frame {
        border-color: rgba(56, 189, 248, 0.42);
        background: rgba(14, 116, 144, 0.18);
        color: #bae6fd;
      }
      .pp-blk-btn.is-frame:hover:not(:disabled) {
        border-color: #38bdf8;
        background: rgba(14, 165, 233, 0.28);
        color: #f0f9ff;
      }
      .pp-blk-btn.is-ai-asset {
        width: 100%;
        height: 35px;
        border-color: rgba(167, 139, 250, 0.55);
        background: linear-gradient(135deg, rgba(139, 92, 246, 0.24), rgba(14, 165, 233, 0.20));
        color: #f5f3ff;
        box-shadow: 0 4px 16px -4px rgba(139, 92, 246, 0.42);
      }
      .pp-blk-btn.is-ai-asset:hover:not(:disabled) {
        border-color: #c4b5fd;
        background: linear-gradient(135deg, rgba(139, 92, 246, 0.36), rgba(14, 165, 233, 0.30));
        color: #ffffff;
      }
      #fcAiAssetModal {
        display: none; position: fixed; inset: 0; z-index: 260;
        background: rgba(4, 7, 14, 0.78); backdrop-filter: blur(12px);
        align-items: center; justify-content: center; padding: 14px;
        font-family: 'Inter', system-ui, -apple-system, sans-serif;
      }
      #fcAiAssetModal.open { display: flex; }
      .fca-card {
        width: 100%; max-width: 480px; max-height: min(90dvh, 720px); overflow-y: auto;
        background: #0d121d; border: 1px solid rgba(167, 139, 250, 0.42);
        border-radius: 16px; padding: 16px; color: #e2e8f0;
        box-shadow: 0 28px 72px rgba(0, 0, 0, 0.88);
        display: flex; flex-direction: column; gap: 11px;
      }
      .fca-preset-grid {
        display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px;
      }
      .fca-preset-btn {
        padding: 8px 9px; border-radius: 9px; border: 1px solid rgba(255,255,255,0.1);
        background: rgba(255,255,255,0.03); color: #cbd5e1; font-size: 11.5px; font-weight: 700;
        cursor: pointer; text-align: left; display: flex; flex-direction: column; gap: 2px;
      }
      .fca-preset-btn.active {
        border-color: #a78bfa; background: rgba(139, 92, 246, 0.20); color: #f5f3ff;
      }
      .fca-ta {
        width: 100%; min-height: 66px; border-radius: 10px; padding: 9px 10px;
        background: #070a11; border: 1px solid rgba(255,255,255,0.15); color: #f8fafc;
        font-size: 12.5px; font-family: inherit; resize: vertical; box-sizing: border-box;
      }
      .fca-inp {
        width: 100%; height: 32px; border-radius: 8px; padding: 0 9px;
        background: #070a11; border: 1px solid rgba(255,255,255,0.14); color: #f8fafc;
        font-size: 11.5px; font-family: monospace; box-sizing: border-box;
      }
      .fca-chk {
        display: flex; align-items: center; gap: 7px; font-size: 11.5px; color: #cbd5e1; cursor: pointer;
      }
      .fca-gen-cta {
        height: 38px; border-radius: 10px; border: 1px solid rgba(196, 181, 253, 0.65);
        background: linear-gradient(135deg, #7c3aed, #0284c7); color: #fff;
        font-size: 12.5px; font-weight: 800; cursor: pointer;
      }
      .fca-gen-cta:disabled { opacity: 0.55; cursor: wait; }
      .pp-act-strip {
        display: grid;
        grid-template-columns: 1.25fr 0.85fr 0.85fr 0.9fr;
        gap: 5px;
      }
      .pp-act-btn {
        height: 31px;
        border-radius: 7px;
        border: 1px solid #334155;
        background: rgba(15, 23, 42, 0.85);
        color: #f1f5f9;
        font-size: 11px;
        font-weight: 700;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 4px;
        padding: 0 6px;
      }
      .pp-act-btn:hover:not(:disabled) { border-color: #94a3b8; background: rgba(51, 65, 85, 0.55); }
      .pp-act-btn.dup { border-color: rgba(56, 189, 248, 0.5); background: rgba(14, 165, 233, 0.18); color: #bae6fd; }
      .pp-act-btn.dup:hover:not(:disabled) { border-color: #38bdf8; background: rgba(14, 165, 233, 0.30); }
      .pp-act-btn.del { border-color: rgba(248, 113, 113, 0.45); background: rgba(239, 68, 68, 0.15); color: #fecaca; }
      .pp-act-btn.del:hover:not(:disabled) { border-color: #f87171; background: rgba(239, 68, 68, 0.28); }
      .pp-row4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 5px; }
      .pp-desel-btn {
        border: 1px solid rgba(148, 163, 184, 0.35);
        background: rgba(30, 41, 59, 0.7);
        color: #cbd5e1;
        border-radius: 5px;
        font-size: 10px;
        padding: 1px 6px;
        cursor: pointer;
      }
      .pp-desel-btn:hover { border-color: #fbbf24; color: #fff; }
      .icon-btn.canvas-block-btn, #btnCanvasBlockBuilder {
        background: rgba(245, 158, 11, 0.14) !important;
        border: 1px solid rgba(251, 191, 36, 0.50) !important;
        color: #fde68a !important;
        font-weight: 700 !important;
        box-shadow: 0 0 18px -5px rgba(245, 158, 11, 0.35) !important;
      }
      .icon-btn.canvas-block-btn:hover, #btnCanvasBlockBuilder:hover, #btnCanvasBlockBuilder.open {
        background: rgba(245, 158, 11, 0.26) !important;
        border-color: #fbbf24 !important;
        color: #fffbeb !important;
      }
      #fcCanvasBlockPopover {
        display: none;
        position: fixed;
        top: 58px;
        left: 50%;
        transform: translateX(-50%);
        width: min(384px, calc(100vw - 20px));
        max-height: calc(100dvh - 74px);
        overflow-y: auto;
        z-index: 62;
        border-radius: 14px;
        background: rgba(12, 16, 25, 0.97);
        backdrop-filter: blur(26px);
        -webkit-backdrop-filter: blur(26px);
        border: 1px solid rgba(251, 191, 36, 0.42);
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.84), 0 0 0 1px rgba(255, 255, 255, 0.06);
        padding: 11px;
        flex-direction: column;
        gap: 9px;
        color: #e2e8f0;
        font-size: 12px;
      }
      #fcCanvasBlockPopover.open { display: flex; }
      body.proto-play-open #fcCanvasBlockPopover { display: none !important; }
      .icon-btn.canvas-block-btn.has-child-sel,
      #btnCanvasBlockBuilder.has-child-sel {
        border-color: rgba(56, 189, 248, 0.58) !important;
        background: linear-gradient(135deg, rgba(14, 116, 144, 0.30), rgba(30, 58, 138, 0.30)) !important;
        color: #e0f2fe !important;
      }
      .fcb-hdr {
        display: flex; align-items: center; justify-content: space-between; gap: 6px;
        padding-bottom: 6px; border-bottom: 1px solid rgba(255, 255, 255, 0.08);
      }
      .fcb-free-chip {
        height: 23px; padding: 0 8px; border-radius: 999px;
        border: 1px solid rgba(52, 211, 153, 0.55);
        background: rgba(16, 185, 129, 0.20); color: #a7f3d0;
        font-size: 10px; font-weight: 700; cursor: pointer;
        display: inline-flex; align-items: center; gap: 4px;
      }
      .fcb-free-chip.is-flow {
        border-color: rgba(148, 163, 184, 0.45);
        background: rgba(30, 41, 59, 0.8); color: #cbd5e1;
      }
      .fcb-sel-card {
        border-radius: 10px;
        border: 1px solid rgba(56, 189, 248, 0.38);
        background: rgba(15, 23, 42, 0.84);
        padding: 9px;
        display: flex; flex-direction: column; gap: 7px;
      }
      .fcb-mini-lbl {
        display: block;
        font-size: 9.5px;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        color: #94a3b8;
        margin-bottom: 3px;
        line-height: 1.1;
      }
      .fcb-sec-div {
        display: flex; align-items: center; justify-content: space-between; gap: 6px;
        padding-top: 4px; border-top: 1px solid rgba(255, 255, 255, 0.08);
        font-size: 10px; font-weight: 800; letter-spacing: 0.05em;
        text-transform: uppercase; color: #cbd5e1;
      }
      #selBox.fc-live-dragging {
        border-color: #34d399 !important;
        background: rgba(16, 185, 129, 0.16) !important;
        box-shadow: 0 0 0 1px rgba(6, 12, 20, 0.9), 0 0 24px rgba(52, 211, 153, 0.65) !important;
      }
      #fcDragReadoutTag {
        display: none;
        position: absolute;
        left: 0;
        top: -6px;
        transform: translateY(-100%);
        transform-origin: bottom left;
        padding: 2px 8px;
        border-radius: 6px;
        background: rgba(6, 24, 20, 0.96);
        border: 1px solid #34d399;
        color: #a7f3d0;
        font-family: 'JetBrains Mono', ui-monospace, monospace;
        font-size: 10.5px;
        font-weight: 700;
        white-space: nowrap;
        pointer-events: none;
        box-shadow: 0 6px 16px rgba(0,0,0,0.75);
      }
      #selBox.fc-live-dragging #fcDragReadoutTag { display: block; }
      @media (max-width: 820px) {
        .pp-hide-sm { display: none !important; }
        .pp-body { flex-direction: column; }
        .pp-inspector {
          width: 100%; max-height: 44dvh; border-left: none;
          border-top: 1px solid rgba(251, 191, 36, 0.32);
        }
      }
    `;
    document.head.appendChild(st);
  }

  var hdrElTop = document.querySelector('header');
  var hr = document.querySelector('.hdr-right');
  var hc = document.getElementById('hdrCenter') || document.querySelector('.hdr-center');
  if (hdrElTop && !hc) {
    hc = document.createElement('div');
    hc.id = 'hdrCenter';
    hc.className = 'hdr-center';
    if (hr && hr.parentNode === hdrElTop) hdrElTop.insertBefore(hc, hr);
    else hdrElTop.appendChild(hc);
  }
  var vpBtnExisting = document.getElementById('btnDeviceViewport');
  if (hc && vpBtnExisting && vpBtnExisting.parentNode !== hc) {
    hc.insertBefore(vpBtnExisting, hc.firstChild);
  }
  var playHost = hc || hr;
  var existingPlayBtn = document.getElementById('btnProtoPlay');
  var existingGemBtnInHdr = document.getElementById('btnToggleGemini');
  if (playHost) {
    if (!existingPlayBtn) {
      var playBtn = document.createElement('button');
      playBtn.id = 'btnProtoPlay';
      playBtn.className = 'icon-btn play-proto-btn';
      playBtn.title = 'Emulate App Prototype & Live Edit (0 API calls during interaction)';
      playBtn.innerHTML = '<svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" stroke="none"><polygon points="6,4 20,12 6,20"/></svg><span class="hdr-btn-label">Play</span>';
      playBtn.onclick = function() { window.openProtoPlayer(); };
      playHost.appendChild(playBtn);
    } else if (existingPlayBtn.parentNode !== playHost) {
      playHost.appendChild(existingPlayBtn);
    }

    var existingBlkBtn = document.getElementById('btnCanvasBlockBuilder');
    if (!existingBlkBtn) {
      var blkBtn = document.createElement('button');
      blkBtn.type = 'button';
      blkBtn.id = 'btnCanvasBlockBuilder';
      blkBtn.className = 'icon-btn canvas-block-btn';
      blkBtn.title = 'Edit Selected Asset Style or + Add Components (0 AI calls)';
      blkBtn.innerHTML = '<span style="font-size:12.5px;line-height:1;">✎</span><span class="hdr-btn-label">Edit &amp; Add</span><span style="font-size:9.5px;opacity:0.8;">▾</span>';
      blkBtn.onclick = function(ev) { window.toggleCanvasBlockBuilder(ev); };
      playHost.appendChild(blkBtn);
    } else {
      if (existingBlkBtn.parentNode !== playHost) playHost.appendChild(existingBlkBtn);
      existingBlkBtn.onclick = function(ev) { window.toggleCanvasBlockBuilder(ev); };
    }

    // Keep Logo-Only Gemini button right beside [Viewport, ▶ Play, ✎ Edit & Add] inside #hdrCenter!
    if (existingGemBtnInHdr) {
      playHost.appendChild(existingGemBtnInHdr);
    }
  }

  function isEditableChildAssetSelected() {
    var iso = (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? isolatedRootNode : null;
    var sel = (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? currentSelectedNode : null;
    if (!sel || !sel.id) return false;
    if (iso) return Number(sel.id) !== Number(iso.id);
    var tree = (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
    var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || [sel]) : [sel];
    return chain.length >= 2;
  }

  window.syncCanvasEditAddBtnLabels = function() {
    var hasChild = isEditableChildAssetSelected();
    var hdrBtn = document.getElementById('btnCanvasBlockBuilder');
    if (hdrBtn) {
      hdrBtn.classList.toggle('has-child-sel', hasChild);
      hdrBtn.title = hasChild
        ? 'Edit Selected Asset Style (Fill, Stroke, Radius, Opacity, Text/Font Size, W×H) or + Add Component'
        : 'Edit & Add — Edit selected asset styles or drop Buttons, Pills, Text, Cards & Icons (0 AI calls)';
      hdrBtn.innerHTML = hasChild
        ? '<span style="font-size:12.5px;line-height:1;">✎</span><span class="hdr-btn-label">Edit Style</span><span style="font-size:9.5px;opacity:0.8;">▾</span>'
        : '<span style="font-size:12.5px;line-height:1;">✎</span><span class="hdr-btn-label">Edit &amp; Add</span><span style="font-size:9.5px;opacity:0.8;">▾</span>';
    }
    var dockBtns = document.querySelectorAll('.dock-block-builder');
    for (var i = 0; i < dockBtns.length; i++) {
      var db = dockBtns[i];
      db.classList.toggle('has-child-sel', hasChild);
      db.title = hasChild
        ? 'Edit Selected Asset Style (Fill, Stroke, Radius, Opacity, Text/Font Size, W×H)'
        : 'Edit & Add — Add components or select a child asset to edit its style';
      db.innerHTML = hasChild
        ? '<span style="font-size:12px;">✎</span><span>Edit Style</span>'
        : '<span style="font-size:12px;">＋</span><span>Add</span>';
    }
  };

  var origQuickHud = window.updateQuickSelectionHud;
  if (typeof origQuickHud === 'function' && !window.__wrappedQuickHudProtoV26) {
    window.__wrappedQuickHudProtoV12 = true;
    window.__wrappedQuickHudProtoV13 = true;
    window.__wrappedQuickHudProtoV19 = true;
    window.__wrappedQuickHudProtoV26 = true;
    window.updateQuickSelectionHud = function() {
      origQuickHud();
      var actBox = document.getElementById('quickSelActions');
      if (actBox) {
        if (!actBox.querySelector('.dock-play-proto')) {
          var pb = document.createElement('button');
          pb.className = 'icon-btn play-proto-btn dock-play-proto';
          pb.title = 'Emulate Prototype starting from this screen';
          pb.innerHTML = '<svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor"><polygon points="6,4 20,12 6,20"/></svg><span>Play</span>';
          pb.onclick = function() { window.openProtoPlayer(); };
          actBox.insertBefore(pb, actBox.firstChild);
        }
        if (!actBox.querySelector('.dock-block-builder')) {
          var bb = document.createElement('button');
          bb.type = 'button';
          bb.className = 'icon-btn canvas-block-btn dock-block-builder';
          bb.onclick = function(ev) { window.toggleCanvasBlockBuilder(ev); };
          var playInDock = actBox.querySelector('.dock-play-proto');
          if (playInDock && playInDock.nextSibling) actBox.insertBefore(bb, playInDock.nextSibling);
          else actBox.insertBefore(bb, actBox.firstChild);
        }
      }
      if (typeof window.syncCanvasEditAddBtnLabels === 'function') {
        window.syncCanvasEditAddBtnLabels();
      }
      if (typeof window.renderCanvasBlockPopover === 'function' && canvasBlkState.open) {
        window.renderCanvasBlockPopover();
      }
    };
  }
  window.syncCanvasEditAddBtnLabels();

  // ===========================================================================
  // Main Canvas & Isolation Mode 0ms Edit & Add + 60fps Drag-Anywhere Engine
  // ===========================================================================
  var canvasBlkState = {
    open: false,
    freeDrag: true,
    isoSubTargetMode: 'iso_root', // 'iso_root' keeps added blocks on the isolated component's own layer!
    busy: false
  };

  var existingCbp = document.getElementById('fcCanvasBlockPopover');
  if (existingCbp) existingCbp.remove();
  var cbp = document.createElement('div');
  cbp.id = 'fcCanvasBlockPopover';
  cbp.onclick = function(ev) { ev.stopPropagation(); };
  document.body.appendChild(cbp);

  function getStudioIsoRoot() {
    return (typeof isolatedRootNode !== 'undefined' && isolatedRootNode) ? isolatedRootNode : null;
  }
  function getStudioSelNode() {
    return (typeof currentSelectedNode !== 'undefined' && currentSelectedNode) ? currentSelectedNode : null;
  }
  function getStudioPageTree() {
    return (typeof latestPageTree !== 'undefined' && Array.isArray(latestPageTree)) ? latestPageTree : [];
  }

  function findInTreeById(nodes, idNum) {
    if (!Array.isArray(nodes) || !idNum) return null;
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (!n) continue;
      if (Number(n.id) === idNum) return n;
      if (Array.isArray(n.children) && n.children.length) {
        var sub = findInTreeById(n.children, idNum);
        if (sub) return sub;
      }
    }
    return null;
  }

  function replaceInTreeById(nodes, idNum, freshNode) {
    if (!freshNode) return false;
    return replaceNodeInTree(nodes, freshNode);
  }

  function replaceNodeInTree(nodes, freshNode) {
    if (!Array.isArray(nodes) || !freshNode || !freshNode.id) return false;
    var fid = Number(freshNode.id);
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i] && Number(nodes[i].id) === fid) {
        nodes[i] = freshNode;
        return true;
      }
      if (nodes[i] && Array.isArray(nodes[i].children) && replaceNodeInTree(nodes[i].children, freshNode)) {
        return true;
      }
    }
    return false;
  }

  function resolveCanvasPlacementContext() {
    var iso = getStudioIsoRoot();
    var sel = getStudioSelNode();
    var tree = getStudioPageTree();
    if (iso) {
      var hasSubContainer = Boolean(sel && sel.id !== iso.id && (sel.type === 'FRAME' || sel.type === 'COMPONENT' || sel.type === 'SECTION'));
      var useSub = hasSubContainer && canvasBlkState.isoSubTargetMode === 'selected';
      return {
        isIso: true,
        frameId: Number(iso.id),
        isolateRootId: Number(iso.id),
        targetId: useSub ? Number(sel.id) : Number(iso.id),
        placeMode: useSub ? 'inside' : 'iso_root',
        hasSubToggle: hasSubContainer,
        targetLabel: useSub
          ? ('Inside Sub-Frame: ' + cleanActionLabel(sel.name || ('#' + sel.id)))
          : ('Isolated Layer: ' + cleanActionLabel(iso.name || ('#' + iso.id)))
      };
    }

    var reg = (typeof window.getFcAssetRegister === 'function') ? window.getFcAssetRegister() : null;
    if (reg && reg.toItem && reg.toItem.id) {
      var toNode = findInTreeById(tree, Number(reg.toItem.id));
      if (toNode) {
        var toChain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, toNode.id) || [toNode]) : [toNode];
        return {
          isIso: false,
          frameId: Number(toChain[0].id),
          isolateRootId: 0,
          targetId: Number(toNode.id),
          placeMode: 'inside',
          hasSubToggle: false,
          targetLabel: '🎯 TO Register: ' + cleanActionLabel(toNode.name || ('#' + toNode.id))
        };
      }
    }

    if (sel) {
      var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || [sel]) : [sel];
      var rootFrame = chain[0] || sel;
      return {
        isIso: false,
        frameId: Number(rootFrame.id),
        isolateRootId: 0,
        targetId: Number(sel.id),
        placeMode: 'auto',
        hasSubToggle: false,
        targetLabel: (sel.id === rootFrame.id ? 'Screen: ' : 'Near/Inside: ') + cleanActionLabel(sel.name || ('#' + sel.id))
      };
    }

    var firstFrame = tree.find(function(n) {
      if (!n || n.type !== 'FRAME') return false;
      var ab = n.absoluteBounds || {};
      return !((ab.y || 0) <= 115 && (ab.height || 999) <= 165);
    }) || tree[0];

    return {
      isIso: false,
      frameId: firstFrame ? Number(firstFrame.id) : 0,
      isolateRootId: 0,
      targetId: firstFrame ? Number(firstFrame.id) : 0,
      placeMode: 'auto',
      hasSubToggle: false,
      targetLabel: firstFrame ? ('Screen: ' + cleanActionLabel(firstFrame.name || ('#' + firstFrame.id))) : 'Active Page'
    };
  }

  function findFirstChildTextInNode(node) {
    if (!node || !Array.isArray(node.children)) return null;
    for (var i = 0; i < node.children.length; i++) {
      var c = node.children[i];
      if (c && c.type === 'TEXT' && c.characters != null) return c;
    }
    for (var j = 0; j < node.children.length; j++) {
      var sub = findFirstChildTextInNode(node.children[j]);
      if (sub) return sub;
    }
    return null;
  }

  function firstHexFromNodePaints(paints) {
    if (!Array.isArray(paints)) return '';
    for (var i = 0; i < paints.length; i++) {
      var p = paints[i];
      if (p && p.visible !== false && typeof p.color === 'string' && p.color.charAt(0) === '#') {
        return p.color.slice(0, 7);
      }
    }
    return '';
  }

  function reloadCanvasPngPreservingCamera(bustToken) {
    var cImg = document.getElementById('canvasImg');
    if (!cImg) return;
    var iso = getStudioIsoRoot();
    var pagRoot = (!iso && typeof window.getPaginatedActiveRoot === 'function') ? window.getPaginatedActiveRoot() : null;
    var activeCanvasRoot = iso || pagRoot;
    var revStr = (typeof latestRev !== 'undefined' && latestRev) ? String(latestRev) : '1:1:1:0';
    var parts = revStr.split(':');
    while (parts.length < 4) parts.push('0');
    parts[2] = parts[2].split('_')[0] + '_m' + (bustToken || Date.now());
    var bustedRev = parts.join(':');
    var url = '/api/canvas.png?rev=' + encodeURIComponent(bustedRev) + (activeCanvasRoot ? ('&isolate=' + encodeURIComponent(activeCanvasRoot.id)) : '');
    var savedScale = (typeof scale === 'number') ? scale : null;
    var savedPanX = (typeof panX === 'number') ? panX : 0;
    var savedPanY = (typeof panY === 'number') ? panY : 0;
    var pre = new Image();
    pre.onload = function() {
      cImg.src = url;
      if (savedScale !== null && typeof applyTransform === 'function') {
        scale = savedScale;
        panX = savedPanX;
        panY = savedPanY;
        applyTransform();
      }
      if (typeof renderSelectionOverlay === 'function') renderSelectionOverlay(getStudioSelNode());
      if (typeof window.renderCanvasRegisterBoxes === 'function') window.renderCanvasRegisterBoxes();
    };
    pre.src = url;
  }

  async function syncStudioAfterCanvasMutate(data, preferredSelectId) {
    if (data && data.sessionChanges && typeof window.mergeServerSessionChanges === 'function') {
      window.mergeServerSessionChanges(data.sessionChanges);
    }
    var tree = getStudioPageTree();
    var iso = getStudioIsoRoot();
    if (data && data.updatedContainer && data.updatedContainer.id) {
      replaceNodeInTree(tree, data.updatedContainer);
      if (iso && Number(iso.id) === Number(data.updatedContainer.id)) {
        isolatedRootNode = data.updatedContainer;
        if (typeof isolationStack !== 'undefined' && Array.isArray(isolationStack) && isolationStack.length) {
          isolationStack[isolationStack.length - 1].node = data.updatedContainer;
        }
      } else if (iso) {
        var refreshedIso = findInTreeById(tree, Number(iso.id)) || ((data && data.resizedNode && Number(data.resizedNode.id) === Number(iso.id)) ? data.resizedNode : null);
        if (refreshedIso) {
          replaceInTreeById(tree, refreshedIso.id, refreshedIso);
          isolatedRootNode = refreshedIso;
          if (typeof isolationStack !== 'undefined' && Array.isArray(isolationStack) && isolationStack.length) {
            isolationStack[isolationStack.length - 1].node = refreshedIso;
          }
        }
      }
    }
    if (data && data.resizedNode && data.resizedNode.id) {
      replaceInTreeById(tree, data.resizedNode.id, data.resizedNode);
    }
    if (data && data.updatedNode && data.updatedNode.id) {
      replaceNodeInTree(tree, data.updatedNode);
    }

    var selTarget = null;
    if (preferredSelectId) {
      selTarget = findInTreeById(tree, Number(preferredSelectId))
        || (isolatedRootNode ? findInTreeById([isolatedRootNode], Number(preferredSelectId)) : null)
        || (data && data.updatedNode && Number(data.updatedNode.id) === Number(preferredSelectId) ? data.updatedNode : null)
        || (data && data.resizedNode && Number(data.resizedNode.id) === Number(preferredSelectId) ? data.resizedNode : null)
        || (data && data.createdNode ? data.createdNode : null);
    }

    if (selTarget) {
      currentSelectedNode = selTarget;
      currentAncestorChain = (typeof findNodeChainById === 'function')
        ? (findNodeChainById(tree, selTarget.id) || (isolatedRootNode ? (findNodeChainById([isolatedRootNode], selTarget.id) || [isolatedRootNode, selTarget]) : [selTarget]))
        : [selTarget];
      if (typeof fullTapOrderedStack !== 'undefined') fullTapOrderedStack = [selTarget];
      fetch('/api/select-node?id=' + encodeURIComponent(selTarget.id), { method: 'POST' }).catch(function(){});
    } else if (preferredSelectId === 0) {
      currentSelectedNode = isolatedRootNode || null;
      currentAncestorChain = currentSelectedNode && typeof findNodeChainById === 'function'
        ? (findNodeChainById(tree, currentSelectedNode.id) || [currentSelectedNode])
        : [];
      fetch('/api/select-node?id=' + encodeURIComponent(currentSelectedNode ? currentSelectedNode.id : 0), { method: 'POST' }).catch(function(){});
    }

    if (typeof renderSelectionOverlay === 'function') renderSelectionOverlay(getStudioSelNode());
    if (typeof renderIsolationPanels === 'function') renderIsolationPanels();
    if (typeof updateQuickSelectionHud === 'function') updateQuickSelectionHud();
    if (typeof window.renderQuickSelDropup === 'function') window.renderQuickSelDropup(true);
    var lt = document.getElementById('layerTree');
    if (lt && typeof renderLayers === 'function') {
      var curS = getStudioSelNode();
      lt.innerHTML = renderLayers(tree, 0, new Set(curS ? [curS.id] : []));
    }

    if (typeof window.__invalidateRenderBoundsSync === 'function') {
      window.__invalidateRenderBoundsSync();
    }
    reloadCanvasPngPreservingCamera(data && data.epoch ? (data.epoch + '_' + Date.now()) : Date.now());
    if (typeof lastPngKey !== 'undefined') lastPngKey = '';
    if (typeof pollState === 'function') {
      setTimeout(function() { pollState(true); }, 120);
    }
    if (canvasBlkState.open) window.renderCanvasBlockPopover();
  }
  window.fcSyncAfterExternalCanvasMutate = syncStudioAfterCanvasMutate;

  var hydratedNodePropsCache = {};
  function hydrateSelectedNodeStyleIfNeeded(sel) {
    if (!sel || !sel.id) return;
    var revStr = (typeof latestRev === 'string' && latestRev) ? latestRev : '0';
    var cacheKey = String(sel.id) + ':' + revStr;
    if (hydratedNodePropsCache[cacheKey]) return;
    if (sel.cornerRadius !== undefined && sel.opacity !== undefined && (sel.type !== 'TEXT' || sel.fontSize !== undefined)) {
      var ctCheck = sel.type === 'TEXT' ? null : findFirstChildTextInNode(sel);
      if (!ctCheck || ctCheck.fontSize !== undefined) {
        hydratedNodePropsCache[cacheKey] = true;
        return;
      }
    }
    hydratedNodePropsCache[cacheKey] = 'pending';
    fetch(PROXY_BASE + '/api/proto/node-props?appId=' + encodeURIComponent(CUR_APP) + '&studioPort=' + CUR_PORT + '&id=' + encodeURIComponent(sel.id), { cache: 'no-store' })
      .then(function(r) { return r.json(); })
      .then(function(d) {
        if (!d || !d.ok || !d.node || !d.node.id) return;
        hydratedNodePropsCache[cacheKey] = true;
        var fresh = d.node;
        var tree = getStudioPageTree();
        replaceNodeInTree(tree, fresh);
        var curSel = getStudioSelNode();
        if (curSel && Number(curSel.id) === Number(fresh.id)) {
          Object.assign(curSel, fresh);
          var activeEl = document.activeElement;
          var focusInsidePop = Boolean(activeEl && activeEl.closest && activeEl.closest('#fcCanvasBlockPopover') && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA'));
          if (canvasBlkState.open && !focusInsidePop) {
            window.renderCanvasBlockPopover();
          }
        }
      })
      .catch(function() {});
  }

  window.renderCanvasBlockPopover = function() {
    var pop = document.getElementById('fcCanvasBlockPopover');
    var hdrBtn = document.getElementById('btnCanvasBlockBuilder');
    if (typeof window.syncCanvasEditAddBtnLabels === 'function') window.syncCanvasEditAddBtnLabels();
    if (!pop) return;
    if (hdrBtn) hdrBtn.classList.toggle('open', canvasBlkState.open);
    pop.classList.toggle('open', canvasBlkState.open);
    if (!canvasBlkState.open) return;

    var ctx = resolveCanvasPlacementContext();
    var iso = getStudioIsoRoot();
    var inspectedCopied = (window.__fcInspectedCopiedAsset && window.__fcInspectedCopiedAsset.snapshotNode) ? window.__fcInspectedCopiedAsset.snapshotNode : null;
    var sel = inspectedCopied || getStudioSelNode();
    var tree = getStudioPageTree();
    var selChain = (sel && typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || [sel]) : (sel ? [sel] : []);
    var isEditableChildSel = Boolean(inspectedCopied || (sel && (iso ? (sel.id !== iso.id) : (selChain.length >= 2))));
    var dis = canvasBlkState.busy ? ' disabled' : '';

    var selHtml = '';
    if (isEditableChildSel && sel) {
      hydrateSelectedNodeStyleIfNeeded(sel);
      var ab = sel.absoluteBounds || {};
      var ownTxt = (sel.type === 'TEXT' && sel.characters != null) ? sel.characters : null;
      var childTxtNode = ownTxt === null ? findFirstChildTextInNode(sel) : null;
      var txtVal = ownTxt !== null ? ownTxt : (childTxtNode ? childTxtNode.characters : null);
      var curFontSize = (sel.type === 'TEXT')
        ? (typeof sel.fontSize === 'number' && sel.fontSize > 0 ? Math.round(sel.fontSize * 10) / 10 : 14)
        : (childTxtNode && typeof childTxtNode.fontSize === 'number' && childTxtNode.fontSize > 0 ? Math.round(childTxtNode.fontSize * 10) / 10 : 13);
      var childTxtColorHex = childTxtNode ? firstHexFromNodePaints(childTxtNode.fills) : '';
      var fillHex = firstHexFromNodePaints(sel.fills);
      var strokeHex = firstHexFromNodePaints(sel.strokes);
      var strokeWt = (typeof sel.strokeWeight === 'number' && sel.strokeWeight >= 0) ? Math.round(sel.strokeWeight * 10) / 10 : (strokeHex ? 1 : 0);
      var radVal = (typeof sel.cornerRadius === 'number' && sel.cornerRadius >= 0) ? Math.round(sel.cornerRadius) : 0;
      var opVal = (typeof sel.opacity === 'number' && !isNaN(sel.opacity)) ? Math.round(sel.opacity * 100) / 100 : 1;
      var canRadius = !(sel.type === 'TEXT' || sel.type === 'LINE');
      var enterAttr = ' onkeydown="if(event.key===\'Enter\'){event.preventDefault();window.fcCanvasApplyQuickProps();}"';

      selHtml = '<div class="fcb-sel-card">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">' +
          '<span style="font-weight:800;color:#7dd3fc;font-size:11.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">✎ ' + esc(cleanActionLabel(sel.name || ('#' + sel.id))) + '</span>' +
          '<div style="display:flex;align-items:center;gap:5px;flex-shrink:0;">' +
            '<span style="font-family:monospace;font-size:9.5px;padding:1px 5px;border-radius:4px;background:rgba(56,189,248,0.14);border:1px solid rgba(56,189,248,0.3);color:#bae6fd;">' + esc(sel.type || 'NODE') + '</span>' +
            '<span style="font-family:monospace;font-size:10px;color:#94a3b8;">#' + sel.id + '</span>' +
          '</div>' +
        '</div>' +
        '<div class="pp-act-strip">' +
          '<button type="button" class="pp-act-btn dup"' + dis + ' onclick="window.fcCanvasDuplicateSelected()" title="Clone selected asset on the same layer (Ctrl/Cmd+D)">⧉ Duplicate</button>' +
          '<button type="button" class="pp-act-btn"' + dis + ' onclick="window.fcCanvasNudgeSelected(0, -10, event)" title="Move Up 10px (or click &amp; drag directly on component!)">↑ Up</button>' +
          '<button type="button" class="pp-act-btn"' + dis + ' onclick="window.fcCanvasNudgeSelected(0, 10, event)" title="Move Down 10px (or click &amp; drag directly on component!)">↓ Down</button>' +
          '<button type="button" class="pp-act-btn del"' + dis + ' onclick="window.fcCanvasDeleteSelected()" title="Delete selected asset (Delete key)">🗑 Del</button>' +
        '</div>' +
        (txtVal !== null ? (
          '<div style="display:grid;grid-template-columns:' + (childTxtNode ? '1fr 64px 86px' : '1fr 72px') + ';gap:5px;align-items:end;">' +
            '<div>' +
              '<label class="fcb-mini-lbl">' + (sel.type === 'TEXT' ? 'Text Content' : 'Label Text') + '</label>' +
              '<input type="text" class="pp-inp" id="fcbQuickText" value="' + esc(txtVal) + '" placeholder="Label / text…" style="height:28px;padding:0 8px;font-size:11.5px;"' + enterAttr + '/>' +
            '</div>' +
            '<div>' +
              '<label class="fcb-mini-lbl">Font px</label>' +
              '<input type="number" class="pp-inp" id="fcbQuickFontSize" value="' + curFontSize + '" min="6" max="140" step="0.5" title="Font Size (px)" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
            '</div>' +
            (childTxtNode ? (
              '<div>' +
                '<label class="fcb-mini-lbl">Text Color</label>' +
                '<div class="pp-color-row">' +
                  '<input type="color" class="pp-color-swatch" style="width:26px;height:28px;" value="' + esc(childTxtColorHex || '#ffffff') + '" oninput="document.getElementById(\'fcbQuickTextColor\').value=this.value"/>' +
                  '<input type="text" class="pp-inp" id="fcbQuickTextColor" value="' + esc(childTxtColorHex) + '" placeholder="#hex" style="height:28px;padding:0 5px;font-size:10.5px;"' + enterAttr + '/>' +
                '</div>' +
              '</div>'
            ) : '') +
          '</div>'
        ) : '') +
        '<div style="display:grid;grid-template-columns:1fr 1.25fr;gap:6px;align-items:end;">' +
          '<div>' +
            '<label class="fcb-mini-lbl">' + (sel.type === 'TEXT' ? 'Text Fill' : 'Fill Color') + '</label>' +
            '<div class="pp-color-row">' +
              '<input type="color" class="pp-color-swatch" id="fcbQuickFillPicker" style="width:26px;height:28px;" value="' + esc(fillHex || '#38bdf8') + '" oninput="document.getElementById(\'fcbQuickFill\').value=this.value"/>' +
              '<input type="text" class="pp-inp" id="fcbQuickFill" value="' + esc(fillHex) + '" placeholder="#hex or none" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
            '</div>' +
          '</div>' +
          '<div>' +
            '<label class="fcb-mini-lbl">Stroke Color &amp; Wt</label>' +
            '<div class="pp-color-row">' +
              '<input type="color" class="pp-color-swatch" id="fcbQuickStrokePicker" style="width:26px;height:28px;" value="' + esc(strokeHex || '#38bdf8') + '" oninput="document.getElementById(\'fcbQuickStroke\').value=this.value;var sw=document.getElementById(\'fcbQuickStrokeWeight\');if(sw&&Number(sw.value||0)===0)sw.value=\'1\';"/>' +
              '<input type="text" class="pp-inp" id="fcbQuickStroke" value="' + esc(strokeHex) + '" placeholder="#hex or none" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
              '<input type="number" class="pp-inp" id="fcbQuickStrokeWeight" value="' + strokeWt + '" min="0" max="24" step="0.5" title="Stroke Weight (px)" style="width:46px;flex:0 0 46px;height:28px;padding:0 5px;font-size:11px;"' + enterAttr + '/>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:5px;align-items:end;">' +
          '<div>' +
            '<label class="fcb-mini-lbl">Radius</label>' +
            '<input type="number" class="pp-inp" id="fcbQuickRadius" value="' + radVal + '" min="0" max="999"' + (canRadius ? '' : ' disabled') + ' title="Corner Radius (px)" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
          '</div>' +
          '<div>' +
            '<label class="fcb-mini-lbl">Opacity</label>' +
            '<input type="number" class="pp-inp" id="fcbQuickOpacity" value="' + opVal + '" min="0.05" max="1" step="0.05" title="Opacity (0.05 – 1.0)" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
          '</div>' +
          '<div>' +
            '<label class="fcb-mini-lbl">W (px)</label>' +
            '<input type="number" class="pp-inp" id="fcbQuickW" value="' + Math.round(ab.width || sel.width || 120) + '" min="4" title="Width (px)" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
          '</div>' +
          '<div>' +
            '<label class="fcb-mini-lbl">H (px)</label>' +
            '<input type="number" class="pp-inp" id="fcbQuickH" value="' + Math.round(ab.height || sel.height || 40) + '" min="4" title="Height (px)" style="height:28px;padding:0 6px;font-size:11px;"' + enterAttr + '/>' +
          '</div>' +
        '</div>' +
        '<button type="button" class="pp-apply-btn" style="height:30px;width:100%;justify-content:center;font-size:11.5px;"' + dis + ' onclick="window.fcCanvasApplyQuickProps()">✓ Apply Style</button>' +
      '</div>';
    } else {
      selHtml = '<div style="padding:7px 9px;border-radius:9px;background:rgba(15,23,42,0.65);border:1px dashed rgba(148,163,184,0.28);font-size:11px;color:#94a3b8;line-height:1.35;">' +
        '💡 Click any child asset on the canvas (or in the left layer tree) to edit its <strong style="color:#e2e8f0;">Fill, Stroke, Radius, Opacity, Text &amp; W×H</strong> here.' +
      '</div>';
    }

    var popTitle = isEditableChildSel ? 'Edit Style &amp; Add' : 'Edit &amp; Add';

    pop.innerHTML =
      '<div class="fcb-hdr">' +
        '<div style="display:flex;align-items:center;gap:6px;min-width:0;">' +
          '<span style="font-size:13.5px;color:#7dd3fc;">✎</span>' +
          '<span style="font-weight:800;color:#fef3c7;font-size:12px;letter-spacing:0.2px;">' + popTitle + '</span>' +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:5px;">' +
          '<button type="button" class="fcb-free-chip' + (canvasBlkState.freeDrag ? '' : ' is-flow') + '" onclick="window.fcToggleCanvasFreeDrag()" title="When Free-Drag is ON, dropped items ignore Auto-Layout lock so you can drag them anywhere on the component">' +
            (canvasBlkState.freeDrag ? '✥ Free-Drag: ON' : '▤ Auto-Stack') +
          '</button>' +
          '<button type="button" class="pp-btn" style="height:23px;padding:0 6px;font-size:11px;" onclick="window.fcCanvasUndoRedo(\'undo\')" title="Undo">↶</button>' +
          '<button type="button" class="pp-btn" style="height:23px;padding:0 6px;font-size:11px;" onclick="window.fcCanvasUndoRedo(\'redo\')" title="Redo">↷</button>' +
          '<button type="button" class="pp-desel-btn" style="height:23px;" onclick="window.toggleCanvasBlockBuilder(null, false)" title="Close">✕</button>' +
        '</div>' +
      '</div>' +

      selHtml +

      '<div class="fcb-sec-div"><span>＋ Add Component</span><span style="font-weight:600;color:#6ee7b7;font-size:9.5px;text-transform:none;">0ms · No AI</span></div>' +

      '<div class="pp-place-pill">' +
        '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + esc(ctx.targetLabel) + '">🎯 ' + esc(ctx.targetLabel) + '</span>' +
        (ctx.hasSubToggle
          ? '<button type="button" class="pp-place-mode-btn" onclick="window.fcToggleIsoSubTarget()">' + (canvasBlkState.isoSubTargetMode === 'selected' ? '⇄ Isolated Root' : '⇄ Sub-Frame') + '</button>'
          : '<span style="color:#6ee7b7;font-size:9.5px;flex-shrink:0;">Same Layer</span>') +
      '</div>' +

      '<div class="pp-block-grid">' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'button\')">🔘 Button</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'pill\')">💊 Pill</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'text\')">𝐓 Text</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'card\')">▭ Card</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'input\')">⌨ Input</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'badge\')">★ Icon</button>' +
      '</div>' +

      '<div class="pp-row2">' +
        '<button type="button" class="pp-blk-btn is-frame"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'screen\')">📱 + New Screen</button>' +
        '<button type="button" class="pp-blk-btn is-frame"' + dis + ' onclick="window.fcCanvasPlaceBlock(\'modal\')">⧉ + New Modal</button>' +
      '</div>' +

      '<button type="button" class="pp-blk-btn is-ai-asset"' + dis + ' onclick="window.openFcAiAssetModal(\'canvas\')" title="Generate App Icons, 16:9 TV Backdrops &amp; Hero Art via Google AI Ultra / Imagen — drops onto .figcraft &amp; saves PNG to codebase!">✦ + AI Asset (Imagen / Ultra)</button>' +

      '<div style="font-size:10.5px;color:#94a3b8;line-height:1.35;display:flex;align-items:center;justify-content:space-between;gap:6px;">' +
        '<span>✥ Click &amp; drag any child asset directly on the canvas to move it anywhere.</span>' +
      '</div>';
  };

  window.toggleCanvasBlockBuilder = function(ev, forceVal) {
    if (ev) { ev.preventDefault(); ev.stopPropagation(); }
    if (IS_SELF_FC && forceVal !== false) {
      if (typeof showStudioToast === 'function') showStudioToast('Use Master Orchestrator (:8780) to edit FigCraft Studio itself', 'amber');
      return;
    }
    canvasBlkState.open = (typeof forceVal === 'boolean') ? forceVal : !canvasBlkState.open;
    if (canvasBlkState.open && typeof closeDropdowns === 'function') closeDropdowns();
    window.renderCanvasBlockPopover();
  };

  window.fcToggleCanvasFreeDrag = function() {
    canvasBlkState.freeDrag = !canvasBlkState.freeDrag;
    window.renderCanvasBlockPopover();
  };

  window.fcToggleIsoSubTarget = function() {
    canvasBlkState.isoSubTargetMode = (canvasBlkState.isoSubTargetMode === 'selected') ? 'iso_root' : 'selected';
    window.renderCanvasBlockPopover();
  };

  window.fcCanvasPlaceBlock = async function(preset) {
    if (canvasBlkState.busy) return;
    if (IS_SELF_FC) {
      if (typeof showStudioToast === 'function') showStudioToast('Use Master Orchestrator (:8780) to edit FigCraft Studio itself', 'amber');
      return;
    }
    var ctx = resolveCanvasPlacementContext();
    if (!ctx.frameId) {
      if (typeof showStudioToast === 'function') showStudioToast('Select a frame or component first', 'amber');
      return;
    }
    canvasBlkState.busy = true;
    window.renderCanvasBlockPopover();
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'create_block',
          preset: preset,
          frameId: ctx.frameId,
          isolateRootId: ctx.isolateRootId,
          targetId: ctx.targetId,
          placeMode: ctx.placeMode,
          freeDrag: Boolean(canvasBlkState.freeDrag)
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'Failed to place block');
      } else {
        var pickId = Number(data.newNodeId || data.newFrameId || 0);
        if (data.newFrameId && ctx.isIso && typeof exitAllIsolations === 'function') {
          exitAllIsolations();
        }
        await syncStudioAfterCanvasMutate(data, pickId);
        if (typeof showStudioToast === 'function') {
          showStudioToast('＋ Added ' + preset.toUpperCase() + (ctx.isIso ? ' onto isolated component — drag anywhere!' : ' — drag to reposition!'), 'success');
        }
      }
    } catch (err) {
      alert('Block builder failed: ' + err);
    } finally {
      canvasBlkState.busy = false;
      window.renderCanvasBlockPopover();
    }
  };

  window.fcCanvasDuplicateSelected = async function() {
    var sel = getStudioSelNode();
    var iso = getStudioIsoRoot();
    if (!sel || (iso && sel.id === iso.id) || canvasBlkState.busy || IS_SELF_FC) return;
    var tree = getStudioPageTree();
    var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || [sel]) : [sel];
    var rootId = iso ? iso.id : (chain[0] ? chain[0].id : 0);
    canvasBlkState.busy = true;
    window.renderCanvasBlockPopover();
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'duplicate',
          nodeId: sel.id,
          frameId: rootId,
          isolateRootId: iso ? iso.id : 0,
          freeDrag: Boolean(canvasBlkState.freeDrag)
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        await syncStudioAfterCanvasMutate(data, Number(data.newNodeId || sel.id));
        if (typeof showStudioToast === 'function') showStudioToast('⧉ Cloned asset #' + sel.id, 'success');
      } else if (data && data.error) {
        alert(data.error);
      }
    } finally {
      canvasBlkState.busy = false;
      window.renderCanvasBlockPopover();
    }
  };

  window.fcCanvasDeleteSelected = async function() {
    var sel = getStudioSelNode();
    var iso = getStudioIsoRoot();
    if (!sel || (iso && sel.id === iso.id) || canvasBlkState.busy || IS_SELF_FC) return;
    var tree = getStudioPageTree();
    var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || [sel]) : [sel];
    if (!iso && chain.length < 2) {
      if (typeof showStudioToast === 'function') showStudioToast('Select a child asset inside a screen/component to delete', 'amber');
      return;
    }
    canvasBlkState.busy = true;
    window.renderCanvasBlockPopover();
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'delete',
          nodeId: sel.id,
          frameId: iso ? iso.id : (chain[0] ? chain[0].id : 0),
          isolateRootId: iso ? iso.id : 0
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        await syncStudioAfterCanvasMutate(data, 0);
        if (typeof showStudioToast === 'function') showStudioToast('🗑 Deleted asset (↶ Undo to restore)', 'info');
      } else if (data && data.error) {
        alert(data.error);
      }
    } finally {
      canvasBlkState.busy = false;
      window.renderCanvasBlockPopover();
    }
  };

  window.fcCanvasApplyQuickProps = async function() {
    var sel = (window.__fcInspectedCopiedAsset && window.__fcInspectedCopiedAsset.snapshotNode) || getStudioSelNode();
    var iso = getStudioIsoRoot();
    if (!sel || canvasBlkState.busy || IS_SELF_FC) return;
    var props = {};
    var fillEl = document.getElementById('fcbQuickFill');
    var origFill = firstHexFromNodePaints(sel.fills);
    if (fillEl && fillEl.value.trim() && fillEl.value.trim() !== origFill) {
      props.fill = fillEl.value.trim();
    }

    var strokeEl = document.getElementById('fcbQuickStroke');
    var strokeWtEl = document.getElementById('fcbQuickStrokeWeight');
    var origStroke = firstHexFromNodePaints(sel.strokes);
    var origStrokeWt = (typeof sel.strokeWeight === 'number') ? Math.round(sel.strokeWeight * 10) / 10 : (origStroke ? 1 : 0);
    if (strokeEl) {
      var sv = strokeEl.value.trim();
      if (sv && sv !== origStroke) {
        props.stroke = sv;
      }
    }
    if (strokeWtEl && strokeWtEl.value !== '') {
      var swNum = Math.max(0, Number(strokeWtEl.value));
      if (!isNaN(swNum) && (swNum !== origStrokeWt || props.stroke)) {
        props.strokeWeight = (swNum === 0 && props.stroke && props.stroke.toLowerCase() !== 'none') ? 1 : swNum;
      }
    }

    var radEl = document.getElementById('fcbQuickRadius');
    var origRad = (typeof sel.cornerRadius === 'number') ? Math.round(sel.cornerRadius) : 0;
    if (radEl && !radEl.disabled && radEl.value !== '') {
      var rNum = Math.max(0, Number(radEl.value));
      if (!isNaN(rNum) && rNum !== origRad) props.cornerRadius = rNum;
    }

    var opEl = document.getElementById('fcbQuickOpacity');
    var origOp = (typeof sel.opacity === 'number' && !isNaN(sel.opacity)) ? Math.round(sel.opacity * 100) / 100 : 1;
    if (opEl && opEl.value !== '') {
      var opNum = Math.min(1, Math.max(0.05, Number(opEl.value)));
      if (!isNaN(opNum) && Math.abs(opNum - origOp) > 0.005) props.opacity = opNum;
    }

    var ab = sel.absoluteBounds || {};
    var wEl = document.getElementById('fcbQuickW');
    if (wEl && wEl.value !== '' && Number(wEl.value) !== Math.round(ab.width || sel.width || 0)) props.width = Math.max(4, Number(wEl.value));
    var hEl = document.getElementById('fcbQuickH');
    if (hEl && hEl.value !== '' && Number(hEl.value) !== Math.round(ab.height || sel.height || 0)) props.height = Math.max(4, Number(hEl.value));

    var txtEl = document.getElementById('fcbQuickText');
    var fsEl = document.getElementById('fcbQuickFontSize');
    var tcEl = document.getElementById('fcbQuickTextColor');
    var childPatch = null;
    if (sel.type === 'TEXT') {
      if (txtEl && txtEl.value !== (sel.characters || '')) props.characters = txtEl.value;
      if (fsEl && fsEl.value !== '') {
        var fsNum = Math.max(6, Number(fsEl.value));
        if (!isNaN(fsNum) && fsNum !== Number(sel.fontSize || 0)) props.fontSize = fsNum;
      }
    } else {
      var ctn = findFirstChildTextInNode(sel);
      if (ctn && ctn.id) {
        var cp = { id: ctn.id };
        var hasCp = false;
        if (txtEl && txtEl.value !== (ctn.characters || '')) {
          cp.characters = txtEl.value;
          hasCp = true;
        }
        if (fsEl && fsEl.value !== '') {
          var cfsNum = Math.max(6, Number(fsEl.value));
          if (!isNaN(cfsNum) && cfsNum !== Number(ctn.fontSize || 0)) {
            cp.fontSize = cfsNum;
            hasCp = true;
          }
        }
        if (tcEl && tcEl.value.trim()) {
          var origTc = firstHexFromNodePaints(ctn.fills);
          if (tcEl.value.trim() !== origTc) {
            cp.fill = tcEl.value.trim();
            hasCp = true;
          }
        }
        if (hasCp) childPatch = cp;
      }
    }

    if (!Object.keys(props).length && !childPatch) {
      if (typeof showStudioToast === 'function') showStudioToast('No style changes to apply', 'info');
      return;
    }

    canvasBlkState.busy = true;
    window.renderCanvasBlockPopover();
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'set',
          nodeId: sel.id,
          isolateRootId: iso ? iso.id : 0,
          props: props,
          childTextPatch: childPatch,
          linkAction: 'keep'
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        hydratedNodePropsCache = {};
        await syncStudioAfterCanvasMutate(data, sel.id);
        if (typeof showStudioToast === 'function') showStudioToast('✓ Style updated on #' + sel.id, 'success');
      } else if (data && data.error) {
        alert(data.error);
      }
    } finally {
      canvasBlkState.busy = false;
      window.renderCanvasBlockPopover();
    }
  };

  window.fcCanvasMoveByDelta = async function(nodeId, dxDesign, dyDesign, toastLabel) {
    if (!nodeId || canvasBlkState.busy || IS_SELF_FC) return;
    var iso = getStudioIsoRoot();
    var tree = getStudioPageTree();
    var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, nodeId) || []) : [];
    var rootFrameId = chain.length ? chain[0].id : (iso ? iso.id : 0);
    canvasBlkState.busy = true;
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'move_node',
          nodeId: Number(nodeId),
          dx: Number(dxDesign.toFixed(2)),
          dy: Number(dyDesign.toFixed(2)),
          rootFrameId: Number(rootFrameId || 0),
          isolateRootId: iso ? Number(iso.id) : 0
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        await syncStudioAfterCanvasMutate(data, Number(nodeId));
        if (toastLabel && typeof showStudioToast === 'function') showStudioToast(toastLabel, 'info');
      } else if (data && data.error && typeof showStudioToast === 'function') {
        showStudioToast(data.error, 'amber');
      }
    } finally {
      canvasBlkState.busy = false;
      if (canvasBlkState.open) window.renderCanvasBlockPopover();
    }
  };

  window.fcCanvasNudgeSelected = function(dx, dy, ev) {
    var sel = getStudioSelNode();
    var iso = getStudioIsoRoot();
    if (!sel || (iso && sel.id === iso.id)) return;
    var mult = (ev && ev.shiftKey) ? 3 : 1;
    window.fcCanvasMoveByDelta(sel.id, dx * mult, dy * mult, 'Moved (' + (dx * mult) + ', ' + (dy * mult) + ')');
  };

  window.fcCanvasUndoRedo = async function(op) {
    if (IS_SELF_FC) return;
    var iso = getStudioIsoRoot();
    var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: op, isolateRootId: iso ? iso.id : 0 })
    });
    var data = await res.json();
    if (data && data.ok) {
      await syncStudioAfterCanvasMutate(data, 0);
      if (typeof showStudioToast === 'function') showStudioToast(op === 'undo' ? '↶ Undid last change' : '↷ Redid change', 'info');
    }
  };

  // Show direct children + 1-level unwrapped list items together in #isoLeftList & #quickSelDropup so same-layer assets always appear together!
  (function enhanceIsoAndDropupSameLayerListing() {
    var origRenderIsoPanels = window.renderIsolationPanels || (typeof renderIsolationPanels === 'function' ? renderIsolationPanels : null);
    if (origRenderIsoPanels && !window.__wrappedIsoSameLayerV19) {
      window.__wrappedIsoSameLayerV19 = true;
      var patchedRenderIso = function() {
        origRenderIsoPanels();
        if (window.__isoTabbedLeftV31) return;
        var iso = getStudioIsoRoot();
        var leftList = document.getElementById('isoLeftList');
        var leftHdr = document.getElementById('isoLeftHdr');
        if (!iso || !leftList || typeof renderIsoComponentRow !== 'function') return;
        var directKids = iso.children || [];
        if (!directKids.length) return;
        // If isolated component has wrapper frame(s) (like CategorySidebar List) alongside newly added sibling assets, show both clearly in Components on Isolation!
        var hasWrapperWithKids = directKids.some(function(k) { return k && Array.isArray(k.children) && k.children.length > 0 && !/^(Btn|Pill|Badge|Input)\b/i.test(k.name || ''); });
        if (!hasWrapperWithKids) return;
        var sel = getStudioSelNode();
        var isSubSel = Boolean(sel && sel.id !== iso.id);
        var selId = isSubSel ? sel.id : -1;
        var subChain = (isSubSel && typeof findNodeChainById === 'function') ? (findNodeChainById([iso], selId) || []) : [];
        var ancSet = new Set(subChain.slice(0, -1).map(function(n) { return n.id; }));
        var rowsHtml = '';
        var totalShown = 0;
        for (var i = 0; i < directKids.length; i++) {
          var ch = directKids[i];
          if (!ch) continue;
          rowsHtml += renderIsoComponentRow(ch, 0, selId, ancSet, '');
          totalShown++;
          var isAtomicCtrl = /^(Btn|Pill|Badge|Input)\b/i.test(ch.name || '');
          if (!isAtomicCtrl && Array.isArray(ch.children) && ch.children.length > 0 && ch.children.length <= 32) {
            var pLbl = (typeof cleanNodeName === 'function') ? cleanNodeName(ch) : (ch.name || '');
            for (var j = 0; j < ch.children.length; j++) {
              rowsHtml += renderIsoComponentRow(ch.children[j], 11, selId, ancSet, pLbl);
              totalShown++;
            }
          }
        }
        leftList.innerHTML = rowsHtml;
        if (leftHdr) leftHdr.textContent = 'Components on Isolation (' + totalShown + ')';
      };
      window.renderIsolationPanels = patchedRenderIso;
      try { renderIsolationPanels = patchedRenderIso; } catch (_) {}
    }
  })();

  // Direct 60fps Click-and-Drag Anywhere on Main & Isolated Studio Canvas
  (function bindMainCanvasAssetDragV19() {
    var stgEl = document.getElementById('stage');
    if (!stgEl || stgEl.__fcDragAnywhereBoundV19) return;
    stgEl.__fcDragAnywhereBoundV19 = true;

    var spaceDown = false;
    window.addEventListener('keydown', function(ev) {
      if (ev.code === 'Space') spaceDown = true;
      if (document.body.classList.contains('proto-play-open')) return;
      if (ev.key === 'Escape' && canvasBlkState.open) {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        window.toggleCanvasBlockBuilder(null, false);
        return;
      }
      var tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toUpperCase() : '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (ev.target && ev.target.isContentEditable)) return;
      var sel = getStudioSelNode();
      var iso = getStudioIsoRoot();
      if (!sel || (iso && sel.id === iso.id)) return;
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === 'd' || ev.key === 'D')) {
        ev.preventDefault();
        window.fcCanvasDuplicateSelected();
      } else if (ev.key === 'Delete' || ev.key === 'Backspace') {
        ev.preventDefault();
        window.fcCanvasDeleteSelected();
      } else if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].indexOf(ev.key) !== -1) {
        ev.preventDefault();
        var stp = ev.shiftKey ? 24 : 8;
        var dx = ev.key === 'ArrowLeft' ? -stp : (ev.key === 'ArrowRight' ? stp : 0);
        var dy = ev.key === 'ArrowUp' ? -stp : (ev.key === 'ArrowDown' ? stp : 0);
        window.fcCanvasMoveByDelta(sel.id, dx, dy, '');
      }
    }, true);
    window.addEventListener('keyup', function(ev) {
      if (ev.code === 'Space') spaceDown = false;
    });

    function ensureDragReadoutTag() {
      var sbox = document.getElementById('selBox');
      if (!sbox) return null;
      var tag = document.getElementById('fcDragReadoutTag');
      if (!tag) {
        tag = document.createElement('span');
        tag.id = 'fcDragReadoutTag';
        sbox.appendChild(tag);
      }
      return tag;
    }

    function isUiOverlay(el) {
      return Boolean(window.__fcActiveResizeDrag || (el && el.closest && el.closest('.sel-resize-zone, .quick-sel-pill, .restore-dock-btn, .canvas-pagination-bar, .web-status-pill, .zen-restore-btn, .iso-panel, .iso-compact-bar, #fcAssetRegisterPanel, #standaloneRegisterDockBtn, #fcCanvasBlockPopover')));
    }

    function pickDraggableAssetAt(clientX, clientY) {
      if (IS_SELF_FC || spaceDown || canvasBlkState.busy || window.__fcActiveResizeDrag) return null;
      var cImg = document.getElementById('canvasImg');
      if (!cImg || !cImg.naturalWidth || !cImg.naturalHeight || typeof getActiveBounds !== 'function' || typeof findHitStack !== 'function') return null;
      var rect = cImg.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return null;
      var cb = getActiveBounds();
      var u = (clientX - rect.left) / Math.max(1, rect.width);
      var v = (clientY - rect.top) / Math.max(1, rect.height);
      var pageX = cb.minX + u * cb.width;
      var pageY = cb.minY + v * cb.height;

      var iso = getStudioIsoRoot();
      var sel = getStudioSelNode();
      var tree = getStudioPageTree();

      // 1. Direct #selBox interior grab: if user presses anywhere inside the visible #selBox of a selected child asset (even if dragged outside parent/canvasImg!), always grab it!
      if (sel && sel.absoluteBounds && (!iso || sel.id !== iso.id)) {
        var chain = (typeof findNodeChainById === 'function') ? (findNodeChainById(tree, sel.id) || []) : [];
        if (iso || chain.length >= 2) {
          var sboxEl = document.getElementById('selBox');
          if (sboxEl && sboxEl.style.display !== 'none') {
            var sbr = sboxEl.getBoundingClientRect();
            if (sbr.width > 2 && sbr.height > 2 && clientX >= sbr.left - 4 && clientX <= sbr.right + 4 && clientY >= sbr.top - 4 && clientY <= sbr.bottom + 4) {
              return { node: sel, imgRect: rect, cb: cb };
            }
          }
          var sab = sel.absoluteBounds;
          if (pageX >= sab.x - 4 && pageX <= sab.x + sab.width + 4 && pageY >= sab.y - 4 && pageY <= sab.y + sab.height + 4) {
            return { node: sel, imgRect: rect, cb: cb };
          }
        }
      }

      // 2. In Isolate mode (or Single-View Pagination), pressing & dragging on ANY child asset drags that asset unit cleanly (even if outside original parent bounds)!
      var activeHitRoot = iso || ((typeof window.getPaginatedActiveRoot === 'function') ? window.getPaginatedActiveRoot() : null);
      if (activeHitRoot && activeHitRoot.absoluteBounds) {
        var stack = findHitStack([activeHitRoot], pageX, pageY, 2);
        if (stack && stack.length >= 2) {
          var iab = activeHitRoot.absoluteBounds;
          var cand = stack[stack.length - 1];
          // Prefer atomic interactive controls over inner raw TEXT glyphs, and avoid grabbing giant full-width list wrappers when a specific child item was hit
          if (iso) {
            cand = stack[1];
            if (stack.length >= 3 && cand.absoluteBounds && !/^(Btn|Pill|Card|Input|Badge)\b/i.test(cand.name || '')) {
              if (cand.absoluteBounds.width >= iab.width * 0.82 && (cand.children || []).length > 1) {
                cand = stack[2];
              }
            }
          } else {
            for (var si = stack.length - 1; si >= 1; si--) {
              if (stack[si].type !== 'TEXT' || si === 1) { cand = stack[si]; break; }
            }
          }
          if (cand && cand.id !== activeHitRoot.id && cand.absoluteBounds) {
            return { node: cand, imgRect: rect, cb: cb };
          }
        }
      }
      return null;
    }

    var liveDrag = null;

    function beginPotentialDrag(clientX, clientY, isTouch) {
      var picked = pickDraggableAssetAt(clientX, clientY);
      if (!picked) return false;
      var n = picked.node;
      var ab = n.absoluteBounds;
      liveDrag = {
        node: n,
        isTouch: isTouch,
        startClientX: clientX,
        startClientY: clientY,
        imgRect: picked.imgRect,
        cb: picked.cb,
        origAbX: ab.x,
        origAbY: ab.y,
        origAbW: ab.width,
        origAbH: ab.height,
        dxDesign: 0,
        dyDesign: 0,
        active: false
      };
      return true;
    }

    function updateLiveDrag(clientX, clientY, origEvent) {
      if (!liveDrag) return false;
      var dxPx = clientX - liveDrag.startClientX;
      var dyPx = clientY - liveDrag.startClientY;
      var thresh = liveDrag.isTouch ? 12 : 5;
      if (!liveDrag.active) {
        if (Math.hypot(dxPx, dyPx) < thresh) return false;
        liveDrag.active = true;
        // Cancel camera pan so stage stays still while dragging the asset!
        if (typeof dragging !== 'undefined') dragging = false;
        if (typeof touchMode !== 'undefined') touchMode = 'none';
        stgEl.classList.remove('dragging');
        currentSelectedNode = liveDrag.node;
        if (typeof renderSelectionOverlay === 'function') renderSelectionOverlay(liveDrag.node);
        var sboxInit = document.getElementById('selBox');
        if (sboxInit) sboxInit.classList.add('fc-live-dragging');
      }
      if (origEvent) {
        if (origEvent.cancelable) origEvent.preventDefault();
        origEvent.stopImmediatePropagation();
      }
      var cImg = document.getElementById('canvasImg');
      var rect = cImg ? cImg.getBoundingClientRect() : liveDrag.imgRect;
      liveDrag.dxDesign = (dxPx / Math.max(1, rect.width)) * liveDrag.cb.width;
      liveDrag.dyDesign = (dyPx / Math.max(1, rect.height)) * liveDrag.cb.height;

      var newAbX = liveDrag.origAbX + liveDrag.dxDesign;
      var newAbY = liveDrag.origAbY + liveDrag.dyDesign;
      var sbox = document.getElementById('selBox');
      if (sbox && cImg && cImg.naturalWidth && cImg.naturalHeight) {
        sbox.style.display = 'block';
        sbox.style.left = (((newAbX - liveDrag.cb.minX) / liveDrag.cb.width) * cImg.naturalWidth) + 'px';
        sbox.style.top = (((newAbY - liveDrag.cb.minY) / liveDrag.cb.height) * cImg.naturalHeight) + 'px';
        sbox.style.width = Math.max(4, (liveDrag.origAbW / liveDrag.cb.width) * cImg.naturalWidth) + 'px';
        sbox.style.height = Math.max(4, (liveDrag.origAbH / liveDrag.cb.height) * cImg.naturalHeight) + 'px';
        if (typeof updateSelectionOverlayScale === 'function') updateSelectionOverlayScale();
        var tag = ensureDragReadoutTag();
        if (tag) {
          var inv = 1 / Math.max(0.06, (typeof scale === 'number' ? scale : 1));
          tag.style.transform = 'translateY(-100%) scale(' + inv + ')';
          var iso = getStudioIsoRoot();
          var refX = iso && iso.absoluteBounds ? Math.round(newAbX - iso.absoluteBounds.x) : Math.round(newAbX);
          var refY = iso && iso.absoluteBounds ? Math.round(newAbY - iso.absoluteBounds.y) : Math.round(newAbY);
          tag.textContent = '✥ ' + cleanActionLabel(liveDrag.node.name) + ' · X:' + refX + ' Y:' + refY;
        }
      }
      return true;
    }

    async function finishLiveDrag(origEvent) {
      if (!liveDrag) return;
      var st = liveDrag;
      liveDrag = null;
      var sbox = document.getElementById('selBox');
      if (sbox) sbox.classList.remove('fc-live-dragging');
      if (!st.active) return;
      if (origEvent) {
        if (origEvent.cancelable) origEvent.preventDefault();
        origEvent.stopImmediatePropagation();
      }
      if (Math.abs(st.dxDesign) < 0.5 && Math.abs(st.dyDesign) < 0.5) return;
      await window.fcCanvasMoveByDelta(st.node.id, st.dxDesign, st.dyDesign, '✓ Positioned ' + cleanActionLabel(st.node.name));
    }

    stgEl.addEventListener('mousedown', function(ev) {
      if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || isUiOverlay(ev.target)) return;
      beginPotentialDrag(ev.clientX, ev.clientY, false);
    }, true);

    window.addEventListener('mousemove', function(ev) {
      if (!liveDrag || liveDrag.isTouch) return;
      updateLiveDrag(ev.clientX, ev.clientY, ev);
    }, true);

    window.addEventListener('mouseup', function(ev) {
      if (!liveDrag || liveDrag.isTouch) return;
      finishLiveDrag(ev);
    }, true);

    stgEl.addEventListener('touchstart', function(ev) {
      if (ev.touches.length !== 1 || isUiOverlay(ev.target)) {
        liveDrag = null;
        return;
      }
      var t = ev.touches[0];
      beginPotentialDrag(t.clientX, t.clientY, true);
    }, { capture: true, passive: true });

    stgEl.addEventListener('touchmove', function(ev) {
      if (!liveDrag || !liveDrag.isTouch) return;
      if (ev.touches.length !== 1) {
        var sb = document.getElementById('selBox');
        if (sb) sb.classList.remove('fc-live-dragging');
        liveDrag = null;
        return;
      }
      var t = ev.touches[0];
      updateLiveDrag(t.clientX, t.clientY, ev);
    }, { capture: true, passive: false });

    stgEl.addEventListener('touchend', function(ev) {
      if (!liveDrag || !liveDrag.isTouch) return;
      finishLiveDrag(ev);
    }, { capture: true, passive: false });
  })();

  var existingOv = document.getElementById('protoPlayOverlay');
  if (existingOv) existingOv.remove();

  var ov = document.createElement('div');
  ov.id = 'protoPlayOverlay';
  ov.innerHTML = `
    <div class="pp-topbar">
      <div class="pp-left">
        <button type="button" class="pp-btn pp-icon-btn" id="ppBtnBack" onclick="window.protoStepBack()" title="Navigate Back" aria-label="Back"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12.5 8H3.5M7.5 4L3.5 8l4 4"/></svg></button>
        <button type="button" class="pp-btn pp-icon-btn" id="ppBtnRestart" onclick="window.protoRestartFlow()" title="Restart Flow from Initial Screen" aria-label="Restart"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 8a5.5 5.5 0 1 1 1.4 3.7"/><path d="M2.5 3.5V6.5H5.5"/></svg></button>
        <div class="pp-screen-wrap" id="ppScreenWrap">
          <select class="pp-select" id="ppScreenSelect" onchange="window.protoJumpToFrame(Number(this.value))" title="Jump to any Screen or Modal" style="display:none"></select>
          <button type="button" class="pp-screen-btn" id="ppScreenBtn" onclick="window.toggleProtoScreenMenu(event)" aria-haspopup="listbox" title="Jump to any Screen or Modal"><span class="pp-screen-l"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="1.5" width="8" height="13" rx="1.5"/><path d="M7.2 12.2h1.6"/></svg><span id="ppScreenLabel">Screens</span></span><svg class="pp-ico pp-chev" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 4.5L6 7.5L9 4.5"/></svg></button>
          <div class="pp-screen-menu" id="ppScreenMenu"></div>
        </div>
      </div>
      <div class="pp-center">
        <div class="pp-seg">
          <button type="button" class="pp-seg-btn on-play" id="ppModePlayBtn" onclick="window.setProtoMode('play')"><svg class="pp-ico" viewBox="0 0 12 12" fill="currentColor"><path d="M3 2.2L9.5 6L3 9.8V2.2Z"/></svg><span>Interact</span></button>
          <button type="button" class="pp-seg-btn" id="ppModeEditBtn" onclick="window.setProtoMode('edit')"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M11.5 2.5a1.4 1.4 0 0 1 2 2L5 13H2.5v-2.5l9-8z"/></svg><span>Edit Live</span></button>
          <button type="button" class="pp-seg-btn pp-desk" id="ppBtnHotspots" onclick="window.toggleProtoHotspots()" title="Highlight all interactive hotspots"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2"/></svg><span>Hotspots</span></button>
        </div>
      </div>
      <div class="pp-right">
        <button type="button" class="pp-btn pp-icon-btn" id="ppBtnUndo" style="display:none !important" onclick="window.protoUndoRedo('undo')" title="Undo Live Edit" aria-label="Undo"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 6.5H10a3.5 3.5 0 1 1 0 7H7"/><path d="M6.5 4L4 6.5L6.5 9"/></svg></button>
        <button type="button" class="pp-btn pp-icon-btn pp-desk" id="ppBtnRedo" style="display:none !important" onclick="window.protoUndoRedo('redo')" title="Redo Live Edit" aria-label="Redo"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M11.5 6.5H6a3.5 3.5 0 1 0 0 7h3"/><path d="M9.5 4L12 6.5L9.5 9"/></svg></button>
        <button type="button" class="pp-btn pp-desk" id="ppBtnSave" onclick="window.protoUndoRedo('save')" title="Save .figcraft to disk"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12.5 14h-9A1.5 1.5 0 0 1 2 12.5v-9A1.5 1.5 0 0 1 3.5 2h7.4L14 5.1v7.4a1.5 1.5 0 0 1-1.5 1.5z"/><path d="M11 14V9.5H5V14M5 2v3h5"/></svg><span>Save</span></button>
        <a class="pp-btn pp-desk" id="ppBtnExportFig" href="#" download title="Export / Download updated .figcraft wireframe"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2.5v8M5 7.5l3 3 3-3M2.5 13h11"/></svg><span>Export</span></a>
        <button type="button" class="pp-btn pp-reg-top-btn pp-desk" id="ppTopRegBtn" style="display:none !important" onclick="if(window.toggleAssetRegisterPanel)window.toggleAssetRegisterPanel(event)" title="Open Multi-Asset Register (FROM → TO) — Ctrl+Click or Long-Press assets in Edit Live"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 10.5v2A1.5 1.5 0 0 0 4 14h8a1.5 1.5 0 0 0 1.5-1.5v-2"/><path d="M8 2.5v7.5M5.5 7.5L8 10l2.5-2.5"/></svg><span>Register</span> <span id="ppTopRegBadge" style="font-family:monospace;font-size:10.5px;"></span></button>
        <div class="pp-gem-wrap" id="ppTopGemWrap">
          <button type="button" class="pp-btn" id="ppCommitBtn" onclick="window.protoOpenCommit()" title="Review every screen you changed and commit each one to the app" style="border-color:rgba(251,146,60,.5);background:rgba(234,88,12,.14);color:#fdba74;font-weight:600">⇪ Commit to app <span id="ppCommitCount" style="font-family:monospace;font-size:10.5px"></span></button>
          <button type="button" class="pp-btn pp-gem-btn" id="ppTopGemBtn" onclick="window.toggleProtoGeminiMenu(event)" title="Choose Gemini Branch: Wireframe Only vs Apply to App"><span class="pp-gem-star">✦</span><span class="pp-gem-lbl pp-desk">Gemini</span><svg class="pp-ico pp-chev" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 4.5L6 7.5L9 4.5"/></svg></button>

          <div class="pp-gem-menu" id="ppTopGemMenu" onclick="event.stopPropagation()">
            <div class="pp-gem-menu-hdr">Edit w/ Gemini — Choose Branch</div>
            <button type="button" class="pp-gem-opt opt-wire" onclick="window.protoAskGemini('wireframe')">
              <span class="pp-gem-opt-title"><span style="color:#c4b5fd;">✦ Wireframe Only</span><span style="font-size:10px;color:#a78bfa;font-family:monospace;">MCP ONLY</span></span>
              <span class="pp-gem-opt-desc">Modify .figcraft layers &amp; prototype links only — zero edits to app code or builds.</span>
            </button>
            <button type="button" class="pp-gem-opt opt-app" onclick="window.protoAskGemini('app')">
              <span class="pp-gem-opt-title"><span style="color:#fcd34d;">⚡ Apply to App</span><span style="font-size:10px;color:#fbbf24;font-family:monospace;">CODE + SYNC</span></span>
              <span class="pp-gem-opt-desc">Implement design into real app sourceFiles, sync .figcraft &amp; flag restart/APK rebuild.</span>
            </button>
          </div>
        </div>
        <div class="pp-more-wrap" id="ppMoreWrap">
          <button type="button" class="pp-btn pp-icon-btn" id="ppBtnMore" onclick="window.toggleProtoMore(event)" title="More: Hotspots, Redo, Save, Export, Register" aria-haspopup="menu" aria-label="More actions"><svg class="pp-ico" viewBox="0 0 16 16" fill="currentColor"><circle cx="3.5" cy="8" r="1.3"/><circle cx="8" cy="8" r="1.3"/><circle cx="12.5" cy="8" r="1.3"/></svg></button>
          <div class="pp-more-menu" id="ppMoreMenu" onclick="event.stopPropagation()">
            <div class="pp-more-hdr">Canvas &amp; file tools</div>
            <button type="button" class="pp-more-item" data-more="hotspots"><span><span style="color:#38bdf8">◎</span> Highlight hotspots</span><span class="pp-more-pill" id="ppMoreHotPill">OFF</span></button>
            <button type="button" class="pp-more-item" data-more="redo"><span><svg class="pp-ico pp-ico-sm" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M11.5 6.5H6a3.5 3.5 0 1 0 0 7h3"/><path d="M9.5 4L12 6.5L9.5 9"/></svg> Redo</span></button>
            <div class="pp-more-sep"></div>
            <button type="button" class="pp-more-item" data-more="save"><span><svg class="pp-ico pp-ico-sm" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12.5 14h-9A1.5 1.5 0 0 1 2 12.5v-9A1.5 1.5 0 0 1 3.5 2h7.4L14 5.1v7.4a1.5 1.5 0 0 1-1.5 1.5z"/><path d="M11 14V9.5H5V14M5 2v3h5"/></svg> Save .figcraft</span></button>
            <button type="button" class="pp-more-item" data-more="export"><span><svg class="pp-ico pp-ico-sm" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2.5v8M5 7.5l3 3 3-3M2.5 13h11"/></svg> Export wireframe</span></button>
            <button type="button" class="pp-more-item pp-more-reg" data-more="register"><span><svg class="pp-ico pp-ico-sm" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 10.5v2A1.5 1.5 0 0 0 4 14h8a1.5 1.5 0 0 0 1.5-1.5v-2"/><path d="M8 2.5v7.5M5.5 7.5L8 10l2.5-2.5"/></svg> Multi-Asset Register</span><span class="pp-more-pill" id="ppMoreRegPill">FROM→TO</span></button>
          </div>
        </div>
        <button type="button" class="pp-btn pp-icon-btn pp-exit-btn" id="ppBtnExit" onclick="window.closeProtoPlayer()" title="Exit Play Mode (Esc)" aria-label="Exit"><svg class="pp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" style="stroke-width:1.7"><path d="M4 4l8 8M12 4l-8 8"/></svg></button>
      </div>
    </div>
    <div class="pp-body">
      <div class="pp-stage" id="ppStage" onclick="window.onProtoStageBgClick(event)">
        <div class="pp-device-shell" id="ppDeviceShell">
          <div class="pp-screen-scroll" id="ppScreenScroll">
            <div class="pp-canvas-wrap" id="ppCanvasWrap" onmousemove="window.onProtoCanvasHover(event, false)" onmouseleave="window.onProtoEditLeave()">
              <img class="pp-frame-img" id="ppFrameImg" alt="Prototype Screen" draggable="false"/>
              <div id="ppHotspotsLayer"></div>
              <div id="ppRegBoxesLayer"></div>
              <div class="pp-edit-hover-box" id="ppEditHoverBox"><span class="pp-hover-tag"></span></div>
              <div class="pp-edit-sel-box" id="ppEditSelBox"></div>
              <div class="pp-edit-hit" id="ppEditHit" style="display:none;" onmousemove="window.onProtoEditHover(event)" onmouseleave="window.onProtoEditLeave()" onclick="window.onProtoEditHit(event)" oncontextmenu="if(protoState.mode==='edit')event.preventDefault()"></div>
            </div>
          </div>
          <div class="pp-modal-scrim" id="ppModalScrim" onclick="if(event.target===this)window.protoCloseOverlay()">
            <div class="pp-modal-card" id="ppModalCard">
              <div class="pp-canvas-wrap" id="ppModalWrap" onmousemove="window.onProtoCanvasHover(event, true)" onmouseleave="window.onProtoEditLeave()">
                <img class="pp-frame-img" id="ppModalImg" alt="Modal Overlay" draggable="false"/>
                <div id="ppModalHotspots"></div>
                <div class="pp-edit-hover-box" id="ppModalHoverBox"><span class="pp-hover-tag"></span></div>
              </div>
            </div>
          </div>
          <div class="pp-bezel-toast" id="ppBezelToast"></div>
        </div>
      </div>
      <aside class="pp-inspector" id="ppInspector">
        <div class="pp-ins-hdr">
          <span>✎ LIVE SCREEN EDITOR</span>
          <button type="button" id="ppBtnRevertAll" onclick="window.protoRevertAll()" title="Undo every change made since you opened Edit Live (yours and the AI's)" style="margin-left:auto;margin-right:8px;height:26px;padding:0 10px;border-radius:7px;border:1px solid rgba(248,113,113,.4);background:rgba(127,29,29,.25);color:#fca5a5;font:600 11px Inter,sans-serif;cursor:pointer;white-space:nowrap">⟲ Revert all</button>
          <span id="ppInsNodeBadge" style="font-family:monospace;font-size:10.5px;color:#94a3b8;">Hover / click any asset</span>
        </div>
        <div class="pp-ins-body" id="ppInsBody">
          <div style="color:#94a3b8;line-height:1.5;">
            Move your cursor over <b>any</b> element on the screen and click to edit its <b>text</b>, <b>colors</b>, <b>corner radius</b>, or <b>click destination</b> live!
          </div>
          <div class="pp-gem-split-box">
            <div class="pp-lbl" style="color:#c4b5fd;">✦ Edit Screen w/ Gemini</div>
            <div class="pp-row2">
              <button type="button" class="pp-gem-wire-btn" onclick="window.protoAskGemini('wireframe')" title="Edit .figcraft wireframe layers &amp; links only (0 code changes)">✦ Wireframe Only</button>
              <button type="button" class="pp-gem-app-btn" onclick="window.protoAskGemini('app')" title="Implement changes in real app sourceFiles + sync .figcraft">⚡ Apply to App</button>
            </div>
          </div>
        </div>
      </aside>
    </div>
  `;
  document.body.appendChild(ov);

  var protoState = {
    open: false,
    mode: 'play',
    showHotspots: false,
    manifestFrames: [],
    bundleById: {},
    bundleRev: '',
    startFrameId: 0,
    activeFrameId: 0,
    history: [],
    overlayFrameId: 0,
    frameData: null,
    overlayData: null,
    selectedLayer: null,
    placeMode: 'auto',
    blockBusy: false,
    preloadedImgs: {}
  };

  var bezelToastTimer = null;
  function showBezelFeedback(msg) {
    var el = document.getElementById('ppBezelToast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(bezelToastTimer);
    bezelToastTimer = setTimeout(function() { el.classList.remove('show'); }, 1400);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function cleanActionLabel(raw) {
    return String(raw || 'Control')
      .replace(/^(tv-desktop-only|tv-mobile-only|tv-col-\d+|Btn|Pill|Tab|Chip|Card|Action|TvActionButton|CategorySidebarRow|LibSection|DetailOptionCycleCard)\s*·\s*/gi, '')
      .trim();
  }

  function findStartingFrameId(frames) {
    if (!frames || !frames.length) return 0;
    try {
      if (typeof currentAncestorChain !== 'undefined' && Array.isArray(currentAncestorChain) && currentAncestorChain.length) {
        var topId = currentAncestorChain[0].id;
        if (frames.some(function(f){ return f.id === topId; })) return topId;
      }
      if (typeof currentSelectedNode !== 'undefined' && currentSelectedNode && currentSelectedNode.id) {
        var sid = currentSelectedNode.id;
        if (frames.some(function(f){ return f.id === sid; })) return sid;
      }
      var curPgLabel = (document.getElementById('activePageLabel') || {}).textContent || '';
      var onCurPage = frames.find(function(f){ return !f.isModal && f.pageName === curPgLabel; });
      if (onCurPage) return onCurPage.id;
    } catch (_) {}
    var firstScreen = frames.find(function(f){ return !f.isModal; });
    return (firstScreen || frames[0]).id;
  }

  function sizeDeviceShell() {
    var shell = document.getElementById('ppDeviceShell');
    var stage = document.getElementById('ppStage');
    if (!shell || !stage || !protoState.frameData) return;
    var f = protoState.frameData.frame;
    var fw = f.width || 390;
    var fh = f.height || 844;
    var availW = Math.max(260, stage.clientWidth - 36);
    var availH = Math.max(280, stage.clientHeight - 36);

    var isTv = (fw / Math.max(1, fh)) >= 1.45;
    shell.classList.toggle('tv-shell', isTv);
    shell.style.background = f.hasRenderBleed ? '#07090e' : (f.fillHex || '#07090e');

    var scaleFitBoth = Math.min(availW / fw, availH / fh, 1.35);
    var scaleFitWidth = Math.min(availW / fw, 1.15);
    var isTallScroll = !isTv && (fh / fw > 2.25);
    var sc = isTallScroll ? Math.min(scaleFitWidth, availH / Math.min(fh, fw * 2.16)) : scaleFitBoth;
    shell.style.width = Math.round(fw * sc) + 'px';
    shell.style.height = Math.round(Math.min(fh, isTallScroll ? fw * 2.16 : fh) * sc) + 'px';
  }

  // Custom screen picker (the native <select> stays hidden and keeps working for the rest of the player)
  function protoScreenOpts() {
    var sel = document.getElementById('ppScreenSelect'); if (!sel) return [];
    // Only the active resolution's screens: the page (device layout) of the screen being shown
    var cur = sel.options[sel.selectedIndex], curPage = cur ? cur.getAttribute('data-page') : '';
    return Array.prototype.map.call(sel.options, function(o, i) {
      var modal = /^⧉/.test(o.text);
      return { id: o.value, page: o.getAttribute('data-page') || '', name: o.text.replace(/^(⧉|📱)\s*/, ''), modal: modal, on: i === sel.selectedIndex };
    }).filter(function(o) { return !curPage || o.page === curPage; });
  }
  function syncProtoScreenLabel() {
    var lb = document.getElementById('ppScreenLabel'); if (!lb) return;
    var cur = protoScreenOpts().filter(function(o) { return o.on; })[0];
    var t = cur ? cur.name : 'Screens';
    if (lb.textContent !== t) lb.textContent = t;
  }
  setInterval(function() { if (document.getElementById('protoPlayOverlay') && document.getElementById('protoPlayOverlay').classList.contains('open')) syncProtoScreenLabel(); }, 450);
  window.toggleProtoScreenMenu = function(ev) {
    if (ev) { ev.preventDefault(); ev.stopPropagation(); }
    var m = document.getElementById('ppScreenMenu'); if (!m) return;
    if (m.classList.contains('open')) { m.classList.remove('open'); return; }
    var mm = document.getElementById('ppMoreMenu'); if (mm) mm.classList.remove('open');
    var gm = document.getElementById('ppTopGemMenu'); if (gm) gm.classList.remove('open');
    m.innerHTML = protoScreenOpts().map(function(o) {
      return '<button type="button" class="pp-screen-opt' + (o.on ? ' on' : '') + '" data-fid="' + esc(o.id) + '"><span class="n">' + esc(o.name) + '</span><span class="t">' + (o.on ? 'Active' : (o.modal ? 'Modal' : 'Screen')) + '</span></button>';
    }).join('');
    m.classList.add('open');
    var act = m.querySelector('.on'); if (act && act.scrollIntoView) act.scrollIntoView({ block: 'nearest' });
  };
  document.addEventListener('click', function(ev) {
    var m = document.getElementById('ppScreenMenu'); if (!m || !m.classList.contains('open')) return;
    var opt = ev.target && ev.target.closest && ev.target.closest('#ppScreenMenu .pp-screen-opt');
    if (opt) {
      var sel = document.getElementById('ppScreenSelect'); var fid = opt.getAttribute('data-fid');
      if (sel) sel.value = fid;
      m.classList.remove('open'); window.protoJumpToFrame(Number(fid)); setTimeout(syncProtoScreenLabel, 60);
    } else if (!(ev.target.closest && ev.target.closest('#ppScreenWrap'))) m.classList.remove('open');
  });
  // Narrow player (Galaxy Fold cover screen): compact two-row header
  function applyProtoHeaderFold() {
    var ovl = document.getElementById('protoPlayOverlay'); if (!ovl) return;
    var w = ovl.clientWidth || window.innerWidth;
    ovl.classList.toggle('pp-folded', w < 640);
    if (w >= 640) { var mm = document.getElementById('ppMoreMenu'); if (mm) mm.classList.remove('open'); }
  }
  window.toggleProtoMore = function(ev) {
    if (ev) { ev.preventDefault(); ev.stopPropagation(); }
    var m = document.getElementById('ppMoreMenu'); if (!m) return;
    var gm = document.getElementById('ppTopGemMenu'); if (gm) gm.classList.remove('open');
    m.classList.toggle('open');
    var pill = document.getElementById('ppMoreHotPill');
    if (pill) { pill.textContent = protoState.showHotspots ? 'ON' : 'OFF'; pill.classList.toggle('on', Boolean(protoState.showHotspots)); }
    var rp = document.getElementById('ppMoreRegPill'), tb = document.getElementById('ppTopRegBadge');
    if (rp && tb && tb.textContent.trim()) rp.textContent = tb.textContent.trim();
  };
  document.addEventListener('click', function(ev) {
    var item = ev.target && ev.target.closest && ev.target.closest('#ppMoreMenu .pp-more-item');
    var m = document.getElementById('ppMoreMenu');
    if (!m) return;
    if (!item) { if (!(ev.target.closest && ev.target.closest('#ppMoreWrap'))) m.classList.remove('open'); return; }
    var act = item.getAttribute('data-more'); m.classList.remove('open');
    if (act === 'hotspots') window.toggleProtoHotspots();
    else if (act === 'redo') window.protoUndoRedo('redo');
    else if (act === 'save') window.protoUndoRedo('save');
    else if (act === 'export') { var ex = document.getElementById('ppBtnExportFig'); if (ex && ex.href && ex.href.slice(-1) !== '#') { var a = document.createElement('a'); a.href = ex.href; a.download = ''; document.body.appendChild(a); a.click(); a.remove(); } }
    else if (act === 'register') { if (window.toggleAssetRegisterPanel) window.toggleAssetRegisterPanel(ev); }
  });

  window.addEventListener('resize', function() {
    applyProtoHeaderFold();
    if (protoState.open) sizeDeviceShell();
  });

  // Hovering a screen in the Screens menu shows a large preview of it, centred on top of everything
  (function () {
    var tmr = null;
    function pv() {
      var el = document.getElementById('ppScreenPreview');
      if (!el) {
        el = document.createElement('div'); el.id = 'ppScreenPreview';
        el.style.cssText = 'position:fixed;left:50%;top:50%;transform:translate(-50%,-50%) scale(.97);z-index:2147483000;pointer-events:none;opacity:0;transition:opacity .12s,transform .12s;background:#0b0d13;border:1px solid rgba(255,255,255,.14);border-radius:14px;padding:10px;box-shadow:0 30px 80px rgba(0,0,0,.7);max-width:70vw;max-height:76vh;display:flex;flex-direction:column;gap:8px;align-items:center';
        el.innerHTML = '<div class="t" style="font:600 12.5px Inter,sans-serif;color:#e2e8f0;align-self:flex-start"></div><img style="display:block;max-width:calc(70vw - 20px);max-height:calc(76vh - 50px);border-radius:8px;background:#05070b;object-fit:contain">';
      }
      var host = document.fullscreenElement || document.getElementById('protoPlayOverlay') || document.body;
      if (el.parentNode !== host) host.appendChild(el);
      return el;
    }
    function hide() { clearTimeout(tmr); var el = document.getElementById('ppScreenPreview'); if (el) { el.style.opacity = '0'; el.style.transform = 'translate(-50%,-50%) scale(.97)'; } }
    document.addEventListener('pointerover', function (ev) {
      var opt = ev.target && ev.target.closest && ev.target.closest('#ppScreenMenu .pp-screen-opt');
      if (!opt) { if (!(ev.target.closest && ev.target.closest('#ppScreenMenu'))) hide(); return; }
      var fid = Number(opt.getAttribute('data-fid')); if (!fid) return;
      clearTimeout(tmr);
      tmr = setTimeout(function () {
        var el = pv(), img = el.querySelector('img');
        el.querySelector('.t').textContent = (opt.querySelector('.n') || opt).textContent;
        var url = framePngUrl(fid);
        if (img.getAttribute('src') !== url) { img.style.opacity = '.35'; img.onload = function () { img.style.opacity = '1'; }; img.src = url; }
        el.style.opacity = '1'; el.style.transform = 'translate(-50%,-50%) scale(1)';
      }, 120);
    });
    document.addEventListener('mouseout', function (ev) {
      if (ev.target && ev.target.closest && ev.target.closest('#ppScreenMenu') && !(ev.relatedTarget && ev.relatedTarget.closest && ev.relatedTarget.closest('#ppScreenMenu'))) hide();
    });
    document.addEventListener('click', hide, true);
  })();

  function framePngUrl(frameId, rev) {
    return PROXY_BASE + '/api/proto/render.png?appId=' + encodeURIComponent(CUR_APP) + '&studioPort=' + CUR_PORT + '&id=' + frameId + '&rev=' + encodeURIComponent((rev || protoState.bundleRev) + (protoState.stateBust ? ':s' + protoState.stateBust : ''));
  }

  function preloadLinkedDestinations(fd) {
    if (!fd || !fd.hotspots) return;
    var seen = {};
    for (var i = 0; i < fd.hotspots.length; i++) {
      var did = fd.hotspots[i].destId;
      if (!did || did === fd.frame.id || seen[did]) continue;
      seen[did] = true;
      var targetFd = protoState.bundleById[String(did)];
      if (!targetFd) continue;
      var u = framePngUrl(did, targetFd.rev);
      if (!protoState.preloadedImgs[u]) {
        var im = new Image();
        im.src = u;
        protoState.preloadedImgs[u] = im;
      }
    }
  }

  function renderHotspotsInto(containerId, hotspots, isOverlay) {
    var box = document.getElementById(containerId);
    var fd = isOverlay ? protoState.overlayData : protoState.frameData;
    if (!box || !fd) return;
    var fw = fd.frame.width || 390;
    var fh = fd.frame.height || 844;
    box.innerHTML = (hotspots || []).map(function(h, idx) {
      var l = (h.rx / fw * 100).toFixed(3) + '%';
      var t = (h.ry / fh * 100).toFixed(3) + '%';
      var w = (h.rw / fw * 100).toFixed(3) + '%';
      var ht = (h.rh / fh * 100).toFixed(3) + '%';
      return '<div class="pp-hotspot" data-hs-idx="' + idx + '" style="left:' + l + ';top:' + t + ';width:' + w + ';height:' + ht + ';" title="' + esc(cleanActionLabel(h.label || h.name)) + '" onclick="event.stopPropagation(); window.triggerProtoHotspot(' + (isOverlay ? 'true' : 'false') + ', ' + idx + ', this)"></div>';
    }).join('');
  }

  // Zero-API-call instant local screen switch from cached bundle!
  function loadFrameIntoPlayer(frameId, pushHistory) {
    if (!frameId) return;
    var data = protoState.bundleById[String(frameId)];
    if (!data) return;

    if (pushHistory && protoState.activeFrameId && protoState.activeFrameId !== frameId) {
      protoState.history.push(protoState.activeFrameId);
    }
    protoState.activeFrameId = frameId;
    protoState.overlayFrameId = 0;
    protoState.overlayData = null;
    protoState.selectedLayer = null;
    document.getElementById('ppModalScrim').classList.remove('open');
    document.getElementById('ppEditSelBox').style.display = 'none';
    document.getElementById('ppEditHoverBox').style.display = 'none';

    var sel = document.getElementById('ppScreenSelect');
    if (sel) sel.value = String(frameId);
    syncProtoNavButtons();

    protoState.frameData = data;
    sizeDeviceShell();

    var img = document.getElementById('ppFrameImg');
    var pngUrl = framePngUrl(frameId, data.rev);
    if (img.src !== pngUrl) {
      var cachedPre = protoState.preloadedImgs[pngUrl];
      if (cachedPre && cachedPre.complete && cachedPre.naturalWidth > 0) {
        img.src = pngUrl;
        img.style.opacity = '1';
        document.getElementById('ppScreenScroll').scrollTop = 0;
      } else {
        img.style.opacity = '0.68';
        var pre = new Image();
        pre.onload = function() {
          protoState.preloadedImgs[pngUrl] = pre;
          img.src = pngUrl;
          img.style.opacity = '1';
          document.getElementById('ppScreenScroll').scrollTop = 0;
        };
        pre.src = pngUrl;
      }
    }

    renderHotspotsInto('ppHotspotsLayer', data.hotspots, false);
    renderProtoRegisterBoxes();
    if (protoState.mode === 'edit') renderEditInspector(null);
    setTimeout(function() { preloadLinkedDestinations(data); }, 60);
  }

  function openOverlayFrame(destId, anchor) {
    if (!destId) return;
    var data = protoState.bundleById[String(destId)];
    if (!data) { showBezelFeedback('That overlay is not in the prototype yet'); return; }
    protoState.overlayFrameId = destId;
    protoState.overlayData = data;

    var mCard = document.getElementById('ppModalCard');
    var shell = document.getElementById('ppDeviceShell');
    var baseLogicalW = protoState.frameData ? (protoState.frameData.frame.logicalWidth || protoState.frameData.frame.width || 390) : 390;
    var scaleRatio = (shell.clientWidth || 390) / Math.max(1, baseLogicalW);
    mCard.classList.toggle('has-bleed', Boolean(data.frame && data.frame.hasRenderBleed));
    mCard.style.width = Math.min(shell.clientWidth - (data.frame && data.frame.hasRenderBleed ? 4 : 24), Math.round(data.frame.width * scaleRatio)) + 'px';

    // Small overlays (menus, dropdowns) hang under the control that opened them instead of a centred modal
    var scrimEl = document.getElementById('ppModalScrim');
    scrimEl.classList.remove('pp-anchored'); mCard.style.left = ''; mCard.style.top = '';
    var wrapEl = document.getElementById('ppCanvasWrap');
    if (anchor && wrapEl && protoState.frameData && data.frame.width < baseLogicalW * 0.5) {
      scrimEl.classList.add('pp-anchored');
      scrimEl.classList.add('open');                       // measure while visible
      var wr = wrapEl.getBoundingClientRect(), sr = scrimEl.getBoundingClientRect();
      var k = wr.width / Math.max(1, protoState.frameData.frame.width || baseLogicalW);
      var cw = Math.round(data.frame.width * k);
      var right = wr.left - sr.left + (anchor.rx + anchor.rw) * k, bottom = wr.top - sr.top + (anchor.ry + anchor.rh) * k;
      mCard.style.width = cw + 'px';
      mCard.style.left = Math.max(4, Math.min(sr.width - cw - 4, right - cw)) + 'px';
      mCard.style.top = Math.round(bottom + 6) + 'px';
    }
    var mImg = document.getElementById('ppModalImg');
    mImg.src = framePngUrl(destId, data.rev);
    renderHotspotsInto('ppModalHotspots', data.hotspots, true);
    scrimEl.classList.add('open');
    syncProtoNavButtons();
  }

  window.protoCloseOverlay = function() {
    protoState.overlayFrameId = 0;
    protoState.overlayData = null;
    document.getElementById('ppModalScrim').classList.remove('open', 'pp-anchored');
    syncProtoNavButtons();
  };

  window.triggerProtoHotspot = function(fromOverlay, idx, el) {
    if (protoState.mode === 'edit') return;
    var srcData = fromOverlay ? protoState.overlayData : protoState.frameData;
    if (!srcData || !srcData.hotspots || !srcData.hotspots[idx]) return;
    var h = srcData.hotspots[idx];
    var currentContainerId = fromOverlay ? protoState.overlayFrameId : protoState.activeFrameId;

    if (h.actionType === 'setVariable' && h.varActions && h.varActions.length) {
      if (el && el.classList) { el.classList.add('pulsing'); setTimeout(function() { el.classList.remove('pulsing'); }, 280); }
      fetch('/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' },     // this app's own Studio
        body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: 'setvars', actions: h.varActions }) })
        .then(function(r) { return r.json(); })
        .then(function() { protoState.stateBust = Date.now(); loadFrameIntoPlayer(currentContainerId, false); })   // new state: don't reuse the cached image
        .catch(function() { showBezelFeedback('Could not update the screen'); });
      return;
    }
    if (h.actionType === 'closeOverlay') {
      window.protoCloseOverlay();
      return;
    }
    if (h.actionType === 'back') {
      window.protoStepBack();
      return;
    }
    if ((h.actionType === 'openOverlay' || h.actionType === 'swapOverlay') && h.destId) {
      var targetMeta = protoState.manifestFrames.find(function(f){ return f.id === h.destId; });
      if (targetMeta && !targetMeta.isModal) loadFrameIntoPlayer(h.destId, true);
      else openOverlayFrame(h.destId, fromOverlay ? null : h);
      return;
    }
    if (h.destId) {
      // In-place control on the current screen (e.g. Refresh, Filter, Pause, Seek, Fav) -> 0 API calls, instant tactile feedback!
      if (h.destId === currentContainerId) {
        if (el && el.classList) {
          el.classList.add('pulsing');
          setTimeout(function() { el.classList.remove('pulsing'); }, 280);
        }
        showBezelFeedback('✓ ' + cleanActionLabel(h.label || h.name));
        return;
      }
      loadFrameIntoPlayer(h.destId, true);
    }
  };

  window.onProtoStageBgClick = function(ev) {
    if (protoState.mode === 'edit') {
      var wrapEd = document.getElementById('ppCanvasWrap');
      if (wrapEd && !wrapEd.contains(ev.target) && protoState.selectedLayer) {
        selectEditLayer(null);
      }
      return;
    }
    if (protoState.mode !== 'play') return;
    var wrap = document.getElementById('ppCanvasWrap');
    if (!wrap || !wrap.contains(ev.target)) return;
    wrap.classList.add('pp-flash-hotspots');
    setTimeout(function() { wrap.classList.remove('pp-flash-hotspots'); }, 650);
  };

  function syncProtoNavButtons() {
    var bBack = document.getElementById('ppBtnBack');
    if (bBack) bBack.disabled = (protoState.history.length === 0 && !protoState.overlayFrameId);
  }

  window.protoStepBack = function() {
    if (protoState.overlayFrameId) {
      window.protoCloseOverlay();
      return;
    }
    if (!protoState.history.length) {
      showBezelFeedback('At initial screen');
      return;
    }
    var prevId = protoState.history.pop();
    loadFrameIntoPlayer(prevId, false);
  };

  window.protoRestartFlow = function() {
    protoState.history = [];
    window.protoCloseOverlay();
    loadFrameIntoPlayer(protoState.startFrameId || protoState.activeFrameId, false);
  };

  window.protoJumpToFrame = function(fid) {
    if (!fid) return;
    var fMeta = protoState.manifestFrames.find(function(f){ return f.id === fid; });
    if (fMeta && fMeta.isModal && protoState.activeFrameId && protoState.mode === 'play') {
      openOverlayFrame(fid);
      document.getElementById('ppScreenSelect').value = String(protoState.activeFrameId);
      return;
    }
    loadFrameIntoPlayer(fid, true);
  };

  window.toggleProtoHotspots = function() {
    protoState.showHotspots = !protoState.showHotspots;
    document.getElementById('ppDeviceShell').classList.toggle('pp-show-hotspots', protoState.showHotspots);
    document.getElementById('ppBtnHotspots').classList.toggle('active', protoState.showHotspots);
    var hp = document.getElementById('ppMoreHotPill'); if (hp) { hp.textContent = protoState.showHotspots ? 'ON' : 'OFF'; hp.classList.toggle('on', Boolean(protoState.showHotspots)); }
  };

  window.setProtoMode = function(mode) {
    protoState.mode = (mode === 'edit') ? 'edit' : 'play';
    var ovEl = document.getElementById('protoPlayOverlay');
    ovEl.classList.toggle('edit-mode', protoState.mode === 'edit');
    document.getElementById('ppModePlayBtn').className = 'pp-seg-btn' + (protoState.mode === 'play' ? ' on-play' : '');
    document.getElementById('ppModeEditBtn').className = 'pp-seg-btn' + (protoState.mode === 'edit' ? ' on-edit' : '');
    document.getElementById('ppEditHit').style.display = (protoState.mode === 'edit') ? 'block' : 'none';
    document.getElementById('ppEditHoverBox').style.display = 'none';
    if (protoState.mode !== 'edit') {
      document.getElementById('ppEditSelBox').style.display = 'none';
    } else {
      window.protoCloseOverlay();
      renderEditInspector(protoState.selectedLayer);
      if (protoState.revertBase == null) {                // remember where "Revert all" goes back to
        fetch('/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: 'history_len' }) })
          .then(function (r) { return r.json(); }).then(function (j) { if (j && j.ok && protoState.revertBase == null) protoState.revertBase = j.undo; }).catch(function () {});
      }
    }
    setTimeout(sizeDeviceShell, 30);
  };

  function isInteractiveProtoCandidate(l, fw, fh) {
    if (!l) return false;
    if (l.rw >= fw * 0.94 && l.rh >= fh * 0.94) return false;
    if (l.actionType && l.actionType !== 'none') return true;
    return /^(Btn|Chip|Card|Tab|Input|Action|Back Button|Toggle|Option|Pill|Row|CategorySidebarRow|TvActionButton)\b/i.test(l.name || '');
  }

  function hitTestEditLayer(ev, isOverlay) {
    var fd = isOverlay ? protoState.overlayData : protoState.frameData;
    if (!fd) return null;
    var wrap = document.getElementById(isOverlay ? 'ppModalWrap' : 'ppCanvasWrap');
    if (!wrap) return null;
    var rect = wrap.getBoundingClientRect();
    var fw = fd.frame.width || 390;
    var fh = fd.frame.height || 844;
    var geomW = fd.frame.logicalWidth || fw;
    var geomH = fd.frame.logicalHeight || fh;
    var rx = ((ev.clientX - rect.left) / Math.max(1, rect.width)) * fw;
    var ry = ((ev.clientY - rect.top) / Math.max(1, rect.height)) * fh;
    var hits = [];
    var layers = fd.layers || [];
    for (var i = 0; i < layers.length; i++) {
      var l = layers[i];
      if (rx >= l.rx && rx <= (l.rx + l.rw) && ry >= l.ry && ry <= (l.ry + l.rh)) {
        hits.push(l);
      }
    }
    if (!hits.length) return null;
    var nonBackdrop = hits.filter(function(x) { return !(x.rw >= geomW * 0.95 && x.rh >= geomH * 0.95); });
    // Edit mode: an empty spot (only full-screen backgrounds under the pointer) selects nothing.
    // Full-screen layers can still be picked from the layer dropdown.
    if (!nonBackdrop.length && protoState.mode === 'edit') return null;
    var pool = nonBackdrop.length ? nonBackdrop : hits;
    // In Interact ('play') mode, prefer interactive controls/cards over inner raw text glyph boxes so whole buttons/cards light up cleanly!
    if (protoState.mode === 'play') {
      var interactiveHits = pool.filter(function(x) { return isInteractiveProtoCandidate(x, geomW, geomH); });
      if (interactiveHits.length) {
        interactiveHits.sort(function(a, b) {
          if (b.depth !== a.depth) return b.depth - a.depth;
          return (a.rw * a.rh) - (b.rw * b.rh);
        });
        return interactiveHits[0];
      }
      var containerHits = pool.filter(function(x) { return x.type !== 'TEXT' || pool.length === 1; });
      if (containerHits.length) pool = containerHits;
    }
    var best = null;
    for (var k = 0; k < pool.length; k++) {
      var cand = pool[k];
      if (!best || cand.depth > best.depth || (cand.depth === best.depth && (cand.rw * cand.rh) < (best.rw * best.rh))) {
        best = cand;
      }
    }
    return best;
  }

  function showProtoHoverBoxForLayer(hit, isOverlay) {
    var mainHov = document.getElementById('ppEditHoverBox');
    var modHov = document.getElementById('ppModalHoverBox');
    var hov = isOverlay ? modHov : mainHov;
    var other = isOverlay ? mainHov : modHov;
    if (other) other.style.display = 'none';
    var fd = isOverlay ? protoState.overlayData : protoState.frameData;
    if (!hov || !fd || !hit) {
      if (hov) hov.style.display = 'none';
      return;
    }
    var fw = fd.frame.width || 390;
    var fh = fd.frame.height || 844;
    hov.style.left = (hit.rx / fw * 100).toFixed(3) + '%';
    hov.style.top = (hit.ry / fh * 100).toFixed(3) + '%';
    hov.style.width = (hit.rw / fw * 100).toFixed(3) + '%';
    hov.style.height = (hit.rh / fh * 100).toFixed(3) + '%';
    hov.classList.toggle('tag-inside', (hit.ry / fh) < 0.045);
    var tag = hov.querySelector('.pp-hover-tag');
    if (tag) {
      var shortT = String(hit.type || 'COMP').slice(0, 5);
      var linkIcon = (hit.actionType && hit.actionType !== 'none') ? ' 🔗' : '';
      tag.textContent = '✦ ' + shortT + ' · ' + cleanActionLabel(hit.name) + linkIcon;
    }
    hov.style.display = 'block';
  }

  window.onProtoCanvasHover = function(ev, isOverlay) {
    if (protoState.mode !== 'edit') {            // Interact: no asset highlighting at all, it only gets in the way of clicking
      ['ppEditHoverBox', 'ppModalHoverBox'].forEach(function(id) { var b = document.getElementById(id); if (b && b.style.display !== 'none') b.style.display = 'none'; });
      return;
    }
    if (!isOverlay && protoState.overlayFrameId) return;
    var hit = hitTestEditLayer(ev, Boolean(isOverlay));
    showProtoHoverBoxForLayer(hit, Boolean(isOverlay));
  };

  window.onProtoEditHover = function(ev) {
    if (protoState.mode !== 'edit' || !protoState.frameData) return;
    var hit = hitTestEditLayer(ev, false);
    showProtoHoverBoxForLayer(hit, false);
  };

  window.onProtoEditLeave = function() {
    var hov = document.getElementById('ppEditHoverBox');
    var mhov = document.getElementById('ppModalHoverBox');
    if (hov) hov.style.display = 'none';
    if (mhov) mhov.style.display = 'none';
  };

  window.previewProtoLayerById = function(nid) {
    if (!protoState.frameData) return;
    var found = (protoState.frameData.layers || []).find(function(l) { return l.id === nid; });
    showProtoHoverBoxForLayer(found || null, false);
  };

  function renderProtoRegisterBoxes() {
    var boxLayer = document.getElementById('ppRegBoxesLayer');
    var topBtn = document.getElementById('ppTopRegBtn');
    var topBadge = document.getElementById('ppTopRegBadge');
    var reg = (typeof window.getFcAssetRegister === 'function') ? window.getFcAssetRegister() : null;
    if (topBtn && topBadge) {
      var fCnt = reg && reg.fromItems ? reg.fromItems.length : 0;
      var hasTo = Boolean(reg && reg.toItem);
      var tot = fCnt + (hasTo ? 1 : 0);
      topBtn.classList.toggle('has-items', tot > 0);
      topBadge.textContent = tot > 0 ? (hasTo ? (fCnt + '→1') : String(fCnt)) : '';
    }
    if (!boxLayer) return;
    if (!protoState.frameData || !reg) {
      boxLayer.innerHTML = '';
      return;
    }
    var fw = protoState.frameData.frame.width || 390;
    var fh = protoState.frameData.frame.height || 844;
    var layers = protoState.frameData.layers || [];
    var byId = {};
    for (var i = 0; i < layers.length; i++) byId[layers[i].id] = layers[i];
    if (protoState.frameData.frame) {
      var rf = protoState.frameData.frame;
      byId[rf.id] = {
        id: rf.id,
        rx: Number(rf.bleedLeft || 0),
        ry: Number(rf.bleedTop || 0),
        rw: Number(rf.logicalWidth || fw),
        rh: Number(rf.logicalHeight || fh)
      };
    }
    var html = '';
    (reg.fromItems || []).forEach(function(it, idx) {
      var l = byId[it.id];
      if (!l) return;
      html += '<div class="pp-reg-box is-from" style="left:' + (l.rx / fw * 100).toFixed(3) + '%;top:' + (l.ry / fh * 100).toFixed(3) + '%;width:' + (l.rw / fw * 100).toFixed(3) + '%;height:' + (l.rh / fh * 100).toFixed(3) + '%;"><span class="pp-reg-tag">FROM ' + (idx + 1) + '</span></div>';
    });
    if (reg.toItem && byId[reg.toItem.id]) {
      var tl = byId[reg.toItem.id];
      html += '<div class="pp-reg-box is-to" style="left:' + (tl.rx / fw * 100).toFixed(3) + '%;top:' + (tl.ry / fh * 100).toFixed(3) + '%;width:' + (tl.rw / fw * 100).toFixed(3) + '%;height:' + (tl.rh / fh * 100).toFixed(3) + '%;"><span class="pp-reg-tag">TO TARGET</span></div>';
    }
    boxLayer.innerHTML = html;
  }
  window.renderProtoRegisterBoxes = renderProtoRegisterBoxes;
  window.refreshProtoBundleNow = async function() {
    if (!protoState.open || !protoState.activeFrameId) return;
    var keepId = protoState.selectedLayer ? protoState.selectedLayer.id : 0;
    await refreshBundleFromServer();
    loadFrameIntoPlayer(protoState.activeFrameId, false);
    if (keepId) window.protoPickLayerById(keepId);
  };

  var ppLongPressTimer = null;
  var ppLongPressConsumed = false;
  var ppTouchStartPt = null;
  (function bindProtoEditLongPress() {
    var hitEl = document.getElementById('ppEditHit');
    if (!hitEl) return;
    hitEl.addEventListener('touchstart', function(ev) {
      if (protoState.mode !== 'edit' || !protoState.frameData || ev.touches.length !== 1) return;
      var t = ev.touches[0];
      ppTouchStartPt = { clientX: t.clientX, clientY: t.clientY };
      ppLongPressConsumed = false;
      clearTimeout(ppLongPressTimer);
      ppLongPressTimer = setTimeout(function() {
        var hit = hitTestEditLayer(ppTouchStartPt);
        if (hit && typeof window.fcRegGrabAsset === 'function') {
          ppLongPressConsumed = true;
          if (navigator.vibrate) { try { navigator.vibrate(24); } catch (_) {} }
          var res = window.fcRegGrabAsset({
            id: hit.id, name: hit.name, type: hit.type,
            width: Math.round(hit.rw || 0), height: Math.round(hit.rh || 0),
            frameId: protoState.activeFrameId
          });
          selectEditLayer(hit);
          renderProtoRegisterBoxes();
          if (res && res.toast) showBezelFeedback(res.toast);
        }
      }, 430);
    }, { passive: true });
    hitEl.addEventListener('touchmove', function(ev) {
      if (!ppTouchStartPt || !ev.touches.length) return;
      var t = ev.touches[0];
      if (Math.hypot(t.clientX - ppTouchStartPt.clientX, t.clientY - ppTouchStartPt.clientY) > 10) {
        clearTimeout(ppLongPressTimer);
      }
    }, { passive: true });
    hitEl.addEventListener('touchend', function() {
      clearTimeout(ppLongPressTimer);
      ppTouchStartPt = null;
    }, { passive: true });
    hitEl.addEventListener('touchcancel', function() {
      clearTimeout(ppLongPressTimer);
      ppTouchStartPt = null;
    }, { passive: true });
  })();

  var ppDragState = null;
  var ppDragJustEnded = false;

  // ---- smart guides while dragging in Edit Live ----
  // Lines show when the dragged asset's centre or edges line up with a sibling (same parent), and when it is
  // centred on the screen. The asset snaps to the line. Hold Alt to move freely without snapping.
  function ppGuideLayer() {
    var wrap = document.getElementById('ppCanvasWrap'); if (!wrap) return null;
    var g = document.getElementById('ppGuides');
    if (!g) {
      g = document.createElement('div'); g.id = 'ppGuides';
      g.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:60;';
      wrap.appendChild(g);
    }
    return g;
  }
  function ppClearGuides() { var g = document.getElementById('ppGuides'); if (g) g.innerHTML = ''; }
  function ppSnapAndGuide(st, free) {
    var g = ppGuideLayer(); if (!g) return;
    g.innerHTML = '';
    if (free) return;
    var fw = st.fw, fh = st.fh, T = 6 * fw / st.rectW;          // ~6 screen pixels
    var x = st.origRx + st.dxFrame, y = st.origRy + st.dyFrame, w = st.rw, h = st.rh;
    function best(cands) {
      var b = null;
      cands.forEach(function(c) { var d = c.target - c.value; if (Math.abs(d) <= T && (!b || Math.abs(d) < Math.abs(b.d))) b = { d: d, c: c }; });
      return b;
    }
    var xs = [{ value: x + w / 2, target: fw / 2, kind: 'page' }], ys = [{ value: y + h / 2, target: fh / 2, kind: 'page' }];
    st.sibs.forEach(function(s) {
      xs.push({ value: x + w / 2, target: s.rx + s.rw / 2, kind: 'center', s: s });
      xs.push({ value: x, target: s.rx, kind: 'edge', s: s });
      xs.push({ value: x + w, target: s.rx + s.rw, kind: 'edge', s: s });
      ys.push({ value: y + h / 2, target: s.ry + s.rh / 2, kind: 'center', s: s });
      ys.push({ value: y, target: s.ry, kind: 'edge', s: s });
      ys.push({ value: y + h, target: s.ry + s.rh, kind: 'edge', s: s });
    });
    var bx = best(xs), by = best(ys);
    if (bx) { st.dxFrame += Math.round(bx.d); x = st.origRx + st.dxFrame; }
    if (by) { st.dyFrame += Math.round(by.d); y = st.origRy + st.dyFrame; }
    function line(vertical, pos, from, to, kind) {
      var el = document.createElement('div');
      var col = kind === 'page' ? '#22d3ee' : (kind === 'center' ? '#f43f5e' : '#fb7185');
      if (vertical) el.style.cssText = 'position:absolute;width:0;border-left:1px ' + (kind === 'edge' ? 'dashed ' : 'solid ') + col + ';left:' + (pos / fw * 100) + '%;top:' + (from / fh * 100) + '%;height:' + ((to - from) / fh * 100) + '%;';
      else el.style.cssText = 'position:absolute;height:0;border-top:1px ' + (kind === 'edge' ? 'dashed ' : 'solid ') + col + ';top:' + (pos / fh * 100) + '%;left:' + (from / fw * 100) + '%;width:' + ((to - from) / fw * 100) + '%;';
      g.appendChild(el);
      if (kind === 'page') {
        var tag = document.createElement('span');
        tag.textContent = vertical ? 'Centre of screen' : 'Middle of screen';
        tag.style.cssText = 'position:absolute;font:600 10px Inter,sans-serif;color:#0b0f17;background:#22d3ee;padding:1px 5px;border-radius:4px;' +
          (vertical ? 'left:' + (pos / fw * 100) + '%;top:2px;transform:translateX(-50%);' : 'top:' + (pos / fh * 100) + '%;left:2px;transform:translateY(-50%);');
        g.appendChild(tag);
      }
    }
    if (bx) {
      var c = bx.c;
      if (c.kind === 'page') line(true, c.target, 0, fh, 'page');
      else line(true, c.target, Math.min(y, c.s.ry), Math.max(y + h, c.s.ry + c.s.rh), c.kind);
    }
    if (by) {
      var c2 = by.c;
      if (c2.kind === 'page') line(false, c2.target, 0, fw, 'page');
      else line(false, c2.target, Math.min(x, c2.s.rx), Math.max(x + w, c2.s.rx + c2.s.rw), c2.kind);
    }
  }
  (function bindProtoFreeDrag() {
    var hitEl = document.getElementById('ppEditHit');
    if (!hitEl) return;
    hitEl.addEventListener('mousedown', function(ev) {
      if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || protoState.mode !== 'edit' || !protoState.frameData) return;
      // Figma-style: press on any asset and drag to move it. Pressing an unselected asset selects it first.
      var hit = hitTestEditLayer(ev, false);
      if (!hit) return;
      // What moves: layers inside a component instance can't move on their own, so grab the outermost instance
      // (like Figma). If the selected layer already contains the pointer's layer, drag the selected layer.
      var byId = {};
      (protoState.frameData.layers || []).forEach(function(l) { byId[l.id] = l; });
      function outerInstance(l) { var cur = l, top = null, guard = 0; while (cur && guard++ < 64) { if (cur.type === 'INSTANCE') top = cur; cur = byId[cur.parentId]; } return top; }
      function contains(anc, l) { var cur = l, guard = 0; while (cur && guard++ < 64) { if (cur.id === anc.id) return true; cur = byId[cur.parentId]; } return false; }
      var curSel = protoState.selectedLayer;
      var wr0 = document.getElementById('ppCanvasWrap').getBoundingClientRect();
      var fw0 = protoState.frameData.frame.width || 390, fh0 = protoState.frameData.frame.height || 844;
      var px = (ev.clientX - wr0.left) / Math.max(1, wr0.width) * fw0, py = (ev.clientY - wr0.top) / Math.max(1, wr0.height) * fh0;
      var insideSel = curSel && px >= curSel.rx && px <= curSel.rx + curSel.rw && py >= curSel.ry && py <= curSel.ry + curSel.rh;
      if (curSel && (insideSel || contains(curSel, hit))) hit = outerInstance(curSel) || curSel;   // pressing inside the selection drags the selection
      else hit = outerInstance(hit) || hit;
      if (!protoState.selectedLayer || protoState.selectedLayer.id !== hit.id) {
        selectEditLayer(hit);
        ppDragJustEnded = false;
      }
      var sel = protoState.selectedLayer;
      if (!sel) return;
      if (sel.parentLayout) {                    // auto-layout children keep their order-based move
        if (typeof showBezelFeedback === 'function') showBezelFeedback('Inside auto layout: use ↑/↓ to reorder');
        return;
      }
      ev.preventDefault();
      var wrap = document.getElementById('ppCanvasWrap');
      if (!wrap) return;
      var rect = wrap.getBoundingClientRect();
      ppDragState = {
        layer: sel,
        startClientX: ev.clientX,
        startClientY: ev.clientY,
        rectW: Math.max(1, rect.width),
        rectH: Math.max(1, rect.height),
        fw: protoState.frameData.frame.width || 390,
        fh: protoState.frameData.frame.height || 844,
        origX: Number(sel.x || 0),
        origY: Number(sel.y || 0),
        origRx: Number(sel.rx || 0),
        origRy: Number(sel.ry || 0),
        rw: Number(sel.rw || 0),
        rh: Number(sel.rh || 0),
        sibs: (protoState.frameData.layers || []).filter(function(l) {
          return l.parentId === sel.parentId && l.id !== sel.id && l.rw > 0 && l.rh > 0;
        }),
        moved: false,
        dxFrame: 0,
        dyFrame: 0
      };
    });
    window.addEventListener('mousemove', function(ev) {
      if (!ppDragState) return;
      var dxPx = ev.clientX - ppDragState.startClientX;
      var dyPx = ev.clientY - ppDragState.startClientY;
      if (!ppDragState.moved && Math.hypot(dxPx, dyPx) < 5) return;
      ppDragState.moved = true;
      document.body.classList.add('pp-dragging');
      ppDragState.dxFrame = Math.round((dxPx / ppDragState.rectW) * ppDragState.fw);
      ppDragState.dyFrame = Math.round((dyPx / ppDragState.rectH) * ppDragState.fh);
      ppSnapAndGuide(ppDragState, ev.altKey);
      var box = document.getElementById('ppEditSelBox');
      if (box) {
        var nrx = ppDragState.origRx + ppDragState.dxFrame;
        var nry = ppDragState.origRy + ppDragState.dyFrame;
        box.style.left = (nrx / ppDragState.fw * 100).toFixed(3) + '%';
        box.style.top = (nry / ppDragState.fh * 100).toFixed(3) + '%';
      }
    });
    window.addEventListener('mouseup', async function() {
      if (!ppDragState) return;
      var stDrag = ppDragState;
      ppDragState = null;
      document.body.classList.remove('pp-dragging');
      ppClearGuides();
      if (!stDrag.moved || (stDrag.dxFrame === 0 && stDrag.dyFrame === 0)) return;
      ppDragJustEnded = true;
      setTimeout(function() { ppDragJustEnded = false; }, 80);
      var nx = Math.round(stDrag.origX + stDrag.dxFrame);
      var ny = Math.round(stDrag.origY + stDrag.dyFrame);
      await window.protoNudgeOrMoveLayer(stDrag.layer.id, { x: nx, y: ny }, 'Moved to (' + nx + ', ' + ny + ')');
    });
  })();

  window.onProtoEditHit = function(ev) {
    if (protoState.mode !== 'edit' || !protoState.frameData) return;
    if (ppDragJustEnded) {
      ppDragJustEnded = false;
      return;
    }
    if (ppLongPressConsumed) {
      ppLongPressConsumed = false;
      return;
    }
    var hit = hitTestEditLayer(ev);
    if (hit && (ev.ctrlKey || ev.metaKey) && typeof window.fcRegGrabAsset === 'function') {
      ev.preventDefault();
      ev.stopPropagation();
      var res = window.fcRegGrabAsset({
        id: hit.id, name: hit.name, type: hit.type,
        width: Math.round(hit.rw || 0), height: Math.round(hit.rh || 0),
        frameId: protoState.activeFrameId
      });
      selectEditLayer(hit);
      renderProtoRegisterBoxes();
      if (res && res.toast) showBezelFeedback(res.toast);
      return;
    }
    selectEditLayer(hit);
  };

  function ensureProtoSelResizeHandles(box) {
    if (!box || box.__ppResizeHandlesReady) return;
    box.__ppResizeHandlesReady = true;
    var dirs = [
      { d: 'n', cls: 'is-edge' }, { d: 's', cls: 'is-edge' },
      { d: 'e', cls: 'is-edge' }, { d: 'w', cls: 'is-edge' },
      { d: 'nw', cls: 'is-corner' }, { d: 'ne', cls: 'is-corner' },
      { d: 'sw', cls: 'is-corner' }, { d: 'se', cls: 'is-corner' }
    ];
    var html = '<span class="pp-resize-tag" id="ppResizeReadoutTag"></span>';
    if (!IS_SELF_FC) {
      for (var i = 0; i < dirs.length; i++) {
        html += '<span class="pp-resize-zone ' + dirs[i].cls + '" data-dir="' + dirs[i].d + '" title="Drag or press-and-hold to resize (' + dirs[i].d.toUpperCase() + ')"></span>';
      }
    }
    box.innerHTML = html;
  }

  var ppResizeState = null;
  (function bindProtoResizeHandles() {
    function startProtoResize(ev, dir, handleEl, isTouch) {
      if (IS_SELF_FC || protoState.mode !== 'edit' || !protoState.frameData || !protoState.selectedLayer) return;
      var wrap = document.getElementById('ppCanvasWrap');
      var box = document.getElementById('ppEditSelBox');
      if (!wrap || !box) return;
      if (ev.cancelable) ev.preventDefault();
      ev.stopPropagation();
      clearTimeout(ppLongPressTimer);
      ppDragState = null;
      var pt = isTouch ? ev.touches[0] : ev;
      var rect = wrap.getBoundingClientRect();
      var sel = protoState.selectedLayer;
      var fw = protoState.frameData.frame.width || 390;
      var fh = protoState.frameData.frame.height || 844;
      ppResizeState = {
        dir: dir,
        handleEl: handleEl,
        isTouch: isTouch,
        layer: sel,
        startX: pt.clientX,
        startY: pt.clientY,
        rectW: Math.max(1, rect.width),
        rectH: Math.max(1, rect.height),
        fw: fw,
        fh: fh,
        origRx: Number(sel.rx || 0),
        origRy: Number(sel.ry || 0),
        origW: Math.max(8, Number(sel.rw || sel.width || 40)),
        origH: Math.max(8, Number(sel.rh || sel.height || 24)),
        newRx: Number(sel.rx || 0),
        newRy: Number(sel.ry || 0),
        newW: Math.max(8, Number(sel.rw || sel.width || 40)),
        newH: Math.max(8, Number(sel.rh || sel.height || 24)),
        resizeW: dir.indexOf('e') !== -1 || dir.indexOf('w') !== -1,
        resizeH: dir.indexOf('n') !== -1 || dir.indexOf('s') !== -1,
        moved: false,
        holdReady: !isTouch,
        holdTimer: null
      };
      handleEl.classList.add('active-handle');
      if (isTouch) {
        ppResizeState.holdTimer = setTimeout(function() {
          if (!ppResizeState) return;
          ppResizeState.holdReady = true;
          box.classList.add('pp-live-resizing');
          var tag = document.getElementById('ppResizeReadoutTag');
          if (tag) tag.textContent = '⤡ ' + Math.round(ppResizeState.newW) + ' × ' + Math.round(ppResizeState.newH) + ' px';
          if (navigator.vibrate) { try { navigator.vibrate(18); } catch (_) {} }
        }, 120);
      } else {
        box.classList.add('pp-live-resizing');
        var mtag = document.getElementById('ppResizeReadoutTag');
        if (mtag) mtag.textContent = '⤡ ' + Math.round(ppResizeState.newW) + ' × ' + Math.round(ppResizeState.newH) + ' px';
      }
    }

    function moveProtoResize(clientX, clientY, ev) {
      if (!ppResizeState) return;
      var dxPx = clientX - ppResizeState.startX;
      var dyPx = clientY - ppResizeState.startY;
      if (!ppResizeState.moved && Math.hypot(dxPx, dyPx) < (ppResizeState.isTouch ? 5 : 2)) return;
      if (ppResizeState.isTouch && !ppResizeState.holdReady && Math.hypot(dxPx, dyPx) >= 7) {
        clearTimeout(ppResizeState.holdTimer);
        ppResizeState.holdReady = true;
      }
      if (!ppResizeState.holdReady) return;
      if (ev && ev.cancelable) ev.preventDefault();
      ppResizeState.moved = true;

      var dxF = (dxPx / ppResizeState.rectW) * ppResizeState.fw;
      var dyF = (dyPx / ppResizeState.rectH) * ppResizeState.fh;
      var d = ppResizeState.dir;
      var nx = ppResizeState.origRx;
      var ny = ppResizeState.origRy;
      var nw = ppResizeState.origW;
      var nh = ppResizeState.origH;

      if (d.indexOf('e') !== -1) {
        nw = Math.max(12, ppResizeState.origW + dxF);
      } else if (d.indexOf('w') !== -1) {
        nw = Math.max(12, ppResizeState.origW - dxF);
        nx = ppResizeState.origRx + (ppResizeState.origW - nw);
      }
      if (d.indexOf('s') !== -1) {
        nh = Math.max(12, ppResizeState.origH + dyF);
      } else if (d.indexOf('n') !== -1) {
        nh = Math.max(12, ppResizeState.origH - dyF);
        ny = ppResizeState.origRy + (ppResizeState.origH - nh);
      }

      ppResizeState.newRx = nx;
      ppResizeState.newRy = ny;
      ppResizeState.newW = nw;
      ppResizeState.newH = nh;

      var box = document.getElementById('ppEditSelBox');
      if (box) {
        box.classList.add('pp-live-resizing');
        box.classList.toggle('tag-inside', (ny / ppResizeState.fh) < 0.055);
        box.style.left = (nx / ppResizeState.fw * 100).toFixed(3) + '%';
        box.style.top = (ny / ppResizeState.fh * 100).toFixed(3) + '%';
        box.style.width = (nw / ppResizeState.fw * 100).toFixed(3) + '%';
        box.style.height = (nh / ppResizeState.fh * 100).toFixed(3) + '%';
        var tag = document.getElementById('ppResizeReadoutTag');
        if (tag) tag.textContent = '⤡ ' + Math.round(nw) + ' × ' + Math.round(nh) + ' px';
      }
    }

    async function endProtoResize() {
      if (!ppResizeState) return;
      var st = ppResizeState;
      ppResizeState = null;
      clearTimeout(st.holdTimer);
      if (st.handleEl) st.handleEl.classList.remove('active-handle');
      var box = document.getElementById('ppEditSelBox');
      if (box) box.classList.remove('pp-live-resizing');
      if (!st.moved) return;

      ppDragJustEnded = true;
      setTimeout(function() { ppDragJustEnded = false; }, 100);
      var dx = st.newRx - st.origRx;
      var dy = st.newRy - st.origRy;
      if (Math.abs(st.newW - st.origW) < 0.5 && Math.abs(st.newH - st.origH) < 0.5) {
        selectEditLayer(st.layer);
        return;
      }
      try {
        var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            appId: CUR_APP,
            studioPort: CUR_PORT,
            op: 'resize_node',
            nodeId: st.layer.id,
            newWidth: Number(st.newW.toFixed(1)),
            newHeight: Number(st.newH.toFixed(1)),
            resizeW: st.resizeW,
            resizeH: st.resizeH,
            dx: Number(dx.toFixed(1)),
            dy: Number(dy.toFixed(1)),
            rootFrameId: Number(protoState.activeFrameId || 0),
            isolateRootId: 0
          })
        });
        var data = await res.json();
        if (data && data.ok) {
          await refreshBundleFromServer();
          loadFrameIntoPlayer(protoState.activeFrameId, false);
          window.protoPickLayerById(st.layer.id);
          showBezelFeedback('⤡ Resized to ' + Math.round(st.newW) + ' × ' + Math.round(st.newH));
          if (typeof pollState === 'function') pollState(true);
        } else if (data && data.error) {
          alert(data.error);
          selectEditLayer(st.layer);
        }
      } catch (err) {
        alert('Resize failed: ' + err);
        selectEditLayer(st.layer);
      }
    }

    document.addEventListener('mousedown', function(ev) {
      if (ev.button !== 0) return;
      var hz = ev.target && ev.target.closest ? ev.target.closest('#ppEditSelBox .pp-resize-zone') : null;
      if (!hz) return;
      startProtoResize(ev, hz.getAttribute('data-dir') || 'se', hz, false);
    }, true);
    window.addEventListener('mousemove', function(ev) {
      if (!ppResizeState || ppResizeState.isTouch) return;
      moveProtoResize(ev.clientX, ev.clientY, ev);
    }, true);
    window.addEventListener('mouseup', function() {
      if (!ppResizeState || ppResizeState.isTouch) return;
      endProtoResize();
    }, true);

    document.addEventListener('touchstart', function(ev) {
      if (ev.touches.length !== 1) return;
      var hz = ev.target && ev.target.closest ? ev.target.closest('#ppEditSelBox .pp-resize-zone') : null;
      if (!hz) return;
      startProtoResize(ev, hz.getAttribute('data-dir') || 'se', hz, true);
    }, { capture: true, passive: false });
    window.addEventListener('touchmove', function(ev) {
      if (!ppResizeState || !ppResizeState.isTouch) return;
      if (ev.touches.length !== 1) { endProtoResize(); return; }
      moveProtoResize(ev.touches[0].clientX, ev.touches[0].clientY, ev);
    }, { capture: true, passive: false });
    window.addEventListener('touchend', function() {
      if (!ppResizeState || !ppResizeState.isTouch) return;
      endProtoResize();
    }, { capture: true, passive: false });
    window.addEventListener('touchcancel', function() {
      if (!ppResizeState || !ppResizeState.isTouch) return;
      ppResizeState.moved = false;
      endProtoResize();
    }, { capture: true, passive: true });
  })();

  function selectEditLayer(layer) {
    protoState.selectedLayer = layer || null;
    // Every Edit Live click becomes the AI's target: the Studio selection (which the AI drawer reads) follows it
    try {
      var tgt = layer ? layer.id : (protoState.activeFrameId || 0);
      if (tgt && tgt !== window.__ppAiTarget) {
        window.__ppAiTarget = tgt;
        fetch('/api/select-node?id=' + encodeURIComponent(tgt), { method: 'POST' }).then(function () {
          if (typeof pollState === 'function') pollState(true);
          if (typeof window.updateGeminiContextBar === 'function') try { window.updateGeminiContextBar(); } catch (_) {}
        }).catch(function () {});
      }
    } catch (_) {}
    var box = document.getElementById('ppEditSelBox');
    document.getElementById('ppEditHoverBox').style.display = 'none';
    if (!layer || !protoState.frameData) {
      box.style.display = 'none';
      renderEditInspector(null);
      return;
    }
    ensureProtoSelResizeHandles(box);
    var fw = protoState.frameData.frame.width || 390;
    var fh = protoState.frameData.frame.height || 844;
    box.classList.toggle('tag-inside', (layer.ry / fh) < 0.055);
    box.style.left = (layer.rx / fw * 100).toFixed(3) + '%';
    box.style.top = (layer.ry / fh * 100).toFixed(3) + '%';
    box.style.width = (layer.rw / fw * 100).toFixed(3) + '%';
    box.style.height = (layer.rh / fh * 100).toFixed(3) + '%';
    box.style.display = 'block';
    renderEditInspector(layer);
  }

  function isAtomicControlLayer(layer) {
    if (!layer) return false;
    if (layer.type !== 'FRAME' && layer.type !== 'COMPONENT' && layer.type !== 'SECTION') return true;
    if (/^(Btn|Pill|Chip|Input|Badge|Icon|Tab|Toggle|Back)\b/i.test(layer.name || '')) return true;
    return Number(layer.rh || 0) <= 54 && !/\b(Row|Card|Section|Body|Panel|Content|Header|Footer|List|Bar|Container)\b/i.test(layer.name || '');
  }

  function renderBlockPaletteHtml(layer) {
    var regState = (typeof window.getFcAssetRegister === 'function') ? window.getFcAssetRegister() : null;
    var byId = {};
    var layers = (protoState.frameData && protoState.frameData.layers) || [];
    for (var i = 0; i < layers.length; i++) byId[layers[i].id] = layers[i];
    var hasScreenTo = Boolean(regState && regState.toItem && (byId[regState.toItem.id] || (protoState.frameData && protoState.frameData.frame && regState.toItem.id === protoState.frameData.frame.id)));

    var targetDesc = '';
    var showModeToggle = false;
    var modeLabel = '';
    if (hasScreenTo) {
      targetDesc = '🎯 Into TO: ' + cleanActionLabel(regState.toItem.name || ('#' + regState.toItem.id));
    } else if (layer) {
      var canContain = (layer.type === 'FRAME' || layer.type === 'COMPONENT' || layer.type === 'SECTION');
      var effectiveInside = canContain && protoState.placeMode === 'inside';
      var placeWord = effectiveInside ? '↳ Inside: ' : (protoState.placeMode === 'after' ? '↳ After: ' : '↳ Above: ');
      targetDesc = placeWord + cleanActionLabel(layer.name);
      if (canContain) {
        showModeToggle = true;
        modeLabel = protoState.placeMode === 'auto' ? 'Mode: Above ⇄' : ('Mode: ' + protoState.placeMode.toUpperCase() + ' ⇄');
      }
    } else {
      var fnm = (protoState.frameData && protoState.frameData.frame && (protoState.frameData.frame.code || protoState.frameData.frame.name)) || 'Active Screen';
      targetDesc = '↳ On Screen: ' + fnm;
    }

    var dis = protoState.blockBusy ? ' disabled' : '';
    return '<div class="pp-block-palette">' +
      '<div class="pp-block-hdr">' +
        '<span class="pp-lbl" style="color:#6ee7b7;">＋ Add Component (0ms · No AI)</span>' +
        '<span style="font-size:10px;color:#94a3b8;font-family:monospace;">1-Tap Drop</span>' +
      '</div>' +
      '<div class="pp-place-pill">' +
        '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + esc(targetDesc) + '">' + esc(targetDesc) + '</span>' +
        (showModeToggle ? '<button type="button" class="pp-place-mode-btn" onclick="window.protoCyclePlaceMode()" title="Switch where new blocks land: ABOVE the selected asset (default), AFTER it, or INSIDE it">' + esc(modeLabel) + '</button>' : '') +
      '</div>' +
      '<div class="pp-block-grid">' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'button\')" title="Drop Primary CTA Button (Auto-Layout + Label)">🔘 Button</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'pill\')" title="Drop Rounded Pill / Filter Chip">💊 Pill</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'text\')" title="Drop Editable Text Label">𝐓 Text</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'card\')" title="Drop Auto-Layout Card / Row Container">▭ Card</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'input\')" title="Drop Input / Search Field">⌨ Input</button>' +
        '<button type="button" class="pp-blk-btn"' + dis + ' onclick="window.protoPlacePreset(\'badge\')" title="Drop 36×36 Icon / Status Badge">★ Icon</button>' +
      '</div>' +
      '<div class="pp-row2">' +
        '<button type="button" class="pp-blk-btn is-frame"' + dis + ' onclick="window.protoPlacePreset(\'screen\')" title="Create a brand-new Screen frame on this page &amp; jump to it">📱 + New Screen</button>' +
        '<button type="button" class="pp-blk-btn is-frame"' + dis + ' onclick="window.protoPlacePreset(\'modal\')" title="Create a brand-new Modal Overlay frame on this page &amp; edit it">⧉ + New Modal</button>' +
      '</div>' +
      '<div style="margin-top:6px;">' +
        '<button type="button" class="pp-blk-btn is-ai-asset"' + dis + ' onclick="window.openFcAiAssetModal(\'proto\')" title="Generate App Icons, 16:9 TV Backdrops &amp; Hero Art via Google AI Ultra / Imagen — drops into .figcraft + codebase!">✦ + AI Asset (Imagen / Ultra)</button>' +
      '</div>' +
    '</div>';
  }

  window.protoCyclePlaceMode = function() {
    var order = ['auto', 'after', 'inside'];
    var idx = order.indexOf(protoState.placeMode);
    protoState.placeMode = order[(idx + 1) % order.length];
    renderEditInspector(protoState.selectedLayer);
  };

  window.protoDeselectLayer = function() {
    selectEditLayer(null);
  };

  // ---- Layer tree at the top of the Edit Live inspector: click a row to select that layer ----
  var ppTreeOpen = {}, ppTreeShown = (localStorage.getItem('ppTreeShown') !== '0');
  function ppTreeEsc(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function ppTreeIcon(t) { return ({ TEXT: 'T', INSTANCE: '◇', COMPONENT: '❖', RECTANGLE: '▭', ELLIPSE: '○', GROUP: '▣' })[t] || '#'; }
  function renderLayerTree(sel) {
    var body = document.getElementById('ppInsBody'); if (!body) return;
    var layers = (protoState.frameData && protoState.frameData.layers) || [];
    var box = document.getElementById('ppLayerTree');
    if (!box) { box = document.createElement('div'); box.id = 'ppLayerTree'; }
    if (body.firstChild !== box) body.insertBefore(box, body.firstChild);
    var kids = {}, byId = {};
    layers.forEach(function (l) { byId[l.id] = l; var p = l.parentId || 0; (kids[p] = kids[p] || []).push(l); });
    var roots = layers.filter(function (l) { return !byId[l.parentId]; });
    if (sel) { var a = byId[sel.parentId]; while (a) { ppTreeOpen[a.id] = true; a = byId[a.parentId]; } }
    var html = '';
    function row(l, d) {
      var has = !!(kids[l.id] && kids[l.id].length), open = ppTreeOpen[l.id] !== undefined ? ppTreeOpen[l.id] : d < 1;
      var on = (sel && sel.id === l.id) || ((protoState.multiSel || []).indexOf(l.id) >= 0);
      html += '<div class="pp-lt-row' + (on ? ' on' : '') + '" data-id="' + l.id + '" style="padding-left:' + (6 + d * 12) + 'px">' +
        '<span class="pp-lt-tw" data-tw="' + l.id + '">' + (has ? (open ? '▾' : '▸') : '') + '</span>' +
        '<span class="pp-lt-ic">' + ppTreeIcon(l.type) + '</span><span class="pp-lt-nm">' + ppTreeEsc(String(l.name || ('#' + l.id)).split(' · Unreviewed')[0]) + '</span></div>';
      if (has && open) kids[l.id].forEach(function (c) { row(c, d + 1); });
    }
    roots.forEach(function (l) { row(l, 0); });
    var ms = (protoState.multiSel || []).filter(function (i) { return byId[i]; });
    var multiHtml = ms.length > 1 ? '<div class="pp-lt-multi"><span>' + ms.length + ' selected</span>' +
      '<button type="button" data-cmd="object.frameSelection" title="Put them in a new box (frame) you can style and lay out">▣ Put in a box</button>' +
      '<button type="button" data-cmd="object.group" title="Group them (no box of its own)">Group</button>' +
      '<button type="button" data-cmd="clear" title="Clear the multi-selection">✕</button></div>'
      : '<div class="pp-lt-tip">Shift+click rows to select several</div>';
    box.innerHTML = '<div class="pp-lt-hd"><span>Layers · ' + layers.length + '</span><button type="button" class="pp-lt-tg">' + (ppTreeShown ? 'Hide' : 'Show') + '</button></div>' +
      (ppTreeShown ? multiHtml + '<div class="pp-lt-list">' + (html || '<div style="padding:8px;color:#64748b">No layers</div>') + '</div>' : '');
    box.querySelector('.pp-lt-tg').onclick = function (e) { e.stopPropagation(); ppTreeShown = !ppTreeShown; localStorage.setItem('ppTreeShown', ppTreeShown ? '1' : '0'); renderLayerTree(sel); };
    box.querySelectorAll('.pp-lt-row').forEach(function (r) {
      r.onclick = function (e) {
        e.stopPropagation();
        var tw = e.target.getAttribute && e.target.getAttribute('data-tw');
        var id = Number(r.getAttribute('data-id'));
        if (tw) { var cur = ppTreeOpen[id]; ppTreeOpen[id] = !(cur !== undefined ? cur : (r.style.paddingLeft === '6px')); renderLayerTree(sel); return; }
        if (e.shiftKey || e.ctrlKey || e.metaKey) {           // build a multi-selection for Wrap / Group
          var ms = protoState.multiSel || (sel ? [sel.id] : []);
          var at = ms.indexOf(id); if (at >= 0) ms.splice(at, 1); else ms.push(id);
          protoState.multiSel = ms; renderLayerTree(sel); return;
        }
        protoState.multiSel = null;
        if (typeof window.protoPickLayerById === 'function') window.protoPickLayerById(id);
      };
    });
    var bar = box.querySelector('.pp-lt-multi');
    if (bar) bar.querySelectorAll('button[data-cmd]').forEach(function (b) {
      b.onclick = function (e) { e.stopPropagation(); window.protoStructure(b.getAttribute('data-cmd'), protoState.multiSel); };
    });
    var onEl = box.querySelector('.pp-lt-row.on'); if (onEl && onEl.scrollIntoView) onEl.scrollIntoView({ block: 'nearest' });
  }
  if (!document.getElementById('ppLayerTreeCss')) {
    var ltc = document.createElement('style'); ltc.id = 'ppLayerTreeCss';
    ltc.textContent = '#ppLayerTree{margin:0 0 10px;border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0b0d13;overflow:hidden}' +
      '#ppLayerTree .pp-lt-hd{display:flex;justify-content:space-between;align-items:center;padding:7px 10px;font:600 10.5px Inter,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:#94a3b8;border-bottom:1px solid rgba(255,255,255,.06)}' +
      '#ppLayerTree .pp-lt-tg{background:none;border:0;color:#7dd3fc;font:600 10.5px Inter,sans-serif;cursor:pointer;text-transform:none}' +
      '#ppLayerTree{flex:none}' +
      '#ppLayerTree .pp-lt-tip{padding:5px 10px;font:11px Inter,sans-serif;color:#475569;border-bottom:1px solid rgba(255,255,255,.04)}' +
      '#ppLayerTree .pp-lt-multi{display:flex;align-items:center;gap:6px;padding:6px 8px;background:rgba(45,212,191,.08);border-bottom:1px solid rgba(45,212,191,.25);font:600 11.5px Inter,sans-serif;color:#5eead4}' +
      '#ppLayerTree .pp-lt-multi span{margin-right:auto}' +
      '#ppLayerTree .pp-lt-multi button{height:26px;padding:0 9px;border-radius:7px;border:1px solid rgba(45,212,191,.45);background:#0b0d13;color:#99f6e4;font:600 11px Inter,sans-serif;cursor:pointer}' +
      '#ppLayerTree .pp-lt-list{max-height:280px;min-height:120px;overflow-y:auto;overscroll-behavior:contain;padding:3px 0;resize:vertical}' +
      '#ppLayerTree .pp-lt-list::-webkit-scrollbar{width:8px}#ppLayerTree .pp-lt-list::-webkit-scrollbar-thumb{background:#334155;border-radius:4px}' +
      '#ppInsBody .pp-ai-ref{font:12px Inter,sans-serif;color:#c4b5fd;background:rgba(139,92,246,.1);border:1px solid rgba(167,139,250,.25);border-radius:8px;padding:6px 9px;line-height:1.4}' +
      '#ppInsBody .pp-ai-ref span{color:#64748b;font-size:11px}' +
      '#ppInsBody .pp-seg-row{display:flex;gap:4px;flex-wrap:wrap}' +
      '#ppInsBody .pp-lyb{flex:1 1 auto;min-width:0;height:30px;padding:0 8px;border-radius:7px;border:1px solid rgba(255,255,255,.1);background:#0b0d13;color:#94a3b8;font:500 11.5px Inter,sans-serif;cursor:pointer;white-space:nowrap}' +
      '#ppInsBody .pp-lyb:hover{color:#e2e8f0;border-color:rgba(255,255,255,.2)}' +
      '#ppInsBody .pp-lyb.on{background:rgba(45,212,191,.14);border-color:#2dd4bf;color:#5eead4}' +
      '#ppLayerTree .pp-lt-row{display:flex;align-items:center;gap:5px;height:24px;padding-right:8px;font:12px Inter,sans-serif;color:#cbd5e1;cursor:pointer;white-space:nowrap}' +
      '#ppLayerTree .pp-lt-row:hover{background:rgba(255,255,255,.05)}' +
      '#ppLayerTree .pp-lt-row.on{background:rgba(245,158,11,.16);color:#fcd34d}' +
      '#ppLayerTree .pp-lt-tw{width:12px;flex:none;color:#64748b;text-align:center}' +
      '#ppLayerTree .pp-lt-ic{width:14px;flex:none;color:#64748b;font-size:10.5px;text-align:center}' +
      '#ppLayerTree .pp-lt-nm{overflow:hidden;text-overflow:ellipsis}' +
      '#ppInsBody{display:flex;flex-direction:column;gap:10px}' +
      '#ppInsBody .pp-sel-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:2px 0 0}' +
      '#ppInsBody .pp-sel-name{font:600 15px Inter,sans-serif;color:#f1f5f9;line-height:1.3}' +
      '#ppInsBody .pp-parent-btn{height:auto;padding:4px 0;background:none;border:0;color:#7dd3fc;font:500 11.5px Inter,sans-serif;justify-content:flex-start;text-align:left;white-space:normal}' +
      '#ppInsBody .pp-parent-btn:hover{color:#bae6fd;text-decoration:underline}' +
      '#ppInsBody details.pp-sec{border:1px solid rgba(255,255,255,.07);border-radius:10px;background:#0f121a;margin:0}' +
      '#ppInsBody details.pp-sec>summary{padding:11px 12px;font:600 13px Inter,sans-serif;color:#e2e8f0;cursor:pointer}' +
      '#ppInsBody details.pp-sec .pp-sec-hint{font:400 11.5px Inter,sans-serif;color:#64748b}' +
      '#ppInsBody details.pp-sec>.pp-sec-body{padding:2px 12px 12px;display:flex;flex-direction:column;gap:9px}' +
      '#ppInsBody .pp-sub-lbl{font:600 10.5px Inter,sans-serif;letter-spacing:.07em;text-transform:uppercase;color:#64748b;margin-top:4px}' +
      '#ppInsBody .pp-ins-foot{position:sticky;bottom:0;margin:4px -2px 0;padding:10px 2px 4px;background:linear-gradient(180deg,rgba(11,13,19,0),#0b0d13 30%);display:flex;flex-direction:column;gap:8px}';
    document.head.appendChild(ltc);
  }

  function renderEditInspector(layer) { renderEditInspectorCore(layer); try { renderLayerTree(layer); } catch (_) {} }
  function renderEditInspectorCore(layer) {
    var badge = document.getElementById('ppInsNodeBadge');
    var body = document.getElementById('ppInsBody');
    if (!body) return;
    if (!layer) {
      badge.innerHTML = '<span>Hover / click any asset</span>';
      var quickRows = ((protoState.frameData && protoState.frameData.layers) || []).slice(0, 28).map(function(l) {
        return '<button type="button" class="pp-btn pp-quick-layer-btn" style="justify-content:space-between;width:100%;height:30px;" onmouseenter="window.previewProtoLayerById(' + l.id + ')" onmouseleave="window.onProtoEditLeave()" onclick="window.protoPickLayerById(' + l.id + ')">' +
          '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + esc(l.name) + '</span>' +
          '<span style="font-family:monospace;font-size:10px;color:#94a3b8;">' + esc(l.type) + '</span></button>';
      }).join('');
      // one compact dropdown instead of a tall list of layer buttons
      var quickSelect = '<select class="pp-quick-layer-select" style="width:100%;height:32px;border-radius:8px;border:1px solid rgba(255,255,255,.12);background:#0a0c12;color:#e2e8f0;padding:0 8px;font:500 12px Inter,sans-serif;" ' +
        'onchange="if(this.value){window.protoPickLayerById(Number(this.value));}">' +
        '<option value="">Pick a layer… (' + (((protoState.frameData && protoState.frameData.layers) || []).length) + ')</option>' +
        ((protoState.frameData && protoState.frameData.layers) || []).map(function(l) {
          return '<option value="' + l.id + '">' + esc(l.name) + ' · ' + esc(l.type) + '</option>';
        }).join('') + '</select>';
      var palOpen = false; try { palOpen = !!JSON.parse(localStorage.getItem('ppSecOpen') || '{}')['Add a component']; } catch (_) {}
      body.innerHTML =
        '<details class="pp-sec" data-sec="Add a component" ontoggle="try{var m=JSON.parse(localStorage.getItem(\'ppSecOpen\')||\'{}\');m[this.dataset.sec]=this.open;localStorage.setItem(\'ppSecOpen\',JSON.stringify(m));}catch(_){}"' + (palOpen ? ' open' : '') + '><summary><span>Add a component</span><span class="pp-sec-hint">button, text, card…</span></summary><div class="pp-sec-body">' +
        renderBlockPaletteHtml(null) + '</div></details>' +
        '<div class="pp-gem-split-box">' +
          '<div class="pp-lbl" style="color:#c4b5fd;display:flex;align-items:center;justify-content:space-between;"><span>✦ Edit Screen w/ Gemini</span><span style="font-weight:500;color:#94a3b8;text-transform:none;">Choose branch</span></div>' +
          '<div class="pp-row2">' +
            '<button type="button" class="pp-gem-wire-btn" onclick="window.protoAskGemini(\'wireframe\')" title="Only edit .figcraft wireframe layers &amp; links via MCP (0 code edits)">✦ Wireframe Only</button>' +
            '<button type="button" class="pp-gem-app-btn" onclick="window.protoAskGemini(\'app\')" title="Implement UI change in real app sourceFiles + sync .figcraft">⚡ Apply to App</button>' +
          '</div>' +
        '</div>' +
        '<div style="color:#cbd5e1;line-height:1.45;">Hover &amp; click any block on the canvas to edit, clone (<b>Ctrl+D</b>), reorder, or pick below:</div>' +
        quickSelect;
      return;
    }

    badge.innerHTML = '<span>#' + layer.id + ' · ' + esc(layer.type) + '</span> <button type="button" class="pp-desel-btn" onclick="window.protoDeselectLayer()" title="Deselect layer">✕</button>';
    var hasOwnText = (layer.type === 'TEXT' && layer.characters != null);
    var hasChildText = (!hasOwnText && layer.childTextId);
    var txtVal = hasOwnText ? layer.characters : (hasChildText ? layer.childText : '');

    var destOpts = '<option value="0">— Select Target Screen / Modal —</option>' +
      protoState.manifestFrames.map(function(f) {
        var sel = (Number(layer.destId || 0) === f.id) ? ' selected' : '';
        return '<option value="' + f.id + '"' + sel + '>' + esc((f.isModal ? '⧉ ' : '📱 ') + f.name) + '</option>';
      }).join('');

    var regState = (typeof window.getFcAssetRegister === 'function') ? window.getFcAssetRegister() : null;
    var inFrom = Boolean(regState && (regState.fromItems || []).some(function(x){ return x.id === layer.id; }));
    var isTo = Boolean(regState && regState.toItem && regState.toItem.id === layer.id);
    var dis = protoState.blockBusy ? ' disabled' : '';

    // ---- Selected asset: the everyday controls first, everything else folded into sections ----
    function sec(title, hint, inner, open) {
      var mem = null; try { mem = JSON.parse(localStorage.getItem('ppSecOpen') || '{}')[title]; } catch (_) {}
      if (mem !== undefined && mem !== null) open = mem;
      return '<details class="pp-sec" data-sec="' + title + '" ontoggle="try{var m=JSON.parse(localStorage.getItem(\'ppSecOpen\')||\'{}\');m[this.dataset.sec]=this.open;localStorage.setItem(\'ppSecOpen\',JSON.stringify(m));}catch(_){}"' + (open ? ' open' : '') + '><summary><span>' + title + '</span><span class="pp-sec-hint">' + hint + '</span></summary><div class="pp-sec-body">' + inner + '</div></details>';
    }
    var kind = layer.type === 'INSTANCE' ? 'Component' : (layer.type === 'TEXT' ? 'Text' : (layer.type === 'FRAME' ? 'Frame' : layer.type.charAt(0) + layer.type.slice(1).toLowerCase()));
    var parentL = (protoState.frameData.layers || []).filter(function(x) { return x.id === layer.parentId; })[0];
    var html = '<div class="pp-sel-head"><div class="pp-sel-name">' + esc(layer.name) + '</div><span class="pp-sel-kind">' + kind + '</span></div>' +
      (parentL ? '<button type="button" class="pp-btn pp-parent-btn" onclick="window.protoSelectParent()" title="Select the layer that contains this one (Esc)">↑ Select parent: ' + esc(String(parentL.name).slice(0, 34)) + '</button>' : '');

    var secStart = html.length;
    if (hasOwnText || hasChildText) {
      html += '<div class="pp-field"><label class="pp-lbl">Text</label><textarea class="pp-ta" id="ppInpText" rows="2">' + esc(txtVal) + '</textarea></div>';
    }
    if (!layer.parentLayout) {
      html += '<div class="pp-row4">' +
        '<div class="pp-field"><label class="pp-lbl">X</label><input type="number" class="pp-inp" id="ppInpX" value="' + Math.round(layer.x || 0) + '"/></div>' +
        '<div class="pp-field"><label class="pp-lbl">Y</label><input type="number" class="pp-inp" id="ppInpY" value="' + Math.round(layer.y || 0) + '"/></div>' +
        '<div class="pp-field"><label class="pp-lbl">Width</label><input type="number" class="pp-inp" id="ppInpW" value="' + Math.round(layer.rw || 100) + '" min="4"/></div>' +
        '<div class="pp-field"><label class="pp-lbl">Height</label><input type="number" class="pp-inp" id="ppInpH" value="' + Math.round(layer.rh || 40) + '" min="4"/></div>' +
      '</div>';
    } else if (layer.type !== 'TEXT') {
      html += '<div class="pp-row2">' +
        '<div class="pp-field"><label class="pp-lbl">Width</label><input type="number" class="pp-inp" id="ppInpW" value="' + Math.round(layer.rw || 100) + '" min="4"/></div>' +
        '<div class="pp-field"><label class="pp-lbl">Height</label><input type="number" class="pp-inp" id="ppInpH" value="' + Math.round(layer.rh || 40) + '" min="4"/></div>' +
      '</div>';
    }
    var cs = html.slice(secStart); html = html.slice(0, secStart);
    var designTop = cs ? '<div class="pp-sub-lbl">' + ((hasOwnText || hasChildText) ? 'Text &amp; size' : 'Size &amp; position') + '</div>' + cs + '<div class="pp-sub-lbl">Look</div>' : '';
    var footer = '<div class="pp-ins-foot"><button type="button" class="pp-apply-btn" style="width:100%;" id="ppBtnApply" onclick="window.applyProtoLayerEdits()">Save changes</button>';
    footer += '<div class="pp-act-strip pp-act-2">' +
      '<button type="button" class="pp-act-btn dup"' + dis + ' onclick="window.protoDuplicateSelected()" title="Make a copy (Ctrl/Cmd+D)">Duplicate</button>' +
      (layer.parentLayout
        ? '<button type="button" class="pp-act-btn"' + dis + ' onclick="window.protoReorderSelected(-1)" title="Move earlier in its row/column">↑ Earlier</button>' +
          '<button type="button" class="pp-act-btn"' + dis + ' onclick="window.protoReorderSelected(1)" title="Move later in its row/column">↓ Later</button>'
        : '') +
      '<button type="button" class="pp-act-btn del"' + dis + ' onclick="window.protoDeleteSelected()" title="Delete (Delete key)">🗑 Delete</button>' +
    '</div></div>';
    html += sec('Ask AI', 'wireframe only', '<div class="pp-ask-inline" style="display:flex;flex-direction:column;gap:6px;margin:2px 0 4px;">' +
      '<div class="pp-ai-ref" title="The AI gets this layer, its screen, size, text and click action with your message">✦ About: <b>' + esc(String(layer.name).split(' · Unreviewed')[0].slice(0, 40)) + '</b> <span>' + esc(layer.type) + ' #' + layer.id + ' · ' + Math.round(layer.rw || 0) + '×' + Math.round(layer.rh || 0) + '</span></div>' +
      '<textarea id="ppAskInlineInput" rows="2" placeholder="Ask the AI to change this (e.g. make it teal and 20% taller)…" style="width:100%;box-sizing:border-box;resize:vertical;min-height:52px;padding:8px 10px;border-radius:8px;border:1px solid rgba(167,139,250,.45);background:#0d0f15;color:#e2e8f0;font:12px Inter,sans-serif;" onkeydown="if(event.key===\'Enter\'&&!event.shiftKey){event.preventDefault();window.protoAskAiInline();}event.stopPropagation();"></textarea>' +
      '<button type="button" class="pp-btn pp-ask-ai-btn" onclick="window.protoAskAiInline()" title="Send to the AI for this app. It edits the wireframe only; app code is not touched.">✦ Ask AI · wireframe only</button></div>', true);

    // Style: colours, corners, opacity, hide
    html += sec('Design', (hasOwnText || hasChildText) ? 'text, size, colour' : 'size, colour, corners', designTop + '<div class="pp-row2">' +
      '<div class="pp-field"><label class="pp-lbl">Fill</label><div class="pp-color-row"><input type="color" class="pp-color-swatch" id="ppInpFillPicker" value="' + esc(layer.fillHex || '#141b29') + '" oninput="document.getElementById(\'ppInpFill\').value=this.value"><input type="text" class="pp-inp" id="ppInpFill" value="' + esc(layer.fillHex || '') + '" placeholder="none"></div></div>' +
      '<div class="pp-field"><label class="pp-lbl">Border</label><div class="pp-color-row"><input type="color" class="pp-color-swatch" id="ppInpStrokePicker" value="' + esc(layer.strokeHex || '#232f46') + '" oninput="document.getElementById(\'ppInpStroke\').value=this.value"><input type="text" class="pp-inp" id="ppInpStroke" value="' + esc(layer.strokeHex || '') + '" placeholder="none"></div></div>' +
      '</div><div class="pp-row2">' +
      (layer.type === 'TEXT'
        ? '<div class="pp-field"><label class="pp-lbl">Font size</label><input type="number" class="pp-inp" id="ppInpFontSize" value="' + (layer.fontSize || 14) + '" min="6" max="120"/></div>'
        : '<div class="pp-field"><label class="pp-lbl">Corner radius</label><input type="number" class="pp-inp" id="ppInpRadius" value="' + (layer.cornerRadius || 0) + '" min="0" max="999"/></div>') +
      '<div class="pp-field"><label class="pp-lbl">Opacity (0–1)</label><input type="number" step="0.05" min="0.05" max="1" class="pp-inp" id="ppInpOpacity" value="' + (layer.opacity != null ? layer.opacity : 1) + '"/></div>' +
      '</div><button type="button" class="pp-btn" style="height:32px;justify-content:center;width:100%;" onclick="window.hideSelectedProtoLayer()" title="Hide this layer">👁 Hide this layer</button>', true);

    // Layout: auto layout for frames (direction, spacing, padding, align / justify)
    if (layer.type === 'FRAME' || layer.type === 'COMPONENT') {
      var LY = layer.lay || {}, mode = layer.layout || 'none';
      var pad = Array.isArray(LY.padding) ? LY.padding[0] : (LY.padding || 0);
      function seg(name, cur, opts) {
        return '<div class="pp-seg-row">' + opts.map(function (o) {
          return '<button type="button" class="pp-lyb' + (String(cur) === o[0] ? ' on' : '') + '" title="' + o[2] + '" onclick="window.protoSetLayout({' + name + ':\'' + o[0] + '\'})">' + o[1] + '</button>';
        }).join('') + '</div>';
      }
      var on = mode === 'vertical' || mode === 'horizontal';
      var lh = '<div class="pp-sub-lbl">Direction</div>' + seg('layout', on ? mode : 'none', [['none', 'Free', 'No auto layout: place items by hand'], ['vertical', '↓ Column', 'Stack items top to bottom'], ['horizontal', '→ Row', 'Line items up left to right']]);
      if (on) {
        lh += '<div class="pp-sub-lbl">Justify content <span style="text-transform:none;letter-spacing:0;color:#475569">(along the ' + (mode === 'vertical' ? 'column' : 'row') + ')</span></div>' +
          seg('mainAlign', LY.mainAlign || 'start', [['start', 'Start', 'Pack at the start'], ['center', 'Center', 'Pack in the middle'], ['end', 'End', 'Pack at the end'], ['spaceBetween', 'Space between', 'Spread out evenly']]) +
          '<div class="pp-sub-lbl">Align items <span style="text-transform:none;letter-spacing:0;color:#475569">(across)</span></div>' +
          seg('crossAlign', LY.crossAlign || 'start', [['start', mode === 'vertical' ? 'Left' : 'Top', 'Align to the start'], ['center', 'Center', 'Centre them'], ['end', mode === 'vertical' ? 'Right' : 'Bottom', 'Align to the end'], ['stretch', 'Stretch', 'Fill the width/height']]) +
          '<div class="pp-row2"><div class="pp-field"><label class="pp-lbl">Gap between items</label><input type="number" class="pp-inp" min="0" value="' + Math.round(LY.gap || 0) + '" onchange="window.protoSetLayout({gap:Number(this.value)})"/></div>' +
          '<div class="pp-field"><label class="pp-lbl">Padding</label><input type="number" class="pp-inp" min="0" value="' + Math.round(pad || 0) + '" onchange="window.protoSetLayout({padding:Number(this.value)})"/></div></div>';
      }
      lh += '<div class="pp-sub-lbl">Organise</div><div class="pp-seg-row">' +
        '<button type="button" class="pp-lyb" onclick="window.protoStructure(\'layout.suggest\',[' + layer.id + '])" title="Split the contents into boxes by rows/columns (e.g. a header box and a buttons box), each with auto layout">✦ Auto-organise contents</button>' +
        '<button type="button" class="pp-lyb" onclick="window.protoStructure(\'object.ungroup\',[' + layer.id + '])" title="Remove this box and keep its contents">Unwrap</button></div>';
      html += sec('Layout', on ? (mode === 'vertical' ? 'column' : 'row') + ' · gap ' + Math.round(LY.gap || 0) : 'free', lh, on);
    }

    // Click action: what happens when this is clicked in Play, plus the asset register
    html += sec('Click action', layer.actionType && layer.actionType !== 'none' ? 'set' : 'none',
      '<div class="pp-field"><label class="pp-lbl">When clicked in Play</label>' +
        '<select class="pp-inp" id="ppInpActionType">' +
          '<option value="none"' + (layer.actionType === 'none' ? ' selected' : '') + '>Nothing</option>' +
          '<option value="navigate"' + (layer.actionType === 'navigate' ? ' selected' : '') + '>Go to a screen</option>' +
          '<option value="openOverlay"' + (layer.actionType === 'openOverlay' ? ' selected' : '') + '>Open a modal</option>' +
          '<option value="back"' + (layer.actionType === 'back' ? ' selected' : '') + '>Go back</option>' +
          '<option value="closeOverlay"' + (layer.actionType === 'closeOverlay' ? ' selected' : '') + '>Close the modal</option>' +
        '</select>' +
        '<select class="pp-inp" id="ppInpDestId" style="margin-top:5px;">' + destOpts + '</select></div>' +
      '<div class="pp-sel-tip">Press Save changes to keep it.</div>' +
      '<div class="pp-lbl" style="margin-top:8px;">Asset register (link assets across screens)</div><div class="pp-row2">' +
        '<button type="button" class="pp-btn" style="justify-content:center;' + (inFrom ? 'border-color:rgba(167,139,250,.75);background:rgba(139,92,246,.26);' : '') + '" onclick="window.protoRegAction(\'from\')" title="Add this asset to the FROM list">' + (inFrom ? '✓ In FROM' : '+ Add to FROM') + '</button>' +
        '<button type="button" class="pp-btn" style="justify-content:center;' + (isTo ? 'border-color:rgba(52,211,153,.78);background:rgba(16,185,129,.24);' : '') + '" onclick="window.protoRegAction(\'to\')" title="Use this asset as the TO target">' + (isTo ? '✓ TO' : 'Set as TO') + '</button>' +
      '</div>', false);

    html += sec('Add a component', 'button, text, card…', renderBlockPaletteHtml(layer), false);
    html += sec('Send to app', 'commit', '<button type="button" class="pp-gem-app-btn" style="width:100%" onclick="window.protoOpenCommit()" title="Review changed screens and commit them to the app">⇪ Review &amp; commit changed screens</button><div class="pp-row2" style="display:none">' +
      '<button type="button" class="pp-gem-wire-btn" onclick="window.protoAskGemini(\'wireframe\')" title="Change only the wireframe">✦ Wireframe only</button>' +
      '<button type="button" class="pp-gem-app-btn" onclick="window.protoAskGemini(\'app\')" title="Change the real app code and the wireframe">⚡ Apply to app</button></div>', false);
    body.innerHTML = html + footer;
  }

  window.protoStructure = async function (cmd, ids) {
    if (cmd === 'clear') { protoState.multiSel = null; renderLayerTree(protoState.selectedLayer); return; }
    ids = (ids || []).slice(); if (!ids.length) return;
    var name = '';
    if (cmd === 'object.frameSelection') { name = prompt('Name the new box', 'Box') || ''; if (name === '' && !confirm('Create it without a name?')) return; }
    try {
      var r = await fetch('/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: 'structure', command: cmd, ids: ids, name: name }) });
      var j = await r.json();
      if (!j.ok) { showBezelFeedback(j.error || 'Could not do that'); return; }
      protoState.multiSel = null; protoState.stateBust = Date.now();
      await refreshBundleFromServer();
      await loadFrameIntoPlayer(protoState.activeFrameId, false);
      var nid = j.result && (j.result.id || (j.result.ids && j.result.ids[0]));
      if (nid && typeof window.protoPickLayerById === 'function') window.protoPickLayerById(Number(nid));
      showBezelFeedback({ 'object.frameSelection': '▣ Put in a box', 'object.group': 'Grouped', 'object.ungroup': 'Unwrapped', 'layout.suggest': '✦ Organised' }[cmd] || 'Done');
    } catch (e) { showBezelFeedback('Could not do that'); }
  };

  // ---- Commit to app: every changed screen is reviewed like a commit, then the AI updates the app code ----
  (function () {
    function esc2(v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
    var last = null;
    function api(path, body) {
      return fetch(path + (body ? '' : '?appId=' + encodeURIComponent(CUR_APP)), body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ appId: CUR_APP }, body)) } : { cache: 'no-store' }).then(function (r) { return r.json(); });
    }
    function badge(n) { var b = document.getElementById('ppCommitCount'); if (b) b.textContent = n ? '(' + n + ')' : ''; }
    window.protoRefreshCommitCount = function () { api('/api/sync/changes').then(function (j) { if (j && j.ok) { last = j; badge(j.screens.length); } }).catch(function () {}); };
    function promptFor(sc) {
      return 'COMMIT WIREFRAME → APP CODE for screen "' + sc.screen + '"' + (sc.source ? ' (code: ' + sc.source + ')' : '') + '.\n' +
        'The wireframe is already final — do NOT change the wireframe. Update the app source so this screen matches it exactly, then reply with the files you changed.\n' +
        'Changes in the wireframe since the last commit:\n' + sc.changes.map(function (c) { return '- ' + c.kind + ': ' + c.name + ' — ' + c.detail; }).join('\n') +
        '\nIf a new control has no behaviour defined (e.g. a new menu row), add it with a clear TODO and tell me.';
    }
    // Before approving: confirm the AI really changed the app code (new texts present in source + code changed since sending)
    function verifyThen(screen, btn, go) {
      api('/api/sync/verify', { screen: screen }).then(function (v) {
        var r = (v && v.result) || {};
        if (v.ok && r.ok) {
          var f = (r.found || []).map(function (x) { return '✓ "' + x.text + '" in ' + (x.files || []).join(', '); }).join('\n');
          if (confirm('✓ Code verified for "' + screen + '".\n' + (f ? '\n' + f + '\n' : '') + (r.codeChanged ? '\nThe app code changed since it was sent to the AI.' : '') + '\n\nApprove & commit?')) go(false);
          else { btn.disabled = false; btn.textContent = '✓ 2. Approve & commit'; }
          return;
        }
        var why = (r.reasons || [v.error || 'Could not verify']).join('\n• ');
        if (confirm('✕ The AI has NOT implemented "' + screen + '" yet:\n\n• ' + why + '\n\nUse "⚡ 1. Apply to app code" first.\n\nApprove anyway? (Not recommended)')) go(true);
        else { btn.disabled = false; btn.textContent = '✓ 2. Approve & commit'; }
      }).catch(function () { btn.disabled = false; btn.textContent = '✓ 2. Approve & commit'; alert('Could not verify the code.'); });
    }
    function sendToAi(sc) {
      if (typeof window.setGemBranchMode === 'function') window.setGemBranchMode('app', false);
      if (typeof window.openGeminiWithContext === 'function') window.openGeminiWithContext(false);
      setTimeout(function () {
        var gi = document.getElementById('gemInput');
        if (!gi || typeof window.sendGeminiPrompt !== 'function') { alert('The AI panel is not available.'); return; }
        gi.value = promptFor(sc); gi.dispatchEvent(new Event('input', { bubbles: true }));
        window.sendGeminiPrompt();
      }, 250);
    }
    function render(m, j) {
      var body = m.querySelector('.cm-body');
      if (!j || !j.ok) { body.innerHTML = '<div class="cm-empty">' + esc2((j && j.error) || 'Could not read changes') + '</div>'; return; }
      badge(j.screens.length);
      if (!j.screens.length) { body.innerHTML = '<div class="cm-empty">✓ Everything is committed. No screen differs from the app.</div>'; return; }
      var total = j.screens.reduce(function (a, sc) { return a + sc.changes.length; }, 0);
      body.innerHTML = '<div class="cm-all"><span><b>' + j.screens.length + '</b> screen' + (j.screens.length === 1 ? '' : 's') + ' · <b>' + total + '</b> changes</span>' +
        '<button data-all="apply" class="cm-apply">⚡ Apply all to app code</button><button data-all="accept" class="cm-ok">✓ Approve &amp; commit all</button></div>' + j.screens.map(function (sc, i) {
        return '<div class="cm-scr" data-i="' + i + '"><div class="cm-hd"><b>' + esc2(sc.screen) + '</b><span>' + sc.changes.length + ' change' + (sc.changes.length === 1 ? '' : 's') + '</span>' +
          '<button class="cm-view" data-act="view" title="Show this screen">View</button></div>' +
          '<ul>' + sc.changes.slice(0, 40).map(function (c) { return '<li class="k-' + c.kind + '"><i>' + c.kind + '</i> ' + esc2(c.name) + ' <span>' + esc2(c.detail) + '</span></li>'; }).join('') + (sc.changes.length > 40 ? '<li>… ' + (sc.changes.length - 40) + ' more</li>' : '') + '</ul>' +
          '<div class="cm-acts"><button data-act="apply" class="cm-apply" title="The AI updates the app code to match this screen">⚡ 1. Apply to app code</button>' +
          '<button data-act="accept" class="cm-ok" title="The code now matches: mark this screen committed">✓ 2. Approve &amp; commit</button></div></div>';
      }).join('');
      body.querySelectorAll('.cm-all button').forEach(function (b) {
        b.onclick = function () {
          if (b.getAttribute('data-all') === 'apply') {
            b.textContent = '⏳ Sent to AI — check its reply';
            j.screens.forEach(function (x) { api('/api/sync/mark-applied', { screen: x.screen }).catch(function () {}); });
            sendToAi({ screen: j.screens.map(function (x) { return x.screen; }).join('", "'), source: '', changes: [].concat.apply([], j.screens.map(function (x) { return x.changes.map(function (c) { return { kind: c.kind, name: '[' + x.screen + '] ' + c.name, detail: c.detail }; }); })) });
            return;
          }
          b.disabled = true; b.textContent = 'Checking the code…';
          Promise.all(j.screens.map(function (x) { return api('/api/sync/verify', { screen: x.screen }); })).then(function (vs) {
            var bad = vs.filter(function (v) { return !(v.ok && v.result && v.result.ok); });
            if (bad.length) {
              var msg = bad.map(function (v) { var r = v.result || {}; return '• ' + (r.screen || '?') + ': ' + ((r.reasons || [v.error]).join(' ')); }).join('\n');
              if (!confirm('The AI has NOT implemented everything yet:\n\n' + msg + '\n\nApprove anyway? (Not recommended — the app will not match.)')) { b.disabled = false; b.textContent = '✓ Approve & commit all'; return; }
            } else if (!confirm('✓ Code verified for all ' + j.screens.length + ' screens. Approve and commit them?')) { b.disabled = false; b.textContent = '✓ Approve & commit all'; return; }
            b.textContent = 'Committing…';
            var force = bad.length > 0;
          j.screens.reduce(function (p, x) { return p.then(function () { return api('/api/sync/accept', { screen: x.screen, force: force }); }); }, Promise.resolve())
            .then(function () { return api('/api/sync/changes'); }).then(function (j2) { render(m, j2); })
            .catch(function () { alert('Some screens could not be committed'); api('/api/sync/changes').then(function (j2) { render(m, j2); }); });
          });
        };
      });
      body.querySelectorAll('.cm-scr button').forEach(function (b) {
        b.onclick = function () {
          var sc = j.screens[Number(b.closest('.cm-scr').getAttribute('data-i'))], act = b.getAttribute('data-act');
          if (act === 'view') { if (sc.frameId) { m.remove(); window.protoJumpToFrame(Number(sc.frameId)); } return; }
          if (act === 'apply') { b.textContent = '⏳ Sent to AI — check its reply'; api('/api/sync/mark-applied', { screen: sc.screen }).catch(function () {}); sendToAi(sc); return; }
          if (act === 'accept') {
            b.disabled = true; b.textContent = 'Checking the code…';
            verifyThen(sc.screen, b, function (force) {
            b.textContent = 'Committing…';
            api('/api/sync/accept', { screen: sc.screen, force: force }).then(function (r) {
              if (!r.ok) { alert(r.error || 'Could not commit'); b.disabled = false; b.textContent = '✓ 2. Approve & commit'; return; }
              api('/api/sync/changes').then(function (j2) { render(m, j2); });
            });
            });
          }
        };
      });
    }
    window.protoOpenCommit = function () {
      var old = document.getElementById('ppCommitModal'); if (old) old.remove();
      var m = document.createElement('div'); m.id = 'ppCommitModal';
      m.innerHTML = '<div class="cm-card"><div class="cm-top"><div><div class="cm-t">⇪ Commit to app</div><div class="cm-s">Each screen you changed since its last commit. Apply it to the code, check, then approve.</div></div><button class="cm-x" title="Close">✕</button></div>' +
        '<div class="cm-tabs"><button data-tab="screens" class="on">1 · Changed screens</button><button data-tab="git">2 · Commit code (git)</button><button data-tab="rel">3 · 🚀 Release</button></div>' +
        '<div class="cm-body"><div class="cm-empty">Comparing screens…</div></div><div class="cm-git" style="display:none"></div><div class="cm-git cm-rel" style="display:none"></div></div>';
      var ovH = document.getElementById('protoPlayOverlay');
      ((ovH && ovH.classList.contains('open')) ? ovH : document.body).appendChild(m);   // Play closed: the overlay is hidden, use the page
      m.querySelector('.cm-x').onclick = function () { m.remove(); };
      m.addEventListener('click', function (e) { if (e.target === m) m.remove(); });
      api('/api/sync/changes').then(function (j) { last = j; render(m, j); }).catch(function () { render(m, null); });
      m.querySelectorAll('.cm-tabs button').forEach(function (t) {
        t.onclick = function () {
          m.querySelectorAll('.cm-tabs button').forEach(function (x) { x.classList.toggle('on', x === t); });
          var tab = t.getAttribute('data-tab');
          m.querySelector('.cm-body').style.display = tab === 'screens' ? '' : 'none';
          m.querySelector('.cm-git:not(.cm-rel)').style.display = tab === 'git' ? '' : 'none';
          m.querySelector('.cm-rel').style.display = tab === 'rel' ? '' : 'none';
          if (tab === 'git') renderGit(m);
          if (tab === 'rel') renderRel(m);
        };
      });
    };
    function renderRel(m) {
      var box = m.querySelector('.cm-rel');
      clearTimeout(renderRel._t);
      api('/api/sync/release').then(function (j) {
        if (!j.ok) { box.innerHTML = '<div class="cm-empty">' + esc2(j.error) + '</div>'; return; }
        var st = j.status || {};
        var stHtml = '';
        if (st.state === 'building') stHtml = '<div class="cm-push"><div><b>⏳ Building ' + esc2(st.versionName) + ' (' + st.versionCode + ')…</b><br><span style="color:#94a3b8">Usually a few minutes. You can close this window.</span></div></div>';
        else if (st.state === 'done') stHtml = '<div class="cm-push" style="border-color:rgba(45,212,191,.4);background:rgba(20,184,166,.08)"><div><b>✓ Released ' + esc2(st.versionName) + ' (' + st.versionCode + ')</b> — ' + esc2(st.notes || '') + '<br><span style="color:#94a3b8">In the app: ☰ Actions → ⬇ Update.</span></div>' + (st.portalUrl ? '<a class="cm-pushbtn" style="display:inline-flex;align-items:center;text-decoration:none" target="_blank" href="' + esc2(st.portalUrl) + '">Download page</a>' : '') + '</div>';
        else if (st.state === 'failed') stHtml = '<div class="cm-push" style="border-color:rgba(248,113,113,.45);background:rgba(127,29,29,.15)"><div><b>✕ Build ' + esc2(st.versionName) + ' failed</b><pre class="cm-diff" style="max-height:140px;margin-top:6px">' + esc2(st.error || st.tail || '') + '</pre></div></div>';
        if (!j.canRelease) { box.innerHTML = '<div class="cm-empty">Releases are not set up for this app yet.</div>'; return; }
        var busy = st.state === 'building';
        box.innerHTML = stHtml +
          '<div class="cm-gh">Current version <b>' + esc2(j.versionName) + '</b> (code ' + j.versionCode + ')</div>' +
          '<div class="cm-seg"><label><input type="radio" name="cmPart" value="patch" checked> Patch (bug fix / small change)</label><label><input type="radio" name="cmPart" value="minor"> Minor (new feature)</label><label><input type="radio" name="cmPart" value="major"> Major</label></div>' +
          '<textarea class="cm-msg" rows="2" placeholder="Release notes, e.g. SHIRT action in header dropdown"></textarea>' +
          '<div class="cm-acts"><button class="cm-ok cm-relbtn"' + (busy ? ' disabled' : '') + '>🚀 Release: bump version → commit → push → build</button></div>';
        var screens = (last && last.screens) || [];
        if (screens.length) box.querySelector('.cm-msg').value = screens.map(function (x) { return x.screen; }).join(', ') + ' updates';
        box.querySelector('.cm-relbtn').onclick = function () {
          var part = (box.querySelector('input[name=cmPart]:checked') || {}).value || 'patch';
          var notes = box.querySelector('.cm-msg').value.trim();
          if (!notes) { alert('Write short release notes.'); return; }
          if (!confirm('Release a new ' + part + ' version?\nThis bumps the version, commits and pushes it, then builds and publishes the APK.')) return;
          this.disabled = true; this.textContent = 'Starting…';
          api('/api/sync/release-start', { notes: notes, part: part }).then(function (r) {
            if (!r.ok) { alert(r.error || 'Could not start the release'); }
            renderRel(m);
          });
        };
        if (busy) renderRel._t = setTimeout(function () { if (document.body.contains(box)) renderRel(m); }, 5000);
      });
    }
    function renderGit(m) {
      var box = m.querySelector('.cm-git');
      box.innerHTML = '<div class="cm-empty">Reading the app repo…</div>';
      api('/api/sync/git').then(function (j) {
        if (!j.ok) { box.innerHTML = '<div class="cm-empty">' + esc2(j.error) + '</div>'; return; }
        if (!j.isRepo) { box.innerHTML = '<div class="cm-empty">This app folder is not a git repository.</div>'; return; }
        var pushHtml = j.ahead > 0
          ? '<div class="cm-push"><div><b>↑ ' + j.ahead + ' commit' + (j.ahead === 1 ? '' : 's') + ' not pushed</b> to ' + esc2(j.upstream) + '<ul>' + (j.unpushed || []).map(function (l) { return '<li>' + esc2(l) + '</li>'; }).join('') + '</ul></div><button class="cm-pushbtn">↑ Push to ' + esc2(j.upstream || j.remote) + '</button></div>'
          : (j.upstream ? '<div class="cm-gh">✓ In sync with ' + esc2(j.upstream) + '</div>' : (j.remote ? '<div class="cm-push"><div><b>Branch not on ' + esc2(j.remote) + ' yet</b></div><button class="cm-pushbtn">↑ Push ' + esc2(j.branch) + ' to ' + esc2(j.remote) + '</button></div>' : ''));
        function wirePush() {
          var pb = box.querySelector('.cm-pushbtn'); if (!pb) return;
          pb.onclick = function () {
            if (!confirm('Push ' + j.branch + ' to ' + (j.upstream || j.remote) + '?')) return;
            pb.disabled = true; pb.textContent = 'Pushing…';
            api('/api/sync/git-push', {}).then(function (r) {
              if (!r.ok) { alert(r.error || 'Push failed'); pb.disabled = false; pb.textContent = '↑ Push'; return; }
              showBezelFeedback('↑ Pushed ' + r.pushed); renderGit(m);
            });
          };
        }
        if (!j.files.length) { box.innerHTML = '<div class="cm-empty">✓ Nothing to commit. Branch <b>' + esc2(j.branch) + '</b> · last: ' + esc2(j.last) + '</div>' + pushHtml; wirePush(); return; }
        box.innerHTML = '<div class="cm-gh">Branch <b>' + esc2(j.branch) + '</b> · last commit: ' + esc2(j.last) + '</div>' + pushHtml +
          '<div class="cm-files">' + j.files.map(function (f, i) {
            return '<label class="cm-f' + (f.secret ? ' sec' : '') + '"><input type="checkbox" data-p="' + esc2(f.path) + '"' + (f.secret ? ' disabled' : ' checked') + '>' +
              '<i>' + esc2(f.status) + '</i><span class="p">' + esc2(f.path) + '</span><span class="n">' + esc2(f.lines || '') + (f.secret ? ' · looks secret, skipped' : '') + '</span>' +
              '<button type="button" data-diff="' + esc2(f.path) + '">Diff</button></label>';
          }).join('') + '</div><pre class="cm-diff" style="display:none"></pre>' +
          '<textarea class="cm-msg" rows="2" placeholder="Commit message, e.g. Add SHIRT action to header dropdown"></textarea>' +
          '<div class="cm-acts"><button class="cm-ok cm-do">✓ Commit selected files</button></div>';
        wirePush();
        var screens = (last && last.screens) || [];
        if (screens.length) box.querySelector('.cm-msg').value = 'Wireframe commit: ' + screens.map(function (x) { return x.screen; }).join(', ');
        box.querySelectorAll('[data-diff]').forEach(function (b) {
          b.onclick = function (e) {
            e.preventDefault();
            var pre = box.querySelector('.cm-diff'); pre.style.display = ''; pre.textContent = 'Loading…';
            fetch('/api/sync/git-diff?appId=' + encodeURIComponent(CUR_APP) + '&path=' + encodeURIComponent(b.getAttribute('data-diff')), { cache: 'no-store' })
              .then(function (r) { return r.json(); }).then(function (d) {
                pre.innerHTML = esc2(d.diff || d.error || '(no diff)').split('\n').map(function (l) {
                  return '<span class="' + (l[0] === '+' ? 'a' : (l[0] === '-' ? 'd' : (l.slice(0, 2) === '@@' ? 'h' : ''))) + '">' + l + '</span>';
                }).join('\n');
              });
          };
        });
        box.querySelector('.cm-do').onclick = function () {
          var paths = Array.prototype.map.call(box.querySelectorAll('.cm-files input:checked'), function (x) { return x.getAttribute('data-p'); });
          var msg = box.querySelector('.cm-msg').value.trim();
          if (!paths.length) { alert('Pick at least one file.'); return; }
          if (!msg) { alert('Write a commit message.'); return; }
          if (!confirm('Commit ' + paths.length + ' file' + (paths.length === 1 ? '' : 's') + ' to ' + j.branch + '?\n\n' + msg)) return;
          var b = this; b.disabled = true; b.textContent = 'Committing…';
          api('/api/sync/git-commit', { message: msg, paths: paths }).then(function (r) {
            if (!r.ok) { alert(r.error || 'Commit failed'); b.disabled = false; b.textContent = '✓ Commit selected files'; return; }
            showBezelFeedback('✓ Committed ' + r.commit);
            renderGit(m);
          });
        };
      });
    }
    if (!document.getElementById('ppCommitCss')) {
      var c = document.createElement('style'); c.id = 'ppCommitCss';
      c.textContent = '#ppCommitModal{position:fixed;inset:0;z-index:2147482000;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;font:13px Inter,sans-serif;color:#e2e8f0}' +
        '#ppCommitModal .cm-card{width:min(760px,92vw);max-height:84vh;display:flex;flex-direction:column;background:#11141d;border:1px solid rgba(255,255,255,.1);border-radius:14px;box-shadow:0 30px 80px rgba(0,0,0,.6)}' +
        '#ppCommitModal .cm-top{display:flex;justify-content:space-between;gap:12px;padding:16px 18px;border-bottom:1px solid rgba(255,255,255,.07)}' +
        '#ppCommitModal .cm-t{font:700 16px Inter,sans-serif}#ppCommitModal .cm-s{color:#94a3b8;font-size:12px;margin-top:3px}' +
        '#ppCommitModal .cm-x{background:none;border:1px solid rgba(255,255,255,.12);color:#cbd5e1;border-radius:8px;width:32px;height:32px;cursor:pointer}' +
        '#ppCommitModal .cm-body{overflow:auto;padding:14px 18px;display:flex;flex-direction:column;gap:12px}' +
        '#ppCommitModal .cm-empty{padding:24px;text-align:center;color:#94a3b8}' +
        '#ppCommitModal .cm-scr{border:1px solid rgba(255,255,255,.08);border-radius:10px;background:#0b0d13;padding:12px}' +
        '#ppCommitModal .cm-hd{display:flex;align-items:center;gap:10px}#ppCommitModal .cm-hd b{font-size:14px}#ppCommitModal .cm-hd span{color:#64748b;font-size:12px;margin-right:auto}' +
        '#ppCommitModal .cm-view{background:none;border:1px solid rgba(125,211,252,.4);color:#7dd3fc;border-radius:7px;height:26px;padding:0 10px;cursor:pointer}' +
        '#ppCommitModal ul{margin:8px 0 10px;padding:0;list-style:none;max-height:180px;overflow:auto;font-size:12px}' +
        '#ppCommitModal li{padding:3px 0;color:#cbd5e1}#ppCommitModal li span{color:#64748b}#ppCommitModal li i{font-style:normal;font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;padding:1px 6px;border-radius:5px;margin-right:4px}' +
        '#ppCommitModal .k-added i{background:rgba(34,197,94,.15);color:#86efac}#ppCommitModal .k-removed i{background:rgba(239,68,68,.15);color:#fca5a5}#ppCommitModal .k-changed i{background:rgba(250,204,21,.13);color:#fde68a}' +
        '#ppCommitModal .cm-acts{display:flex;gap:8px}#ppCommitModal .cm-acts button{flex:1;height:34px;border-radius:8px;font:600 12px Inter,sans-serif;cursor:pointer}' +
        '#ppCommitModal .cm-tabs{display:flex;gap:6px;padding:10px 18px 0}#ppCommitModal .cm-tabs button{height:30px;padding:0 12px;border-radius:8px 8px 0 0;border:1px solid rgba(255,255,255,.08);border-bottom:0;background:#0b0d13;color:#94a3b8;font:600 12px Inter,sans-serif;cursor:pointer}#ppCommitModal .cm-tabs button.on{background:#1a1f2b;color:#f1f5f9}' +
        '#ppCommitModal .cm-git{overflow:auto;padding:14px 18px;display:flex;flex-direction:column;gap:10px;border-top:1px solid rgba(255,255,255,.07)}' +
        '#ppCommitModal .cm-seg{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:#cbd5e1}#ppCommitModal .cm-seg input{margin-right:5px;accent-color:#2dd4bf}' +
        '#ppCommitModal .cm-push{display:flex;align-items:center;gap:12px;padding:10px 12px;border-radius:10px;background:rgba(56,189,248,.07);border:1px solid rgba(56,189,248,.3);font-size:12.5px}#ppCommitModal .cm-push>div{margin-right:auto}#ppCommitModal .cm-push ul{margin:4px 0 0;padding-left:16px;color:#94a3b8;font:11.5px ui-monospace,monospace}' +
        '#ppCommitModal .cm-pushbtn{height:34px;padding:0 14px;border-radius:8px;border:1px solid rgba(56,189,248,.55);background:rgba(14,165,233,.16);color:#7dd3fc;font:600 12px Inter,sans-serif;cursor:pointer;white-space:nowrap}' +
        '#ppCommitModal .cm-gh{color:#94a3b8;font-size:12px}#ppCommitModal .cm-files{display:flex;flex-direction:column;gap:4px;max-height:220px;overflow:auto}' +
        '#ppCommitModal .cm-f{display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:7px;background:#0b0d13;font-size:12px;cursor:pointer}#ppCommitModal .cm-f.sec{opacity:.55}' +
        '#ppCommitModal .cm-f i{font-style:normal;font-family:monospace;color:#fde68a;width:18px}#ppCommitModal .cm-f .p{font-family:monospace;color:#e2e8f0;margin-right:auto;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#ppCommitModal .cm-f .n{color:#64748b;font-family:monospace;font-size:11px}' +
        '#ppCommitModal .cm-f button{height:24px;padding:0 8px;border-radius:6px;border:1px solid rgba(125,211,252,.35);background:none;color:#7dd3fc;cursor:pointer;font-size:11px}' +
        '#ppCommitModal .cm-diff{max-height:260px;overflow:auto;background:#05070b;border:1px solid rgba(255,255,255,.07);border-radius:8px;padding:10px;font:11.5px/1.45 ui-monospace,monospace;color:#94a3b8;white-space:pre}#ppCommitModal .cm-diff .a{color:#86efac}#ppCommitModal .cm-diff .d{color:#fca5a5}#ppCommitModal .cm-diff .h{color:#7dd3fc}' +
        '#ppCommitModal .cm-msg{width:100%;box-sizing:border-box;padding:9px 11px;border-radius:8px;border:1px solid rgba(255,255,255,.14);background:#0b0d13;color:#f1f5f9;font:12.5px Inter,sans-serif;resize:vertical}' +
        '#ppCommitModal .cm-all{display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:10px;background:rgba(234,88,12,.07);border:1px solid rgba(251,146,60,.25)}#ppCommitModal .cm-all span{margin-right:auto;color:#cbd5e1}#ppCommitModal .cm-all button{height:32px;padding:0 12px;border-radius:8px;font:600 12px Inter,sans-serif;cursor:pointer}' +
        '#ppCommitModal .cm-apply{border:1px solid rgba(251,146,60,.5);background:rgba(234,88,12,.15);color:#fdba74}' +
        '#ppCommitModal .cm-ok{border:1px solid rgba(45,212,191,.5);background:rgba(20,184,166,.15);color:#5eead4}';
      document.head.appendChild(c);
    }
    function placeCommitBtn() {
      var b = document.getElementById('ppCommitBtn'); if (!b) return;
      var ov = document.getElementById('protoPlayOverlay');
      var playOpen = ov && ov.classList.contains('open');
      var host = playOpen ? ov.querySelector('.pp-topbar .pp-right') : (document.querySelector('body > header .hdr-right') || document.querySelector('body > header'));
      if (!host) return;
      if (b.parentNode !== host) {
        if (playOpen) { var g = document.getElementById('ppTopGemBtn'); host.insertBefore(b, g && g.parentNode === host ? g : host.firstChild); }
        else host.insertBefore(b, host.firstChild);
      }
      b.style.height = playOpen ? '' : '30px'; b.style.marginRight = playOpen ? '' : '8px'; b.style.borderRadius = playOpen ? '' : '8px'; b.style.padding = playOpen ? '' : '0 11px'; b.style.cursor = 'pointer';
    }
    setInterval(placeCommitBtn, 800);
    setInterval(function () { window.protoRefreshCommitCount(); }, 20000);
    setTimeout(function () { window.protoRefreshCommitCount(); }, 3000);
  })();

  window.protoRevertAll = async function () {
    if (protoState.revertBase == null) { showBezelFeedback('Nothing to revert yet'); return; }
    var post = function (b) { return fetch('/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ appId: CUR_APP, studioPort: CUR_PORT }, b)) }).then(function (r) { return r.json(); }); };
    var h = await post({ op: 'history_len' });
    var n = (h && h.ok) ? h.undo - protoState.revertBase : 0;
    if (n <= 0) { showBezelFeedback('No changes since you opened Edit Live'); return; }
    if (!confirm('Revert all ' + n + ' change' + (n === 1 ? '' : 's') + ' made since you opened Edit Live?\nThis includes changes the AI made. You can redo them with Ctrl+Shift+Z.')) return;
    var r = await post({ op: 'revert_to', target: protoState.revertBase });
    protoState.stateBust = Date.now();
    selectEditLayer(null);
    await refreshBundleFromServer();
    await loadFrameIntoPlayer(protoState.activeFrameId, false);
    showBezelFeedback('⟲ Reverted ' + ((r && r.undone) || 0) + ' change' + (((r && r.undone) || 0) === 1 ? '' : 's'));
  };

  // Design fields apply by themselves: no need to press "Save changes"
  (function () {
    var t = null, busy = false, again = false;
    var IDS = /^ppInp(Text|X|Y|W|H|Fill|FillPicker|Stroke|StrokePicker|Radius|FontSize|Opacity)$/;
    function run() {
      if (busy) { again = true; return; }
      if (!protoState.selectedLayer || typeof window.applyProtoLayerEdits !== 'function') return;
      busy = true; window.__ppAutoApplying = true;
      Promise.resolve(window.applyProtoLayerEdits()).catch(function () {}).then(function () {
        busy = false; window.__ppAutoApplying = false;
        if (again) { again = false; schedule(250); }
      });
    }
    function schedule(ms) { clearTimeout(t); t = setTimeout(run, ms); }
    document.addEventListener('input', function (e) {
      var id = e.target && e.target.id; if (!id || !IDS.test(id) || !protoState.open) return;
      schedule(/Picker$/.test(id) ? 350 : 700);
    }, true);
    document.addEventListener('change', function (e) {
      var id = e.target && e.target.id; if (!id || !IDS.test(id) || !protoState.open) return;
      schedule(60);
    }, true);
    document.addEventListener('focusout', function (e) {
      if (!(e.target && e.target.closest && e.target.closest('#ppInsBody'))) return;
      setTimeout(function () {
        var still = document.activeElement && document.activeElement.closest && document.activeElement.closest('#ppInsBody');
        if (!still && window.__ppPendingRepick && !busy) { var id = window.__ppPendingRepick; window.__ppPendingRepick = null; window.protoPickLayerById(id); }
      }, 50);
    }, true);
  })();

  window.protoSetLayout = async function (props) {
    var l = protoState.selectedLayer; if (!l) return;
    try {
      var r = await fetch('/api/proto/mutate', { method: 'POST', headers: { 'Content-Type': 'application/json' },   // this app's own Studio
        body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: 'set_layout', nodeId: l.id, props: props }) });
      var j = await r.json();
      if (!j.ok) { showBezelFeedback(j.error || 'Could not change the layout'); return; }
      var keep = l.id;
      protoState.stateBust = Date.now();
      await refreshBundleFromServer();
      await loadFrameIntoPlayer(protoState.activeFrameId, false);
      if (typeof window.protoPickLayerById === 'function') window.protoPickLayerById(keep);
    } catch (e) { showBezelFeedback('Could not change the layout'); }
  };

  // Inline "Ask AI" in the inspector: sends through this Studio's AI drawer, scoped to the selected layer, wireframe-only branch
  window.protoAskAiInline = async function() {
    var ta = document.getElementById('ppAskInlineInput');
    var q = ta ? ta.value.trim() : '';
    var l = protoState.selectedLayer;
    if (!q || !l) { if (ta) ta.focus(); return; }
    try { await fetch('/api/select-node?id=' + encodeURIComponent(l.id), { method: 'POST' }); if (typeof pollState === 'function') await pollState(true); } catch (_) {}
    if (typeof window.setGemBranchMode === 'function') window.setGemBranchMode('wireframe', false);
    if (typeof window.openGeminiWithContext === 'function') window.openGeminiWithContext(true);
    var fr = (protoState.frameData && protoState.frameData.frame) || {};
    var par = ((protoState.frameData && protoState.frameData.layers) || []).filter(function (x) { return x.id === l.parentId; })[0];
    var ctx = 'Screen: ' + String(fr.name || '').split(' · Unreviewed')[0] + ' (frame #' + (protoState.activeFrameId || fr.id || '?') + ')\n' +
      'Layer: ' + l.name + ' (' + l.type + ' #' + l.id + ')' + (par ? ' inside "' + par.name + '"' : '') + '\n' +
      'Position x ' + Math.round(l.x || 0) + ', y ' + Math.round(l.y || 0) + ' · size ' + Math.round(l.rw || 0) + '×' + Math.round(l.rh || 0) +
      ((l.characters || l.childText) ? ' · text "' + String(l.characters || l.childText).slice(0, 120) + '"' : '') +
      (l.fillHex ? ' · fill ' + l.fillHex : '') + ' · click action: ' + (l.actionType || 'none') + '\n' +
      'Change the WIREFRAME only (do not edit app code yet): ' + q;
    setTimeout(function() {
      var gi = document.getElementById('gemInput');
      if (!gi || typeof window.sendGeminiPrompt !== 'function') { window.protoAskAiAboutSelected(); return; }
      gi.value = ctx; gi.dispatchEvent(new Event('input', { bubbles: true }));
      window.sendGeminiPrompt();
      if (ta) ta.value = '';
    }, 200);
  };

  // "Ask AI about this": open the hub's orchestrator chat with the selected layer's details already in the message box
  window.protoAskAiAboutSelected = function() {
    var l = protoState.selectedLayer; if (!l) return;
    var fr = (protoState.frameData && protoState.frameData.frame) || {};
    var screen = String(fr.name || '').split(' · Unreviewed')[0];
    var lines = [
      '[Craftlas · ' + CUR_APP + ' · Studio :' + CUR_PORT + ']',
      'Screen: ' + screen + ' (frame #' + (protoState.activeFrameId || fr.id || '?') + ')',
      'Layer: ' + l.name + ' (' + l.type + ' #' + l.id + ')' + (l.parentLayout ? ' inside auto layout' : ''),
      'Position: x ' + Math.round(l.x || 0) + ', y ' + Math.round(l.y || 0) + ' · size ' + Math.round(l.rw || 0) + '×' + Math.round(l.rh || 0),
      (l.characters || l.childText) ? ('Text: "' + String(l.characters || l.childText).slice(0, 120) + '"') : '',
      (l.actionType && l.actionType !== 'none') ? ('Click action: ' + l.actionType) : 'Click action: none',
      '',
      'My question: '
    ].filter(function(x) { return x !== ''; }).join('\n') + ' ';
    var hub = 'http://' + location.hostname + ':8780/ai/master/orchestrator?prompt=' + encodeURIComponent(lines);
    window.open(hub, '_blank', 'noopener');
  };

  // Step up to the containing layer (button in the panel, or Esc while a layer is selected in Edit Live)
  window.protoSelectParent = function() {
    var l = protoState.selectedLayer; if (!l || !protoState.frameData) return;
    var p = (protoState.frameData.layers || []).filter(function(x) { return x.id === l.parentId; })[0];
    if (p) selectEditLayer(p);
  };

  window.protoPickLayerById = function(nid) {
    if (!protoState.frameData) return;
    var found = (protoState.frameData.layers || []).find(function(l){ return l.id === nid; });
    if (found) selectEditLayer(found);
  };

  window.protoRegAction = function(bucket) {
    var layer = protoState.selectedLayer;
    if (!layer || typeof window.fcRegGrabAsset !== 'function') return;
    var res = window.fcRegGrabAsset({
      id: layer.id, name: layer.name, type: layer.type,
      width: Math.round(layer.rw || 0), height: Math.round(layer.rh || 0),
      frameId: protoState.activeFrameId
    }, bucket);
    renderProtoRegisterBoxes();
    renderEditInspector(layer);
    if (res && res.toast) showBezelFeedback(res.toast);
  };

  async function refreshBundleFromServer() {
    var res = await fetch(PROXY_BASE + '/api/proto/bundle?appId=' + encodeURIComponent(CUR_APP) + '&studioPort=' + CUR_PORT, { cache: 'no-store' });
    var data = await res.json();
    if (!data || !data.ok) return false;
    protoState.manifestFrames = data.frames || [];
    protoState.bundleById = data.framesById || {};
    protoState.bundleRev = data.rev || '';
    var expBtn = document.getElementById('ppBtnExportFig');
    if (expBtn && data.downloadUrl) expBtn.href = data.downloadUrl;
    var sel = document.getElementById('ppScreenSelect');
    if (sel) {
      sel.innerHTML = protoState.manifestFrames.map(function(f) {
        return '<option value="' + f.id + '" data-page="' + esc(f.pageId || '') + '">' + esc((f.isModal ? '⧉ ' : '📱 ') + f.name) + '</option>';
      }).join('');
    }
    return true;
  }

  window.applyProtoLayerEdits = async function() {
    var layer = protoState.selectedLayer;
    if (!layer) return;
    var btn = document.getElementById('ppBtnApply');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving…'; }

    var props = {};
    var fillEl = document.getElementById('ppInpFill');
    if (fillEl && fillEl.value.trim() && fillEl.value.trim() !== (layer.fillHex || '')) props.fill = fillEl.value.trim();
    var strokeEl = document.getElementById('ppInpStroke');
    if (strokeEl && strokeEl.value.trim() && strokeEl.value.trim() !== (layer.strokeHex || '')) props.stroke = strokeEl.value.trim();
    var radEl = document.getElementById('ppInpRadius');
    if (radEl && radEl.value !== '') props.cornerRadius = Number(radEl.value);
    var fsEl = document.getElementById('ppInpFontSize');
    if (fsEl && fsEl.value !== '') props.fontSize = Number(fsEl.value);
    var opEl = document.getElementById('ppInpOpacity');
    if (opEl && opEl.value !== '') props.opacity = Number(opEl.value);
    var xEl = document.getElementById('ppInpX');
    if (xEl && xEl.value !== '' && Number(xEl.value) !== Math.round(layer.x || 0)) props.x = Number(xEl.value);
    var yEl = document.getElementById('ppInpY');
    if (yEl && yEl.value !== '' && Number(yEl.value) !== Math.round(layer.y || 0)) props.y = Number(yEl.value);
    var wEl = document.getElementById('ppInpW');
    if (wEl && wEl.value !== '' && Number(wEl.value) !== Math.round(layer.rw || 0)) props.width = Math.max(4, Number(wEl.value));
    var hEl = document.getElementById('ppInpH');
    if (hEl && hEl.value !== '' && Number(hEl.value) !== Math.round(layer.rh || 0)) props.height = Math.max(4, Number(hEl.value));

    var txtEl = document.getElementById('ppInpText');
    var childTextPatch = null;
    if (txtEl) {
      if (layer.type === 'TEXT') props.characters = txtEl.value;
      else if (layer.childTextId) childTextPatch = { id: layer.childTextId, characters: txtEl.value };
    }

    var actType = (document.getElementById('ppInpActionType') || {}).value || 'keep';
    var destId = Number((document.getElementById('ppInpDestId') || {}).value || 0);

    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'set',
          nodeId: layer.id,
          props: props,
          childTextPatch: childTextPatch,
          linkAction: actType,
          destId: destId
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'Failed to apply edit');
      } else {
        var keepLayerId = layer.id;
        protoState.stateBust = Date.now();                    // show the new look right away (no cached image)
        await refreshBundleFromServer();
        await loadFrameIntoPlayer(protoState.activeFrameId, false);
        var typing = window.__ppAutoApplying && document.activeElement && document.activeElement.closest && document.activeElement.closest('#ppInsBody');
        if (typing) {                                          // keep the field you're typing in; just refresh the data + selection box
          var fresh = ((protoState.frameData && protoState.frameData.layers) || []).filter(function (x) { return x.id === keepLayerId; })[0];
          if (fresh) { protoState.selectedLayer = fresh; window.__ppPendingRepick = keepLayerId; }
        } else {
          window.protoPickLayerById(keepLayerId);
        }
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
        showBezelFeedback(window.__ppAutoApplying ? '✓ Applied' : '✓ Updated & saved .figcraft');
      }
    } catch (err) {
      alert('Live edit failed: ' + err);
    } finally {
      var btn2 = document.getElementById('ppBtnApply');
      if (btn2) { btn2.disabled = false; btn2.textContent = '✓ Apply & Save Live'; }
    }
  };

  function guardSelfStudioEdit() {
    if (IS_SELF_FC) {
      showBezelFeedback('🔒 Use Master Orchestrator (:8780) to edit FigCraft Studio itself');
      if (typeof showStudioToast === 'function') showStudioToast('Use Master Orchestrator (:8780) to edit FigCraft Studio itself', 'amber');
      return true;
    }
    return false;
  }

  window.protoPlacePreset = async function(preset) {
    if (!protoState.activeFrameId || protoState.blockBusy) return;
    if (guardSelfStudioEdit()) return;
    protoState.blockBusy = true;
    renderEditInspector(protoState.selectedLayer);

    var regState = (typeof window.getFcAssetRegister === 'function') ? window.getFcAssetRegister() : null;
    var byId = {};
    var layers = (protoState.frameData && protoState.frameData.layers) || [];
    for (var i = 0; i < layers.length; i++) byId[layers[i].id] = layers[i];
    var toIdOnScreen = 0;
    if (regState && regState.toItem) {
      if (byId[regState.toItem.id] || (protoState.frameData && protoState.frameData.frame && regState.toItem.id === protoState.frameData.frame.id)) {
        toIdOnScreen = Number(regState.toItem.id);
      }
    }

    var targetId = toIdOnScreen || (protoState.selectedLayer ? protoState.selectedLayer.id : 0);
    var placeMode = toIdOnScreen ? 'inside' : protoState.placeMode;

    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'create_block',
          preset: preset,
          frameId: protoState.activeFrameId,
          targetId: targetId,
          placeMode: placeMode
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'Failed to place block');
      } else {
        await refreshBundleFromServer();
        if (data.newFrameId) {
          loadFrameIntoPlayer(Number(data.newFrameId), true);
          showBezelFeedback('✓ Created ' + (data.isModal ? 'Modal' : 'Screen') + ' — ready to edit!');
        } else {
          loadFrameIntoPlayer(protoState.activeFrameId, false);
          if (data.newNodeId) window.protoPickLayerById(Number(data.newNodeId));
          showBezelFeedback('🧱 Placed ' + preset.toUpperCase() + ' block');
        }
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
      }
    } catch (err) {
      alert('Place block failed: ' + err);
    } finally {
      protoState.blockBusy = false;
      renderEditInspector(protoState.selectedLayer);
    }
  };

  window.protoDuplicateSelected = async function() {
    var layer = protoState.selectedLayer;
    if (!layer || protoState.blockBusy) return;
    if (guardSelfStudioEdit()) return;
    protoState.blockBusy = true;
    renderEditInspector(layer);
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'duplicate',
          nodeId: layer.id,
          frameId: protoState.activeFrameId
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'Duplicate failed');
      } else {
        await refreshBundleFromServer();
        loadFrameIntoPlayer(protoState.activeFrameId, false);
        if (data.newNodeId) window.protoPickLayerById(Number(data.newNodeId));
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
        showBezelFeedback('⧉ Cloned #' + layer.id + (data.newNodeId ? (' → #' + data.newNodeId) : ''));
      }
    } catch (err) {
      alert('Duplicate failed: ' + err);
    } finally {
      protoState.blockBusy = false;
      renderEditInspector(protoState.selectedLayer);
    }
  };

  window.protoDeleteSelected = async function() {
    var layer = protoState.selectedLayer;
    if (!layer || protoState.blockBusy) return;
    if (guardSelfStudioEdit()) return;
    protoState.blockBusy = true;
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'delete',
          nodeId: layer.id,
          frameId: protoState.activeFrameId
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'Delete failed');
      } else {
        protoState.selectedLayer = null;
        await refreshBundleFromServer();
        loadFrameIntoPlayer(protoState.activeFrameId, false);
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
        showBezelFeedback('🗑 Deleted layer (↶ Undo to restore)');
      }
    } catch (err) {
      alert('Delete failed: ' + err);
    } finally {
      protoState.blockBusy = false;
      renderEditInspector(protoState.selectedLayer);
    }
  };

  window.protoReorderSelected = async function(delta) {
    var layer = protoState.selectedLayer;
    if (!layer || protoState.blockBusy) return;
    if (guardSelfStudioEdit()) return;
    protoState.blockBusy = true;
    try {
      var keepId = layer.id;
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'reorder',
          nodeId: keepId,
          frameId: protoState.activeFrameId,
          delta: delta
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        await refreshBundleFromServer();
        loadFrameIntoPlayer(protoState.activeFrameId, false);
        window.protoPickLayerById(keepId);
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
        showBezelFeedback(delta < 0 ? '↑ Moved earlier in stack' : '↓ Moved later in stack');
      }
    } finally {
      protoState.blockBusy = false;
      renderEditInspector(protoState.selectedLayer);
    }
  };

  window.protoNudgeOrMoveLayer = async function(nodeId, xyProps, toastMsg) {
    if (!nodeId || protoState.blockBusy) return;
    if (guardSelfStudioEdit()) return;
    protoState.blockBusy = true;
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'set',
          nodeId: nodeId,
          props: xyProps,
          linkAction: 'keep'
        })
      });
      var data = await res.json();
      if (data && data.ok) {
        await refreshBundleFromServer();
        loadFrameIntoPlayer(protoState.activeFrameId, false);
        window.protoPickLayerById(nodeId);
        if (typeof lastPngKey !== 'undefined') lastPngKey = '';
        if (typeof pollState === 'function') pollState(true);
        if (toastMsg) showBezelFeedback(toastMsg);
      }
    } finally {
      protoState.blockBusy = false;
      renderEditInspector(protoState.selectedLayer);
    }
  };

  window.protoStepNudge = function(dx, dy, ev) {
    var layer = protoState.selectedLayer;
    if (!layer || layer.parentLayout) return;
    var mult = (ev && ev.shiftKey) ? 3 : 1;
    var nx = Math.round((layer.x || 0) + dx * mult);
    var ny = Math.round((layer.y || 0) + dy * mult);
    window.protoNudgeOrMoveLayer(layer.id, { x: nx, y: ny }, 'Moved → (' + nx + ', ' + ny + ')');
  };

  window.hideSelectedProtoLayer = async function() {
    if (!protoState.selectedLayer) return;
    await fetch(PROXY_BASE + '/api/proto/mutate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: 'set', nodeId: protoState.selectedLayer.id, props: { visible: false }, linkAction: 'keep' })
    });
    await refreshBundleFromServer();
    loadFrameIntoPlayer(protoState.activeFrameId, false);
    if (typeof lastPngKey !== 'undefined') lastPngKey = '';
    if (typeof pollState === 'function') pollState(true);
  };

  window.protoUndoRedo = async function(op) {
    await fetch(PROXY_BASE + '/api/proto/mutate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ appId: CUR_APP, studioPort: CUR_PORT, op: op })
    });
    if (op === 'save') {
      showBezelFeedback('💾 Saved .figcraft archive');
      return;
    }
    protoState.stateBust = Date.now();          // the doc changed: never reuse the cached screen image
    showBezelFeedback(op === 'undo' ? '↶ Undo' : '↷ Redo');
    await refreshBundleFromServer();
    await loadFrameIntoPlayer(protoState.activeFrameId, false);
    if (protoState.selectedLayer && typeof window.protoPickLayerById === 'function') {
      var still = ((protoState.frameData && protoState.frameData.layers) || []).some(function (x) { return x.id === protoState.selectedLayer.id; });
      if (still) window.protoPickLayerById(protoState.selectedLayer.id); else selectEditLayer(null);
    }
    if (typeof lastPngKey !== 'undefined') lastPngKey = '';
    if (typeof pollState === 'function') pollState(true);
  };

  window.closeProtoGeminiMenu = function() {
    var gm = document.getElementById('ppTopGemMenu');
    if (gm) gm.classList.remove('open');
  };

  window.toggleProtoGeminiMenu = function(ev) {
    if (ev) { ev.preventDefault(); ev.stopPropagation(); }
    if (IS_SELF_FC) {
      if (typeof showStudioToast === 'function') showStudioToast('Use Master Orchestrator (:8780) to edit FigCraft Studio itself', 'amber');
      return;
    }
    var gm = document.getElementById('ppTopGemMenu');
    if (gm) gm.classList.toggle('open');
  };

  document.addEventListener('click', function(ev) {
    if (ev.target && ev.target.closest && ev.target.closest('#ppTopGemWrap')) return;
    window.closeProtoGeminiMenu();
  });

  if (window.visualViewport && !window.__fcProtoVvBoundV14) {
    window.__fcProtoVvBoundV14 = true;
    var syncProtoVvKeyboard = function() {
      if (!document.body.classList.contains('proto-play-open')) {
        document.documentElement.style.setProperty('--fc-vv-kb', '0px');
        return;
      }
      var vv = window.visualViewport;
      var kb = Math.max(0, Math.round(window.innerHeight - (vv.height + vv.offsetTop)));
      document.documentElement.style.setProperty('--fc-vv-kb', (kb > 40 ? kb : 0) + 'px');
    };
    window.visualViewport.addEventListener('resize', syncProtoVvKeyboard);
    window.visualViewport.addEventListener('scroll', syncProtoVvKeyboard);
  }

  window.protoAskGemini = async function(branchMode) {
    window.closeProtoGeminiMenu();
    var resolvedMode = (branchMode === 'app') ? 'app' : 'wireframe';
    if (typeof window.setGemBranchMode === 'function') {
      window.setGemBranchMode(resolvedMode, false);
    }
    var targetId = (protoState.selectedLayer && protoState.selectedLayer.id) || protoState.activeFrameId;
    if (targetId) {
      try {
        await fetch('/api/select-node?id=' + encodeURIComponent(targetId), { method: 'POST' });
        if (typeof pollState === 'function') await pollState(true);
      } catch (_) {}
    }
    if (typeof openGeminiWithContext === 'function') openGeminiWithContext(true, resolvedMode);
    else if (typeof toggleGeminiDrawer === 'function') toggleGeminiDrawer(true);
  };

  var origSyncGem2 = window.syncGemRunStatusUi;
  var wasRunningGem = false;
  if (typeof origSyncGem2 === 'function' && !window.__wrappedProtoGemRefreshV14) {
    window.__wrappedProtoGemRefreshV12 = true;
    window.__wrappedProtoGemRefreshV13 = true;
    window.__wrappedProtoGemRefreshV14 = true;
    window.syncGemRunStatusUi = function() {
      var nowRun = (typeof gemLiveRun !== 'undefined') && Boolean(gemLiveRun);
      origSyncGem2();
      if (wasRunningGem && !nowRun && protoState.open && protoState.activeFrameId) {
        setTimeout(async function() {
          await refreshBundleFromServer();
          loadFrameIntoPlayer(protoState.activeFrameId, false);
        }, 450);
      }
      wasRunningGem = nowRun;
    };
  }

  window.openProtoPlayer = async function(explicitFrameId) {
    if (typeof closeDropdowns === 'function') closeDropdowns();
    window.closeProtoGeminiMenu();
    protoState.open = true;
    protoState.history = [];
    document.body.classList.add('proto-play-open');
    document.getElementById('protoPlayOverlay').classList.add('open');
    applyProtoHeaderFold();

    var ok = await refreshBundleFromServer();
    if (!ok || !protoState.manifestFrames.length) {
      alert('No prototype frames found in this studio.');
      window.closeProtoPlayer();
      return;
    }
    var startId = explicitFrameId || findStartingFrameId(protoState.manifestFrames);
    protoState.startFrameId = startId;
    loadFrameIntoPlayer(startId, false);
  };

  window.closeProtoPlayer = function() {
    window.closeProtoGeminiMenu();
    protoState.open = false;
    document.body.classList.remove('proto-play-open');
    document.documentElement.style.setProperty('--fc-vv-kb', '0px');
    document.getElementById('protoPlayOverlay').classList.remove('open');
  };

  // Ctrl/Cmd+Z undo · Ctrl/Cmd+Shift+Z or Ctrl+Y redo. Capture phase on window so the Studio's own shortcut can't run too.
  window.addEventListener('keydown', function(ev) {
    if (!protoState.open || ev.altKey || !(ev.ctrlKey || ev.metaKey)) return;
    var k = String(ev.key || '').toLowerCase(); if (k !== 'z' && k !== 'y') return;
    var tg = ev.target && ev.target.tagName ? ev.target.tagName.toUpperCase() : '';
    if (tg === 'INPUT' || tg === 'TEXTAREA' || tg === 'SELECT' || (ev.target && ev.target.isContentEditable)) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    if (ev.repeat || window.__ppUndoBusy) return;
    window.__ppUndoBusy = true;
    Promise.resolve(window.protoUndoRedo((k === 'y' || ev.shiftKey) ? 'redo' : 'undo')).catch(function () {}).then(function () { window.__ppUndoBusy = false; });
  }, true);

  window.addEventListener('keydown', function(ev) {
    if (!protoState.open) return;
    var tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toUpperCase() : '';
    var inField = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (ev.target && ev.target.isContentEditable));
    if (protoState.mode === 'edit' && !inField) {
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === 'd' || ev.key === 'D') && protoState.selectedLayer) {
        ev.preventDefault();
        window.protoDuplicateSelected();
        return;
      }
      if ((ev.key === 'Delete' || ev.key === 'Backspace') && protoState.selectedLayer) {
        ev.preventDefault();
        window.protoDeleteSelected();
        return;
      }
      if (protoState.selectedLayer && ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].indexOf(ev.key) !== -1) {
        ev.preventDefault();
        var selL = protoState.selectedLayer;
        if (selL.parentLayout) {
          var d = (ev.key === 'ArrowUp' || ev.key === 'ArrowLeft') ? -1 : 1;
          window.protoReorderSelected(d);
        } else {
          var step = ev.shiftKey ? 30 : 10;
          var dx = ev.key === 'ArrowLeft' ? -step : (ev.key === 'ArrowRight' ? step : 0);
          var dy = ev.key === 'ArrowUp' ? -step : (ev.key === 'ArrowDown' ? step : 0);
          window.protoNudgeOrMoveLayer(selL.id, { x: Math.round((selL.x || 0) + dx), y: Math.round((selL.y || 0) + dy) }, 'Nudged layer');
        }
        return;
      }
    }
    if (ev.key === 'Escape') {
      var gm = document.getElementById('ppTopGemMenu');
      if (gm && gm.classList.contains('open')) {
        ev.preventDefault();
        gm.classList.remove('open');
        return;
      }
      var gd = document.getElementById('geminiDrawer');
      if (gd && !gd.classList.contains('collapsed')) {
        ev.preventDefault();
        if (typeof window.toggleGeminiDrawer === 'function') window.toggleGeminiDrawer(false);
        else gd.classList.add('collapsed');
        return;
      }
      if (protoState.mode === 'edit' && protoState.selectedLayer) {
        ev.preventDefault();
        // Esc steps up to the containing layer; at the top it clears the selection
        var parentEsc = (protoState.frameData && protoState.frameData.layers || []).filter(function(x) { return x.id === protoState.selectedLayer.parentId; })[0];
        selectEditLayer(parentEsc || null);
        return;
      }
      if (protoState.overlayFrameId) {
        ev.preventDefault();
        window.protoCloseOverlay();
      } else {
        ev.preventDefault();
        window.closeProtoPlayer();
      }
    }
  });

  // --- Native AI Asset Generator Modal (Imagen / Google AI Ultra -> .figcraft + Codebase) ---
  var aiAssetState = {
    open: false,
    surface: 'canvas',
    preset: 'icon',
    prompt: '',
    assetName: '',
    placeInFigcraft: true,
    applyAsFill: false,
    syncToCode: true,
    busy: false,
    showKeyBox: false,
    engineStatus: null,
    lastResult: null
  };

  function getAppCodebaseFolderHint() {
    if (CUR_APP === 'expo-ui') return 'assets/generated/<slug>.png';
    if (CUR_APP === 'flashcards') return 'static/generated/<slug>.png';
    return 'app/src/main/res/drawable-nodpi/<slug>.png';
  }

  function ensureFcAiAssetModal() {
    var el = document.getElementById('fcAiAssetModal');
    if (el) return el;
    el = document.createElement('div');
    el.id = 'fcAiAssetModal';
    el.addEventListener('click', function(e) {
      if (e.target === el && !aiAssetState.busy) {
        aiAssetState.open = false;
        el.classList.remove('open');
      }
    });
    document.body.appendChild(el);
    return el;
  }

  async function refreshAiEngineStatus() {
    try {
      var r = await fetch(PROXY_BASE + '/api/proto/ai-asset-status?appId=' + encodeURIComponent(CUR_APP) + '&studioPort=' + CUR_PORT);
      var d = await r.json();
      if (d && d.ok) {
        aiAssetState.engineStatus = d;
        if (aiAssetState.open) renderFcAiAssetModal();
      }
    } catch (_) {}
  }

  function resolveAiTargetInfo() {
    if (aiAssetState.surface === 'proto') {
      var fid = Number(protoState.activeFrameId || 0);
      var lyr = protoState.selectedLayer;
      return {
        frameId: fid,
        isolateRootId: 0,
        targetId: lyr ? Number(lyr.id) : 0,
        targetName: lyr ? cleanActionLabel(lyr.name) : '',
        placeMode: protoState.placeMode || 'auto',
        freeDrag: false
      };
    }
    var ctx = resolveCanvasPlacementContext();
    var sel = getStudioSelNode();
    var iso = getStudioIsoRoot();
    var hasChildSel = Boolean(sel && (!iso || sel.id !== iso.id) && sel.id !== ctx.frameId);
    return {
      frameId: Number(ctx.frameId || 0),
      isolateRootId: Number(ctx.isolateRootId || 0),
      targetId: hasChildSel ? Number(sel.id) : Number(ctx.targetId || 0),
      targetName: hasChildSel ? cleanActionLabel(sel.name || ('#' + sel.id)) : '',
      placeMode: ctx.placeMode || 'auto',
      freeDrag: Boolean(canvasBlkState.freeDrag)
    };
  }

  function renderFcAiAssetModal() {
    var el = ensureFcAiAssetModal();
    el.classList.toggle('open', aiAssetState.open);
    if (!aiAssetState.open) return;

    var tinfo = resolveAiTargetInfo();
    var eng = aiAssetState.engineStatus;
    var engLbl = eng ? eng.engineLabel : '✦ Google AI Ultra Native';
    var dis = aiAssetState.busy ? ' disabled' : '';

    var presets = [
      { k: 'icon', title: '❖ App / UI Icon', sub: '1:1 · 512×512 PNG' },
      { k: 'backdrop', title: '📺 TV / Hero Backdrop', sub: '16:9 · 1280×720 PNG' },
      { k: 'hero', title: '🖼 Card Illustration', sub: '4:3 · 1024×768 PNG' },
      { k: 'poster', title: '📱 Poster / Splash', sub: '9:16 · 720×1280 PNG' }
    ];

    var presetBtns = presets.map(function(p) {
      return '<button type="button" class="fca-preset-btn' + (aiAssetState.preset === p.k ? ' active' : '') + '"' + dis +
        ' onclick="window.setFcAiPreset(\'' + p.k + '\')">' +
        '<span>' + p.title + '</span>' +
        '<span style="font-size:10px;color:#94a3b8;font-weight:500;font-family:monospace;">' + p.sub + '</span>' +
      '</button>';
    }).join('');

    var resHtml = '';
    if (aiAssetState.lastResult) {
      var lr = aiAssetState.lastResult;
      var cb = lr.codebase || {};
      resHtml = '<div style="background:rgba(16,185,129,0.10);border:1px solid rgba(52,211,153,0.42);border-radius:11px;padding:10px;display:flex;gap:10px;align-items:center;">' +
        '<img src="' + esc(lr.previewUrl) + '" style="width:58px;height:58px;object-fit:cover;border-radius:9px;border:1px solid rgba(255,255,255,0.16);flex-shrink:0;" alt="AI Asset"/>' +
        '<div style="min-width:0;flex:1;display:flex;flex-direction:column;gap:3px;">' +
          '<div style="font-size:12px;font-weight:800;color:#6ee7b7;">✓ Dropped ' + esc(lr.slug) + '.png</div>' +
          (cb.synced
            ? '<div style="font-size:10.5px;color:#cbd5e1;font-family:monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + esc(cb.codePath) + '">' + esc(cb.codeRef) + '</div>'
            : '<div style="font-size:10.5px;color:#94a3b8;">Saved to FigCraft Studio assets</div>') +
          '<div style="display:flex;gap:6px;margin-top:2px;">' +
            (cb.codeRef ? '<button type="button" class="pp-btn" style="height:22px;font-size:10.5px;padding:0 7px;" onclick="navigator.clipboard&&navigator.clipboard.writeText(' + JSON.stringify(cb.codeRef) + ')">📋 Copy Ref</button>' : '') +
            '<span style="font-size:10px;color:#94a3b8;font-family:monospace;align-self:center;">' + esc(lr.engineUsed || '') + '</span>' +
          '</div>' +
        '</div>' +
      '</div>';
    }

    el.innerHTML =
      '<div class="fca-card">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">' +
          '<div>' +
            '<div style="font-size:14px;font-weight:800;color:#f5f3ff;">✦ Native AI Asset Generator</div>' +
            '<div style="font-size:11px;color:#94a3b8;margin-top:2px;">Simultaneous drop → Live <code>.figcraft</code> + <code>' + esc(CUR_APP) + '</code> codebase</div>' +
          '</div>' +
          '<button type="button" class="pp-desel-btn" style="height:26px;padding:0 8px;"' + dis + ' onclick="window.closeFcAiAssetModal()">✕</button>' +
        '</div>' +

        '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;background:rgba(139,92,246,0.10);border:1px solid rgba(167,139,250,0.28);border-radius:9px;padding:6px 9px;">' +
          '<span style="font-size:11px;color:#ddd6fe;font-weight:700;">' + esc(engLbl) + '</span>' +
          '<button type="button" class="pp-btn" style="height:22px;font-size:10.5px;padding:0 7px;" onclick="window.toggleFcAiKeyBox()">⚙ $40 API Key</button>' +
        '</div>' +

        (aiAssetState.showKeyBox ? (
          '<div style="background:rgba(15,23,42,0.85);border:1px solid rgba(56,189,248,0.35);border-radius:9px;padding:8px;display:flex;flex-direction:column;gap:6px;">' +
            '<div style="font-size:10.5px;color:#bae6fd;line-height:1.35;">Optional: Paste your Google AI Studio <code>GEMINI_API_KEY</code> ($40/mo Ultra credits) for ~3s direct Imagen 4 REST calls. Leave empty to use zero-setup Google AI Ultra Native!</div>' +
            '<div style="display:flex;gap:6px;">' +
              '<input type="password" id="fcaApiKeyInp" class="fca-inp" placeholder="AIzaSy... (or leave empty for Ultra Native)" />' +
              '<button type="button" class="pp-apply-btn" style="height:32px;padding:0 10px;font-size:11px;white-space:nowrap;" onclick="window.saveFcAiApiKey()">Save Key</button>' +
            '</div>' +
          '</div>'
        ) : '') +

        '<div class="fca-preset-grid">' + presetBtns + '</div>' +

        '<div>' +
          '<div style="font-size:11px;font-weight:700;color:#cbd5e1;margin-bottom:4px;">Visual Prompt</div>' +
          '<textarea id="fcaPromptInp" class="fca-ta" placeholder="e.g. Glowing hextech arcane shield emblem on obsidian glass, neon cyan &amp; gold accents..."' + dis + ' oninput="window.syncFcAiInputs()">' + esc(aiAssetState.prompt) + '</textarea>' +
        '</div>' +

        '<div>' +
          '<div style="font-size:11px;font-weight:700;color:#cbd5e1;margin-bottom:4px;">Asset Resource Slug <span style="font-weight:400;color:#64748b;">(optional · auto-named if blank)</span></div>' +
          '<input type="text" id="fcaSlugInp" class="fca-inp" value="' + esc(aiAssetState.assetName) + '" placeholder="e.g. ic_hextech_hero_shield"' + dis + ' oninput="window.syncFcAiInputs()" />' +
        '</div>' +

        '<div style="display:flex;flex-direction:column;gap:6px;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);border-radius:10px;padding:9px 10px;">' +
          '<label class="fca-chk">' +
            '<input type="checkbox" id="fcaChkPlace"' + (aiAssetState.placeInFigcraft ? ' checked' : '') + dis + ' onchange="window.syncFcAiChecks()" />' +
            '<span>Drop onto Live <code>.figcraft</code> Screen ' + (tinfo.frameId ? '<span style="color:#6ee7b7;font-family:monospace;">(Frame #' + tinfo.frameId + ')</span>' : '<span style="color:#fbbf24;">(Select a screen first to place on canvas)</span>') + '</span>' +
          '</label>' +
          (tinfo.targetName ? (
            '<label class="fca-chk" style="padding-left:18px;">' +
              '<input type="checkbox" id="fcaChkFill"' + (aiAssetState.applyAsFill ? ' checked' : '') + dis + ' onchange="window.syncFcAiChecks()" />' +
              '<span>🎨 Paint as Image Fill onto selected <b>' + esc(tinfo.targetName) + '</b></span>' +
            '</label>'
          ) : '') +
          '<label class="fca-chk">' +
            '<input type="checkbox" id="fcaChkCode"' + (aiAssetState.syncToCode ? ' checked' : '') + dis + ' onchange="window.syncFcAiChecks()" />' +
            '<span>Save PNG into <code>' + esc(getAppCodebaseFolderHint()) + '</code></span>' +
          '</label>' +
        '</div>' +

        resHtml +

        '<button type="button" class="fca-gen-cta"' + dis + ' onclick="window.runFcAiAssetGenerate()">' +
          (aiAssetState.busy ? '✦ Generating via Google AI Ultra (4–12s)…' : '✦ Generate &amp; Drop Asset Now') +
        '</button>' +
      '</div>';
  }

  window.openFcAiAssetModal = function(surface) {
    if (IS_SELF_FC) {
      if (typeof showStudioToast === 'function') showStudioToast('Use Master Orchestrator (:8780) to edit FigCraft Studio itself', 'amber');
      return;
    }
    aiAssetState.surface = surface || 'canvas';
    aiAssetState.open = true;
    renderFcAiAssetModal();
    refreshAiEngineStatus();
    setTimeout(function() {
      var inp = document.getElementById('fcaPromptInp');
      if (inp) inp.focus();
    }, 40);
  };

  window.closeFcAiAssetModal = function() {
    if (aiAssetState.busy) return;
    aiAssetState.open = false;
    renderFcAiAssetModal();
  };

  window.setFcAiPreset = function(k) {
    aiAssetState.preset = k;
    renderFcAiAssetModal();
  };

  window.toggleFcAiKeyBox = function() {
    aiAssetState.showKeyBox = !aiAssetState.showKeyBox;
    renderFcAiAssetModal();
  };

  window.syncFcAiInputs = function() {
    var p = document.getElementById('fcaPromptInp');
    var s = document.getElementById('fcaSlugInp');
    if (p) aiAssetState.prompt = p.value;
    if (s) aiAssetState.assetName = s.value;
  };

  window.syncFcAiChecks = function() {
    var cp = document.getElementById('fcaChkPlace');
    var cf = document.getElementById('fcaChkFill');
    var cc = document.getElementById('fcaChkCode');
    if (cp) aiAssetState.placeInFigcraft = cp.checked;
    if (cf) aiAssetState.applyAsFill = cf.checked;
    if (cc) aiAssetState.syncToCode = cc.checked;
  };

  window.saveFcAiApiKey = async function() {
    var inp = document.getElementById('fcaApiKeyInp');
    var val = inp ? inp.value.trim() : '';
    try {
      var r = await fetch(PROXY_BASE + '/api/proto/ai-asset-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ apiKey: val })
      });
      var d = await r.json();
      if (d && d.ok) {
        aiAssetState.engineStatus = d;
        aiAssetState.showKeyBox = false;
        renderFcAiAssetModal();
        if (typeof showStudioToast === 'function') showStudioToast(d.hasApiKey ? '⚡ Saved Imagen API key' : '✦ Switched to Google AI Ultra Native', 'success');
      }
    } catch (e) {
      alert('Failed to save API key: ' + e);
    }
  };

  window.runFcAiAssetGenerate = async function() {
    if (aiAssetState.busy || IS_SELF_FC) return;
    window.syncFcAiInputs();
    window.syncFcAiChecks();
    if (!aiAssetState.prompt.trim()) {
      alert('Describe the icon, backdrop, or illustration you want to generate.');
      return;
    }
    var tinfo = resolveAiTargetInfo();
    aiAssetState.busy = true;
    renderFcAiAssetModal();
    try {
      var res = await fetch(PROXY_BASE + '/api/proto/mutate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appId: CUR_APP,
          studioPort: CUR_PORT,
          op: 'generate_asset',
          preset: aiAssetState.preset,
          prompt: aiAssetState.prompt.trim(),
          assetName: aiAssetState.assetName.trim(),
          placeInFigcraft: Boolean(aiAssetState.placeInFigcraft && tinfo.frameId > 0),
          applyAsFill: Boolean(aiAssetState.applyAsFill && tinfo.targetId > 0),
          syncToCode: Boolean(aiAssetState.syncToCode),
          frameId: tinfo.frameId,
          isolateRootId: tinfo.isolateRootId,
          targetId: tinfo.targetId,
          placeMode: tinfo.placeMode,
          freeDrag: tinfo.freeDrag
        })
      });
      var data = await res.json();
      if (!data || !data.ok) {
        alert((data && data.error) ? data.error : 'AI asset generation failed');
        return;
      }
      aiAssetState.lastResult = data.asset || null;
      if (aiAssetState.surface === 'proto' && data.placedInFigcraft) {
        await refreshBundleFromServer();
        if (protoState.activeFrameId) loadFrameIntoPlayer(protoState.activeFrameId, false);
        if (data.newNodeId) window.protoPickLayerById(Number(data.newNodeId));
        showBezelFeedback('✦ Dropped AI ' + aiAssetState.preset.toUpperCase() + ' + synced PNG!');
      } else if (data.placedInFigcraft) {
        await syncStudioAfterCanvasMutate(data, Number(data.newNodeId || 0));
        if (typeof showStudioToast === 'function') {
          showStudioToast('✦ Dropped ' + (data.asset ? data.asset.slug : 'AI asset') + ' onto canvas & codebase!', 'success');
        }
      } else if (typeof showStudioToast === 'function') {
        showStudioToast('✦ Saved ' + (data.asset ? data.asset.slug : 'AI asset') + '.png to codebase!', 'success');
      }
    } catch (err) {
      alert('AI asset generation failed: ' + err);
    } finally {
      aiAssetState.busy = false;
      renderFcAiAssetModal();
    }
  };
})();
"""


def _hex_rgb_lum_sat(hex_color: str) -> tuple[float, float]:
    h = (hex_color or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) < 6:
        return 0.06, 0.0
    try:
        r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    except Exception:
        return 0.06, 0.0
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mx, mn = max(r, g, b), min(r, g, b)
    sat = 0.0 if mx == 0 else (mx - mn) / mx
    return lum, sat


def _derive_screen_palette(frame_node: dict) -> dict:
    bg = _first_paint_hex(frame_node.get("fills")) or "#090B10"
    bg_lum, _ = _hex_rgb_lum_sat(bg)
    is_light = bg_lum > 0.55

    found_accent = ""

    def _scan_accent(cur: dict) -> None:
        nonlocal found_accent
        if found_accent or cur.get("visible") is False:
            return
        for c_hex in (_first_paint_hex(cur.get("fills")), _first_paint_hex(cur.get("strokes"))):
            if not c_hex:
                continue
            lum, sat = _hex_rgb_lum_sat(c_hex)
            if sat >= 0.42 and 0.14 <= lum <= 0.86:
                found_accent = c_hex
                return
        for ch in (cur.get("children") or []):
            _scan_accent(ch)

    for top_ch in (frame_node.get("children") or []):
        _scan_accent(top_ch)

    if is_light:
        accent = found_accent or "#2563EB"
        ac_lum, _ = _hex_rgb_lum_sat(accent)
        return {
            "bg": bg,
            "card": "#FFFFFF",
            "panel": "#F1F5F9",
            "border": "#CBD5E1",
            "text": "#0F172A",
            "muted": "#475569",
            "accent": accent,
            "btnText": "#081018" if ac_lum > 0.62 else "#FFFFFF",
        }

    accent = found_accent or "#38BDF8"
    ac_lum, _ = _hex_rgb_lum_sat(accent)
    return {
        "bg": bg,
        "card": "#141B29",
        "panel": "#0F172A",
        "border": "#26334D",
        "text": "#F8FAFC",
        "muted": "#94A3B8",
        "accent": accent,
        "btnText": "#061019" if ac_lum > 0.50 else "#FFFFFF",
    }


def _index_frame_tree(root: dict) -> tuple[dict[int, dict], dict[int, int], dict[int, int]]:
    node_map: dict[int, dict] = {}
    parent_map: dict[int, int] = {}
    idx_map: dict[int, int] = {}

    def _rec(cur: dict, pid: int, cidx: int) -> None:
        nid = int(cur["id"])
        node_map[nid] = cur
        if pid:
            parent_map[nid] = pid
            idx_map[nid] = cidx
        for i, ch in enumerate(cur.get("children") or []):
            _rec(ch, nid, i)

    _rec(root, 0, 0)
    return node_map, parent_map, idx_map


def _extract_batch_alias_id(commands: list[dict], batch_res, alias: str) -> int:
    if isinstance(batch_res, list):
        for cmd, item in zip(commands, batch_res):
            if cmd.get("as") == alias and isinstance(item, dict) and item.get("id"):
                return int(item["id"])
    return 0


_STUDIO_TREE_FIELDS = [
    "name", "type", "visible", "x", "y", "width", "height",
    "absoluteBounds", "fills", "strokes", "strokeWeight", "strokeAlign", "effects",
    "cornerRadius", "opacity", "characters", "fontSize", "layout", "sizing",
    "absolute", "clip", "interactions", "codeLinks",
]


def _fetch_container_snapshot(mcp_port: int, doc_id: int, container_id: int) -> dict | None:
    if container_id <= 0:
        return None
    try:
        snap = _mcp_call_json(
            mcp_port,
            "get_node",
            {"document": doc_id, "id": container_id, "depth": 10, "fields": _STUDIO_TREE_FIELDS},
        )
        if isinstance(snap, dict) and snap.get("id"):
            return snap
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Workbench sandbox: edit COPIES of components on a hidden "Workbench" page, then sync back in place.
# ---------------------------------------------------------------------------
_WB_PAGE_NAME = "Workbench"
_WB_FIELDS = [
    "name", "type", "visible", "x", "y", "width", "height", "absoluteBounds", "fills", "strokes", "strokeWeight",
    "strokeAlign", "effects", "cornerRadius", "opacity", "characters", "fontSize", "layout", "sizing", "clip",
    "fontFamily", "fontStyle", "textAlign", "lineHeight", "letterSpacing", "rotation", "blend",
]


def _wb_run(mcp_port: int, doc_id: int, command: str, params: dict | None = None):
    return _mcp_call_json(mcp_port, "run_command", {"document": doc_id, "command": command, "params": params or {}})


def _wb_scratch_ids(cfg: dict) -> set[int]:
    """Layers that live inside the Workbench itself: copies and their children, captions, the section and its title."""
    st = _load_or_init_app_sync_state(cfg)
    out: set[int] = set()
    for ent in (st.get("workbenchSandboxes") or {}).values():
        for v in ((ent or {}).get("map") or {}).values():
            try:
                out.add(int(v))
            except Exception:
                pass
        if (ent or {}).get("captionId"):
            out.add(int(ent["captionId"]))
    for k in ("id", "titleId"):
        v = (st.get("workbenchSection") or {}).get(k)
        if v:
            out.add(int(v))
    out.update(int(k) for k in (st.get("workbenchSandboxes") or {}))
    out.update(int(k) for k in (st.get("workbenchCreations") or {}))
    return out


def _wb_creations(cfg: dict) -> dict:
    """Layers you DREW in the Workbench at its top level (not inside a copy): {id: {name, kind, createdAt, staged, syncedTo}}."""
    st = _load_or_init_app_sync_state(cfg)
    c = st.get("workbenchCreations")
    return c if isinstance(c, dict) else {}


def _wb_save_creations(cfg: dict, c: dict) -> None:
    st = _load_or_init_app_sync_state(cfg)
    st["workbenchCreations"] = c
    _save_app_sync_state(cfg, st)


def _wb_sandboxes(cfg: dict) -> dict:
    st = _load_or_init_app_sync_state(cfg)
    sb = st.get("workbenchSandboxes")
    return sb if isinstance(sb, dict) else {}


def _wb_save_sandboxes(cfg: dict, sb: dict) -> None:
    st = _load_or_init_app_sync_state(cfg)
    # A copy that goes away takes its original off the Workbench list too (otherwise the Workbench
    # count keeps counting items you already deleted).
    try:
        old = st.get("workbenchSandboxes") or {}
        gone = {int((v or {}).get("origRoot") or 0) for k, v in old.items() if k not in (sb or {})}
        kept = {int((v or {}).get("origRoot") or 0) for v in (sb or {}).values()}
        gone -= kept
        gone.discard(0)
        if gone:
            st["workbenchItems"] = [int(x) for x in (st.get("workbenchItems") or []) if int(x) not in gone]
    except Exception:
        pass
    st["workbenchSandboxes"] = sb
    _save_app_sync_state(cfg, st)


def _wb_get_tree(mcp_port: int, doc_id: int, nid: int):
    try:
        t = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": int(nid), "depth": 24, "fields": _WB_FIELDS})
        return t if isinstance(t, dict) and t.get("id") else None
    except Exception:
        return None


def _wb_index(root: dict | None) -> tuple[dict[int, dict], dict[int, int], dict[int, int]]:
    if not root:
        return {}, {}, {}
    return _index_frame_tree(root)


def _wb_set_props(node: dict, is_root: bool) -> dict:
    """node.set props that mirror a copy's state (only what the engine reads back symmetrically)."""
    props: dict = {}
    for k in ("name", "visible", "opacity", "cornerRadius", "fills", "strokes", "strokeWeight", "strokeAlign", "effects", "clip",
              "characters", "fontSize", "fontFamily", "fontStyle", "textAlign", "lineHeight", "letterSpacing", "rotation", "blend"):
        if k in node and node[k] is not None:
            props[k] = node[k]
    sz = node.get("sizing") if isinstance(node.get("sizing"), dict) else {}
    if sz.get("horizontal") in ("fixed", "hug", "fill"):
        props["sizingH"] = sz["horizontal"]
    if sz.get("vertical") in ("fixed", "hug", "fill"):
        props["sizingV"] = sz["vertical"]
    if sz.get("horizontal") == "fixed" or is_root or not sz:
        if node.get("width") is not None:
            props["width"] = node["width"]
    if sz.get("vertical") == "fixed" or is_root or not sz:
        if node.get("height") is not None:
            props["height"] = node["height"]
    lay = node.get("layout") if isinstance(node.get("layout"), dict) else None
    if lay and lay.get("mode") in ("horizontal", "vertical"):
        props["layout"] = lay["mode"]
        for lk in ("gap", "padding", "mainAlign", "crossAlign"):
            if lay.get(lk) is not None:
                props[lk] = lay[lk]
    return props


_WB_CMD_ALLOW = {"align.", "arrange.", "layout.", "fill.", "stroke.", "effect.", "text.", "shape.", "vector.", "transform.", "bool.", "object.", "edit.", "style.", "instance.", "component.", "image.", "node.", "export."}
_WB_LOCK = threading.RLock()
_WB_PAD = 60.0
_WB_TITLE_H = 150.0
_WB_CAP_H = 50.0
_WB_GAP = 120.0
_WB_SECTION_NAME = "WORKBENCH"
_WB_TITLE_TEXT = "WORKBENCH  ·  scratch copies — nothing here is live until you press Sync"


def _wb_workspace_origin(mcp_port: int, doc_id: int, exclude_ids: set[int]) -> tuple[float, float]:
    """(x_right_of_real_content, y_top) on the current page, ignoring the Workbench section itself."""
    insp = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 1, "fields": ["absoluteBounds"]})
    cur = insp.get("currentPage") if isinstance(insp, dict) else None
    pages = (insp.get("pages") or []) if isinstance(insp, dict) else []
    pg = next((p for p in pages if p.get("id") == cur), (pages or [{}])[0])
    real_right, top = None, None
    for ch in (pg.get("children") or []):
        ab = ch.get("absoluteBounds") or {}
        if not ab or int(ch.get("id") or 0) in exclude_ids:
            continue
        r = float(ab.get("x", 0)) + float(ab.get("width", 0))
        t = float(ab.get("y", 0))
        real_right = r if real_right is None else max(real_right, r)
        top = t if top is None else min(top, t)
    return (real_right or 0.0), (top or 0.0)


def _wb_section_state(cfg: dict) -> dict:
    st = _load_or_init_app_sync_state(cfg)
    sec = st.get("workbenchSection")
    return sec if isinstance(sec, dict) else {}


def _wb_save_section(cfg: dict, sec: dict | None) -> None:
    st = _load_or_init_app_sync_state(cfg)
    if sec:
        st["workbenchSection"] = sec
    else:
        st.pop("workbenchSection", None)
    _save_app_sync_state(cfg, st)


def _wb_ensure_section(mcp_port: int, doc_id: int, cfg: dict) -> int:
    """The labelled WORKBENCH section out in empty space (created once, kept)."""
    sec = _wb_section_state(cfg)
    sid = int(sec.get("id") or 0)
    if sid:
        t = _wb_get_tree_shallow(mcp_port, doc_id, sid)
        if t and str(t.get("type", "")).upper() == "SECTION":
            return sid
    sb_ids = {int(k) for k in _wb_sandboxes(cfg)}
    real_right, top = _wb_workspace_origin(mcp_port, doc_id, sb_ids)
    if real_right <= 0.0:
        # Empty page (e.g. a new blank document): nothing to sit beside, so start the Workbench at the origin.
        real_right, top = -800.0, 0.0
    res = _mcp_call_json(mcp_port, "batch", {
        "document": doc_id, "label": "Workbench: create section",
        "commands": [
            {"command": "node.create", "as": "sec", "params": {"type": "section", "name": _WB_SECTION_NAME, "x": round(real_right + 800.0, 1), "y": round(top, 1),
                                                           "width": 1200, "height": 700, "select": False, "props": {"fill": "#16132b"}}},
        ],
    })
    if not isinstance(res, list) or len(res) < 1:
        raise RuntimeError("could not create the Workbench section")
    sid = int(res[0]["id"])
    _wb_save_section(cfg, {"id": sid, "titleId": 0})
    try:
        _mark_nodes_synced_to_app(cfg, [sid])
    except Exception:
        pass
    return sid


def _wb_get_tree_shallow(mcp_port: int, doc_id: int, nid: int):
    try:
        t = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": int(nid), "depth": 0, "fields": ["name", "type", "absoluteBounds", "width", "height", "x", "y", "fills"]})
        return t if isinstance(t, dict) and t.get("id") else None
    except Exception:
        return None


def _wb_relayout(mcp_port: int, doc_id: int, cfg: dict) -> None:
    """Line the copies up side by side inside the (plain, unlabelled) section and size the section around them.
    Older Workbenches had a title text and a caption above every copy; those are removed here."""
    sec = _wb_section_state(cfg)
    sid = int(sec.get("id") or 0)
    if not sid:
        return
    sb = _wb_sandboxes(cfg)
    ents = sorted(sb.items(), key=lambda kv: int(kv[1].get("createdAt") or 0))
    cmds: list[dict] = []
    # drop leftover scaffolding text (section title + per-copy captions)
    stale = [int(ent["captionId"]) for _, ent in ents if ent.get("captionId")]
    if sec.get("titleId"):
        stale.append(int(sec["titleId"]))
    if stale:
        try:
            _mcp_call_json(mcp_port, "run_command", {"document": doc_id, "command": "edit.delete", "params": {"ids": stale}})
        except Exception:
            pass
        for _, ent in ents:
            ent["captionId"] = 0
        _wb_save_sandboxes(cfg, sb)
        _wb_save_section(cfg, {"id": sid, "titleId": 0})
    for _cid, _e in ents:
        _wb_strip_links(mcp_port, doc_id, int(_cid))
    sizes: dict = {}
    for cid, ent in ents:
        t = _wb_get_tree_shallow(mcp_port, doc_id, int(cid))
        if t:
            sizes[cid] = (t, float(t.get("width") or (t.get("absoluteBounds") or {}).get("width") or 300.0), float(t.get("height") or (t.get("absoluteBounds") or {}).get("height") or 100.0))
    right = _WB_PAD - _WB_GAP
    bottom = 0.0
    try:                              # layers you drew directly in the Workbench count toward its size too
        _sk = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sid, "depth": 1, "fields": ["x", "y", "width", "height"]})
        for _ch in (_sk.get("children") or []):
            if str(_ch.get("id")) in {str(k) for k in _wb_creations(cfg)}:
                right = max(right, float(_ch.get("x") or 0) + float(_ch.get("width") or 0))
                bottom = max(bottom, float(_ch.get("y") or 0) + float(_ch.get("height") or 0))
    except Exception:
        pass
    for cid, ent in ents:            # copies you placed by hand stay where they are
        if cid in sizes and ent.get("moved"):
            t, w, h = sizes[cid]
            x = float(t.get("x") or 0.0); y = float(t.get("y") or 0.0)
            right = max(right, x + w); bottom = max(bottom, y + h)
    cursor = right + _WB_GAP if right > _WB_PAD - _WB_GAP else _WB_PAD
    for cid, ent in ents:            # the rest line up after them
        if cid not in sizes or ent.get("moved"):
            continue
        t, w, h = sizes[cid]
        if abs(float(t.get("x") or 0.0) - round(cursor, 1)) > 0.05 or abs(float(t.get("y") or 0.0) - _WB_PAD) > 0.05:
            cmds.append({"command": "node.set", "params": {"ids": [int(cid)], "props": {"x": round(cursor, 1), "y": _WB_PAD}}})
        right = max(right, cursor + w); bottom = max(bottom, _WB_PAD + h)
        cursor += w + _WB_GAP
    width = max(400.0, right + _WB_PAD)
    height = max(_WB_PAD + 200.0 + _WB_PAD, bottom + _WB_PAD)
    _ms = sec.get("manualSize")      # a size you stretched the Workbench to is kept (it only ever grows past it to fit content)
    if isinstance(_ms, (list, tuple)) and len(_ms) == 2:
        width = max(width, float(_ms[0])); height = max(height, float(_ms[1]))
    _st = _wb_get_tree_shallow(mcp_port, doc_id, sid) or {}
    if abs(float(_st.get("width") or 0.0) - round(width, 1)) > 0.05 or abs(float(_st.get("height") or 0.0) - round(height, 1)) > 0.05:
        cmds.append({"command": "node.set", "params": {"ids": [sid], "props": {"width": round(width, 1), "height": round(height, 1)}}})
    if not cmds:
        return                                    # nothing moved: do not create an empty history step
    try:
        _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: layout", "commands": cmds, "onError": "continue"})
    except Exception:
        pass


def _wb_strip_links(mcp_port: int, doc_id: int, root_id: int) -> int:
    """A Workbench copy must not point at anything outside the Workbench: remove the prototype links (navigate / overlay /
    back ...) that were duplicated along with it. The originals keep theirs, and Sync never writes links back."""
    try:
        t = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": int(root_id), "depth": 24, "fields": ["interactions"]})
    except Exception:
        return 0
    ids: list[int] = []
    def walk(n):
        if not isinstance(n, dict):
            return
        if n.get("interactions"):
            ids.append(int(n["id"]))
        for c in n.get("children") or []:
            walk(c)
    walk(t)
    if ids:
        try:
            _mcp_call_json(mcp_port, "run_command", {"document": doc_id, "command": "proto.interaction.clear", "params": {"ids": ids}})
        except Exception:
            return 0
    return len(ids)


def _wb_open(mcp_port: int, doc_id: int, cfg: dict, node_id: int) -> dict:
    sb = _wb_sandboxes(cfg)
    # A layer that is already inside a sandbox copy is never copied again: reuse the copy it belongs to.
    for cid, ent in sb.items():
        if node_id == int(cid) or node_id in {int(v) for v in (ent.get("map") or {}).values()}:
            return {"ok": True, "copyId": int(cid), "origRoot": int(ent.get("origRoot") or 0), "existing": True}
    if node_id in _wb_scratch_ids(cfg):
        raise RuntimeError("that layer belongs to the Workbench itself, not to a real screen")
    for cid, ent in list(sb.items()):
        if int(ent.get("origRoot") or 0) == node_id:
            if _wb_get_tree(mcp_port, doc_id, int(cid)):
                return {"ok": True, "copyId": int(cid), "origRoot": node_id, "existing": True}
            sb.pop(cid, None)
    orig = _wb_get_tree(mcp_port, doc_id, node_id)
    if not orig:
        raise RuntimeError("that layer no longer exists")
    sec_id = _wb_ensure_section(mcp_port, doc_id, cfg)
    nm = str(orig.get("name") or node_id)
    res = _mcp_call_json(mcp_port, "batch", {
        "document": doc_id, "label": "Workbench: copy component",
        "commands": [
            {"command": "edit.duplicate", "as": "dup", "params": {"ids": [node_id], "map": True, "dx": 0, "dy": 0}},
            {"command": "node.reparent", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "parent": sec_id}},
            {"command": "node.set", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "props": {"name": "WB · " + nm}}},
        ],
    })
    dup = res[0] if isinstance(res, list) and res else {}
    mp = dup.get("map") if isinstance(dup, dict) else None
    if not isinstance(mp, dict) or str(node_id) not in mp:
        raise RuntimeError("duplicate returned no id map")
    copy_id = int(mp[str(node_id)])
    cap: dict = {}
    sb[str(copy_id)] = {"origRoot": node_id, "map": {str(k): int(v) for k, v in mp.items()}, "captionId": int(cap.get("id") or 0), "createdAt": int(time.time() * 1000)}
    _wb_save_sandboxes(cfg, sb)
    _wb_strip_links(mcp_port, doc_id, copy_id)
    try:
        _mark_nodes_synced_to_app(cfg, [int(v) for v in mp.values()] + ([int(cap["id"])] if cap.get("id") else []))
    except Exception:
        pass
    _wb_relayout(mcp_port, doc_id, cfg)
    return {"ok": True, "copyId": copy_id, "origRoot": node_id, "map": sb[str(copy_id)]["map"]}


def _wb_current_page_id(mcp_port: int, doc_id: int) -> int:
    insp = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 0, "fields": []})
    return int(insp.get("currentPage") or 0) if isinstance(insp, dict) else 0


def _wb_sync(mcp_port: int, doc_id: int, cfg: dict, eff_app_id: str, copy_id: int) -> dict:
    sb = _wb_sandboxes(cfg)
    ent = sb.get(str(copy_id))
    if not ent:
        raise RuntimeError("no Workbench copy registered for that id")
    orig_root = int(ent["origRoot"])
    o2c: dict[int, int] = {int(k): int(v) for k, v in (ent.get("map") or {}).items()}
    c2o = {v: k for k, v in o2c.items()}
    orig_tree = _wb_get_tree(mcp_port, doc_id, orig_root)
    copy_tree = _wb_get_tree(mcp_port, doc_id, copy_id)
    if not orig_tree:
        raise RuntimeError("the original component no longer exists")
    if not copy_tree:
        raise RuntimeError("the Workbench copy no longer exists")
    o_nodes, o_par, o_idx = _wb_index(orig_tree)
    c_nodes, c_par, c_idx = _wb_index(copy_tree)

    cmds: list[dict] = []
    modified: list[int] = []
    # 1) updates on matched pairs
    for cid, cn in c_nodes.items():
        oid = c2o.get(cid)
        if not oid or oid not in o_nodes:
            continue
        props = _wb_set_props(cn, cid == copy_id)
        on_props = _wb_set_props(o_nodes[oid], oid == orig_root)
        if cid == copy_id:
            props.pop("name", None)  # the copy's root is named "WB · …"; keep the original's name
        if cid != copy_id:                 # a layer you moved/aligned inside a frame (positions only matter when the parent is not auto layout)
            _cpl = (c_nodes.get(c_par.get(cid)) or {}).get("layout")
            _opl = (o_nodes.get(o_par.get(oid)) or {}).get("layout")
            _cauto = isinstance(_cpl, dict) and _cpl.get("mode") in ("horizontal", "vertical")
            _oauto = isinstance(_opl, dict) and _opl.get("mode") in ("horizontal", "vertical")
            if not _cauto and not _oauto and cn.get("x") is not None and cn.get("y") is not None:
                props["x"], props["y"] = cn["x"], cn["y"]
                on_props["x"], on_props["y"] = o_nodes[oid].get("x"), o_nodes[oid].get("y")
        diff = {k: v for k, v in props.items() if on_props.get(k) != v}
        if str(cn.get("type")) == "COMPONENT" and str(o_nodes[oid].get("type")) == "FRAME":
            cmds.append({"command": "component.create", "params": {"ids": [oid]}})     # you turned it into a component
            modified.append(oid)
        if diff:
            cmds.append({"command": "node.set", "params": {"ids": [oid], "props": diff}})
            modified.append(oid)
    # 1b) layer order: matched children whose stacking order differs in the copy get re-ordered on the original
    try:
        for cpar in {c_par.get(c) for c in c_nodes if c_par.get(c)}:
            opar = c2o.get(cpar)
            if not opar or opar not in o_nodes:
                continue
            kids_c = sorted([c for c in c_nodes if c_par.get(c) == cpar and c2o.get(c) in o_nodes and o_par.get(c2o.get(c)) == opar], key=lambda c: c_idx.get(c, 0))
            want = [c2o[c] for c in kids_c]
            have = sorted(want, key=lambda o: o_idx.get(o, 0))
            if len(want) > 1 and want != have:
                for pos_i, oid in enumerate(want):
                    cmds.append({"command": "node.reparent", "params": {"ids": [oid], "parent": opar, "index": pos_i}})
                modified.extend(want)
    except Exception:
        pass
    # 2) deletions: originals whose copy was deleted (top-most only)
    gone = [oid for oid, cid in o2c.items() if oid in o_nodes and cid not in c_nodes and oid != orig_root]
    gone_set = set(gone)
    top_gone = [oid for oid in gone if o_par.get(oid) not in gone_set]
    if top_gone:
        cmds.append({"command": "edit.delete", "params": {"ids": top_gone}})
    # 3) additions: copy nodes with no original (top-most new ones, parent already mapped)
    new_ids = [cid for cid in c_nodes if cid not in c2o and cid != copy_id]
    new_set = set(new_ids)
    top_new = [cid for cid in new_ids if c_par.get(cid) not in new_set and c_par.get(cid) in c2o]
    added_steps: list[tuple[str, int]] = []
    for n, cid in enumerate(top_new):
        alias = f"dup{n}"
        cmds.append({"command": "edit.duplicate", "as": alias, "params": {"ids": [cid], "map": True, "dx": 0, "dy": 0}})
        cmds.append({"command": "node.reparent", "params": {"ids": [{"$ref": alias, "field": f"map/{cid}"}], "parent": c2o[c_par[cid]], "index": c_idx.get(cid, 0)}})
        added_steps.append((alias, cid))
    res: list = []
    if cmds:
        res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: sync copy to original", "commands": cmds, "onError": "continue"})
    errors = [r for r in (res if isinstance(res, list) else []) if isinstance(r, dict) and r.get("ok") is False]
    # record new id pairs so later syncs stay in step
    added_orig_ids: list[int] = []
    if isinstance(res, list):
        for i, c in enumerate(cmds):
            if c.get("command") == "edit.duplicate" and i < len(res) and isinstance(res[i], dict) and res[i].get("ok") is not False:
                mp = res[i].get("result", res[i]).get("map") if isinstance(res[i].get("result", res[i]), dict) else None
                if isinstance(mp, dict):
                    for ck, ov in mp.items():
                        o2c[int(ov)] = int(ck)
                        added_orig_ids.append(int(ov))
    for oid in top_gone:
        for k in [k for k, v in o2c.items() if k == oid]:
            o2c.pop(k, None)
    ent["map"] = {str(k): int(v) for k, v in o2c.items()}
    if not errors:
        ent["staged"] = False          # it has been pushed into the wireframe: leave staging
    sb[str(copy_id)] = ent
    _wb_save_sandboxes(cfg, sb)
    if modified:
        _record_session_change(eff_app_id, doc_id, modified, "modified", cfg=cfg)
    if added_orig_ids:
        _record_session_change(eff_app_id, doc_id, added_orig_ids, "added", cfg=cfg)
    if top_gone:
        _record_session_change(eff_app_id, doc_id, [], "modified", delete_ids=top_gone, cfg=cfg)
    _auto_save_figcraft(mcp_port, doc_id, cfg)
    return {"ok": not errors, "updated": len(modified), "deleted": len(top_gone), "added": len(top_new), "errors": errors, "origRoot": orig_root}


def _wb_outside_ids(mcp_port: int, doc_id: int, cfg: dict, ids: list) -> list:
    """The ids that are NOT inside the Workbench section (edits to layers inside it are scratch work, never 'unsynced changes')."""
    try:
        sec_id = int(_wb_section_state(cfg).get("id") or 0)
        if not sec_id or not ids:
            return list(ids or [])
        inside: set[int] = set()
        def _w(n):
            if isinstance(n, dict):
                if n.get("id"):
                    inside.add(int(n["id"]))
                for c in n.get("children") or []:
                    _w(c)
        _w(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 24, "fields": ["name"]}))
        return [i for i in ids if int(i) not in inside]
    except Exception:
        return list(ids or [])


def _wb_adopt_loose(mcp_port: int, doc_id: int, cfg: dict) -> None:
    """A layer that appears directly inside the Workbench (drawn some other way) becomes a "new layer" you can stage and sync."""
    try:
        sec_id = int(_wb_section_state(cfg).get("id") or 0)
        if not sec_id:
            return
        sk = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 1, "fields": ["name", "type"]})
        sb = {str(k) for k in _wb_sandboxes(cfg)}
        cr = _wb_creations(cfg)
        kids = {str(c.get("id")) for c in (sk.get("children") or [])}
        changed = False
        for c in sk.get("children") or []:
            cid = str(c.get("id"))
            if cid not in sb and cid not in cr:
                cr[cid] = {"name": str(c.get("name") or "Layer"), "kind": str(c.get("type") or "layer").lower(), "createdAt": int(time.time() * 1000), "staged": False}
                changed = True
        for k in [k for k in cr if k not in kids]:       # a layer that is gone
            cr.pop(k, None); changed = True
        if changed:
            _wb_save_creations(cfg, cr)
        try:
            _mark_nodes_synced_to_app(cfg, [int(k) for k in cr])
        except Exception:
            pass
    except Exception:
        pass


def _wb_free_spot(mcp_port: int, doc_id: int, sec_id: int, w: float, h: float) -> tuple[float, float]:
    """A free place (relative to the Workbench section) for something w x h: scan the grid for a gap, else below everything."""
    try:
        sk = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 1, "fields": ["x", "y", "width", "height"]})
        sw = float(sk.get("width") or 900); boxes = [(float(c.get("x") or 0), float(c.get("y") or 0), float(c.get("width") or 0), float(c.get("height") or 0)) for c in (sk.get("children") or [])]
        gap = 40.0; step = 40.0; bottom = max([b[1] + b[3] for b in boxes] or [0.0])
        y = 60.0
        while y <= bottom + 1:
            x = 60.0
            while x + w <= sw - 20:
                if not any(x < b[0] + b[2] + gap and x + w + gap > b[0] and y < b[1] + b[3] + gap and y + h + gap > b[1] for b in boxes):
                    return (x, y)
                x += step
            y += step
        return (60.0, bottom + gap + 20.0)
    except Exception:
        return (60.0, 60.0)


def _wb_build_spec(mcp_port: int, doc_id: int, cfg: dict, sec_id: int, root: dict, name: str, parent: int = 0) -> dict:
    """Create the validated AI plan as real layers inside the Workbench (one undo step) and register the root as a new layer."""
    cmds: list[dict] = []
    ids_alias: list[str] = []
    def walk(n: dict, parent_ref, parent_auto: bool, top: bool):
        i = len(ids_alias); alias = "n%d" % i; ids_alias.append(alias)
        t = n["type"]
        props: dict = {}
        if t == "frame":
            props["fill"] = n.get("fill") or "none"
            props["clip"] = False
        elif t == "text":
            if n.get("fill"):
                props["fill"] = n["fill"]
            props["fontSize"] = n.get("fontSize") or 16
            props["textAutoResize"] = "widthAndHeight"
        elif t != "line":
            if n.get("fill"):
                props["fill"] = n["fill"]
        if n.get("stroke"):
            props["stroke"] = n["stroke"]; props["strokeWeight"] = n.get("strokeWeight") or 1
        if n.get("radius"):
            props["cornerRadius"] = n["radius"]
        if n.get("opacity") is not None and n["opacity"] < 1:
            props["opacity"] = n["opacity"]
        params: dict = {"type": t, "name": n.get("name") or t.title(), "parent": parent_ref, "select": False, "props": props}
        if top and parent:
            params["x"], params["y"] = n.get("x") or 0, n.get("y") or 0
        elif top:
            fx, fy = _wb_free_spot(mcp_port, doc_id, sec_id, float(n.get("width") or 120), float(n.get("height") or 40))
            params["x"], params["y"] = round(fx, 1), round(fy, 1)
        elif not parent_auto and n.get("x") is not None:
            params["x"], params["y"] = n["x"], n.get("y") or 0
        if t == "text":
            params["text"] = n.get("text") or "Text"
        else:
            params["width"] = n.get("width") or 100
            if t != "line":
                params["height"] = n.get("height") or 40
        cmds.append({"command": "node.create", "as": alias, "params": params})
        if t == "text" and n.get("bold"):
            cmds.append({"command": "node.set", "params": {"ids": [{"$ref": alias, "field": "id"}], "props": {"fontStyle": "Bold"}}})
        auto = False
        if t == "frame" and n.get("layout"):
            lp = {"layout": n["layout"], "gap": n.get("gap", 8), "padding": n.get("padding", 0)}
            for k in ("mainAlign", "crossAlign"):
                if n.get(k):
                    lp[k] = n[k]
            cmds.append({"command": "node.set", "params": {"ids": [{"$ref": alias, "field": "id"}], "props": lp}})
            auto = True
        for c in n.get("children") or []:
            walk(c, {"$ref": alias}, auto, False)
    walk(root, parent or sec_id, False, True)
    res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: AI asset", "commands": cmds, "onError": "continue"})
    created: list[int] = []
    for i, c in enumerate(cmds):
        if c["command"] == "node.create" and isinstance(res, list) and i < len(res) and isinstance(res[i], dict):
            r0 = res[i].get("result", res[i])
            if isinstance(r0, dict) and r0.get("id"):
                created.append(int(r0["id"]))
    if not created:
        raise RuntimeError("the asset could not be built")
    root_id = created[0]
    if parent:
        return {"ok": True, "nodeId": root_id, "layers": len(created)}
    cr = _wb_creations(cfg)
    cr[str(root_id)] = {"name": str(name or root.get("name") or "AI asset")[:60], "kind": root["type"], "createdAt": int(time.time() * 1000), "staged": False}
    _wb_save_creations(cfg, cr)
    try:
        _mark_nodes_synced_to_app(cfg, created)
    except Exception:
        pass
    return {"ok": True, "nodeId": root_id, "layers": len(created)}


def _wb_luma(fills) -> float:
    try:
        f = next(x for x in (fills or []) if isinstance(x, dict) and x.get("type") == "solid" and str(x.get("color", "")).startswith("#"))
        h = f["color"].lstrip("#")[:6]
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    except Exception:
        return 0.1


def _wb_tool(mcp_port: int, doc_id: int, cfg: dict, data: dict) -> dict:
    """Figma-style building inside the Workbench: draw frame / rectangle / ellipse / text, auto layout, components, align."""
    action = str(data.get("action") or "")
    # Pages mode: on a workbench page ("WB · name") everything on that page is yours to draw and edit.
    wb_page = 0
    try:
        _pl = _wb_run(mcp_port, doc_id, "page.list", {})
        _cur = next((p for p in (_pl if isinstance(_pl, list) else []) if p.get("current")), None)
        if _cur and str(_cur.get("name") or "").startswith("WB \u00b7 "):
            wb_page = int(_cur.get("id") or 0)
    except Exception:
        wb_page = 0
    if wb_page:
        sec_id = -1
        scratch = {wb_page}
        def _walkp(n):
            if isinstance(n, dict):
                if n.get("id"):
                    scratch.add(int(n["id"]))
                for c in n.get("children") or []:
                    _walkp(c)
        _walkp(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": wb_page, "depth": 24, "fields": ["name"]}))
        return _wb_tool_body(mcp_port, doc_id, cfg, data, action, sec_id, scratch, wb_page)
    sec_id = int(_wb_section_state(cfg).get("id") or 0)
    if not sec_id and action in ("build", "image", "create"):
        sec_id = _wb_ensure_section(mcp_port, doc_id, cfg)         # the first thing you make creates the Workbench
    if not sec_id:
        raise RuntimeError("there is no Workbench yet")
    scratch: set[int] = set()                  # every layer currently inside the Workbench section (copies, their children, what you drew)
    try:
        def _walk(n):
            if isinstance(n, dict):
                if n.get("id"):
                    scratch.add(int(n["id"]))
                for c in n.get("children") or []:
                    _walk(c)
        _walk(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 24, "fields": ["name"]}))
    except Exception:
        scratch = _wb_scratch_ids(cfg)
    scratch.add(sec_id)
    return _wb_tool_body(mcp_port, doc_id, cfg, data, action, sec_id, scratch, 0)


def _wb_tool_body(mcp_port: int, doc_id: int, cfg: dict, data: dict, action: str, sec_id: int, scratch: set, wb_page: int) -> dict:
    if action == "create":
        kind = str(data.get("kind") or "")
        if kind not in ("frame", "section", "slice", "rectangle", "ellipse", "polygon", "star", "line", "arrow", "text", "vector"):
            raise RuntimeError("unknown shape")
        parent_id = int(data.get("parentId") or 0) or (wb_page or sec_id)
        if parent_id not in scratch:
            raise RuntimeError("things can only be drawn inside the Workbench")
        pt = None if (wb_page and parent_id == wb_page) else _wb_get_tree_shallow(mcp_port, doc_id, parent_id)
        pab = (pt or {}).get("absoluteBounds") or {}
        px0, py0 = float(pab.get("x") or 0.0), float(pab.get("y") or 0.0)
        x = float(data.get("x") or 0.0) - px0
        y = float(data.get("y") or 0.0) - py0
        w = max(4.0, float(data.get("width") or 120.0)); h = max(4.0, float(data.get("height") or 94.0))
        dark_parent = _wb_luma((pt or {}).get("fills")) < 0.55
        ink = "#f1f5f9" if dark_parent else "#111827"
        names = {"frame": "Frame", "section": "Section", "slice": "Slice", "rectangle": "Rectangle", "ellipse": "Ellipse", "polygon": "Polygon", "star": "Star", "line": "Line", "arrow": "Arrow", "text": "Text", "vector": "Vector"}
        if kind == "text":
            params = {"type": "text", "text": (str(data.get("text") or "Text")[:200]), "name": "Text", "parent": parent_id, "x": round(x, 1), "y": round(y, 1), "select": False,
                      "props": {"fill": ink, "fontSize": 24}}
        elif kind in ("line", "arrow"):
            params = {"type": kind, "name": names[kind], "parent": parent_id, "x": round(x, 1), "y": round(y, 1), "width": round(max(4.0, float(data.get("length") or w)), 1), "select": False,
                      "props": {"stroke": ink, "strokeWeight": 2, "rotation": float(data.get("rotation") or 0.0)}}
        elif kind == "vector":
            pts = [[float(q[0]) - px0, float(q[1]) - py0] for q in (data.get("points") or []) if isinstance(q, (list, tuple)) and len(q) == 2]
            if len(pts) < 2:
                raise RuntimeError("draw at least two points")
            mx = min(q[0] for q in pts); my = min(q[1] for q in pts)
            params = {"type": "vector", "name": "Vector", "parent": parent_id, "points": [[round(q[0] - mx, 1), round(q[1] - my, 1)] for q in pts], "x": round(mx, 1), "y": round(my, 1),
                      "select": False, "props": {"stroke": ink, "strokeWeight": 3, "fill": "none"}}
        else:
            fill = {"frame": "#ffffff", "section": None, "slice": None}.get(kind, "#d9d9d9")
            params = {"type": kind, "name": names[kind], "parent": parent_id, "x": round(x, 1), "y": round(y, 1), "width": round(w, 1), "height": round(h, 1), "select": False,
                      "props": ({"fill": fill} if fill else {})}
        if wb_page and parent_id == wb_page:
            params.pop("parent", None)          # straight onto the workbench page
        res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: draw " + kind, "commands": [{"command": "node.create", "params": params}]})
        r0 = res[0] if isinstance(res, list) and res else {}
        nid = int((r0.get("result", r0) if isinstance(r0, dict) else {}).get("id") or (r0 or {}).get("id") or 0)
        if not nid:
            raise RuntimeError("the shape could not be created")
        if parent_id == sec_id:
            cr = _wb_creations(cfg)
            cr[str(nid)] = {"name": params["name"], "kind": kind, "createdAt": int(time.time() * 1000), "staged": False}
            _wb_save_creations(cfg, cr)
        try:
            _mark_nodes_synced_to_app(cfg, [nid])
        except Exception:
            pass
        out = {"ok": True, "nodeId": nid, "parentId": parent_id}
    elif action == "comment":
        _wb_run(mcp_port, doc_id, "comment.add", {"x": float(data.get("x") or 0.0), "y": float(data.get("y") or 0.0), "text": str(data.get("text") or "")[:500], "anchor": True})
        out = {"ok": True}
    elif action == "screens":
        insp = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 1, "fields": ["name", "type", "visible"]})
        pg = next((p for p in (insp.get("pages") or []) if p.get("id") == insp.get("currentPage")), (insp.get("pages") or [{}])[0]) if isinstance(insp, dict) else {}
        sc = [{"id": c.get("id"), "name": c.get("name"), "type": c.get("type")} for c in (pg.get("children") or [])
              if int(c.get("id") or 0) not in scratch and str(c.get("type")) in ("FRAME", "COMPONENT", "SECTION")]
        return {"ok": True, "screens": sc}
    elif action == "setdest":
        cr = _wb_creations(cfg); k = str(int(data.get("id") or 0))
        if k not in cr:
            raise RuntimeError("that layer is not a new Workbench layer")
        cr[k]["dest"] = int(data.get("dest") or 0)
        _wb_save_creations(cfg, cr)
        return {"ok": True}
    elif action == "gcommand":
        cmd = str(data.get("command") or "")
        if not any(cmd.startswith(pfx) for pfx in ("variable.", "style.")):
            raise RuntimeError("that command is not available here")
        params = dict(data.get("params") or {}) if isinstance(data.get("params"), dict) else {}
        if cmd in ("style.apply", "style.detach", "variable.bind", "variable.setMode"):
            ids2 = [int(i) for i in (data.get("nodeIds") or []) if int(i or 0) in scratch]
            if not ids2:
                raise RuntimeError("select a layer inside the Workbench first")
            params["ids"] = ids2
        res = _wb_run(mcp_port, doc_id, cmd, params)
        if cmd.startswith("variable.") or cmd.startswith("style."):
            _auto_save_figcraft(mcp_port, doc_id, cfg)
        return {"ok": True, "result": res}
    elif action == "export":
        import base64, tempfile, os
        nid = int(data.get("nodeId") or 0)
        if nid not in scratch or nid == sec_id:
            raise RuntimeError("only layers inside the Workbench can be exported here")
        fmt = str(data.get("format") or "png").lower()
        if fmt not in ("png", "jpg", "svg", "webp", "pdf", "xml"):
            raise RuntimeError("unknown format")
        scale = float(data.get("scale") or 1.0)
        tmpd = tempfile.mkdtemp(prefix="wbexp_")
        outp = os.path.join(tmpd, "out." + fmt)
        args = {"document": doc_id, "ids": [nid], "format": fmt, "path": outp}
        if fmt in ("png", "jpg", "webp", "pdf"):
            args["scale"] = scale
        _mcp_call_raw(mcp_port, "export", args)
        try:
            blob = open(outp, "rb").read()
        finally:
            try:
                os.remove(outp); os.rmdir(tmpd)
            except Exception:
                pass
        mime = {"png": "image/png", "jpg": "image/jpeg", "svg": "image/svg+xml", "webp": "image/webp", "pdf": "application/pdf", "xml": "application/xml"}[fmt]
        return {"ok": True, "mime": mime, "ext": "xml" if fmt == "xml" else fmt, "data": base64.b64encode(blob).decode("ascii")}
    elif action == "image":
        parent_id = int(data.get("parentId") or 0) or sec_id
        if parent_id not in scratch:
            raise RuntimeError("images can only be placed inside the Workbench")
        pt = _wb_get_tree_shallow(mcp_port, doc_id, parent_id)
        pab = (pt or {}).get("absoluteBounds") or {}
        raw = str(data.get("data") or "")
        if "," in raw[:80]:
            raw = raw.split(",", 1)[1]
        if len(raw) < 20:
            raise RuntimeError("no image data")
        ip = {"data": raw, "parent": parent_id, "name": str(data.get("name") or "Image")[:60]}
        iw = float(data.get("width") or 0.0); ih = float(data.get("height") or 0.0)
        if iw > 0 and ih > 0:
            ip["width"] = iw; ip["height"] = ih
        if data.get("x") is None or data.get("y") is None:
            fx, fy = _wb_free_spot(mcp_port, doc_id, sec_id, iw or 200.0, ih or 200.0)
            ip["x"], ip["y"] = round(fx, 1), round(fy, 1)
        else:
            ip["x"] = round(float(data.get("x") or 0) - float(pab.get("x") or 0), 1); ip["y"] = round(float(data.get("y") or 0) - float(pab.get("y") or 0), 1)
        res = _wb_run(mcp_port, doc_id, "image.place", ip)
        nid = int((res or {}).get("id") or 0) if isinstance(res, dict) else 0
        if parent_id == sec_id and nid:
            cr = _wb_creations(cfg)
            cr[str(nid)] = {"name": str(data.get("name") or "Image")[:60], "kind": "image", "createdAt": int(time.time() * 1000), "staged": False}
            _wb_save_creations(cfg, cr)
        out = {"ok": True, "nodeId": nid}
    elif action == "build":
        root = data.get("root")
        if not isinstance(root, dict):
            raise RuntimeError("no asset plan to build")
        import asset_ai
        clean = asset_ai.clean_node(root)
        if not clean:
            raise RuntimeError("that plan could not be built")
        out = _wb_build_spec(mcp_port, doc_id, cfg, sec_id, clean, str(data.get("name") or ""))
    elif action == "aiedit":
        tid = int(data.get("targetId") or 0)
        if tid not in scratch or tid == sec_id:
            raise RuntimeError("that layer is not inside the Workbench")
        tree = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": tid, "depth": 4, "fields": ["name", "type", "x", "y", "width", "height", "fills", "strokes", "cornerRadius", "opacity", "characters", "fontSize", "layout"]})
        layers: list = []
        def _lw(n, par, d):
            if not isinstance(n, dict) or len(layers) >= 80 or d > 3:
                return
            if n.get("id") and int(n["id"]) != sec_id:
                layers.append({"id": n["id"], "name": str(n.get("name") or "")[:40], "parent": par, "x": round(float(n.get("x") or 0)), "y": round(float(n.get("y") or 0)), "w": round(float(n.get("width") or 0)), "h": round(float(n.get("height") or 0))})
            for c in n.get("children") or []:
                _lw(c, n.get("id"), d + 1)
        try:
            _lw(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 4, "fields": ["name", "x", "y", "width", "height"]}), None, 0)
        except Exception:
            pass
        import asset_ai
        plan = asset_ai.plan_edit(data.get("prompt"), tree, layers, data.get("images"))
        okp = ("name", "fill", "stroke", "strokeWeight", "cornerRadius", "opacity", "width", "height", "x", "y", "visible", "text", "fontSize", "fontStyle", "layout", "gap", "padding", "sizingH", "sizingV")
        cmds: list = []; built = 0; notes = 0
        for o in plan["ops"]:
            try:
                if o["op"] == "add":
                    par = int(o.get("parent") or tid)
                    if par not in scratch:
                        continue
                    pt0 = _wb_get_tree_shallow(mcp_port, doc_id, par) or {}
                    if par != sec_id and str(pt0.get("type") or "").upper() not in ("FRAME", "GROUP", "COMPONENT", "COMPONENT_SET", "SECTION", "BOOLEAN_OPERATION"):
                        # a rectangle / shape cannot hold layers: wrap it in a frame that sits exactly on it, then build inside that frame
                        fr = _wb_run(mcp_port, doc_id, "object.frameSelection", {"ids": [par], "name": str(pt0.get("name") or "Layer")[:40]})
                        fid = 0
                        if isinstance(fr, dict):
                            fid = int(fr.get("id") or ((fr.get("ids") or [0])[0]) or 0)
                        elif isinstance(fr, list) and fr:
                            fid = int((fr[0] or {}).get("id") or 0) if isinstance(fr[0], dict) else int(fr[0] or 0)
                        if not fid:
                            continue
                        scratch.add(fid); par = fid
                    _wb_build_spec(mcp_port, doc_id, cfg, sec_id, o["node"], "", par); built += 1
                    continue
                oid = int(o.get("id") or 0)
                if oid not in scratch or oid == sec_id:
                    continue
                if o["op"] == "delete":
                    cmds.append({"command": "edit.delete", "params": {"ids": [oid]}})
                elif o["op"] == "move_into":
                    par = int(o.get("parent") or 0)
                    if par not in scratch or par == oid:
                        continue
                    cmds.append({"command": "node.reparent", "params": {"ids": [oid], "parent": par}})
                    if o.get("x") is not None and o.get("y") is not None:
                        cmds.append({"command": "node.set", "params": {"ids": [oid], "props": {"x": float(o["x"]), "y": float(o["y"])}}})
                elif o["op"] == "set":
                    pr = {k: v for k, v in (o.get("props") or {}).items() if k in okp}
                    for k in ("fill", "stroke"):
                        if str(pr.get(k, "")).lower() in ("none", "transparent"):
                            pr.pop(k); pr["fills" if k == "fill" else "strokes"] = []
                    if "text" in pr: pr["characters"] = str(pr.pop("text"))[:300]
                    if "width" in pr: pr.setdefault("sizingH", "fixed")
                    if "height" in pr: pr.setdefault("sizingV", "fixed")
                    if pr:
                        cmds.append({"command": "node.set", "params": {"ids": [oid], "props": pr}})
            except Exception:
                continue
        if cmds:
            _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: AI edit", "commands": cmds, "onError": "continue"})
        out = {"ok": True, "say": plan.get("say") or "", "changes": len(cmds) + built}
    elif action == "assets":
        def _lst(cmd):
            try:
                r = _wb_run(mcp_port, doc_id, cmd, {})
                return r if r is not None else []
            except Exception:
                return []
        comps = _lst("component.list")
        comps = [c for c in (comps if isinstance(comps, list) else []) if isinstance(c, dict) and int(c.get("id") or 0) in scratch]
        sty = _lst("style.list"); var = _lst("variable.list")
        return {"ok": True, "components": [{"id": c.get("id"), "name": c.get("name"), "type": c.get("type"), "instances": c.get("instances")} for c in comps],
                "styles": sty if isinstance(sty, list) else [], "variables": var if isinstance(var, dict) else {"collections": [], "variables": []}}
    elif action == "place":
        cid = int(data.get("componentId") or 0)
        if cid not in scratch:
            raise RuntimeError("only components that live in the Workbench can be placed here")
        _wb_run(mcp_port, doc_id, "instance.create", {"component": cid, "parent": sec_id, "x": float(data.get("x") or 60.0), "y": float(data.get("y") or 60.0)})
        out = {"ok": True}
    elif action == "commands":
        q = str(data.get("query") or "").strip()
        raw = _mcp_call_json(mcp_port, "list_commands", {"filter": q} if q else {})
        found = []
        for ln in (raw if isinstance(raw, str) else "").split("\n"):
            m = re.match(r"^([a-zA-Z]+(?:\.[a-zA-Z0-9]+)+)\*?\s+—\s+(.*)$", ln)
            if m and m.group(1).split(".")[0] + "." in _WB_CMD_ALLOW:
                found.append({"id": m.group(1), "label": m.group(2)[:110]})
        return {"ok": True, "commands": found[:40]}
    else:
        ids = [int(i) for i in (data.get("nodeIds") or ([data.get("nodeId")] if data.get("nodeId") else [])) if int(i or 0) > 0]
        if not ids:
            raise RuntimeError("select something first")
        for i in ids:
            if i == sec_id:
                raise RuntimeError("the Workbench frame itself can't be edited this way")
            if i not in scratch:
                raise RuntimeError("only layers inside the Workbench can be edited here")
        if action == "layout":
            mode = str(data.get("mode") or "")
            if mode in ("horizontal", "vertical"):
                _wb_run(mcp_port, doc_id, "layout.add", {"ids": ids, "direction": mode})
            elif mode == "remove":
                _wb_run(mcp_port, doc_id, "layout.remove", {"ids": ids})
            props = {}
            if data.get("gap") is not None:
                props["gap"] = float(data["gap"])
            if data.get("padding") is not None:
                props["padding"] = float(data["padding"])
            if props:
                _wb_run(mcp_port, doc_id, "node.set", {"ids": ids, "props": props})
            out = {"ok": True}
        elif action == "component":
            if str(data.get("mode") or "create") == "variant":
                _wb_run(mcp_port, doc_id, "component.addVariant", {"id": ids[0]})
            else:
                _wb_run(mcp_port, doc_id, "component.create", {"ids": ids})
            out = {"ok": True}
        elif action == "set":
            props = dict(data.get("props") or {}) if isinstance(data.get("props"), dict) else {}
            if "fill" in props and str(props["fill"]).strip().lower() in ("none", "transparent", "clear"):
                props.pop("fill", None); props["fills"] = []
            if "stroke" in props and str(props["stroke"]).strip().lower() in ("none", "transparent", "clear"):
                props.pop("stroke", None); props["strokes"] = []; props["strokeWeight"] = 0
            if "width" in props:
                props.setdefault("sizingH", "fixed")
            if "height" in props:
                props.setdefault("sizingV", "fixed")
            if not props:
                raise RuntimeError("nothing to change")
            fill_note = ""
            if props.get("sizingH") == "fill" or props.get("sizingV") == "fill":
                # "Fill" is only valid inside an Auto Layout parent. Anywhere else it means "stretch to the parent": match its size and pin both edges.
                parent = None
                def _find(n, par):
                    nonlocal parent
                    if isinstance(n, dict):
                        if int(n.get("id") or 0) == ids[0]:
                            parent = par
                        for c in n.get("children") or []:
                            _find(c, n)
                try:
                    _find(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": sec_id, "depth": 24, "fields": ["layout", "width", "height"]}), None)
                except Exception:
                    parent = None
                lay = (parent or {}).get("layout") if isinstance(parent, dict) else None
                if parent and not (isinstance(lay, dict) and lay.get("mode") in ("horizontal", "vertical")) and int(parent.get("id") or 0) != sec_id:
                    cons = {}
                    if props.pop("sizingH", None) == "fill":
                        props["x"] = 0.0; props["width"] = float(parent.get("width") or 0.0); props["sizingH"] = "fixed"; cons["horizontal"] = "leftRight"
                    if props.pop("sizingV", None) == "fill":
                        props["y"] = 0.0; props["height"] = float(parent.get("height") or 0.0); props["sizingV"] = "fixed"; cons["vertical"] = "topBottom"
                    if cons:
                        props["constraints"] = cons
                        fill_note = "Stretched to fill its parent and pinned to both edges (true Fill needs the parent to use Auto Layout)."
                elif parent and int(parent.get("id") or 0) == sec_id:
                    raise RuntimeError("Fill needs the layer to sit inside a frame (it has nothing to fill here). Draw it inside a frame, or put it in a frame first.")
            _wb_run(mcp_port, doc_id, "node.set", {"ids": ids, "props": props})
            out = {"ok": True, "note": fill_note} if fill_note else {"ok": True}
        elif action == "move":
            _wb_run(mcp_port, doc_id, "transform.move", {"ids": ids, "dx": float(data.get("dx") or 0.0), "dy": float(data.get("dy") or 0.0)})
            out = {"ok": True}
        elif action == "resize":
            props = {}
            if data.get("width") is not None:
                props["width"] = max(1.0, float(data["width"])); props["sizingH"] = "fixed"
            if data.get("height") is not None:
                props["height"] = max(1.0, float(data["height"])); props["sizingV"] = "fixed"
            if props:
                _wb_run(mcp_port, doc_id, "node.set", {"ids": [ids[0]], "props": props})
            if data.get("x") is not None and data.get("y") is not None:
                _wb_run(mcp_port, doc_id, "transform.moveTo", {"ids": [ids[0]], "x": float(data["x"]), "y": float(data["y"])})
            out = {"ok": True}
        elif action == "distribute":
            axis = "h" if str(data.get("axis") or "h") == "h" else "v"
            if len(ids) < 3:
                raise RuntimeError("select at least three layers to distribute")
            bs = []
            for i in ids:
                t = _wb_get_tree_shallow(mcp_port, doc_id, i)
                ab = (t or {}).get("absoluteBounds") or {}
                bs.append((i, float(ab.get("x") or 0), float(ab.get("y") or 0), float(ab.get("width") or 0), float(ab.get("height") or 0)))
            k = 1 if axis == "h" else 2; sz = 3 if axis == "h" else 4
            bs.sort(key=lambda b: b[k])
            span = (bs[-1][k] + bs[-1][sz]) - bs[0][k]
            gap = (span - sum(b[sz] for b in bs)) / (len(bs) - 1)
            cursor = bs[0][k]
            for b in bs:
                d = cursor - b[k]
                if abs(d) > 0.05:
                    _wb_run(mcp_port, doc_id, "transform.move", {"ids": [b[0]], "dx": d if axis == "h" else 0.0, "dy": d if axis == "v" else 0.0})
                cursor += b[sz] + gap
            out = {"ok": True}
        elif action == "duplicate":
            _wb_run(mcp_port, doc_id, "edit.duplicate", {"ids": ids, "dx": 24, "dy": 24})
            out = {"ok": True}
        elif action == "reparent":
            nid = ids[0]
            par = int(data.get("parent") or 0) or sec_id
            if par not in scratch or nid == sec_id or par == nid:
                raise RuntimeError("layers can only be moved inside the Workbench")
            if str(nid) in _wb_sandboxes(cfg):
                raise RuntimeError("a copy cannot be nested; drag its children instead")
            sub: set[int] = set()
            def _sw(n):
                if isinstance(n, dict):
                    if n.get("id"): sub.add(int(n["id"]))
                    for c in n.get("children") or []: _sw(c)
            _sw(_mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": nid, "depth": 24, "fields": ["name"]}))
            if par in sub:
                raise RuntimeError("a layer cannot go inside itself")
            pn = _wb_get_tree_shallow(mcp_port, doc_id, par) or {}
            if par != sec_id and str(pn.get("type") or "").upper() not in ("FRAME", "GROUP", "COMPONENT", "COMPONENT_SET", "SECTION", "BOOLEAN_OPERATION"):
                raise RuntimeError("only frames and groups can hold other layers")
            before = (_wb_get_tree_shallow(mcp_port, doc_id, nid) or {}).get("absoluteBounds") or {}
            prm: dict = {"ids": [nid], "parent": par}
            if data.get("index") is not None:
                prm["index"] = max(0, int(data["index"]))
            _wb_run(mcp_port, doc_id, "node.reparent", prm)
            after = (_wb_get_tree_shallow(mcp_port, doc_id, nid) or {})
            ab = after.get("absoluteBounds") or {}
            if before and ab and (abs(float(ab.get("x", 0)) - float(before.get("x", 0))) > 0.5 or abs(float(ab.get("y", 0)) - float(before.get("y", 0))) > 0.5):
                try:      # keep it where it was on screen (not possible inside an Auto Layout parent, which places its children itself)
                    _wb_run(mcp_port, doc_id, "node.set", {"ids": [nid], "props": {"x": round(float(after.get("x", 0)) + float(before["x"]) - float(ab["x"]), 1), "y": round(float(after.get("y", 0)) + float(before["y"]) - float(ab["y"]), 1)}})
                except Exception:
                    pass
            out = {"ok": True}
        elif action == "group":
            _wb_run(mcp_port, doc_id, "object.group", {"ids": ids})
            out = {"ok": True}
        elif action == "ungroup":
            _wb_run(mcp_port, doc_id, "object.ungroup", {"ids": ids})
            out = {"ok": True}
        elif action == "delete":
            sb_all = _wb_sandboxes(cfg); cr_all = _wb_creations(cfg)
            gone = list(ids)
            for i in ids:                       # captions of deleted copies go with them
                ent = sb_all.get(str(i))
                if ent and ent.get("captionId"):
                    gone.append(int(ent["captionId"]))
            _wb_run(mcp_port, doc_id, "edit.delete", {"ids": gone})       # ONE history step, so a single Undo brings them all back
            for i in ids:
                sb_all.pop(str(i), None); cr_all.pop(str(i), None)
            _wb_save_sandboxes(cfg, sb_all); _wb_save_creations(cfg, cr_all)
            out = {"ok": True}
        elif action == "scale":
            f = max(0.05, min(20.0, float(data.get("factor") or 1.0)))
            tree = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": ids[0], "depth": 24, "fields": ["x", "y", "width", "height", "type", "fontSize", "cornerRadius", "layout"]})
            cmds = []
            def _sc(n, top, par_auto):
                props = {}
                for k in ("width", "height", "fontSize"):
                    if isinstance(n.get(k), (int, float)):
                        props[k] = round(float(n[k]) * f, 2)
                if isinstance(n.get("cornerRadius"), (int, float)):
                    props["cornerRadius"] = round(float(n["cornerRadius"]) * f, 2)
                if not top and not par_auto and isinstance(n.get("x"), (int, float)) and isinstance(n.get("y"), (int, float)):
                    props["x"] = round(float(n["x"]) * f, 2); props["y"] = round(float(n["y"]) * f, 2)
                if props:
                    cmds.append({"command": "node.set", "params": {"ids": [int(n["id"])], "props": props}})
                lay = n.get("layout") if isinstance(n.get("layout"), dict) else {}
                auto = lay.get("mode") in ("horizontal", "vertical")
                for c in n.get("children") or []:
                    _sc(c, False, auto)
            _sc(tree, True, True)
            if cmds:
                _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: scale", "commands": cmds, "onError": "continue"})
            out = {"ok": True}
        elif action == "link":
            dest = int(data.get("dest") or 0)
            if dest not in scratch or dest == sec_id:
                raise RuntimeError("a link can only point at a layer inside the Workbench")
            _wb_run(mcp_port, doc_id, "proto.interaction.add", {"id": ids[0], "trigger": {"type": "onClick"}, "action": {"type": "navigate", "dest": dest}})
            out = {"ok": True}
        elif action == "command":
            cmd = str(data.get("command") or "")
            if (cmd.split(".")[0] + ".") not in _WB_CMD_ALLOW:
                raise RuntimeError("that command is not available inside the Workbench")
            params = dict(data.get("params") or {}) if isinstance(data.get("params"), dict) else {}
            params["ids"] = ids
            _wb_run(mcp_port, doc_id, cmd, params)
            out = {"ok": True}
        elif action == "align":
            mode = str(data.get("mode") or "")
            if mode not in ("left", "hcenter", "right", "top", "vcenter", "bottom"):
                raise RuntimeError("unknown alignment")
            _wb_run(mcp_port, doc_id, "align." + mode, {"ids": ids})
            out = {"ok": True}
        else:
            raise RuntimeError("unknown Workbench action")
    if not wb_page and action in ("create", "image", "move", "resize", "duplicate", "place", "aiedit"):      # only these can push things past the Workbench edge; the rest must not add history steps
        _wb_relayout(mcp_port, doc_id, cfg)
    _auto_save_figcraft(mcp_port, doc_id, cfg)
    return out


def _wb_sync_creation(mcp_port: int, doc_id: int, cfg: dict, eff_app_id: str, cid: int) -> dict:
    """Push a layer you built in the Workbench into the wireframe: it lands on the real page, right of the existing screens
    (a repeat sync replaces the earlier copy in the same spot)."""
    cr = _wb_creations(cfg)
    ent = cr.get(str(cid))
    if not ent:
        raise RuntimeError("that layer is not registered in the Workbench")
    if not _wb_get_tree_shallow(mcp_port, doc_id, cid):
        raise RuntimeError("that layer no longer exists")
    sec_id = int(_wb_section_state(cfg).get("id") or 0)
    sb_ids = {int(k) for k in _wb_sandboxes(cfg)} | {sec_id}
    page_id = _wb_current_page_id(mcp_port, doc_id)
    pos = None
    old = int(ent.get("syncedTo") or 0)
    if old:
        ot = _wb_get_tree_shallow(mcp_port, doc_id, old)
        if ot:
            ab = ot.get("absoluteBounds") or {}
            pos = (float(ab.get("x") or 0.0), float(ab.get("y") or 0.0)) if not int(ent.get("dest") or 0) else None
            try:
                _wb_run(mcp_port, doc_id, "edit.delete", {"ids": [old]})
            except Exception:
                pass
    if pos is None:
        real_right, top = _wb_workspace_origin(mcp_port, doc_id, sb_ids)
        pos = (round(real_right + 100.0, 1), round(top, 1))
    dest = int(ent.get("dest") or 0)
    if dest and not _wb_get_tree_shallow(mcp_port, doc_id, dest):
        dest = 0                                   # the chosen screen is gone: fall back to the right edge
    if dest:
        res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: add to screen", "commands": [
            {"command": "edit.duplicate", "as": "dup", "params": {"ids": [cid], "map": True, "dx": 0, "dy": 0}},
            {"command": "node.reparent", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "parent": dest}},
            {"command": "node.set", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "props": {"x": 24, "y": 24}}},
        ]})
    else:
        res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Workbench: add to wireframe", "commands": [
            {"command": "edit.duplicate", "as": "dup", "params": {"ids": [cid], "map": True, "dx": 0, "dy": 0}},
            {"command": "node.reparent", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "parent": page_id}},
            {"command": "node.set", "params": {"ids": [{"$ref": "dup", "field": "ids/0"}], "props": {"x": pos[0], "y": pos[1]}}},
        ]})
    d0 = res[0] if isinstance(res, list) and res else {}
    mp = (d0.get("result", d0) if isinstance(d0, dict) else {}).get("map")
    if not isinstance(mp, dict) or str(cid) not in mp:
        raise RuntimeError("could not add it to the wireframe")
    new_id = int(mp[str(cid)])
    try:                                  # duplicating a component gives an INSTANCE of the Workbench's component: make it a real component on the wireframe
        _nt = _wb_get_tree_shallow(mcp_port, doc_id, new_id)
        if _nt and str(_nt.get("type")) == "INSTANCE":
            _wb_run(mcp_port, doc_id, "component.detach", {"ids": [new_id]})
            _wb_run(mcp_port, doc_id, "component.create", {"ids": [new_id]})
    except Exception:
        pass
    ent["syncedTo"] = new_id
    ent["staged"] = False
    cr[str(cid)] = ent
    _wb_save_creations(cfg, cr)
    _record_session_change(eff_app_id, doc_id, [int(v) for v in mp.values()], "added", cfg=cfg)
    _auto_save_figcraft(mcp_port, doc_id, cfg)
    return {"ok": True, "added": len(mp), "origRoot": new_id}


def _wb_discard(mcp_port: int, doc_id: int, cfg: dict, copy_id: int) -> dict:
    cr = _wb_creations(cfg)
    if str(copy_id) in cr:                       # a layer you drew in the Workbench: delete it (the copy already on the wireframe stays)
        cr.pop(str(copy_id), None)
        _wb_save_creations(cfg, cr)
        try:
            _wb_run(mcp_port, doc_id, "edit.delete", {"ids": [copy_id]})
        except Exception:
            pass
        _wb_relayout(mcp_port, doc_id, cfg)
        _auto_save_figcraft(mcp_port, doc_id, cfg)
        return {"ok": True}
    sb = _wb_sandboxes(cfg)
    ent = sb.pop(str(copy_id), None) or {}
    _wb_save_sandboxes(cfg, sb)
    ids = [copy_id] + ([int(ent["captionId"])] if ent.get("captionId") else [])
    try:
        _wb_run(mcp_port, doc_id, "edit.delete", {"ids": ids})
    except Exception:
        pass
    _wb_relayout(mcp_port, doc_id, cfg)
    _auto_save_figcraft(mcp_port, doc_id, cfg)
    return {"ok": True}


def _wb_send(mcp_port: int, doc_id: int, cfg: dict, node_ids: list, make_copies: bool = True) -> dict:
    """Send assets to the Workbench: put them on the list AND create their sandbox copy right away.
    Sending is not an edit, so it never marks anything as modified/unsynced."""
    opened: list[int] = []
    errors: list[str] = []
    with _WB_LOCK:
        scratch = _wb_scratch_ids(cfg)
        ids = []
        for x in node_ids or []:
            try:
                xi = int(x)
            except Exception:
                continue
            if xi > 0 and xi not in scratch and xi not in ids:
                ids.append(xi)
        st = _load_or_init_app_sync_state(cfg)
        items = [int(x) for x in (st.get("workbenchItems") or [])]
        for i in ids:
            if i not in items:
                items.append(i)
        st["workbenchItems"] = items
        _save_app_sync_state(cfg, st)
        if make_copies:
            for i in ids:
                try:
                    r = _wb_open(mcp_port, doc_id, cfg, i)
                    if r.get("copyId"):
                        opened.append(int(r["copyId"]))
                except Exception as exc:
                    errors.append(f"{i}: {exc}")
                    if "no longer exists" in str(exc):          # a layer that is gone has nothing to show: don't keep it listed
                        items = [x for x in items if x != i]
                        st["workbenchItems"] = items
                        _save_app_sync_state(cfg, st)
            if opened:
                try:
                    _auto_save_figcraft(mcp_port, doc_id, cfg)
                except Exception:
                    pass
    return {"copies": opened, "copyErrors": errors}


def _wb_section_page(mcp_port: int, doc_id: int, cfg: dict) -> str:
    """Which page of the document holds the Workbench section (found once, then remembered)."""
    sec = dict(_wb_section_state(cfg))
    sid = int(sec.get("id") or 0)
    if not sid:
        return ""
    if sec.get("pageId"):
        return str(sec["pageId"])
    try:
        insp = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 0, "fields": ["name"]})
        for pg in (insp.get("pages") or []):
            pid = pg.get("id")
            if pid is None:
                continue
            node = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": pid, "depth": 1, "fields": ["name"]})
            if any(int(c.get("id") or 0) == sid for c in (node.get("children") or [])):
                sec["pageId"] = pid
                _wb_save_section(cfg, sec)
                return str(pid)
    except Exception:
        pass
    return ""


def _wb_extras(cfg: dict, page_id: str = "") -> dict:
    sbx = _wb_sandboxes(cfg)
    sec = _wb_section_state(cfg)
    return {
        "sectionPage": page_id or str(sec.get("pageId") or ""),
        "sandboxes": {k: {"origRoot": v.get("origRoot"), "map": v.get("map") or {}, "captionId": int(v.get("captionId") or 0), "staged": bool(v.get("staged"))} for k, v in sbx.items()},
        "sectionId": int(sec.get("id") or 0),
        "sectionTitleId": int(sec.get("titleId") or 0),
        "creations": {k: {"name": v.get("name"), "kind": v.get("kind"), "staged": bool(v.get("staged")), "dest": int(v.get("dest") or 0)} for k, v in _wb_creations(cfg).items()},
    }


def _find_enclosing_frame_on_page(mcp_port: int, doc_id: int, target_nid: int) -> dict | None:
    insp = _mcp_call_json(
        mcp_port,
        "inspect_document",
        {"document": doc_id, "depth": 14, "fields": _STUDIO_TREE_FIELDS},
    )
    active_pid = insp.get("currentPage")
    pages = insp.get("pages") or []
    ordered_pages = [p for p in pages if p.get("id") == active_pid] + [p for p in pages if p.get("id") != active_pid]
    for pg in ordered_pages:
        nmap, pmap, _ = _index_frame_tree(pg)
        if target_nid in nmap:
            cur = target_nid
            while cur and cur in pmap:
                pid = pmap[cur]
                pnode = nmap.get(pid)
                if pnode and pnode.get("type") in ("FRAME", "COMPONENT", "SECTION"):
                    return pnode
                cur = pid
    return None


def _execute_move_node(
    mcp_port: int,
    doc_id: int,
    node_id: int,
    dx: float,
    dy: float,
    root_frame_id: int = 0,
    isolate_root_id: int = 0,
) -> dict:
    search_tree = None
    if root_frame_id > 0 and root_frame_id != node_id:
        search_tree = _fetch_container_snapshot(mcp_port, doc_id, root_frame_id)
    if (not search_tree or node_id not in _index_frame_tree(search_tree)[0]) and isolate_root_id > 0 and isolate_root_id != node_id:
        search_tree = _fetch_container_snapshot(mcp_port, doc_id, isolate_root_id)
    if not search_tree or node_id not in _index_frame_tree(search_tree)[0]:
        enc = _find_enclosing_frame_on_page(mcp_port, doc_id, node_id)
        if enc:
            search_tree = enc

    if not search_tree:
        # Top-level frame drag fallback
        top_n = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": node_id, "depth": 0, "fields": ["x", "y"]})
        nx = round(float(top_n.get("x") or 0.0) + dx, 1)
        ny = round(float(top_n.get("y") or 0.0) + dy, 1)
        _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Move Frame", "commands": [{"command": "node.set", "params": {"ids": [node_id], "props": {"x": nx, "y": ny}}}]})
        return {"x": nx, "y": ny, "parentId": 0, "updatedContainer": _fetch_container_snapshot(mcp_port, doc_id, node_id)}

    nmap, pmap, _ = _index_frame_tree(search_tree)
    orig_node = nmap.get(node_id)
    if not orig_node:
        raise RuntimeError(f"Asset #{node_id} not found in container")

    # FigCraft x/y are relative to the enclosing FRAME/COMPONENT/SECTION (groups don't count!)
    cur_p = pmap.get(node_id, 0)
    while cur_p and (nmap.get(cur_p) or {}).get("type") not in ("FRAME", "COMPONENT", "SECTION"):
        cur_p = pmap.get(cur_p, 0)
    parent_node = nmap.get(cur_p) if cur_p else search_tree
    parent_id = int(parent_node["id"])

    orig_ab = orig_node.get("absoluteBounds") or {}
    par_ab = parent_node.get("absoluteBounds") or {}
    if orig_ab.get("x") is not None and par_ab.get("x") is not None:
        cur_rel_x = float(orig_ab["x"]) - float(par_ab["x"])
        cur_rel_y = float(orig_ab["y"]) - float(par_ab["y"])
    else:
        cur_rel_x = float(orig_node.get("x") or 0.0)
        cur_rel_y = float(orig_node.get("y") or 0.0)

    new_x = round(cur_rel_x + dx, 1)
    new_y = round(cur_rel_y + dy, 1)
    orig_w = float(orig_ab.get("width") or orig_node.get("width") or 0.0)
    orig_h = float(orig_ab.get("height") or orig_node.get("height") or 0.0)

    move_props: dict = {"x": new_x, "y": new_y}
    if parent_node.get("layout") and not orig_node.get("absolute"):
        move_props["absolute"] = True
        sizing = orig_node.get("sizing") or {}
        if isinstance(sizing, dict):
            if sizing.get("horizontal") == "fill" and orig_w > 0:
                move_props["sizingH"] = "fixed"
                move_props["width"] = round(orig_w, 1)
            if sizing.get("vertical") == "fill" and orig_h > 0:
                move_props["sizingV"] = "fixed"
                move_props["height"] = round(orig_h, 1)

    cmds: list[dict] = [{"command": "node.set", "params": {"ids": [node_id], "props": move_props}}]

    # Unclip ANY ancestor container (including parent_node, isolate_root_id, AND enclosing screen root_frame_id!) that the moved asset overflows so it NEVER gets clipped invisible!
    anc_id = parent_id
    new_abs_x = float(par_ab.get("x") or 0.0) + new_x
    new_abs_y = float(par_ab.get("y") or 0.0) + new_y
    unclipped_ids: list[int] = []
    while anc_id and anc_id in nmap:
        anc = nmap[anc_id]
        if anc.get("clip") or (anc.get("clip") is None and anc.get("type") in ("FRAME", "COMPONENT", "SECTION")):
            aab = anc.get("absoluteBounds") or {}
            ax, ay = float(aab.get("x") or 0.0), float(aab.get("y") or 0.0)
            aw, ah = float(aab.get("width") or 0.0), float(aab.get("height") or 0.0)
            if new_abs_x < ax or new_abs_y < ay or (new_abs_x + orig_w) > (ax + aw) or (new_abs_y + orig_h) > (ay + ah):
                unclipped_ids.append(anc_id)
        anc_id = pmap.get(anc_id, 0)
    if unclipped_ids:
        cmds.append({"command": "node.set", "params": {"ids": unclipped_ids, "props": {"clip": False}}})

    _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Drag Move Asset", "commands": cmds})
    snap_id = root_frame_id if (root_frame_id > 0 and root_frame_id in nmap) else (isolate_root_id if (isolate_root_id > 0) else parent_id)
    return {
        "x": new_x,
        "y": new_y,
        "parentId": parent_id,
        "updatedContainer": _fetch_container_snapshot(mcp_port, doc_id, snap_id),
    }


def _execute_resize_node(
    mcp_port: int,
    doc_id: int,
    node_id: int,
    new_width: float,
    new_height: float,
    resize_w: bool = True,
    resize_h: bool = True,
    dx: float = 0.0,
    dy: float = 0.0,
    root_frame_id: int = 0,
    isolate_root_id: int = 0,
) -> dict:
    search_tree = None
    if root_frame_id > 0 and root_frame_id != node_id:
        search_tree = _fetch_container_snapshot(mcp_port, doc_id, root_frame_id)
    if (not search_tree or node_id not in _index_frame_tree(search_tree)[0]) and isolate_root_id > 0 and isolate_root_id != node_id:
        search_tree = _fetch_container_snapshot(mcp_port, doc_id, isolate_root_id)
    if not search_tree or node_id not in _index_frame_tree(search_tree)[0]:
        enc = _find_enclosing_frame_on_page(mcp_port, doc_id, node_id)
        if enc and int(enc.get("id") or 0) != node_id:
            search_tree = enc

    orig_node = None
    parent_node = None
    if search_tree:
        nmap, pmap, _ = _index_frame_tree(search_tree)
        orig_node = nmap.get(node_id)
        if orig_node:
            cur_p = pmap.get(node_id, 0)
            while cur_p and (nmap.get(cur_p) or {}).get("type") not in ("FRAME", "COMPONENT", "SECTION"):
                cur_p = pmap.get(cur_p, 0)
            parent_node = nmap.get(cur_p) if cur_p else search_tree
            if parent_node and int(parent_node.get("id") or 0) == node_id:
                parent_node = None

    if not orig_node:
        orig_node = _mcp_call_json(
            mcp_port,
            "get_node",
            {"document": doc_id, "id": node_id, "depth": 0, "fields": ["name", "type", "x", "y", "width", "height", "absoluteBounds", "layout", "sizing", "absolute"]},
        )
        if not isinstance(orig_node, dict) or not orig_node.get("id"):
            raise RuntimeError(f"Asset #{node_id} not found")

    ntype = str(orig_node.get("type") or "").upper()
    props: dict = {}
    if resize_w and new_width > 0:
        props["width"] = round(max(8.0, float(new_width)), 1)
        if parent_node is not None or orig_node.get("layout"):
            props["sizingH"] = "fixed"
        if ntype == "TEXT":
            props["textAutoResize"] = "none" if resize_h else "height"
    if resize_h and new_height > 0:
        props["height"] = round(max(8.0, float(new_height)), 1)
        if parent_node is not None or orig_node.get("layout"):
            props["sizingV"] = "fixed"
        if ntype == "TEXT":
            props["textAutoResize"] = "none"

    if (abs(dx) >= 0.2 or abs(dy) >= 0.2):
        if parent_node is None:
            oab = orig_node.get("absoluteBounds") or {}
            cx = float(orig_node.get("x") if orig_node.get("x") is not None else (oab.get("x") or 0.0))
            cy = float(orig_node.get("y") if orig_node.get("y") is not None else (oab.get("y") or 0.0))
            if resize_w and abs(dx) >= 0.2:
                props["x"] = round(cx + dx, 1)
            if resize_h and abs(dy) >= 0.2:
                props["y"] = round(cy + dy, 1)
        elif not parent_node.get("layout") or orig_node.get("absolute"):
            oab = orig_node.get("absoluteBounds") or {}
            pab = parent_node.get("absoluteBounds") or {}
            if oab.get("x") is not None and pab.get("x") is not None:
                cur_rel_x = float(oab["x"]) - float(pab["x"])
                cur_rel_y = float(oab["y"]) - float(pab["y"])
            else:
                cur_rel_x = float(orig_node.get("x") or 0.0)
                cur_rel_y = float(orig_node.get("y") or 0.0)
            if resize_w and abs(dx) >= 0.2:
                props["x"] = round(cur_rel_x + dx, 1)
            if resize_h and abs(dy) >= 0.2:
                props["y"] = round(cur_rel_y + dy, 1)

    if props:
        resize_cmds: list[dict] = [{"command": "node.set", "params": {"ids": [node_id], "props": props}}]
        if search_tree and parent_node is not None:
            oab = orig_node.get("absoluteBounds") or {}
            pab = parent_node.get("absoluteBounds") or {}
            final_w = float(props.get("width") or oab.get("width") or orig_node.get("width") or 0.0)
            final_h = float(props.get("height") or oab.get("height") or orig_node.get("height") or 0.0)
            final_abs_x = (float(pab.get("x") or 0.0) + float(props["x"])) if "x" in props else float(oab.get("x") or 0.0)
            final_abs_y = (float(pab.get("y") or 0.0) + float(props["y"])) if "y" in props else float(oab.get("y") or 0.0)
            nmap_r, pmap_r, _ = _index_frame_tree(search_tree)
            anc_r = int(parent_node["id"])
            unclip_r: list[int] = []
            while anc_r and anc_r in nmap_r:
                anc_n = nmap_r[anc_r]
                if anc_n.get("clip") or (anc_n.get("clip") is None and anc_n.get("type") in ("FRAME", "COMPONENT", "SECTION")):
                    aab = anc_n.get("absoluteBounds") or {}
                    ax, ay = float(aab.get("x") or 0.0), float(aab.get("y") or 0.0)
                    aw, ah = float(aab.get("width") or 0.0), float(aab.get("height") or 0.0)
                    if final_abs_x < ax or final_abs_y < ay or (final_abs_x + final_w) > (ax + aw) or (final_abs_y + final_h) > (ay + ah):
                        unclip_r.append(anc_r)
                anc_r = pmap_r.get(anc_r, 0)
            if unclip_r:
                resize_cmds.append({"command": "node.set", "params": {"ids": unclip_r, "props": {"clip": False}}})
        _mcp_call_raw(
            mcp_port,
            "batch",
            {"document": doc_id, "label": "Resize Component", "commands": resize_cmds},
        )

    snap_id = root_frame_id if (root_frame_id > 0 and search_tree and int(search_tree.get("id") or 0) == root_frame_id) else (isolate_root_id if isolate_root_id > 0 else (root_frame_id if root_frame_id > 0 else (int(parent_node["id"]) if parent_node else node_id)))
    updated_container = _fetch_container_snapshot(mcp_port, doc_id, snap_id) if snap_id > 0 else None
    resized_node = _fetch_container_snapshot(mcp_port, doc_id, node_id)
    return {
        "width": props.get("width"),
        "height": props.get("height"),
        "updatedContainer": updated_container,
        "resizedNode": resized_node,
    }


def _execute_create_block(
    mcp_port: int,
    doc_id: int,
    frame_id: int,
    preset: str,
    target_id: int,
    place_mode: str,
    free_drag: bool = False,
    isolate_root_id: int = 0,
) -> dict:
    frame_node = _mcp_call_json(
        mcp_port,
        "get_node",
        {
            "document": doc_id,
            "id": frame_id,
            "depth": 12,
            "fields": _STUDIO_TREE_FIELDS,
        },
    )
    if not isinstance(frame_node, dict) or not frame_node.get("id"):
        raise RuntimeError(f"Frame #{frame_id} not found")

    # If the user isolated a leaf node (e.g. TEXT/RECTANGLE), step up to its enclosing FRAME so adding a block succeeds on the same layer!
    if preset not in ("screen", "modal") and frame_node.get("type") not in ("FRAME", "COMPONENT", "SECTION"):
        enc_frame = _find_enclosing_frame_on_page(mcp_port, doc_id, frame_id)
        if enc_frame and enc_frame.get("id"):
            frame_node = enc_frame
            frame_id = int(enc_frame["id"])
            if target_id == 0:
                target_id = frame_id

    pal = _derive_screen_palette(frame_node)
    fw = float((frame_node.get("absoluteBounds") or {}).get("width") or frame_node.get("width") or 390.0)
    fh = float((frame_node.get("absoluteBounds") or {}).get("height") or frame_node.get("height") or 844.0)

    if preset in ("screen", "modal"):
        insp = _mcp_call_json(
            mcp_port,
            "inspect_document",
            {"document": doc_id, "allPages": True, "depth": 1, "fields": ["name", "type", "x", "y", "width", "height", "absoluteBounds"]},
        )
        target_page_id = 0
        max_right = 60.0
        anchor_y = 180.0
        frame_cnt = 0
        for pg in (insp.get("pages") or []):
            chs = pg.get("children") or []
            has_cur = any(int(c.get("id") or 0) == frame_id for c in chs)
            if has_cur or (not target_page_id and not str(pg.get("name") or "").startswith("00")):
                target_page_id = int(pg["id"])
                frame_cnt = sum(1 for c in chs if c.get("type") == "FRAME")
                rights = []
                for c in chs:
                    if c.get("type") != "FRAME":
                        continue
                    ab = c.get("absoluteBounds") or {}
                    cx = float(ab.get("x") if ab.get("x") is not None else (c.get("x") or 0.0))
                    cy = float(ab.get("y") if ab.get("y") is not None else (c.get("y") or 0.0))
                    cw = float(ab.get("width") or c.get("width") or fw)
                    rights.append(cx + cw)
                    if int(c.get("id") or 0) == frame_id:
                        anchor_y = cy
                if rights:
                    max_right = max(rights) + 100.0
                if has_cur:
                    break

        is_mod = preset == "modal"
        nf_w = int(min(fw - 32, 360 if fw < 700 else 520)) if is_mod else int(fw)
        nf_h = 310 if is_mod else int(fh)
        nf_name = f"Modal · Custom Overlay {frame_cnt + 1}" if is_mod else f"Screen · Custom View {frame_cnt + 1}"
        hdr_btn_lbl = "✕ Close" if is_mod else "← Back"

        cmds = [
            {
                "command": "node.create",
                "as": "nf_root",
                "params": {
                    "type": "frame",
                    "name": nf_name,
                    "parent": target_page_id or None,
                    "x": int(round(max_right)),
                    "y": int(round(anchor_y)),
                    "width": nf_w,
                    "height": nf_h,
                    "select": False,
                    "props": {
                        "fill": pal["card"] if is_mod else pal["bg"],
                        "stroke": pal["border"],
                        "strokeWeight": 1,
                        "cornerRadius": 16 if is_mod else 0,
                        "layout": "vertical",
                        "padding": [18, 16, 18, 16],
                        "gap": 12,
                    },
                },
            },
            {
                "command": "node.create",
                "as": "nf_hdr",
                "params": {
                    "type": "frame",
                    "name": "Header Row",
                    "parent": {"$ref": "nf_root"},
                    "width": nf_w - 32,
                    "height": 34,
                    "select": False,
                    "props": {
                        "fill": "none",
                        "layout": "horizontal",
                        "mainAlign": "spaceBetween",
                        "crossAlign": "center",
                        "sizingH": "fill",
                        "sizingV": "hug",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Title",
                    "text": "Custom Modal" if is_mod else "New Custom Screen",
                    "parent": {"$ref": "nf_hdr"},
                    "select": False,
                    "props": {"fontSize": 16, "fontStyle": "Bold", "fill": pal["text"]},
                },
            },
            {
                "command": "node.create",
                "as": "nf_nav_btn",
                "params": {
                    "type": "frame",
                    "name": f"Pill · {hdr_btn_lbl}",
                    "parent": {"$ref": "nf_hdr"},
                    "width": 76,
                    "height": 28,
                    "select": False,
                    "props": {
                        "fill": pal["panel"],
                        "stroke": pal["border"],
                        "strokeWeight": 1,
                        "cornerRadius": 999,
                        "layout": "horizontal",
                        "padding": [5, 11, 5, 11],
                        "mainAlign": "center",
                        "crossAlign": "center",
                        "sizingH": "hug",
                        "sizingV": "hug",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": hdr_btn_lbl,
                    "text": hdr_btn_lbl,
                    "parent": {"$ref": "nf_nav_btn"},
                    "select": False,
                    "props": {"fontSize": 11, "fontStyle": "Bold", "fill": pal["text"]},
                },
            },
            {
                "command": "proto.interaction.add",
                "params": {
                    "id": {"$ref": "nf_nav_btn"},
                    "action": {"type": "closeOverlay" if is_mod else "back"},
                },
            },
            {
                "command": "node.create",
                "as": "nf_body",
                "params": {
                    "type": "frame",
                    "name": "Body Container",
                    "parent": {"$ref": "nf_root"},
                    "width": nf_w - 32,
                    "height": 140,
                    "select": False,
                    "props": {
                        "fill": pal["panel"],
                        "stroke": pal["border"],
                        "strokeWeight": 1,
                        "cornerRadius": 12,
                        "layout": "vertical",
                        "padding": [12, 12, 12, 12],
                        "gap": 6,
                        "sizingH": "fill",
                        "sizingV": "hug",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Starter Heading",
                    "text": "Drop blocks here with 1 tap",
                    "parent": {"$ref": "nf_body"},
                    "select": False,
                    "props": {"fontSize": 13, "fontStyle": "Bold", "fill": pal["text"], "sizingH": "fill"},
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Starter Subtitle",
                    "text": "Click any layer or tap + Button / + Card / + Pill in the Live Screen Editor.",
                    "parent": {"$ref": "nf_body"},
                    "select": False,
                    "props": {"fontSize": 11, "fill": pal["muted"], "sizingH": "fill"},
                },
            },
            {
                "command": "node.create",
                "as": "nf_cta",
                "params": {
                    "type": "frame",
                    "name": "Btn · Primary Action",
                    "parent": {"$ref": "nf_root"},
                    "width": nf_w - 32,
                    "height": 42,
                    "select": False,
                    "props": {
                        "fill": pal["accent"],
                        "stroke": pal["accent"],
                        "strokeWeight": 1,
                        "cornerRadius": 10,
                        "layout": "horizontal",
                        "padding": [10, 16, 10, 16],
                        "mainAlign": "center",
                        "crossAlign": "center",
                        "sizingH": "fill",
                        "sizingV": "hug",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Primary Action",
                    "text": "Confirm" if is_mod else "Continue",
                    "parent": {"$ref": "nf_cta"},
                    "select": False,
                    "props": {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["btnText"]},
                },
            },
        ]
        batch_res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": f"Create {nf_name}", "commands": cmds})
        new_fid = _extract_batch_alias_id(cmds, batch_res, "nf_root")
        return {"newFrameId": new_fid, "isModal": is_mod}

    node_map, parent_map, idx_map = _index_frame_tree(frame_node)
    parent_id = frame_id
    insert_idx: int | None = None
    ref_sibling: dict | None = None
    ref_above = False

    if place_mode == "iso_root":
        # Keep added assets directly on the isolated component's own layer!
        parent_id = frame_id
    elif target_id and target_id in node_map and target_id != frame_id:
        tnode = node_map[target_id]
        ttype = tnode.get("type") or ""
        tname = tnode.get("name") or ""
        th = float((tnode.get("absoluteBounds") or {}).get("height") or tnode.get("height") or 0.0)
        can_contain = ttype in ("FRAME", "COMPONENT", "SECTION")
        looks_atomic = (
            not can_contain
            or bool(re.match(r"^(Btn|Pill|Chip|Input|Badge|Icon|Tab|Toggle|Back)\b", tname, re.I))
            or (th <= 54.0 and not re.search(r"\b(Row|Card|Section|Body|Panel|Content|Header|Footer|List|Bar|Container)\b", tname, re.I))
        )
        # New assets spawn NEXT TO the selected asset (above it by default), never on top of it.
        # Only an explicit "inside" mode drops the block into the selected container.
        use_inside = can_contain and place_mode == "inside"
        if use_inside:
            parent_id = target_id
        else:
            cur_t = target_id
            pid = parent_map.get(cur_t, frame_id)
            while pid != frame_id and (node_map.get(pid) or {}).get("type") not in ("FRAME", "COMPONENT", "SECTION"):
                cur_t = pid
                pid = parent_map.get(cur_t, frame_id)
            parent_id = pid
            ref_above = place_mode != "after"
            insert_idx = idx_map.get(cur_t, 0) + (0 if ref_above else 1)
            ref_sibling = node_map.get(cur_t)
    elif not isolate_root_id:
        if not frame_node.get("layout"):
            for ch in (frame_node.get("children") or []):
                if ch.get("visible") is False or ch.get("type") != "FRAME":
                    continue
                cw = float((ch.get("absoluteBounds") or {}).get("width") or ch.get("width") or 0.0)
                ch_h = float((ch.get("absoluteBounds") or {}).get("height") or ch.get("height") or 0.0)
                if ch.get("layout") == "vertical" and cw >= fw * 0.72 and ch_h >= fh * 0.35:
                    parent_id = int(ch["id"])
                    break

    parent_node = node_map.get(parent_id, frame_node)
    p_layout = parent_node.get("layout")
    if isinstance(p_layout, dict):
        p_layout = p_layout.get("mode") or p_layout.get("type") or "vertical"
    parent_has_auto = p_layout in ("vertical", "horizontal", "grid")
    use_abs_free = bool(free_drag and parent_has_auto)
    is_auto = parent_has_auto and not use_abs_free
    is_horiz = p_layout == "horizontal" and not use_abs_free
    par_ab = parent_node.get("absoluteBounds") or {}
    pw = float(par_ab.get("width") or parent_node.get("width") or fw)
    ph = float(par_ab.get("height") or parent_node.get("height") or fh)
    blk_w = max(60, int(min(pw - 16, 342 if pw < 650 else 380)))

    free_x, free_y = 12, 20
    if not is_auto:
        px0 = float(par_ab.get("x") or 0.0)
        py0 = float(par_ab.get("y") or 0.0)
        if ref_sibling is not None:
            sab = ref_sibling.get("absoluteBounds") or {}
            sx = (float(sab["x"]) - px0) if sab.get("x") is not None else float(ref_sibling.get("x") or 12.0)
            sy = (float(sab["y"]) - py0) if sab.get("y") is not None else float(ref_sibling.get("y") or 16.0)
            sh = float(sab.get("height") or ref_sibling.get("height") or 40.0)
            est_h = {"button": 44, "pill": 32, "text": 22, "card": 84, "input": 44, "badge": 36}.get(preset, 48)
            free_x = int(max(6, min(max(8, pw - 48), sx)))
            if ref_above and sy - est_h - 10 >= 6:
                free_y = int(sy - est_h - 10)
            else:
                free_y = int(max(6, min(max(12, ph - 44), sy + sh + 10)))
        else:
            lowest_bottom = 14.0
            vis_kids = [c for c in (parent_node.get("children") or []) if c.get("visible") is not False]
            for ch in vis_kids:
                cab = ch.get("absoluteBounds") or {}
                cw = float(cab.get("width") or ch.get("width") or 0.0)
                ch_h = float(cab.get("height") or ch.get("height") or 0.0)
                if cw >= pw * 0.96 and ch_h >= ph * 0.92:
                    continue
                cy = (float(cab["y"]) - py0) if cab.get("y") is not None else float(ch.get("y") or 0.0)
                if cy + ch_h < ph - 48:
                    lowest_bottom = max(lowest_bottom, cy + ch_h + 10.0)
            if lowest_bottom > ph - 52:
                lowest_bottom = min(max(12.0, ph - 54.0), 16.0 + (len(vis_kids) % 6) * 38.0)
            free_x = max(8, int((pw - blk_w) / 2)) if pw > blk_w + 16 else 8
            free_y = int(max(8, min(max(12, ph - 50), lowest_bottom)))

    def _base_params(btype: str, bname: str, w: int, h: int, props: dict, extra: dict | None = None) -> dict:
        merged_props = dict(props)
        if use_abs_free:
            merged_props["absolute"] = True
        p: dict = {"type": btype, "name": bname, "parent": parent_id, "select": False, "props": merged_props}
        if btype != "text":
            p["width"] = w
            p["height"] = h
        if is_auto and insert_idx is not None:
            p["index"] = insert_idx
        if not is_auto:
            p["x"] = max(6, int((pw - w) / 2)) if (btype != "text" and pw > w + 14 and ref_sibling is None) else free_x
            p["y"] = free_y
        if extra:
            p.update(extra)
        return p

    fill_h_mode = "fill" if (is_auto and not is_horiz) else ("hug" if is_horiz else "fixed")
    cmds: list[dict] = []

    if preset == "button":
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("frame", "Btn · Action Button", blk_w if not is_horiz else 140, 44, {
                    "fill": pal["accent"],
                    "stroke": pal["accent"],
                    "strokeWeight": 1,
                    "cornerRadius": 10,
                    "layout": "horizontal",
                    "padding": [10, 16, 10, 16],
                    "mainAlign": "center",
                    "crossAlign": "center",
                    "sizingH": fill_h_mode,
                    "sizingV": "hug",
                }),
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Button Label",
                    "text": "Action Button",
                    "parent": {"$ref": "blk_root"},
                    "select": False,
                    "props": {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["btnText"]},
                },
            },
        ]
    elif preset == "pill":
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("frame", "Pill · Action Chip", 118, 30, {
                    "fill": pal["panel"],
                    "stroke": pal["accent"],
                    "strokeWeight": 1,
                    "cornerRadius": 999,
                    "layout": "horizontal",
                    "padding": [6, 14, 6, 14],
                    "gap": 6,
                    "mainAlign": "center",
                    "crossAlign": "center",
                    "sizingH": "hug",
                    "sizingV": "hug",
                }),
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Pill Label",
                    "text": "✦ Action Pill",
                    "parent": {"$ref": "blk_root"},
                    "select": False,
                    "props": {"fontSize": 11, "fontStyle": "Bold", "fill": pal["accent"]},
                },
            },
        ]
    elif preset == "text":
        t_props = {"fontSize": 14, "fontStyle": "Bold", "fill": pal["text"]}
        if is_auto and not is_horiz:
            t_props["sizingH"] = "fill"
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("text", "Text · Label", blk_w, 22, t_props, {"text": "Editable Text Block"}),
            },
        ]
    elif preset == "input":
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("frame", "Input · Search Field", blk_w, 42, {
                    "fill": pal["panel"],
                    "stroke": pal["border"],
                    "strokeWeight": 1,
                    "cornerRadius": 10,
                    "layout": "horizontal",
                    "padding": [10, 12, 10, 12],
                    "gap": 8,
                    "crossAlign": "center",
                    "sizingH": "fill" if (is_auto and not is_horiz) else "fixed",
                    "sizingV": "hug",
                }),
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Icon",
                    "text": "⌕",
                    "parent": {"$ref": "blk_root"},
                    "select": False,
                    "props": {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["accent"]},
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Placeholder",
                    "text": "Search or enter value…",
                    "parent": {"$ref": "blk_root"},
                    "select": False,
                    "props": {"fontSize": 12, "fill": pal["muted"], "sizingH": "fill"},
                },
            },
        ]
    elif preset == "badge":
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("frame", "Badge · Icon", 36, 36, {
                    "fill": pal["panel"],
                    "stroke": pal["accent"],
                    "strokeWeight": 1,
                    "cornerRadius": 10,
                    "layout": "horizontal",
                    "mainAlign": "center",
                    "crossAlign": "center",
                    "sizingH": "fixed",
                    "sizingV": "fixed",
                }),
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Glyph",
                    "text": "★",
                    "parent": {"$ref": "blk_root"},
                    "select": False,
                    "props": {"fontSize": 14, "fontStyle": "Bold", "fill": pal["accent"]},
                },
            },
        ]
    else:  # "card" default
        cmds = [
            {
                "command": "node.create",
                "as": "blk_root",
                "params": _base_params("frame", "Card · Content Row", blk_w, 66, {
                    "fill": pal["card"],
                    "stroke": pal["border"],
                    "strokeWeight": 1,
                    "cornerRadius": 12,
                    "layout": "horizontal",
                    "padding": [10, 12, 10, 12],
                    "gap": 10,
                    "crossAlign": "center",
                    "sizingH": "fill" if (is_auto and not is_horiz) else "fixed",
                    "sizingV": "hug",
                }),
            },
            {
                "command": "node.create",
                "as": "blk_ic",
                "params": {
                    "type": "frame",
                    "name": "Icon Box",
                    "parent": {"$ref": "blk_root"},
                    "width": 34,
                    "height": 34,
                    "select": False,
                    "props": {
                        "fill": pal["panel"],
                        "cornerRadius": 9,
                        "layout": "horizontal",
                        "mainAlign": "center",
                        "crossAlign": "center",
                        "sizingH": "fixed",
                        "sizingV": "fixed",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Icon",
                    "text": "✦",
                    "parent": {"$ref": "blk_ic"},
                    "select": False,
                    "props": {"fontSize": 13, "fontStyle": "Bold", "fill": pal["accent"]},
                },
            },
            {
                "command": "node.create",
                "as": "blk_col",
                "params": {
                    "type": "frame",
                    "name": "Card Body",
                    "parent": {"$ref": "blk_root"},
                    "width": max(80, blk_w - 68),
                    "height": 40,
                    "select": False,
                    "props": {
                        "fill": "none",
                        "layout": "vertical",
                        "gap": 2,
                        "sizingH": "fill",
                        "sizingV": "hug",
                    },
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Card Title",
                    "text": "New Card Row",
                    "parent": {"$ref": "blk_col"},
                    "select": False,
                    "props": {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["text"], "sizingH": "fill"},
                },
            },
            {
                "command": "node.create",
                "params": {
                    "type": "text",
                    "name": "Card Subtitle",
                    "text": "Click to edit text, colors, or link",
                    "parent": {"$ref": "blk_col"},
                    "select": False,
                    "props": {"fontSize": 10.5, "fill": pal["muted"], "sizingH": "fill"},
                },
            },
        ]

    batch_res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": f"Place {preset.title()} Block", "commands": cmds})
    new_nid = _extract_batch_alias_id(cmds, batch_res, "blk_root")
    snap_id = isolate_root_id if isolate_root_id > 0 else frame_id
    updated_container = _fetch_container_snapshot(mcp_port, doc_id, snap_id)
    created_node = _fetch_container_snapshot(mcp_port, doc_id, new_nid) if new_nid else None
    return {
        "newNodeId": new_nid,
        "parentId": parent_id,
        "updatedContainer": updated_container,
        "createdNode": created_node,
    }


def _execute_place_ai_asset(
    mcp_port: int,
    doc_id: int,
    cfg: dict,
    prompt: str,
    preset: str = "icon",
    asset_name: str = "",
    place_in_figcraft: bool = True,
    apply_as_fill: bool = False,
    sync_to_code: bool = True,
    frame_id: int = 0,
    target_id: int = 0,
    place_mode: str = "auto",
    free_drag: bool = False,
    isolate_root_id: int = 0,
) -> dict:
    from ai_asset_gen import generate_ui_asset

    gen = generate_ui_asset(
        cfg=cfg,
        prompt=prompt,
        preset=preset,
        asset_name=asset_name,
        sync_to_code=sync_to_code,
    )
    png_path = gen["publicPngPath"]
    slug = gen["slug"]
    spec = gen["spec"]
    app_id = gen["appId"]
    preview_url = f"/api/proto/asset-preview?appId={urllib.parse.quote(app_id)}&file={urllib.parse.quote(slug + '.png')}&t={int(time.time())}"

    asset_info = {
        "slug": slug,
        "preset": gen["preset"],
        "engineUsed": gen["engineUsed"],
        "publicPngPath": png_path,
        "gdriveBackupPath": gen.get("gdriveBackupPath"),
        "previewUrl": preview_url,
        "codebase": gen.get("codebase") or {},
    }

    if not place_in_figcraft or frame_id <= 0:
        return {
            "placedInFigcraft": False,
            "newNodeId": 0,
            "asset": asset_info,
        }

    # Option A: Paint directly as an image fill onto an existing selected layer
    if apply_as_fill and target_id > 0:
        _mcp_call_json(
            mcp_port,
            "run_command",
            {
                "document": doc_id,
                "command": "image.place",
                "params": {"path": png_path, "target": target_id, "mode": "fill"},
            },
        )
        snap_id = isolate_root_id if isolate_root_id > 0 else frame_id
        updated_container = _fetch_container_snapshot(mcp_port, doc_id, snap_id)
        created_node = _fetch_container_snapshot(mcp_port, doc_id, target_id)
        return {
            "placedInFigcraft": True,
            "newNodeId": target_id,
            "parentId": frame_id,
            "updatedContainer": updated_container,
            "createdNode": created_node,
            "asset": asset_info,
        }

    # Option B: Drop as a crisp rounded image layer inside the target container
    frame_node = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": frame_id, "depth": 12, "fields": _STUDIO_TREE_FIELDS})
    if not isinstance(frame_node, dict) or not frame_node.get("id"):
        raise RuntimeError(f"Frame #{frame_id} not found")

    if frame_node.get("type") not in ("FRAME", "COMPONENT", "SECTION"):
        enc_frame = _find_enclosing_frame_on_page(mcp_port, doc_id, frame_id)
        if enc_frame and enc_frame.get("id"):
            frame_node = enc_frame
            frame_id = int(enc_frame["id"])

    pal = _derive_screen_palette(frame_node)
    fw = float((frame_node.get("absoluteBounds") or {}).get("width") or frame_node.get("width") or 390.0)
    fh = float((frame_node.get("absoluteBounds") or {}).get("height") or frame_node.get("height") or 844.0)
    node_map, parent_map, idx_map = _index_frame_tree(frame_node)

    parent_id = frame_id
    insert_idx: int | None = None
    ref_sibling: dict | None = None
    ref_above = False

    if place_mode == "iso_root":
        parent_id = frame_id
    elif target_id and target_id in node_map and target_id != frame_id:
        tnode = node_map[target_id]
        ttype = tnode.get("type") or ""
        tname = tnode.get("name") or ""
        th = float((tnode.get("absoluteBounds") or {}).get("height") or tnode.get("height") or 0.0)
        can_contain = ttype in ("FRAME", "COMPONENT", "SECTION")
        looks_atomic = (
            not can_contain
            or bool(re.match(r"^(Btn|Pill|Chip|Input|Badge|Icon|Tab|Toggle|Back)\b", tname, re.I))
            or (th <= 54.0 and not re.search(r"\b(Row|Card|Section|Body|Panel|Content|Header|Footer|List|Bar|Container)\b", tname, re.I))
        )
        # New assets spawn NEXT TO the selected asset (above it by default), never on top of it.
        # Only an explicit "inside" mode drops the block into the selected container.
        use_inside = can_contain and place_mode == "inside"
        if use_inside:
            parent_id = target_id
        else:
            cur_t = target_id
            pid = parent_map.get(cur_t, frame_id)
            while pid != frame_id and (node_map.get(pid) or {}).get("type") not in ("FRAME", "COMPONENT", "SECTION"):
                cur_t = pid
                pid = parent_map.get(cur_t, frame_id)
            parent_id = pid
            ref_above = place_mode != "after"
            insert_idx = idx_map.get(cur_t, 0) + (0 if ref_above else 1)
            ref_sibling = node_map.get(cur_t)
    elif not isolate_root_id and not frame_node.get("layout"):
        for ch in (frame_node.get("children") or []):
            if ch.get("visible") is False or ch.get("type") != "FRAME":
                continue
            cw = float((ch.get("absoluteBounds") or {}).get("width") or ch.get("width") or 0.0)
            ch_h = float((ch.get("absoluteBounds") or {}).get("height") or ch.get("height") or 0.0)
            if ch.get("layout") == "vertical" and cw >= fw * 0.72 and ch_h >= fh * 0.35:
                parent_id = int(ch["id"])
                break

    parent_node = node_map.get(parent_id, frame_node)
    p_layout = parent_node.get("layout")
    if isinstance(p_layout, dict):
        p_layout = p_layout.get("mode") or p_layout.get("type") or "vertical"
    parent_has_auto = p_layout in ("vertical", "horizontal", "grid")
    use_abs_free = bool(free_drag and parent_has_auto)
    is_auto = parent_has_auto and not use_abs_free
    is_horiz = p_layout == "horizontal" and not use_abs_free
    par_ab = parent_node.get("absoluteBounds") or {}
    pw = float(par_ab.get("width") or parent_node.get("width") or fw)
    ph = float(par_ab.get("height") or parent_node.get("height") or fh)

    is_tv_wide = fw >= 820.0
    base_w = int(spec["tvFigWidth"] if is_tv_wide else spec["figWidth"])
    base_h = int(spec["tvFigHeight"] if is_tv_wide else spec["figHeight"])
    if base_w > pw - 16 and pw > 64:
        ratio = base_h / float(max(1, base_w))
        base_w = max(48, int(pw - 20))
        base_h = max(48, int(round(base_w * ratio)))

    place_params: dict = {
        "path": png_path,
        "parent": parent_id,
        "width": base_w,
        "height": base_h,
        "name": f"AI · {slug}",
        "mode": "fill",
    }
    if not is_auto:
        px0 = float(par_ab.get("x") or 0.0)
        py0 = float(par_ab.get("y") or 0.0)
        if ref_sibling is not None:
            sab = ref_sibling.get("absoluteBounds") or {}
            sx = (float(sab["x"]) - px0) if sab.get("x") is not None else float(ref_sibling.get("x") or 12.0)
            sy = (float(sab["y"]) - py0) if sab.get("y") is not None else float(ref_sibling.get("y") or 16.0)
            sh = float(sab.get("height") or ref_sibling.get("height") or 40.0)
            place_params["x"] = int(max(6, min(max(8, pw - base_w - 6), sx)))
            if ref_above and sy - base_h - 10 >= 6:
                place_params["y"] = int(sy - base_h - 10)
            else:
                place_params["y"] = int(max(6, min(max(12, ph - 48), sy + sh + 10)))
        else:
            place_params["x"] = max(8, int((pw - base_w) / 2))
            place_params["y"] = max(12, int(min(ph - base_h - 12, 24)))

    placed = _mcp_call_json(
        mcp_port,
        "run_command",
        {"document": doc_id, "command": "image.place", "params": place_params},
    )
    new_nid = int((placed or {}).get("id") or 0)
    if new_nid > 0:
        post_cmds = []
        n_props: dict = {
            "cornerRadius": int(spec.get("cornerRadius") or 12),
            "stroke": pal["border"],
            "strokeWeight": 1,
        }
        if use_abs_free:
            n_props["absolute"] = True
        elif is_auto and not is_horiz and spec.get("autoFillWidth"):
            n_props["sizingH"] = "fill"
        post_cmds.append({"command": "node.set", "params": {"ids": [new_nid], "props": n_props}})
        if is_auto and insert_idx is not None:
            post_cmds.append({"command": "node.reorder", "params": {"id": new_nid, "index": insert_idx}})
        _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": f"Style AI Asset {slug}", "commands": post_cmds})

    snap_id = isolate_root_id if isolate_root_id > 0 else frame_id
    updated_container = _fetch_container_snapshot(mcp_port, doc_id, snap_id)
    created_node = _fetch_container_snapshot(mcp_port, doc_id, new_nid) if new_nid else None
    return {
        "placedInFigcraft": True,
        "newNodeId": new_nid,
        "parentId": parent_id,
        "updatedContainer": updated_container,
        "createdNode": created_node,
        "asset": asset_info,
    }


def _send_immutable_png(handler, png: bytes) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "image/png")
    handler.send_header("Content-Length", str(len(png)))
    handler.send_header("Cache-Control", "public, max-age=31536000, immutable")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.end_headers()
    handler.wfile.write(png)


def handle_proto_http_route(handler, method: str, parsed, qs: dict) -> bool:
    path = parsed.path
    if not path.startswith("/api/proto/"):
        return False

    if method == "OPTIONS":
        handler.send_response(204)
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        handler.send_header("Access-Control-Allow-Headers", "Content-Type")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True

    if path == "/api/proto/player.js" and method == "GET":
        handler._send_bytes(200, "application/javascript; charset=utf-8", PROTO_PLAYER_JS.encode("utf-8"))
        return True

    if path == "/api/proto/ai-asset-status" and method == "GET":
        from ai_asset_gen import get_ai_asset_engine_status
        handler._send_bytes(200, "application/json; charset=utf-8", json.dumps(get_ai_asset_engine_status()).encode("utf-8"))
        return True

    if path == "/api/proto/asset-preview" and method == "GET":
        aid = re.sub(r"[^a-zA-Z0-9_-]", "", (qs.get("appId", [""])[0] or ""))
        fn = os.path.basename(qs.get("file", [""])[0] or "")
        p = Path("/root/output/figcraft/assets") / aid / fn
        if aid and fn.endswith(".png") and p.is_file():
            handler._send_bytes(200, "image/png", p.read_bytes())
        else:
            handler._send_bytes(404, "application/json", b'{"ok":false,"error":"Asset preview not found"}')
        return True

    if path == "/api/proto/ai-asset-key" and method == "POST":
        from ai_asset_gen import save_gemini_api_key
        length = int(handler.headers.get("Content-Length", "0"))
        raw_body = handler.rfile.read(length) if length > 0 else b"{}"
        data = json.loads(raw_body.decode("utf-8") or "{}")
        st_out = save_gemini_api_key(str(data.get("apiKey") or ""))
        handler._send_bytes(200, "application/json; charset=utf-8", json.dumps(st_out).encode("utf-8"))
        return True

    try:
        if method == "GET":
            app_id = (qs.get("appId", [""])[0] or "").strip()
            studio_port = int(qs.get("studioPort", ["0"])[0] or 0)
            cfg = _resolve_target_app(app_id, studio_port)
            mcp_port = int(cfg["mcpPort"])
            doc_id = _find_doc_id(mcp_port, cfg.get("documentName") or "")

            if path == "/api/proto/unsynced-state":
                sync_payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json; charset=utf-8", json.dumps(sync_payload).encode("utf-8"))
                return True

            if path == "/api/proto/node-props":
                nid = int(qs.get("id", ["0"])[0] or 0)
                node_snap = None
                if nid > 0:
                    try:
                        node_snap = _mcp_call_json(
                            mcp_port,
                            "get_node",
                            {"document": doc_id, "id": nid, "depth": 1, "fields": _STUDIO_TREE_FIELDS + ["rotation", "blend", "locked", "fontFamily", "fontStyle", "lineHeight", "letterSpacing", "textAlign", "textAutoResize", "constraints", "exports", "interactions"]},
                        )
                    except Exception:
                        node_snap = None
                handler._send_bytes(200, "application/json; charset=utf-8", json.dumps({"ok": bool(node_snap), "node": node_snap}).encode("utf-8"))
                return True

            if path == "/api/proto/page-render-bounds":
                insp_pg = _mcp_call_json(
                    mcp_port,
                    "inspect_document",
                    {
                        "document": doc_id,
                        "allPages": True,
                        "depth": 14,
                        "fields": ["name", "type", "visible", "clip", "absoluteBounds", "strokes", "strokeWeight", "strokeAlign", "effects"],
                    },
                )
                active_pid = insp_pg.get("currentPage")
                pages_all = insp_pg.get("pages") or []
                active_page = next((p for p in pages_all if p.get("id") == active_pid), (pages_all or [{}])[0])
                rb = _compute_render_bounds(active_page.get("children") or []) or {"minX": 0.0, "minY": 0.0, "width": 1200.0, "height": 800.0}
                props_map: dict[str, dict] = {}

                def _collect_props(nlist: list[dict] | None) -> None:
                    for n in (nlist or []):
                        if not isinstance(n, dict) or not n.get("id"):
                            continue
                        entry: dict = {}
                        if n.get("effects"):
                            entry["effects"] = n["effects"]
                        if n.get("strokes") and n.get("strokeWeight") and str(n.get("strokeAlign") or "inside").lower() != "inside":
                            entry["strokes"] = n["strokes"]
                            entry["strokeWeight"] = n["strokeWeight"]
                            entry["strokeAlign"] = n["strokeAlign"]
                        if n.get("clip") is not None or n.get("type") in ("FRAME", "COMPONENT", "SECTION"):
                            entry["clip"] = bool(n.get("clip", False))
                        if n.get("visible") is False:
                            entry["visible"] = False
                        if entry:
                            props_map[str(n["id"])] = entry
                        if n.get("children"):
                            _collect_props(n["children"])

                _collect_props(active_page.get("children") or [])
                all_top_nodes: list[dict] = []
                for pg_item in pages_all:
                    all_top_nodes.extend(pg_item.get("children") or [])
                sync_st = _load_or_init_app_sync_state(cfg)
                sess_changes = _compute_page_session_changes(cfg.get("id") or app_id, doc_id, cfg, all_top_nodes)
                handler._send_bytes(
                    200,
                    "application/json; charset=utf-8",
                    json.dumps({
                        "ok": True,
                        "currentPage": active_pid,
                        "pageBounds": rb,
                        "nodeRenderProps": props_map,
                        "syncedBaselineMaxId": int(sync_st.get("syncedBaselineMaxId") or 0),
                        "syncedBaselineEpoch": int(sync_st.get("syncedBaselineEpoch") or 0),
                        "syncedNodeIds": list(sync_st.get("syncedNodeIds") or []),
                        "sessionChanges": sess_changes,
                    }).encode("utf-8"),
                )
                return True

            if path == "/api/proto/bundle":
                bundle_bytes = _build_bundle_bytes(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json; charset=utf-8", bundle_bytes)
                return True

            if path == "/api/proto/manifest":
                res = _build_manifest(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json; charset=utf-8", json.dumps(res).encode("utf-8"))
                return True

            if path == "/api/proto/frame":
                fid = int(qs.get("id", ["0"])[0] or 0)
                res = _build_frame_payload(mcp_port, doc_id, fid, cfg)
                handler._send_bytes(200, "application/json; charset=utf-8", json.dumps(res).encode("utf-8"))
                return True

            if path == "/api/proto/render.png":
                fid = int(qs.get("id", ["0"])[0] or 0)
                rev = (qs.get("rev", [""])[0] or "").strip()
                png = _render_frame_png(mcp_port, doc_id, fid, rev)
                _send_immutable_png(handler, png)
                return True

        if method == "POST" and path == "/api/proto/mutate":
            length = int(handler.headers.get("Content-Length", "0"))
            raw_body = handler.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw_body.decode("utf-8") or "{}")
            app_id = str(data.get("appId") or "").strip()
            studio_port = int(data.get("studioPort") or 0)
            cfg = _resolve_target_app(app_id, studio_port)
            mcp_port = int(cfg["mcpPort"])
            doc_id = _find_doc_id(mcp_port, cfg.get("documentName") or "")
            op = str(data.get("op") or "set").strip()

            iso_snap_id = int(data.get("isolateRootId") or 0)

            eff_app_id = str(cfg.get("id") or app_id or "expo-ui")

            if op == "send_to_workbench":
                raw_ids = data.get("nodeIds") or []
                wb_ids = [int(x) for x in raw_ids if int(x or 0) > 0]
                extras = _wb_send(mcp_port, doc_id, cfg, wb_ids, make_copies=(app_id != "figcraft_android"))
                ep = _invalidate_port_cache(mcp_port)
                full_payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                full_payload.update(extras)
                full_payload.update(_wb_extras(cfg, _wb_section_page(mcp_port, doc_id, cfg)))
                full_payload["epoch"] = ep
                handler._send_bytes(200, "application/json", json.dumps(full_payload).encode("utf-8"))
                return True

            if op == "structure":
                # Edit Live: wrap / group / ungroup / auto-arrange selected layers (FigCraft commands, undoable)
                allowed = {"object.frameSelection", "object.group", "object.ungroup", "layout.suggest", "layout.add", "layout.remove"}
                cmd = str(data.get("command") or "")
                ids = [int(x) for x in (data.get("ids") or []) if str(x).lstrip("-").isdigit()][:200]
                if cmd not in allowed or not ids:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Not allowed"}')
                    return True
                params = {"ids": ids}
                if data.get("name") and cmd in ("object.frameSelection", "object.group"):
                    params["name"] = str(data.get("name"))[:80]
                if data.get("direction") and cmd in ("layout.add", "layout.suggest"):
                    params["direction"] = str(data.get("direction"))
                res = _wb_run(mcp_port, doc_id, cmd, params)
                _record_session_change(eff_app_id, doc_id, ids, "structure")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "result": res}, default=str).encode("utf-8"))
                return True

            if op in ("history_len", "revert_to"):
                # Edit Live "Revert all": undo back to the history length recorded when Edit Live was opened
                def _hist():
                    d = _mcp_call_json(mcp_port, "inspect_document", {"document": doc_id, "depth": 0}) or {}
                    h = d.get("history") or {}
                    return len(h.get("undo") or []), int(h.get("redo") or 0)
                n, _r = _hist()
                if op == "history_len":
                    handler._send_bytes(200, "application/json", json.dumps({"ok": True, "undo": n}).encode("utf-8"))
                    return True
                target = max(0, int(data.get("target") or 0))
                done = 0
                while n > target and done < 500:
                    _mcp_call_raw(mcp_port, "undo", {"document": doc_id})
                    done += 1
                    n2, _r = _hist()
                    if n2 >= n:
                        break
                    n = n2
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "undone": done, "epoch": ep}).encode("utf-8"))
                return True

            if op == "set_layout":
                # Edit Live → Layout: auto layout direction, spacing, padding, alignment (FigCraft set_properties)
                node_id = int(data.get("nodeId") or 0)
                props = {k: v for k, v in (data.get("props") or {}).items() if k in ("layout", "gap", "padding", "mainAlign", "crossAlign", "wrap")}
                if node_id <= 0 or not props:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Missing nodeId or props"}')
                    return True
                res = _mcp_call_json(mcp_port, "set_properties", {"document": doc_id, "ids": [node_id], "props": props})
                _record_session_change(eff_app_id, doc_id, [node_id], "layout")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "result": res}, default=str).encode("utf-8"))
                return True

            if op == "setvars":
                # Play: a click that changes prototype state (variables); the screen is re-rendered afterwards
                _done = 0
                for _a in (data.get("actions") or [])[:50]:
                    try:
                        _wb_run(mcp_port, doc_id, "variable.set", {"variable": _a.get("variable"), "value": _a.get("value")})
                        _done += 1
                    except Exception:
                        pass
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "set": _done}).encode("utf-8"))
                return True

            if op == "wb_pages":
                # Workbench pages: each workbench is a real page named "WB · <name>" (kept out of the app's screens).
                _act = str(data.get("action") or "list")
                _pfx = "WB \u00b7 "
                def _pages():
                    r = _wb_run(mcp_port, doc_id, "page.list", {})
                    return r if isinstance(r, list) else (r.get("pages") or [])
                def _is_wb(pid):
                    return any(int(p.get("id") or 0) == pid and str(p.get("name") or "").startswith(_pfx) for p in _pages())
                with _WB_LOCK:
                    _pid = int(data.get("pageId") or 0)
                    _nm = str(data.get("name") or "").strip()[:60]
                    if _act == "add":
                        _before = {int(p.get("id") or 0) for p in _pages()}
                        _wb_run(mcp_port, doc_id, "page.add", {"name": _pfx + (_nm or "Workbench")})
                        _new = [p for p in _pages() if int(p.get("id") or 0) not in _before]
                        _pid = int(_new[0]["id"]) if _new else 0
                        if _pid:
                            _wb_run(mcp_port, doc_id, "page.select", {"id": _pid})
                    elif _act == "rename":
                        if not _nm or not _is_wb(_pid):
                            raise RuntimeError("only a workbench page can be renamed here")
                        _wb_run(mcp_port, doc_id, "page.rename", {"id": _pid, "name": _pfx + _nm})
                    elif _act == "delete":
                        if not _is_wb(_pid):
                            raise RuntimeError("only a workbench page can be deleted here")
                        _wb_run(mcp_port, doc_id, "page.delete", {"id": _pid})
                    elif _act == "select":
                        if not any(int(p.get("id") or 0) == _pid for p in _pages()):
                            raise RuntimeError("that page no longer exists")
                        _wb_run(mcp_port, doc_id, "page.select", {"id": _pid})
                    if _act in ("add", "rename", "delete"):
                        try:
                            _auto_save_figcraft(mcp_port, doc_id, cfg)
                        except Exception:
                            pass
                    _all = _pages()
                _out = {"ok": True, "pageId": _pid,
                        "pages": [{"id": int(p.get("id") or 0), "name": str(p.get("name") or "")[len(_pfx):], "current": bool(p.get("current"))}
                                  for p in _all if str(p.get("name") or "").startswith(_pfx)],
                        "current": next((int(p.get("id") or 0) for p in _all if p.get("current")), 0),
                        "mainPages": [int(p.get("id") or 0) for p in _all if not str(p.get("name") or "").startswith(_pfx) and not p.get("divider")]}
                handler._send_bytes(200, "application/json", json.dumps(_out).encode("utf-8"))
                return True

            if op == "workbench_items":
                with _WB_LOCK:
                    _st = _load_or_init_app_sync_state(cfg)
                    _items = [int(x) for x in (_st.get("workbenchItems") or [])]
                    _act = str(data.get("action") or "")
                    if _act == "clear":
                        _items = []
                    elif _act == "remove":
                        _rm = int(data.get("nodeId") or 0)
                        _items = [x for x in _items if x != _rm]
                    _st["workbenchItems"] = _items
                    _save_app_sync_state(cfg, _st)
                    _payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json", json.dumps(_payload).encode("utf-8"))
                return True

            if op in ("workbench_open", "workbench_list", "workbench_sync", "workbench_discard", "workbench_stage", "workbench_relayout", "workbench_resize", "wb_tool", "workbench_sync_creation"):
                # The Workbench is scratch space for making assets, so it is allowed in Craftlas's own studio too
                # (the user asked for it on 2026-11-28; the old self-edit lock here returned 403).
                with _WB_LOCK:  # one Workbench operation at a time, so two quick taps can never both create a copy
                    _wb_adopt_loose(mcp_port, doc_id, cfg)
                    if op == "workbench_open":
                        out = _wb_open(mcp_port, doc_id, cfg, int(data.get("nodeId") or 0))
                    elif op == "workbench_sync":
                        out = _wb_sync(mcp_port, doc_id, cfg, eff_app_id, int(data.get("copyId") or 0))
                    elif op == "workbench_discard":
                        out = _wb_discard(mcp_port, doc_id, cfg, int(data.get("copyId") or 0))
                    elif op == "wb_tool":
                        out = _wb_tool(mcp_port, doc_id, cfg, data)
                    elif op == "workbench_sync_creation":
                        out = _wb_sync_creation(mcp_port, doc_id, cfg, eff_app_id, int(data.get("copyId") or 0))
                    elif op == "workbench_stage":
                        # Staging = the copies you plan to push into the wireframe. Just a persisted flag; nothing is changed in the document.
                        _cid = str(int(data.get("copyId") or 0))
                        _sbx = _wb_sandboxes(cfg)
                        _crx = _wb_creations(cfg)
                        if _cid in _crx:
                            _crx[_cid]["staged"] = bool(data.get("staged"))
                            _wb_save_creations(cfg, _crx)
                        elif _cid not in _sbx:
                            raise RuntimeError("no Workbench copy registered for that id")
                        else:
                            _sbx[_cid]["staged"] = bool(data.get("staged"))
                            _wb_save_sandboxes(cfg, _sbx)
                        out = {"ok": True}
                    elif op == "workbench_relayout":
                        _wb_relayout(mcp_port, doc_id, cfg)
                        out = {"ok": True}
                    elif op == "workbench_resize":
                        _sec = dict(_wb_section_state(cfg))
                        if not _sec.get("id"):
                            raise RuntimeError("there is no Workbench to resize yet")
                        _w = max(200.0, min(20000.0, float(data.get("width") or 0.0)))
                        _h = max(200.0, min(20000.0, float(data.get("height") or 0.0)))
                        _sec["manualSize"] = [round(_w, 1), round(_h, 1)]
                        _wb_save_section(cfg, _sec)
                        _wb_relayout(mcp_port, doc_id, cfg)
                        _auto_save_figcraft(mcp_port, doc_id, cfg)
                        out = {"ok": True}
                    else:
                        out = {"ok": True}
                    sbx = _wb_sandboxes(cfg)
                    out["sandboxes"] = {k: {"origRoot": v.get("origRoot"), "map": v.get("map") or {}, "captionId": int(v.get("captionId") or 0), "staged": bool(v.get("staged"))} for k, v in sbx.items()}
                    out["sectionId"] = int(_wb_section_state(cfg).get("id") or 0)
                    out["sectionTitleId"] = int(_wb_section_state(cfg).get("titleId") or 0)
                    out["sectionPage"] = _wb_section_page(mcp_port, doc_id, cfg)
                    out["creations"] = {k: {"name": v.get("name"), "kind": v.get("kind"), "staged": bool(v.get("staged")), "dest": int(v.get("dest") or 0)} for k, v in _wb_creations(cfg).items()}
                    _wst = _load_or_init_app_sync_state(cfg)
                    out["workbenchItems"] = [int(x) for x in (_wst.get("workbenchItems") or []) if str(x).lstrip("-").isdigit()]
                    out["workbenchNodes"] = _wb_item_meta(mcp_port, doc_id, _wst)
                    ep = _invalidate_port_cache(mcp_port)
                    out["epoch"] = ep
                    if op == "workbench_sync":
                        _uns = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                        if isinstance(_uns, dict):
                            _uns.setdefault("ok", True)
                            out["unsynced"] = _uns
                handler._send_bytes(200, "application/json", json.dumps(out).encode("utf-8"))
                return True

            if op == "mark_synced_to_app":
                raw_ids = data.get("nodeIds") or []
                expanded_ids: list[int] = []
                for x in raw_ids:
                    ix = int(x or 0)
                    if ix > 0:
                        expanded_ids.append(ix)
                        try:
                            sub_n = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": ix, "depth": 8, "fields": ["name"]})
                            expanded_ids.extend(_collect_subtree_ids(sub_n))
                        except Exception:
                            pass
                _mark_nodes_synced_to_app(cfg, expanded_ids)
                full_payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json", json.dumps(full_payload).encode("utf-8"))
                return True

            if op == "clear_session_changes":
                st = _load_or_init_app_sync_state(cfg)
                st["unsyncedEdits"] = {}
                _save_app_sync_state(cfg, st)
                full_payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json", json.dumps(full_payload).encode("utf-8"))
                return True

            if op == "wb_ai_plan":
                try:
                    import asset_ai
                    _ar = asset_ai.plan_asset(data.get("prompt"), data.get("mode") or "auto", data.get("context"), data.get("images"))
                except Exception as _ae:
                    _ar = {"ok": False, "error": str(_ae)}
                handler._send_bytes(200, "application/json", json.dumps(_ar).encode("utf-8"))
                return True

            if op == "help_ask":
                try:
                    import studio_help
                    _hr = studio_help.ask(data.get("question"), data.get("history"), data.get("context"), data.get("images"))
                except Exception as _he:
                    _hr = {"ok": False, "error": str(_he)}
                handler._send_bytes(200, "application/json", json.dumps(_hr).encode("utf-8"))
                return True

            if op == "undo":
                _mcp_call_raw(mcp_port, "undo", {"document": doc_id})
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id) if iso_snap_id > 0 else None
                full_payload = _build_full_unsynced_state_payload(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "updatedContainer": upd, "sessionChanges": full_payload["sessionChanges"], "syncedNodeIds": full_payload["syncedNodeIds"]}).encode("utf-8"))
                return True

            if op == "redo":
                _mcp_call_raw(mcp_port, "redo", {"document": doc_id})
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id) if iso_snap_id > 0 else None
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "updatedContainer": upd}).encode("utf-8"))
                return True

            if op == "save":
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                handler._send_bytes(200, "application/json", b'{"ok":true}')
                return True

            if op == "move_node":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                node_id = int(data.get("nodeId") or 0)
                dx = float(data.get("dx") or 0.0)
                dy = float(data.get("dy") or 0.0)
                root_frame_id = int(data.get("rootFrameId") or 0)
                if node_id <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Missing nodeId"}')
                    return True
                mv_info = _execute_move_node(mcp_port, doc_id, node_id, dx, dy, root_frame_id=root_frame_id, isolate_root_id=iso_snap_id)
                try:   # a Workbench copy you dragged by hand keeps its place when the Workbench re-lays itself out
                    _mvsb = _wb_sandboxes(cfg)
                    if str(node_id) in _mvsb:
                        _mvsb[str(node_id)]["moved"] = True
                        _wb_save_sandboxes(cfg, _mvsb)
                        with _WB_LOCK:
                            _wb_relayout(mcp_port, doc_id, cfg)    # keep the section big enough around wherever you dropped it
                except Exception:
                    pass
                sess_ch = _record_session_change(eff_app_id, doc_id, _wb_outside_ids(mcp_port, doc_id, cfg, [node_id]), "moved")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "sessionChanges": sess_ch, **mv_info}).encode("utf-8"))
                return True

            if op == "resize_node":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                node_id = int(data.get("nodeId") or 0)
                if node_id <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Missing nodeId"}')
                    return True
                new_width = float(data.get("newWidth") or 0.0)
                new_height = float(data.get("newHeight") or 0.0)
                resize_w = bool(data.get("resizeW", True))
                resize_h = bool(data.get("resizeH", True))
                dx = float(data.get("dx") or 0.0)
                dy = float(data.get("dy") or 0.0)
                root_frame_id = int(data.get("rootFrameId") or 0)
                rsz_info = _execute_resize_node(
                    mcp_port, doc_id, node_id, new_width, new_height,
                    resize_w=resize_w, resize_h=resize_h, dx=dx, dy=dy,
                    root_frame_id=root_frame_id, isolate_root_id=iso_snap_id,
                )
                sess_ch = _record_session_change(eff_app_id, doc_id, _wb_outside_ids(mcp_port, doc_id, cfg, [node_id]), "resized")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "sessionChanges": sess_ch, **rsz_info}).encode("utf-8"))
                return True

            if op == "create_block":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                preset = str(data.get("preset") or "button").strip().lower()
                frame_id = int(data.get("frameId") or 0)
                target_id = int(data.get("targetId") or 0)
                place_mode = str(data.get("placeMode") or "auto").strip().lower()
                free_drag = bool(data.get("freeDrag"))
                if frame_id <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Missing active frameId"}')
                    return True
                blk_info = _execute_create_block(
                    mcp_port, doc_id, frame_id, preset, target_id, place_mode,
                    free_drag=free_drag, isolate_root_id=iso_snap_id,
                )
                added_ids = _collect_subtree_ids(blk_info.get("createdNode")) or [int(blk_info.get("newNodeId") or blk_info.get("newFrameId") or 0)]
                sess_ch = _record_session_change(eff_app_id, doc_id, added_ids, "added")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "sessionChanges": sess_ch, **blk_info}).encode("utf-8"))
                return True

            if op == "generate_asset":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                preset = str(data.get("preset") or "icon").strip().lower()
                prompt_txt = str(data.get("prompt") or "").strip()
                asset_name = str(data.get("assetName") or "").strip()
                place_in_fc = bool(data.get("placeInFigcraft", True))
                apply_as_fill = bool(data.get("applyAsFill", False))
                sync_to_code = bool(data.get("syncToCode", True))
                frame_id = int(data.get("frameId") or 0)
                target_id = int(data.get("targetId") or 0)
                place_mode = str(data.get("placeMode") or "auto").strip().lower()
                free_drag = bool(data.get("freeDrag"))
                gen_info = _execute_place_ai_asset(
                    mcp_port=mcp_port if place_in_fc else 0,
                    doc_id=doc_id if place_in_fc else 0,
                    cfg=cfg,
                    prompt=prompt_txt,
                    preset=preset,
                    asset_name=asset_name,
                    place_in_figcraft=place_in_fc,
                    apply_as_fill=apply_as_fill,
                    sync_to_code=sync_to_code,
                    frame_id=frame_id,
                    target_id=target_id,
                    place_mode=place_mode,
                    free_drag=free_drag,
                    isolate_root_id=iso_snap_id,
                )
                sess_ch = {}
                if gen_info.get("placedInFigcraft"):
                    added_ids = _collect_subtree_ids(gen_info.get("createdNode")) or [int(gen_info.get("newNodeId") or target_id or 0)]
                    sess_ch = _record_session_change(eff_app_id, doc_id, added_ids, "modified" if apply_as_fill else "added")
                    _auto_save_figcraft(mcp_port, doc_id, cfg)
                    ep = _invalidate_port_cache(mcp_port)
                else:
                    ep = _proto_epoch_by_port.get(mcp_port, 0)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "sessionChanges": sess_ch, **gen_info}).encode("utf-8"))
                return True

            if op == "duplicate":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                node_id = int(data.get("nodeId") or 0)
                frame_id = int(data.get("frameId") or 0)
                free_drag = bool(data.get("freeDrag"))
                if node_id <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Select a layer to duplicate."}')
                    return True
                parent_node = None
                orig_node = None
                orig_idx = 0
                lookup_root = frame_id if frame_id > 0 else iso_snap_id
                if lookup_root > 0:
                    f_tree = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": lookup_root, "depth": 12, "fields": _STUDIO_TREE_FIELDS})
                    if isinstance(f_tree, dict) and f_tree.get("id"):
                        nmap, pmap, imap = _index_frame_tree(f_tree)
                        orig_node = nmap.get(node_id)
                        pid = pmap.get(node_id, 0)
                        parent_node = nmap.get(pid) if pid else None
                        orig_idx = imap.get(node_id, 0)

                dup_res = _mcp_call_json(
                    mcp_port,
                    "run_command",
                    {"document": doc_id, "command": "edit.duplicate", "params": {"ids": [node_id], "map": True}},
                )
                new_id = 0
                if isinstance(dup_res, dict):
                    mp = dup_res.get("map") or {}
                    if isinstance(mp, dict):
                        new_id = int(mp.get(str(node_id)) or mp.get(node_id) or 0)
                    if not new_id and isinstance(dup_res.get("ids"), list) and dup_res["ids"]:
                        new_id = int(dup_res["ids"][0] or 0)
                    if not new_id and dup_res.get("id"):
                        new_id = int(dup_res["id"] or 0)

                if new_id and parent_node is not None:
                    p_layout = parent_node.get("layout")
                    orig_is_abs = bool(orig_node and orig_node.get("absolute"))
                    if p_layout and not orig_is_abs and not free_drag:
                        try:
                            _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Position Cloned Block", "commands": [{"command": "node.reorder", "params": {"id": new_id, "index": orig_idx + 1}}]})
                        except Exception:
                            pass
                    elif orig_node is not None:
                        oab = orig_node.get("absoluteBounds") or {}
                        pab = parent_node.get("absoluteBounds") or {}
                        ox = (float(oab["x"]) - float(pab["x"])) if (oab.get("x") is not None and pab.get("x") is not None) else float(orig_node.get("x") or 0.0)
                        oy = (float(oab["y"]) - float(pab["y"])) if (oab.get("y") is not None and pab.get("y") is not None) else float(orig_node.get("y") or 0.0)
                        oh = float(oab.get("height") or orig_node.get("height") or 36.0)
                        ow = float(oab.get("width") or orig_node.get("width") or 120.0)
                        ph = float(pab.get("height") or parent_node.get("height") or 800.0)
                        ny = oy + min(52.0, oh + 10.0)
                        nx = ox
                        if ny > ph - 28.0:
                            ny = max(8.0, oy + 14.0)
                            nx = ox + 14.0
                        c_props: dict = {"x": round(nx, 1), "y": round(ny, 1)}
                        if p_layout:
                            c_props["absolute"] = True
                            sz = orig_node.get("sizing") or {}
                            if isinstance(sz, dict) and sz.get("horizontal") == "fill" and ow > 0:
                                c_props["sizingH"] = "fixed"
                                c_props["width"] = round(ow, 1)
                        _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Offset Cloned Block", "commands": [{"command": "node.set", "params": {"ids": [new_id], "props": c_props}}]})

                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id or lookup_root) if (iso_snap_id or lookup_root) else None
                created_n = _fetch_container_snapshot(mcp_port, doc_id, new_id) if new_id else None
                sess_ch = _record_session_change(eff_app_id, doc_id, _collect_subtree_ids(created_n) or ([new_id] if new_id else []), "added")
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "newNodeId": new_id, "epoch": ep, "sessionChanges": sess_ch, "updatedContainer": upd, "createdNode": created_n}).encode("utf-8"))
                return True

            if op == "clone_to_canvas":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                source_nid = int(data.get("sourceNodeId") or 0)
                target_pid = int(data.get("targetParentId") or 0)
                root_fid = int(data.get("rootFrameId") or target_pid or 0)
                drop_page_x = data.get("dropPageX")
                drop_page_y = data.get("dropPageY")
                fallback_local_x = float(data.get("localX") or 16.0)
                fallback_local_y = float(data.get("localY") or 16.0)
                fb_spec = data.get("fallbackSpec") or {}
                if target_pid <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Drop onto a target screen or component frame on the canvas."}')
                    return True

                pnode = _mcp_call_json(
                    mcp_port,
                    "get_node",
                    {"document": doc_id, "id": target_pid, "depth": 1, "fields": _STUDIO_TREE_FIELDS},
                )
                pab = (pnode.get("absoluteBounds") if isinstance(pnode, dict) else None) or {}
                if drop_page_x is not None and pab.get("x") is not None:
                    local_x = float(drop_page_x) - float(pab["x"])
                else:
                    local_x = fallback_local_x
                if drop_page_y is not None and pab.get("y") is not None:
                    local_y = float(drop_page_y) - float(pab["y"])
                else:
                    local_y = fallback_local_y

                new_id = 0
                orig_node = None
                if source_nid > 0:
                    try:
                        orig_node = _mcp_call_json(
                            mcp_port,
                            "get_node",
                            {"document": doc_id, "id": source_nid, "depth": 2, "fields": _STUDIO_TREE_FIELDS},
                        )
                    except Exception:
                        orig_node = None
                    if isinstance(orig_node, dict) and orig_node.get("id"):
                        try:
                            dup_res = _mcp_call_json(
                                mcp_port,
                                "run_command",
                                {"document": doc_id, "command": "edit.duplicate", "params": {"ids": [source_nid], "map": True}},
                            )
                            if isinstance(dup_res, dict):
                                mp = dup_res.get("map") or {}
                                if isinstance(mp, dict):
                                    new_id = int(mp.get(str(source_nid)) or mp.get(source_nid) or 0)
                                if not new_id and isinstance(dup_res.get("ids"), list) and dup_res["ids"]:
                                    new_id = int(dup_res["ids"][0] or 0)
                                if not new_id and dup_res.get("id"):
                                    new_id = int(dup_res["id"] or 0)
                        except Exception:
                            new_id = 0

                p_layout = pnode.get("layout") if isinstance(pnode, dict) else None
                ow = float(((orig_node or {}).get("absoluteBounds") or {}).get("width") or (orig_node or {}).get("width") or fb_spec.get("width") or 120.0)
                oh = float(((orig_node or {}).get("absoluteBounds") or {}).get("height") or (orig_node or {}).get("height") or fb_spec.get("height") or 40.0)
                pw = float(pab.get("width") or (pnode.get("width") if isinstance(pnode, dict) else 0) or 800.0)
                ph = float(pab.get("height") or (pnode.get("height") if isinstance(pnode, dict) else 0) or 600.0)
                overflows_parent = (local_x < 0.0) or (local_y < 0.0) or (local_x + ow > pw) or (local_y + oh > ph)

                if new_id > 0:
                    c_props: dict = {"x": round(local_x, 1), "y": round(local_y, 1)}
                    if p_layout:
                        c_props["absolute"] = True
                    sz = (orig_node or {}).get("sizing") or {}
                    if (isinstance(sz, dict) and sz.get("horizontal") == "fill") or p_layout:
                        if ow > 0:
                            c_props["sizingH"] = "fixed"
                            c_props["width"] = round(ow, 1)
                    if isinstance(sz, dict) and sz.get("vertical") == "fill" and oh > 0:
                        c_props["sizingV"] = "fixed"
                        c_props["height"] = round(oh, 1)
                    b_cmds: list[dict] = [
                        {"command": "node.reparent", "params": {"ids": [new_id], "parent": target_pid}},
                        {"command": "node.set", "params": {"ids": [new_id], "props": c_props}},
                    ]
                    if overflows_parent:
                        unclip_ids = []
                        for cid_cand in (target_pid, iso_snap_id, root_fid):
                            if cid_cand and cid_cand > 0 and cid_cand not in unclip_ids:
                                unclip_ids.append(cid_cand)
                        if unclip_ids:
                            b_cmds.append({"command": "node.set", "params": {"ids": unclip_ids, "props": {"clip": False}}})
                    _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Clone Context Asset onto Canvas", "commands": b_cmds})
                else:
                    # Fallback reconstruction if source node was deleted after Ctrl+C
                    raw_tp = str(fb_spec.get("type") or "FRAME").lower()
                    cr_type = "text" if raw_tp == "text" else ("ellipse" if raw_tp == "ellipse" else ("rectangle" if raw_tp == "rectangle" else "frame"))
                    f_props: dict = {}
                    if p_layout:
                        f_props["absolute"] = True
                    if fb_spec.get("fillHex"):
                        f_props["fill"] = fb_spec["fillHex"]
                    if fb_spec.get("strokeHex"):
                        f_props["stroke"] = fb_spec["strokeHex"]
                        f_props["strokeWeight"] = float(fb_spec.get("strokeWeight") or 1.0)
                    if fb_spec.get("cornerRadius") and cr_type != "text":
                        f_props["cornerRadius"] = float(fb_spec["cornerRadius"])
                    if fb_spec.get("opacity") is not None:
                        f_props["opacity"] = float(fb_spec["opacity"])
                    if cr_type == "text" and fb_spec.get("fontSize"):
                        f_props["fontSize"] = float(fb_spec["fontSize"])
                    create_params: dict = {
                        "type": cr_type,
                        "name": str(fb_spec.get("name") or "Cloned Asset"),
                        "parent": target_pid,
                        "x": round(local_x, 1),
                        "y": round(local_y, 1),
                        "width": round(ow, 1),
                        "height": round(oh, 1),
                        "select": False,
                        "props": f_props,
                    }
                    if cr_type == "text":
                        create_params["text"] = str(fb_spec.get("text") or "Label")
                    fb_cmds: list[dict] = [{"command": "node.create", "as": "ctx_clone", "params": create_params}]
                    if cr_type == "frame" and fb_spec.get("text"):
                        f_props.update({"layout": "horizontal", "mainAlign": "center", "crossAlign": "center"})
                        fb_cmds.append({
                            "command": "node.create",
                            "params": {
                                "type": "text",
                                "name": "Label",
                                "text": str(fb_spec["text"]),
                                "parent": {"$ref": "ctx_clone"},
                                "select": False,
                                "props": {
                                    "fontSize": float(fb_spec.get("fontSize") or 13.0),
                                    "fill": str(fb_spec.get("textColorHex") or "#ffffff"),
                                },
                            },
                        })
                    if overflows_parent:
                        fb_cmds.append({"command": "node.set", "params": {"ids": [target_pid], "props": {"clip": False}}})
                    fb_res = _mcp_call_json(mcp_port, "batch", {"document": doc_id, "label": "Reconstruct Context Asset onto Canvas", "commands": fb_cmds})
                    new_id = _extract_batch_alias_id(fb_cmds, fb_res, "ctx_clone")

                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id or root_fid or target_pid)
                created_n = _fetch_container_snapshot(mcp_port, doc_id, new_id) if new_id else None
                sess_ch = _record_session_change(eff_app_id, doc_id, _collect_subtree_ids(created_n) or ([new_id] if new_id else []), "added")
                handler._send_bytes(200, "application/json", json.dumps({
                    "ok": True,
                    "newNodeId": new_id,
                    "epoch": ep,
                    "sessionChanges": sess_ch,
                    "updatedContainer": upd,
                    "createdNode": created_n,
                }).encode("utf-8"))
                return True

            if op == "delete":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                node_id = int(data.get("nodeId") or 0)
                frame_id = int(data.get("frameId") or 0)
                if node_id <= 0 or (frame_id > 0 and node_id == frame_id and not data.get("allowFrameDelete")):
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Select a child block to delete (not the root screen/isolated frame)."}')
                    return True
                _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Delete Prototype Block", "commands": [{"command": "edit.delete", "params": {"ids": [node_id]}}]})
                sess_ch = _record_session_change(eff_app_id, doc_id, [], "modified", delete_ids=[node_id])
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id or frame_id) if (iso_snap_id or frame_id) else None
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "deletedId": node_id, "epoch": ep, "sessionChanges": sess_ch, "updatedContainer": upd}).encode("utf-8"))
                return True

            if op == "reorder":
                if app_id == "figcraft_android":
                    handler._send_bytes(403, "application/json", b'{"ok":false,"error":"Use Master Orchestrator (:8780) to edit FigCraft Studio itself."}')
                    return True
                node_id = int(data.get("nodeId") or 0)
                frame_id = int(data.get("frameId") or 0)
                delta = int(data.get("delta") or 0)
                if node_id <= 0 or frame_id <= 0 or delta == 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Invalid reorder request."}')
                    return True
                f_tree = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": frame_id, "depth": 12, "fields": ["name", "type"]})
                nmap, pmap, imap = _index_frame_tree(f_tree)
                pid = pmap.get(node_id, 0)
                pnode = nmap.get(pid) if pid else None
                if not pnode:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Parent container not found."}')
                    return True
                sib_cnt = len(pnode.get("children") or [])
                cur_idx = imap.get(node_id, 0)
                new_idx = max(0, min(sib_cnt - 1, cur_idx + delta))
                if new_idx != cur_idx:
                    _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Reorder Block", "commands": [{"command": "node.reorder", "params": {"id": node_id, "index": new_idx}}]})
                    _auto_save_figcraft(mcp_port, doc_id, cfg)
                sess_ch = _record_session_change(eff_app_id, doc_id, _wb_outside_ids(mcp_port, doc_id, cfg, [node_id]), "moved")
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "newIndex": new_idx, "epoch": ep, "sessionChanges": sess_ch}).encode("utf-8"))
                return True

            if op == "reparent":
                raw_from = data.get("fromIds") or []
                to_id = int(data.get("toId") or 0)
                from_ids = []
                for x in raw_from:
                    ix = int(x or 0)
                    if ix > 0 and ix != to_id and ix not in from_ids:
                        from_ids.append(ix)
                if not from_ids or to_id <= 0:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"Select at least 1 FROM asset and a TO target container."}')
                    return True

                to_node = _mcp_call_json(
                    mcp_port,
                    "get_node",
                    {"document": doc_id, "id": to_id, "depth": 1, "fields": ["name", "type", "layout", "width", "height", "absoluteBounds"]},
                )
                if isinstance(to_node, dict) and to_node.get("type") in ("TEXT", "VECTOR", "RECTANGLE", "ELLIPSE", "LINE", "STAR", "POLYGON"):
                    handler._send_bytes(400, "application/json", json.dumps({
                        "ok": False,
                        "error": f"Target '{to_node.get('name') or to_id}' is a {to_node.get('type')} leaf — choose a FRAME, GROUP, COMPONENT, or SECTION as the TO container."
                    }).encode("utf-8"))
                    return True

                _mcp_call_raw(
                    mcp_port,
                    "batch",
                    {
                        "document": doc_id,
                        "label": "Move Register Assets FROM -> TO",
                        "commands": [{"command": "node.reparent", "params": {"ids": from_ids, "parent": to_id}}],
                    },
                )
                # If destination frame is free-positioned (not Auto Layout), ensure moved assets sit inside its visible box
                if isinstance(to_node, dict) and not to_node.get("layout"):
                    tw = float((to_node.get("absoluteBounds") or {}).get("width") or to_node.get("width") or 320)
                    th = float((to_node.get("absoluteBounds") or {}).get("height") or to_node.get("height") or 200)
                    fix_cmds = []
                    for idx, fid in enumerate(from_ids):
                        try:
                            fn = _mcp_call_json(mcp_port, "get_node", {"document": doc_id, "id": fid, "depth": 0, "fields": ["x", "y", "width", "height"]})
                            fx = float(fn.get("x") or 0)
                            fy = float(fn.get("y") or 0)
                            if fx < -8 or fy < -8 or fx > tw - 8 or fy > th - 8:
                                fix_cmds.append({"command": "node.set", "params": {"ids": [fid], "props": {"x": 12, "y": min(max(8, int(th - 36)), 12 + idx * 42)}}})
                        except Exception:
                            pass
                    if fix_cmds:
                        _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Clamp Moved Assets Into TO Bounds", "commands": fix_cmds})

                sess_ch = _record_session_change(eff_app_id, doc_id, from_ids, "moved")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "movedCount": len(from_ids), "toId": to_id, "epoch": ep, "sessionChanges": sess_ch}).encode("utf-8"))
                return True

            if op == "batch_set":
                raw_ids = data.get("nodeIds") or []
                node_ids = [int(x) for x in raw_ids if int(x or 0) > 0]
                if not node_ids:
                    handler._send_bytes(400, "application/json", b'{"ok":false,"error":"No FROM assets in register."}')
                    return True
                batch_op = str(data.get("batchOp") or "set").strip()
                if batch_op == "delete":
                    _mcp_call_raw(
                        mcp_port,
                        "batch",
                        {"document": doc_id, "label": "Batch Delete Register Assets", "commands": [{"command": "edit.delete", "params": {"ids": node_ids}}]},
                    )
                    sess_ch = _record_session_change(eff_app_id, doc_id, [], "modified", delete_ids=node_ids)
                else:
                    b_props = data.get("props") or {}
                    if b_props:
                        _mcp_call_raw(
                            mcp_port,
                            "batch",
                            {"document": doc_id, "label": "Batch Modify Register Assets", "commands": [{"command": "node.set", "params": {"ids": node_ids, "props": b_props}}]},
                        )
                    sess_ch = _record_session_change(eff_app_id, doc_id, node_ids, "modified")
                _auto_save_figcraft(mcp_port, doc_id, cfg)
                ep = _invalidate_port_cache(mcp_port)
                handler._send_bytes(200, "application/json", json.dumps({"ok": True, "updatedCount": len(node_ids), "epoch": ep, "sessionChanges": sess_ch}).encode("utf-8"))
                return True

            node_id = int(data.get("nodeId") or 0)
            props = dict(data.get("props") or {})
            child_patch = data.get("childTextPatch")
            link_action = str(data.get("linkAction") or "keep").strip()
            dest_id = int(data.get("destId") or 0)

            if "fill" in props and str(props["fill"]).strip().lower() in ("none", "transparent", "clear"):
                props.pop("fill", None)
                props["fills"] = []
            if "stroke" in props and str(props["stroke"]).strip().lower() in ("none", "transparent", "clear"):
                props.pop("stroke", None)
                props["strokes"] = []
                props["strokeWeight"] = 0
            if "width" in props and float(props["width"] or 0) > 0:
                props.setdefault("sizingH", "fixed")
            if "height" in props and float(props["height"] or 0) > 0:
                props.setdefault("sizingV", "fixed")

            cmds = []
            if node_id > 0 and props:
                cmds.append({"command": "node.set", "params": {"ids": [node_id], "props": props}})
            if isinstance(child_patch, dict) and child_patch.get("id"):
                cp_props: dict = {}
                if "characters" in child_patch and child_patch["characters"] is not None:
                    cp_props["characters"] = str(child_patch["characters"])
                if child_patch.get("fontSize") is not None:
                    cp_props["fontSize"] = float(child_patch["fontSize"])
                if child_patch.get("fill"):
                    if str(child_patch["fill"]).strip().lower() in ("none", "transparent", "clear"):
                        cp_props["fills"] = []
                    else:
                        cp_props["fill"] = str(child_patch["fill"])
                if cp_props:
                    cmds.append({
                        "command": "node.set",
                        "params": {"ids": [int(child_patch["id"])], "props": cp_props},
                    })
            if node_id > 0 and link_action != "keep":
                cmds.append({"command": "proto.interaction.clear", "params": {"ids": [node_id]}})
                if link_action == "navigate" and dest_id > 0:
                    cmds.append({"command": "proto.interaction.add", "params": {"id": node_id, "dest": dest_id}})
                elif link_action == "openOverlay" and dest_id > 0:
                    cmds.append({"command": "proto.interaction.add", "params": {"id": node_id, "action": {"type": "openOverlay", "dest": dest_id}}})
                elif link_action == "closeOverlay":
                    cmds.append({"command": "proto.interaction.add", "params": {"id": node_id, "action": {"type": "closeOverlay"}}})
                elif link_action == "back":
                    cmds.append({"command": "proto.interaction.add", "params": {"id": node_id, "action": {"type": "back"}}})

            sess_ch = {}
            if cmds:
                _mcp_call_raw(mcp_port, "batch", {"document": doc_id, "label": "Live Prototype Edit", "commands": cmds})
                touch_ids = [node_id] if node_id > 0 else []
                if isinstance(child_patch, dict) and child_patch.get("id"):
                    touch_ids.append(int(child_patch["id"]))
                sess_ch = _record_session_change(eff_app_id, doc_id, _wb_outside_ids(mcp_port, doc_id, cfg, touch_ids), "modified")
                _auto_save_figcraft(mcp_port, doc_id, cfg)

            ep = _invalidate_port_cache(mcp_port)
            upd = _fetch_container_snapshot(mcp_port, doc_id, iso_snap_id) if iso_snap_id > 0 else None
            upd_node = _fetch_container_snapshot(mcp_port, doc_id, node_id) if node_id > 0 else None
            handler._send_bytes(200, "application/json", json.dumps({"ok": True, "epoch": ep, "sessionChanges": sess_ch, "updatedContainer": upd, "updatedNode": upd_node}).encode("utf-8"))
            return True

        handler._send_bytes(404, "application/json", b'{"ok":false,"error":"Unknown proto route"}')
        return True
    except Exception as exc:
        handler._send_bytes(500, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))
        return True
