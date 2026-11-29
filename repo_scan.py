"""Scan a linked Jetpack Compose (Kotlin) app and write a DRAFT wireframe into its document.
Screens = @Composable functions named like screens (…Screen, …View, …Pane, …Root, …Hub).
Components = other @Composable functions, scored by how many call sites they have.
Everything is written Unreviewed, with a confidence level. Replaces the previous scan's pages each run."""
import json, os, re, time, urllib.request
from pathlib import Path

SCREEN_SUFFIX = ("Screen", "View", "Pane", "Root", "Hub")
COMPOSABLE = re.compile(r"@Composable\b(?:\s*@\w+(?:\([^)]*\))?)*\s*(?:(?:private|internal|public|inline)\s+)*fun\s+(\w+)\s*\(")
SCAN_PAGES = ("Scan · Screens", "Scan · Components")


_RN_SKIP = ("node_modules", "/android/", "/ios/", "/build/", "/dist/", "/.expo/", "__tests__", "/e2e/", ".test.", ".spec.", ".d.ts")
_RN_COMP = re.compile(r"(?:export\s+(?:default\s+)?)?(?:function\s+([A-Z]\w*)\s*\(|(?:const|let)\s+([A-Z]\w*)\s*(?::\s*[\w.<>\[\], ]+)?=\s*(?:React\.)?(?:memo\(|forwardRef\()?\s*(?:\([^)]*\)|\w+)\s*=>)")


def scan_react_native(folder: str) -> dict:
    """React Native / Expo: screens = expo-router route files under app/ (or files named *Screen); components =
    capitalised function components in .tsx/.jsx, with JSX usage counts (<Name ...>) across the source."""
    root = Path(folder)
    files = [f for f in root.rglob("*") if f.suffix in (".tsx", ".jsx", ".ts", ".js") and f.is_file()
             and not any(x in "/" + f.relative_to(root).as_posix() for x in _RN_SKIP)]
    if not files:
        raise ValueError("No React Native sources (.tsx/.jsx) found.")
    texts = {f: f.read_text("utf-8", errors="replace") for f in files}
    rel = lambda f: f.relative_to(root).as_posix()
    screens, comps = [], {}
    app_dir = root / "app"
    for f in sorted(texts):
        r = rel(f)
        if f.suffix not in (".tsx", ".jsx", ".js", ".ts"):
            continue
        name_stem = f.stem
        is_route = app_dir.is_dir() and r.startswith("app/") and not name_stem.startswith("+") and name_stem != "_layout" and f.suffix in (".tsx", ".jsx", ".js")
        if is_route:
            route = "/" + r[4:].rsplit(".", 1)[0]
            route = re.sub(r"/index$", "", route) or "/"
            pretty = re.sub(r"\(([^)]+)\)/?", "", route).strip("/") or "home"
            nm_s = pretty.replace("/", " / ")
            if any(x["name"] == nm_s for x in screens):
                nm_s += f" ({route})"
            screens.append({"name": nm_s, "route": route, "file": r, "line": 1, "uses": 0,
                            "confidence": "high", "reason": "expo-router route file"})
            continue
        for m in _RN_COMP.finditer(texts[f]):
            nm = m.group(1) or m.group(2)
            if not nm:
                continue
            line = texts[f].count("\n", 0, m.start()) + 1
            if nm.endswith("Screen") and not app_dir.is_dir():
                screens.append({"name": nm, "file": r, "line": line, "uses": 0, "confidence": "medium", "reason": "named like a screen"})
            else:
                comps.setdefault(nm, {"name": nm, "file": r, "line": line})
    components = []
    for nm, d in sorted(comps.items(), key=lambda kv: kv[1]["file"]):
        pat = re.compile(r"<" + re.escape(nm) + r"[\s/>]")
        hits, fh = 0, set()
        for f, t in texts.items():
            n = len(pat.findall(t))
            if n:
                hits += n; fh.add(rel(f))
        conf = "high" if hits >= 3 else ("medium" if hits == 2 else "low")
        why = f"used {hits} times in {len(fh)} files" if hits else "no JSX usages found: check it"
        components.append({**d, "uses": hits, "confidence": conf, "reason": why})
    return {"app": root.name, "generatedAt": int(time.time() * 1000), "stack": "react-native",
            "screens": screens, "components": components,
            "counts": {"screens": len(screens), "components": len(components),
                       "lowConfidence": sum(1 for x in screens + components if x["confidence"] == "low")}}


def scan_code(folder: str) -> dict:
    """Pick the scanner from the detected stack (the stack check runs first and is shown to the user)."""
    st = detect_stack(folder).get("stack")
    if st == "react-native":
        return scan_react_native(folder)
    if st == "compose":
        return scan_compose(folder)
    raise ValueError("This stack isn't supported by the scanner yet. Supported: Jetpack Compose (Android), React Native / Expo.")


def scan_compose(folder: str) -> dict:
    root = Path(folder) / "app" / "src" / "main"
    files = sorted(root.rglob("*.kt")) if root.is_dir() else []
    if not files:
        raise ValueError("No Kotlin sources found under app/src/main.")
    texts = {f: f.read_text("utf-8", errors="replace") for f in files}
    defs = {}
    for f, t in texts.items():
        for m in COMPOSABLE.finditer(t):
            name = m.group(1)
            line = t.count("\n", 0, m.start(1)) + 1
            defs.setdefault(name, {"name": name, "file": str(f.relative_to(folder)), "line": line})
    uses = {}
    for name, d in defs.items():
        pat = re.compile(r"(?<![\w.])" + re.escape(name) + r"\s*(?:\(|\{)")
        hits, files_hit = 0, set()
        for f, t in texts.items():
            for m in pat.finditer(t):
                # skip the definition itself
                if f.relative_to(folder).as_posix() == d["file"] and t.count("\n", 0, m.start()) + 1 == d["line"]:
                    continue
                if re.search(r"\bfun\s+$", t[max(0, m.start() - 6):m.start()]):
                    continue
                hits += 1
                files_hit.add(str(f.relative_to(folder)))
        uses[name] = (hits, len(files_hit))
    screens, components = [], []
    for name, d in sorted(defs.items(), key=lambda kv: kv[1]["file"]):
        hits, nfiles = uses[name]
        if name.endswith(SCREEN_SUFFIX):
            screens.append({**d, "uses": hits, "confidence": "high", "reason": "named like a screen (" + name.rstrip("0123456789") + ")"})
        else:
            if hits >= 3:
                conf, why = "high", f"used {hits} times in {nfiles} files"
            elif hits == 2:
                conf, why = "medium", f"used 2 times in {nfiles} files"
            else:
                conf, why = "low", "used at most once: could be a one-off, check it" if hits else "no call sites found: check it"
            components.append({**d, "uses": hits, "confidence": conf, "reason": why})
    return {"app": Path(folder).name, "generatedAt": int(time.time() * 1000),
            "screens": screens, "components": components,
            "counts": {"screens": len(screens), "components": len(components),
                       "lowConfidence": sum(1 for x in screens + components if x["confidence"] == "low")}}


class Engine:
    def __init__(self, port: int):
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.sid = None
        self._call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "craftlas-scan", "version": "1"}}, first=True)
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, body, first=False):
        h = {"content-type": "application/json", "accept": "application/json,text/event-stream"}
        if self.sid:
            h["mcp-session-id"] = self.sid
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=h)
        with urllib.request.urlopen(req, timeout=120) as r:
            if first:
                self.sid = r.headers.get("mcp-session-id")
            raw = r.read().decode("utf-8", "replace")
        if not raw.strip():
            return {}
        for line in raw.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:])
        return json.loads(raw)

    def _call(self, method, params, first=False):
        return self._post({"jsonrpc": "2.0", "id": int(time.time() * 1000), "method": method, "params": params}, first=first).get("result", {})

    def tool(self, name, args):
        r = self._call("tools/call", {"name": name, "arguments": args})
        text = (r.get("content") or [{}])[0].get("text", "")
        if r.get("isError"):
            raise RuntimeError(text)
        try:
            return json.loads(text)
        except Exception:
            return text

    def cmd(self, doc, command, params=None):
        return self.tool("run_command", {"document": doc, "command": command, "params": params or {}})



def resolve_doc(port: int, wireframe: str = "", eng=None) -> int:
    """The document holding the app's wireframe in the engine on `port`: the engine's own documentId (per-app engines),
    else the open document whose path/name matches `wireframe`, else open the file. Works for shared engines too."""
    eng = eng or Engine(port)
    try:
        h = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10))
        if h.get("documentId"):
            return int(h["documentId"])
    except Exception:
        pass
    want = Path(wireframe).name if wireframe else ""
    names = {Path(want).stem} if want else set()
    try:                                               # the app's documentName from the settings, matched by folder
        import host_config as _hc
        for a in (_hc._M.get("apps") or {}).values():
            if wireframe and a.get("directory") and str(Path(wireframe).resolve()).startswith(str(Path(a["directory"]).resolve()) + "/"):
                names.add(str(a.get("documentName") or ""))
    except Exception:
        pass
    try:
        for d in eng.tool("run_command", {"command": "doc.list", "params": {}}) or []:
            if want and (Path(str(d.get("path") or "")).name == want or str(d.get("name") or "") in names):
                return int(d["id"])
    except Exception:
        pass
    if wireframe and Path(wireframe).is_file():
        r = eng.tool("open_file", {"path": wireframe})
        did = r.get("document", r.get("id")) if isinstance(r, dict) else None
        if isinstance(did, dict):
            did = did.get("id")
        if did:
            return int(did)
        for d in eng.tool("run_command", {"command": "doc.list", "params": {}}) or []:
            if Path(str(d.get("path") or "")).name == want:
                return int(d["id"])
    raise RuntimeError(f"The wireframe {want or '(unknown)'} is not open in the engine on port {port}.")


def apply_draft(port: int, doc_hint: int, wireframe: str, draft: dict) -> dict:
    eng = Engine(port)
    doc = resolve_doc(port, wireframe, eng)
    # remove the previous scan's pages, keep everything else
    for p in eng.cmd(doc, "page.list") or []:
        if str(p.get("name", "")).startswith("Scan"):
            eng.cmd(doc, "page.delete", {"id": p["id"]})
    before = {int(p["id"]) for p in eng.cmd(doc, "page.list")}
    for nm in SCAN_PAGES:
        eng.cmd(doc, "page.add", {"name": nm})
    pages = {p["name"]: int(p["id"]) for p in eng.cmd(doc, "page.list") if p["id"] not in before}
    scr_pg, cmp_pg = pages[SCAN_PAGES[0]], pages[SCAN_PAGES[1]]

    eng.cmd(doc, "page.select", {"id": scr_pg})
    for i, s in enumerate(draft["screens"]):
        col, row = i % 4, i // 4
        fill = "#1e293b" if s["confidence"] == "high" else "#3b2f12"
        made = eng.cmd(doc, "frame.create", {"x": col * 460, "y": row * 900, "width": 390, "height": 844, "props": {"fill": fill}})
        eng.tool("set_properties", {"document": doc, "ids": [int(made["id"])], "props": {"name": f"{s['name']} · Unreviewed · {s['confidence']}"}})
    eng.cmd(doc, "page.select", {"id": cmp_pg})
    for i, c in enumerate(draft["components"]):
        col, row = i % 6, i // 6
        fill = {"high": "#1e293b", "medium": "#1e293b", "low": "#3b2f12"}[c["confidence"]]
        made = eng.cmd(doc, "frame.create", {"x": col * 260, "y": row * 150, "width": 220, "height": 110, "props": {"fill": fill}})
        eng.tool("set_properties", {"document": doc, "ids": [int(made["id"])], "props": {"name": f"{c['name']} · Unreviewed · {c['confidence']} · {c['uses']}×"}})
    eng.cmd(doc, "page.select", {"id": scr_pg})
    eng.tool("save_file", {"document": doc, "path": wireframe})
    return {"screensPage": scr_pg, "componentsPage": cmp_pg, "document": doc}


def _read(p: Path) -> str:
    try:
        return p.read_text("utf-8", errors="replace")
    except Exception:
        return ""


def detect_stack(folder: str) -> dict:
    """Phase 1: what stack is this app? Reads the build files, manifest and version catalog. Each fact cites its file."""
    root = Path(folder)
    fields, notes = {}, []

    def put(key, value, src):
        if value not in (None, "", []):
            fields[key] = {"value": value, "source": src}

    kt = list((root / "app" / "src" / "main").rglob("*.kt")) if (root / "app" / "src" / "main").is_dir() else []
    gradle = root / "app" / "build.gradle.kts"
    if not gradle.is_file():
        gradle = root / "app" / "build.gradle"
    gtext = _read(gradle)
    toml = _read(root / "gradle" / "libs.versions.toml")
    manifest = _read(root / "app" / "src" / "main" / "AndroidManifest.xml")
    wrapper = _read(root / "gradle" / "wrapper" / "gradle-wrapper.properties")

    if kt:
        put("language", "Kotlin", f"{len(kt)} .kt files")
    if (root / "app" / "src" / "main" / "res" / "layout").is_dir():
        put("ui", "XML layouts", "res/layout")
    if "compose = true" in gtext or "kotlin.compose" in gtext or "kotlin-compose" in gtext or 'compose' in toml.lower():
        put("ui", "Jetpack Compose", gradle.relative_to(root).as_posix())
    if "android.application" in gtext or "com.android.application" in toml or "android.application" in toml:
        put("platform", "Android", gradle.relative_to(root).as_posix())
    if "android.software.leanback" in manifest:
        put("device", "Android TV (leanback)", "app/src/main/AndroidManifest.xml")
    if "flutter" in gtext.lower() or (root / "pubspec.yaml").is_file():
        notes.append("Flutter or Dart markers found; not analysed by this scanner yet.")
    pkg = {}
    if (root / "package.json").is_file():
        try:
            pkg = json.loads(_read(root / "package.json") or "{}")
        except Exception:
            pkg = {}
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    if deps:
        def dv(n):
            return re.sub(r"^[^\d]*", "", str(deps.get(n) or ""))
        if "react-native" in deps:
            put("platform", "React Native" + (" (Expo)" if "expo" in deps else ""), "package.json")
            put("ui", "React Native components (JSX)", "package.json")
            put("reactNative", dv("react-native"), "package.json")
        elif "react" in deps:
            put("platform", "Web (React)", "package.json")
        if "expo" in deps:
            put("expoSdk", dv("expo"), "package.json")
        if "expo-router" in deps:
            put("navigation", "expo-router " + dv("expo-router") + " (file-based routes in app/)", "package.json")
        elif "@react-navigation/native" in deps:
            put("navigation", "React Navigation " + dv("@react-navigation/native"), "package.json")
        put("language", "TypeScript" if ("typescript" in deps or (root / "tsconfig.json").is_file()) else "JavaScript", "package.json")
        pm = "bun" if ((root / "bun.lockb").is_file() or (root / "bun.lock").is_file()) else ("yarn" if (root / "yarn.lock").is_file()
             else ("pnpm" if (root / "pnpm-lock.yaml").is_file() else "npm"))
        put("buildTool", f"{pm} (package.json)", "lockfile")
        if (pkg.get("engines") or {}).get("node"):
            put("nodeRequired", pkg["engines"]["node"], "package.json engines")
        if (root / "android").is_dir():
            notes.append("Native android/ project present (Expo prebuild): an Android SDK + JDK are needed to build an APK.")

    def tomlver(key):
        m = re.search(rf'^\s*{re.escape(key)}\s*=\s*"([^"]+)"', toml, re.M)
        return m.group(1) if m else ""
    if "buildTool" not in fields and wrapper:
        put("buildTool", "Gradle " + (re.search(r"gradle-([\d.]+)-", wrapper).group(1) if re.search(r"gradle-([\d.]+)-", wrapper) else "?"),
            "gradle/wrapper/gradle-wrapper.properties")
    if tomlver("agp"):
        put("androidGradlePlugin", tomlver("agp"), "gradle/libs.versions.toml")
    if tomlver("kotlin"):
        put("kotlin", tomlver("kotlin"), "gradle/libs.versions.toml")
    for label, key in (("compileSdk", "compileSdk"), ("targetSdk", "targetSdk"), ("minSdk", "minSdk")):
        m = re.search(rf"{key}\s*=\s*(\d+)", gtext)
        if m:
            put(label, int(m.group(1)), gradle.relative_to(root).as_posix())
    m = re.search(r'applicationId\s*=\s*"([^"]+)"', gtext)
    if m:
        put("applicationId", m.group(1), gradle.relative_to(root).as_posix())
    m = re.search(r'versionName\s*=\s*"([^"]+)"', gtext)
    if m:
        put("versionName", m.group(1), gradle.relative_to(root).as_posix())

    libs = []
    known = {"media3": "Media3 (ExoPlayer)", "okhttp": "OkHttp", "room": "Room", "retrofit": "Retrofit", "coil": "Coil",
             "hilt": "Hilt", "navigation": "Navigation", "lifecycle": "Lifecycle", "activity": "Activity Compose",
             "material3": "Material 3", "jellyfin": "FFmpeg decoder (Jellyfin)"}
    for line in toml.splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        for k, label in known.items():
            if k in line.lower() and label not in libs and "name" in line:
                libs.append(label)
    if libs:
        put("libraries", libs, "gradle/libs.versions.toml")

    activities = []
    for m in re.finditer(r'<activity[^>]*android:name="([^"]+)"(.*?)</activity>', manifest, re.S):
        if "LAUNCHER" in m.group(2):
            activities.append(m.group(1) + " (launcher)")
        else:
            activities.append(m.group(1))
    if activities:
        put("activities", activities, "app/src/main/AndroidManifest.xml")

    compat = toolchain_compat(fields, root)
    fields_list = [{"key": k, **v} for k, v in fields.items()]
    return {"app": root.name, "generatedAt": int(time.time() * 1000), "fields": fields_list, "notes": notes, "compat": compat,
            "confidence": "high" if {"language", "platform", "buildTool"} <= set(fields) else "low",
            "stack": "react-native" if "React Native" in str((fields.get("platform") or {}).get("value", "")) else
                     ("compose" if (fields.get("ui") or {}).get("value") == "Jetpack Compose" else "unknown")}


def _version_key(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _cmd_version(cmd: list) -> str:
    import subprocess
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15).stdout.strip().splitlines()[0]
    except Exception:
        return ""


# Node versions each Expo SDK needs (from Expo's release notes); used when package.json has no "engines".
_EXPO_NODE_MIN = {54: "20.19.4", 53: "20.18.0", 52: "18.18.0", 51: "18.18.0"}


def toolchain_compat(fields: dict, root: Path | None = None) -> list:
    """What this server has installed, compared with the app's stack. Each missing piece carries an `install` action id
    the Studio can run (see repo_import.INSTALL_ACTIONS)."""
    out = []
    if root is not None and "buildTool" in fields and "package.json" in str(fields["buildTool"]["value"]):
        pm = str(fields["buildTool"]["value"]).split()[0]
        node = _cmd_version(["node", "-v"]).lstrip("v")
        need = ""
        if "nodeRequired" in fields:
            need = re.sub(r"^[^\d]*", "", str(fields["nodeRequired"]["value"]))
        elif "expoSdk" in fields:
            need = _EXPO_NODE_MIN.get(int((re.findall(r"\d+", str(fields["expoSdk"]["value"])) or [0])[0]), "")
        ok = bool(node) and (not need or _version_key(node) >= _version_key(need))
        out.append({"item": "Node.js", "current": node or "not installed", "required": need or "any", "installedHere": ok,
                    "higherAvailable": [], "install": None if ok else "node",
                    "note": ("OK." if ok else f"This app needs Node {need}+ (installed: {node or 'none'}). Install a newer Node to build/run it.")})
        pmv = _cmd_version([pm, "--version"])
        out.append({"item": pm, "current": pmv or "not installed", "installedHere": bool(pmv), "higherAvailable": [],
                    "install": None if pmv else f"pm-{pm}", "note": "OK." if pmv else f"{pm} is not installed here."})
        nm = (root / "node_modules").is_dir() and any((root / "node_modules").iterdir())
        out.append({"item": "Dependencies (node_modules)", "current": "installed" if nm else "missing", "installedHere": nm,
                    "higherAvailable": [], "install": None if nm else "deps",
                    "note": "Installed." if nm else f"Run `{pm} install` in the app folder (the scanner itself only reads code)."})
        return out
    out = []
    home = Path.home()
    gradle_dists = sorted((home / ".gradle" / "wrapper" / "dists").glob("gradle-*-bin"))
    gradle_vs = [re.sub(r"^gradle-|-bin$", "", d.name) for d in gradle_dists]
    sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or __import__("host_config")._S.get("androidSdk") or str(Path.home() / "Android" / "Sdk"))
    platforms = sorted((int(p.name.split("-")[1]) for p in (sdk / "platforms").glob("android-*") if p.name.split("-")[1].isdigit()), reverse=True)
    if "buildTool" in fields:
        cur = re.sub(r"^Gradle\s*", "", str(fields["buildTool"]["value"]))
        newer = [v for v in gradle_vs if _version_key(v) > _version_key(cur)]
        out.append({"item": "Gradle", "current": cur, "installedHere": cur in gradle_vs,
                    "higherAvailable": newer, "note": (f"Newer Gradle installed here: {', '.join(newer)}. Upgrade the wrapper only after checking the Android Gradle Plugin supports it."
                                                      if newer else "No newer Gradle installed here.")})
    for key in ("compileSdk", "targetSdk"):
        if key in fields:
            cur = int(fields[key]["value"])
            newer = [p for p in platforms if p > cur]
            out.append({"item": key, "current": cur, "installedHere": cur in platforms,
                        "higherAvailable": newer, "note": (f"Android SDK {', '.join(map(str, newer))} installed here. Raising {key} needs checking the code for behaviour changes." if newer else f"No higher Android SDK installed here than {cur}.")})
    if "androidGradlePlugin" in fields or "kotlin" in fields:
        out.append({"item": "Android Gradle Plugin / Kotlin", "current": f"AGP {fields.get('androidGradlePlugin', {}).get('value', '?')}, Kotlin {fields.get('kotlin', {}).get('value', '?')}",
                    "installedHere": None, "higherAvailable": [], "note": "Not checked against higher releases: the scanner can't see those versions offline yet."})
    return out


# ---------------------------------------------------------------------------------------------------
# Drawn wireframes: a spec ({"screens": [...], "components": [...]}, see wireframes/scan-wireframe.json)
# describes each screen's real layout as nested frames, rects, ellipses and text. apply_spec draws it.
# ---------------------------------------------------------------------------------------------------
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")   # #RRGGBB or #RRGGBBAA


def _col(v, default=None):
    return v if isinstance(v, str) and _HEX.match(v) else default


def _fit_text(text: str, font: float, width) -> str:
    text = str(text).replace("\n", " ")
    if not width:
        return text[:200]
    cap = max(3, int(float(width) / (font * 0.56)) + 2)
    return text if len(text) <= cap else text[:cap - 1].rstrip() + "…"


def _spec_texts(node):
    out = []
    def walk(n):
        for ch in n.get("children") or []:
            if ch.get("type") == "text":
                out.append(ch)
            elif ch.get("type") == "frame":
                walk(ch)
    walk(node)
    return out


def apply_instance_overrides(eng, doc, inst_id: int, spec_node: dict) -> int:
    """Give an instance this use's own labels and colours (as overrides), keeping its link to the main component:
    texts are matched in reading order, and the instance's background takes this use's fill and border."""
    tree = eng.tool("get_node", {"document": doc, "id": inst_id, "depth": 8, "fields": ["name", "type", "characters"]})
    inst_texts = []
    def walk(n):
        for ch in n.get("children") or []:
            if ch.get("type") == "TEXT":
                inst_texts.append(ch)
            else:
                walk(ch)
    walk(tree)
    sp_texts = _spec_texts(spec_node)
    if len(sp_texts) != len(inst_texts):
        return -1                      # this use is laid out differently from the main component: caller draws it as-is
    n_set = 0
    for sp, it in zip(sp_texts, inst_texts):
        props = {}
        want = str(sp.get("text") or "")
        if want and want != (it.get("characters") or ""):
            props["characters"] = want[:200]
        if _col(sp.get("color")):
            props["fill"] = sp["color"]
        if props:
            try:
                eng.tool("set_properties", {"document": doc, "ids": [int(it["id"])], "props": props}); n_set += 1
            except Exception:
                pass
    inner = (tree.get("children") or [None])[0]
    if inner and inner.get("type") != "TEXT":
        props = {"fill": spec_node["fill"] if _col(spec_node.get("fill")) else "none",
                 "stroke": spec_node["stroke"] if _col(spec_node.get("stroke")) else "none"}
        if _col(spec_node.get("stroke")):
            props["strokeWeight"] = 1
        if props:
            try:
                eng.tool("set_properties", {"document": doc, "ids": [int(inner["id"])], "props": props}); n_set += 1
            except Exception:
                pass
    return n_set


def _draw_node(eng, doc, node, parent, stats, mains=None):
    t = str(node.get("type") or "frame")
    x, y = float(node.get("x") or 0), float(node.get("y") or 0)
    w, h = max(1.0, float(node.get("w") or 1)), max(1.0, float(node.get("h") or 1))
    name = str(node.get("name") or t)[:120]
    key = name.split(" · ")[0]
    if t == "frame" and mains and key in mains:
        # a known component: place a live INSTANCE of its main component, so it can be selected and edited like a component
        inst = eng.cmd(doc, "instance.create", {"component": mains[key], "x": x, "y": y, "parent": parent})
        iid = int(inst["id"])
        try:
            eng.tool("set_properties", {"document": doc, "ids": [iid], "props": {"name": name, "width": w, "height": h}})
        except Exception:
            eng.tool("set_properties", {"document": doc, "ids": [iid], "props": {"name": name}})
        try:   # a resized instance: its inner layer follows, or the label is clipped
            itree = eng.tool("get_node", {"document": doc, "id": iid, "depth": 1, "fields": ["type"]})
            inner0 = (itree.get("children") or [None])[0]
            if inner0 and inner0.get("type") != "TEXT":
                eng.tool("set_properties", {"document": doc, "ids": [int(inner0["id"])], "props": {"width": w, "height": h}})
        except Exception:
            pass
        stats["instances"] = stats.get("instances", 0) + 1
        stats["nodes"] += 1
        try:
            n_ov = apply_instance_overrides(eng, doc, iid, node)
        except Exception as exc:
            n_ov = 0
            stats["errors"].append(f"overrides {name}: {str(exc)[:100]}")
        if n_ov >= 0:
            stats["overrides"] = stats.get("overrides", 0) + n_ov
            return
        eng.cmd(doc, "edit.delete", {"ids": [iid]})          # different layout: draw this use as-is below
        stats["instances"] -= 1
        stats["nodes"] -= 1
        stats["asDrawn"] = stats.get("asDrawn", 0) + 1
        mains = None
    if t == "image":
        # an icon or picture cut from the screenshot (deep scan); falls back to a plain box if it can't be placed
        try:
            eng.cmd(doc, "image.place", {"path": node["path"], "x": x, "y": y, "width": w, "height": h,
                                         "parent": parent, "name": name})
            stats["nodes"] += 1
            stats["images"] = stats.get("images", 0) + 1
            return
        except Exception as exc:
            stats["errors"].append(f"image {name}: {str(exc)[:100]}")
            t = "rect"
    if t == "text":
        font = float(node.get("fontSize") or 12)
        props = {"fill": _col(node.get("color"), "#F1F5F9"), "fontSize": font}
        if node.get("bold"):
            props["fontWeight"] = 700
        text = str(node.get("text") or name).replace("\n", " ")[:400]
        if node.get("ellipsis") and node.get("w"):
            # the app cuts this text with "…": keep its width and let the engine truncate
            props.update({"textAutoResize": "truncate", "width": float(node["w"]), "height": float(node.get("h") or font * 1.3)})
            if node.get("multiline"):
                props["maxLines"] = max(1, round(float(node.get("h") or 0) / max(1.0, font * 1.3)))
        elif node.get("multiline") and node.get("w"):
            # wraps like the app: fixed width, height grows with the lines
            props.update({"textAutoResize": "height", "width": float(node["w"])})
        elif node.get("align") in ("center", "right") and node.get("w"):
            # centred / right-aligned text keeps the app's box so the alignment has room to work
            props.update({"textAutoResize": "height", "width": float(node["w"])})
        else:
            # one line: hug the text (the drawing font can be a little wider than the browser's)
            props["textAutoResize"] = "widthAndHeight"
        if node.get("align") in ("center", "right"):
            props["textAlign"] = node["align"]
        eng.cmd(doc, "node.create", {"type": "text", "name": name, "text": text,
                                     "x": x, "y": y, "parent": parent, "props": props, "select": False})
        stats["nodes"] += 1
        return
    props = {}
    if _col(node.get("fill")):
        props["fill"] = node["fill"]
    elif t == "frame":
        props["fill"] = "none"
    if _col(node.get("stroke")):
        props["stroke"] = node["stroke"]; props["strokeWeight"] = 1
        sides = node.get("strokeSides")
        if isinstance(sides, list) and len(sides) == 4:
            for nm_, v in zip(("strokeTopWeight", "strokeRightWeight", "strokeBottomWeight", "strokeLeftWeight"), sides):
                props[nm_] = float(v)
    if node.get("radius"):
        props["cornerRadius"] = float(node["radius"])
    if t == "frame":
        props["clip"] = True
    kind = {"frame": "frame", "rect": "rectangle", "ellipse": "ellipse"}.get(t, "rectangle")
    made = eng.cmd(doc, "node.create", {"type": kind, "name": name, "x": x, "y": y, "width": w, "height": h,
                                        "parent": parent, "props": props, "select": False})
    stats["nodes"] += 1
    if t == "frame":
        for ch in node.get("children") or []:
            try:
                _draw_node(eng, doc, ch, int(made["id"]), stats, mains)
            except Exception as exc:
                stats["errors"].append(f"{name} > {ch.get('name')}: {str(exc)[:120]}")


def _draw_top(eng, doc, item, x, y, stats, suffix, mains=None, is_component=False):
    w, h = float(item.get("width") or 1280), float(item.get("height") or 720)
    # a component's outer frame stays transparent (its look is its inner layers); a screen gets its background
    fill = "none" if is_component else _col(item.get("fill"), "#06080D")
    made = eng.cmd(doc, "node.create", {"type": "frame", "name": f"{item['name']} · Unreviewed · {item.get('confidence', 'low')}{suffix}",
                                        "x": x, "y": y, "width": w, "height": h,
                                        "props": {"fill": fill, "clip": True}, "select": False})
    stats["nodes"] += 1
    for ch in item.get("children") or []:
        try:
            _draw_node(eng, doc, ch, int(made["id"]), stats, mains)
        except Exception as exc:
            stats["errors"].append(f"{item['name']} > {ch.get('name')}: {str(exc)[:120]}")
    return w, h, int(made["id"])


def apply_spec(port: int, wireframe: str, spec: dict, uses: dict, progress=None, page_suffix: str = "") -> dict:
    """Draw a wireframe spec into the app's document: 'Scan · Screens' and 'Scan · Components' pages (replaced each run)."""
    say = progress or (lambda *_: None)
    eng = Engine(port)
    doc = resolve_doc(port, wireframe, eng)
    names = [n + page_suffix for n in SCAN_PAGES]          # e.g. "Scan · Screens · Samsung Galaxy S25"
    for p in eng.cmd(doc, "page.list") or []:
        if str(p.get("name", "")) in names:                 # replace only this device's pages
            eng.cmd(doc, "page.delete", {"id": p["id"]})
    before = {int(p["id"]) for p in eng.cmd(doc, "page.list")}
    for nm in names:
        eng.cmd(doc, "page.add", {"name": nm})
    pages = {p["name"]: int(p["id"]) for p in eng.cmd(doc, "page.list") if p["id"] not in before}
    scr_pg, cmp_pg = pages[names[0]], pages[names[1]]
    stats = {"nodes": 0, "errors": [], "instances": 0}
    mains = {}

    eng.cmd(doc, "page.select", {"id": cmp_pg})
    comps = spec.get("components") or []
    x = y = row_h = 0.0
    for i, c in enumerate(comps):
        if i % 8 == 0:
            say("components", f"Drawing component {i + 1} of {len(comps)}")
        w = float(c.get("width") or 200)
        if x and x + w > 2600:
            x, y, row_h = 0.0, y + row_h + 60, 0.0
        n = uses.get(c["name"])
        _, h, fid = _draw_top(eng, doc, c, x, y, stats, f" · {n}×" if n is not None else "", is_component=True)
        try:
            mid = eng.cmd(doc, "component.create", {"ids": [fid]})
            mains[c["name"]] = int(mid.get("id") or fid)
        except Exception as exc:
            stats["errors"].append(f"component {c['name']}: {str(exc)[:120]}")
        x += w + 60
        row_h = max(row_h, h)

    eng.cmd(doc, "page.select", {"id": scr_pg})
    screens = spec.get("screens") or []
    for i, s_ in enumerate(screens):
        say("screens", f"Drawing screen {i + 1} of {len(screens)}: {s_['name']}")
        _draw_top(eng, doc, s_, (i % 3) * 1400, (i // 3) * 840, stats, "", mains)

    # prototype links from the spec ("links": [{"from": layer name (prefix match), "to": screen name}])
    links = spec.get("links") or []
    stats["links"] = 0
    if links:
        say("screens", f"Linking {len(links)} kinds of control to their screens")
        tree = eng.tool("get_node", {"document": doc, "id": scr_pg, "depth": 12, "fields": ["name", "type"]})
        tops = {}
        for top in tree.get("children") or []:
            tops[str(top.get("name") or "").split(" · Unreviewed")[0]] = int(top["id"])
        flat = []
        def walk(n):
            for ch in n.get("children") or []:
                flat.append(ch)
                if ch.get("type") != "INSTANCE":        # links go on the instance itself, not on its insides
                    walk(ch)
        top_of = {}
        for top in tree.get("children") or []:
            mark = len(flat)
            walk(top)
            for nd2 in flat[mark:]:
                top_of[int(nd2["id"])] = int(top["id"])
        for ln in links:
            act_type = ln.get("action") or "navigate"          # navigate | openOverlay | closeOverlay | back
            self_link = ln.get("to") == "@self"                 # acts on its own screen: Play shows click feedback
            dest = tops.get(ln.get("to")) if (ln.get("to") and not self_link) else None
            if act_type in ("navigate", "openOverlay") and not dest and not self_link:
                stats["errors"].append(f"link to unknown screen {ln.get('to')}")
                continue
            for nd in flat:
                nm = str(nd.get("name") or "")
                if nm == ln["from"] or nm.startswith(ln["from"] + " ·") or nm.startswith(ln["from"] + " ("):
                    try:
                        action = {"type": act_type}
                        if self_link:
                            action["dest"] = top_of.get(int(nd["id"]))
                        elif dest:
                            action["dest"] = dest
                        eng.cmd(doc, "proto.interaction.add", {"id": int(nd["id"]), "trigger": {"type": "onClick"}, "action": action})
                        stats["links"] += 1
                    except Exception as exc:
                        stats["errors"].append(f"link {nm[:40]}: {str(exc)[:100]}")

    eng.cmd(doc, "page.select", {"id": scr_pg})
    say("saving", "Saving the wireframe")
    eng.tool("save_file", {"document": doc, "path": wireframe})
    return {"screensPage": scr_pg, "componentsPage": cmp_pg, "document": doc, "nodes": stats["nodes"], "instances": stats["instances"], "mains": len(mains), "links": stats.get("links", 0), "errors": stats["errors"][:20]}
