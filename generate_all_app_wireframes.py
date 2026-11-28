#!/usr/bin/env python3
"""
Builds the complete 5-Layer FigCraft Wireframe + Code Connect + Prototype Graph +
O(1) Layer Registry + AI Handoff package for all 5 applications in the
"Applications" dropdown (plus AGENTS.md for expo-ui), using an ISOLATED temporary
`figcraft-cli mcp` subprocess so `figcraft-mcp.service` (127.0.0.1:8788 / Relofy)
is NEVER touched, restarted, or disturbed.

Target Applications:
  1. hextech-shield-tv   (/root/hextech-shield-tv)
  2. orchestrator_android (/root/projects/orchestrator_android)
  3. flashcards          (/root/flashcards)
  4. hextech_android     (/root/projects/hextech_android)
  5. vsc_ide             (/root/projects/vsc_ide)
"""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

FIGCRAFT_CLI = "/usr/local/bin/figcraft-cli"
PUBLIC_DIR = Path("/root/output/figcraft")
MANIFEST_PATH = Path("/opt/figcraft-mcp/apps_manifest.json")


class IsolatedFigCraftBuilder:
    """Runs a dedicated temporary `figcraft-cli mcp` stdio child process."""

    def __init__(self) -> None:
        PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
        self._seq = 0
        self.proc = subprocess.Popen(
            [FIGCRAFT_CLI, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            cwd=str(PUBLIC_DIR),
        )
        assert self.proc.stdin and self.proc.stdout
        self.proc.stdin.write(json.dumps({
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "isolated-wireframe-builder", "version": "1.0"},
            },
        }) + "\n")
        self.proc.stdin.flush()
        _ = self.proc.stdout.readline()
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=4)
            except Exception:
                self.proc.kill()

    def call_tool(self, name: str, arguments: dict | None = None):
        self._seq += 1
        assert self.proc.stdin and self.proc.stdout
        self.proc.stdin.write(json.dumps({
            "jsonrpc": "2.0",
            "id": self._seq,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("Isolated figcraft-cli mcp exited unexpectedly")
        payload = json.loads(line)
        if "error" in payload:
            raise RuntimeError(f"RPC error ({name}): {payload['error']}")
        res = payload["result"]
        if res.get("isError"):
            raise RuntimeError(f"Tool error ({name}): {res}")
        content = res.get("content", [])
        if content and content[0].get("type") == "text":
            txt = content[0]["text"]
            try:
                return json.loads(txt)
            except Exception:
                return txt
        return content

    def run_cmd(self, doc_id: int, command: str, params: dict | None = None):
        return self.call_tool("run_command", {"document": doc_id, "command": command, "params": params or {}})

    def run_batch(self, doc_id: int, label: str, commands: list[dict]) -> dict[str, int]:
        res = self.call_tool("batch", {"document": doc_id, "label": label, "commands": commands})
        aliases: dict[str, int] = {}
        if isinstance(res, list):
            for cmd, item in zip(commands, res):
                alias = cmd.get("as")
                if alias and isinstance(item, dict) and "id" in item:
                    aliases[alias] = item["id"]
        return aliases


# ============================================================================
# Declarative Auto-Layout Batch Primitives (Zero Overlap Guaranteed)
# ============================================================================

def s_frame(alias: str | None, name: str, parent_ref, width: int = 390, height: int = 100,
            x: int | None = None, y: int | None = None, props: dict | None = None) -> dict:
    params: dict = {"type": "frame", "name": name, "width": width, "height": height, "props": props or {}}
    if parent_ref is not None:
        params["parent"] = parent_ref
    if x is not None:
        params["x"] = x
    if y is not None:
        params["y"] = y
    cmd: dict = {"command": "node.create", "params": params}
    if alias:
        cmd["as"] = alias
    return cmd


def s_text(alias: str | None, text: str, parent_ref, props: dict, name: str | None = None) -> dict:
    clean = str(text).replace("⧉", "◆")
    cmd: dict = {
        "command": "node.create",
        "params": {
            "type": "text",
            "name": name or clean[:38],
            "text": clean,
            "parent": parent_ref,
            "props": props,
        },
    }
    if alias:
        cmd["as"] = alias
    return cmd


def ui_banner(pal: dict, title: str, subtitle: str, width: int = 1860) -> list[dict]:
    return [
        s_frame("bn", title, None, width=width, height=88, x=60, y=36, props={
            "fill": pal["panel"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "cornerRadius": 16,
            "layout": "vertical",
            "padding": [16, 24, 16, 24],
            "gap": 6,
        }),
        s_text(None, title, {"$ref": "bn"}, {"fontSize": 15, "fontStyle": "Bold", "fill": pal["accent"], "letterSpacing": 0.8}),
        s_text(None, subtitle, {"$ref": "bn"}, {"fontSize": 12.5, "fill": pal["muted"], "sizingH": "fill"}),
    ]


def ui_card(pal: dict, alias: str, parent_ref, icon: str, title: str, subtitle: str,
            badge: str | None = None, accent: str | None = None) -> list[dict]:
    ac = accent or pal["accent"]
    steps = [
        s_frame(alias, f"Card · {title[:28]}", parent_ref, width=342, height=68, props={
            "fill": pal["card"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "cornerRadius": 12,
            "layout": "horizontal",
            "padding": [10, 12, 10, 12],
            "gap": 10,
            "crossAlign": "center",
            "sizingH": "fill" if parent_ref else "fixed",
            "sizingV": "hug",
        }),
        s_frame(f"{alias}_ic", "Icon", {"$ref": alias}, width=34, height=34, props={
            "fill": pal["bg"],
            "cornerRadius": 10,
            "layout": "horizontal",
            "mainAlign": "center",
            "crossAlign": "center",
        }),
        s_text(None, icon, {"$ref": f"{alias}_ic"}, {"fontSize": 13, "fontStyle": "Bold", "fill": ac}),
        s_frame(f"{alias}_col", "Body", {"$ref": alias}, width=210, height=44, props={
            "fill": "none",
            "layout": "vertical",
            "gap": 2,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        s_text(None, title, {"$ref": f"{alias}_col"}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["text"], "sizingH": "fill"}),
        s_text(None, subtitle, {"$ref": f"{alias}_col"}, {"fontSize": 10.5, "fill": pal["muted"], "lineHeight": 14, "sizingH": "fill"}),
    ]
    if badge:
        steps.extend([
            s_frame(f"{alias}_bdg", "Target", {"$ref": alias}, width=72, height=22, props={
                "fill": pal["panel"],
                "stroke": pal["accent2"],
                "strokeWeight": 1,
                "cornerRadius": 6,
                "layout": "horizontal",
                "padding": [3, 6, 3, 6],
                "mainAlign": "center",
                "crossAlign": "center",
                "sizingH": "hug",
                "sizingV": "hug",
            }),
            s_text(None, badge, {"$ref": f"{alias}_bdg"}, {"fontSize": 9, "fontStyle": "Bold", "fill": pal["accent2"]}),
        ])
    return steps


def ui_btn(pal: dict, alias: str, parent_ref, label: str, target_badge: str | None = None,
           variant: str = "primary") -> list[dict]:
    if variant == "primary":
        bg, fg, brd = pal["accent"], pal["btnText"], pal["accent"]
        bfg = pal["btnText"]
    elif variant == "secondary":
        bg, fg, brd = pal["card"], pal["text"], pal["border"]
        bfg = pal["accent2"]
    elif variant == "overlay":
        bg, fg, brd = pal["panel"], pal["accent2"], pal["accent2"]
        bfg = pal["text"]
    else:
        bg, fg, brd = "#3B1820", "#FDA4AF", "#F43F5E"
        bfg = "#FDA4AF"
    steps = [
        s_frame(alias, f"Btn · {label[:28]}", parent_ref, width=342, height=44, props={
            "fill": bg,
            "stroke": brd,
            "strokeWeight": 1,
            "cornerRadius": 10,
            "layout": "horizontal",
            "padding": [10, 14, 10, 14],
            "gap": 8,
            "mainAlign": "spaceBetween" if target_badge else "center",
            "crossAlign": "center",
            "sizingH": "fill" if parent_ref else "fixed",
            "sizingV": "hug",
        }),
        s_text(None, label, {"$ref": alias}, {
            "fontSize": 12,
            "fontStyle": "Bold",
            "fill": fg,
            **({"sizingH": "fill"} if target_badge else {}),
        }),
    ]
    if target_badge:
        steps.append(s_text(None, target_badge, {"$ref": alias}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": bfg}))
    return steps


def ui_input(pal: dict, alias: str, parent_ref, icon: str, value: str, tag: str | None = None) -> list[dict]:
    steps = [
        s_frame(alias, f"Input · {value[:24]}", parent_ref, width=342, height=44, props={
            "fill": pal["panel"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "cornerRadius": 10,
            "layout": "horizontal",
            "padding": [10, 12, 10, 12],
            "gap": 8,
            "crossAlign": "center",
            "sizingH": "fill" if parent_ref else "fixed",
            "sizingV": "hug",
        }),
        s_text(None, icon, {"$ref": alias}, {"fontSize": 12, "fontStyle": "Bold", "fill": pal["accent"]}),
        s_text(None, value, {"$ref": alias}, {"fontSize": 12, "fill": pal["text"], "sizingH": "fill"}),
    ]
    if tag:
        steps.append(s_text(None, tag, {"$ref": alias}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": pal["accent2"]}))
    return steps


def ui_kv(pal: dict, alias: str, parent_ref, heading: str, rows: list[tuple[str, str]]) -> list[dict]:
    steps = [
        s_frame(alias, f"Panel · {heading[:24]}", parent_ref, width=342, height=80, props={
            "fill": pal["card"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "cornerRadius": 12,
            "layout": "vertical",
            "padding": [10, 12, 10, 12],
            "gap": 5,
            "sizingH": "fill" if parent_ref else "fixed",
            "sizingV": "hug",
        }),
        s_text(None, heading, {"$ref": alias}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": pal["accent"], "letterSpacing": 0.6}),
    ]
    for idx, (k, v) in enumerate(rows):
        steps.extend([
            s_frame(f"{alias}_r{idx}", k, {"$ref": alias}, width=316, height=18, props={
                "fill": "none",
                "layout": "horizontal",
                "mainAlign": "spaceBetween",
                "crossAlign": "center",
                "sizingH": "fill",
                "sizingV": "hug",
            }),
            s_text(None, k, {"$ref": f"{alias}_r{idx}"}, {"fontSize": 10.5, "fill": pal["muted"]}),
            s_text(None, v, {"$ref": f"{alias}_r{idx}"}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": pal["text"]}),
        ])
    return steps


def ui_chips(pal: dict, alias: str, parent_ref, chips: list[str], active_idx: int = 0) -> list[dict]:
    steps = [
        s_frame(alias, "Chips Row", parent_ref, width=342, height=28, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 6,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
    ]
    for i, label in enumerate(chips):
        act = i == active_idx
        steps.extend([
            s_frame(f"{alias}_{i}", f"Chip · {label}", {"$ref": alias}, width=68, height=25, props={
                "fill": pal["accent"] if act else pal["card"],
                "stroke": pal["accent"] if act else pal["border"],
                "strokeWeight": 1,
                "cornerRadius": 999,
                "layout": "horizontal",
                "padding": [4, 9, 4, 9],
                "mainAlign": "center",
                "crossAlign": "center",
                "sizingH": "hug",
                "sizingV": "hug",
            }),
            s_text(None, label, {"$ref": f"{alias}_{i}"}, {
                "fontSize": 10,
                "fontStyle": "Bold",
                "fill": pal["btnText"] if act else pal["text"],
            }),
        ])
    return steps


def build_screen_frame(
    pal: dict,
    prefix: str,
    frame_name: str,
    route_badge: str,
    x: int,
    y: int,
    brand: str,
    header_title: str,
    body_fn,
    tabs: list[str] | None = None,
    active_tab: int = 0,
    width: int = 410,
    height: int = 844,
    back_btn: bool = False,
    menu_btn_label: str | None = None,
) -> list[dict]:
    steps: list[dict] = [
        s_frame(f"{prefix}_root", frame_name, None, width=width, height=height, x=x, y=y, props={
            "fill": pal["bg"],
            "cornerRadius": 24,
            "stroke": pal["border"],
            "strokeWeight": 2,
            "clip": True,
            "layout": "vertical",
            "gap": 0,
        }),
        # Top Status Strip
        s_frame(f"{prefix}__st", "Status Strip", {"$ref": f"{prefix}_root"}, width=width, height=26, props={
            "fill": pal["page"],
            "layout": "horizontal",
            "padding": [4, 16, 4, 16],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "fixed",
        }),
        s_text(None, brand, {"$ref": f"{prefix}__st"}, {"fontSize": 10, "fontStyle": "Bold", "fill": pal["accent"]}),
        s_text(None, route_badge, {"$ref": f"{prefix}__st"}, {"fontSize": 10, "fontStyle": "Bold", "fill": pal["accent2"]}),
        # Header Bar
        s_frame(f"{prefix}__hdr", "Header Bar", {"$ref": f"{prefix}_root"}, width=width, height=48, props={
            "fill": pal["panel"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [8, 14, 8, 14],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
    ]
    if back_btn:
        steps.extend([
            s_frame(f"{prefix}_nav_back", "Back Button", {"$ref": f"{prefix}__hdr"}, width=32, height=30, props={
                "fill": pal["card"],
                "cornerRadius": 8,
                "layout": "horizontal",
                "mainAlign": "center",
                "crossAlign": "center",
            }),
            s_text(None, "←", {"$ref": f"{prefix}_nav_back"}, {"fontSize": 14, "fontStyle": "Bold", "fill": pal["accent"]}),
        ])
    else:
        steps.extend([
            s_frame(f"{prefix}__home", "Brand Home", {"$ref": f"{prefix}__hdr"}, width=90, height=28, props={
                "fill": "none",
                "layout": "horizontal",
                "crossAlign": "center",
                "sizingH": "hug",
                "sizingV": "hug",
            }),
            s_text(None, f"◆ {brand}", {"$ref": f"{prefix}__home"}, {"fontSize": 13, "fontStyle": "Bold", "fill": pal["accent"]}),
        ])

    steps.append(s_text(None, header_title, {"$ref": f"{prefix}__hdr"}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["text"]}))

    if menu_btn_label:
        steps.extend([
            s_frame(f"{prefix}_menu", f"Action · {menu_btn_label}", {"$ref": f"{prefix}__hdr"}, width=68, height=28, props={
                "fill": pal["card"],
                "stroke": pal["accent2"],
                "strokeWeight": 1,
                "cornerRadius": 8,
                "layout": "horizontal",
                "padding": [4, 8, 4, 8],
                "mainAlign": "center",
                "crossAlign": "center",
                "sizingH": "hug",
                "sizingV": "hug",
            }),
            s_text(None, menu_btn_label, {"$ref": f"{prefix}_menu"}, {"fontSize": 10, "fontStyle": "Bold", "fill": pal["accent2"]}),
        ])
    else:
        steps.append(s_text(None, "LIVE", {"$ref": f"{prefix}__hdr"}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": "#10B981"}))

    # Scroll Content Body
    steps.append(s_frame(f"{prefix}__body", "scroll-content", {"$ref": f"{prefix}_root"}, width=width, height=690, props={
        "fill": "none",
        "layout": "vertical",
        "padding": [14, 16, 14, 16],
        "gap": 10,
        "sizingH": "fill",
        "sizingV": "fill",
    }))
    steps.extend(body_fn(f"{prefix}__body"))

    # Optional Bottom Tab Bar
    if tabs:
        steps.append(s_frame(f"{prefix}__tabs", "Bottom Tab Rail", {"$ref": f"{prefix}_root"}, width=width, height=54, props={
            "fill": pal["panel"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [6, 10, 8, 10],
            "gap": 6,
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }))
        for idx, tlabel in enumerate(tabs):
            act = idx == active_tab
            steps.extend([
                s_frame(f"{prefix}_tab_{idx}", f"Tab · {tlabel}", {"$ref": f"{prefix}__tabs"}, width=72, height=36, props={
                    "fill": pal["card"] if act else "none",
                    "stroke": pal["accent"] if act else "none",
                    "strokeWeight": 1 if act else 0,
                    "cornerRadius": 9,
                    "layout": "horizontal",
                    "padding": [6, 8, 6, 8],
                    "mainAlign": "center",
                    "crossAlign": "center",
                    "sizingH": "fill",
                    "sizingV": "hug",
                }),
                s_text(None, tlabel, {"$ref": f"{prefix}_tab_{idx}"}, {
                    "fontSize": 10,
                    "fontStyle": "Bold",
                    "fill": pal["accent"] if act else pal["muted"],
                }),
            ])
    return steps


def build_modal_frame(pal: dict, prefix: str, frame_name: str, overlay_badge: str,
                      x: int, y: int, title: str, body_fn, width: int = 380, height: int = 560) -> list[dict]:
    steps = [
        s_frame(f"{prefix}_root", frame_name, None, width=width, height=height, x=x, y=y, props={
            "fill": pal["panel"],
            "cornerRadius": 22,
            "stroke": pal["accent2"],
            "strokeWeight": 2,
            "clip": True,
            "layout": "vertical",
            "gap": 0,
        }),
        s_frame(f"{prefix}__hdr", "Modal Header", {"$ref": f"{prefix}_root"}, width=width, height=50, props={
            "fill": pal["bg"],
            "stroke": pal["border"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [10, 16, 10, 16],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        s_frame(f"{prefix}__hcol", "Modal Title Wrap", {"$ref": f"{prefix}__hdr"}, width=260, height=32, props={
            "fill": "none",
            "layout": "vertical",
            "gap": 2,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        s_text(None, overlay_badge, {"$ref": f"{prefix}__hcol"}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": pal["accent2"]}),
        s_text(None, title, {"$ref": f"{prefix}__hcol"}, {"fontSize": 13, "fontStyle": "Bold", "fill": pal["text"]}),
        s_frame(f"{prefix}_close", "Btn · Close Modal", {"$ref": f"{prefix}__hdr"}, width=30, height=30, props={
            "fill": pal["card"],
            "cornerRadius": 15,
            "layout": "horizontal",
            "mainAlign": "center",
            "crossAlign": "center",
        }),
        s_text(None, "✕", {"$ref": f"{prefix}_close"}, {"fontSize": 12, "fontStyle": "Bold", "fill": pal["text"]}),
        s_frame(f"{prefix}__body", "modal-content", {"$ref": f"{prefix}_root"}, width=width, height=height - 50, props={
            "fill": "none",
            "layout": "vertical",
            "padding": [14, 16, 14, 16],
            "gap": 10,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
    ]
    steps.extend(body_fn(f"{prefix}__body"))
    return steps


def build_page_00_ui_kit(builder: IsolatedFigCraftBuilder, doc_id: int, pal: dict,
                         app_title: str, subtitle: str, arch_rows: list[tuple[str, str]],
                         components: list[dict], language: str) -> None:
    cmds = []
    cmds.extend(ui_banner(pal, f"00 · {app_title.upper()} — ARCHITECTURE, NAVIGATION MAP & CODE-CONNECTED UI KIT", subtitle, width=1760))
    # Architecture overview card
    cmds.extend([
        s_frame("arch_box", "00.A · System Architecture & Navigation Summary", None, width=820, height=360, x=60, y=152, props={
            "fill": pal["bg"],
            "stroke": pal["border"],
            "strokeWeight": 1.5,
            "cornerRadius": 18,
            "layout": "vertical",
            "padding": [18, 20, 18, 20],
            "gap": 10,
        }),
        s_text(None, f"{app_title} — Screen & State Topology", {"$ref": "arch_box"}, {"fontSize": 15, "fontStyle": "Bold", "fill": pal["accent"]}),
        *ui_kv(pal, "arch_kv", {"$ref": "arch_box"}, "CORE ARCHITECTURE & ENTRY POINTS", arch_rows),
        *ui_kv(pal, "legend_kv", {"$ref": "arch_box"}, "PROTOTYPE TRANSITION CONVENTIONS", [
            ("→ Screen Code", "proto.interaction.add {action: 'navigate'} across pages"),
            ("◆ Modal Code", "proto.interaction.add {action: 'openOverlay'} modal/sheet"),
            ("✕ Close / ← Back", "closeOverlay or back stack pop"),
            ("O(1) Layer Lookup", "python3 wireframes/lookup_layer.py '<code|route>'"),
        ]),
    ])
    builder.run_batch(doc_id, "Page 00 · Architecture Summary", cmds)

    # Create Reusable Code-Connected Components in a clean 2-column grid at x=920
    comp_cmds = []
    for idx, comp in enumerate(components):
        cx = 920 + (idx % 2) * 440
        cy = 152 + (idx // 2) * 135
        cname = comp["component"]
        calias = f"cmp_{idx}"
        comp_cmds.extend([
            s_frame(calias, cname, None, width=410, height=116, x=cx, y=cy, props={
                "fill": pal["card"],
                "stroke": pal["accent"],
                "strokeWeight": 1.5,
                "cornerRadius": 14,
                "layout": "vertical",
                "padding": [12, 14, 12, 14],
                "gap": 6,
            }),
            s_text(None, f"❖ {cname}", {"$ref": calias}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": pal["accent"]}),
            s_text(None, comp["summary"], {"$ref": calias}, {"fontSize": 10.5, "fill": pal["text"], "sizingH": "fill"}),
            s_text(None, f"Source: {comp['importPath']}", {"$ref": calias}, {"fontSize": 9.5, "fill": pal["accent2"]}),
            {"command": "component.create", "as": f"{calias}_comp", "params": {"ids": [{"$ref": calias}]}},
            {"command": "codeConnect.set", "params": {
                "id": {"$ref": f"{calias}_comp"},
                "language": "compose" if language == "kotlin" else ("html" if language == "html" else "react"),
                "name": comp["name"],
                "importPath": comp["importPath"],
                "template": comp["template"],
            }},
        ])
    try:
        builder.run_batch(doc_id, "Create Code-Connected Components", comp_cmds)
    except Exception:
        # Fallback if language enum prefers 'react'
        for c in comp_cmds:
            if c.get("command") == "codeConnect.set":
                c["params"]["language"] = "react"
        builder.run_batch(doc_id, "Create Code-Connected Components (Fallback)", comp_cmds)
    builder.run_cmd(doc_id, "view.zoomFit", {})


# ============================================================================
# Per-App Complete Specification Definitions (All 5 Applications)
# ============================================================================

def get_five_app_specs() -> list[dict]:
    from tv_wireframe_builders import get_hextech_shield_tv_spec, get_hextech_stream_spec
    specs = [
        # --------------------------------------------------------------------
        # 1. HEXTECH SHIELD TV (/root/hextech-shield-tv)
        # --------------------------------------------------------------------
        {
            "id": "_legacy_hextech-shield-tv",
            "brand": "HEXTECH TV",
            "pal": {
                "page": "#06080D", "bg": "#0B0F17", "panel": "#0F141F", "card": "#141B29",
                "border": "#232F46", "accent": "#14B8A6", "accent2": "#22D3EE",
                "text": "#F1F5F9", "muted": "#94A3B8", "btnText": "#06080D",
            },
            "subtitle": "Jetpack Compose Android Shield TV & Tablet App · Dual Hextech/Alucard Live IPTV, Sports Arena, Google Drive VOD, TorrentLeech & ExoPlayer HUD",
            "arch_rows": [
                ("Package & SDK", "com.hextech.shield.iptv · v2.0.0 · Compose + Media3 ExoPlayer"),
                ("Live TV Modes", "HEXTECH Broadcast Console (#14B8A6) ↔ ALUCARD US Relayed (#E8C55A)"),
                ("Media Hubs", "Live Guide · Sports Arena (NBA/NFL/NHL/NCAA) · GDrive VOD · TorrentLeech"),
                ("Overlays & OTA", "Quick Channel Drawer · Network Origin Probe · Self-Updater APK"),
            ],
            "components": [
                {"component": "Chrome/TopBroadcastHeader", "name": "TopBroadcastHeader", "importPath": "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "summary": "Top TV/Tablet broadcast console bar with HEXTECH↔ALUCARD switch, Drive toggle, Net probe & OTA badge.", "template": "TopBroadcastHeader(isAlucard = isAlucardMode.value, onToggleProvider = ::toggleProvider)"},
                {"component": "Guide/LiveChannelRow", "name": "LiveChannelRow", "importPath": "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "summary": "D-pad focusable IPTV channel row with EPG title, ★ Favorite star, and instant ExoPlayer tune.", "template": "LiveChannelRow(channel = ch, isFavorite = fav, onSelect = { playChannel(ch) })"},
                {"component": "Arena/SportsMatchupCard", "name": "SportsMatchupCard", "importPath": "app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt", "summary": "Live NBA/NFL/NHL/NCAA matchup card with spoiler-shielded score & multi-feed stream selector.", "template": "SportsMatchupCard(game = game, showScores = flipped, onPickFeed = ::playFeed)"},
                {"component": "Library/VodPosterCard", "name": "VodPosterCard", "importPath": "app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt", "summary": "Google Drive Movies/Shows/Anime poster card with watched progress bar & runtime badge.", "template": "VodPosterCard(item = mediaItem, progress = vodProgressMap[item.path])"},
                {"component": "TorrentLeech/TorrentRow", "name": "TorrentRow", "importPath": "app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt", "summary": "9-group / 42-subcategory TorrentLeech release row with seeders/size & 1-click seedbox dispatch.", "template": "TorrentReleaseRow(release = item, onDownload = { enqueueSeedbox(item) })"},
                {"component": "Player/ExoPlayerHudBar", "name": "ExoPlayerHudBar", "importPath": "app/src/main/java/com/hextech/shield/iptv/ShieldPlayerEngine.kt", "summary": "Fullscreen Media3 ExoPlayer OSD with aspect ratio (Fit/Stretch/Zoom), audio/subtitle & quick drawer.", "template": "PlayerControlsOverlay(aspect = aspectMode.value, onOpenDrawer = { showQuickChannelDrawer.value = true })"},
            ],
            "pages": [
                {
                    "name": "01 · Live TV Guide, Alucard Relay & Sports Arena",
                    "banner": ("01 · LIVE TV BROADCAST GUIDE, ALUCARD US RELAY & SPORTS ARENA", "Covers MainActivity.kt, AppTheme.kt & SportsArenaViews.kt across Hextech/Alucard modes and live league schedules."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · Hextech Live TV Guide (All Channels)", "route": "guide://hextech/all",
                            "hdr": "Live TV Guide", "menu": "◆ Net",
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/AppTheme.kt", "app/src/main/java/com/hextech/shield/iptv/Models.kt"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_1_cats", {"$ref": b}, ["All (842)", "★ Favs", "Recent", "NBA", "NFL", "News"], 0),
                                *ui_input(pal, "s01_1_search", {"$ref": b}, "🔍", "Search channels, networks, events…", "01.3"),
                                *ui_btn(pal, "s01_1_alu", {"$ref": b}, "⚡ Switch Provider → ALUCARD US Relay", "→ 01.2", "secondary"),
                                *ui_card(pal, "s01_1_ch1", {"$ref": b}, "📺", "ESPN HD · NBA Countdown Live", "1080p60 · Low-Latency Direct · ★ Favorite", "→ 03.1"),
                                *ui_card(pal, "s01_1_ch2", {"$ref": b}, "📺", "TNT Sports 1 · Champions League", "1080p50 · Hextech Primary Stream", "→ 03.1"),
                                *ui_card(pal, "s01_1_ch3", {"$ref": b}, "📺", "Sky Sports F1 UHD · Paddock Live", "4K HDR · Multi-Audio Track", "→ 03.1"),
                                *ui_btn(pal, "s01_1_upd", {"$ref": b}, "⬇ Check OTA App Update (v2.0.0)", "◆ 03.M3", "overlay"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "01.2 · Alucard US Relayed Mode (#E8C55A)", "route": "guide://alucard/us-relay",
                            "hdr": "ALUCARD US Relay", "menu": "◆ Net",
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/AppTheme.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_2_kv", {"$ref": b}, "ALUCARD GOTHIC GOLD THEME ACTIVE", [
                                    ("Relay Tunnel", "US East Edge Relay · Protected Stream"),
                                    ("Catalog Loaded", "614 US Broadcast & Cable Channels"),
                                ]),
                                *ui_btn(pal, "s01_2_hex", {"$ref": b}, "⬡ Switch Back → HEXTECH Console", "→ 01.1", "primary"),
                                *ui_card(pal, "s01_2_ch1", {"$ref": b}, "🦇", "HBO East HD · US Relay", "1080p · AC3 5.1 · Zero Geo-Block", "→ 03.1", "#E8C55A"),
                                *ui_card(pal, "s01_2_ch2", {"$ref": b}, "🦇", "ABC WABC New York · Local HD", "720p60 · US Relay Node", "→ 03.1", "#E8C55A"),
                                *ui_card(pal, "s01_2_ch3", {"$ref": b}, "🦇", "RedZone US Relay · Sunday Blitz", "1080p60 · Instant Tune", "→ 03.1", "#E8C55A"),
                            ],
                        },
                        {
                            "code": "01.3", "p": "s01_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "01.3 · Sports Arena Live Scoreboard (NBA/NFL/NHL)", "route": "arena://schedule",
                            "hdr": "Sports Arena", "menu": "Scores: OFF",
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 1,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_3_lg", {"$ref": b}, ["NBA", "NFL", "NHL", "NCAAF", "NCAAB"], 0),
                                *ui_kv(pal, "s01_3_dt", {"$ref": b}, "LIVE MATCHUP MATRIX · SPOILER SHIELD ON", [
                                    ("Date Window", "Today · 8 Live / Upcoming Games"),
                                    ("D-Pad Action", "Press OK for Feeds · Long-Press Reveal Score"),
                                ]),
                                *ui_card(pal, "s01_3_gm1", {"$ref": b}, "🏀", "BOS Celtics @ NY Knicks · Q3 LIVE", "4 Verified HD Feeds · MSG / ESPN / Intl", "→ 01.4", "#F59E0B"),
                                *ui_card(pal, "s01_3_gm2", {"$ref": b}, "🏀", "LAL Lakers @ DEN Nuggets · 10:00 PM", "3 Feeds Ready · TNT / Home / Away", "→ 01.4", "#F59E0B"),
                                *ui_card(pal, "s01_3_gm3", {"$ref": b}, "🏈", "KC Chiefs @ BUF Bills · CBS 4K", "5 Feeds Ready · Main + All-22 Cam", "→ 01.4", "#F59E0B"),
                            ],
                        },
                        {
                            "code": "01.4", "p": "s01_4", "kind": "screen", "x": 1410, "y": 152,
                            "title": "01.4 · Arena Multi-Feed Stream Picker", "route": "arena://game/feeds",
                            "hdr": "Select Game Feed", "back": True,
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 1,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_4_info", {"$ref": b}, "BOS @ NYK · LIVE STREAM FEEDS", [
                                    ("Score Shield", "BOS 84 — NYK 81 (Q3 04:18)"),
                                    ("Auto-Failover", "Enabled via ShieldPlayerEngine"),
                                ]),
                                *ui_btn(pal, "s01_4_f1", {"$ref": b}, "▶ Feed 1 · ESPN 1080p60 Primary", "→ 03.1", "primary"),
                                *ui_btn(pal, "s01_4_f2", {"$ref": b}, "▶ Feed 2 · MSG Network Home Broadcast", "→ 03.1", "secondary"),
                                *ui_btn(pal, "s01_4_f3", {"$ref": b}, "▶ Feed 3 · NBC Sports Boston Away", "→ 03.1", "secondary"),
                                *ui_btn(pal, "s01_4_back", {"$ref": b}, "← Back to League Schedule", "→ 01.3", "overlay"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · Google Drive VOD Library & TorrentLeech Seedbox",
                    "banner": ("02 · GOOGLE DRIVE MEDIA LIBRARY (MOVIES / SHOWS / ANIME) & TORRENTLEECH SEEDBOX", "Covers MediaLibraryViews.kt, LibraryModels.kt & TorrentLeechViews.kt (9 groups · 42 subcategories + SM-X900 sync)."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · Google Drive Media Library Grid", "route": "drive://library",
                            "hdr": "GDrive Media Vault", "menu": "↻ Sync",
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 2,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt", "app/src/main/java/com/hextech/shield/iptv/LibraryModels.kt"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s02_1_flt", {"$ref": b}, ["All", "Continue", "Movies", "TV Shows", "Anime"], 0),
                                *ui_card(pal, "s02_1_m1", {"$ref": b}, "🎬", "Dune: Part Two (2024) · 4K Remux", "Resume at 01:14:20 · 2h 46m · Dolby Atmos", "→ 03.2"),
                                *ui_card(pal, "s02_1_s1", {"$ref": b}, "📂", "Arcane · Season 1–2 Complete", "18 Episodes · 1080p BluRay · Dual Audio", "→ 02.2"),
                                *ui_card(pal, "s02_1_a1", {"$ref": b}, "⛩", "Castlevania: Nocturne · S01–S02", "16 Episodes · Sub + Dub MKV", "→ 02.2"),
                                *ui_btn(pal, "s02_1_tl", {"$ref": b}, "⚡ Request Missing Title on TorrentLeech", "→ 02.3", "secondary"),
                            ],
                        },
                        {
                            "code": "02.2", "p": "s02_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "02.2 · Series Season & Episode Picker", "route": "drive://series/episodes",
                            "hdr": "Arcane · Episodes", "back": True,
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 2,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s02_2_sn", {"$ref": b}, ["Season 1", "Season 2"], 1),
                                *ui_card(pal, "s02_2_e1", {"$ref": b}, "▶", "S02E01 · Heavy Is the Crown", "42m · Watched 100% · MKV Direct", "→ 03.2"),
                                *ui_card(pal, "s02_2_e2", {"$ref": b}, "▶", "S02E02 · Watch It All Burn", "40m · Resume 18:05 · EAC3 5.1", "→ 03.2"),
                                *ui_card(pal, "s02_2_e3", {"$ref": b}, "▶", "S02E03 · Finally Got the Name Right", "44m · Unwatched · Next Up", "→ 03.2"),
                            ],
                        },
                        {
                            "code": "02.3", "p": "s02_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "02.3 · TorrentLeech 9-Group / 42-Subcat Browser", "route": "torrentleech://browse",
                            "hdr": "TorrentLeech Hub", "menu": "SM-X900",
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 3,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s02_3_grp", {"$ref": b}, ["Movies", "TV", "Anime", "4K", "Boxsets"], 0),
                                *ui_input(pal, "s02_3_q", {"$ref": b}, "🔎", "Search TorrentLeech 4K / Remux / Boxsets…", "42 Cats"),
                                *ui_kv(pal, "s02_3_sync", {"$ref": b}, "SM-X900 TABLET BRIDGE & RCLONE DRIVE PIPELINE", [
                                    ("Bridge Node", "SM-X900 Online · Auto-Sync to /root/gdrive-media"),
                                    ("Active Queue", "1 Downloading (68% · 42 MB/s) · 14 Seeded"),
                                ]),
                                *ui_card(pal, "s02_3_r1", {"$ref": b}, "⬇", "Gladiator.II.2024.2160p.UHD.BluRay.x265", "24.8 GB · 412 Seeders · Freeleech", "→ 02.4"),
                                *ui_card(pal, "s02_3_r2", {"$ref": b}, "⬇", "Severance.S02.COMPLETE.2160p.ATVP.WEB-DL", "31.2 GB · 689 Seeders · Auto-Unpack", "→ 02.4"),
                            ],
                        },
                        {
                            "code": "02.4", "p": "s02_4", "kind": "screen", "x": 1410, "y": 152,
                            "title": "02.4 · Seedbox Dispatch & GDrive Sync Status", "route": "torrentleech://queue",
                            "hdr": "Transfer & Sync Queue", "back": True,
                            "tabs": ["Live TV", "Sports", "GDrive VOD", "TorrentLeech"], "active_tab": 3,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_4_job", {"$ref": b}, "ACTIVE TRANSFER → GOOGLE DRIVE VAULT", [
                                    ("Release", "Gladiator.II.2024.2160p.UHD.BluRay"),
                                    ("Stage", "Downloading 74% → rclone move Movies/"),
                                    ("ETA", "4m 12s · Immediately playable in GDrive VOD"),
                                ]),
                                *ui_btn(pal, "s02_4_open_vod", {"$ref": b}, "📂 Open Google Drive VOD Library", "→ 02.1", "primary"),
                                *ui_btn(pal, "s02_4_back_tl", {"$ref": b}, "← Back to TorrentLeech Search", "→ 02.3", "secondary"),
                            ],
                        },
                    ],
                },
                {
                    "name": "03 · ExoPlayer Fullscreen HUD & System Overlays",
                    "banner": ("03 · MEDIA3 EXOPLAYER FULLSCREEN OSD, QUICK CHANNEL DRAWER, NET PROBE & OTA UPDATER", "Covers ShieldPlayerEngine.kt, MainActivity.kt player overlays, and AppUpdater.kt."),
                    "frames": [
                        {
                            "code": "03.1", "p": "s03_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "03.1 · Fullscreen Live TV ExoPlayer + HUD", "route": "player://live",
                            "hdr": "ESPN HD · LIVE 1080p60", "back": True, "menu": "◆ Drawer",
                            "files": ["app/src/main/java/com/hextech/shield/iptv/ShieldPlayerEngine.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s03_1_vid", {"$ref": b}, "SURFACEVIEW · HARDWARE HEVC/AVC DECODER", [
                                    ("Now Playing", "NBA Countdown · BOS Celtics @ NY Knicks"),
                                    ("Stream Stats", "1920×1080 @ 60fps · Buffer 4.2s · 8.4 Mbps"),
                                    ("Aspect Mode", "Fit (16:9) · Tap Aspect to cycle Stretch/Zoom"),
                                ]),
                                *ui_btn(pal, "s03_1_drw", {"$ref": b}, "☰ Open Quick Channel Surf Drawer", "◆ 03.M1", "primary"),
                                *ui_btn(pal, "s03_1_net", {"$ref": b}, "📡 Network Origin Latency Probe", "◆ 03.M2", "overlay"),
                                *ui_btn(pal, "s03_1_exit", {"$ref": b}, "← Return to Live TV Guide", "→ 01.1", "secondary"),
                            ],
                        },
                        {
                            "code": "03.2", "p": "s03_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "03.2 · VOD MKV/HLS Player + Audio & Subtitles", "route": "player://vod",
                            "hdr": "Dune: Part Two · VOD", "back": True,
                            "files": ["app/src/main/java/com/hextech/shield/iptv/ShieldPlayerEngine.kt", "app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s03_2_hud", {"$ref": b}, "VOD PLAYBACK & TRACK SELECTOR HUD", [
                                    ("Position", "01:14:20 / 02:46:08 · Auto-Saved Resume"),
                                    ("Audio Track", "English TrueHD 7.1 → Direct / FFmpeg HLS"),
                                    ("Subtitles", "English SRT · Next Episode Auto-Queue Ready"),
                                ]),
                                *ui_btn(pal, "s03_2_next", {"$ref": b}, "⏭ Episode / Sibling Picker", "→ 02.2", "primary"),
                                *ui_btn(pal, "s03_2_lib", {"$ref": b}, "← Back to GDrive Media Library", "→ 02.1", "secondary"),
                            ],
                        },
                        {
                            "code": "03.M1", "p": "m03_1", "kind": "modal", "x": 960, "y": 152,
                            "title": "03.M1 · Quick Channel Surf Drawer", "route": "overlay:QuickChannelDrawer",
                            "hdr": "Quick Channel Surf",
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "m03_1_c1", {"$ref": b}, "▶", "ESPN HD (Playing)", "1080p60 · Sports", "✕ Close"),
                                *ui_card(pal, "m03_1_c2", {"$ref": b}, "📺", "TNT Sports 1 HD", "Instant Switch · 0.4s tune", "→ 03.1"),
                                *ui_card(pal, "m03_1_c3", {"$ref": b}, "📺", "NBA TV HD", "Live Studio · 1080p", "→ 03.1"),
                                *ui_btn(pal, "m03_1_cls", {"$ref": b}, "Close Drawer", "✕", "secondary"),
                            ],
                        },
                        {
                            "code": "03.M2", "p": "m03_2", "kind": "modal", "x": 1370, "y": 152,
                            "title": "03.M2 · Network Origin & Relay Probe", "route": "overlay:NetworkProbeModal",
                            "hdr": "Origin & Relay Diagnostics",
                            "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/Models.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m03_2_kv", {"$ref": b}, "ENDPOINT HEALTH & RTT", [
                                    ("Primary https://aminra.xyz", "28 ms · TLS 1.3 OK"),
                                    ("Fallback 152.53.242.150", "24 ms · Direct HTTP OK"),
                                    ("GDrive Stream Mount", "Online · rclone VFS Cache Ready"),
                                ]),
                                *ui_btn(pal, "m03_2_cls", {"$ref": b}, "Apply Fastest Origin & Close", "✕", "primary"),
                            ],
                        },
                        {
                            "code": "03.M3", "p": "m03_3", "kind": "modal", "x": 1780, "y": 152,
                            "title": "03.M3 · In-App Self-Updater OTA Modal", "route": "overlay:SelfUpdateModal",
                            "hdr": "Hextech Shield TV OTA Update",
                            "files": ["app/src/main/java/com/hextech/shield/iptv/AppUpdater.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m03_3_kv", {"$ref": b}, "APK RELEASE CHECKER", [
                                    ("Installed Version", "v2.0.0 (Code 20)"),
                                    ("Server Artifact", "HextechShieldTV-v2.0.0.apk · Up to date"),
                                ]),
                                *ui_btn(pal, "m03_3_dl", {"$ref": b}, "⬇ Download & Install via FileProvider", "✕", "primary"),
                                *ui_btn(pal, "m03_3_cls", {"$ref": b}, "Dismiss", "✕", "secondary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_alu", "s01_2_root"), ("nav", "s01_1_ch1", "s03_1_root"), ("nav", "s01_1_ch2", "s03_1_root"),
                ("nav", "s01_1_ch3", "s03_1_root"), ("ovl", "s01_1_menu", "m03_2_root"), ("ovl", "s01_1_upd", "m03_3_root"),
                ("nav", "s01_1_tab_1", "s01_3_root"), ("nav", "s01_1_tab_2", "s02_1_root"), ("nav", "s01_1_tab_3", "s02_3_root"),
                ("nav", "s01_2_hex", "s01_1_root"), ("ovl", "s01_2_menu", "m03_2_root"), ("nav", "s01_2_ch1", "s03_1_root"),
                ("nav", "s01_2_tab_1", "s01_3_root"), ("nav", "s01_2_tab_2", "s02_1_root"), ("nav", "s01_2_tab_3", "s02_3_root"),
                ("nav", "s01_3_gm1", "s01_4_root"), ("nav", "s01_3_gm2", "s01_4_root"), ("nav", "s01_3_gm3", "s01_4_root"),
                ("nav", "s01_3_tab_0", "s01_1_root"), ("nav", "s01_3_tab_2", "s02_1_root"), ("nav", "s01_3_tab_3", "s02_3_root"),
                ("nav", "s01_4_back", "s01_3_root"), ("nav", "s01_4_f1", "s03_1_root"), ("nav", "s01_4_f2", "s03_1_root"), ("nav", "s01_4_f3", "s03_1_root"),
                ("nav", "s02_1_m1", "s03_2_root"), ("nav", "s02_1_s1", "s02_2_root"), ("nav", "s02_1_a1", "s02_2_root"), ("nav", "s02_1_tl", "s02_3_root"),
                ("nav", "s02_1_tab_0", "s01_1_root"), ("nav", "s02_1_tab_1", "s01_3_root"), ("nav", "s02_1_tab_3", "s02_3_root"),
                ("nav", "s02_2_back", "s02_1_root"), ("nav", "s02_2_e1", "s03_2_root"), ("nav", "s02_2_e2", "s03_2_root"), ("nav", "s02_2_e3", "s03_2_root"),
                ("nav", "s02_3_r1", "s02_4_root"), ("nav", "s02_3_r2", "s02_4_root"), ("nav", "s02_3_tab_0", "s01_1_root"), ("nav", "s02_3_tab_2", "s02_1_root"),
                ("nav", "s02_4_back", "s02_3_root"), ("nav", "s02_4_open_vod", "s02_1_root"), ("nav", "s02_4_back_tl", "s02_3_root"),
                ("nav", "s03_1_back", "s01_1_root"), ("nav", "s03_1_exit", "s01_1_root"), ("ovl", "s03_1_drw", "m03_1_root"),
                ("ovl", "s03_1_menu", "m03_1_root"), ("ovl", "s03_1_net", "m03_2_root"),
                ("nav", "s03_2_back", "s02_1_root"), ("nav", "s03_2_lib", "s02_1_root"), ("nav", "s03_2_next", "s02_2_root"),
                ("cls", "m03_1_close", None), ("cls", "m03_1_cls", None), ("cls", "m03_2_close", None), ("cls", "m03_2_cls", None),
                ("cls", "m03_3_close", None), ("cls", "m03_3_cls", None), ("cls", "m03_3_dl", None),
            ],
            "flows": [(1, "s01_1_root", "01 · Live TV & Sports Arena"), (2, "s02_1_root", "02 · GDrive VOD & TorrentLeech"), (3, "s03_1_root", "03 · ExoPlayer Fullscreen HUD")],
        },

        # --------------------------------------------------------------------
        # 2. MASTER ORCHESTRATOR ANDROID (/root/projects/orchestrator_android)
        # --------------------------------------------------------------------
        {
            "id": "orchestrator_android",
            "brand": "ORCHESTRATOR",
            "pal": {
                "page": "#05080E", "bg": "#090D16", "panel": "#0E1525", "card": "#141E33",
                "border": "#24324D", "accent": "#A78BFA", "accent2": "#14B8A6",
                "text": "#F1F5F9", "muted": "#94A3B8", "btnText": "#05080E",
            },
            "subtitle": "Chromeless Full-Viewport Android App (com.hextech.orchestrator) · Galaxy Z Fold 8 IME Inset Sync + AI Agent Workspace (/ai) & Service Monitor (/)",
            "arch_rows": [
                ("Package & Target", "com.hextech.orchestrator · v1.0.0 · Immersive Chromeless WebView"),
                ("Primary Endpoint", "http://aminra.xyz:8780/ai/master/orchestrator (auto-fallback 152.53.242.150)"),
                ("Native Bridges", "Fold 8 Cutout + IME Keyboard Inset Sync · File Upload · APK DownloadManager"),
                ("Embedded Views", "AI Agent Workspace (/ai) · Service & App Monitor (/) · Weekly Quota (/quota)"),
            ],
            "components": [
                {"component": "Native/ImmersiveWebViewContainer", "name": "ImmersiveWebViewContainer", "importPath": "app/src/main/res/layout/activity_main.xml", "summary": "Chromeless 0-toolbar FrameLayout + WebView locking textZoom=100% and syncing IME keyboard insets.", "template": "<WebView android:id=\"@+id/webView\" android:layout_width=\"match_parent\" android:layout_height=\"match_parent\" />"},
                {"component": "Native/OfflineFallbackOverlay", "name": "OfflineFallbackOverlay", "importPath": "app/src/main/java/com/hextech/orchestrator/MainActivity.kt", "summary": "Native connection error panel after automatic domain→IP failover with Retry & Endpoint buttons.", "template": "errorContainer.visibility = View.VISIBLE // btnRetry + btnEndpoint"},
                {"component": "Native/EndpointPickerDialog", "name": "EndpointPickerDialog", "importPath": "app/src/main/java/com/hextech/orchestrator/MainActivity.kt", "summary": "AlertDialog switching between Master Orchestrator, Service Dashboard, Direct IP, or Custom URL.", "template": "showEndpointPickerDialog()"},
                {"component": "Workspace/AiRosterSidebar", "name": "AiRosterSidebar", "importPath": "/root/service-monitor/public/ai.js", "summary": "Collapsible left drawer with Orchestrator, Convoy, Applications (with Live Wireframe switches) & Services.", "template": "renderRoster() // #aiSidebar"},
                {"component": "Workspace/CollapsiblePromptTurn", "name": "CollapsiblePromptTurn", "importPath": "/root/service-monitor/public/ai.js", "summary": "Chat stream with auto-collapsing long user prompts, Gemini 4 Carbon markdown & live tool steps.", "template": "renderTurnCard(turn) // #conversationScroll"},
                {"component": "Dashboard/MonitorLauncherGrid", "name": "MonitorLauncherGrid", "importPath": "/root/service-monitor/public/app.js", "summary": "5-column KPI strip + SM-X900 Tablet Battery pill + Icon+Name launcher tiles for Convoy, Apps & Services.", "template": "renderApplicationCard(app) // #applicationsList"},
            ],
            "pages": [
                {
                    "name": "01 · Chromeless AI Workspace, Drawers & Thread Switcher",
                    "banner": ("01 · CHROMELESS FULL-VIEWPORT AI AGENT WORKSPACE (/ai) ON GALAXY Z FOLD 8", "Covers MainActivity.kt immersive WebView + /ai Master Orchestrator, Roster Drawer (with Wireframe Switches), and Thoughts Telemetry."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · Master Orchestrator Main Thread (/ai)", "route": "/ai/master/orchestrator",
                            "hdr": "✦ Master Orchestrator", "menu": "◆ Threads",
                            "tabs": ["☰ Roster", "+ New", "🧠 Thoughts", "Dashboard"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/orchestrator/MainActivity.kt", "/root/service-monitor/public/ai.html", "/root/service-monitor/public/ai.js"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_1_meta", {"$ref": b}, "GEMINI 4 CARBON · FULL VIEWPORT (NO BROWSER CHROME)", [
                                    ("Active Thread", "Main Thread · 100dvh IME-Synced"),
                                    ("Quota Pill", "Weekly Gemini Carbon Quota · Tap → /quota"),
                                ]),
                                *ui_card(pal, "s01_1_u1", {"$ref": b}, "👤", "User Prompt (Auto-Collapsed > 3 Lines)", "Tap 'Show full prompt ▾' to expand long instructions", "Collapsed"),
                                *ui_card(pal, "s01_1_a1", {"$ref": b}, "✦", "Gemini 4 Carbon Response", "Configured Convoy & 5 On-Demand Live FigCraft Wireframes.", "4 Tools ✓"),
                                *ui_input(pal, "s01_1_cmp", {"$ref": b}, "💬", "Message Master Orchestrator… (/btw for side-thread)", "Send ↑"),
                                *ui_btn(pal, "s01_1_ros", {"$ref": b}, "☰ Open Left Roster & Wireframe Switches", "→ 01.2", "primary"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "01.2 · Left Roster: Convoy, Apps & Wireframe Switches", "route": "/ai#roster-drawer",
                            "hdr": "Apps & Wireframe Switches", "back": True,
                            "tabs": ["☰ Roster", "+ New", "🧠 Thoughts", "Dashboard"], "active_tab": 0,
                            "files": ["/root/service-monitor/public/ai.js", "/root/service-monitor/wireframe_manager.js"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "s01_2_cv", {"$ref": b}, "⬡", "Convoy · Relofy (expo-ui)", "Live Wireframe: ON (:8445) · Protected Session", "↗ Studio", "#FFD33D"),
                                *ui_card(pal, "s01_2_a1", {"$ref": b}, "📺", "Hextech Shield TV", "Wireframe Switch: [OFF/ON] · Saves RAM when OFF", "Toggle"),
                                *ui_card(pal, "s01_2_a2", {"$ref": b}, "📱", "Master Orchestrator", "Wireframe Switch: [OFF/ON] · :8452 when ON", "Toggle"),
                                *ui_card(pal, "s01_2_a3", {"$ref": b}, "⚡", "Flashcards (:8000)", "Wireframe Switch: [OFF/ON] · :8453 when ON", "Toggle"),
                                *ui_card(pal, "s01_2_a4", {"$ref": b}, "▶", "Hextech Stream & BYOS Studio", "Wireframe Switch: [OFF/ON] · :8454 / :8455", "Toggle"),
                            ],
                        },
                        {
                            "code": "01.3", "p": "s01_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "01.3 · Right AI Thoughts & Live Process Heartbeat", "route": "/ai#thoughts-drawer",
                            "hdr": "AI Thoughts Telemetry", "back": True,
                            "tabs": ["☰ Roster", "+ New", "🧠 Thoughts", "Dashboard"], "active_tab": 2,
                            "files": ["/root/service-monitor/public/ai.js", "/root/service-monitor/agy_orchestrator.js"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_3_hb", {"$ref": b}, "LIVE SUBPROCESS HEARTBEAT", [
                                    ("Active PID", "agy --model gemini-4-carbon-medium"),
                                    ("Phase", "Executing run_command · 14.2% CPU"),
                                ]),
                                *ui_card(pal, "s01_3_t1", {"$ref": b}, "🧠", "Planner Reasoning Step #14", "Inspecting layer-registry.json via lookup_layer.py (~400 tokens)", "DONE"),
                                *ui_card(pal, "s01_3_t2", {"$ref": b}, "🔧", "Tool Call · edit_file", "Updated wireframe_manager.js & styles.css", "DONE"),
                                *ui_btn(pal, "s01_3_back", {"$ref": b}, "← Return to Conversation Column", "→ 01.1", "secondary"),
                            ],
                        },
                        {
                            "code": "01.M1", "p": "m01_1", "kind": "modal", "x": 1410, "y": 152,
                            "title": "01.M1 · Thread Switcher, Rename & /btw Popover", "route": "overlay:ThreadDropdownMenu",
                            "hdr": "Active & Sub-Threads",
                            "files": ["/root/service-monitor/public/ai.html", "/root/service-monitor/public/ai.js"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "m01_1_t0", {"$ref": b}, "●", "Main Thread (Active)", "918 steps · Gemini 4 Carbon", "Selected"),
                                *ui_card(pal, "m01_1_t1", {"$ref": b}, "↳", "Sub-Thread · /btw Quick Check", "12 steps · Isolated parallel context", "Switch"),
                                *ui_btn(pal, "m01_1_ren", {"$ref": b}, "✎ Rename Active Thread", "✕", "secondary"),
                                *ui_btn(pal, "m01_1_cls", {"$ref": b}, "Close Menu", "✕", "primary"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · Dashboard (/), Quota (/quota) & Native Failover Dialogs",
                    "banner": ("02 · EMBEDDED SERVICE MONITOR DASHBOARD (/), WEEKLY QUOTA & NATIVE ANDROID FAILOVER DIALOGS", "Covers MainActivity.kt offline/endpoint dialogs + / dashboard launcher + SM-X900 battery popover."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · Service & App Monitor Dashboard (/)", "route": "/",
                            "hdr": "Service & App Monitor", "menu": "🔋 SM-X900",
                            "tabs": ["All", "Convoy", "Apps", "Services"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/orchestrator/MainActivity.kt", "/root/service-monitor/public/index.html", "/root/service-monitor/public/app.js"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_1_kpi", {"$ref": b}, "5-COLUMN TELEMETRY STRIP + TABLET BATTERY", [
                                    ("Services Up", "8 / 8 Online · CPU 8% · RAM 41% · Disk 34%"),
                                    ("SM-X900 Pill", "87% · Health: Good · 29.4°C (Tap for Popover)"),
                                ]),
                                *ui_card(pal, "s02_1_c1", {"$ref": b}, "⬡", "Convoy Workspace · Relofy", "Tap icon for AI thread, Live Wireframe & Inspector", "◆ Modal", "#FFD33D"),
                                *ui_card(pal, "s02_1_c2", {"$ref": b}, "🚀", "Applications Icon Grid (5)", "Shield TV · Orchestrator · Flashcards · Stream · BYOS", "◆ Modal"),
                                *ui_card(pal, "s02_1_c3", {"$ref": b}, "⚙", "System & PM2 Services Grid", "code-server · flashcards · hextech · nginx · tailscale", "◆ Modal"),
                                *ui_btn(pal, "s02_1_ai", {"$ref": b}, "✦ Switch to AI Agent Workspace (/ai)", "→ 01.1", "primary"),
                            ],
                        },
                        {
                            "code": "02.2", "p": "s02_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "02.2 · Native Connection Failover & Retry Screen", "route": "native://offline-error",
                            "hdr": "Connection Interrupted", "back": True,
                            "files": ["app/src/main/java/com/hextech/orchestrator/MainActivity.kt", "app/src/main/res/layout/activity_main.xml"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_2_err", {"$ref": b}, "AUTO-FAILOVER ATTEMPTED (DOMAIN → DIRECT IP)", [
                                    ("Primary Tried", "http://aminra.xyz:8780/ai/master/orchestrator"),
                                    ("Fallback Tried", "http://152.53.242.150:8780/ai/master/orchestrator"),
                                ]),
                                *ui_btn(pal, "s02_2_retry", {"$ref": b}, "↻ Retry Connection", "→ 01.1", "primary"),
                                *ui_btn(pal, "s02_2_ep", {"$ref": b}, "⚙ Change Server Endpoint…", "◆ 02.M1", "overlay"),
                            ],
                        },
                        {
                            "code": "02.M1", "p": "m02_1", "kind": "modal", "x": 960, "y": 152,
                            "title": "02.M1 · Native Select Workspace Endpoint Dialog", "route": "overlay:EndpointPickerDialog",
                            "hdr": "Select Workspace Endpoint",
                            "files": ["app/src/main/java/com/hextech/orchestrator/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "m02_1_o1", {"$ref": b}, "✦", "Master Orchestrator (aminra.xyz:8780)", "Default chromeless AI workspace", "→ 01.1"),
                                *ui_card(pal, "m02_1_o2", {"$ref": b}, "📊", "Service Dashboard (aminra.xyz:8780/)", "Boot directly into telemetry & icon grid", "→ 02.1"),
                                *ui_card(pal, "m02_1_o3", {"$ref": b}, "🌐", "Direct IP (152.53.242.150:8780)", "Bypass DNS resolution", "→ 01.1"),
                                *ui_btn(pal, "m02_1_cust", {"$ref": b}, "✎ Custom Server URL…", "✕", "secondary"),
                            ],
                        },
                        {
                            "code": "02.M2", "p": "m02_2", "kind": "modal", "x": 1370, "y": 152,
                            "title": "02.M2 · App Quick Modal + Live Wireframe Switch", "route": "overlay:AppDetailsModal",
                            "hdr": "App Inspector & Live Wireframe",
                            "files": ["/root/service-monitor/public/index.html", "/root/service-monitor/public/app.js"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m02_2_wf", {"$ref": b}, "ON-DEMAND LIVE FIGCRAFT WIREFRAME", [
                                    ("Power Switch", "Toggle ON/OFF (0 MB RAM when OFF)"),
                                    ("Live Studio", "https://aminra.xyz:8452/ · MCP :8812"),
                                ]),
                                *ui_btn(pal, "m02_2_ai", {"$ref": b}, "✦ Open AI Discussion Thread", "→ 01.1", "primary"),
                                *ui_btn(pal, "m02_2_apk", {"$ref": b}, "⬇ Download MasterOrchestrator.apk", "✕", "secondary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_ros", "s01_2_root"), ("nav", "s01_1_tab_0", "s01_2_root"), ("nav", "s01_1_tab_2", "s01_3_root"),
                ("nav", "s01_1_tab_3", "s02_1_root"), ("ovl", "s01_1_menu", "m01_1_root"),
                ("nav", "s01_2_back", "s01_1_root"), ("nav", "s01_2_tab_2", "s01_3_root"), ("nav", "s01_2_tab_3", "s02_1_root"),
                ("nav", "s01_3_back", "s01_1_root"), ("nav", "s01_3_tab_0", "s01_2_root"), ("nav", "s01_3_tab_3", "s02_1_root"),
                ("nav", "s02_1_ai", "s01_1_root"), ("ovl", "s02_1_c2", "m02_2_root"), ("ovl", "s02_1_c1", "m02_2_root"),
                ("nav", "s02_2_back", "s01_1_root"), ("nav", "s02_2_retry", "s01_1_root"), ("ovl", "s02_2_ep", "m02_1_root"),
                ("cls", "m01_1_close", None), ("cls", "m01_1_cls", None), ("cls", "m01_1_ren", None),
                ("cls", "m02_1_close", None), ("nav", "m02_1_o1", "s01_1_root"), ("nav", "m02_1_o2", "s02_1_root"), ("nav", "m02_1_o3", "s01_1_root"),
                ("cls", "m02_2_close", None), ("nav", "m02_2_ai", "s01_1_root"), ("cls", "m02_2_apk", None),
            ],
            "flows": [(1, "s01_1_root", "01 · Chromeless AI Agent Workspace"), (2, "s02_1_root", "02 · Dashboard & Failover Dialogs")],
        },

        # --------------------------------------------------------------------
        # 3. FLASHCARDS (/root/flashcards)
        # --------------------------------------------------------------------
        {
            "id": "flashcards",
            "brand": "FLASHCARDS",
            "pal": {
                "page": "#090D12", "bg": "#0D1117", "panel": "#161B22", "card": "#1C2129",
                "border": "#30363D", "accent": "#38BDF8", "accent2": "#FACC15",
                "text": "#F0F6FC", "muted": "#8B949E", "btnText": "#090D12",
            },
            "subtitle": "Python Web Application (:8000) · 4-Digit PIN Gate, 3D Flip Leitner SRS Cards, PrismJS Code, Rich Text/Image Studio & Multimodal Gemini AI Tutor",
            "arch_rows": [
                ("Runtime & DB", "web_server.py (:8000) + SQLite flashcards.db (5 Leitner Boxes)"),
                ("Study Stage", "3D Flip Card · Front/Back Resizable Images · Multi-Page Rear Pager"),
                ("Rich Authoring", "6 Fonts · Color/Highlight Marker · Drag-Drop/Paste Screenshot · Full Editor"),
                ("Gemini AI Tutor", "Multimodal Deck Tutor (#ai-modal) with Mic Speech-to-Text & TTS Readback"),
            ],
            "components": [
                {"component": "Auth/PinNumpadGate", "name": "PinNumpadGate", "importPath": "static/index.html#login-screen", "summary": "4-dot animated PIN lock screen with 12-button tactile numpad & keyboard 0-9 support.", "template": "<div id=\"login-screen\" class=\"login-overlay\">...</div>"},
                {"component": "Chrome/StudyToolbar", "name": "StudyToolbar", "importPath": "static/index.html#app-container", "summary": "Top header (+ Deck, + Card, Stats, Profile, Lock) + Deck/Topic/Card#/Mode filter bar.", "template": "<header class=\"header\">...</header><section class=\"toolbar\">...</section>"},
                {"component": "Study/Flashcard3DStage", "name": "Flashcard3DStage", "importPath": "static/app.js", "summary": "Two-sided 3D flip card supporting PrismJS Python syntax, draggable resize handles & rear pagination.", "template": "renderCurrentCard() // #flashcard"},
                {"component": "Study/LeitnerRatingBar", "name": "LeitnerRatingBar", "importPath": "static/index.html#rating-controls", "summary": "5-button spaced-repetition bar: Back (B), 1 Hard (Box 1), 2 Good (+1 Box), 3 Easy (+2), Skip (S).", "template": "<div id=\"rating-controls\" class=\"rating-controls\">...</div>"},
                {"component": "Editor/RichFormatPopover", "name": "RichFormatPopover", "importPath": "static/index.html#text-format-panel", "summary": "Floating Aa formatting palette (6 fonts, XS–2XL sizes, B/I/U/S, alignment, 10 text & highlight swatches).", "template": "toggleFormatPanel(side) // #text-format-panel"},
                {"component": "AI/GeminiDeckTutorModal", "name": "GeminiDeckTutorModal", "importPath": "static/index.html#ai-modal", "summary": "Context-aware Gemini 2.5 Flash/Pro tutor modal with quick chips, mic input & TTS voice readback.", "template": "openAiTutorModal() // POST /api/ai/chat"},
            ],
            "pages": [
                {
                    "name": "01 · PIN Lock, 3D Study Stage, Flipped Leitner Rating & Completion",
                    "banner": ("01 · PIN NUMPAD LOCK, 3D FLASHCARD STUDY STAGE (FRONT & BACK) & SESSION COMPLETION", "Covers static/index.html, static/app.js & static/style.css across login, card flip, rear pagination, and Leitner scoring."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · 4-Digit PIN Numpad Gate (#login-screen)", "route": "/#login-screen",
                            "hdr": "🔒 Locked Session",
                            "files": ["static/index.html", "static/app.js", "web_server.py"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_1_pin", {"$ref": b}, "ENTER 4-DIGIT PIN TO UNLOCK WORKSPACE", [
                                    ("PIN Indicator", "● ● ○ ○ · Keyboard 0–9 Supported"),
                                    ("Auth Session", "POST /api/auth/verify · HttpOnly Cookie"),
                                ]),
                                *ui_chips(pal, "s01_1_r1", {"$ref": b}, ["  1  ", "  2  ", "  3  ", "  4  ", "  5  "], 0),
                                *ui_chips(pal, "s01_1_r2", {"$ref": b}, ["  6  ", "  7  ", "  8  ", "  9  ", "  0  "], 4),
                                *ui_btn(pal, "s01_1_ok", {"$ref": b}, "🔓 Unlock Flashcards Stage", "→ 01.2", "primary"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "01.2 · Study Stage — Front Question (#card-face-front)", "route": "/#study-front",
                            "hdr": "Python Mastery (#1/42)", "menu": "🔒 Lock",
                            "tabs": ["+ Deck", "+ Card", "📊 Stats", "👤 Profile"], "active_tab": 0,
                            "files": ["static/index.html", "static/app.js", "static/style.css"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_2_flt", {"$ref": b}, ["Deck: Python", "Topic: Async", "Mode: Due (12)"], 2),
                                *ui_kv(pal, "s01_2_card", {"$ref": b}, "FRONT · TOPIC: ASYNCIO · LEITNER BOX 2", [
                                    ("Question", "How does asyncio.gather() handle exceptions?"),
                                    ("Code Block", "await asyncio.gather(*tasks, return_exceptions=True)"),
                                ]),
                                *ui_btn(pal, "s01_2_flip", {"$ref": b}, "↻ Flip Card to Answer (Space)", "→ 01.3", "primary"),
                                *ui_btn(pal, "s01_2_ai", {"$ref": b}, "✨ Ask Gemini Tutor About This Card", "◆ 02.M3", "overlay"),
                                *ui_btn(pal, "s01_2_fmt", {"$ref": b}, "Aa Rich Text Format / ✏️ Edit Card", "◆ 02.M2", "secondary"),
                            ],
                        },
                        {
                            "code": "01.3", "p": "s01_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "01.3 · Flipped Back Answer + Leitner Rating (1–3)", "route": "/#study-back",
                            "hdr": "Answer · Page 1 of 2", "back": True,
                            "tabs": ["+ Deck", "+ Card", "📊 Stats", "👤 Profile"], "active_tab": 0,
                            "files": ["static/index.html", "static/app.js", "db.py"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_3_ans", {"$ref": b}, "BACK EXPLANATION · MULTI-PAGE REAR PAGER (‹ 1/2 ›)", [
                                    ("Default", "First exception propagates immediately to caller."),
                                    ("return_exceptions", "Exceptions returned in result list alongside values."),
                                ]),
                                *ui_btn(pal, "s01_3_hard", {"$ref": b}, "1 · Hard / Missed (Reset → Box 1)", "→ 01.2", "danger"),
                                *ui_btn(pal, "s01_3_good", {"$ref": b}, "2 · Good (+1 Leitner Box)", "→ 01.4", "secondary"),
                                *ui_btn(pal, "s01_3_easy", {"$ref": b}, "3 · Easy (+2 Leitner Boxes)", "→ 01.4", "primary"),
                            ],
                        },
                        {
                            "code": "01.4", "p": "s01_4", "kind": "screen", "x": 1410, "y": 152,
                            "title": "01.4 · Deck Session Complete (#completion-view)", "route": "/#completion-view",
                            "hdr": "🎉 Session Complete!", "back": True,
                            "files": ["static/index.html", "static/app.js"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_4_sum", {"$ref": b}, "DUE REVIEW COMPLETE", [
                                    ("Reviewed Today", "12 / 12 Due Cards · 92% Accuracy"),
                                    ("Box 5 Mastered", "28 Cards Promoted"),
                                ]),
                                *ui_btn(pal, "s01_4_agn", {"$ref": b}, "↻ Review Again / All Cards", "→ 01.2", "primary"),
                                *ui_btn(pal, "s01_4_st", {"$ref": b}, "📊 View Mastery & Leitner Breakdown", "◆ 02.M1", "overlay"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · Modals (Stats, Card Editor, Gemini Tutor) & Profile/Settings",
                    "banner": ("02 · MASTERY STATS, CARD/FORMAT AUTHORING MODALS, GEMINI TUTOR & PROFILE/THEME SETTINGS", "Covers #stats-modal, #add-modal/#edit-modal, #text-format-panel, #ai-modal, #profile-view & #settings-view."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · My Profile & Study KPIs (#profile-view)", "route": "/#profile-view",
                            "hdr": "My Profile", "back": True, "menu": "⚙ Settings",
                            "files": ["static/index.html", "static/app.js", "web_server.py"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_1_prof", {"$ref": b}, "STUDY MASTER · AVATAR & LIFETIME METRICS", [
                                    ("Decks / Cards", "6 Active Decks · 248 Flashcards"),
                                    ("Total Reviews", "1,420 Reviews · 91.4% Accuracy"),
                                ]),
                                *ui_input(pal, "s02_1_nm", {"$ref": b}, "👤", "Display Name: Study Master", "Saved"),
                                *ui_btn(pal, "s02_1_cfg", {"$ref": b}, "⚙ Open Theme & Gemini API Settings", "→ 02.2", "primary"),
                                *ui_btn(pal, "s02_1_cards", {"$ref": b}, "← Back to Flashcards Stage", "→ 01.2", "secondary"),
                            ],
                        },
                        {
                            "code": "02.2", "p": "s02_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "02.2 · Theme Presets & Gemini Key (#settings-view)", "route": "/#settings-view",
                            "hdr": "⚙ Settings", "back": True,
                            "files": ["static/index.html", "static/app.js", "web_server.py"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s02_2_thm", {"$ref": b}, ["Midnight", "OLED", "Ocean", "Cyber", "Daylight"], 0),
                                *ui_kv(pal, "s02_2_ai", {"$ref": b}, "✨ GEMINI AI CONFIGURATION", [
                                    ("API Key Status", "Configured (AIza••••) · Stored Server-Side"),
                                    ("Selected Model", "gemini-2.5-flash (Multimodal)"),
                                ]),
                                *ui_btn(pal, "s02_2_save", {"$ref": b}, "💾 Save & Done", "→ 02.1", "primary"),
                            ],
                        },
                        {
                            "code": "02.M1", "p": "m02_1", "kind": "modal", "x": 960, "y": 152,
                            "title": "02.M1 · Mastery & Leitner Box Stats (#stats-modal)", "route": "overlay:StatsModal",
                            "hdr": "📊 Mastery & Leitner Boxes",
                            "files": ["static/index.html", "static/app.js", "db.py"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m02_1_b", {"$ref": b}, "CARDS BY LEITNER LEVEL (BOX 1–5)", [
                                    ("Box 1 (Daily) / Box 2", "8 cards · 14 cards"),
                                    ("Box 3 / Box 4 / Box 5", "19 cards · 31 cards · 64 Mastered"),
                                ]),
                                *ui_btn(pal, "m02_1_cls", {"$ref": b}, "Close Statistics", "✕", "primary"),
                            ],
                        },
                        {
                            "code": "02.M2", "p": "m02_2", "kind": "modal", "x": 1370, "y": 152,
                            "title": "02.M2 · Create/Edit Card & Rich Format Studio", "route": "overlay:CardEditorModal",
                            "hdr": "Create / Edit Flashcard + Aa",
                            "files": ["static/index.html", "static/app.js"],
                            "body": lambda b, pal: [
                                *ui_input(pal, "m02_2_top", {"$ref": b}, "🏷", "Deck: Python Mastery · Topic: Asyncio", None),
                                *ui_card(pal, "m02_2_img", {"$ref": b}, "📷", "Front & Back Drag-Drop / Ctrl+V Image", "Resizable screenshot + multi-page rear answer (+ Page)"),
                                *ui_chips(pal, "m02_2_fnt", {"$ref": b}, ["Sans", "Serif", "Mono", "Modern", "Highlight"], 2),
                                *ui_btn(pal, "m02_2_sv", {"$ref": b}, "💾 Save Flashcard", "✕", "primary"),
                            ],
                        },
                        {
                            "code": "02.M3", "p": "m02_3", "kind": "modal", "x": 1780, "y": 152,
                            "title": "02.M3 · ✨ Gemini AI Deck Tutor (#ai-modal)", "route": "overlay:GeminiTutorModal",
                            "hdr": "✨ Gemini Tutor · Voice & Chat",
                            "files": ["static/index.html", "static/app.js", "web_server.py"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "m02_3_chp", {"$ref": b}, ["Explain card", "Give example", "Quiz me"], 0),
                                *ui_card(pal, "m02_3_msg", {"$ref": b}, "✨", "Gemini 2.5 Flash", "Think of gather() as running coroutines concurrently in parallel lanes…", "🔊 TTS"),
                                *ui_input(pal, "m02_3_in", {"$ref": b}, "🎙", "Ask a question or tap mic to speak…", "Send"),
                                *ui_btn(pal, "m02_3_cls", {"$ref": b}, "Close Tutor", "✕", "secondary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_ok", "s01_2_root"),
                ("nav", "s01_2_menu", "s01_1_root"), ("nav", "s01_2_flip", "s01_3_root"), ("ovl", "s01_2_ai", "m02_3_root"),
                ("ovl", "s01_2_fmt", "m02_2_root"), ("ovl", "s01_2_tab_1", "m02_2_root"), ("ovl", "s01_2_tab_2", "m02_1_root"), ("nav", "s01_2_tab_3", "s02_1_root"),
                ("nav", "s01_3_back", "s01_2_root"), ("nav", "s01_3_hard", "s01_2_root"), ("nav", "s01_3_good", "s01_4_root"), ("nav", "s01_3_easy", "s01_4_root"),
                ("ovl", "s01_3_tab_1", "m02_2_root"), ("ovl", "s01_3_tab_2", "m02_1_root"), ("nav", "s01_3_tab_3", "s02_1_root"),
                ("nav", "s01_4_back", "s01_3_root"), ("nav", "s01_4_agn", "s01_2_root"), ("ovl", "s01_4_st", "m02_1_root"),
                ("nav", "s02_1_back", "s01_2_root"), ("nav", "s02_1_cards", "s01_2_root"), ("nav", "s02_1_cfg", "s02_2_root"), ("nav", "s02_1_menu", "s02_2_root"),
                ("nav", "s02_2_back", "s02_1_root"), ("nav", "s02_2_save", "s02_1_root"),
                ("cls", "m02_1_close", None), ("cls", "m02_1_cls", None), ("cls", "m02_2_close", None), ("cls", "m02_2_sv", None),
                ("cls", "m02_3_close", None), ("cls", "m02_3_cls", None),
            ],
            "flows": [(1, "s01_1_root", "01 · PIN Unlock & Leitner Study Flow"), (2, "s02_1_root", "02 · Profile, Settings & AI Tutor")],
        },

        # --------------------------------------------------------------------
        # 4. HEXTECH STREAM ANDROID (/root/projects/hextech_android)
        # --------------------------------------------------------------------
        {
            "id": "_legacy_hextech_android",
            "brand": "HEXTECH STREAM",
            "pal": {
                "page": "#04070C", "bg": "#080E18", "panel": "#0E1726", "card": "#142033",
                "border": "#263854", "accent": "#C89B3C", "accent2": "#00F5C4",
                "text": "#F5F7FA", "muted": "#94A3B8", "btnText": "#04070C",
            },
            "subtitle": "Android & Android TV Wrapper (com.hextech.stream v1.0.4) · 4-Slot Native PIN Gate, Prod/Dev Server Dialog, 16:9 PiP & Runeterra Stream Hub",
            "arch_rows": [
                ("Package & TV", "com.hextech.stream · v1.0.4 · Leanback TV Banner + Mobile"),
                ("Security Gate", "4-Box Native PIN Gate → POST /api/pin/verify (+ Offline Secret PIN)"),
                ("Endpoints & PiP", "ServerConfigDialog (Prod https://aminra.xyz vs Dev :8766) · Auto 16:9 PiP"),
                ("Web Realms", "Runeterra Hub · Hextech TV · Sports Hub · Belmont Vault & DVR"),
            ],
            "components": [
                {"component": "Native/PinGateView", "name": "PinGateView", "importPath": "app/src/main/java/com/hextech/stream/MainActivity.kt", "summary": "4-slot glowing gold PIN gate (#pinContainer) with shake animation & POST /api/pin/verify.", "template": "setupPinScreen() // R.id.pinContainer"},
                {"component": "Native/ServerConfigDialog", "name": "ServerConfigDialog", "importPath": "app/src/main/java/com/hextech/stream/ServerConfigDialog.kt", "summary": "DialogFragment triggered by TV KEYCODE_MENU or long-press with Prod (aminra.xyz) & Dev (:8766) presets.", "template": "ServerConfigDialog().show(supportFragmentManager, ServerConfigDialog.TAG)"},
                {"component": "Native/FullscreenPipChrome", "name": "FullscreenPipChrome", "importPath": "app/src/main/java/com/hextech/stream/HextechWebChromeClient.kt", "summary": "Custom HTML5 fullscreen video container + automatic Android O+ 16:9 Picture-in-Picture transition.", "template": "enterPictureInPictureMode(PictureInPictureParams.Builder().setAspectRatio(Rational(16, 9)).build())"},
                {"component": "Web/RuneterraWelcomeHub", "name": "RuneterraWelcomeHub", "importPath": "/root/projects/hextech_tv/web/index.html#view-home", "summary": "Runeterra landing view launching Hextech TV (Drogon), Tune Streams, Movies/Series Search & Favorites.", "template": "<section id=\"view-home\" class=\"view runeterra-home\">...</section>"},
                {"component": "Web/SportsHubSchedule", "name": "SportsHubSchedule", "importPath": "/root/projects/hextech_tv/web/app.js", "summary": "Live Sports Hub schedule combining Yahoo scoreboard + Drogon live event streams.", "template": "loadSportsHubSchedule()"},
                {"component": "Web/BelmontVaultDvr", "name": "BelmontVaultDvr", "importPath": "/root/projects/hextech_tv/server/core/library_player.py", "summary": "Belmont Vault MKV→FFmpeg HLS library & IPTV User-Agent DVR live recording manager.", "template": "unlockBelmontVault('alucard') // library_player.py + dvr_capture.py"},
            ],
            "pages": [
                {
                    "name": "01 · Native PIN Gate, Prod/Dev Server Config, Offline & PiP",
                    "banner": ("01 · NATIVE ANDROID / TV PIN GATE, SERVER CONFIG DIALOG, ERROR RECOVERY & 16:9 PIP", "Covers MainActivity.kt, ServerConfigDialog.kt, HextechWebChromeClient.kt & HextechWebViewClient.kt."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · Native 4-Slot PIN Gate (pinContainer)", "route": "native://pin-gate",
                            "hdr": "Hextech Access Gate", "menu": "◆ Server",
                            "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "app/src/main/res/layout/activity_main.xml"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_1_pin", {"$ref": b}, "4-SLOT HEXTECH GOLD PIN VERIFICATION", [
                                    ("PIN Slots", "[ ● ]  [ ● ]  [ ● ]  [ ● ]  (bg_pin_box_active)"),
                                    ("Verification", "POST https://aminra.xyz/api/pin/verify + Offline Fallback"),
                                ]),
                                *ui_btn(pal, "s01_1_unlock", {"$ref": b}, "🔓 Verify PIN & Launch Stream Hub", "→ 02.1", "primary"),
                                *ui_btn(pal, "s01_1_srv", {"$ref": b}, "⚙ Configure Server URL (Prod / Dev :8766)", "◆ 01.M1", "overlay"),
                                *ui_btn(pal, "s01_1_err", {"$ref": b}, "⚠ Simulate Connection Error State", "→ 01.2", "secondary"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "01.2 · Connection Error & 16:9 PiP Mode", "route": "native://error-and-pip",
                            "hdr": "Stream Recovery & PiP", "back": True,
                            "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "app/src/main/java/com/hextech/stream/HextechWebViewClient.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_2_pip", {"$ref": b}, "NATIVE ERROR RECOVERY & 16:9 PICTURE-IN-PICTURE", [
                                    ("TV Remote Keys", "KEYCODE_MENU → Server Dialog · PLAY/PAUSE → JS Video"),
                                    ("Auto PiP", "onUserLeaveHint() enters 16:9 floating video window"),
                                ]),
                                *ui_btn(pal, "s01_2_retry", {"$ref": b}, "↻ Retry Stream Server", "→ 02.1", "primary"),
                                *ui_btn(pal, "s01_2_cfg", {"$ref": b}, "⚙ Switch Prod / Dev (:8766) Endpoint", "◆ 01.M1", "overlay"),
                            ],
                        },
                        {
                            "code": "01.M1", "p": "m01_1", "kind": "modal", "x": 960, "y": 152,
                            "title": "01.M1 · ServerConfigDialog (Prod vs Dev :8766)", "route": "overlay:ServerConfigDialog",
                            "hdr": "Hextech Server Endpoint",
                            "files": ["app/src/main/java/com/hextech/stream/ServerConfigDialog.kt", "app/src/main/res/layout/dialog_server_config.xml"],
                            "body": lambda b, pal: [
                                *ui_input(pal, "m01_1_url", {"$ref": b}, "🌐", "https://aminra.xyz", "Active"),
                                *ui_btn(pal, "m01_1_prod", {"$ref": b}, "⬡ Preset: Production (https://aminra.xyz)", "→ 02.1", "primary"),
                                *ui_btn(pal, "m01_1_dev", {"$ref": b}, "🧪 Preset: Dev Sandbox (http://aminra.xyz:8766)", "→ 02.1", "secondary"),
                                *ui_btn(pal, "m01_1_cls", {"$ref": b}, "Cancel", "✕", "overlay"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · Runeterra Stream Hub, Live TV, Sports & Belmont Vault/DVR",
                    "banner": ("02 · EMBEDDED HEXTECH STREAM WEB REALMS: RUNETERRA HUB, LIVE TV, SPORTS HUB & BELMONT VAULT/DVR", "Covers WebView-rendered Hextech Stream views (/root/projects/hextech_tv/web/index.html & app.js)."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · Runeterra Welcome Hub (#view-home)", "route": "/#view-home",
                            "hdr": "Runeterra · Welcome Back", "menu": "⚙ Server",
                            "tabs": ["Home", "Live & Sports", "Belmont Vault", "DVR"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "/root/projects/hextech_tv/web/index.html"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "s02_1_drg", {"$ref": b}, "🐉", "Hextech TV (Drogon)", "Live TV · Sports Hub · PPV Events", "→ 02.2"),
                                *ui_card(pal, "s02_1_tun", {"$ref": b}, "🎬", "Tune Streams (Xtream / Stalker)", "Movies · Series · Live Channels", "→ 02.2"),
                                *ui_card(pal, "s02_1_bel", {"$ref": b}, "🏰", "Belmont Vault (AI Phrase Unlock)", "Chat 'alucard' / 'belmont' → MKV HLS Vault", "→ 02.3"),
                                *ui_btn(pal, "s02_1_dvr", {"$ref": b}, "⏺ Open Live IPTV DVR Recordings", "→ 02.3", "secondary"),
                            ],
                        },
                        {
                            "code": "02.2", "p": "s02_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "02.2 · Live TV, Sports Hub & Plyr Fullscreen", "route": "/#drogon-sports",
                            "hdr": "Hextech TV & Sports Hub", "back": True,
                            "tabs": ["Home", "Live & Sports", "Belmont Vault", "DVR"], "active_tab": 1,
                            "files": ["/root/projects/hextech_tv/web/app.js", "/root/projects/hextech_tv/web/drogon.css"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s02_2_chp", {"$ref": b}, ["Sports Hub", "Live Channels", "PPV", "Favorites"], 0),
                                *ui_card(pal, "s02_2_ev1", {"$ref": b}, "🏀", "NBA Live · Celtics vs Knicks", "Yahoo Scoreboard + 3 Live Stream Mirrors", "▶ Play"),
                                *ui_card(pal, "s02_2_ev2", {"$ref": b}, "⚽", "UEFA Champions League · 1080p HLS", "Tap Fullscreen → HextechWebChromeClient + PiP", "▶ Play"),
                                *ui_btn(pal, "s02_2_rec", {"$ref": b}, "⏺ Start Server DVR Capture (IPTV UA)", "→ 02.3", "primary"),
                            ],
                        },
                        {
                            "code": "02.3", "p": "s02_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "02.3 · Belmont Vault HLS Library & DVR Manager", "route": "/#belmont-dvr",
                            "hdr": "Belmont Vault & DVR", "back": True,
                            "tabs": ["Home", "Live & Sports", "Belmont Vault", "DVR"], "active_tab": 2,
                            "files": ["/root/projects/hextech_tv/server/core/library_player.py", "/root/projects/hextech_tv/server/core/dvr_capture.py"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_3_vlt", {"$ref": b}, "BELMONT VAULT UNLOCKED (FFMPEG HLS TRANSCODER)", [
                                    ("MKV Pipeline", "library_player.py → Segmented HLS + Subtitles"),
                                    ("DVR Engine", "dvr_capture.py → Background TS/MP4 Capture"),
                                ]),
                                *ui_card(pal, "s02_3_m1", {"$ref": b}, "🦇", "Castlevania Complete Collection", "Direct HLS Stream · Multi-Audio", "▶ Play"),
                                *ui_card(pal, "s02_3_d1", {"$ref": b}, "⏺", "DVR · NBA_BOS_vs_NYK_2026-11-20.mp4", "Recording Active (00:42:18 · 1.9 GB)", "Manage"),
                                *ui_btn(pal, "s02_3_home", {"$ref": b}, "← Back to Runeterra Hub", "→ 02.1", "secondary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_unlock", "s02_1_root"), ("ovl", "s01_1_srv", "m01_1_root"), ("ovl", "s01_1_menu", "m01_1_root"), ("nav", "s01_1_err", "s01_2_root"),
                ("nav", "s01_2_back", "s01_1_root"), ("nav", "s01_2_retry", "s02_1_root"), ("ovl", "s01_2_cfg", "m01_1_root"),
                ("cls", "m01_1_close", None), ("cls", "m01_1_cls", None), ("nav", "m01_1_prod", "s02_1_root"), ("nav", "m01_1_dev", "s02_1_root"),
                ("ovl", "s02_1_menu", "m01_1_root"), ("nav", "s02_1_drg", "s02_2_root"), ("nav", "s02_1_tun", "s02_2_root"),
                ("nav", "s02_1_bel", "s02_3_root"), ("nav", "s02_1_dvr", "s02_3_root"),
                ("nav", "s02_1_tab_1", "s02_2_root"), ("nav", "s02_1_tab_2", "s02_3_root"), ("nav", "s02_1_tab_3", "s02_3_root"),
                ("nav", "s02_2_back", "s02_1_root"), ("nav", "s02_2_rec", "s02_3_root"), ("nav", "s02_2_tab_0", "s02_1_root"), ("nav", "s02_2_tab_2", "s02_3_root"),
                ("nav", "s02_3_back", "s02_1_root"), ("nav", "s02_3_home", "s02_1_root"), ("nav", "s02_3_tab_0", "s02_1_root"), ("nav", "s02_3_tab_1", "s02_2_root"),
            ],
            "flows": [(1, "s01_1_root", "01 · Native PIN Gate & Endpoint Config"), (2, "s02_1_root", "02 · Runeterra Stream Hub & Belmont Vault")],
        },

        # --------------------------------------------------------------------
        # 5. BYOS STUDIO / VSC_IDE (/root/projects/vsc_ide)
        # --------------------------------------------------------------------
        {
            "id": "vsc_ide",
            "brand": "BYOS STUDIO",
            "pal": {
                "page": "#090B12", "bg": "#0F111A", "panel": "#161824", "card": "#1E2132",
                "border": "#26293D", "accent": "#38BDF8", "accent2": "#6366F1",
                "text": "#F1F5F9", "muted": "#94A3B8", "btnText": "#090B12",
            },
            "subtitle": "Jetpack Compose Android VS Code IDE Client (com.example.codeserverapp) · Biometric Gate, 5-Tab Server Setup, Split Coding KeyBar, Encrypted Key Vault & Cloud Vouchers",
            "arch_rows": [
                ("Package & UI", "com.example.codeserverapp · Jetpack Compose + Desktop WebView"),
                ("5 Setup Tabs", "CONNECTION · SAVED_PROFILES · VS_CODE · API_KEYS · SETTINGS_ACCOUNT"),
                ("IDE Ergonomics", "Desktop Viewport Enforcement JS + Split/Unified Custom Coding KeyBar"),
                ("Vault & Cloud", "Encrypted ApiKeyVaultManager + CloudVouchersDialog (voucher_server/server.py)"),
            ],
            "components": [
                {"component": "Security/BiometricLockScreen", "name": "BiometricLockScreen", "importPath": "app/src/main/java/com/example/codeserverapp/MainActivity.kt", "summary": "BiometricPrompt fingerprint/credential gate protecting saved SSH/code-server profiles & API keys.", "template": "BiometricLockScreen(onUnlock = { promptBiometricUnlock(...) })"},
                {"component": "Setup/LiveLatencyRadarBadge", "name": "LiveLatencyRadarBadge", "importPath": "app/src/main/java/com/example/codeserverapp/ui/ServerSetupScreen.kt", "summary": "5-second live HTTP HEAD RTT latency pill probing the active code-server URL.", "template": "LiveLatencyRadarBadge(latencyMs = activeServerLatencyMs, isOnline = isActiveServerOnline)"},
                {"component": "Setup/ServerSetup5Tabs", "name": "ServerSetupScreen", "importPath": "app/src/main/java/com/example/codeserverapp/ui/ServerSetupScreen.kt", "summary": "5-tab setup studio for server URL, multi-profile management, VS Code settings, API vault & Pro account.", "template": "ServerSetupScreen(initialTab = setupInitialTab, profiles = profilesList, ...)"},
                {"component": "IDE/FloatingCodingKeyBar", "name": "FloatingCodingKeyBar", "importPath": "app/src/main/java/com/example/codeserverapp/MainActivity.kt", "summary": "Customizable unified or foldable-split coding toolbar (ESC, TAB, CTRL, ALT, arrows, symbols & Vault key).", "template": "CodingKeyBar(keys = keyBarKeys, split = keyBarSplit, opacity = keyBarOpacity)"},
                {"component": "Vault/ApiKeyQuickCopyModal", "name": "ApiKeyQuickCopyModal", "importPath": "app/src/main/java/com/example/codeserverapp/ui/ApiKeyQuickCopyModal.kt", "summary": "In-IDE floating modal copying masked OpenAI/Gemini/Anthropic/GitHub keys straight into clipboard.", "template": "ApiKeyQuickCopyModal(vaultManager = apiKeyVaultManager, onDismiss = ...)"},
                {"component": "Cloud/CloudVouchersDialog", "name": "CloudVouchersDialog", "importPath": "app/src/main/java/com/example/codeserverapp/ui/CloudVouchersDialog.kt", "summary": "Cloud IDE voucher redemption dialog backed by voucher_server/server.py SQLite provisioning.", "template": "CloudVouchersDialog(voucherManager = cloudVoucherManager, onDismiss = ...)"},
            ],
            "pages": [
                {
                    "name": "01 · Biometric Gate & 5-Tab Server Setup Studio",
                    "banner": ("01 · BIOMETRIC GATE & 5-TAB BYOS SERVER SETUP STUDIO (CONNECTION · PROFILES · VS CODE · VAULT)", "Covers MainActivity.kt, ServerSetupScreen.kt, VsCodeSettingsTabContent.kt & ApiKeysTabContent.kt."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · Biometric Lock Screen", "route": "byos://biometric-lock",
                            "hdr": "BYOS Studio Locked",
                            "files": ["app/src/main/java/com/example/codeserverapp/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_1_bio", {"$ref": b}, "BIOMETRICPROMPT HARDWARE AUTHENTICATION", [
                                    ("Protected Assets", "code-server Passwords + Encrypted API Key Vault"),
                                    ("Auth Modes", "Fingerprint / Face / Device PIN Credential"),
                                ]),
                                *ui_btn(pal, "s01_1_unlk", {"$ref": b}, "🔓 Authenticate & Open Setup Studio", "→ 01.2", "primary"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 510, "y": 152,
                            "title": "01.2 · Setup Tab 1 & 2 · Connection & Profiles", "route": "byos://setup/connection",
                            "hdr": "BYOS Setup · Connection", "menu": "◆ Vouchers",
                            "tabs": ["Connect", "Profiles", "VS Code", "API Keys"], "active_tab": 0,
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/ServerSetupScreen.kt", "app/src/main/java/com/example/codeserverapp/data/ProfileManager.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_2_rad", {"$ref": b}, "LIVE LATENCY RADAR · ONLINE (22 ms)", [
                                    ("Active Server", "https://aminra.xyz:8443 · Auto-Connect: ON"),
                                    ("Saved Profiles", "3 Profiles (Primary VPS · Dev Container · Cloud Tier)"),
                                ]),
                                *ui_input(pal, "s01_2_url", {"$ref": b}, "🖥", "https://aminra.xyz:8443/?folder=/root/projects", "22ms"),
                                *ui_btn(pal, "s01_2_go", {"$ref": b}, "▶ Launch Fullscreen VS Code IDE", "→ 02.1", "primary"),
                                *ui_btn(pal, "s01_2_vch", {"$ref": b}, "☁ Redeem Cloud IDE Voucher", "◆ 02.M3", "overlay"),
                            ],
                        },
                        {
                            "code": "01.3", "p": "s01_3", "kind": "screen", "x": 960, "y": 152,
                            "title": "01.3 · Setup Tab 3 · VS Code & Viewport Sync", "route": "byos://setup/vscode",
                            "hdr": "VS Code Preferences",
                            "tabs": ["Connect", "Profiles", "VS Code", "API Keys"], "active_tab": 2,
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/VsCodeSettingsTabContent.kt", "app/src/main/java/com/example/codeserverapp/model/VsCodeSettings.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s01_3_vs", {"$ref": b}, "WORKBENCH & DESKTOP VIEWPORT ENFORCEMENT", [
                                    ("Color Theme", "Default Dark Modern · JetBrains Mono 14px"),
                                    ("Desktop Scale", "100% Desktop Chrome UA · Pinch/Split Ready"),
                                ]),
                                *ui_btn(pal, "s01_3_kb", {"$ref": b}, "⌨ Customize Coding KeyBar & Split Layout", "◆ 02.M1", "overlay"),
                                *ui_btn(pal, "s01_3_ide", {"$ref": b}, "▶ Apply & Open IDE Workbench", "→ 02.1", "primary"),
                            ],
                        },
                        {
                            "code": "01.4", "p": "s01_4", "kind": "screen", "x": 1410, "y": 152,
                            "title": "01.4 · Setup Tab 4 & 5 · API Key Vault & Account", "route": "byos://setup/api-keys",
                            "hdr": "Encrypted API Key Vault",
                            "tabs": ["Connect", "Profiles", "VS Code", "API Keys"], "active_tab": 3,
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/ApiKeysTabContent.kt", "app/src/main/java/com/example/codeserverapp/data/ApiKeyVaultManager.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "s01_4_k1", {"$ref": b}, "🔑", "GEMINI_API_KEY · Google AI", "AIzaSy••••••••92F · Encrypted AES-GCM", "Copy"),
                                *ui_card(pal, "s01_4_k2", {"$ref": b}, "🔑", "ANTHROPIC_API_KEY · Claude", "sk-ant-••••••••41A · Quick-Copy Enabled", "Copy"),
                                *ui_card(pal, "s01_4_k3", {"$ref": b}, "🔑", "GITHUB_TOKEN · Repo PAT", "ghp_••••••••88X · Scoped repo,workflow", "Copy"),
                                *ui_btn(pal, "s01_4_back", {"$ref": b}, "← Back to Connection Tab", "→ 01.2", "secondary"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · Fullscreen VS Code IDE, Split KeyBar & Studio Modals",
                    "banner": ("02 · FULLSCREEN DESKTOP VS CODE IDE WORKBENCH, FOLDABLE SPLIT KEYBAR & VAULT/VOUCHER MODALS", "Covers MainActivity.kt IDE screen, DesktopLayoutUtils.kt, KeyBarCustomizerDialog.kt, ApiKeyQuickCopyModal.kt & CloudVouchersDialog.kt."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · Fullscreen VS Code IDE + Coding KeyBar", "route": "byos://ide/workbench",
                            "hdr": "code-server · /root/projects", "back": True, "menu": "🔑 Vault",
                            "files": ["app/src/main/java/com/example/codeserverapp/MainActivity.kt", "app/src/main/java/com/example/codeserverapp/ui/DesktopLayoutUtils.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "s02_1_wb", {"$ref": b}, "IMMERSIVE BORDERLESS CODE-SERVER WORKBENCH", [
                                    ("Open Editor", "MainActivity.kt · Integrated Terminal zsh"),
                                    ("Viewport JS", "DESKTOP_VIEWPORT_ENFORCEMENT_JS Active"),
                                ]),
                                *ui_chips(pal, "s02_1_kb", {"$ref": b}, ["ESC", "TAB", "CTRL", "ALT", "{ }", "( )", "← →"], 2),
                                *ui_btn(pal, "s02_1_vlt", {"$ref": b}, "🔑 Quick-Copy API Key into Terminal", "◆ 02.M2", "primary"),
                                *ui_btn(pal, "s02_1_cust", {"$ref": b}, "⌨ KeyBar Split / Opacity Customizer", "◆ 02.M1", "overlay"),
                                *ui_btn(pal, "s02_1_setup", {"$ref": b}, "⚙ Return to BYOS Setup Studio", "→ 01.2", "secondary"),
                            ],
                        },
                        {
                            "code": "02.M1", "p": "m02_1", "kind": "modal", "x": 510, "y": 152,
                            "title": "02.M1 · KeyBarCustomizerDialog (Split & Opacity)", "route": "overlay:KeyBarCustomizerDialog",
                            "hdr": "Coding KeyBar Customizer",
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/KeyBarCustomizerDialog.kt", "app/src/main/java/com/example/codeserverapp/model/CodingKey.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m02_1_cfg", {"$ref": b}, "FOLDABLE ERGONOMIC THUMB SPLIT", [
                                    ("Split Mode", "ON · 42% Left / Gap / 42% Right"),
                                    ("Bar Height & Alpha", "44dp · Bar 85% · Keys 92% Opacity"),
                                ]),
                                *ui_btn(pal, "m02_1_sv", {"$ref": b}, "Save KeyBar Layout", "✕", "primary"),
                            ],
                        },
                        {
                            "code": "02.M2", "p": "m02_2", "kind": "modal", "x": 920, "y": 152,
                            "title": "02.M2 · ApiKeyQuickCopyModal (In-IDE Vault)", "route": "overlay:ApiKeyQuickCopyModal",
                            "hdr": "🔑 Quick-Copy API Key",
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/ApiKeyQuickCopyModal.kt", "app/src/main/java/com/example/codeserverapp/data/ApiKeyVaultManager.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "m02_2_k1", {"$ref": b}, "📋", "GEMINI_API_KEY", "Tap to copy & auto-clear clipboard", "Copy"),
                                *ui_card(pal, "m02_2_k2", {"$ref": b}, "📋", "ANTHROPIC_API_KEY", "Tap to copy into terminal paste buffer", "Copy"),
                                *ui_btn(pal, "m02_2_cls", {"$ref": b}, "Done", "✕", "primary"),
                            ],
                        },
                        {
                            "code": "02.M3", "p": "m02_3", "kind": "modal", "x": 1330, "y": 152,
                            "title": "02.M3 · CloudVouchersDialog + Voucher Server", "route": "overlay:CloudVouchersDialog",
                            "hdr": "☁ BYOS Cloud IDE Vouchers",
                            "files": ["app/src/main/java/com/example/codeserverapp/ui/CloudVouchersDialog.kt", "app/src/main/java/com/example/codeserverapp/data/VoucherApiClient.kt", "voucher_server/server.py"],
                            "body": lambda b, pal: [
                                *ui_input(pal, "m02_3_code", {"$ref": b}, "🎟", "BYOS-PRO-2026-XXXX", "Verify"),
                                *ui_kv(pal, "m02_3_tier", {"$ref": b}, "PROVISIONED CLOUD WORKSPACE TIER", [
                                    ("Voucher API", "voucher_server/server.py + vouchers.db"),
                                    ("Instance Spec", "4 vCPU · 8 GB RAM · Auto-Added to Profiles"),
                                ]),
                                *ui_btn(pal, "m02_3_cls", {"$ref": b}, "Redeem & Add Profile", "✕", "primary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_unlk", "s01_2_root"),
                ("nav", "s01_2_go", "s02_1_root"), ("ovl", "s01_2_vch", "m02_3_root"), ("ovl", "s01_2_menu", "m02_3_root"),
                ("nav", "s01_2_tab_2", "s01_3_root"), ("nav", "s01_2_tab_3", "s01_4_root"),
                ("ovl", "s01_3_kb", "m02_1_root"), ("nav", "s01_3_ide", "s02_1_root"),
                ("nav", "s01_3_tab_0", "s01_2_root"), ("nav", "s01_3_tab_3", "s01_4_root"),
                ("nav", "s01_4_back", "s01_2_root"), ("nav", "s01_4_tab_0", "s01_2_root"), ("nav", "s01_4_tab_2", "s01_3_root"),
                ("nav", "s02_1_back", "s01_2_root"), ("nav", "s02_1_setup", "s01_2_root"),
                ("ovl", "s02_1_menu", "m02_2_root"), ("ovl", "s02_1_vlt", "m02_2_root"), ("ovl", "s02_1_cust", "m02_1_root"),
                ("cls", "m02_1_close", None), ("cls", "m02_1_sv", None),
                ("cls", "m02_2_close", None), ("cls", "m02_2_cls", None),
                ("cls", "m02_3_close", None), ("cls", "m02_3_cls", None),
            ],
            "flows": [(1, "s01_1_root", "01 · Biometric Unlock & 5-Tab Setup"), (2, "s02_1_root", "02 · Fullscreen VS Code IDE & Vault")],
        },

        # --------------------------------------------------------------------
        # 6. FIGCRAFT STUDIO (/root/projects/figcraft_android + /opt/figcraft-mcp)
        # --------------------------------------------------------------------
        {
            "id": "figcraft_android",
            "brand": "FIGCRAFT",
            "pal": {
                "page": "#07090E", "bg": "#0B0E14", "panel": "#131720", "card": "#19202E",
                "border": "#283247", "accent": "#C084FC", "accent2": "#38BDF8",
                "text": "#F1F5F9", "muted": "#94A3B8", "btnText": "#090B10",
            },
            "subtitle": "Galaxy Z Fold 8 & Android Chromeless Wireframe Studio · Multi-Level Component Isolation, Left/Right Sub-Component Rails, Direct ✦ Gemini 4 Carbon Chat & OTA APK Self-Updater",
            "arch_rows": [
                ("Package & SDK", "com.hextech.figcraft · v1.2.0 · Chromeless Fold 8 WebView + Native Bridge"),
                ("✦ Gemini Live", "Direct SSE & REST bridge (/api/gemini/* -> :8780) to app:figcraft_android, Studio App & Master"),
                ("Deep Isolation", "Infinite isolationStack · Left/Right component rails · 1-level ← Back + hardware Back"),
                ("7 Live Studios", "Relofy (:8445), FigCraft (:8456), Shield TV (:8451), Orchestrator (:8452), Flashcards, Stream, BYOS"),
            ],
            "components": [
                {"component": "Header/StudioTopBar", "name": "StudioTopBar", "importPath": "/opt/figcraft-mcp/app_wireframe_runtime.py", "summary": "Single-row Fold 8 top bar with ☰ Layers, Live Page Picker, Zoom %, ✦ Gemini Live button, ⚡ Code & ⋯ Menu.", "template": "StudioTopBar(onToggleGemini = ::toggleGeminiDrawer, onFit = ::fitToStage)"},
                {"component": "Isolation/LeftComponentRail", "name": "IsolationLeftRail", "importPath": "/opt/figcraft-mcp/app_wireframe_runtime.py", "summary": "Stage-left glass rail with 1-level ← Back button, clickable isolation stack breadcrumbs & direct child list.", "template": "IsolationLeftRail(stack = isolationStack, onBack = ::stepBackIsolation, onIsolate = ::isolateNodeById)"},
                {"component": "Isolation/RightSubComponentRail", "name": "IsolationRightRail", "importPath": "/opt/figcraft-mcp/app_wireframe_runtime.py", "summary": "Stage-right breakdown rail showing selected asset sub-components, ▣ Isolate button & ✦ Ask Gemini action.", "template": "IsolationRightRail(selected = currentSelectedNode, onAskGemini = ::openGeminiWithContext)"},
                {"component": "Hud/QuickSelectionPill", "name": "QuickSelectionPill", "importPath": "/opt/figcraft-mcp/app_wireframe_runtime.py", "summary": "Floating bottom canvas HUD with ← Back, layer cycle chip, ▣ Isolate, ✦ Gemini, 📋 Copy & → Route jump.", "template": "QuickSelectionHud(node = activeNode, onIsolate = ::isolateNode, onAskGemini = ::openGeminiWithContext)"},
                {"component": "Gemini/GeminiLiveThreadDrawer", "name": "GeminiLiveDrawer", "importPath": "/opt/figcraft-mcp/app_wireframe_runtime.py", "summary": "Direct Gemini 4 Carbon SSE chat drawer with target switcher (FigCraft / Studio App / Master), 🎯 Context & 📸 Snapshot.", "template": "GeminiLiveDrawer(target = gemActiveTarget, includeContext = true, onSend = ::sendGeminiPrompt)"},
                {"component": "Native/FloatingAndroidStudioPill", "name": "FloatingStudioPill", "importPath": "app/src/main/res/layout/activity_main.xml", "summary": "Always-reachable bottom-left Android native dock with ⬡ Apps switcher, ✦ Gemini trigger & ⬇ Update APK.", "template": "FloatingStudioPill(onApps = ::showAppSwitcherDialog, onGemini = ::openGeminiAssistant, onUpdate = ::downloadAndInstallLatestApk)"},
            ],
            "pages": [
                {
                    "name": "01 · Live Canvas, Multi-Level Isolation & ✦ Gemini Chat",
                    "banner": ("01 · FOLD 8 LIVE CANVAS, MULTI-LEVEL COMPONENT ISOLATION & DIRECT ✦ GEMINI CHAT", "Covers MainActivity.kt, activity_main.xml & app_wireframe_runtime.py across full-page canvas, deep isolation rails, and live Gemini 4 Carbon querying."),
                    "frames": [
                        {
                            "code": "01.1", "p": "s01_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "01.1 · Live Multi-Touch Studio Canvas & ✦ Gemini Header", "route": "figcraftstudio://open?app=expo-ui",
                            "hdr": "01 · Entry & Auth ▾", "menu": "✦ Gemini",
                            "tabs": ["⬡ Relofy", "✦ Gemini", "▣ Isolate", "⬇ APK"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/figcraft/MainActivity.kt", "app/src/main/res/layout/activity_main.xml", "/opt/figcraft-mcp/app_wireframe_runtime.py"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_1_ch", {"$ref": b}, ["☰ Layers", "30% Fit", "✦ Gemini", "⚡ Code", "⋯ More"], 2),
                                *ui_card(pal, "s01_1_c1", {"$ref": b}, "▣", "Verify Identity & Tax ID", "Selected screen frame on pinch-zoom dot-grid stage", "Isolate →"),
                                *ui_card(pal, "s01_1_c2", {"$ref": b}, "✦", "Query Gemini Directly From Canvas", "Tap ✦ Gemini in header, selection pill, or native dock", "01.M1"),
                                *ui_kv(pal, "s01_1_kv", {"$ref": b}, "FLOATING SELECTION PILL & NATIVE DOCK", [
                                    ("Selection Pill", "Verify Identity 1/3 · ▣ Isolate · ✦ Gemini · 📋 Copy"),
                                    ("Native Dock", "⬡ Relofy  |  ✦ Gemini  |  ⬇ Update APK"),
                                ]),
                                *ui_btn(pal, "s01_1_iso", {"$ref": b}, "▣ Isolate Selected Component", "→ 01.2", "primary"),
                                *ui_btn(pal, "s01_1_gem", {"$ref": b}, "✦ Open Gemini Direct Thread", "◆ 01.M1", "overlay"),
                            ],
                        },
                        {
                            "code": "01.2", "p": "s01_2", "kind": "screen", "x": 520, "y": 152,
                            "title": "01.2 · Level-1 Isolation + Left & Right Component Rails", "route": "studio://isolate/level-1",
                            "hdr": "Isolated · Level 1", "back": True, "menu": "✦ Gemini",
                            "tabs": ["← Back", "▣ Isolate", "✦ Gemini", "📋 Copy"], "active_tab": 1,
                            "files": ["/opt/figcraft-mcp/app_wireframe_runtime.py", "/opt/figcraft-mcp/relofy_live_viewer.py"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_2_tr", {"$ref": b}, ["Full Page", "1 · Scroll Content"], 1),
                                *ui_kv(pal, "s01_2_left", {"$ref": b}, "LEFT RAIL · COMPONENTS ON ISOLATION (5)", [
                                    ("TEXT · Verify Contractor OTP", "[▣]"),
                                    ("FRAME · 8 3 6 4 2 0 (2 sub)", "[▣]"),
                                    ("FRAME · Verify (Crew persona) ★", "[▣]"),
                                ]),
                                *ui_card(pal, "s01_2_ctr", {"$ref": b}, "🎯", "Center Stage · Verify (Crew persona)", "Highlighted inside isolated Scroll Content card", "350×37"),
                                *ui_kv(pal, "s01_2_right", {"$ref": b}, "RIGHT RAIL · COMPONENTS ON SELECTED (2)", [
                                    ("TEXT · Verify (Crew persona)", "[▣]"),
                                    ("TEXT · → /find-work", "[▣]"),
                                ]),
                                *ui_btn(pal, "s01_2_drill", {"$ref": b}, "▣ Isolate Selected Asset (Drill L2)", "→ 01.3", "primary"),
                                *ui_btn(pal, "s01_2_ask", {"$ref": b}, "✦ Ask Gemini About Selected Asset", "◆ 01.M1", "overlay"),
                            ],
                        },
                        {
                            "code": "01.3", "p": "s01_3", "kind": "screen", "x": 980, "y": 152,
                            "title": "01.3 · Level-2 Deep Sub-Component Isolation & ← Back", "route": "studio://isolate/level-2",
                            "hdr": "Isolated · Level 2", "back": True, "menu": "✦ Gemini",
                            "tabs": ["← Back (L1)", "✦ Gemini", "↩ Full Page", "⚡ Code"], "active_tab": 0,
                            "files": ["/opt/figcraft-mcp/app_wireframe_runtime.py"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "s01_3_tr", {"$ref": b}, ["Full Page", "1·Scroll", "2·Verify (Crew)"], 2),
                                *ui_kv(pal, "s01_3_left", {"$ref": b}, "LEFT RAIL · COMPONENTS ON VERIFY (CREW) (2)", [
                                    ("TEXT · Verify (Crew persona)", "[▣]"),
                                    ("TEXT · → /find-work", "[▣]"),
                                ]),
                                *ui_kv(pal, "s01_3_right", {"$ref": b}, "RIGHT RAIL · PEER SIBLINGS ON SCROLL CONTENT", [
                                    ("FRAME · Verify (Solo persona)", "Sibling [▣]"),
                                    ("FRAME · Verify (Company persona)", "Sibling [▣]"),
                                ]),
                                *ui_btn(pal, "s01_3_bk1", {"$ref": b}, "← Back One Level (Return to L1)", "→ 01.2", "secondary"),
                                *ui_btn(pal, "s01_3_exit", {"$ref": b}, "↩ Exit All Levels to Full Page", "→ 01.1", "secondary"),
                                *ui_btn(pal, "s01_3_gem", {"$ref": b}, "✦ Query Gemini With L2 Snapshot", "◆ 01.M1", "overlay"),
                            ],
                        },
                        {
                            "code": "01.M1", "p": "m01_1", "kind": "modal", "x": 1440, "y": 152,
                            "title": "01.M1 · ✦ Gemini 4 Carbon Direct Live Chat Drawer", "route": "overlay://gemini-live-drawer",
                            "hdr": "✦ Gemini Live · Direct Thread",
                            "files": ["/opt/figcraft-mcp/app_wireframe_runtime.py", "/opt/figcraft-mcp/relofy_live_viewer.py", "/root/service-monitor/agy_orchestrator.js"],
                            "body": lambda b, pal: [
                                *ui_chips(pal, "m01_1_tg", {"$ref": b}, ["✦ FigCraft Studio (Here)", "📱 Relofy", "🌐 Master"], 0),
                                *ui_card(pal, "m01_1_u", {"$ref": b}, "👤", "You · Attached #4294967741", "Update Verify (Crew persona) in UI, app & wireframe", "Now"),
                                *ui_card(pal, "m01_1_a", {"$ref": b}, "✦", "Gemini 4 Carbon · Streaming SSE", "🧠 Reasoning + tool_update -> auto-refreshes canvas live", "LIVE"),
                                *ui_chips(pal, "m01_1_ctx", {"$ref": b}, ["🎯 Verify (Crew)", "📸 Snapshot ON", "⚡ /btw"], 0),
                                *ui_input(pal, "m01_1_inp", {"$ref": b}, "✦", "Message Gemini directly here…", "Enter"),
                                *ui_btn(pal, "m01_1_send", {"$ref": b}, "✦ Send Direct to Antigravity Thread", None, "primary"),
                            ],
                        },
                    ],
                },
                {
                    "name": "02 · 7-Studio Switcher, Offline Gemini & OTA APK Updater",
                    "banner": ("02 · NATIVE 7-STUDIO HEALTH SWITCHER, OFFLINE GEMINI BRIDGE & IN-APP OTA APK UPDATER", "Covers MainActivity.kt native dialogs, live studio health probes, offline Gemini chat fallback, and Android PackageInstaller."),
                    "frames": [
                        {
                            "code": "02.1", "p": "s02_1", "kind": "screen", "x": 60, "y": 152,
                            "title": "02.1 · 7-Studio Switcher & Live Health Probes (⬡ Apps)", "route": "figcraftstudio://switcher",
                            "hdr": "FigCraft Live Studios", "back": True, "menu": "✦ Gemini",
                            "tabs": ["⬡ Apps", "✦ Gemini", "⬇ Update APK"], "active_tab": 0,
                            "files": ["app/src/main/java/com/hextech/figcraft/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "s02_1_s1", {"$ref": b}, "🟢", "Relofy (Convoy) · :8445 ✓", "Always-live multiplayer session & Gemini proxy", "Open →"),
                                *ui_card(pal, "s02_1_s2", {"$ref": b}, "🟢", "FigCraft Studio · :8456", "Self-hosted wireframe for FigCraft Studio v1.2.0", "Open →"),
                                *ui_card(pal, "s02_1_s3", {"$ref": b}, "🟢", "Hextech Shield TV · :8451", "Jetpack Compose TV & Tablet live wireframe", "Open →"),
                                *ui_btn(pal, "s02_1_gem", {"$ref": b}, "✦ Ask Gemini Directly (FigCraft Thread)", "◆ 02.M1", "overlay"),
                                *ui_btn(pal, "s02_1_apk", {"$ref": b}, "⬇ Update FigCraft Studio APK (v1.2.0)", "◆ 02.M2", "primary"),
                            ],
                        },
                        {
                            "code": "02.2", "p": "s02_2", "kind": "screen", "x": 520, "y": 152,
                            "title": "02.2 · Wireframe Studio Currently OFF Overlay", "route": "figcraftstudio://offline",
                            "hdr": "Studio Offline", "back": True, "menu": "⬡ Apps",
                            "files": ["app/src/main/res/layout/activity_main.xml", "app/src/main/java/com/hextech/figcraft/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_card(pal, "s02_2_info", {"$ref": b}, "⚪", "Wireframe Studio Currently OFF", "Flip ON in Master Orchestrator or ask Gemini below to start it", "0 MB RAM"),
                                *ui_btn(pal, "s02_2_retry", {"$ref": b}, "↻ Retry Studio Connection", "→ 01.1", "primary"),
                                *ui_btn(pal, "s02_2_sw", {"$ref": b}, "⇄ Switch Studio App", "→ 02.1", "secondary"),
                                *ui_btn(pal, "s02_2_gem", {"$ref": b}, "✦ Ask Gemini Directly (FigCraft Thread)", "◆ 02.M1", "overlay"),
                                *ui_btn(pal, "s02_2_apk", {"$ref": b}, "⬇ Download Latest FigCraft Studio APK", "◆ 02.M2", "secondary"),
                            ],
                        },
                        {
                            "code": "02.M1", "p": "m02_1", "kind": "modal", "x": 980, "y": 152,
                            "title": "02.M1 · Native Android ✦ Gemini Direct Chat Dialog", "route": "overlay://native-gemini-dialog",
                            "hdr": "✦ Gemini Live (Native Dialog)",
                            "files": ["app/src/main/java/com/hextech/figcraft/MainActivity.kt"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m02_1_hist", {"$ref": b}, "RECENT TURNS (APP:FIGCRAFT_ANDROID)", [
                                    ("[You]", "Turn on FigCraft Studio wireframe"),
                                    ("[✦ Gemini]", "Started figcraft-wireframe@figcraft_android (:8456)"),
                                ]),
                                *ui_input(pal, "m02_1_in", {"$ref": b}, "✦", "Message Gemini directly…", "Send"),
                                *ui_btn(pal, "m02_1_send", {"$ref": b}, "✦ Send to FigCraft Studio Thread", None, "primary"),
                            ],
                        },
                        {
                            "code": "02.M2", "p": "m02_2", "kind": "modal", "x": 1400, "y": 152,
                            "title": "02.M2 · In-App OTA APK Downloader & PackageInstaller", "route": "figcraftstudio://update",
                            "hdr": "⬇ Updating FigCraft Studio APK",
                            "files": ["app/src/main/java/com/hextech/figcraft/MainActivity.kt", "publish_apk.sh"],
                            "body": lambda b, pal: [
                                *ui_kv(pal, "m02_2_prog", {"$ref": b}, "OTA RELEASE STREAM (:8789 / :8790)", [
                                    ("Version", "v1.2.0 (code 3)"),
                                    ("Progress", "4.52 / 4.52 MB (100% · PK Verified)"),
                                    ("Mirror", "Downloads/FigCraftStudio.apk"),
                                ]),
                                *ui_btn(pal, "m02_2_inst", {"$ref": b}, "Launch Android PackageInstaller", None, "primary"),
                            ],
                        },
                    ],
                },
            ],
            "links": [
                ("nav", "s01_1_iso", "s01_2_root"),
                ("ovl", "s01_1_gem", "m01_1_root"),
                ("ovl", "s01_1_menu", "m01_1_root"),
                ("nav", "s01_1_tab_2", "s01_2_root"),
                ("ovl", "s01_1_tab_1", "m01_1_root"),
                ("ovl", "s01_1_tab_3", "m02_2_root"),
                ("nav", "s01_2_drill", "s01_3_root"),
                ("ovl", "s01_2_ask", "m01_1_root"),
                ("ovl", "s01_2_menu", "m01_1_root"),
                ("nav", "s01_2_nav_back", "s01_1_root"),
                ("nav", "s01_2_tab_0", "s01_1_root"),
                ("nav", "s01_2_tab_1", "s01_3_root"),
                ("ovl", "s01_2_tab_2", "m01_1_root"),
                ("nav", "s01_3_bk1", "s01_2_root"),
                ("nav", "s01_3_nav_back", "s01_2_root"),
                ("nav", "s01_3_tab_0", "s01_2_root"),
                ("nav", "s01_3_exit", "s01_1_root"),
                ("nav", "s01_3_tab_2", "s01_1_root"),
                ("ovl", "s01_3_gem", "m01_1_root"),
                ("ovl", "s01_3_menu", "m01_1_root"),
                ("ovl", "s01_3_tab_1", "m01_1_root"),
                ("cls", "m01_1_close", None),
                ("cls", "m01_1_send", None),
                ("nav", "s02_1_nav_back", "s01_1_root"),
                ("ovl", "s02_1_gem", "m02_1_root"),
                ("ovl", "s02_1_menu", "m01_1_root"),
                ("ovl", "s02_1_apk", "m02_2_root"),
                ("ovl", "s02_1_tab_1", "m02_1_root"),
                ("ovl", "s02_1_tab_2", "m02_2_root"),
                ("nav", "s02_2_retry", "s01_1_root"),
                ("nav", "s02_2_sw", "s02_1_root"),
                ("nav", "s02_2_menu", "s02_1_root"),
                ("nav", "s02_2_nav_back", "s01_1_root"),
                ("ovl", "s02_2_gem", "m02_1_root"),
                ("ovl", "s02_2_apk", "m02_2_root"),
                ("cls", "m02_1_close", None),
                ("cls", "m02_1_send", None),
                ("cls", "m02_2_close", None),
                ("cls", "m02_2_inst", None),
            ],
            "flows": [
                (1, "s01_1_root", "01 · Live Canvas, Multi-Level Isolation & ✦ Gemini Chat"),
                (2, "s02_1_root", "02 · 7-Studio Switcher, Offline Gemini & OTA APK"),
            ],
        },
    ]
    specs = [s for s in specs if not s["id"].startswith("_legacy_")]
    return [get_hextech_shield_tv_spec(), get_hextech_stream_spec(), *specs]


# ============================================================================
# O(1) Registry, lookup_layer.py, TRANSITIONS.md, AI_HANDOFF.md & AGENTS.md
# ============================================================================

def slugify(s: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9/_-]+", "-", s.strip().lower()).strip("-")
    return s[:48] or "node"


def index_children(prefix_code: str, node: dict, path_prefix: str = "", out: dict | None = None) -> dict:
    if out is None:
        out = {}
    for idx, ch in enumerate(node.get("children") or []):
        ntype = ch.get("type", "")
        nname = ch.get("name", f"node-{idx}")
        seg = slugify(nname)
        rel_path = f"{path_prefix}/{seg}" if path_prefix else seg
        ref_key = f"{prefix_code}:{rel_path}"
        if ref_key in out:
            ref_key = f"{ref_key}-{idx}"
        entry: dict = {"id": ch["id"], "type": ntype, "name": nname}
        if ch.get("characters"):
            entry["text"] = ch["characters"]
        if ch.get("interactions"):
            entry["interactions"] = len(ch["interactions"])
        out[ref_key] = entry
        if ch.get("children"):
            index_children(prefix_code, ch, rel_path, out)
    return out


def extract_code(frame_name: str, fallback_idx: int) -> str:
    m = re.match(r"^([0-9]{2}\.[0-9A-Za-z]+)\s*·", frame_name)
    if m:
        return m.group(1)
    if "/" in frame_name and not frame_name.startswith("00"):
        return f"comp:{slugify(frame_name)}"
    return f"board:{fallback_idx}"


def render_lookup_layer_py(cfg: dict, source_map: dict) -> str:
    slug = cfg["slug"]
    wf_dir = Path(cfg["directory"]) / "wireframes"
    mcp_url = f"http://127.0.0.1:{cfg['mcpPort']}/mcp"
    doc_name = cfg["documentName"]
    return f'''#!/usr/bin/env python3
"""
Read-only O(1) FigCraft Layer Reference Registry & Token-Saving Lookup Tool
for "{doc_name}".

Works in 0ms OFFLINE directly from `{wf_dir}/layer-registry.json` even when the
on-demand live wireframe switch (`{cfg["systemdUnit"]}`) is OFF to save RAM/CPU!
When the live wireframe is ON (`{mcp_url}`), `--refresh` and `--build` query
strictly read-only `get_node` calls — NEVER restarting the session, NEVER calling
`page.select` / `select`, and NEVER altering `collab.share` invite codes.

Usage:
  python3 {wf_dir}/lookup_layer.py "01.1"
  python3 {wf_dir}/lookup_layer.py --list
  python3 {wf_dir}/lookup_layer.py --refresh "01.1"
  python3 {wf_dir}/lookup_layer.py --build
"""
import argparse
import json
import re
import urllib.request
from pathlib import Path

MCP_URL = {json.dumps(mcp_url)}
FRAME_INDEX_PATH = Path({json.dumps(str(wf_dir / "frame-index.json"))})
REGISTRY_PATH = Path({json.dumps(str(wf_dir / "layer-registry.json"))})
DOC_SUBSTR = {json.dumps(doc_name)}

SOURCE_MAP: dict[str, dict] = {json.dumps(source_map, indent=2)}


def mcp_ro(tool_name: str, arguments: dict) -> dict:
    body = json.dumps({{
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {{"name": tool_name, "arguments": arguments}},
    }}).encode("utf-8")
    req = urllib.request.Request(MCP_URL, data=body, headers={{"Content-Type": "application/json"}})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8"))["result"]
        return json.loads(res["content"][0]["text"])
    except Exception as exc:
        raise SystemExit(
            f"Live FigCraft daemon is currently OFF at {{MCP_URL}} ({{exc}}).\\n"
            f"Turn ON the '{cfg['displayName']}' wireframe switch in /ai (or run `systemctl start {cfg['systemdUnit']}`) before running --refresh/--build."
        )


def find_live_doc_id() -> int:
    docs = mcp_ro("run_command", {{"command": "doc.list", "params": {{}}}})
    for d in docs:
        if DOC_SUBSTR in d.get("name", ""):
            return d["id"]
    return docs[-1]["id"]


def slugify(s: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9/_-]+", "-", s.strip().lower()).strip("-")
    return s[:48] or "node"


def index_children(prefix_code: str, node: dict, path_prefix: str = "", out: dict | None = None) -> dict:
    if out is None:
        out = {{}}
    for idx, ch in enumerate(node.get("children") or []):
        ntype = ch.get("type", "")
        nname = ch.get("name", f"node-{{idx}}")
        seg = slugify(nname)
        rel_path = f"{{path_prefix}}/{{seg}}" if path_prefix else seg
        ref_key = f"{{prefix_code}}:{{rel_path}}"
        if ref_key in out:
            ref_key = f"{{ref_key}}-{{idx}}"
        entry: dict = {{"id": ch["id"], "type": ntype, "name": nname}}
        if ch.get("characters"):
            entry["text"] = ch["characters"]
        if ch.get("interactions"):
            entry["interactions"] = len(ch["interactions"])
        out[ref_key] = entry
        if ch.get("children"):
            index_children(prefix_code, ch, rel_path, out)
    return out


def extract_code(frame_name: str, fallback_idx: int) -> str:
    m = re.match(r"^([0-9]{{2}}\\.[0-9A-Za-z]+)\\s*·", frame_name)
    if m:
        return m.group(1)
    if "/" in frame_name and not frame_name.startswith("00"):
        return f"comp:{{slugify(frame_name)}}"
    return f"board:{{fallback_idx}}"


def build_registry() -> dict:
    doc_id = find_live_doc_id()
    frame_index = json.loads(FRAME_INDEX_PATH.read_text("utf-8"))
    frames_out: dict[str, dict] = {{}}
    route_lookup: dict[str, str] = {{}}
    title_lookup: dict[str, str] = {{}}
    for idx, (_, finfo) in enumerate(frame_index.items()):
        fid = finfo["id"]
        fname = finfo["name"]
        code = extract_code(fname, idx)
        tree = mcp_ro("get_node", {{"document": doc_id, "id": fid, "depth": 5}})
        meta = SOURCE_MAP.get(code, {{}})
        layers = index_children(code, tree)
        frames_out[code] = {{
            "code": code,
            "frameId": fid,
            "frameName": fname,
            "documentId": doc_id,
            "pageId": finfo["pageId"],
            "pageName": finfo["pageName"],
            "route": meta.get("route"),
            "sourceFiles": meta.get("files", []),
            "bounds": tree.get("absoluteBounds"),
            "layerCount": len(layers),
            "layers": layers,
        }}
        title_lookup[fname.lower()] = code
        if meta.get("route"):
            route_lookup[meta["route"].lower()] = code
    registry = {{
        "documentId": doc_id,
        "documentName": DOC_SUBSTR,
        "slug": {json.dumps(slug)},
        "mcpEndpoint": MCP_URL,
        "totalFramesIndexed": len(frames_out),
        "totalLayersIndexed": sum(f["layerCount"] for f in frames_out.values()),
        "byRoute": route_lookup,
        "byTitle": title_lookup,
        "frames": frames_out,
    }}
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2), "utf-8")
    return registry


def lookup(reg: dict, query: str) -> dict | None:
    q = query.strip()
    ql = q.lower()
    frames = reg["frames"]
    if q in frames:
        return frames[q]
    for k in frames:
        if k.lower() == ql:
            return frames[k]
    if ql in reg.get("byTitle", {{}}):
        return frames[reg["byTitle"][ql]]
    if ql in reg.get("byRoute", {{}}):
        return frames[reg["byRoute"][ql]]
    m = re.match(r"^([0-9]{{2}}\\.[0-9A-Za-z]+)", q)
    if m and m.group(1) in frames:
        return frames[m.group(1)]
    for f in frames.values():
        if ql in f["frameName"].lower() or (f.get("route") and ql == f["route"].lower()):
            return f
    for f in frames.values():
        if f.get("route") and ql in f["route"].lower():
            return f
    return None


def refresh_single(query: str) -> dict:
    reg = json.loads(REGISTRY_PATH.read_text("utf-8"))
    match = lookup(reg, query)
    if not match:
        raise SystemExit(f"No frame matched: {{query}}")
    doc_id = find_live_doc_id()
    code = match["code"]
    tree = mcp_ro("get_node", {{"document": doc_id, "id": match["frameId"], "depth": 5}})
    layers = index_children(code, tree)
    reg["documentId"] = doc_id
    reg["frames"][code]["documentId"] = doc_id
    reg["frames"][code]["layers"] = layers
    reg["frames"][code]["layerCount"] = len(layers)
    reg["frames"][code]["bounds"] = tree.get("absoluteBounds")
    reg["totalLayersIndexed"] = sum(f["layerCount"] for f in reg["frames"].values())
    REGISTRY_PATH.write_text(json.dumps(reg, indent=2), "utf-8")
    return reg["frames"][code]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?", help="Screen code, frame name, or route to look up")
    ap.add_argument("--list", action="store_true", help="List all indexed frames & routes")
    ap.add_argument("--build", action="store_true", help="Rebuild layer-registry.json read-only from live daemon")
    ap.add_argument("--refresh", metavar="QUERY", help="Refresh a single frame's layer index read-only")
    args = ap.parse_args()

    if args.build:
        reg = build_registry()
        print(json.dumps({{
            "ok": True,
            "registry": str(REGISTRY_PATH),
            "documentId": reg["documentId"],
            "totalFramesIndexed": reg["totalFramesIndexed"],
            "totalLayersIndexed": reg["totalLayersIndexed"],
        }}, indent=2))
        return

    reg = json.loads(REGISTRY_PATH.read_text("utf-8"))
    if args.list:
        summary = [
            {{"code": k, "frameName": v["frameName"], "route": v.get("route"), "layerCount": v["layerCount"], "sourceFiles": v.get("sourceFiles", [])}}
            for k, v in reg["frames"].items()
        ]
        print(json.dumps(summary, indent=2))
        return

    if args.refresh:
        print(json.dumps(refresh_single(args.refresh), indent=2))
        return

    if args.query:
        res = lookup(reg, args.query)
        if not res:
            raise SystemExit(f"Not found: {{args.query}}")
        print(json.dumps(res, indent=2))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
'''


def render_transitions_md(cfg: dict, spec: dict, links_count: int) -> str:
    lines = [
        f"# {cfg['displayName']} (`{cfg['id']}`) — Complete Application Wireframe & Transitions Reference",
        "",
        f"This document maps every screen, modal/overlay, interactive button, tab rail, and source file in **`{cfg['documentName']}`** (`wireframes/{cfg['slug']}-complete-wireframe.figcraft` · **{links_count} live prototype links**).",
        "",
        "---",
        "",
        "## 1. Code-Connected Reusable Components (`Page 00`)",
        "",
    ]
    for c in spec["components"]:
        lines.append(f"- **`{c['component']}`** (`{c['importPath']}`) — {c['summary']}")
    lines.extend(["", "---", "", "## 2. Screen-by-Screen & Modal Transitions", ""])
    for p in spec["pages"]:
        lines.append(f"### {p['name']}")
        for f in p["frames"]:
            files_str = ", ".join(f"`{x}`" for x in f.get("files", []))
            lines.append(f"- **`{f['title']}`** · Route/URI `{f['route']}` · Source: {files_str}")
        lines.append("")
    return "\n".join(lines) + "\n"


def render_handoff_block(cfg: dict, total_pages: int, total_frames: int, total_layers: int, links_count: int) -> str:
    pdir = cfg["directory"]
    slug = cfg["slug"]
    unit = cfg["systemdUnit"]
    mcp_url = f"http://127.0.0.1:{cfg['mcpPort']}/mcp"
    https_url = f"https://aminra.xyz:{cfg['httpsPort']}/"
    http_url = f"http://152.53.242.150:{cfg['httpPort']}/"
    collab_addr = f"152.53.242.150:{cfg['collabPort']}"
    return f"""## FigCraft Live Wireframe + MCP + O(1) Layer Registry

We have a live, stateful FigCraft wireframe + MCP + O(1) Layer Registry integrated with `{pdir}`. Read `{pdir}/wireframes/AI_HANDOFF.md` and `{pdir}/.agents/skills/figcraft/SKILL.md` before making UI or wireframe changes.

Key facts & rules:
1. **On-Demand Live FigCraft Engine (`{unit}`)**:
   - Streamable HTTP MCP daemon: `{mcp_url}` (Health check: `curl -sf http://127.0.0.1:{cfg['mcpPort']}/health`)
   - Active document: `"{cfg['documentName']}"` (`documentId: 1`, {total_pages} pages, {total_frames} frames/components, {links_count} prototype links)
   - Live multiplayer session (`collab.share`): `{collab_addr}` · Browser Live Studio: `{https_url}` (HTTP fallback: `{http_url}`).
   - **Memory/CPU Switch Note**: Each app's live wireframe has an **ON/OFF switch** in the `/ai` Applications dropdown & header so idle wireframes consume **0 MB RAM / 0% CPU**.
     - `lookup_layer.py` works **offline in 0ms** even when the switch is OFF!
     - If you need to mutate `.figcraft` layers via HTTP MCP and `curl -sf http://127.0.0.1:{cfg['mcpPort']}/health` shows the daemon is OFF, start it with `sudo systemctl start {unit}` (or ask the user to flip the switch ON).
     - **CRITICAL**: Whenever `{unit}` is already **LIVE/ON**, **NEVER** restart `{unit}` or run `collab.stop` / `collab.share` unless explicitly asked — doing so disconnects live viewers and rotates join codes. Avoid calling `page.select` or `select` unless asked so you don't move the human viewer's viewport. Also **NEVER** restart `figcraft-mcp.service` (`:8788`, Relofy).

2. **Token-Saving O(1) Lookup Workflow (ALWAYS use this instead of `inspect_document`)**:
   - Every screen, modal, route/URI, source file, and all {total_layers} child layer `nodeId`s are indexed in `{pdir}/wireframes/layer-registry.json`.
   - To resolve any screen by code (`"01.1"`), full frame name, or route/URI (`--list` to list all), run:
     `python3 {pdir}/wireframes/lookup_layer.py "<code|name|route>"`
   - This returns `documentId`, `pageId`, `frameId`, `sourceFiles` (the exact source files to edit in `{pdir}`), and unique child layer keys (`<code>:<path>` -> numeric `id`) in ~350 tokens.

3. **Editing Wireframes & Keeping Code in Sync**:
   - Mutate existing layers in-place via HTTP MCP (`{mcp_url}`) using `set_properties` or `run_command("node.set", {{"ids": [id], "props": {{...}}}})` on `document: 1` (or the `documentId` returned by `lookup_layer.py`), or insert child nodes into auto-layout containers via `batch` (`node.create` with `"parent": container_id`).
   - Wire navigation/modals with `proto.interaction.add` (see `{pdir}/wireframes/TRANSITIONS.md` for all transitions).
   - After adding/removing/renaming layers on a frame, refresh just that frame's index read-only with:
     `python3 {pdir}/wireframes/lookup_layer.py --refresh "<code>"`
   - Save the updated `.figcraft` file via MCP `save_file` to `{pdir}/wireframes/{slug}-complete-wireframe.figcraft` and `/root/output/figcraft/{slug}-complete-wireframe.figcraft`, and update the corresponding source files listed in `sourceFiles`.
"""


def render_skill_md(cfg: dict) -> str:
    pdir = cfg["directory"]
    slug = cfg["slug"]
    mcp_url = f"http://127.0.0.1:{cfg['mcpPort']}/mcp"
    https_url = f"https://aminra.xyz:{cfg['httpsPort']}/"
    return f"""---
name: figcraft
description: >-
  Use this skill whenever the user asks to design UI screens, extract or update application wireframes,
  inspect or generate .figcraft files, export design assets/PDFs/PNGs, link code components via Code Connect,
  or interact with this application's FigCraft MCP server ({mcp_url}).
---

# FigCraft Design & Wireframe Workflow — {cfg['displayName']}

FigCraft (`v0.18.1`) is integrated with `{pdir}`:
1. **On-Demand Stateful HTTP MCP Daemon (`{cfg['systemdUnit']}`)**: `{mcp_url}` (toggled ON/OFF via the switch in `/ai` or `systemctl start|stop {cfg['systemdUnit']}`).
2. **Interactive Browser Live Studio**: `{https_url}` (multiplayer `152.53.242.150:{cfg['collabPort']}`).
3. **Public Wireframe Downloads**: `https://aminra.xyz:8789/download/{slug}-complete-wireframe.figcraft` and `https://aminra.xyz:8789/download/{slug}-complete-wireframes.pdf`.

## Token-Saving Workflow
1. **O(1) Layer & Source File Lookup (~350 tokens — works offline or online)**:
   ```bash
   python3 {pdir}/wireframes/lookup_layer.py "01.1"
   python3 {pdir}/wireframes/lookup_layer.py --list
   ```
2. **In-Place Live Editing (Zero Viewer Disruption)**:
   - Ensure `{mcp_url}` is live (`curl -sf http://127.0.0.1:{cfg['mcpPort']}/health`; if OFF, start `{cfg['systemdUnit']}`).
   - Never restart `{cfg['systemdUnit']}` while already live, never call `collab.stop` / `collab.share`, and avoid `page.select` / `select` unless asked.
   - Use `set_properties`, `node.set`, or `batch` with Auto Layout (`layout: "vertical" | "horizontal"`, `sizingH: "fill"`, `sizingV: "hug"`).
3. **Refresh Index, Save Archive & Sync Code**:
   - Run `python3 {pdir}/wireframes/lookup_layer.py --refresh "<code>"`.
   - Call `save_file` to `{pdir}/wireframes/{slug}-complete-wireframe.figcraft` and `/root/output/figcraft/{slug}-complete-wireframe.figcraft`.
   - Keep the implementation files in `sourceFiles` synchronized 1:1 with wireframe changes.
"""


def write_agent_configs(cfg: dict, handoff_md: str, skill_md: str) -> None:
    pdir = Path(cfg["directory"])
    wf_dir = pdir / "wireframes"
    wf_dir.mkdir(parents=True, exist_ok=True)

    # 1. wireframes/AI_HANDOFF.md
    (wf_dir / "AI_HANDOFF.md").write_text(f"# {cfg['displayName']} — AI Architecture & Wireframe Handoff Guide\n\n{handoff_md}", "utf-8")

    # 2. .agents/skills/figcraft/SKILL.md & .agents/mcp_config.json
    skill_dir = pdir / ".agents" / "skills" / "figcraft"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(skill_md, "utf-8")

    mcp_url = f"http://127.0.0.1:{cfg['mcpPort']}/mcp"
    (pdir / ".agents" / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "figcraft": {"command": FIGCRAFT_CLI, "args": ["mcp"], "disabled": False},
            "figcraft-app-daemon": {"url": mcp_url},
        }
    }, indent=2) + "\n", "utf-8")

    # 3. .mcp.json (merge safely if exists)
    dot_mcp = pdir / ".mcp.json"
    mcp_obj: dict = {"mcpServers": {}}
    if dot_mcp.exists():
        try:
            mcp_obj = json.loads(dot_mcp.read_text("utf-8"))
        except Exception:
            mcp_obj = {"mcpServers": {}}
    mcp_obj.setdefault("mcpServers", {})
    mcp_obj["mcpServers"]["figcraft"] = {"command": FIGCRAFT_CLI, "args": ["mcp"]}
    mcp_obj["mcpServers"]["figcraft-daemon"] = {"url": mcp_url}
    dot_mcp.write_text(json.dumps(mcp_obj, indent=2) + "\n", "utf-8")

    # 4. AGENTS.md (preserve any existing header notes and replace/append FigCraft section cleanly)
    agents_md = pdir / "AGENTS.md"
    marker = "## FigCraft Live Wireframe + MCP + O(1) Layer Registry"
    if agents_md.exists():
        existing = agents_md.read_text("utf-8")
        if marker in existing:
            prefix = existing.split(marker)[0].rstrip()
            updated = (prefix + "\n\n" + handoff_md) if prefix else f"# {cfg['displayName']} — Agent Notes\n\n{handoff_md}"
        else:
            updated = existing.rstrip() + "\n\n" + handoff_md
    else:
        updated = f"# {cfg['displayName']} — Agent Notes\n\n{handoff_md}"
    agents_md.write_text(updated, "utf-8")


def build_single_app(manifest_apps: dict, spec: dict) -> dict:
    app_id = spec["id"]
    cfg = manifest_apps[app_id]
    slug = cfg["slug"]
    doc_name = cfg["documentName"]
    pal = spec["pal"]
    pdir = Path(cfg["directory"])
    wf_dir = pdir / "wireframes"
    wf_dir.mkdir(parents=True, exist_ok=True)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)

    # Fresh isolated FigCraft engine per app so documentId is deterministically 2 (or reconciled to 1 on open)
    builder = IsolatedFigCraftBuilder()
    try:
        # Rename initial blank document #1 directly so documentId == 1!
        docs = builder.call_tool("run_command", {"command": "doc.list", "params": {}})
        doc_id = docs[0]["id"]
        builder.run_cmd(doc_id, "file.rename", {"name": doc_name})

        # Page 00
        pages0 = builder.run_cmd(doc_id, "page.list", {})
        p0_id = pages0[0]["id"]
        builder.run_cmd(doc_id, "page.select", {"id": p0_id})
        builder.run_cmd(doc_id, "page.rename", {"id": p0_id, "name": "00 · Architecture, Nav Map & UI Kit"})
        builder.run_cmd(doc_id, "page.setBackground", {"id": p0_id, "color": pal["page"]})

        build_page_00_ui_kit(
            builder, doc_id, pal,
            cfg["displayName"], spec["subtitle"], spec["arch_rows"],
            spec["components"], cfg.get("codeLanguage", "kotlin"),
        )

        # Build screen & modal pages
        refs: dict[str, int] = {}
        source_map: dict[str, dict] = {}
        for page_spec in spec["pages"]:
            p_added = builder.run_cmd(doc_id, "page.add", {"name": page_spec["name"]})
            pid = p_added["id"]
            builder.run_cmd(doc_id, "page.select", {"id": pid})
            builder.run_cmd(doc_id, "page.setBackground", {"id": pid, "color": pal["page"]})

            b_title, b_sub = page_spec["banner"]
            banner_w = spec.get("banner_width", 1860)
            builder.run_batch(doc_id, f"Banner · {page_spec['name'][:24]}", ui_banner(pal, b_title, b_sub, width=banner_w))

            for f in page_spec["frames"]:
                source_map[f["code"]] = {"route": f["route"], "files": f.get("files", [])}
                if f["kind"] == "custom_tv":
                    f_cmds = f["raw_cmds"]()
                elif f["kind"] == "screen":
                    f_cmds = build_screen_frame(
                        pal=pal,
                        prefix=f["p"],
                        frame_name=f["title"],
                        route_badge=f["route"],
                        x=f["x"],
                        y=f["y"],
                        brand=spec["brand"],
                        header_title=f["hdr"],
                        body_fn=lambda body_ref, _f=f: _f["body"](body_ref, pal),
                        tabs=f.get("tabs"),
                        active_tab=f.get("active_tab", 0),
                        back_btn=f.get("back", False),
                        menu_btn_label=f.get("menu"),
                    )
                else:
                    f_cmds = build_modal_frame(
                        pal=pal,
                        prefix=f["p"],
                        frame_name=f["title"],
                        overlay_badge=f["route"],
                        x=f["x"],
                        y=f["y"],
                        title=f["hdr"],
                        body_fn=lambda body_ref, _f=f: _f["body"](body_ref, pal),
                    )
                rmap = builder.run_batch(doc_id, f["title"], f_cmds)
                refs.update(rmap)

        # Wire all prototype transitions
        proto_cmds = []
        wired_pairs = set()
        for kind, src_key, dst_key in spec["links"]:
            candidate_srcs = []
            if src_key in refs:
                candidate_srcs.append(src_key)
            for c_sub in ("_btn_", "_tab_"):
                if c_sub in src_key:
                    c_alt = src_key.replace(c_sub, f"_c{c_sub}", 1)
                    if c_alt in refs:
                        candidate_srcs.append(c_alt)
            if src_key.endswith("_back"):
                hdr_bk = src_key[:-5] + "_nav_back"
                if hdr_bk in refs:
                    candidate_srcs.append(hdr_bk)
            for sk in candidate_srcs:
                if (kind, sk, dst_key) in wired_pairs:
                    continue
                wired_pairs.add((kind, sk, dst_key))
                if kind == "nav" and dst_key in refs:
                    proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "dest": refs[dst_key]}})
                elif kind == "ovl" and dst_key in refs:
                    proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "action": {"type": "openOverlay", "dest": refs[dst_key]}}})
                elif kind == "cls":
                    proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "action": {"type": "closeOverlay"}}})
                elif kind == "back":
                    proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "action": {"type": "back"}}})

        if proto_cmds:
            builder.run_batch(doc_id, "Wire Prototype Links", proto_cmds)

        all_pages = builder.run_cmd(doc_id, "page.list", {})
        for p_idx, root_alias, flow_name in spec["flows"]:
            if p_idx < len(all_pages) and root_alias in refs:
                builder.run_cmd(doc_id, "page.select", {"id": all_pages[p_idx]["id"]})
                builder.run_cmd(doc_id, "proto.flow.add", {"start": refs[root_alias], "name": flow_name})

        # Build frame-index.json & layer-registry.json across all pages
        frame_index: dict[str, dict] = {}
        frames_out: dict[str, dict] = {}
        route_lookup: dict[str, str] = {}
        title_lookup: dict[str, str] = {}
        f_counter = 0
        for p in all_pages:
            builder.run_cmd(doc_id, "page.select", {"id": p["id"]})
            tree = builder.call_tool("inspect_document", {"document": doc_id, "depth": 1, "outline": True})
            p_obj = next((x for x in tree.get("pages", []) if x.get("id") == p["id"]), {})
            for ch in p_obj.get("children", []):
                fid = ch["id"]
                fname = ch.get("name", "")
                frame_index[str(fid)] = {
                    "id": fid,
                    "name": fname,
                    "pageId": p["id"],
                    "pageName": p["name"],
                }
                code = extract_code(fname, f_counter)
                f_counter += 1
                node_tree = builder.call_tool("get_node", {"document": doc_id, "id": fid, "depth": 5})
                meta = source_map.get(code, {})
                layers = index_children(code, node_tree)
                frames_out[code] = {
                    "code": code,
                    "frameId": fid,
                    "frameName": fname,
                    "documentId": doc_id,
                    "pageId": p["id"],
                    "pageName": p["name"],
                    "route": meta.get("route"),
                    "sourceFiles": meta.get("files", []),
                    "bounds": node_tree.get("absoluteBounds"),
                    "layerCount": len(layers),
                    "layers": layers,
                }
                title_lookup[fname.lower()] = code
                if meta.get("route"):
                    route_lookup[meta["route"].lower()] = code

        # Select Page 01 as default landing page before saving .figcraft
        if len(all_pages) > 1:
            builder.run_cmd(doc_id, "page.select", {"id": all_pages[1]["id"]})
            builder.run_cmd(doc_id, "view.zoomFit", {})

        proj_complete = wf_dir / f"{slug}-complete-wireframe.figcraft"
        proj_default = wf_dir / f"{slug}-wireframe.figcraft"
        pub_complete = PUBLIC_DIR / f"{slug}-complete-wireframe.figcraft"
        pub_pdf = PUBLIC_DIR / f"{slug}-complete-wireframes.pdf"
        connect_json = wf_dir / "figcraft.connect.json"

        for out_p in (proj_complete, proj_default, pub_complete):
            builder.call_tool("save_file", {"document": doc_id, "path": str(out_p)})
        builder.run_cmd(doc_id, "codeConnect.export", {"path": str(connect_json)})
        builder.run_cmd(doc_id, "file.exportFramesPdf", {"path": str(pub_pdf)})

        (wf_dir / "frame-index.json").write_text(json.dumps(frame_index, indent=2), "utf-8")
        total_layers = sum(f["layerCount"] for f in frames_out.values())
        registry = {
            "documentId": doc_id,
            "documentName": doc_name,
            "slug": slug,
            "mcpEndpoint": f"http://127.0.0.1:{cfg['mcpPort']}/mcp",
            "httpsStudio": f"https://aminra.xyz:{cfg['httpsPort']}/",
            "collabAddress": f"152.53.242.150:{cfg['collabPort']}",
            "totalPages": len(all_pages),
            "totalFramesIndexed": len(frames_out),
            "totalLayersIndexed": total_layers,
            "prototypeLinks": len(proto_cmds),
            "byRoute": route_lookup,
            "byTitle": title_lookup,
            "frames": frames_out,
        }
        (wf_dir / "layer-registry.json").write_text(json.dumps(registry, indent=2), "utf-8")

        # Write lookup_layer.py, TRANSITIONS.md, AI_HANDOFF.md, SKILL.md, .mcp.json, AGENTS.md
        lookup_py = wf_dir / "lookup_layer.py"
        lookup_py.write_text(render_lookup_layer_py(cfg, source_map), "utf-8")
        lookup_py.chmod(lookup_py.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        (wf_dir / "TRANSITIONS.md").write_text(render_transitions_md(cfg, spec, len(proto_cmds)), "utf-8")
        handoff_md = render_handoff_block(cfg, len(all_pages), len(frames_out), total_layers, len(proto_cmds))
        skill_md = render_skill_md(cfg)
        write_agent_configs(cfg, handoff_md, skill_md)

    finally:
        builder.close()

    # Render Page 01 @2x PNG preview via CLI for visual inspection & download gallery
    preview_png = PUBLIC_DIR / f"{slug}-page-01.png"
    subprocess.run(
        [FIGCRAFT_CLI, "render", "--scale", "2", "--page", spec["pages"][0]["name"], "--out", str(preview_png), str(pub_complete)],
        check=True,
    )

    return {
        "id": app_id,
        "displayName": cfg["displayName"],
        "pages": len(all_pages),
        "frames": len(frames_out),
        "layers": total_layers,
        "links": len(proto_cmds),
        "figcraft": str(proj_complete),
        "pdf": str(pub_pdf),
        "previewPng": str(preview_png),
    }


def ensure_expo_ui_agents_md() -> None:
    expo_agents = Path("/root/projects/expo-ui/AGENTS.md")
    if expo_agents.exists():
        return
    expo_agents.write_text("""# Relofy (`expo-ui`) — Agent Notes

We have a live, stateful FigCraft wireframe + MCP + O(1) Layer Registry integrated with `/root/projects/expo-ui`. Read `/root/projects/expo-ui/wireframes/AI_HANDOFF.md` and `/root/projects/expo-ui/.agents/skills/figcraft/SKILL.md` before making UI or wireframe changes.

## Key Facts & Rules
1. **Live FigCraft Engine**:
   - Streamable HTTP MCP daemon (`figcraft-mcp.service`): `http://127.0.0.1:8788/mcp`
   - Active document: `"Relofy — Complete Application Wireframes"` (`documentId: 4`, 7 pages, 61 screens/modals, 311 prototype links)
   - Live multiplayer session is active on `152.53.242.150:47900` (and mirrored at `https://aminra.xyz:8445/`).
   - **CRITICAL**: NEVER restart `figcraft-mcp.service` or run `collab.stop` / `collab.share` unless explicitly asked — doing so disconnects live viewers and rotates join codes. Avoid calling `page.select` or `select` unless asked so you don't move the human viewer's viewport.

2. **Token-Saving O(1) Lookup Workflow (ALWAYS use this instead of `inspect_document`)**:
   - Every screen (`01.1`..`06.8`), modal (`03.M1`..`05.M1`), route (`/user/login`), React Native `.tsx` source file, and all 2,199 child layer `nodeId`s are indexed in `/root/projects/expo-ui/wireframes/layer-registry.json`.
   - To resolve any screen by code (`"01.2"`), full frame name (`"01.2 · Customer Sign In (/user/login)"`), or route (`"/user/login"`), run:
     `python3 /root/projects/expo-ui/wireframes/lookup_layer.py "<code|name|route>"`
   - This returns `documentId`, `pageId`, `frameId`, `sourceFiles` (the exact `.tsx` files to edit in `expo-ui`), and unique child layer keys (`<code>:<path>` -> numeric `id`) in ~400 tokens.

3. **Editing Wireframes & Keeping Code in Sync**:
   - Mutate existing layers in-place via HTTP MCP (`http://127.0.0.1:8788/mcp`) using `set_properties` or `run_command("node.set", {"ids": [id], "props": {...}})` on `document: 4`, or insert child nodes into auto-layout containers via `batch` (`node.create` with `"parent": container_id`).
   - Wire navigation/modals with `proto.interaction.add` (see `/root/projects/expo-ui/wireframes/TRANSITIONS.md` for all transitions).
   - After adding/removing/renaming layers on a frame, refresh just that frame's index read-only with:
     `python3 /root/projects/expo-ui/wireframes/lookup_layer.py --refresh "<code>"`
   - Save the updated `.figcraft` file via MCP `save_file` (`document: 4`) to `/root/projects/expo-ui/wireframes/relofy-complete-wireframe.figcraft` and `/root/output/figcraft/relofy-complete-wireframe.figcraft`, and update the corresponding React Native files listed in `sourceFiles`.
""", "utf-8")


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    apps = manifest["apps"]
    specs = get_five_app_specs()
    target_filter = set(sys.argv[1:]) if len(sys.argv) > 1 else None

    results = []
    for spec in specs:
        if target_filter and spec["id"] not in target_filter:
            continue
        sys.stderr.write(f"=== Building {spec['id']} ===\n")
        summary = build_single_app(apps, spec)
        results.append(summary)
        sys.stderr.write(f"✓ {summary['displayName']}: {summary['pages']} pages, {summary['frames']} frames, {summary['layers']} layers, {summary['links']} links\n")

    ensure_expo_ui_agents_md()
    print(json.dumps({"ok": True, "built": results}, indent=2))


if __name__ == "__main__":
    main()
