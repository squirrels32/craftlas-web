#!/usr/bin/env python3
"""
Wire EVERY unlinked interactive button, tab, category row, channel row, card,
pill, chip, and modal control across all 7 FigCraft application wireframes.

- For LIVE studios (HTTP MCP online): mutates in-place via a single atomic `batch`
  without restarting any service or rotating multiplayer join codes, saves both
  project + public `.figcraft` archives, and refreshes `layer-registry.json`.
- For OFFLINE studios (switched OFF to save RAM/CPU): opens `.figcraft` in a
  short-lived local `figcraft-cli mcp` subprocess, wires all controls, saves both
  `.figcraft` copies, updates `layer-registry.json`, and exits immediately (0 MB idle RAM).
"""
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

MANIFEST_PATH = Path("/opt/figcraft-mcp/apps_manifest.json")
PUBLIC_DIR = Path("/root/output/figcraft")
FIGCRAFT_CLI = "/usr/local/bin/figcraft-cli"


class EphemeralMcpClient:
    def __init__(self):
        self.proc = subprocess.Popen(
            [FIGCRAFT_CLI, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._id = 0
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "wire-all-controls", "version": "1.0"},
        })
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()

    def _rpc(self, method: str, params: dict):
        self._id += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("figcraft-cli mcp closed unexpectedly")
            msg = json.loads(line)
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"]))
                return msg.get("result")

    def call_json(self, name: str, arguments: dict):
        res = self._rpc("tools/call", {"name": name, "arguments": arguments})
        for item in (res.get("content") or []):
            if item.get("type") == "text":
                try:
                    return json.loads(item["text"])
                except Exception:
                    return item["text"]
        return {}

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class HttpMcpClient:
    def __init__(self, port: int):
        self.url = f"http://127.0.0.1:{port}/mcp"
        self._id = 100

    def call_json(self, name: str, arguments: dict):
        self._id += 1
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": self._id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }).encode("utf-8")
        req = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(str(payload["error"]))
        res = payload.get("result") or {}
        for item in (res.get("content") or []):
            if item.get("type") == "text":
                try:
                    return json.loads(item["text"])
                except Exception:
                    return item["text"]
        return {}


def is_port_live(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


def extract_code(nm: str) -> str:
    m = re.match(r"^([0-9]+\.[A-Za-z0-9]+)\b", (nm or "").strip())
    return m.group(1) if m else ""


def is_interactive_candidate(name: str, ntype: str, rw: float, rh: float, frame_w: float, frame_h: float) -> bool:
    if ntype == "TEXT" or not name:
        return False
    if rw < 14 or rh < 14:
        return False
    # Never treat full-bleed layout wrappers, headers, sidebars, or scroll containers as leaf buttons
    if rw >= frame_w * 0.96 and rh >= frame_h * 0.45:
        return False
    low = name.lower()
    skip_substrings = (
        "header left cluster", "header right actions", "segmentedmodeicons",
        "compact-header-left", "compact icon-only actions", "mobile category strip",
        "mobile library section pills", "categorysidebar list", "categorysidebar header",
        "row label", "section label", "channel info", "channellogobadge", "title & epg",
        "title row", "title stack", "dpad legend", "mini badge", "mini subtitle",
        "mini theater controls", "dockedminitheaterbar", "live dot", "tv-split-",
        "tv-left-sidebar", "tv-right-pane", "channel lazycolumn", "alucard channel list",
        "category sub-header bar", "category title & badges", "alucard sub-header left",
        "arena sticky sub-header", "arena title cluster", "arena actions",
        "arena matchup slates column", "section · live now", "section · upcoming",
        "slate status column", "slateteamscorerows", "expanded matchup + feed rows",
        "inline broadcast feeds drawer", "feeds drawer header", "library sections",
        "poster grid", "library grid header", "gridcells row", "portrait poster artwork",
        "tile footer", "cinema noir top bar", "top navigation breadcrumb",
        "hero poster & metadata", "metadata & synopsis column", "detailmetachip row",
        "bottom selector & playback deck", "track & fit selector deck",
        "playback action buttons", "sticky navigation bar", "tl brand + search",
        "tl console tabs", "vip telemetry strip", "category & quick filter ribbon",
        "primary category groups ribbon", "quick filter toggles", "torrent table section",
        "summary & pagination bar", "oled rounded table", "table header (thead)",
        "queue body", "queue section header", "queue header actions", "job telemetry column",
        "top player overlay bar", "top right controls", "surfaceview stage",
        "bottom live channel osd", "channel badge & epg", "title & live metadata",
        "live status row", "controls row", "top vod overlay bar", "bottom vod osd",
        "vod title & timestamp", "title & category", "vod metadata line",
        "vod tvactionbutton row", "modal header", "modal-content", "modal-body",
        "modal buttons", "updater buttons row", "nowplayingheaderpill",
        "scroll-content", "bottom-tab-rail", "chips-row", "filter-chips", "header-bar",
        "group playing", "group 1", "divider", "seek progress fill",
    )
    if any(s in low for s in skip_substrings):
        return False

    interactive_prefixes = (
        "btn", "pill", "tab", "chip", "card", "action", "option", "toggle",
        "back button", "brandproviderswitchbutton", "headermodeicontab",
        "nowplayingheaderpill ·", "tvactionbutton", "categorysidebarrow",
        "channellistrow", "sportsarenamatchupslate", "medialibrarytilecard",
        "libsection", "detailoptioncyclecard", "detailprimaryplaybutton",
        "detailactionbutton", "tlreleaserow", "tlqueuejob", "job actions",
        "interactivevodseekbar", "mini now playing info",
        "tv-desktop-only · btn", "tv-desktop-only · tab", "tv-desktop-only · tvactionbutton",
        "tv-desktop-only · detailoptioncyclecard", "tv-desktop-only · detailactionbutton",
        "tv-desktop-only · fav", "tv-desktop-only · fit", "tv-desktop-only · rotate",
        "tv-desktop-only · audio", "tv-desktop-only · subtitles", "tv-desktop-only · restart",
        "tv-desktop-only · transcode", "tv-desktop-only · net test",
        "tv-desktop-only · grp", "tv-desktop-only · subcategories",
        "tv-desktop-only · connected search", "tv-desktop-only · crimson-noir",
        "tv-desktop-only · seedbox ready", "tv-desktop-only · badge live feed",
        "tv-col-", "tv-cards-row · tlqueuejob", "portal ·", "version comparison card",
    )
    return low.startswith(interactive_prefixes)


def resolve_shield_tv_target(screen_code: str, name: str, code_to_id: dict[str, int]) -> tuple[str, str]:
    """Return (kind: 'nav'|'ovl'|'cls'|'back', target_code) for Hextech Shield TV Dev."""
    low = name.lower()
    is_modal = ".M" in screen_code

    if is_modal:
        if "close" in low or "cancel" in low:
            return ("cls", "")
        if screen_code == "03.M1" and "channellistrow" in low:
            return ("nav", "03.1")
        if screen_code == "03.M3" and "net test" in low:
            return ("ovl", "03.M2")
        return ("nav", screen_code)

    # Provider / Brand switcher
    if "brandproviderswitchbutton" in low or "hextech ⇄" in low or "alucard ⇄" in low:
        return ("nav", "01.1" if screen_code == "01.2" else "01.2")

    # Top mode switcher (Live TV vs Media Library)
    if "headermodeicontab · live tv" in low or low == "pill · 📺":
        return ("nav", "01.2" if screen_code == "01.2" else "01.1")
    if "headermodeicontab · media library" in low or low == "pill · 📖":
        return ("nav", "02.1")

    # NowPlaying header pill
    if "nowplayingheaderpill · resume" in low:
        return ("nav", "03.2" if screen_code.startswith("02") else "03.1")
    if "nowplayingheaderpill · stop" in low or "btn · stop playback" in low:
        return ("nav", screen_code)

    # Header right actions (Search / Refresh / Update)
    if "update" in low or low == "pill · ⬇":
        return ("ovl", "03.M3")
    if "search" in low or low == "pill · 🔍":
        if screen_code.startswith("02"):
            return ("nav", "02.3" if screen_code != "02.3" else screen_code)
        return ("nav", "01.1" if screen_code == "01.2" else "01.2")
    if "refresh" in low or low == "pill · ↻":
        return ("nav", screen_code)

    # Category Sidebar & Mobile Category Strip on 01.*
    if "categorysidebarrow" in low or (screen_code.startswith("01") and low.startswith("pill · ")):
        if "events" in low or "sports arena" in low:
            return ("nav", "01.3")
        if "sports" in low or "us relay" in low or "tv ·" in low or low.endswith("· tv") or "news" in low:
            return ("nav", "01.2" if screen_code != "01.2" else screen_code)
        if "nhl" in low or "college football" in low:
            return ("nav", "01.3" if screen_code in ("01.1", "01.2") else "01.1")
        if "nba" in low or "all channels" in low or "☰ all" in low or "favorites" in low or "recent" in low:
            return ("nav", "01.1" if screen_code != "01.1" else screen_code)

    if "badge live feed" in low:
        return ("nav", "01.3")

    # Channel rows -> Fullscreen Live TV Player (03.1)
    if "channellistrow" in low or "mini now playing info" in low or "full theater" in low:
        return ("nav", "03.1")

    # Mini-player Prev / Next -> Quick Channel Switcher Modal (03.M1) or in-screen step
    if "prev channel" in low or "next channel" in low:
        return ("ovl", "03.M1")

    # Sports Arena 01.3 & 01.4
    if "broadcast feeds" in low or "sportsarenamatchupslate" in low:
        if screen_code == "01.3":
            return ("nav", "01.4")
        if "bos @ nyk" in low or (screen_code == "01.4" and "broadcast feeds" in low):
            return ("nav", "01.3")
        return ("nav", "03.1")

    # Media Library 02.1..02.4
    if "torrentleech" in low:
        return ("nav", "02.3" if screen_code != "02.3" else screen_code)
    if "libsection" in low or (screen_code.startswith("02") and low in ("pill · all media", "pill · continue  2", "pill · movies", "pill · tv shows", "pill · anime", "pill · 2")):
        return ("nav", "02.1" if screen_code != "02.1" else screen_code)
    if "medialibrarytilecard" in low:
        if "avatar aang" in low:
            return ("nav", "03.2")
        return ("nav", "02.2")
    if "crimson-noir" in low:
        return ("nav", "03.2")
    if "tlreleaserow" in low or "tab upload" in low or "tab · queue" in low:
        return ("nav", "02.4")
    if "tlqueuejob" in low or "job actions" in low:
        return ("nav", "02.2")
    if screen_code == "02.4" and ("tab top" in low or "tab categories" in low or "pill · browse" in low):
        return ("nav", "02.3")

    # Players 03.1 & 03.2
    if screen_code == "03.1":
        if low in ("pill · ⏮", "pill · ⏭", "tv-desktop-only · quick list"):
            return ("ovl", "03.M1")
        if "net diagnostics" in low:
            return ("ovl", "03.M2")
        return ("nav", "03.1")
    if screen_code == "03.2":
        return ("nav", "03.2")

    return ("nav", screen_code)


def resolve_generic_app_target(app_id: str, screen_code: str, name: str, code_to_id: dict[str, int]) -> tuple[str, str]:
    """Semantic destination resolver for the other 6 applications."""
    low = name.lower()
    is_modal = ".M" in screen_code
    codes = sorted(code_to_id.keys())

    if is_modal and any(w in low for w in ("close", "cancel", "done", "dismiss")):
        return ("cls", "")
    if "back" in low and not is_modal:
        return ("back", "")

    if app_id == "orchestrator_android":
        if "roster" in low:
            return ("nav", "01.2")
        if "+ new" in low or "main thread" in low or "sub-thread" in low:
            return ("nav", "01.1")
        if "thoughts" in low or "reasoning" in low or "tool call" in low:
            return ("nav", "01.3")
        if any(w in low for w in ("convoy", "shield tv", "orchestrator", "flashcards", "hextech stream", "services", "apps", "all")):
            return ("nav", "02.1" if screen_code != "02.1" else "02.2")
        if "sm-x900" in low or "custom server" in low:
            return ("ovl", "02.M1") if screen_code != "02.M1" else ("cls", "")

    elif app_id == "flashcards":
        if screen_code == "01.1" and low.startswith("chip ·"):
            return ("nav", "01.2")
        if "+ deck" in low:
            return ("ovl", "02.M1")

    elif app_id == "hextech_android":
        if "crest home" in low or "welcome" in low or "runeterra" in low:
            return ("nav", "02.1")
        if "primary live realm" in low or "arena" in low:
            return ("nav", "02.2")
        if "belmont" in low or "summoner" in low or "dvr" in low:
            return ("nav", "02.3")
        if "pip window" in low:
            return ("nav", "02.2")

    elif app_id == "vsc_ide":
        if "tab · profiles" in low:
            return ("nav", "01.1")
        if "tab · connect" in low:
            return ("nav", "01.2")
        if "tab · vs code" in low:
            return ("nav", "02.1")
        if "tab · api keys" in low:
            return ("nav", "01.4")
        if "api_key" in low or "github_token" in low:
            return ("ovl", "02.M2") if screen_code != "02.M2" else ("cls", "")

    elif app_id == "figcraft_android":
        if "gemini" in low and not is_modal:
            return ("ovl", "01.M1")
        if "full page" in low or "tab · ⬡ relofy" in low:
            return ("nav", "01.1")
        if "1 · scroll" in low or "1·scroll" in low:
            return ("nav", "01.2")
        if "verify" in low:
            return ("nav", "01.2" if screen_code == "01.1" else "01.3")
        if "code" in low and not is_modal:
            return ("ovl", "01.M2" if "01.M2" in code_to_id else "01.M1")
        if "more" in low and not is_modal:
            return ("ovl", "01.M3" if "01.M3" in code_to_id else "01.M1")
        if "8445" in low or "8456" in low or "8451" in low:
            return ("nav", "01.1")
        if "currently o" in low:
            return ("ovl", "02.M1" if "02.M1" in code_to_id else "01.M1")

    elif app_id == "expo-ui":
        if "proofofdelivery" in low and "04.8" in code_to_id:
            return ("nav", "04.8")
        if "create crew" in low and "04.5" in code_to_id:
            return ("nav", "04.5")
        if "ownershiptransfer" in low and "04.M2" in code_to_id:
            return ("ovl", "04.M2")
        if "mark arrived" in low and "04.3" in code_to_id:
            return ("nav", "04.3")
        if "save service area" in low and "04.1" in code_to_id:
            return ("nav", "04.1")
        if "save availability" in low and "06.2" in code_to_id:
            return ("nav", "06.2")
        if "withdraw" in low and "06.3" in code_to_id:
            return ("nav", "06.3")
        if "organizationherocarousel" in low and "06.7" in code_to_id:
            return ("nav", "06.7")

    # Default: self-screen interactive state action (glows as interactive hotspot + gives immediate tactile feedback!)
    return ("nav", screen_code)


def wire_app(app_id: str, cfg: dict) -> dict:
    port = int(cfg["mcpPort"])
    live = is_port_live(port)
    slug = cfg["slug"]
    proj_dir = Path(cfg["directory"])
    proj_fig = proj_dir / "wireframes" / f"{slug}-complete-wireframe.figcraft"
    pub_fig = PUBLIC_DIR / f"{slug}-complete-wireframe.figcraft"
    reg_path = proj_dir / "wireframes" / "layer-registry.json"

    ephemeral = None
    if live:
        client = HttpMcpClient(port)
        docs = client.call_json("run_command", {"command": "doc.list", "params": {}})
        doc_id = 1
        if isinstance(docs, list) and docs:
            doc_sub = cfg.get("documentName") or ""
            matched = next((d for d in docs if doc_sub and doc_sub in (d.get("name") or "")), docs[-1])
            doc_id = int(matched["id"])
    else:
        ephemeral = EphemeralMcpClient()
        client = ephemeral
        client.call_json("open_file", {"path": str(proj_fig)})
        docs = client.call_json("run_command", {"command": "doc.list", "params": {}})
        doc_id = int(docs[-1]["id"]) if isinstance(docs, list) and docs else 1

    try:
        insp = client.call_json("inspect_document", {
            "document": doc_id,
            "allPages": True,
            "depth": 1,
            "fields": ["name", "type", "absoluteBounds"],
        })

        code_to_id: dict[str, int] = {}
        screen_stubs: list[tuple[str, int]] = []
        for page in (insp.get("pages") or []):
            pname = (page.get("name") or "").strip()
            if pname.startswith("00"):
                continue
            for ch in (page.get("children") or []):
                if ch.get("type") != "FRAME":
                    continue
                code = extract_code(ch.get("name") or "")
                if not code or code.startswith("00"):
                    continue
                fid = int(ch["id"])
                code_to_id[code] = fid
                screen_stubs.append((code, fid))

        cmds = []
        wired_ids = set()
        existing_links = 0

        for scode, fid in screen_stubs:
            fnode = client.call_json("get_node", {
                "document": doc_id,
                "id": fid,
                "depth": 14,
                "fields": ["name", "type", "visible", "absoluteBounds", "interactions"],
            })
            if not isinstance(fnode, dict):
                continue
            fab = fnode.get("absoluteBounds") or {}
            fw = float(fab.get("width") or 390.0)
            fh = float(fab.get("height") or 844.0)

            def walk(cur: dict, depth: int):
                nonlocal existing_links
                if not isinstance(cur, dict):
                    return
                nid = int(cur["id"])
                nm = (cur.get("name") or "").strip()
                ntype = cur.get("type") or "FRAME"
                cab = cur.get("absoluteBounds") or {}
                rw = float(cab.get("width") or 0.0)
                rh = float(cab.get("height") or 0.0)
                inters = cur.get("interactions") or []
                if depth >= 1 and inters:
                    existing_links += len(inters)
                elif depth >= 1 and is_interactive_candidate(nm, ntype, rw, rh, fw, fh):
                    if app_id == "hextech-shield-tv-dev":
                        kind, target_code = resolve_shield_tv_target(scode, nm, code_to_id)
                    else:
                        kind, target_code = resolve_generic_app_target(app_id, scode, nm, code_to_id)

                    dest_id = code_to_id.get(target_code) if target_code else None
                    if kind == "cls":
                        cmds.append({"command": "proto.interaction.add", "params": {"id": nid, "action": {"type": "closeOverlay"}}})
                        wired_ids.add(nid)
                    elif kind == "back":
                        cmds.append({"command": "proto.interaction.add", "params": {"id": nid, "action": {"type": "back"}}})
                        wired_ids.add(nid)
                    elif kind == "ovl" and dest_id:
                        cmds.append({"command": "proto.interaction.add", "params": {"id": nid, "action": {"type": "openOverlay", "dest": dest_id}}})
                        wired_ids.add(nid)
                    elif kind == "nav" and dest_id:
                        cmds.append({"command": "proto.interaction.add", "params": {"id": nid, "dest": dest_id}})
                        wired_ids.add(nid)

                for ch in (cur.get("children") or []):
                    walk(ch, depth + 1)

            walk(fnode, 0)

        if cmds:
            # Batch in chunks of 120 commands for fast, clean execution
            for i in range(0, len(cmds), 120):
                chunk = cmds[i : i + 120]
                client.call_json("batch", {
                    "document": doc_id,
                    "label": f"Wire All Interactive Controls ({i + 1}..{i + len(chunk)})",
                    "commands": chunk,
                })
            client.call_json("save_file", {"document": doc_id, "path": str(proj_fig)})
            if pub_fig.parent.exists():
                client.call_json("save_file", {"document": doc_id, "path": str(pub_fig)})

            # Sync interactions count in offline layer-registry.json in 0ms
            if reg_path.exists():
                reg = json.loads(reg_path.read_text("utf-8"))
                for fobj in (reg.get("frames") or {}).values():
                    for lobj in (fobj.get("layers") or {}).values():
                        if int(lobj.get("id") or 0) in wired_ids:
                            lobj["interactions"] = 1
                reg_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")

        return {
            "appId": app_id,
            "liveDaemon": live,
            "screens": len(screen_stubs),
            "existingLinks": existing_links,
            "newlyWired": len(wired_ids),
            "totalInteractiveHotspots": existing_links + len(wired_ids),
        }
    finally:
        if ephemeral is not None:
            ephemeral.close()


def main():
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))["apps"]
    targets = sys.argv[1:] if len(sys.argv) > 1 else list(manifest.keys())
    results = []
    for aid in targets:
        if aid not in manifest:
            continue
        res = wire_app(aid, manifest[aid])
        results.append(res)
        print(json.dumps(res))


if __name__ == "__main__":
    main()
