"""Deep scan (render-first) for apps that run on the web — React Native / Expo first.

Pipeline: routes from the code scanner → headless crawl of the running web build (deep_scan_web.mjs) → DOM boxes,
texts, colours, pressables → layout spec (scan-wireframe.json) → drawn by apply_spec with prototype links.
App-agnostic: everything app-specific is in the app's "webPreview" setting:
  {"url": "http://127.0.0.1:PORT", "query": "mock=1", "startCommand": "npx expo start --web --port PORT",
   "viewport": {"width": 390, "height": 844}, "dismiss": ["Close …"], "routeParams": {"id": "demo-id"}, "settleMs": 1500}
Each improvement to RN scanning goes here (and REACT_NATIVE.md), so the automation keeps getting better.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_CHILD_DEPTH = 14


def _http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status < 500
    except Exception:
        return False


def ensure_web_preview(folder: Path, wp: dict, say) -> str:
    url = str(wp.get("url") or "").rstrip("/")
    if not url:
        raise ValueError('No web preview set for this app (setting "webPreview": {"url", "startCommand", …}).')
    if _http_ok(url):
        return url
    cmd = wp.get("startCommand")
    if not cmd:
        raise ValueError(f"The app's web preview ({url}) is not running and no startCommand is set.")
    say("engine", "Starting the app's web preview")
    log = folder / "wireframes" / "web-preview.log"
    subprocess.Popen(["bash", "-lc", f"cd '{folder}' && CI=1 EXPO_NO_TELEMETRY=1 {cmd}"], stdout=open(log, "w"),
                     stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(90):
        time.sleep(2)
        if _http_ok(url):
            return url
    raise RuntimeError(f"The web preview did not start at {url} (see {log}).")


def _route_url(route: str, params: dict) -> str | None:
    def sub(m):
        k = m.group(1).strip(".")
        return str(params.get(k) or params.get(m.group(0)) or "")
    out = re.sub(r"\[([^\]]+)\]", sub, route)
    return None if "//" in out.replace("://", "") or out.endswith("/") and out != "/" and "[" in route and not params else out


def _hex(c):
    """#RRGGBB or #RRGGBBAA (translucent colours keep their alpha)."""
    return c if isinstance(c, str) and re.match(r"^#[0-9A-F]{6}([0-9A-F]{2})?$", c) else None


def _crop_icon(shot, n, screen_name):
    """Cut an icon out of the screen's full-page screenshot at its bounds; returns the PNG path or None."""
    try:
        from PIL import Image
        if not shot or not os.path.isfile(shot):
            return None
        out_dir = os.path.join(os.path.dirname(shot), "icons")
        os.makedirs(out_dir, exist_ok=True)
        safe = re.sub(r"[^\w.-]+", "_", screen_name)
        path = os.path.join(out_dir, f"{safe}_{n['id']}.png")
        with Image.open(shot) as im:
            box = (max(0, n["x"]), max(0, n["y"]), min(im.width, n["x"] + n["w"]), min(im.height, n["y"] + n["h"]))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                return None
            im.crop(box).save(path)
        return path
    except Exception:
        return None


def build_spec(crawl: dict, screens_meta: dict, viewport: dict) -> dict:
    """DOM nodes → nested spec frames. Pressables get unique names and @self / navigate links."""
    screens, links, n_press = [], [], 0
    route_to_screen = {m["route"]: name for name, m in screens_meta.items()}
    overlays = []                       # (overlay frame name, dialog nodes) found by the tap probe
    field_states = []                   # (state frame name, nodes, screenshot, parent screen, back-target) from the field probe

    def convert(name, nodes, W, H, shot=None):
        nonlocal n_press
        kids = {}
        for n in nodes:
            kids.setdefault(n["parent"], []).append(n)
        used = {}

        def uniq(base):
            used[base] = used.get(base, 0) + 1
            return base if used[base] == 1 else f"{base} #{used[base]}"

        def label_of(n):
            txt = n.get("text") or n.get("label") or ""
            if not txt:
                for c in kids.get(n["id"], []):
                    if c.get("text"):
                        txt = c["text"]; break
            return re.sub(r"[-]", "", txt).strip()[:40]   # drop icon-font glyphs

        def conv(n, px, py, depth):
            nonlocal n_press
            if depth > MAX_CHILD_DEPTH:
                return None
            x, y, w, h = n["x"] - px, n["y"] - py, n["w"], n["h"]
            if n["y"] > H or n["x"] > W:
                return None
            if n.get("icon") and not n.get("press"):
                # real icons are small and on screen; a huge or off-screen vector is a decoration (a crop would be wrong)
                if n["w"] > 96 or n["h"] > 96 or n["x"] < 0 or n["y"] < 0 or n["x"] + n["w"] > W:
                    return None
                img = _crop_icon(shot, n, name)
                if img:
                    return {"type": "image", "name": n.get("label") or "icon", "x": x, "y": y, "w": w, "h": h, "path": img}
                return None
            ch = [c for c in (conv(k, n["x"], n["y"], depth + 1) for k in kids.get(n["id"], [])) if c]
            txt = re.sub(r"[-]", "", n.get("text") or "").strip()
            if n.get("field") and not n.get("press"):
                f = n["field"]
                lab = (f.get("label") or f.get("placeholder") or f.get("name") or "text field")[:30]
                nm = uniq(f"Input · {lab}")
                node = {"type": "frame", "name": f"{name} › {nm}", "x": x, "y": y, "w": w, "h": h}
                if _hex(n.get("fill")):
                    node["fill"] = n["fill"]
                if _hex(n.get("stroke")):
                    node["stroke"] = n["stroke"]
                if n.get("radius"):
                    node["radius"] = n["radius"]
                if txt:
                    fs_ = n.get("fontSize") or 14
                    lh_ = round(n.get("lineHeight") or fs_ * 1.3)
                    pl_ = int(f.get("padL") or 0)               # the field's own inner padding (text never touches the edge)
                    tnode = {"type": "text", "name": txt[:40], "x": pl_, "y": max(0, round((h - lh_) / 2)), "w": max(10, w - 2 * pl_), "h": lh_,
                             "text": txt, "fontSize": fs_, "bold": False, "color": _hex(n.get("color")) or "#94A3B8"}
                    if f.get("align") in ("center", "right"):
                        tnode["align"] = f["align"]
                    node["children"] = [tnode]
                st = n.get("fill_state") or {}
                if st.get("result") == "state" and st.get("nodes"):
                    sname = f"{name} › {lab} · filled"
                    if not any(fs[0] == sname for fs in field_states):
                        field_states.append((sname, st["nodes"], st.get("shot"), name, st.get("height")))
                    links.append({"from": f"{name} › {nm}", "to": sname, "action": "navigate", "probe": "field", "value": st.get("value")})
                elif name.endswith(" · filled"):
                    links.append({"from": f"{name} › {nm}", "to": name.split(" › ")[0], "action": "navigate", "probe": "field-back"})
                else:
                    links.append({"from": f"{name} › {nm}", "to": "@self", "action": "navigate", "probe": "field"})
                return node
            if n.get("press"):
                n_press += 1
                lab = label_of(n) or n.get("testId") or "control"
                nm = uniq(f"Tap · {lab}")
                tgt = None
                href = n.get("href") or ""
                tap = n.get("tap") or {}
                if tap.get("result") == "navigate":
                    tgt = route_to_screen.get(tap.get("path")) or route_to_screen.get((tap.get("path") or "").rstrip("/"))
                if not tgt and href.startswith("/"):
                    tgt = route_to_screen.get(href.split("?")[0])
                act = "navigate"
                if not tgt and tap.get("result") == "dialog" and tap.get("dialog"):
                    tgt = f"{name} › {lab[:30]} · Modal"
                    act = "openOverlay"
                    if not any(o[0] == tgt for o in overlays):
                        overlays.append((tgt, tap["dialog"], name))
                links.append({"from": f"{name} › {nm}", "to": tgt or "@self", "action": act,
                              "probe": tap.get("result") or ("href" if href else "none"), "path": tap.get("path")})
                node = {"type": "frame", "name": f"{name} › {nm}", "x": x, "y": y, "w": w, "h": h}
            elif txt and not ch and not n.get("fill") and not n.get("stroke"):
                lh = float(n.get("lineHeight") or (n.get("fontSize") or 14) * 1.25)
                return {"type": "text", "name": txt[:40], "x": x, "y": y, "w": w, "h": h, "text": txt,
                        "fontSize": n.get("fontSize") or 14, "bold": bool(n.get("bold")), "color": _hex(n.get("color")) or "#E5E7EB",
                        "multiline": h > lh * 1.5, "ellipsis": bool(n.get("ellipsis")), "align": n.get("textAlign")}
            elif n.get("image") and not ch and w * h > 0.2 * W * H:
                return None        # a big background picture: a crop would copy everything drawn on top of it
            elif n.get("image") and not ch and _crop_icon(shot, n, name):
                return {"type": "image", "name": n.get("label") or "image", "x": x, "y": y, "w": w, "h": h,
                        "path": _crop_icon(shot, n, name)}
            elif n.get("image") and not ch:
                return {"type": "rect", "name": "image" if not n.get("label") else n["label"][:40], "x": x, "y": y, "w": w, "h": h,
                        "fill": "#334155", "radius": n.get("radius") or 0}
            else:
                node = {"type": "frame", "name": uniq(n.get("testId") or n.get("label") or (txt[:30] if txt else n["tag"])), "x": x, "y": y, "w": w, "h": h}
            if _hex(n.get("fill")):
                node["fill"] = n["fill"]
            if _hex(n.get("stroke")):
                node["stroke"] = n["stroke"]
                if n.get("strokeSides"):
                    node["strokeSides"] = n["strokeSides"]
            if n.get("radius"):
                node["radius"] = n["radius"]
            if txt:
                fs_ = n.get("fontSize") or 14
                lh_ = float(n.get("lineHeight") or fs_ * 1.25)
                pad_x = 12 if n.get("tag") in ("input", "textarea") else 0      # inputs: text sits inside the padding
                ch.insert(0, {"type": "text", "name": txt[:40], "x": pad_x, "y": max(0, (h - lh_) / 2) if (h < lh_ * 1.5 or pad_x) else 0,
                              "w": max(1, w - 2 * pad_x), "h": h, "text": txt, "fontSize": fs_, "bold": bool(n.get("bold")),
                              "color": _hex(n.get("color")) or "#E5E7EB", "multiline": h > lh_ * 1.5 and not pad_x,
                              "ellipsis": bool(n.get("ellipsis")), "align": n.get("textAlign")})
            if ch:
                node["children"] = ch
            return node

        return [c for c in (conv(n, 0, 0, 0) for n in kids.get(0, [])) if c]

    for r in crawl.get("routes") or []:
        if r.get("error") or not r.get("nodes"):
            continue
        name = r["name"]
        meta = screens_meta.get(name, {})
        nodes = r["nodes"]
        VH = int(viewport.get("height") or 844)
        content_bottom = max([n["y"] + n["h"] for n in nodes] + [int(r.get("scrollHeight") or 0)])
        H = max(VH, min(content_bottom + 16, 3 * VH))       # scrolling screens grow to show their content (≤ 3 screens)
        W = int(viewport.get("width") or 390)
        roots = convert(name, nodes, W, H, r.get("shot"))
        full = [n for n in nodes if n["w"] >= W - 2 and n["x"] <= 2 and n["h"] >= 0.6 * int(viewport.get("height") or 844)
                and _hex(n.get("fill")) and len(n["fill"]) == 7]
        bg = (min(full, key=lambda n: n["depth"])["fill"] if full else "#0B0F17")
        # Confidence: high = rendered its own route with real content; medium = redirected elsewhere
        # (often a login/guard) or thin; low = almost nothing rendered. Lets the user review the weakest first.
        from urllib.parse import urlparse
        fin_path = urlparse(r.get("finalUrl") or "").path.rstrip("/") or "/"
        want_path = urlparse(r.get("route") or "").path.rstrip("/") or "/"
        redirected = bool(r.get("finalUrl") and r.get("route") and fin_path != want_path)
        n_nodes = len(nodes)
        conf = "low" if n_nodes < 8 or not roots else ("medium" if redirected or n_nodes < 25 else "high")
        screens.append({"name": name, "source": meta.get("file", ""), "confidence": conf,

                        "notes": f"Deep scan of the web render of {r.get('finalUrl') or r.get('url')} at {W}×{viewport.get('height')}."
                                 + (f" Redirected from {r['route']}." if r.get("finalUrl") and r["route"] not in r["finalUrl"] else "")
                                 + " Check Platform.OS branches and native chrome (tab bar / stack header) against a phone.",
                        "width": W, "height": H, "fill": bg, "children": roots, "route": r.get("route"), "shot": r.get("shot")})
    # field states → full screen frames showing the screen after typing (tapping the field there goes back)
    for sname, snodes, sshot, parent, sh in field_states:
        W3 = int(viewport.get("width") or 390)
        H3 = max(int(viewport.get("height") or 844), min(int(sh or 0) or max([n["y"] + n["h"] for n in snodes] + [0]), 3 * int(viewport.get("height") or 844)))
        pfill = next((x.get("fill") for x in screens if x["name"] == parent), "#0B0F17")
        screens.append({"name": sname, "source": screens_meta.get(parent, {}).get("file", ""), "confidence": "high",
                        "notes": f"{parent} after typing into the field (found by the field probe).", "width": W3, "height": H3,
                        "fill": pfill, "children": convert(sname, snodes, W3, H3, sshot), "route": None, "stateOf": parent})
    # popups → overlay frames (named "… · Modal" so Play opens them as overlays)
    for oname, dnodes, parent in overlays:
        roots0 = [n for n in dnodes if n["parent"] == 0]
        if not roots0:
            continue
        rt = max(roots0, key=lambda n: n["w"] * n["h"])
        ox, oy = rt["x"], rt["y"]
        shifted = [{**n, "x": n["x"] - ox, "y": n["y"] - oy} for n in dnodes]
        W2, H2 = max(40, rt["w"]), max(40, rt["h"])
        screens.append({"name": oname, "source": screens_meta.get(parent, {}).get("file", ""), "confidence": "high",
                        "notes": f"Popup opened from {parent} (found by the tap probe).", "width": W2, "height": H2,
                        "fill": _hex(rt.get("fill")) or "#1F2937", "children": convert(oname, shifted, W2, H2)})
    return {"screens": screens, "components": [], "links": links, "notInteractive": [], "deepScan": {"pressables": n_press}}



# ---- Native chrome the web render hides: bottom tab bars from expo-router <Tabs> layouts ----
def tab_layouts(folder: Path) -> list:
    """[{prefix, tabs: [{route, title}], active, inactive, bg}] from every app/**/_layout with <Tabs>."""
    out = []
    app = folder / "app"
    for lay in list(app.rglob("_layout.tsx")) + list(app.rglob("_layout.jsx")):
        t = lay.read_text("utf-8", errors="replace")
        if "<Tabs" not in t:
            continue
        rel = lay.parent.relative_to(app).as_posix()
        prefix = "/" + re.sub(r"(^|/)\([^)]+\)", "", rel).strip("/") if rel != "." else "/"
        prefix = re.sub(r"/+", "/", prefix)
        tabs = []
        for m in re.finditer(r"<Tabs\.Screen\b(.*?)(?:\n\s*/>|\}\}\s*/>|</Tabs\.Screen>)", t, re.S):
            blk = m.group(1)
            nm = re.search(r'name=["\']([^"\']+)["\']', blk)
            if not nm:
                continue
            if re.search(r"^\s*href:\s*null\s*,?\s*$", blk, re.M):
                continue                                    # hidden tab (unconditional href: null on its own line)
            title = re.search(r"title:\s*['\"]([^'\"]+)['\"]", blk)
            leaf = nm.group(1)
            route = (prefix.rstrip("/") + ("" if leaf == "index" else "/" + leaf)) or "/"
            tabs.append({"route": route or "/", "title": title.group(1) if title else leaf})
        col = lambda key, d: (re.search(key + r":\s*['\"](#[0-9a-fA-F]{6})['\"]", t) or [None, d])[1].upper()
        bg = re.search(r"tabBarStyle:\s*\{[^}]*backgroundColor:\s*['\"](#[0-9a-fA-F]{6})", t)
        if tabs:
            out.append({"prefix": prefix, "tabs": tabs, "active": col("tabBarActiveTintColor", "#FFFFFF"),
                        "inactive": col("tabBarInactiveTintColor", "#9CA3AF"), "bg": (bg.group(1) if bg else "#111827").upper(),
                        "file": lay.relative_to(folder).as_posix()})
    return out


def add_tab_bars(spec: dict, layouts: list, route_to_screen: dict, viewport: dict, chrome_by_route: dict | None = None) -> int:
    added = 0
    W, VH = int(viewport.get("width") or 390), int(viewport.get("height") or 844)
    chrome_by_route = chrome_by_route or {}
    for sc in spec["screens"]:
        r = sc.get("route")
        # a tab bar belongs to a screen only if the screen's FILE sits in that tab layout's folder (URL matches alone are
        # wrong when two files share a URL, e.g. app/index.tsx vs app/(tabs)/index.tsx)
        src = str(sc.get("source") or "")
        lay = next((L for L in layouts if any(tb["route"] == r for tb in L["tabs"])
                    and src.startswith(L["file"].rsplit("/", 1)[0] + "/")), None)
        if not lay:
            continue
        ch = chrome_by_route.get(r)
        if ch and ch.get("img") and ch.get("tabs"):
            # the app's own tab bar, captured in its mobile mode: exact icons/labels, plus a hotspot per tab
            k = W / max(1.0, float(ch["w"])); bh = round(ch["h"] * k); y = min(int(sc["height"]), VH) - bh
            title_to_route = {tb["title"].lower(): tb["route"] for tb in lay["tabs"]}
            spots = []
            for t in ch["tabs"]:
                nm = f"{sc['name']} › Tab bar · {t['label']}"
                spots.append({"type": "frame", "name": nm, "x": round(t["x"] * k), "y": round(t["y"] * k), "w": round(t["w"] * k), "h": round(t["h"] * k)})
                dest = route_to_screen.get(title_to_route.get(str(t["label"]).lower(), ""))
                is_here = title_to_route.get(str(t["label"]).lower()) == r or t.get("selected")
                if dest and not is_here:
                    spec["links"].append({"from": nm, "to": dest, "action": "navigate", "probe": "tab-bar"})
            sc["children"].append({"type": "frame", "name": "Tab bar (captured from the app's mobile mode)", "x": 0, "y": y, "w": W, "h": bh,
                                   "children": [{"type": "image", "name": "tab bar", "x": 0, "y": 0, "w": W, "h": bh, "path": ch["img"]}] + spots})
            sc["notes"] = sc.get("notes", "") + " Bottom tab bar captured from the app's mobile mode."
            added += 1
            continue
        n = len(lay["tabs"]); bw = W / n; y = min(int(sc["height"]), VH) - 64
        items = []
        for i, tb in enumerate(lay["tabs"]):
            on = tb["route"] == r
            nm = f"{sc['name']} › Tab bar · {tb['title']}"
            items.append({"type": "frame", "name": nm, "x": round(i * bw), "y": 0, "w": round(bw), "h": 64, "children": [
                {"type": "ellipse", "name": "icon", "x": round(bw / 2 - 11), "y": 10, "w": 22, "h": 22, "fill": lay["active"] if on else lay["inactive"]},
                {"type": "text", "name": tb["title"], "x": 4, "y": 38, "w": round(bw - 8), "h": 16, "text": tb["title"], "fontSize": 11,
                 "bold": on, "color": lay["active"] if on else lay["inactive"], "align": "center"}]})
            dest = route_to_screen.get(tb["route"])
            if dest and not on:
                spec["links"].append({"from": nm, "to": dest, "action": "navigate", "probe": "tab-layout"})
        sc["children"].append({"type": "frame", "name": "Native tab bar (from " + lay["file"] + ")", "x": 0, "y": y, "w": W, "h": 64,
                               "fill": lay["bg"], "children": items})
        sc["notes"] = sc.get("notes", "") + " Bottom tab bar drawn from the tab layout (hidden on web)."
        added += 1
    return added


def deep_scan(app_id: str, say=lambda *_: None, resume=None) -> dict:
    """resume: None = automatic (continue an unfinished run), True = always resume, False = always start clean."""
    from repo_import import _linked_folder
    from repo_scan import scan_react_native
    cfg, folder = _linked_folder(app_id)
    wp = cfg.get("webPreview") or {}
    url = ensure_web_preview(folder, wp, say)
    say("reading", "Finding every route in the code")
    draft = scan_react_native(str(folder))
    params = wp.get("routeParams") or {}
    try:
        tab_routes = tab_layouts(folder)
    except Exception:
        tab_routes = []
    routes, meta = [], {}
    # Two files can map to the same URL: app/index.tsx and app/(tabs)/index.tsx are both "/". The file NOT inside a
    # (group) folder is the one the URL shows, so it goes first; the grouped duplicate is then skipped.
    in_group = lambda sc: bool(re.search(r"/\([^)]+\)", sc.get("route") or ""))
    for s in sorted(draft["screens"], key=lambda sc: (in_group(sc),)):
        route = re.sub(r"/\([^)]+\)", "", s.get("route") or "") or "/"     # (group) folders are not part of the URL
        u = _route_url(route, params) if route else None
        if not u or "[" in u or any(x["route"] == u for x in routes):
            continue
        routes.append({"name": s["name"], "route": u, "file": s.get("file"),
                       "tabChrome": any(tb["route"] == u for L in tab_routes for tb in L["tabs"])})
        meta[s["name"]] = {**s, "route": u}
    wf = folder / "wireframes"
    shots = wf / "deep-scan-shots"
    shots.mkdir(parents=True, exist_ok=True)
    vp = wp.get("viewport") or {"width": 390, "height": 844}
    job = {"appRoot": str(folder), "baseUrl": url, "query": wp.get("query") or "", "viewport": vp, "routes": routes,
           "dismiss": wp.get("dismiss") or [], "settleMs": wp.get("settleMs") or 1500, "shotsDir": str(shots),
           "probeTaps": wp.get("probeTaps", True), "maxTaps": wp.get("maxTaps") or 25,
           "chromeQuery": "" if wp.get("frame") else (wp.get("chromeQuery") or ""),
           "frame": wp.get("frame") or None,
           "restartEvery": 10 if wp.get("restartEvery") is None else int(wp.get("restartEvery")), "resume": False}
    jp, op = wf / "deep-scan-job.json", wf / "deep-scan-raw.json"
    # Auto-resume when the last run stopped partway (its raw file is still marked partial).
    if resume is None:
        resume = False
        if op.is_file():
            try:
                resume = bool(json.loads(op.read_text("utf-8")).get("partial"))
            except Exception:
                resume = False
    job["resume"] = bool(resume)
    jp.write_text(json.dumps(job, indent=1), "utf-8")
    say("sorting", f"Rendering {len(routes)} screens in a headless browser")
    proc = subprocess.Popen(["node", str(HERE / "deep_scan_web.mjs"), str(jp), str(op)], cwd=str(HERE),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    done = 0
    for line in proc.stdout:
        if line.startswith(("ok ", "fail ")):
            done += 1
            say("sorting", f"Rendered {done} of {len(routes)} screens ({line.split()[1]})")
        elif line.startswith(("restart ", "resume ")):
            say("sorting", line.strip())
    rc = proc.wait()
    if not op.is_file():
        raise RuntimeError(f"The headless crawl failed (exit {rc}) before rendering any screen.")
    crawl = json.loads(op.read_text("utf-8"))
    vp = crawl.get("viewport") or vp                 # phone-frame mode reports the phone screen size
    ignore = [str(x).lower() for x in (wp.get("ignoreLabels") or [])]   # dev-tool buttons that aren't part of the app
    if ignore:
        for rr in crawl.get("routes") or []:
            for nd in rr.get("nodes") or []:
                if nd.get("press") and any(i in str(nd.get("label") or "").lower() for i in ignore):
                    nd["press"] = False
    spec = build_spec(crawl, meta, vp)
    try:
        if wp.get("frame"):
            raise RuntimeError("not needed: the app drew its own tab bar in phone mode")
        nb = add_tab_bars(spec, tab_layouts(folder), {m["route"]: n for n, m in meta.items()}, vp,
                          {x.get("route"): x.get("chrome") for x in crawl.get("routes") or [] if x.get("chrome")})
        say("sorting", f"Added the native bottom tab bar to {nb} screens")
    except Exception as exc:
        say("sorting", f"Tab bars skipped: {exc}")
    (wf / "scan-wireframe.json").write_text(json.dumps(spec, indent=1), "utf-8")
    return {"routes": len(routes), "screens": len(spec["screens"]), "pressables": spec["deepScan"]["pressables"],
            "skipped": len(draft["screens"]) - len(routes), "draft": draft}


def rescan_screens(app_id: str, names: list, say=print) -> dict:
    """In-place rescan of specific screens (craftlas-scan rule: repair in place, never wipe other pages):
    crawl only those routes, rebuild their frames at the same position, re-attach their links, and re-point every
    link elsewhere that targeted the old frames. Also updates them in scan-wireframe.json."""
    from repo_import import _linked_folder
    from repo_scan import Engine, resolve_doc, _draw_top
    cfg, folder = _linked_folder(app_id)
    wp = cfg.get("webPreview") or {}
    wf = folder / "wireframes"
    spec_p = wf / "scan-wireframe.json"
    full = json.loads(spec_p.read_text("utf-8"))
    by = {s["name"]: s for s in full["screens"]}
    meta = {s["name"]: {"route": s.get("route"), "file": s.get("source", "")} for s in full["screens"] if s.get("route")}
    want = [n for n in names if n in by and by[n].get("route")]
    if not want:
        raise ValueError("None of those screens have a route to rescan.")
    job = json.loads((wf / "deep-scan-job.json").read_text("utf-8"))
    job.update({"routes": [{"name": n, "route": by[n]["route"], "file": by[n].get("source")} for n in want],
                "resume": False, "probeTaps": wp.get("probeTaps", True)})
    tmp = wf / "rescan"
    tmp.mkdir(exist_ok=True)
    job["shotsDir"] = str(tmp)
    jp, op = tmp / "job.json", tmp / "out.json"
    jp.write_text(json.dumps(job), "utf-8")
    if op.exists():
        op.unlink()
    say(f"crawling {len(want)} screens")
    subprocess.run(["node", str(HERE / "deep_scan_web.mjs"), str(jp), str(op)], cwd=str(HERE), check=False, timeout=3600)
    crawl = json.loads(op.read_text("utf-8"))
    ignore = [str(x).lower() for x in (wp.get("ignoreLabels") or [])]
    for rr in crawl.get("routes") or []:
        for nd in rr.get("nodes") or []:
            if nd.get("press") and any(i in str(nd.get("label") or "").lower() for i in ignore):
                nd["press"] = False
    sp = build_spec(crawl, meta, crawl.get("viewport") or job.get("viewport") or {})
    port = int(cfg.get("mcpPort") or 0)
    wire = str(wf / f"{cfg.get('slug') or app_id}-complete-wireframe.figcraft")
    e = Engine(port); doc = resolve_doc(port, wire, e)
    pg = next(p for p in e.cmd(doc, "page.list") if p["name"] == "Scan · Screens")
    e.cmd(doc, "page.select", {"id": pg["id"]})
    tops = {c["name"].split(" · Unreviewed")[0]: c for c in e.tool("get_node", {"document": doc, "id": pg["id"], "depth": 1})["children"]}
    remap, out = {}, []
    # filled-field state frames go in a column to the right of everything else (never on top of other frames)
    right = max([float(c.get("x", 0)) + float(c.get("width", 0)) for c in tops.values()] + [0]) + 160
    state_y = {}
    for k, c in tops.items():                            # drop old state frames of the screens being rescanned
        if " › " in k and k.endswith(" · filled") and k.split(" › ")[0] in want:
            e.cmd(doc, "edit.delete", {"ids": [c["id"]]})
    for item in sp["screens"]:
        nm = item["name"]
        is_state = item.get("stateOf") in want
        if nm not in want and not is_state:
            continue                                     # popups found on these screens are skipped here
        if is_state:
            par = tops.get(item["stateOf"]) or {}
            x = right + 0
            y = state_y.get(item["stateOf"], float(par.get("y", 0)))
            state_y[item["stateOf"]] = y + float(item.get("height") or 900) + 80
            old = None
            right_used = True
        else:
            item["source"] = by[nm].get("source") or item.get("source")
            old = tops.get(nm)
            x, y = (old.get("x", 0), old.get("y", 0)) if old else (0, 0)
        if old:
            e.cmd(doc, "edit.delete", {"ids": [old["id"]]})
        stats = {"nodes": 0, "errors": [], "instances": 0}
        _w, _h, fid = _draw_top(e, doc, item, x, y, stats, f" · Unreviewed · {item.get('confidence') or 'high'}")
        if old:
            remap[int(old["id"])] = int(fid)
        out.append({"screen": nm, "frame": fid, "nodes": stats["nodes"], "errors": stats["errors"][:3]})
        if is_state:
            full["screens"] = [x2 for x2 in full["screens"] if x2["name"] != nm] + [item]
        else:
            full["screens"] = [item if s["name"] == nm else s for s in full["screens"]]
    tops2 = {c["name"].split(" · Unreviewed")[0]: int(c["id"]) for c in e.tool("get_node", {"document": doc, "id": pg["id"], "depth": 1})["children"]}
    # own links
    nl = 0
    for o in out:
        tree = e.tool("get_node", {"document": doc, "id": o["frame"], "depth": 16, "fields": ["name", "type"]})
        flat = []
        def walk(n):
            for c in n.get("children") or []:
                flat.append(c); walk(c)
        walk(tree)
        for ln in sp["links"]:
            if not ln["from"].startswith(o["screen"] + " ›"):
                continue
            dest = o["frame"] if ln["to"] == "@self" else tops2.get(ln["to"])
            if not dest:
                continue
            for nd in flat:
                if nd.get("name") == ln["from"]:
                    e.cmd(doc, "proto.interaction.add", {"id": int(nd["id"]), "trigger": {"type": "onClick"},
                                                          "action": {"type": ln.get("action") or "navigate", "dest": dest}})
                    nl += 1
        o["links"] = sum(1 for ln in sp["links"] if ln["from"].startswith(o["screen"] + " ›"))
    # re-point links elsewhere that targeted the old frames
    rp = 0
    if remap:
        tree = e.tool("get_node", {"document": doc, "id": pg["id"], "depth": 16, "fields": ["name", "type", "interactions"]})
        def walk2(n):
            nonlocal rp
            for c in n.get("children") or []:
                for i, it in enumerate(c.get("interactions") or []):
                    acts = it.get("actions") or []
                    if any(int(a.get("dest") or 0) in remap for a in acts):
                        e.cmd(doc, "proto.interaction.set", {"id": int(c["id"]), "index": i,
                              "actions": [{**a, "dest": remap.get(int(a.get("dest") or 0), a.get("dest"))} for a in acts]})
                        rp += 1
                walk2(c)
        walk2(tree)
    full["links"] = [l for l in full["links"] if not any(l["from"].startswith(n + " ›") for n in want)] + \
                    [l for l in sp["links"] if any(l["from"].startswith(n + " ›") for n in want)]
    spec_p.write_text(json.dumps(full, indent=1), "utf-8")
    e.tool("save_file", {"document": doc, "path": wire})
    return {"screens": out, "linksAdded": nl, "repointed": rp}
