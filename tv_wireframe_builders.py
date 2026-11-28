#!/usr/bin/env python3
"""
Authentic 16:9 Android TV / Shield TV & Adaptive Mobile Wireframe Builders for:
  1. Hextech Shield TV (`hextech-shield-tv`, /root/hextech-shield-tv, :8451 / MCP :8811)
     Derived 100% from declared Jetpack Compose styles & data in:
       - AppTheme.kt (HextechThemePalette & AlucardThemePalette)
       - DeviceAdaptation.kt
       - MainActivity.kt (Top Header, CategorySidebarRow, ChannelListRow, DockedMiniTheaterBar,
         FullscreenPlayerScreen, QuickChannelDrawer, NetDiagnosticsModal, AppUpdateModal)
       - SportsArenaViews.kt (SportsArenaSchedulePane & horizontal SportsArenaMatchupSlate + inline drawer)
       - MediaLibraryViews.kt + assets/initial_library.json (DriveMediaBrowserPane 188dp sidebar +
         GridCells.Fixed(5) portrait MediaLibraryTileCard & Cinema Noir MediaTitleDetailsView)
       - TorrentLeechViews.kt (TorrentLeechHubView VIP Browse Table & Transfer Queue)
  2. Hextech Stream (`hextech_android`, /root/projects/hextech_android + /root/hextech_tv/web, :8454 / MCP :8814)
     Matches 1:1 with activity_main.xml (#pinContainer, #errorContainer), ServerConfigDialog.kt,
     web/index.html (Runeterra Hub & Drogon Split Browser) & web/arena.html (Hextech Arena).

Responsive Layer Naming Convention (supported by apply_viewport_across_all_pages):
  - `tv-left-sidebar-lib*`: 188px on >=1120px, 172px on 720..1119px, hidden on <720px
  - `tv-left-sidebar*`: 244px on >=1120px, 204px on 720..1119px, hidden on <720px
  - `tv-col-4plus*`: visible on >=900px (5-col poster grid), hidden on <900px
  - `tv-col-3*`: visible on >=720px (3-col landscape), hidden on <720px (2-col mobile portrait)
  - `tv-desktop-only*`: visible on >=720px, hidden on <720px
  - `tv-mobile-only*` : hidden on >=720px, visible on <720px
  - `tv-poster-row*`: horizontal multi-column row across all viewports
  - `tv-cards-row*`: horizontal on >=720px, vertical stack on <720px
"""
from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path

FIGCRAFT_CLI = "/usr/local/bin/figcraft-cli"
PUBLIC_DIR = Path("/root/output/figcraft")


def n_frame(alias: str | None, name: str, parent_ref, width: int = 200, height: int = 48,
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


def n_text(alias: str | None, text: str, parent_ref, props: dict, name: str | None = None) -> dict:
    clean = str(text).replace("⧉", "◆")
    cmd: dict = {
        "command": "node.create",
        "params": {
            "type": "text",
            "name": name or clean[:42],
            "text": clean,
            "parent": parent_ref,
            "props": props,
        },
    }
    if alias:
        cmd["as"] = alias
    return cmd


def tv_pill(alias: str | None, parent_ref, label: str, fill: str, stroke: str, text_color: str,
            font_size: float = 11.5, pad_v: int = 7, pad_h: int = 12, radius: int = 10,
            stroke_w: float = 1.0, extra_props: dict | None = None, name: str | None = None) -> list[dict]:
    aid = alias or f"_pill_{abs(hash(( str(parent_ref), label, fill ))) % 10_000_000}"
    p = {
        "fill": fill,
        "stroke": stroke,
        "strokeWeight": stroke_w,
        "cornerRadius": radius,
        "layout": "horizontal",
        "padding": [pad_v, pad_h, pad_v, pad_h],
        "gap": 6,
        "mainAlign": "center",
        "crossAlign": "center",
        "sizingH": "hug",
        "sizingV": "hug",
    }
    if extra_props:
        p.update(extra_props)
    return [
        n_frame(aid, name or f"Pill · {label[:28]}", parent_ref, width=96, height=32, props=p),
        n_text(None, label, {"$ref": aid}, {"fontSize": font_size, "fontStyle": "Bold", "fill": text_color}),
    ]


# ============================================================================
# HEXTECH SHIELD TV — 100% Code-Declared Compose Styles (AppTheme.kt,
# MainActivity.kt, SportsArenaViews.kt, MediaLibraryViews.kt, TorrentLeechViews.kt)
# ============================================================================

HEXTECH_PAL = {
    "bgDeep": "#06080D",
    "bgPanel": "#0B0F17",
    "surfaceElevated": "#0F141F",
    "bgCard": "#141B29",
    "bgFocused": "#1A2334",
    "bgSelected": "#0F2226",
    "accentPrimary": "#14B8A6",
    "accentCyan": "#22D3EE",
    "accentSecondary": "#F59E0B",
    "headerBorder": "#232F46",
    "cardBorder": "#232F46",
    "segmentedBg": "#06080D",
    "textPrimary": "#F1F5F9",
    "textSecondary": "#94A3B8",
    "textMuted": "#64748B",
    "liveGreen": "#22C55E",
}

ALUCARD_PAL = {
    "bgDeep": "#07060B",
    "bgPanel": "#0C0A14",
    "surfaceElevated": "#120F1D",
    "bgCard": "#171422",
    "bgFocused": "#2D2318",
    "bgSelected": "#221B15",
    "accentPrimary": "#E8C55A",
    "accentCyan": "#FEF08A",
    "accentSecondary": "#D97706",
    "headerBorder": "#8C6D32",
    "cardBorder": "#2A2333",
    "segmentedBg": "#08060C",
    "textPrimary": "#FAF6EE",
    "textSecondary": "#C4B9A5",
    "textMuted": "#877C6A",
    "liveGreen": "#22C55E",
}


def shield_top_console_bar(
    prefix: str,
    parent_ref,
    is_alucard: bool = False,
    drive_active: bool = False,
    now_playing: str | None = "NBA TV",
    clock_text: str = "12:52 PM",
    search_active_query: str | None = None,
) -> list[dict]:
    """
    Matches BOTH responsive branches of Top Broadcast Console Header in MainActivity.kt:
      - Wide (>=840dp, lines 1942–2220): `tv-wide-header` ([HEXTECH ⇄] [📺|📖] [● NowPlaying | ✕] ... [Search] [Refresh] [Update] | Clock)
      - Compact (<840dp, lines 1797–1940): `tv-compact-header` ([HEXTECH ⇄] [📺|📖] ... [🔍] [↻] [⬇])
    """
    pal = ALUCARD_PAL if is_alucard else HEXTECH_PAL
    accent = pal["accentPrimary"]
    cyan = pal["accentCyan"]
    brand_txt = "✦  ALUCARD   ⇄" if is_alucard else "⬡  HEXTECH   ⇄"
    brand_compact = "✦ ALUCARD ⇄" if is_alucard else "⬡ HEXTECH ⇄"
    hdr_id = f"{prefix}_top_bar"
    left_id = f"{prefix}_top_left"
    seg_id = f"{prefix}_mode_seg"
    right_id = f"{prefix}_top_right"

    chdr_id = f"{prefix}_ctop_bar"
    cleft_id = f"{prefix}_ctop_left"
    cseg_id = f"{prefix}_cmode_seg"
    cright_id = f"{prefix}_ctop_right"

    cmds: list[dict] = [
        # 1. Wide Broadcast Console Header (visible when width >= 840dp)
        n_frame(hdr_id, "tv-wide-header · Top Broadcast Console Header", parent_ref, width=1600, height=56, props={
            "fill": pal["bgPanel"],
            "stroke": pal["headerBorder"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [10, 24, 10, 24],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(left_id, "Header Left Cluster", {"$ref": hdr_id}, width=680, height=36, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 12,
            "crossAlign": "center",
            "sizingH": "hug",
            "sizingV": "hug",
        }),
        *tv_pill(
            f"{prefix}_btn_provider", {"$ref": left_id}, brand_txt,
            fill=pal["surfaceElevated"], stroke=accent, text_color=pal["textPrimary"],
            font_size=12.5, pad_v=7, pad_h=14, radius=12, stroke_w=1.2,
            name="BrandProviderSwitchButton",
        ),
        n_frame(seg_id, "SegmentedModeIcons", {"$ref": left_id}, width=88, height=36, props={
            "fill": pal["segmentedBg"],
            "stroke": pal["cardBorder"],
            "strokeWeight": 1,
            "cornerRadius": 12,
            "layout": "horizontal",
            "padding": [3, 3, 3, 3],
            "gap": 4,
            "crossAlign": "center",
            "sizingH": "hug",
            "sizingV": "hug",
        }),
        *tv_pill(
            f"{prefix}_tab_livetv", {"$ref": seg_id}, "📺",
            fill=pal["bgSelected"] if not drive_active else "none",
            stroke=accent if not drive_active else "none",
            text_color=cyan if not drive_active else pal["textSecondary"],
            font_size=12.5, pad_v=5, pad_h=10, radius=9, stroke_w=1.2 if not drive_active else 0,
            name="HeaderModeIconTab · Live TV",
        ),
        *tv_pill(
            f"{prefix}_tab_drive", {"$ref": seg_id}, "📖",
            fill=pal["bgSelected"] if drive_active else "none",
            stroke=accent if drive_active else "none",
            text_color=cyan if drive_active else pal["textSecondary"],
            font_size=12.5, pad_v=5, pad_h=10, radius=9, stroke_w=1.2 if drive_active else 0,
            name="HeaderModeIconTab · Media Library",
        ),
    ]

    if now_playing:
        np_wrap = f"{prefix}_np_wrap"
        cmds.extend([
            n_frame(np_wrap, "tv-desktop-only · NowPlayingHeaderPill", {"$ref": left_id}, width=240, height=32, props={
                "fill": "none",
                "layout": "horizontal",
                "gap": 6,
                "crossAlign": "center",
                "sizingH": "hug",
                "sizingV": "hug",
            }),
            *tv_pill(
                f"{prefix}_hdr_np_resume", {"$ref": np_wrap}, f"●  {now_playing}",
                fill=pal["segmentedBg"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
                font_size=11.5, pad_v=6, pad_h=12, radius=999, stroke_w=1.0,
                name="NowPlayingHeaderPill · Resume",
            ),
            *tv_pill(
                f"{prefix}_hdr_np_stop", {"$ref": np_wrap}, "✕",
                fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textSecondary"],
                font_size=11, pad_v=6, pad_h=9, radius=999,
                name="NowPlayingHeaderPill · Stop",
            ),
        ])

    cmds.append(n_frame(right_id, "Header Right Actions", {"$ref": hdr_id}, width=460, height=36, props={
        "fill": "none",
        "layout": "horizontal",
        "gap": 8,
        "crossAlign": "center",
        "sizingH": "hug",
        "sizingV": "hug",
    }))

    if search_active_query is not None:
        cmds.extend(tv_pill(
            f"{prefix}_btn_search", {"$ref": right_id}, f"🔍 {search_active_query}  ✕",
            fill=pal["bgSelected"], stroke=accent, text_color=pal["textPrimary"],
            font_size=11.5, pad_v=7, pad_h=13, radius=11, stroke_w=1.2,
            name="tv-desktop-only · TvActionButton Search Active",
        ))
    else:
        cmds.extend(tv_pill(
            f"{prefix}_btn_search", {"$ref": right_id}, "🔍 Search",
            fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
            font_size=11.5, pad_v=7, pad_h=13, radius=11,
            name="tv-desktop-only · TvActionButton Search",
        ))

    cmds.extend([
        *tv_pill(
            f"{prefix}_btn_refresh", {"$ref": right_id}, "↻ Refresh",
            fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
            font_size=11.5, pad_v=7, pad_h=13, radius=11,
            name="tv-desktop-only · TvActionButton Refresh",
        ),
        *tv_pill(
            f"{prefix}_btn_update", {"$ref": right_id}, "Update",
            fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
            font_size=11.5, pad_v=7, pad_h=13, radius=11,
            name="TvActionButton · Update",
        ),
        n_frame(f"{prefix}_clk_div", "tv-desktop-only · Divider", {"$ref": right_id}, width=1, height=22, props={
            "fill": pal["cardBorder"], "sizingH": "fixed", "sizingV": "fixed",
        }),
        n_text(None, clock_text, {"$ref": right_id}, {
            "fontSize": 13, "fontStyle": "Bold", "fill": pal["textSecondary"],
        }, name="tv-desktop-only · Header Clock"),

        # 2. Compact Mobile / Portrait Header (MainActivity.kt lines 1798–1904: visible when width < 840dp)
        n_frame(chdr_id, "tv-compact-header · Compact Mobile Header", parent_ref, width=390, height=52, props={
            "visible": False,
            "fill": pal["bgPanel"],
            "stroke": pal["headerBorder"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [8, 12, 8, 12],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(cleft_id, "Compact Header Left", {"$ref": chdr_id}, width=200, height=34, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(
            f"{prefix}_c_btn_provider", {"$ref": cleft_id}, brand_compact,
            fill=pal["surfaceElevated"], stroke=accent, text_color=pal["textPrimary"],
            font_size=11.5, pad_v=6, pad_h=10, radius=11, stroke_w=1.2,
            name="BrandProviderSwitch · Compact",
        ),
        n_frame(cseg_id, "Compact SegmentedModeIcons", {"$ref": cleft_id}, width=78, height=34, props={
            "fill": pal["segmentedBg"], "stroke": pal["cardBorder"], "strokeWeight": 1, "cornerRadius": 11,
            "layout": "horizontal", "padding": [3, 3, 3, 3], "gap": 3, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(
            f"{prefix}_c_tab_livetv", {"$ref": cseg_id}, "📺",
            fill=pal["bgSelected"] if not drive_active else "none",
            stroke=accent if not drive_active else "none",
            text_color=cyan if not drive_active else pal["textSecondary"],
            font_size=11.5, pad_v=4, pad_h=8, radius=8, stroke_w=1 if not drive_active else 0,
            name="CompactTab · Live TV",
        ),
        *tv_pill(
            f"{prefix}_c_tab_drive", {"$ref": cseg_id}, "📖",
            fill=pal["bgSelected"] if drive_active else "none",
            stroke=accent if drive_active else "none",
            text_color=cyan if drive_active else pal["textSecondary"],
            font_size=11.5, pad_v=4, pad_h=8, radius=8, stroke_w=1 if drive_active else 0,
            name="CompactTab · Media Library",
        ),
        n_frame(cright_id, "Compact Icon-Only Actions", {"$ref": chdr_id}, width=116, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": cright_id}, "🔍", pal["surfaceElevated"], pal["cardBorder"], pal["textPrimary"], font_size=11.5, pad_v=6, pad_h=9, radius=10),
        *tv_pill(None, {"$ref": cright_id}, "↻", pal["surfaceElevated"], pal["cardBorder"], pal["textPrimary"], font_size=11.5, pad_v=6, pad_h=9, radius=10),
        *tv_pill(f"{prefix}_c_btn_update", {"$ref": cright_id}, "⬇", pal["surfaceElevated"], pal["cardBorder"], pal["textPrimary"], font_size=11.5, pad_v=6, pad_h=9, radius=10, name="CompactBtn · Update"),
    ])
    return cmds


def shield_mobile_library_pills(prefix: str, parent_ref, active_key: str = "all") -> list[dict]:
    """
    Matches MediaLibraryViews.kt lines 718–763 (`if (deviceLayout.useCompactSidebar)`):
    Horizontal LazyRow of RoundedCornerShape(9.dp) Library Section Pills shown on <700dp width!
    """
    mid = f"{prefix}_mob_lib_strip"
    pills = [
        ("all", "All Media"),
        ("continue", "Continue  2"),
        ("movies", "Movies"),
        ("shows", "TV Shows"),
    ]
    if active_key == "anime":
        pills = [("all", "All Media"), ("anime", "Anime"), ("movies", "Movies"), ("shows", "TV Shows")]
    elif active_key == "tl":
        pills = [("all", "All Media"), ("tl", "TorrentLeech  2"), ("movies", "Movies")]
    cmds = [
        n_frame(mid, "tv-mobile-only · Mobile Library Section Pills", parent_ref, width=390, height=44, props={
            "visible": False,
            "fill": "#06080D",
            "layout": "horizontal",
            "padding": [8, 8, 2, 8],
            "gap": 6,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
    ]
    for k, lbl in pills:
        sel = k == active_key
        cmds.extend(tv_pill(
            None, {"$ref": mid}, lbl,
            fill="#0F2226" if sel else "#0B0F17",
            stroke="#14B8A6" if sel else "#1E293B",
            text_color="#F1F5F9" if sel else "#94A3B8",
            font_size=11.5, pad_v=6, pad_h=10, radius=9, stroke_w=1.5 if sel else 1.0,
        ))
    return cmds


def shield_mobile_compact_strip(prefix: str, parent_ref, chips: list[str], active_idx: int = 1) -> list[dict]:
    """Matches Mobile Category Chip Strip in MainActivity.kt / MediaLibraryViews.kt (visible <720dp)."""
    mid = f"{prefix}_mob_strip"
    cmds = [
        n_frame(mid, "tv-mobile-only · Mobile Category Strip", parent_ref, width=390, height=44, props={
            "visible": False,
            "fill": "#0B0F17",
            "stroke": "#232F46",
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [7, 12, 7, 12],
            "gap": 6,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": mid}, "☰ All", "#0F2226", "#14B8A6", "#22D3EE", font_size=11, pad_v=5, pad_h=10, radius=8),
    ]
    for i, ch in enumerate(chips[:3]):
        act = i == active_idx
        cmds.extend(tv_pill(
            None, {"$ref": mid}, ch,
            fill="#0F2226" if act else "#141B29",
            stroke="#14B8A6" if act else "#232F46",
            text_color="#F1F5F9" if act else "#94A3B8",
            font_size=10.5, pad_v=5, pad_h=9, radius=8,
        ))
    return cmds


def shield_category_sidebar(
    prefix: str,
    parent_ref,
    heading_left: str,
    heading_right: str,
    categories: list[tuple[str, str, bool, str | None]],
    footer_left: str | None = None,
    footer_right: str | None = None,
    accent: str = "#14B8A6",
    is_alucard: bool = False,
) -> list[dict]:
    """
    Matches MainActivity.kt CategorySidebarRow (lines 3421–3492):
    244dp width, BgPanel (#0B0F17), 10dp row cornerRadius, 4x16dp left indicator bar on selected.
    """
    pal = ALUCARD_PAL if is_alucard else HEXTECH_PAL
    bar_color = accent if accent not in ("#14B8A6", "#22D3EE") else pal["accentCyan"]
    sid = f"{prefix}_sidebar"
    top_id = f"{prefix}_sb_list"
    hdr_id = f"{prefix}_sb_hdr"
    cmds: list[dict] = [
        n_frame(sid, "tv-left-sidebar · CategorySidebar", parent_ref, width=244, height=780, props={
            "fill": pal["bgPanel"],
            "stroke": pal["cardBorder"],
            "strokeWeight": 1,
            "layout": "vertical",
            "mainAlign": "spaceBetween" if footer_left else "min",
            "sizingH": "fixed",
            "sizingV": "fill",
        }),
        n_frame(top_id, "CategorySidebar List", {"$ref": sid}, width=244, height=720, props={
            "fill": "none",
            "layout": "vertical",
            "padding": [12, 10, 12, 10],
            "gap": 4,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(hdr_id, "CategorySidebar Header", {"$ref": top_id}, width=224, height=22, props={
            "fill": "none",
            "layout": "horizontal",
            "padding": [2, 6, 6, 6],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, heading_left, {"$ref": hdr_id}, {"fontSize": 11, "fontStyle": "Bold", "fill": pal["textSecondary"], "letterSpacing": 1.1}),
        n_text(None, heading_right, {"$ref": hdr_id}, {"fontSize": 10, "fontStyle": "Bold", "fill": pal["textMuted"]}),
    ]

    for idx, (cat_name, count_txt, is_sel, alias_sfx) in enumerate(categories):
        rid = f"{prefix}_{alias_sfx}" if alias_sfx else f"{prefix}_cat_{idx}"
        lwrap = f"{rid}_lw"
        row_fill = pal["bgSelected"] if is_sel else "none"
        row_stroke = accent if is_sel else "none"
        cmds.extend([
            n_frame(rid, f"CategorySidebarRow · {cat_name}", {"$ref": top_id}, width=224, height=38, props={
                "fill": row_fill,
                "stroke": row_stroke,
                "strokeWeight": 1.2 if is_sel else 0,
                "cornerRadius": 10,
                "layout": "horizontal",
                "padding": [8, 12, 8, 12],
                "mainAlign": "spaceBetween",
                "crossAlign": "center",
                "sizingH": "fill",
                "sizingV": "hug",
            }),
            n_frame(lwrap, "Row Label", {"$ref": rid}, width=150, height=20, props={
                "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
            }),
        ])
        if is_sel:
            cmds.append(n_frame(f"{rid}_bar", "Selected Bar", {"$ref": lwrap}, width=4, height=16, props={
                "fill": bar_color, "cornerRadius": 2, "sizingH": "fixed", "sizingV": "fixed",
            }))
        cmds.extend([
            n_text(
                None, cat_name, {"$ref": lwrap},
                {
                    "fontSize": 13,
                    "fontStyle": "Bold" if is_sel else "Medium",
                    "fill": pal["textPrimary"] if is_sel else pal["textSecondary"],
                },
            ),
            n_text(
                None, count_txt, {"$ref": rid},
                {
                    "fontSize": 11,
                    "fontStyle": "Bold" if is_sel else "Medium",
                    "fill": bar_color if is_sel else pal["textMuted"],
                },
            ),
        ])

    if footer_left:
        ftr_id = f"{prefix}_sb_ftr"
        cmds.extend([
            n_frame(ftr_id, "Sidebar Footer", {"$ref": sid}, width=244, height=40, props={
                "fill": pal["bgDeep"],
                "stroke": pal["cardBorder"],
                "strokeWeight": 1,
                "layout": "horizontal",
                "padding": [10, 14, 10, 14],
                "mainAlign": "spaceBetween",
                "crossAlign": "center",
                "sizingH": "fill",
                "sizingV": "hug",
            }),
            n_text(None, footer_left, {"$ref": ftr_id}, {"fontSize": 11, "fill": pal["textMuted"]}),
            n_text(None, footer_right or "", {"$ref": ftr_id}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": accent}),
        ])
    return cmds


def shield_library_sidebar(prefix: str, parent_ref, active_key: str = "all") -> list[dict]:
    """
    Matches MediaLibraryViews.kt Left Sidebar Window (lines 636–826):
    188dp width, RoundedCornerShape(10.dp), LibBgPanel (#0B0F17), padding H=8dp V=10dp,
    "LIBRARY" heading, All Media / Continue Watching / Movies / TV Shows / Anime / TorrentLeech,
    and bottom "Back to Live TV" card button (#141B29 fill, #2D3E5A border, #14B8A6 bold text).
    """
    sid = f"{prefix}_lib_sidebar"
    top_id = f"{prefix}_lib_sb_top"
    sections = [
        ("all", "All Media", None, "sec_all"),
        ("continue", "Continue Watching", "2", "sec_cw"),
        ("movies", "Movies", None, "sec_mov"),
        ("shows", "TV Shows", None, "sec_tv"),
        ("anime", "Anime", None, "sec_ani"),
        ("tl", "TorrentLeech", "2", "sec_tl"),
    ]
    cmds: list[dict] = [
        n_frame(sid, "tv-left-sidebar-lib · Library Sidebar", parent_ref, width=188, height=826, props={
            "fill": "#0B0F17",
            "cornerRadius": 10,
            "layout": "vertical",
            "padding": [10, 8, 10, 8],
            "mainAlign": "spaceBetween",
            "sizingH": "fixed",
            "sizingV": "fill",
        }),
        n_frame(top_id, "Library Sections", {"$ref": sid}, width=172, height=320, props={
            "fill": "none",
            "layout": "vertical",
            "gap": 3,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, "LIBRARY", {"$ref": top_id}, {
            "fontSize": 11, "fontStyle": "Bold", "fill": "#64748B", "letterSpacing": 1.1,
        }, name="Heading · LIBRARY"),
    ]
    for key, label, badge, sfx in sections:
        is_sel = key == active_key
        rid = f"{prefix}_{sfx}"
        lw = f"{rid}_lw"
        cmds.extend([
            n_frame(rid, f"LibSection · {label}", {"$ref": top_id}, width=172, height=36, props={
                "fill": "#0F2226" if is_sel else "none",
                "stroke": "#14B8A6" if is_sel else "none",
                "strokeWeight": 1 if is_sel else 0,
                "cornerRadius": 8,
                "layout": "horizontal",
                "padding": [8, 10, 8, 10],
                "mainAlign": "spaceBetween",
                "crossAlign": "center",
                "sizingH": "fill",
                "sizingV": "hug",
            }),
            n_frame(lw, "Section Label", {"$ref": rid}, width=120, height=18, props={
                "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
            }),
        ])
        if is_sel:
            cmds.append(n_frame(f"{rid}_bar", "Active Bar", {"$ref": lw}, width=3, height=15, props={
                "fill": "#14B8A6", "cornerRadius": 2, "sizingH": "fixed", "sizingV": "fixed",
            }))
        cmds.append(n_text(None, label, {"$ref": lw}, {
            "fontSize": 13,
            "fontStyle": "Bold" if is_sel else "Medium",
            "fill": "#F1F5F9" if is_sel else "#94A3B8",
        }))
        if badge:
            is_tl = key == "tl"
            cmds.extend(tv_pill(
                None, {"$ref": rid}, badge,
                fill="#0D2622" if is_tl else "#141B29",
                stroke="none",
                text_color="#10B981" if is_tl else ("#14B8A6" if is_sel else "#94A3B8"),
                font_size=10.5, pad_v=2, pad_h=6, radius=999, stroke_w=0,
            ))

    cmds.extend(tv_pill(
        f"{prefix}_back_livetv", {"$ref": sid}, "Back to Live TV",
        fill="#141B29", stroke="#2D3E5A", text_color="#14B8A6",
        font_size=12.5, pad_v=9, pad_h=12, radius=8, stroke_w=1,
        extra_props={"sizingH": "fill"},
        name="Btn · Back to Live TV",
    ))
    return cmds


def shield_channel_row(
    alias: str,
    parent_ref,
    ch_num: str,
    badge_txt: str,
    title: str,
    subtitle: str,
    group_pill: str,
    subtitle_live: bool = True,
    focused: bool = False,
    accent: str = "#22D3EE",
    playing: bool = False,
    is_alucard: bool = False,
) -> list[dict]:
    """Matches ChannelListRow in MainActivity.kt lines 3495–3608."""
    pal = ALUCARD_PAL if is_alucard else HEXTECH_PAL
    left_id = f"{alias}_left"
    logo_id = f"{alias}_logo"
    col_id = f"{alias}_col"
    trow_id = f"{alias}_trow"
    cmds = [
        n_frame(alias, f"ChannelListRow · {ch_num} {title[:26]}", parent_ref, width=1280, height=66, props={
            "fill": pal["bgFocused"] if focused else pal["surfaceElevated"],
            "stroke": accent if focused else (pal["accentPrimary"] if playing else pal["cardBorder"]),
            "strokeWeight": 2 if focused else 1,
            "cornerRadius": 12,
            "layout": "horizontal",
            "padding": [10, 14, 10, 14],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(left_id, "Channel Info", {"$ref": alias}, width=960, height=46, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 14,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, ch_num, {"$ref": left_id}, {
            "fontSize": 13, "fontStyle": "Bold", "fill": accent if focused else pal["textMuted"],
        }, name="Channel Number"),
        n_frame(logo_id, "ChannelLogoBadge", {"$ref": left_id}, width=46, height=46, props={
            "fill": pal["bgDeep"],
            "stroke": accent if focused else pal["cardBorder"],
            "strokeWeight": 1,
            "cornerRadius": 10,
            "layout": "horizontal",
            "mainAlign": "center",
            "crossAlign": "center",
            "sizingH": "fixed",
            "sizingV": "fixed",
        }),
        n_text(None, badge_txt, {"$ref": logo_id}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": accent}),
        n_frame(col_id, "Title & EPG Subtitle", {"$ref": left_id}, width=760, height=42, props={
            "fill": "none",
            "layout": "vertical",
            "gap": 3,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(trow_id, "Title Row", {"$ref": col_id}, width=700, height=20, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, title, {"$ref": trow_id}, {
            "fontSize": 15.5, "fontStyle": "Bold" if focused else "SemiBold",
            "fill": accent if focused else pal["textPrimary"],
        }),
    ]
    if playing:
        cmds.extend(tv_pill(
            None, {"$ref": trow_id}, "PLAYING",
            fill=accent, stroke="none", text_color=pal["bgDeep"],
            font_size=9.5, pad_v=2, pad_h=6, radius=4, stroke_w=0,
        ))
    cmds.extend([
        n_text(None, subtitle, {"$ref": col_id}, {
            "fontSize": 12, "fontStyle": "SemiBold" if subtitle_live else "Regular",
            "fill": "#FBBF24" if subtitle_live else pal["textSecondary"], "sizingH": "fill",
        }),
        *tv_pill(
            None, {"$ref": alias}, group_pill,
            fill=pal["bgCard"], stroke=pal["cardBorder"], text_color=pal["textSecondary"],
            font_size=11, pad_v=4, pad_h=10, radius=8,
            name=f"tv-desktop-only · Group {group_pill}",
        ),
    ])
    return cmds


def shield_mini_theater_bar(
    prefix: str,
    parent_ref,
    title: str = "#15  NBA TV",
    badge_label: str = "LIVE TV",
    subtitle: str = "NBA  •  NBA GameTime Live",
    is_live_tv: bool = True,
    is_alucard: bool = False,
) -> list[dict]:
    """Matches DockedMiniTheaterBar in MainActivity.kt lines 4208–4325."""
    pal = ALUCARD_PAL if is_alucard else HEXTECH_PAL
    accent = pal["accentPrimary"]
    bid = f"{prefix}_mini_bar"
    lid = f"{prefix}_mini_left"
    rid = f"{prefix}_mini_right"
    cmds = [
        n_frame(bid, "DockedMiniTheaterBar", parent_ref, width=1600, height=54, props={
            "fill": pal["bgPanel"],
            "stroke": pal["cardBorder"],
            "strokeWeight": 1,
            "layout": "horizontal",
            "padding": [9, 14, 9, 14],
            "gap": 10,
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(lid, "Mini Now Playing Info", {"$ref": bid}, width=680, height=34, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 8,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(f"{prefix}_mini_dot", "Live Dot", {"$ref": lid}, width=8, height=8, props={
            "fill": "#22C55E", "cornerRadius": 99, "sizingH": "fixed", "sizingV": "fixed",
        }),
        *tv_pill(
            None, {"$ref": lid}, badge_label,
            fill=pal["bgSelected"], stroke="none", text_color=pal["accentCyan"],
            font_size=9.5, pad_v=3, pad_h=7, radius=4, stroke_w=0,
            name="tv-desktop-only · Mini Badge",
        ),
        n_text(None, title, {"$ref": lid}, {"fontSize": 13, "fontStyle": "Bold", "fill": pal["textPrimary"], "sizingH": "fill"}),
        n_text(None, f"•   {subtitle}", {"$ref": lid}, {"fontSize": 12, "fill": pal["textSecondary"]}, name="tv-desktop-only · Mini Subtitle"),
        n_frame(rid, "Mini Theater Controls", {"$ref": bid}, width=300, height=34, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 8,
            "crossAlign": "center",
            "sizingH": "hug",
            "sizingV": "hug",
        }),
    ]
    if is_live_tv:
        cmds.extend(tv_pill(
            f"{prefix}_mini_prev", {"$ref": rid}, "⏮",
            fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
            font_size=12, pad_v=7, pad_h=10, radius=9,
            name="tv-desktop-only · Btn Prev Channel",
        ))
    cmds.extend(tv_pill(
        f"{prefix}_mini_theater", {"$ref": rid}, "⛶ Full Theater",
        fill=accent, stroke=accent, text_color=pal["bgDeep"],
        font_size=12, pad_v=7, pad_h=14, radius=9,
        name="Btn · Full Theater",
    ))
    if is_live_tv:
        cmds.extend(tv_pill(
            f"{prefix}_mini_next", {"$ref": rid}, "⏭",
            fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textPrimary"],
            font_size=12, pad_v=7, pad_h=10, radius=9,
            name="tv-desktop-only · Btn Next Channel",
        ))
    cmds.extend(tv_pill(
        f"{prefix}_mini_stop", {"$ref": rid}, "✕",
        fill=pal["surfaceElevated"], stroke=pal["cardBorder"], text_color=pal["textSecondary"],
        font_size=12, pad_v=7, pad_h=11, radius=9,
        name="Btn · Stop Playback",
    ))
    return cmds


def build_tv_root_shell(prefix: str, title: str, x: int, y: int, width: int = 1600, height: int = 900,
                        bg: str = "#06080D", border: str = "#232F46") -> tuple[str, list[dict]]:
    rid = f"{prefix}_root"
    return rid, [
        n_frame(rid, title, None, width=width, height=height, x=x, y=y, props={
            "fill": bg,
            "cornerRadius": 14,
            "stroke": border,
            "strokeWeight": 1.5,
            "clip": True,
            "layout": "vertical",
            "gap": 0,
        })
    ]


# ----------------------------------------------------------------------------
# 01.1 & 01.2 — ChannelGuideScreen (MainActivity.kt + initial_catalog.json)
# ----------------------------------------------------------------------------

def build_shield_s01_1() -> list[dict]:
    """01.1 · ChannelGuideScreen (HextechThemePalette · NBA Category · initial_catalog.json)."""
    p = "s01_1"
    rid, cmds = build_tv_root_shell(p, "01.1 · Hextech Live TV Guide (NBA · 16:9 Shield TV Console)", x=60, y=160, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=False, now_playing="NBA TV"))
    cmds.extend(shield_mobile_compact_strip(p, {"$ref": rid}, ["★ Favorites", "NBA · 7", "Sports · 85"], active_idx=1))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    subhdr = f"{p}_subhdr"
    subleft = f"{p}_subleft"
    chlist = f"{p}_chlist"

    cmds.append(n_frame(split, "tv-split-body", {"$ref": rid}, width=1600, height=790, props={
        "fill": "none", "layout": "horizontal", "gap": 0, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_category_sidebar(
        p, {"$ref": split}, "CATEGORIES", "10 GROUPS",
        [
            ("All Channels", "252", False, "cat_all"),
            ("★ Favorites", "4", False, "cat_fav"),
            ("Recent", "6", False, "cat_rec"),
            ("Events", "49", False, "cat_evt"),
            ("Sports", "85", False, "cat_spt"),
            ("TV", "88", False, "cat_tv"),
            ("News", "12", False, "cat_nws"),
            ("NBA", "7", True, "cat_nba"),
            ("NHL", "6", False, "cat_nhl"),
            ("COLLEGE FOOTBALL", "5", False, "cat_cfb"),
        ],
        accent="#14B8A6",
    ))

    cmds.extend([
        n_frame(rpane, "tv-right-pane · ChannelGuide Right Pane", {"$ref": split}, width=1356, height=790, props={
            "fill": "#06080D", "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(subhdr, "Category Sub-Header Bar", {"$ref": rpane}, width=1356, height=48, props={
            "fill": "#090D14", "stroke": "#232F46", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 22, 10, 22], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(subleft, "Category Title & Badges", {"$ref": subhdr}, width=640, height=28, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        n_text(None, "NBA", {"$ref": subleft}, {"fontSize": 17, "fontStyle": "Bold", "fill": "#F1F5F9"}),
        n_text(None, "7", {"$ref": subleft}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#14B8A6"}),
        *tv_pill(None, {"$ref": subleft}, "LIVE FEED", "#141B29", "#232F46", "#94A3B8", font_size=10, pad_v=4, pad_h=8, radius=6, name="tv-desktop-only · Badge Live Feed"),
        *tv_pill(
            f"{p}_btn_schedule", {"$ref": subleft}, "⬡ SCHEDULE",
            fill="#271D0B", stroke="#9A670D", text_color="#F59E0B",
            font_size=10, pad_v=4, pad_h=9, radius=6,
            name="Badge · Hold For Schedule",
        ),
        n_text(None, "OK: Watch   •   Hold OK: ★ Favorite", {"$ref": subhdr}, {
            "fontSize": 11.5, "fill": "#64748B",
        }, name="tv-desktop-only · DPad Legend"),
        n_frame(chlist, "Channel LazyColumn", {"$ref": rpane}, width=1356, height=742, props={
            "fill": "none", "layout": "vertical", "padding": [12, 20, 12, 20], "gap": 8, "sizingH": "fill", "sizingV": "fill",
        }),
        *shield_channel_row(f"{p}_ch1", {"$ref": chlist}, "015", "NB", "NBA TV", "LIVE: NBA GameTime Studio  •  1080p60", "NBA", True, True, "#22D3EE", playing=True),
        *shield_channel_row(f"{p}_ch2", {"$ref": chlist}, "155", "NB", "NBA: Boston Celtics vs New York Knicks", "LIVE: Q3 04:18  •  MSG / ESPN HD", "NBA", True, False, "#22D3EE"),
        *shield_channel_row(f"{p}_ch3", {"$ref": chlist}, "156", "NB", "NBA: Houston Rockets vs Denver Nuggets", "LIVE: Q2 08:42  •  Altitude Sports HD", "NBA", True, False, "#22D3EE"),
        *shield_channel_row(f"{p}_ch4", {"$ref": chlist}, "157", "NB", "NBA: Los Angeles Lakers vs Golden State Warriors", "NBA  •  Tip-Off 10:00 PM ET", "NBA", False, False, "#22D3EE"),
        *shield_channel_row(f"{p}_ch5", {"$ref": chlist}, "158", "NB", "NBA: Dallas Mavericks vs Phoenix Suns", "NBA  •  Tip-Off 10:30 PM ET", "NBA", False, False, "#22D3EE"),
        *shield_channel_row(f"{p}_ch6", {"$ref": chlist}, "027", "ES", "ESPN", "LIVE: NBA Countdown  •  Sports", "Sports", True, False, "#22D3EE"),
    ])

    cmds.extend(shield_mini_theater_bar(p, {"$ref": rid}, title="#15  NBA TV", badge_label="LIVE TV", subtitle="NBA  •  NBA GameTime Studio", is_live_tv=True))
    return cmds


def build_shield_s01_2() -> list[dict]:
    """01.2 · AlucardThemePalette US Relayed Broadcast Console (AppTheme.kt lines 53–79)."""
    p = "s01_2"
    rid, cmds = build_tv_root_shell(p, "01.2 · Alucard US Relayed Broadcast Console (#E8C55A)", x=1740, y=160, bg="#07060B", border="#8C6D32")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=True, drive_active=False, now_playing="ESPN", search_active_query="ESPN"))
    cmds.extend(shield_mobile_compact_strip(p, {"$ref": rid}, ["TV · 88", "Sports · 85", "News · 12"], active_idx=1))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    subhdr = f"{p}_subhdr"
    subleft = f"{p}_subleft"
    chlist = f"{p}_chlist"
    gold = "#E8C55A"

    cmds.append(n_frame(split, "tv-split-body", {"$ref": rid}, width=1600, height=790, props={
        "fill": "none", "layout": "horizontal", "gap": 0, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_category_sidebar(
        p, {"$ref": split}, "CATEGORIES", "10 GROUPS",
        [
            ("All Channels", "252", False, "cat_all"),
            ("★ Favorites", "4", False, "cat_fav"),
            ("Sports", "85", True, "cat_spt"),
            ("TV", "88", False, "cat_tv"),
            ("News", "12", False, "cat_nws"),
            ("Events", "49", False, "cat_evt"),
            ("NBA", "7", False, "cat_nba"),
            ("NHL", "6", False, "cat_nhl"),
        ],
        accent=gold, is_alucard=True,
    ))
    cmds.extend([
        n_frame(rpane, "tv-right-pane · Alucard Relayed Channel List", {"$ref": split}, width=1356, height=790, props={
            "fill": "#07060B", "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(subhdr, "Category Sub-Header Bar", {"$ref": rpane}, width=1356, height=48, props={
            "fill": "#0C0A14", "stroke": "#2A2333", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 22, 10, 22], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(subleft, "Alucard Sub-Header Left", {"$ref": subhdr}, width=640, height=28, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        n_text(None, "Sports", {"$ref": subleft}, {"fontSize": 17, "fontStyle": "Bold", "fill": "#FAF6EE"}),
        n_text(None, "85", {"$ref": subleft}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": gold}),
        *tv_pill(None, {"$ref": subleft}, "✦ US RELAY EDGE", "#221B15", "#8C6D32", "#FEF08A", font_size=10, pad_v=4, pad_h=9, radius=6),
        n_text(None, "Filter: \"ESPN\"   •   OK: Watch", {"$ref": subhdr}, {"fontSize": 11.5, "fill": "#877C6A"}, name="tv-desktop-only · Legend"),
        n_frame(chlist, "Alucard Channel List", {"$ref": rpane}, width=1356, height=742, props={
            "fill": "none", "layout": "vertical", "padding": [12, 20, 12, 20], "gap": 8, "sizingH": "fill", "sizingV": "fill",
        }),
        *shield_channel_row(f"{p}_ch1", {"$ref": chlist}, "027", "ES", "ESPN", "LIVE: SportsCenter  •  US Relay Edge", "Sports", True, True, "#FEF08A", playing=True, is_alucard=True),
        *shield_channel_row(f"{p}_ch2", {"$ref": chlist}, "028", "E2", "ESPN2", "LIVE: First Take Encore  •  US Relay Edge", "Sports", True, False, gold, is_alucard=True),
        *shield_channel_row(f"{p}_ch3", {"$ref": chlist}, "029", "EU", "ESPNews", "Sports  •  24/7 Highlights & Scores", "Sports", False, False, gold, is_alucard=True),
        *shield_channel_row(f"{p}_ch4", {"$ref": chlist}, "030", "EU", "ESPNU", "Sports  •  College Basketball Live", "Sports", False, False, gold, is_alucard=True),
        *shield_channel_row(f"{p}_ch5", {"$ref": chlist}, "041", "FS", "FS1 · Fox Sports 1", "Sports  •  US Relay Edge", "Sports", False, False, gold, is_alucard=True),
    ])
    cmds.extend(shield_mini_theater_bar(p, {"$ref": rid}, title="#27  ESPN", badge_label="ALUCARD RELAY", subtitle="Sports  •  SportsCenter Live", is_live_tv=True, is_alucard=True))
    return cmds


# ----------------------------------------------------------------------------
# 01.3 & 01.4 — SportsArenaSchedulePane & SportsArenaMatchupSlate (SportsArenaViews.kt)
# ----------------------------------------------------------------------------

def _arena_matchup_slate(
    alias: str,
    parent_ref,
    status_badge: str,
    clock_sub: str,
    away_abbr: str,
    away_name: str,
    away_rec: str,
    away_score: str,
    home_abbr: str,
    home_name: str,
    home_rec: str,
    home_score: str,
    feeds_label: str,
    is_live: bool = True,
    focused: bool = False,
    expanded: bool = False,
) -> list[dict]:
    """
    Matches SportsArenaMatchupSlate in SportsArenaViews.kt lines 1054–1290:
    Full-width horizontal slate (16dp radius, #101726 -> #0B101B, #25334E / #10B981 / #22D3EE border).
    """
    st_col = f"{alias}_st"
    mid_col = f"{alias}_mid"
    away_row = f"{alias}_away"
    home_row = f"{alias}_home"
    stroke_c = "#22D3EE" if focused else ("#14B8A6" if expanded else ("#10B981" if is_live else "#25334E"))
    return [
        n_frame(alias, f"SportsArenaMatchupSlate · {away_abbr} @ {home_abbr}", parent_ref, width=1312, height=88, props={
            "fill": "#151E30" if (focused or expanded) else "#101726",
            "stroke": stroke_c,
            "strokeWeight": 2 if (focused or expanded) else 1,
            "cornerRadius": 16,
            "layout": "horizontal",
            "padding": [12, 16, 12, 16],
            "gap": 16,
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_frame(st_col, "tv-desktop-only · Slate Status Column", {"$ref": alias}, width=132, height=62, props={
            "fill": "none", "layout": "vertical", "gap": 4, "sizingH": "fixed", "sizingV": "hug",
        }),
        *tv_pill(
            None, {"$ref": st_col}, status_badge,
            fill="#0B2B22" if is_live else "#151E30",
            stroke="#10B981" if is_live else "#25334E",
            text_color="#34D399" if is_live else "#CBD5E1",
            font_size=10, pad_v=3, pad_h=8, radius=6,
        ),
        n_text(None, clock_sub, {"$ref": st_col}, {"fontSize": 11.5, "fontStyle": "Bold", "fill": "#22D3EE"}),
        n_text(None, "TODAY", {"$ref": st_col}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": "#F59E0B"}),
        n_frame(f"{alias}_div", "tv-desktop-only · Divider", {"$ref": alias}, width=1, height=54, props={
            "fill": "#25334E", "sizingH": "fixed", "sizingV": "fixed",
        }),
        n_frame(mid_col, "SlateTeamScoreRows", {"$ref": alias}, width=920, height=60, props={
            "fill": "none", "layout": "vertical", "gap": 8, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(away_row, f"Away · {away_name}", {"$ref": mid_col}, width=920, height=26, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(f"{away_row}_l", "Away Team", {"$ref": away_row}, width=420, height=24, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": f"{away_row}_l"}, away_abbr, "#0B101B", "#25334E", "#22D3EE", font_size=10, pad_v=3, pad_h=7, radius=6),
        n_text(None, away_name, {"$ref": f"{away_row}_l"}, {"fontSize": 14.5, "fontStyle": "Bold", "fill": "#FFFFFF"}),
        n_text(None, away_rec, {"$ref": f"{away_row}_l"}, {"fontSize": 11, "fill": "#94A3B8"}, name="tv-desktop-only · Away Record"),
        n_text(None, away_score, {"$ref": away_row}, {"fontSize": 17, "fontStyle": "Bold", "fill": "#FFFFFF" if is_live else "#64748B"}),
        n_frame(home_row, f"Home · {home_name}", {"$ref": mid_col}, width=920, height=26, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(f"{home_row}_l", "Home Team", {"$ref": home_row}, width=420, height=24, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": f"{home_row}_l"}, home_abbr, "#0B101B", "#25334E", "#FBBF24", font_size=10, pad_v=3, pad_h=7, radius=6),
        n_text(None, home_name, {"$ref": f"{home_row}_l"}, {"fontSize": 14.5, "fontStyle": "Bold", "fill": "#FFFFFF"}),
        n_text(None, home_rec, {"$ref": f"{home_row}_l"}, {"fontSize": 11, "fill": "#94A3B8"}, name="tv-desktop-only · Home Record"),
        n_text(None, home_score, {"$ref": home_row}, {"fontSize": 17, "fontStyle": "Bold", "fill": "#34D399" if is_live else "#64748B"}),
        *tv_pill(
            f"{alias}_feeds_btn", {"$ref": alias}, feeds_label,
            fill="#261B0A" if expanded else "#0D2629",
            stroke="#F59E0B" if expanded else "#14B8A6",
            text_color="#FBBF24" if expanded else "#22D3EE",
            font_size=11.5, pad_v=8, pad_h=14, radius=10,
            name="Pill · Broadcast Feeds",
        ),
    ]


def build_shield_s01_3() -> list[dict]:
    """01.3 · SportsArenaSchedulePane (SportsArenaViews.kt lines 595–1290)."""
    p = "s01_3"
    rid, cmds = build_tv_root_shell(p, "01.3 · Sports Arena Live Scoreboard (⬡ NBA ARENA Schedule)", x=60, y=1144, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=False, now_playing="NBA TV"))
    cmds.extend(shield_mobile_compact_strip(p, {"$ref": rid}, ["NBA · 7", "NHL · 6", "Events · 49"], active_idx=0))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    ahdr = f"{p}_ahdr"
    aleft = f"{p}_aleft"
    aright = f"{p}_aright"
    slates = f"{p}_slates"

    cmds.append(n_frame(split, "tv-split-body", {"$ref": rid}, width=1600, height=790, props={
        "fill": "none", "layout": "horizontal", "gap": 0, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_category_sidebar(
        p, {"$ref": split}, "CATEGORIES", "10 GROUPS",
        [
            ("All Channels", "252", False, "cat_all"),
            ("★ Favorites", "4", False, "cat_fav"),
            ("Events", "49", False, "cat_evt"),
            ("Sports", "85", False, "cat_spt"),
            ("NBA", "7", True, "cat_nba"),
            ("NHL", "6", False, "cat_nhl"),
            ("COLLEGE FOOTBALL", "5", False, "cat_cfb"),
        ],
        accent="#14B8A6",
    ))

    cmds.extend([
        n_frame(rpane, "tv-right-pane · SportsArenaSchedulePane", {"$ref": split}, width=1356, height=790, props={
            "fill": "#06080D", "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(ahdr, "Arena Sticky Sub-Header", {"$ref": rpane}, width=1356, height=54, props={
            "fill": "#0B101B", "stroke": "#25334E", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 22, 10, 22], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(aleft, "Arena Title Cluster", {"$ref": ahdr}, width=640, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": aleft}, "●  SPORTS ARENA", "#261B0A", "#92600E", "#FBBF24", font_size=10.5, pad_v=5, pad_h=11, radius=11),
        n_text(None, "NBA", {"$ref": aleft}, {"fontSize": 19, "fontStyle": "Bold", "fill": "#FFFFFF"}),
        n_text(None, "OK on slate for stream feeds", {"$ref": aleft}, {"fontSize": 12, "fill": "#94A3B8"}, name="tv-desktop-only · Arena Hint"),
        n_frame(aright, "Arena Actions", {"$ref": ahdr}, width=300, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_btn_scores", {"$ref": aright}, "↻ Scores  ●", "#101726", "#25334E", "#E2E8F0", font_size=11, pad_v=6, pad_h=12, radius=10, name="tv-desktop-only · Btn Refresh Scores"),
        *tv_pill(f"{p}_btn_channels", {"$ref": aright}, "☰ Channels", "#0D2629", "#14B8A6", "#14B8A6", font_size=11, pad_v=6, pad_h=13, radius=10, name="Btn · Back to Channels"),
        n_frame(slates, "Arena Matchup Slates Column", {"$ref": rpane}, width=1356, height=736, props={
            "fill": "none", "layout": "vertical", "padding": [14, 22, 14, 22], "gap": 12, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(f"{p}_sec_live", "Section · LIVE NOW", {"$ref": slates}, width=1312, height=22, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "▎ LIVE NOW", {"$ref": f"{p}_sec_live"}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#34D399", "letterSpacing": 1.0}),
        n_text(None, "LIVE IN PROGRESS   •   2 MATCHUPS", {"$ref": f"{p}_sec_live"}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": "#94A3B8"}, name="tv-desktop-only · Live Count"),
        *_arena_matchup_slate(f"{p}_gm1", {"$ref": slates}, "● Q3 04:18", "LIVE FEED", "BOS", "Boston Celtics", "44-12", "84", "NYK", "New York Knicks", "37-19", "81", "4 Feeds  ▾", is_live=True, focused=True),
        *_arena_matchup_slate(f"{p}_gm2", {"$ref": slates}, "● Q2 08:42", "LIVE FEED", "HOU", "Houston Rockets", "35-21", "58", "DEN", "Denver Nuggets", "39-18", "61", "3 Feeds  ▾", is_live=True, focused=False),
        n_frame(f"{p}_sec_up", "Section · UPCOMING SCHEDULE", {"$ref": slates}, width=1312, height=22, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "▎ UPCOMING SCHEDULE", {"$ref": f"{p}_sec_up"}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#FBBF24", "letterSpacing": 1.0}),
        n_text(None, "SCHEDULED TODAY   •   2 MATCHUPS", {"$ref": f"{p}_sec_up"}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": "#94A3B8"}, name="tv-desktop-only · Upcoming Count"),
        *_arena_matchup_slate(f"{p}_gm3", {"$ref": slates}, "NOT PLAYING", "10:00 PM ET", "LAL", "Los Angeles Lakers", "34-22", "—", "GSW", "Golden State Warriors", "31-25", "—", "4 Feeds  ▾", is_live=False, focused=False),
        *_arena_matchup_slate(f"{p}_gm4", {"$ref": slates}, "NOT PLAYING", "10:30 PM ET", "DAL", "Dallas Mavericks", "33-24", "—", "PHX", "Phoenix Suns", "32-25", "—", "3 Feeds  ▾", is_live=False, focused=False),
    ])
    cmds.extend(shield_mini_theater_bar(p, {"$ref": rid}, title="#15  NBA TV", badge_label="LIVE TV", subtitle="NBA  •  NBA GameTime Studio", is_live_tv=True))
    return cmds


def build_shield_s01_4() -> list[dict]:
    """01.4 · SportsArenaMatchupSlate with Inline Expanded Broadcast Feeds Drawer (SportsArenaViews.kt lines 1295–1550)."""
    p = "s01_4"
    rid, cmds = build_tv_root_shell(p, "01.4 · Sports Arena Expanded Multi-Feed Stream Selector", x=1740, y=1144, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=False, now_playing="NBA: Celtics vs Knicks"))
    cmds.extend(shield_mobile_compact_strip(p, {"$ref": rid}, ["NBA · 7", "NHL · 6", "Sports · 85"], active_idx=0))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    ahdr = f"{p}_ahdr"
    body = f"{p}_body"
    drawer = f"{p}_feeds_drawer"
    dhdr = f"{p}_dhdr"

    cmds.append(n_frame(split, "tv-split-body", {"$ref": rid}, width=1600, height=790, props={
        "fill": "none", "layout": "horizontal", "gap": 0, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_category_sidebar(
        p, {"$ref": split}, "CATEGORIES", "10 GROUPS",
        [
            ("All Channels", "252", False, "cat_all"),
            ("Events", "49", False, "cat_evt"),
            ("Sports", "85", False, "cat_spt"),
            ("NBA", "7", True, "cat_nba"),
            ("NHL", "6", False, "cat_nhl"),
        ],
        accent="#14B8A6",
    ))
    cmds.extend([
        n_frame(rpane, "tv-right-pane · Expanded Slate & Inline Feed Drawer", {"$ref": split}, width=1356, height=790, props={
            "fill": "#06080D", "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(ahdr, "Arena Sticky Sub-Header", {"$ref": rpane}, width=1356, height=54, props={
            "fill": "#0B101B", "stroke": "#25334E", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 22, 10, 22], "gap": 10, "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "● SPORTS ARENA  •  BOS @ NYK", {"$ref": ahdr}, {"fontSize": 14.5, "fontStyle": "Bold", "fill": "#FFFFFF", "sizingH": "fill"}),
        *tv_pill(f"{p}_back", {"$ref": ahdr}, "▲ Collapse Feeds", "#101726", "#25334E", "#CBD5E1", font_size=11, pad_v=6, pad_h=13, radius=10, name="Btn · Collapse Feeds"),
        n_frame(body, "Expanded Matchup + Feed Rows", {"$ref": rpane}, width=1356, height=736, props={
            "fill": "none", "layout": "vertical", "padding": [14, 22, 14, 22], "gap": 8, "sizingH": "fill", "sizingV": "fill",
        }),
        *_arena_matchup_slate(f"{p}_gm1", {"$ref": body}, "● Q3 04:18", "LIVE FEED", "BOS", "Boston Celtics", "44-12", "84", "NYK", "New York Knicks", "37-19", "81", "4 Feeds  ▲", is_live=True, focused=False, expanded=True),
        n_frame(drawer, "Inline Broadcast Feeds Drawer", {"$ref": body}, width=1312, height=360, props={
            "fill": "#0B101B", "stroke": "#14B8A6", "strokeWeight": 1.5, "cornerRadius": 14,
            "layout": "vertical", "padding": [14, 16, 14, 16], "gap": 8, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(dhdr, "Feeds Drawer Header", {"$ref": drawer}, width=1280, height=22, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "AVAILABLE BROADCAST FEEDS (4)", {"$ref": dhdr}, {"fontSize": 11, "fontStyle": "Bold", "fill": "#22D3EE", "letterSpacing": 1.0}),
        n_text(None, "INSTANT HLS READY", {"$ref": dhdr}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": "#34D399"}, name="tv-desktop-only · HLS Ready"),
        *shield_channel_row(f"{p}_f1", {"$ref": drawer}, "155", "NB", "NBA: Boston Celtics vs New York Knicks", "LIVE: Primary 1080p60 Broadcast Feed", "PRIMARY", True, True, "#22D3EE", playing=True),
        *shield_channel_row(f"{p}_f2", {"$ref": drawer}, "027", "ES", "ESPN HD  •  National Telecast", "LIVE: Mike Breen & Doris Burke", "NATIONAL", True, False, "#22D3EE"),
        *shield_channel_row(f"{p}_f3", {"$ref": drawer}, "204", "MS", "MSG Network HD  •  New York Home Feed", "LIVE: Knicks Home Broadcast", "HOME FEED", True, False, "#22D3EE"),
        *shield_channel_row(f"{p}_f4", {"$ref": drawer}, "015", "NB", "NBA TV  •  Arena Whiparound", "LIVE: Live Look-In Studio", "ALT FEED", False, False, "#22D3EE"),
        *_arena_matchup_slate(f"{p}_gm2", {"$ref": body}, "● Q2 08:42", "LIVE FEED", "HOU", "Houston Rockets", "35-21", "58", "DEN", "Denver Nuggets", "39-18", "61", "3 Feeds  ▾", is_live=True, focused=False),
    ])
    cmds.extend(shield_mini_theater_bar(p, {"$ref": rid}, title="#155  NBA: Celtics vs Knicks", badge_label="LIVE TV", subtitle="NBA  •  Primary 1080p60", is_live_tv=True))
    return cmds


# ----------------------------------------------------------------------------
# 02.1 — DriveMediaBrowserPane & MediaLibraryTileCard (MediaLibraryViews.kt)
# ----------------------------------------------------------------------------

def _media_library_tile_card(
    alias: str,
    parent_ref,
    initials: str,
    title: str,
    subtitle: str,
    kind_badge: str,
    rating_badge: str,
    is_series: bool = False,
    focused: bool = False,
    resume_pct: float = 0.0,
    responsive_prefix: str = "",
) -> list[dict]:
    """
    Exact 1:1 implementation of MediaLibraryTileCard in MediaLibraryViews.kt lines 3133–3403:
      - RoundedCornerShape(10.dp), LibBgCard (#141B29) / LibBgFocused (#1A2334)
      - 2.8dp LibTeal (#14B8A6) border when focused, else 1dp #1E293B
      - Zero outer padding around tall portrait artwork (#0E1729 fallback)
      - Top-left badge (4dp radius, #090E1A bg, #CBD5E1 9.5sp bold)
      - Top-right rating badge (4dp radius, #090E1A bg, #F59E0B 9.5sp bold)
      - Center 2-letter LibTeal (#14B8A6) 22sp ExtraBold monogram (+ "SERIES" if isDir)
      - Optional 3.5dp bottom progress bar (#06080D track + #14B8A6 fill)
      - Fixed 48dp bottom footer (padding H=8dp V=6dp, 12sp Bold title + 10sp subtitle; #10B981 if Resume)
    """
    art_id = f"{alias}_art"
    top_row = f"{alias}_badges"
    mid_box = f"{alias}_mono"
    ftr_id = f"{alias}_ftr"
    is_resume = resume_pct > 0.0
    card_name = f"{responsive_prefix}MediaLibraryTileCard · {title[:22]}" if responsive_prefix else f"MediaLibraryTileCard · {title[:22]}"

    cmds = [
        n_frame(alias, card_name, parent_ref, width=252, height=368, props={
            "fill": "#1A2334" if focused else "#141B29",
            "stroke": "#14B8A6" if focused else "#1E293B",
            "strokeWeight": 2.8 if focused else 1.0,
            "cornerRadius": 10,
            "clip": True,
            "layout": "vertical",
            "padding": [0, 0, 0, 0],
            "gap": 0,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        n_frame(art_id, "Portrait Poster Artwork", {"$ref": alias}, width=252, height=320, props={
            "fill": "#0E1729",
            "layout": "vertical",
            "padding": [0, 0, 0, 0],
            "mainAlign": "spaceBetween",
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        n_frame(top_row, "Poster Overlay Badges", {"$ref": art_id}, width=252, height=24, props={
            "fill": "none",
            "layout": "horizontal",
            "padding": [5, 5, 0, 5],
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": top_row}, kind_badge, "#090E1A", "none", "#CBD5E1", font_size=8.5, pad_v=2, pad_h=5, radius=4, stroke_w=0),
        *tv_pill(None, {"$ref": top_row}, rating_badge, "#090E1A", "none", "#F59E0B", font_size=8.5, pad_v=2, pad_h=5, radius=4, stroke_w=0),
        n_frame(mid_box, "Fallback Initials", {"$ref": art_id}, width=252, height=56, props={
            "fill": "none",
            "layout": "vertical",
            "gap": 3,
            "mainAlign": "center",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, initials, {"$ref": mid_box}, {"fontSize": 22, "fontStyle": "Bold", "fill": "#14B8A6"}),
    ]
    if is_series:
        cmds.append(n_text(None, "SERIES", {"$ref": mid_box}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": "#94A3B8"}))

    prog_id = f"{alias}_prog"
    if is_resume:
        cmds.extend([
            n_frame(prog_id, "Resume Progress Bar", {"$ref": art_id}, width=252, height=4, props={
                "fill": "#06080D", "layout": "horizontal", "sizingH": "fill", "sizingV": "fixed",
            }),
            n_frame(f"{prog_id}_fill", "Progress Fill", {"$ref": prog_id}, width=max(24, int(220 * resume_pct)), height=4, props={
                "fill": "#14B8A6", "sizingH": "fixed", "sizingV": "fixed",
            }),
        ])
    else:
        cmds.append(n_frame(prog_id, "Poster Bottom Edge", {"$ref": art_id}, width=252, height=4, props={
            "fill": "none", "sizingH": "fill", "sizingV": "fixed",
        }))

    cmds.extend([
        n_frame(ftr_id, "Tile Footer (48dp)", {"$ref": alias}, width=252, height=48, props={
            "fill": "#1A2334" if focused else "#141B29",
            "layout": "vertical",
            "padding": [5, 7, 5, 7],
            "gap": 2,
            "mainAlign": "center",
            "sizingH": "fill",
            "sizingV": "fixed",
        }),
        n_text(None, title, {"$ref": ftr_id}, {
            "fontSize": 11.5, "fontStyle": "Bold" if focused else "SemiBold",
            "fill": "#FFFFFF" if focused else "#F1F5F9", "sizingH": "fill",
            "maxLines": 1, "textAutoResize": "truncate",
        }),
        n_text(None, subtitle, {"$ref": ftr_id}, {
            "fontSize": 9.5, "fontStyle": "Medium",
            "fill": "#10B981" if is_resume else ("#F59E0B" if focused else "#94A3B8"), "sizingH": "fill",
            "maxLines": 1, "textAutoResize": "truncate",
        }),
    ])
    return cmds


def build_shield_s02_1() -> list[dict]:
    """
    02.1 · DriveMediaBrowserPane (MediaLibraryViews.kt lines 439–973 & 3133–3403 + initial_library.json).
    Adapts 1:1 across TV/Desktop (188dp sidebar + 5 cols), Tablet (168dp sidebar + 3 cols),
    and Phone Portrait (<700dp: horizontal section pills + 2-column portrait poster grid)!
    """
    p = "s02_1"
    rid, cmds = build_tv_root_shell(p, "02.1 · Google Drive Media Library (Movies / Shows / Anime Poster Grid)", x=60, y=160, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=True, now_playing="Avatar Aang: The Last Airbender"))
    cmds.extend(shield_mobile_library_pills(p, {"$ref": rid}, active_key="all"))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    ghdr = f"{p}_ghdr"
    row1 = f"{p}_row1"
    row2 = f"{p}_row2"
    row3_mob = f"{p}_row3_mob"

    cmds.append(n_frame(split, "tv-split-lib · Media Library Body", {"$ref": rid}, width=1600, height=844, props={
        "fill": "#06080D",
        "layout": "horizontal",
        "padding": [9, 14, 9, 14],
        "gap": 10,
        "sizingH": "fill",
        "sizingV": "fill",
    }))
    cmds.extend(shield_library_sidebar(p, {"$ref": split}, active_key="all"))

    cmds.extend([
        n_frame(rpane, "tv-right-pane-lib · Poster Grid", {"$ref": split}, width=1374, height=826, props={
            "fill": "#0B0F17",
            "cornerRadius": 10,
            "layout": "vertical",
            "padding": [10, 14, 10, 14],
            "gap": 10,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        n_frame(ghdr, "Library Grid Header", {"$ref": rpane}, width=1346, height=24, props={
            "fill": "none",
            "layout": "horizontal",
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, "All Movies, TV Shows & Anime", {"$ref": ghdr}, {"fontSize": 15, "fontStyle": "Bold", "fill": "#F1F5F9"}),
        n_text(None, "10 titles", {"$ref": ghdr}, {"fontSize": 12.5, "fontStyle": "SemiBold", "fill": "#14B8A6"}),

        # Row 1: 5 cols on TV/Desktop, 4 cols on Fold 8 Unfolded, 3 cols on Tall Phone/Cover (>=350dp), 2 cols <350dp
        n_frame(row1, "tv-poster-row-1 · GridCells Row 1", {"$ref": rpane}, width=1346, height=381, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 8,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        *_media_library_tile_card(f"{p}_m1", {"$ref": row1}, "AA", "Avatar Aang: The Last Airbender", "Resume • 42:18", "Movie", "★ 9.0", is_series=False, focused=True, resume_pct=0.39),
        *_media_library_tile_card(f"{p}_m2", {"$ref": row1}, "OP", "Oppenheimer", "2023 • 181 min • 82.5 GB", "Movie", "★ 8.0"),
        *_media_library_tile_card(f"{p}_m3", {"$ref": row1}, "PB", "Predator: Badlands", "2025 • 107 min • 15.2 GB", "Movie", "★ 7.8", responsive_prefix="tv-col-3 · "),
        *_media_library_tile_card(f"{p}_m4", {"$ref": row1}, "OB", "Obsession", "2026 • 109 min • 19.6 GB", "Movie", "★ 8.2", responsive_prefix="tv-col-4 · "),
        *_media_library_tile_card(f"{p}_m5", {"$ref": row1}, "TM", "The Matrix Reloaded", "2003 • 138 min • 70.0 GB", "Movie", "★ 7.1", responsive_prefix="tv-col-5 · "),

        # Row 2: 5 cols on TV/Desktop, 4 cols on Fold 8 Unfolded, 3 cols on Tall Phone/Cover (>=350dp), 2 cols <350dp
        n_frame(row2, "tv-poster-row-2 · GridCells Row 2", {"$ref": rpane}, width=1346, height=381, props={
            "fill": "none",
            "layout": "horizontal",
            "gap": 8,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        *_media_library_tile_card(f"{p}_m6", {"$ref": row2}, "FC", "Fight Club", "1999 • 139 min • 6.9 GB", "Movie", "★ 8.4"),
        *_media_library_tile_card(f"{p}_m7", {"$ref": row2}, "TB", "The Big Short", "2015 • 131 min • 17.7 GB", "Movie", "★ 7.4"),
        *_media_library_tile_card(f"{p}_m8", {"$ref": row2}, "TA", "The Animatrix", "2003 • 102 min • 16.3 GB", "Movie", "★ 7.2", responsive_prefix="tv-col-3 · "),
        *_media_library_tile_card(f"{p}_s1", {"$ref": row2}, "AC", "Altered Carbon", "2018 • 2 seasons • 18 episodes", "TV Show", "★ 7.6", is_series=True, responsive_prefix="tv-col-4 · "),
        *_media_library_tile_card(f"{p}_a1", {"$ref": row2}, "AR", "Arcane", "Resume • S01E02 (18:05)", "Anime", "★ 8.7", is_series=True, resume_pct=0.41, responsive_prefix="tv-col-5 · "),

        # Row 3 (Tall Phone / Cover 3x3 & Unfolded Fold Portrait 4x3 continuation so tall screens keep true 0.70 poster proportions!)
        n_frame(row3_mob, "tv-row-3 · GridCells Row 3 (Portrait / Fold Tall)", {"$ref": rpane}, width=1346, height=230, props={
            "visible": False,
            "fill": "none",
            "layout": "horizontal",
            "gap": 8,
            "sizingH": "fill",
            "sizingV": "fill",
        }),
        *_media_library_tile_card(f"{p}_ms1", {"$ref": row3_mob}, "OB", "Obsession", "2026 • 109 min", "Movie", "★ 8.2"),
        *_media_library_tile_card(f"{p}_ms2", {"$ref": row3_mob}, "AC", "Altered Carbon", "2018 • 2 seasons", "TV Show", "★ 7.6", is_series=True),
        *_media_library_tile_card(f"{p}_ma1", {"$ref": row3_mob}, "AR", "Arcane", "Resume • S01E02", "Anime", "★ 8.7", is_series=True, resume_pct=0.41, responsive_prefix="tv-col-3 · "),
        *_media_library_tile_card(f"{p}_ms4", {"$ref": row3_mob}, "TM", "The Matrix Reloaded", "2003 • 138 min", "Movie", "★ 7.1", responsive_prefix="tv-col-4 · "),
    ])
    return cmds


# ----------------------------------------------------------------------------
# 02.2 — MediaTitleDetailsView (MediaLibraryViews.kt lines 1310–2390)
# ----------------------------------------------------------------------------

def _detail_option_cycle_card(alias: str, parent_ref, label: str, value: str, focused: bool = False, responsive_prefix: str = "") -> list[dict]:
    """Matches DetailOptionCycleCard in MediaLibraryViews.kt lines 2248–2325."""
    nm = f"{responsive_prefix}DetailOptionCycleCard · {label}" if responsive_prefix else f"DetailOptionCycleCard · {label}"
    return [
        n_frame(alias, nm, parent_ref, width=250, height=52, props={
            "fill": "#1A2334" if focused else "#111722",
            "stroke": "#22D3EE" if focused else "#29374D",
            "strokeWeight": 1.8 if focused else 1,
            "cornerRadius": 10,
            "layout": "vertical",
            "padding": [8, 12, 8, 12],
            "gap": 3,
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        n_text(None, label, {"$ref": alias}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": "#22D3EE" if focused else "#64748B", "letterSpacing": 0.6}),
        n_text(None, f"{value}  ▴", {"$ref": alias}, {"fontSize": 12, "fontStyle": "SemiBold", "fill": "#FFFFFF" if focused else "#E2E8F0", "sizingH": "fill"}),
    ]


def build_shield_s02_2() -> list[dict]:
    """02.2 · MediaTitleDetailsView — Unified Hextech Cinema Noir Stage (MediaLibraryViews.kt lines 1310–2390)."""
    p = "s02_2"
    rid, cmds = build_tv_root_shell(p, "02.2 · VOD Title Details, Track Prefs & Episode Picker", x=1740, y=160, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=True, now_playing="Arcane • S01E02"))
    cmds.extend(shield_mobile_library_pills(p, {"$ref": rid}, active_key="anime"))

    split = f"{p}_split"
    stage = f"{p}_stage"
    topbar = f"{p}_topbar"
    tleft = f"{p}_tleft"
    hero = f"{p}_hero"
    poster = f"{p}_poster"
    meta = f"{p}_meta"
    chips = f"{p}_chips"
    deck = f"{p}_deck"
    opt_row = f"{p}_opt_row"
    act_row = f"{p}_act_row"

    cmds.append(n_frame(split, "tv-split-lib · Details Body", {"$ref": rid}, width=1600, height=844, props={
        "fill": "#06080D", "layout": "horizontal", "padding": [9, 14, 9, 14], "gap": 10, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_library_sidebar(p, {"$ref": split}, active_key="anime"))

    cmds.extend([
        n_frame(stage, "tv-right-pane-lib · MediaTitleDetailsView Cinema Noir Stage", {"$ref": split}, width=1374, height=826, props={
            "fill": "#070A10", "stroke": "#1E293B", "strokeWeight": 1, "cornerRadius": 16,
            "layout": "vertical", "padding": [16, 20, 16, 20], "mainAlign": "spaceBetween", "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(topbar, "Cinema Noir Top Bar", {"$ref": stage}, width=1334, height=34, props={
            "fill": "none", "layout": "horizontal", "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(tleft, "Top Navigation Breadcrumb", {"$ref": topbar}, width=580, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_back", {"$ref": tleft}, "‹  Back", "#121824", "#2D3B52", "#E2E8F0", font_size=12, pad_v=6, pad_h=12, radius=10, name="Btn · Back"),
        n_text(None, "Anime  •  Arcane", {"$ref": tleft}, {"fontSize": 12.5, "fontStyle": "Medium", "fill": "#94A3B8"}),
        *tv_pill(f"{p}_tiles", {"$ref": tleft}, "☷ Episodes", "#121824", "#2D3B52", "#CBD5E1", font_size=11.5, pad_v=6, pad_h=11, radius=10, name="Btn · View Episode Tiles"),
        *tv_pill(None, {"$ref": topbar}, "●  HEXTECH SEEDBOX   •   MKV REMUX READY", "#0B0F17", "#1E293B", "#14B8A6", font_size=10, pad_v=5, pad_h=12, radius=999, name="tv-desktop-only · Seedbox Ready Pill"),

        n_frame(hero, "tv-cards-row · Hero Poster & Metadata", {"$ref": stage}, width=1334, height=340, props={
            "fill": "none", "layout": "horizontal", "gap": 18, "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(poster, "tv-desktop-only · Crimson-Noir 2:3 Poster Card", {"$ref": hero}, width=200, height=300, props={
            "fill": "#450A0A", "stroke": "#7F1D1D", "strokeWeight": 1.5, "cornerRadius": 14,
            "layout": "vertical", "padding": [14, 14, 14, 14], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fixed", "sizingV": "fixed",
        }),
        *tv_pill(None, {"$ref": poster}, "SERIES", "#09090B", "#7F1D1D", "#FCA5A5", font_size=9.5, pad_v=2, pad_h=8, radius=4),
        n_text(None, "AR", {"$ref": poster}, {"fontSize": 36, "fontStyle": "Bold", "fill": "#FFFFFF"}),
        *tv_pill(None, {"$ref": poster}, "HD MASTER", "#09090B", "#263348", "#22D3EE", font_size=9.5, pad_v=3, pad_h=8, radius=4),

        n_frame(meta, "Metadata & Synopsis Column", {"$ref": hero}, width=1080, height=290, props={
            "fill": "none", "layout": "vertical", "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "Arcane", {"$ref": meta}, {"fontSize": 28, "fontStyle": "Bold", "fill": "#FFFFFF"}),
        n_frame(chips, "DetailMetaChip Row", {"$ref": meta}, width=760, height=28, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": chips}, "Anime", "#141B29", "#263348", "#14B8A6", font_size=10.5, pad_v=4, pad_h=8, radius=6),
        *tv_pill(None, {"$ref": chips}, "2021", "#141B29", "#263348", "#E2E8F0", font_size=10.5, pad_v=4, pad_h=8, radius=6),
        *tv_pill(None, {"$ref": chips}, "★ 8.7", "#141B29", "#263348", "#FCD34D", font_size=10.5, pad_v=4, pad_h=8, radius=6),
        *tv_pill(None, {"$ref": chips}, "1080p", "#141B29", "#263348", "#22D3EE", font_size=10.5, pad_v=4, pad_h=8, radius=6),
        *tv_pill(None, {"$ref": chips}, "44 min", "#141B29", "#263348", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=8, radius=6, name="tv-desktop-only · Chip Runtime"),
        *tv_pill(None, {"$ref": chips}, "4 episodes", "#141B29", "#263348", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=8, radius=6, name="tv-desktop-only · Chip Eps"),
        n_text(None, "●  Resume S01E02 at 18:05  (41% watched)", {"$ref": meta}, {"fontSize": 12, "fontStyle": "SemiBold", "fill": "#34D399"}),
        n_text(
            None,
            "Amid the stark discord of twin cities Piltover and Zaun, two sisters fight on rival sides of a war between magic technologies and clashing convictions.",
            {"$ref": meta},
            {"fontSize": 13, "fill": "#CBD5E1", "sizingH": "fill"},
        ),
        n_text(
            None,
            "VIDEO: H.264 • 1920×1080    •    AUDIO: DDP • 5.1 Surround    •    CONTAINER: MKV (Direct Ready)",
            {"$ref": meta},
            {"fontSize": 11, "fontStyle": "Medium", "fill": "#94A3B8", "sizingH": "fill"},
        ),

        n_frame(deck, "Bottom Selector & Playback Deck", {"$ref": stage}, width=1334, height=224, props={
            "fill": "none", "layout": "vertical", "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(f"{p}_div", "Hairline Divider", {"$ref": deck}, width=1334, height=1, props={
            "fill": "#1E293B", "sizingH": "fill", "sizingV": "fixed",
        }),
        *_detail_option_cycle_card(f"{p}_e2", {"$ref": deck}, "EPISODE (2 / 4)", "S01E02  •  Some Mysteries Are Better Left Unsolved", focused=False),
        n_frame(opt_row, "tv-poster-row · Track & Fit Selector Deck", {"$ref": deck}, width=1334, height=52, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "sizingH": "fill", "sizingV": "hug",
        }),
        *_detail_option_cycle_card(f"{p}_opt1", {"$ref": opt_row}, "START FROM", "Resume (18:05)"),
        *_detail_option_cycle_card(f"{p}_opt2", {"$ref": opt_row}, "AUDIO (2)", "English DDP 5.1"),
        *_detail_option_cycle_card(f"{p}_opt3", {"$ref": opt_row}, "SUBTITLES (2)", "English SRT", focused=False, responsive_prefix="tv-desktop-only · "),
        *_detail_option_cycle_card(f"{p}_opt4", {"$ref": opt_row}, "STREAM MODE", "Direct Play", focused=False, responsive_prefix="tv-col-4 · "),
        *_detail_option_cycle_card(f"{p}_opt5", {"$ref": opt_row}, "SCREEN FIT", "Fit", responsive_prefix="tv-col-5 · "),

        n_frame(act_row, "Playback Action Buttons", {"$ref": deck}, width=1334, height=46, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(
            f"{p}_e1", {"$ref": act_row}, "▶  Resume Ep 2 (18:05)",
            fill="#14B8A6", stroke="#5EEAD4", text_color="#070A10",
            font_size=13, pad_v=11, pad_h=18, radius=11, stroke_w=1.5,
            name="DetailPrimaryPlayButton",
        ),
        *tv_pill(
            f"{p}_e3", {"$ref": act_row}, "⏮ Restart",
            fill="#141B29", stroke="#29374D", text_color="#E2E8F0",
            font_size=12.5, pad_v=11, pad_h=14, radius=11,
            name="DetailActionButton · Restart",
        ),
        *tv_pill(
            f"{p}_back2", {"$ref": act_row}, "Back to Tiles",
            fill="#141B29", stroke="#29374D", text_color="#CBD5E1",
            font_size=12.5, pad_v=11, pad_h=16, radius=11,
            name="tv-desktop-only · DetailActionButton Back",
        ),
    ])
    return cmds


# ----------------------------------------------------------------------------
# 02.3 & 02.4 — TorrentLeechHubView (TorrentLeechViews.kt)
# ----------------------------------------------------------------------------

def _tl_sticky_header_and_telemetry(prefix: str, parent_ref, active_tab: str = "browse") -> list[dict]:
    """Matches TorrentLeechViews.kt Top Sticky Nav Bar + VIP Telemetry Strip (lines 945–1195)."""
    nav = f"{prefix}_tl_nav"
    nleft = f"{prefix}_tl_nl"
    sbar = f"{prefix}_tl_sbar"
    tabs = f"{prefix}_tl_tabs"
    tel = f"{prefix}_tl_tel"
    return [
        n_frame(nav, "TorrentLeech Sticky Navigation Bar", parent_ref, width=1374, height=50, props={
            "fill": "#0A0E17", "stroke": "#24314D", "strokeWeight": 1,
            "layout": "horizontal", "padding": [8, 16, 8, 16], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(nleft, "TL Brand + Search", {"$ref": nav}, width=660, height=34, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        n_text(None, "TORRENTLEECH", {"$ref": nleft}, {"fontSize": 14.5, "fontStyle": "Bold", "fill": "#FFFFFF", "letterSpacing": 0.6}),
        *tv_pill(None, {"$ref": nleft}, "VIP", "#FBBF24", "none", "#05070B", font_size=9.5, pad_v=2, pad_h=6, radius=4, stroke_w=0),
        n_frame(sbar, "tv-desktop-only · Connected Search Input + GO", {"$ref": nleft}, width=420, height=32, props={
            "fill": "#05070B", "stroke": "#24314D", "strokeWeight": 1, "cornerRadius": 10,
            "layout": "horizontal", "padding": [0, 0, 0, 12], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fixed", "sizingV": "hug",
        }),
        n_text(None, "🔍  Search TorrentLeech...", {"$ref": sbar}, {"fontSize": 11.5, "fill": "#64748B"}),
        *tv_pill(None, {"$ref": sbar}, "GO", "#10B981", "none", "#05070B", font_size=11, pad_v=7, pad_h=14, radius=9, stroke_w=0),

        n_frame(tabs, "TL Console Tabs", {"$ref": nav}, width=520, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{prefix}_tab_browse", {"$ref": tabs}, "BROWSE", "#0D2B24" if active_tab == "browse" else "#0F1522", "#10B981" if active_tab == "browse" else "#24314D", "#34D399" if active_tab == "browse" else "#CBD5E1", font_size=10.5, pad_v=5, pad_h=11, radius=8),
        *tv_pill(None, {"$ref": tabs}, "TOP", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=5, pad_h=10, radius=8, name="tv-desktop-only · Tab TOP"),
        *tv_pill(None, {"$ref": tabs}, "CATEGORIES (ALL)", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=5, pad_h=11, radius=8, name="tv-desktop-only · Tab Categories"),
        *tv_pill(None, {"$ref": tabs}, "⬆ UPLOAD", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=5, pad_h=10, radius=8, name="tv-desktop-only · Tab Upload"),
        *tv_pill(f"{prefix}_btn_queue", {"$ref": tabs}, "QUEUE (2)", "#0D2B24" if active_tab == "queue" else "#0F1522", "#10B981" if active_tab == "queue" else "#24314D", "#34D399" if active_tab == "queue" else "#FBBF24", font_size=10.5, pad_v=5, pad_h=11, radius=8, name="Tab · QUEUE"),

        n_frame(tel, "tv-desktop-only · VIP Telemetry Strip", parent_ref, width=1374, height=34, props={
            "fill": "#0A0E17", "stroke": "#24314D", "strokeWeight": 1,
            "layout": "horizontal", "padding": [5, 16, 5, 16], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "hextech ★    ▲ 14.82 TB    ▼ 1.09 TB    Ratio: 13.59    H&R: 0    TL Points: 48,210", {"$ref": tel}, {
            "fontSize": 10.5, "fontStyle": "Medium", "fill": "#CBD5E1",
        }),
        *tv_pill(None, {"$ref": tel}, "●  SM-X900  •  142 GB free  •  ⚡ 94%", "#05070B", "#24314D", "#34D399", font_size=10, pad_v=3, pad_h=10, radius=999),
    ]


def _tl_release_row(alias: str, parent_ref, cat_badge: str, name: str, tags: list[tuple[str, str, str]], added: str, size: str, snatched: str, seeders: str, leechers: str, focused: bool = False) -> list[dict]:
    """Matches TorrentLeechViews.kt Desktop Table Row (lines 2398–2660)."""
    mid = f"{alias}_mid"
    trow = f"{alias}_tags"
    cmds = [
        n_frame(alias, f"TlReleaseRow · {name[:28]}", parent_ref, width=1342, height=62, props={
            "fill": "#161F31" if focused else "#0F1522",
            "stroke": "#22D3EE" if focused else "#24314D",
            "strokeWeight": 1.8 if focused else 1,
            "layout": "horizontal",
            "padding": [8, 12, 8, 12],
            "gap": 12,
            "mainAlign": "spaceBetween",
            "crossAlign": "center",
            "sizingH": "fill",
            "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": alias}, cat_badge, "#141C2D", "#38BDF8", "#7DD3FC", font_size=10, pad_v=6, pad_h=8, radius=8),
        n_frame(mid, "Torrent Name & Inline Tags", {"$ref": alias}, width=740, height=44, props={
            "fill": "none", "layout": "vertical", "gap": 4, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, name, {"$ref": mid}, {"fontSize": 12.5, "fontStyle": "SemiBold", "fill": "#22D3EE" if focused else "#F1F5F9", "sizingH": "fill"}),
        n_frame(trow, "Inline Tags", {"$ref": mid}, width=420, height=18, props={
            "fill": "none", "layout": "horizontal", "gap": 5, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
    ]
    for tg, bg, fg in tags:
        cmds.extend(tv_pill(None, {"$ref": trow}, tg, bg, "none", fg, font_size=9, pad_v=2, pad_h=6, radius=4, stroke_w=0))
    cmds.extend([
        *tv_pill(None, {"$ref": alias}, "⬇", "#0D2B24", "#10B981", "#34D399", font_size=11, pad_v=5, pad_h=9, radius=8),
        n_text(None, added, {"$ref": alias}, {"fontSize": 11, "fill": "#94A3B8"}, name="tv-desktop-only · Added"),
        n_text(None, size, {"$ref": alias}, {"fontSize": 11.5, "fontStyle": "Bold", "fill": "#E2E8F0"}),
        n_text(None, snatched, {"$ref": alias}, {"fontSize": 11, "fill": "#94A3B8"}, name="tv-desktop-only · Snatched"),
        n_text(None, f"▲ {seeders}", {"$ref": alias}, {"fontSize": 11.5, "fontStyle": "Bold", "fill": "#34D399"}),
        n_text(None, f"▼ {leechers}", {"$ref": alias}, {"fontSize": 11, "fontStyle": "Bold", "fill": "#FDA4AF"}, name="tv-desktop-only · Leechers"),
    ])
    return cmds


def build_shield_s02_3() -> list[dict]:
    """02.3 · TorrentLeechHubView Browse Tab (TorrentLeechViews.kt lines 1820–2660)."""
    p = "s02_3"
    rid, cmds = build_tv_root_shell(p, "02.3 · TorrentLeech VIP Seedbox Hub (9 Groups · 42 Subcategories)", x=60, y=1144, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=True, now_playing="Avatar Aang: The Last Airbender"))
    cmds.extend(shield_mobile_library_pills(p, {"$ref": rid}, active_key="tl"))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    rib = f"{p}_rib"
    r1 = f"{p}_rib1"
    r2 = f"{p}_rib2"
    twrap = f"{p}_twrap"
    sbar = f"{p}_sumbar"
    tbl = f"{p}_tbl"
    thdr = f"{p}_thdr"

    cmds.append(n_frame(split, "tv-split-lib · TorrentLeech Body", {"$ref": rid}, width=1600, height=844, props={
        "fill": "#06080D", "layout": "horizontal", "padding": [9, 14, 9, 14], "gap": 10, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_library_sidebar(p, {"$ref": split}, active_key="tl"))

    cmds.extend([
        n_frame(rpane, "tv-right-pane · TorrentLeechHubView", {"$ref": split}, width=1374, height=826, props={
            "fill": "#05070B", "stroke": "#24314D", "strokeWeight": 1, "cornerRadius": 10, "clip": True,
            "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        *_tl_sticky_header_and_telemetry(p, {"$ref": rpane}, active_tab="browse"),
        n_frame(rib, "Category & Quick Filter Ribbon", {"$ref": rpane}, width=1374, height=74, props={
            "fill": "#0A0E17", "stroke": "#24314D", "strokeWeight": 1,
            "layout": "vertical", "padding": [8, 16, 8, 16], "gap": 7, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(r1, "Primary Category Groups Ribbon", {"$ref": rib}, width=1342, height=26, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": r1}, "All Categories", "#0D2B24", "#10B981", "#34D399", font_size=10.5, pad_v=4, pad_h=10, radius=10),
        *tv_pill(None, {"$ref": r1}, "🎬 Movies", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=10, radius=10),
        *tv_pill(None, {"$ref": r1}, "📺 TV", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=10, radius=10),
        *tv_pill(None, {"$ref": r1}, "⛩ Anime", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=10, radius=10),
        *tv_pill(None, {"$ref": r1}, "🎮 Games", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=10, radius=10, name="tv-desktop-only · Grp Games"),
        *tv_pill(None, {"$ref": r1}, "⊞ Subcategories (42) ▾", "#0F1522", "#24314D", "#FBBF24", font_size=10.5, pad_v=4, pad_h=11, radius=10, name="tv-desktop-only · Subcategories 42"),

        n_frame(r2, "tv-desktop-only · Quick Filter Toggles & Facet Tags", {"$ref": rib}, width=1342, height=24, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": r2}, "FREELEECH", "#261B0A", "#F59E0B", "#FBBF24", font_size=10, pad_v=3, pad_h=9, radius=8),
        *tv_pill(None, {"$ref": r2}, "☑ No RAR", "#0D2B24", "#10B981", "#34D399", font_size=10, pad_v=3, pad_h=9, radius=8),
        *tv_pill(None, {"$ref": r2}, "☑ Excl. Music & 0-day", "#0D2B24", "#10B981", "#34D399", font_size=10, pad_v=3, pad_h=9, radius=8),
        *tv_pill(None, {"$ref": r2}, "☐ Exact Title", "#0F1522", "#24314D", "#94A3B8", font_size=10, pad_v=3, pad_h=9, radius=8),
        *tv_pill(None, {"$ref": r2}, "🕒 Added: Any Time", "#0F1522", "#24314D", "#CBD5E1", font_size=10, pad_v=3, pad_h=9, radius=8),
        *tv_pill(None, {"$ref": r2}, "#2160p", "#0B2430", "#22D3EE", "#22D3EE", font_size=10, pad_v=3, pad_h=8, radius=8),
        *tv_pill(None, {"$ref": r2}, "#remux", "#0F1522", "#24314D", "#94A3B8", font_size=10, pad_v=3, pad_h=8, radius=8),

        n_frame(twrap, "Torrent Table Section", {"$ref": rpane}, width=1374, height=668, props={
            "fill": "none", "layout": "vertical", "padding": [8, 16, 12, 16], "gap": 8, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(sbar, "Summary & Pagination Bar", {"$ref": twrap}, width=1342, height=28, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "12,480 torrents", {"$ref": sbar}, {"fontSize": 12.5, "fontStyle": "SemiBold", "fill": "#E2E8F0", "sizingH": "fill"}),
        *tv_pill(None, {"$ref": sbar}, "Page 1 / 250  •  Next ›", "#0F1522", "#24314D", "#CBD5E1", font_size=10.5, pad_v=4, pad_h=10, radius=8),

        n_frame(tbl, "OLED Rounded Table (16dp)", {"$ref": twrap}, width=1342, height=612, props={
            "fill": "#0A0E17", "stroke": "#24314D", "strokeWeight": 1, "cornerRadius": 16, "clip": True,
            "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(thdr, "tv-desktop-only · Table Header (thead)", {"$ref": tbl}, width=1342, height=32, props={
            "fill": "#0A0E17", "stroke": "#24314D", "strokeWeight": 1,
            "layout": "horizontal", "padding": [7, 14, 7, 14], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "CAT      TORRENT NAME", {"$ref": thdr}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": "#94A3B8"}),
        n_text(None, "DL      🕒 Added ▼      SIZE      ✓✓      ▲ SEED      ▼ LEECH", {"$ref": thdr}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": "#94A3B8"}),

        *_tl_release_row(f"{p}_r1", {"$ref": tbl}, "🎬 4K", "Oppenheimer.2023.2160p.UHD.BluRay.REMUX.HEVC.TrueHD.7.1.Atmos-FGT", [("NEW", "#0D2B24", "#34D399"), ("2160p", "#0C2538", "#7DD3FC"), ("FREELEECH", "#FBBF24", "#05070B")], "14m ago", "82.5 GB", "1,420", "384", "19", focused=True),
        *_tl_release_row(f"{p}_r2", {"$ref": tbl}, "🎬 4K", "Predator.Badlands.2025.2160p.WEB-DL.DDP5.1.DV.HDR.H.265-FLUX", [("2160p", "#0C2538", "#7DD3FC"), ("FREELEECH", "#FBBF24", "#05070B")], "42m ago", "15.2 GB", "2,190", "612", "34"),
        *_tl_release_row(f"{p}_r3", {"$ref": tbl}, "⛩ ANI", "Arcane.S01.COMPLETE.1080p.NF.WEB-DL.DDP5.1.H.264-FLUX", [("1080p", "#0C2538", "#7DD3FC"), ("FREELEECH", "#FBBF24", "#05070B")], "2h ago", "16.8 GB", "3,840", "528", "11"),
        *_tl_release_row(f"{p}_r4", {"$ref": tbl}, "📺 TV", "Altered.Carbon.S01-S02.2160p.NF.WEBRip.DDP5.1.Atmos.x265-NTb", [("2160p", "#0C2538", "#7DD3FC"), ("FREELEECH", "#FBBF24", "#05070B")], "5h ago", "54.6 GB", "980", "215", "8"),
    ])
    return cmds


def _tl_queue_job_card(alias: str, parent_ref, stage_tag: str, stage_bg: str, dest_cat: str, size_lbl: str, on_tablet: bool, title: str, status_txt: str, pct: float, completed: bool, open_alias: str | None = None) -> list[dict]:
    """Matches TorrentLeechViews.kt Queue Job Row (lines 1641–1811)."""
    col = f"{alias}_col"
    tags = f"{alias}_tags"
    bar = f"{alias}_bar"
    acts = f"{alias}_acts"
    pct_int = max(5, min(100, int(round(pct * 100))))
    cmds = [
        n_frame(alias, f"tv-cards-row · TlQueueJob · {title[:26]}", parent_ref, width=1342, height=106, props={
            "fill": "#0F1522", "stroke": "#24314D", "strokeWeight": 1, "cornerRadius": 12,
            "layout": "horizontal", "padding": [12, 16, 12, 16], "gap": 14, "mainAlign": "spaceBetween", "crossAlign": "min", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(col, "Job Telemetry Column", {"$ref": alias}, width=1020, height=82, props={
            "fill": "none", "layout": "vertical", "gap": 5, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(tags, "Stage & Category Tags", {"$ref": col}, width=520, height=20, props={
            "fill": "none", "layout": "horizontal", "gap": 6, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": tags}, stage_tag, stage_bg, "none", "#05070B", font_size=9.5, pad_v=2, pad_h=7, radius=4, stroke_w=0),
        *tv_pill(None, {"$ref": tags}, f"→ {dest_cat}", "#0D2629", "#14B8A6", "#22D3EE", font_size=9.5, pad_v=2, pad_h=7, radius=4),
        *tv_pill(None, {"$ref": tags}, size_lbl, "#05070B", "#24314D", "#E2E8F0", font_size=9.5, pad_v=2, pad_h=7, radius=4),
    ]
    if on_tablet:
        cmds.extend(tv_pill(None, {"$ref": tags}, "● ON TABLET", "#0D2B24", "#10B981", "#34D399", font_size=9.5, pad_v=2, pad_h=7, radius=4, name="tv-desktop-only · On Tablet"))
    cmds.extend([
        n_text(None, title, {"$ref": col}, {"fontSize": 13, "fontStyle": "SemiBold", "fill": "#FFFFFF", "sizingH": "fill"}),
        n_text(None, status_txt, {"$ref": col}, {"fontSize": 11, "fontStyle": "Medium", "fill": "#34D399", "sizingH": "fill"}),
        n_frame(bar, "Transfer Progress Track", {"$ref": col}, width=980, height=6, props={
            "fill": "#05070B", "cornerRadius": 99, "clip": True, "layout": "horizontal", "sizingH": "fill", "sizingV": "fixed",
        }),
        n_frame(f"{bar}_fill", "Transfer Progress Fill" if completed else f"tv-prog-fill-{pct_int} · Transfer Progress Fill", {"$ref": bar}, width=max(40, int(920 * pct)), height=6, props={
            "fill": "#10B981" if completed else "#22D3EE", "cornerRadius": 99,
            "sizingH": "fill" if completed else "fixed", "sizingV": "fixed",
        }),
        n_frame(acts, "Job Actions", {"$ref": alias}, width=260, height=34, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
    ])
    if completed:
        cmds.extend(tv_pill(
            open_alias, {"$ref": acts}, f"Open {dest_cat}",
            fill="#10B981", stroke="#10B981", text_color="#05070B",
            font_size=11.5, pad_v=7, pad_h=14, radius=8,
            name=f"Btn · Open {dest_cat}",
        ))
        cmds.extend(tv_pill(
            None, {"$ref": acts}, "🗑 Delete Locally",
            fill="#2C0F18", stroke="#E11D48", text_color="#FDA4AF",
            font_size=11, pad_v=7, pad_h=12, radius=8,
        ))
    else:
        cmds.extend(tv_pill(
            None, {"$ref": acts}, "✕ Cancel",
            fill="#2C0F18", stroke="#E11D48", text_color="#FDA4AF",
            font_size=11.5, pad_v=7, pad_h=14, radius=8,
        ))
    return cmds


def build_shield_s02_4() -> list[dict]:
    """02.4 · TorrentLeechHubView Active Transfer & Google Drive Sync Queue (TorrentLeechViews.kt lines 1569–1815)."""
    p = "s02_4"
    rid, cmds = build_tv_root_shell(p, "02.4 · Seedbox Active Transfer & rclone Google Drive Sync Queue", x=1740, y=1144, bg="#06080D", border="#232F46")
    cmds.extend(shield_top_console_bar(p, {"$ref": rid}, is_alucard=False, drive_active=True, now_playing="Arcane • S01E02"))
    cmds.extend(shield_mobile_library_pills(p, {"$ref": rid}, active_key="tl"))

    split = f"{p}_split"
    rpane = f"{p}_rpane"
    qbody = f"{p}_qbody"
    qhdr = f"{p}_qhdr"
    qr = f"{p}_qr"

    cmds.append(n_frame(split, "tv-split-lib · Queue Body", {"$ref": rid}, width=1600, height=844, props={
        "fill": "#06080D", "layout": "horizontal", "padding": [9, 14, 9, 14], "gap": 10, "sizingH": "fill", "sizingV": "fill",
    }))
    cmds.extend(shield_library_sidebar(p, {"$ref": split}, active_key="tl"))

    cmds.extend([
        n_frame(rpane, "tv-right-pane · TorrentLeech Queue Tab", {"$ref": split}, width=1374, height=826, props={
            "fill": "#05070B", "stroke": "#24314D", "strokeWeight": 1, "cornerRadius": 10, "clip": True,
            "layout": "vertical", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        *_tl_sticky_header_and_telemetry(p, {"$ref": rpane}, active_tab="queue"),
        n_frame(qbody, "Queue Body", {"$ref": rpane}, width=1374, height=742, props={
            "fill": "none", "layout": "vertical", "padding": [14, 16, 14, 16], "gap": 10, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(qhdr, "Queue Section Header", {"$ref": qbody}, width=1342, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "SEEDBOX & DRIVE UPLOAD QUEUE", {"$ref": qhdr}, {"fontSize": 12, "fontStyle": "Bold", "fill": "#34D399", "letterSpacing": 0.6, "sizingH": "fill"}),
        n_frame(qr, "Queue Header Actions", {"$ref": qhdr}, width=240, height=30, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": qr}, "↻ Refresh", "#0F1522", "#24314D", "#CBD5E1", font_size=11, pad_v=5, pad_h=11, radius=8, name="tv-desktop-only · Refresh Queue"),
        *tv_pill(f"{p}_back_tl", {"$ref": qr}, "‹ Browse", "#0F1522", "#24314D", "#CBD5E1", font_size=11, pad_v=5, pad_h=11, radius=8, name="Btn · Back to Browse"),
        *_tl_queue_job_card(f"{p}_j1", {"$ref": qbody}, "UPLOADING TO DRIVE", "#FBBF24", "Movies", "82.5 GB", True, "Oppenheimer.2023.2160p.UHD.BluRay.REMUX.HEVC.TrueHD.7.1.Atmos-FGT", "rclone copy → gdrive:Movies/Oppenheimer  •  74.2%  (68.4 MB/s)", 0.74, completed=False),
        *_tl_queue_job_card(f"{p}_j2", {"$ref": qbody}, "✓ COMPLETED", "#34D399", "Anime", "16.8 GB", True, "Arcane.S01.COMPLETE.1080p.NF.WEB-DL.DDP5.1.H.264-FLUX", "Synced to Google Drive (Anime)  •  Indexed in Media Library", 1.0, completed=True, open_alias=f"{p}_open_vod"),
    ])
    return cmds


# ----------------------------------------------------------------------------
# 03.1, 03.2 & Modals 03.M1–03.M3 — FullscreenPlayerScreen (MainActivity.kt)
# ----------------------------------------------------------------------------

def build_shield_s03_1() -> list[dict]:
    """03.1 · FullscreenPlayerScreen Live TV Mode (MainActivity.kt lines 4800–4843 & 5208–5410)."""
    p = "s03_1"
    rid, cmds = build_tv_root_shell(p, "03.1 · Fullscreen Live TV ExoPlayer Theater + Broadcast OSD", x=60, y=160, bg="#06080D", border="#232F46")
    top = f"{p}_top"
    stage = f"{p}_stage"
    osd = f"{p}_osd"
    info = f"{p}_info"
    logo = f"{p}_logo"
    icol = f"{p}_icol"
    meta = f"{p}_meta"
    ctrls = f"{p}_ctrls"

    cmds.extend([
        n_frame(top, "Top Player Overlay Bar", {"$ref": rid}, width=1600, height=56, props={
            "fill": "#090D15", "layout": "horizontal", "padding": [12, 24, 12, 24], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_exit", {"$ref": top}, "‹ Guide", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=7, pad_h=14, radius=11, name="TvActionButton · Guide"),
        n_frame(f"{p}_tr", "Top Right Controls", {"$ref": top}, width=260, height=34, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_drw", {"$ref": f"{p}_tr"}, "☰ Channels", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=7, pad_h=14, radius=11, name="TvActionButton · Quick Channels"),
        *tv_pill(None, {"$ref": f"{p}_tr"}, "⟳ Portrait", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=7, pad_h=14, radius=11, name="tv-desktop-only · Rotate"),

        n_frame(stage, "ExoPlayer 16:9 SurfaceView Stage", {"$ref": rid}, width=1600, height=674, props={
            "fill": "#06080D", "layout": "vertical", "padding": [16, 20, 16, 20], "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "fill",
        }),
        n_text(None, "▶  Media3 ExoPlayer  •  1080p60 Direct HLS Surface", {"$ref": stage}, {"fontSize": 15, "fontStyle": "SemiBold", "fill": "#475569", "sizingH": "fill", "textAlign": "center"}),

        n_frame(osd, "Bottom Live Channel OSD Banner", {"$ref": rid}, width=1600, height=170, props={
            "fill": "#090D15", "stroke": "#232F46", "strokeWeight": 1,
            "layout": "vertical", "padding": [16, 20, 18, 20], "gap": 14, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(info, "Channel Badge & EPG Row", {"$ref": osd}, width=1544, height=56, props={
            "fill": "none", "layout": "horizontal", "gap": 14, "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(logo, "ChannelLogoBadge (54dp)", {"$ref": info}, width=54, height=54, props={
            "fill": "#06080D", "stroke": "#232F46", "strokeWeight": 1, "cornerRadius": 12,
            "layout": "horizontal", "mainAlign": "center", "crossAlign": "center", "sizingH": "fixed", "sizingV": "fixed",
        }),
        n_text(None, "NB", {"$ref": logo}, {"fontSize": 15, "fontStyle": "Bold", "fill": "#22D3EE"}),
        n_frame(icol, "Title & Live Metadata", {"$ref": info}, width=1200, height=52, props={
            "fill": "none", "layout": "vertical", "gap": 5, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "#15  NBA TV   ★", {"$ref": icol}, {"fontSize": 21, "fontStyle": "Bold", "fill": "#F1F5F9", "sizingH": "fill"}),
        n_frame(meta, "Live Status Row", {"$ref": icol}, width=760, height=22, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": meta}, "● LIVE", "#22C55E", "none", "#000000", font_size=10.5, pad_v=2, pad_h=7, radius=4, stroke_w=0),
        n_text(None, "NBA", {"$ref": meta}, {"fontSize": 13.5, "fontStyle": "SemiBold", "fill": "#22D3EE"}),
        n_text(None, "1080p60", {"$ref": meta}, {"fontSize": 13, "fontStyle": "Bold", "fill": "#F59E0B"}),
        n_text(None, "•  NBA GameTime Studio Live", {"$ref": meta}, {"fontSize": 14, "fill": "#94A3B8"}, name="tv-desktop-only · Now Playing"),

        n_frame(ctrls, "TvActionButton Controls Row", {"$ref": osd}, width=1544, height=40, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_guide2", {"$ref": ctrls}, "☰ Guide", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=12, radius=11),
        *tv_pill(f"{p}_ql2", {"$ref": ctrls}, "◀ Quick List", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=12, radius=11, name="tv-desktop-only · Quick List"),
        *tv_pill(None, {"$ref": ctrls}, "⏮", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=11, radius=11),
        *tv_pill(None, {"$ref": ctrls}, "⏸ Pause", "#0F2226", "#14B8A6", "#22D3EE", font_size=11.5, pad_v=8, pad_h=14, radius=11, stroke_w=1.5),
        *tv_pill(None, {"$ref": ctrls}, "⏭", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=11, radius=11),
        *tv_pill(None, {"$ref": ctrls}, "★ Favorited", "#0F141F", "#232F46", "#F59E0B", font_size=11.5, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Fav"),
        *tv_pill(f"{p}_net", {"$ref": ctrls}, "📡 Net", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=12, radius=11, name="TvActionButton · Net Diagnostics"),
        *tv_pill(None, {"$ref": ctrls}, "⛶ Fit", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Fit"),
    ])
    return cmds


def build_shield_s03_2() -> list[dict]:
    """03.2 · FullscreenPlayerScreen VOD Mode + InteractiveVodSeekBar (MainActivity.kt lines 4964–5205)."""
    p = "s03_2"
    rid, cmds = build_tv_root_shell(p, "03.2 · Fullscreen VOD Cinema Player + Interactive Seek Bar", x=1740, y=160, bg="#06080D", border="#232F46")
    top = f"{p}_top"
    stage = f"{p}_stage"
    osd = f"{p}_osd"
    trow = f"{p}_trow"
    tcol = f"{p}_tcol"
    msub = f"{p}_msub"
    seek = f"{p}_seek"
    ctrls = f"{p}_ctrls"

    cmds.extend([
        n_frame(top, "Top VOD Overlay Bar", {"$ref": rid}, width=1600, height=56, props={
            "fill": "#090D15", "layout": "horizontal", "padding": [12, 24, 12, 24], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_lib", {"$ref": top}, "‹ Library", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=7, pad_h=14, radius=11, name="TvActionButton · Library"),
        *tv_pill(None, {"$ref": top}, "⟳ Portrait", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=7, pad_h=14, radius=11, name="tv-desktop-only · Rotate"),

        n_frame(stage, "ExoPlayer 4K Cinema SurfaceView Stage", {"$ref": rid}, width=1600, height=654, props={
            "fill": "#06080D", "layout": "vertical", "padding": [16, 20, 16, 20], "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "fill",
        }),
        n_text(None, "▶  Media3 ExoPlayer  •  Direct MKV / Dolby Vision Surface", {"$ref": stage}, {"fontSize": 15, "fontStyle": "SemiBold", "fill": "#475569", "sizingH": "fill", "textAlign": "center"}),

        n_frame(osd, "Bottom VOD OSD & Seek Controls", {"$ref": rid}, width=1600, height=190, props={
            "fill": "#090D15", "stroke": "#232F46", "strokeWeight": 1,
            "layout": "vertical", "padding": [16, 20, 18, 20], "gap": 12, "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(trow, "VOD Title & Timestamp Row", {"$ref": osd}, width=1544, height=46, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(tcol, "Title & Category", {"$ref": trow}, width=1080, height=44, props={
            "fill": "none", "layout": "vertical", "gap": 4, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "Arcane  —  S01E02 • Some Mysteries Are Better Left Unsolved", {"$ref": tcol}, {"fontSize": 18, "fontStyle": "Bold", "fill": "#F1F5F9", "sizingH": "fill"}),
        n_frame(msub, "VOD Metadata Line", {"$ref": tcol}, width=600, height=18, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        n_text(None, "Anime", {"$ref": msub}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#22D3EE"}),
        n_text(None, "1080p", {"$ref": msub}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#F59E0B"}),
        n_text(None, "•  2021 • 44 min • Direct MKV", {"$ref": msub}, {"fontSize": 13, "fill": "#94A3B8"}, name="tv-desktop-only · Subtitle"),
        n_text(None, "18:05 / 44:12", {"$ref": trow}, {"fontSize": 14, "fontStyle": "Bold", "fill": "#F1F5F9"}),

        n_frame(seek, "InteractiveVodSeekBar", {"$ref": osd}, width=1544, height=10, props={
            "fill": "#1E293B", "cornerRadius": 99, "clip": True, "layout": "horizontal", "crossAlign": "center", "sizingH": "fill", "sizingV": "fixed",
        }),
        n_frame(f"{p}_seek_fill", "tv-prog-fill-41 · Seek Progress Fill (41%)", {"$ref": seek}, width=630, height=10, props={
            "fill": "#22D3EE", "cornerRadius": 99, "sizingH": "fixed", "sizingV": "fixed",
        }),

        n_frame(ctrls, "VOD TvActionButton Row", {"$ref": osd}, width=1544, height=40, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_lib2", {"$ref": ctrls}, "⬅ Library", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=11, radius=11),
        *tv_pill(None, {"$ref": ctrls}, "-15s", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=10, radius=11),
        *tv_pill(None, {"$ref": ctrls}, "⏸ Pause", "#0F2226", "#14B8A6", "#22D3EE", font_size=11.5, pad_v=8, pad_h=14, radius=11, stroke_w=1.5),
        *tv_pill(None, {"$ref": ctrls}, "+30s", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=10, radius=11),
        *tv_pill(f"{p}_next", {"$ref": ctrls}, "⏭ Next", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=8, pad_h=11, radius=11, name="TvActionButton · Next Ep"),
        *tv_pill(None, {"$ref": ctrls}, "🔊 English DDP", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Audio"),
        *tv_pill(None, {"$ref": ctrls}, "💬 English SRT", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Subtitles"),
        *tv_pill(None, {"$ref": ctrls}, "⏮ Restart", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Restart"),
        *tv_pill(None, {"$ref": ctrls}, "🔄 Transcode", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Transcode"),
        *tv_pill(None, {"$ref": ctrls}, "⛶ Fit", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=8, pad_h=13, radius=11, name="tv-desktop-only · Fit"),
    ])
    return cmds


def _tv_modal_shell(prefix: str, frame_name: str, badge: str, title: str, x: int, y: int, w: int = 640, h: int = 520, stroke: str = "#14B8A6") -> tuple[str, list[dict]]:
    """Matches BgPanel (#0B0F17) + 1.5dp AccentTeal (#14B8A6) modal dialogs in MainActivity.kt lines 5700–6005."""
    rid = f"{prefix}_root"
    hdr = f"{prefix}_hdr"
    hcol = f"{prefix}_hcol"
    body = f"{prefix}_body"
    cmds = [
        n_frame(rid, frame_name, None, width=w, height=h, x=x, y=y, props={
            "fill": "#0B0F17", "cornerRadius": 16, "stroke": stroke, "strokeWeight": 1.5,
            "clip": True, "layout": "vertical", "gap": 0,
        }),
        n_frame(hdr, "Modal Header", {"$ref": rid}, width=w, height=56, props={
            "fill": "#06080D", "stroke": "#232F46", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 18, 10, 18], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(hcol, "Title Stack", {"$ref": hdr}, width=w - 110, height=34, props={
            "fill": "none", "layout": "vertical", "gap": 2, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, badge, {"$ref": hcol}, {"fontSize": 9.5, "fontStyle": "Bold", "fill": stroke}),
        n_text(None, title, {"$ref": hcol}, {"fontSize": 16, "fontStyle": "Bold", "fill": "#F1F5F9"}),
        *tv_pill(f"{prefix}_close", {"$ref": hdr}, "✕", "#0F141F", "#232F46", "#CBD5E1", font_size=12, pad_v=6, pad_h=11, radius=999, name="Btn · Close Modal"),
        n_frame(body, "modal-content", {"$ref": rid}, width=w, height=h - 56, props={
            "fill": "none", "layout": "vertical", "padding": [16, 18, 16, 18], "gap": 10, "sizingH": "fill", "sizingV": "fill",
        }),
    ]
    return body, cmds


def build_shield_modals() -> tuple[list[dict], list[dict], list[dict]]:
    # 03.M1 · QuickChannelDrawer (MainActivity.kt lines 5556–5690)
    b1, c1 = _tv_modal_shell("m03_1", "03.M1 · Quick Channel Surf Overlay Drawer", "QUICKCHANNELDRAWER", "NBA   •   ▶ / Back to Close", x=60, y=1144, w=420, h=560, stroke="#232F46")
    c1.extend([
        *shield_channel_row("m03_1_c1", {"$ref": b1}, "015", "NB", "NBA TV", "LIVE NOW  •  ●", "PLAYING", True, True, "#22D3EE", playing=True),
        *shield_channel_row("m03_1_c2", {"$ref": b1}, "155", "NB", "NBA: Celtics vs Knicks", "LIVE  •  Q3 04:18", "155", True, False, "#22D3EE"),
        *shield_channel_row("m03_1_c3", {"$ref": b1}, "156", "NB", "NBA: Rockets vs Nuggets", "LIVE  •  Q2 08:42", "156", True, False, "#22D3EE"),
        *shield_channel_row("m03_1_c4", {"$ref": b1}, "157", "NB", "NBA: Lakers vs Warriors", "10:00 PM ET", "157", False, False, "#22D3EE"),
        *tv_pill("m03_1_cls", {"$ref": b1}, "▶ / Back  •  Close Quick Drawer", "#0F141F", "#232F46", "#CBD5E1", font_size=12, pad_v=10, pad_h=16, radius=11, extra_props={"sizingH": "fill"}, name="Btn · Close Drawer"),
    ])

    # 03.M2 · NetDiagnosticsModal (MainActivity.kt lines 5700–5850)
    b2, c2 = _tv_modal_shell("m03_2", "03.M2 · Network Origin & Relay Diagnostics Modal", "NETDIAGNOSTICSMODAL", "📡  Shield TV Network Diagnostics", x=540, y=1144, w=640, h=520, stroke="#14B8A6")
    c2.extend([
        *shield_channel_row("m03_2_r1", {"$ref": b2}, "21ms", "TLS", "Primary Origin (aminra.xyz:8443)", "Connected (21 ms)  •  HTTP/2 200 OK", "ACTIVE", True, True, "#14B8A6"),
        *shield_channel_row("m03_2_r2", {"$ref": b2}, "34ms", "US", "US Relay Edge", "Connected (34 ms)  •  Failover Ready", "READY", False, False, "#14B8A6"),
        *shield_channel_row("m03_2_r3", {"$ref": b2}, "18ms", "DRV", "Google Drive & Seedbox Gateway", "Connected (18 ms)  •  SM-X900 Online", "ACTIVE", False, False, "#14B8A6"),
        n_frame("m03_2_btns", "Modal Buttons", {"$ref": b2}, width=604, height=40, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill("m03_2_retest", {"$ref": "m03_2_btns"}, "↻ Re-Test Routes", "#0F2226", "#14B8A6", "#22D3EE", font_size=12, pad_v=10, pad_h=18, radius=11),
        *tv_pill("m03_2_cls", {"$ref": "m03_2_btns"}, "Close", "#0F141F", "#232F46", "#F1F5F9", font_size=12, pad_v=10, pad_h=18, radius=11, name="Btn · Close"),
    ])

    # 03.M3 · AppUpdateModal (MainActivity.kt lines 5860–6005)
    b3, c3 = _tv_modal_shell("m03_3", "03.M3 · In-App Self-Updater OTA APK Modal", "APPUPDATEMODAL", "⬇️  Hextech IPTV — App Update", x=1240, y=1144, w=640, h=500, stroke="#14B8A6")
    c3.extend([
        n_frame("m03_3_cmp", "Version Comparison Card (#141B29)", {"$ref": b3}, width=604, height=96, props={
            "fill": "#141B29", "stroke": "#232F46", "strokeWeight": 1, "cornerRadius": 12,
            "layout": "vertical", "padding": [14, 16, 14, 16], "gap": 8, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "Installed on Shield TV:   v2.8.0 (build 28)", {"$ref": "m03_3_cmp"}, {"fontSize": 13.5, "fontStyle": "SemiBold", "fill": "#94A3B8"}),
        n_text(None, "Latest on Server:           v2.9.0 (build 29)  •  Update Ready", {"$ref": "m03_3_cmp"}, {"fontSize": 14.5, "fontStyle": "Bold", "fill": "#22C55E"}),
        n_text(None, "Includes 5-column Google Drive poster grid, Cinema Noir VOD details & TorrentLeech VIP seedbox queue.", {"$ref": b3}, {"fontSize": 12.5, "fill": "#94A3B8", "sizingH": "fill"}),
        n_frame("m03_3_btns", "Updater Buttons Row", {"$ref": b3}, width=604, height=42, props={
            "fill": "none", "layout": "horizontal", "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": "m03_3_btns"}, "Network Test", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=10, pad_h=12, radius=11, name="tv-desktop-only · Net Test"),
        *tv_pill(None, {"$ref": "m03_3_btns"}, "Check Again", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=10, pad_h=12, radius=11),
        *tv_pill("m03_3_dl", {"$ref": "m03_3_btns"}, "⬇️ Install v2.9.0", "#0F2226", "#14B8A6", "#22D3EE", font_size=11.5, pad_v=10, pad_h=16, radius=11, stroke_w=1.5, name="Btn · Install Update"),
        *tv_pill("m03_3_cls", {"$ref": "m03_3_btns"}, "Close", "#0F141F", "#232F46", "#F1F5F9", font_size=11.5, pad_v=10, pad_h=12, radius=11, name="Btn · Close"),
    ])
    return c1, c2, c3


def get_hextech_shield_tv_spec() -> dict:
    m1, m2, m3 = build_shield_modals()
    return {
        "id": "hextech-shield-tv",
        "brand": "HEXTECH TV",
        "is_tv_16_9": True,
        "banner_width": 3280,
        "pal": {
            "page": "#04060A", "bg": "#06080D", "panel": "#0B0F17", "card": "#141B29",
            "border": "#232F46", "accent": "#14B8A6", "accent2": "#F59E0B",
            "text": "#F1F5F9", "muted": "#94A3B8", "btnText": "#06080D",
        },
        "subtitle": "16:9 Android Shield TV Compose Application (1600×900) · Exact AppTheme.kt, ChannelGuideScreen, SportsArenaMatchupSlate, 5-Col MediaLibraryTileCard & TorrentLeechHubView",
        "arch_rows": [
            ("Theme Palettes", "AppTheme.kt · HextechThemePalette (#06080D/#0B0F17/#14B8A6/#22D3EE) & Alucard (#E8C55A)"),
            ("Live TV & Arena", "ChannelGuideScreen (244dp Sidebar + ChannelListRow) & Horizontal SportsArenaMatchupSlate"),
            ("Media Library", "DriveMediaBrowserPane (188dp Sidebar + 5-Col Portrait MediaLibraryTileCard) & Cinema Noir Details"),
            ("Seedbox & Player", "TorrentLeechHubView (VIP Browse + Queue) & Media3 ExoPlayer FullscreenPlayerScreen"),
        ],
        "components": [
            {"component": "Chrome/TopBroadcastHeader", "name": "TopBroadcastHeader", "importPath": "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "summary": "BgPanel (#0B0F17) top console bar with BrandProviderSwitchButton, SegmentedModeIcons [📺|📖], NowPlayingHeaderPill & TvActionButtons.", "template": "BrandProviderSwitchButton(isAlucard = isAlucardMode.value)"},
            {"component": "Guide/ChannelListRow", "name": "ChannelListRow", "importPath": "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "summary": "12dp SurfaceElevated (#0F141F) channel row with 46dp ChannelLogoBadge, PLAYING badge, EPG line & category pill.", "template": "ChannelListRow(channel = ch, displayNumber = ch.id, isFavorite = isFav)"},
            {"component": "Arena/SportsArenaMatchupSlate", "name": "SportsArenaMatchupSlate", "importPath": "app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt", "summary": "16dp full-width horizontal matchup slate (#101726) with 132dp status column, stacked team score rows & inline feeds drawer.", "template": "SportsArenaMatchupSlate(game = gm, expanded = isExpanded)"},
            {"component": "Library/MediaLibraryTileCard", "name": "MediaLibraryTileCard", "importPath": "app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt", "summary": "10dp 5-column portrait poster card (#141B29, 0.70 aspect #0E1729 artwork, #090E1A badges, 3.5dp resume bar & fixed 48dp footer).", "template": "MediaLibraryTileCard(item = mediaItem, onClick = { openItem(mediaItem) })"},
            {"component": "TorrentLeech/TorrentLeechHubView", "name": "TorrentLeechHubView", "importPath": "app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt", "summary": "OLED #05070B/#0A0E17 VIP seedbox console with sticky search+GO bar, telemetry strip, 42-subcat filter ribbon & transfer queue.", "template": "TorrentLeechHubView(libraryRepo = repo, tlStatus = status)"},
            {"component": "Player/FullscreenPlayerScreen", "name": "FullscreenPlayerScreen", "importPath": "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "summary": "Media3 ExoPlayer 16:9 theater with Live Channel OSD, InteractiveVodSeekBar, QuickChannelDrawer, NetDiagnostics & AppUpdate modals.", "template": "FullscreenPlayerScreen(playerEngine = playerEngine)"},
        ],
        "pages": [
            {
                "name": "01 · Live TV Guide, Alucard Relay & Sports Arena",
                "banner": ("01 · 16:9 SHIELD TV BROADCAST CONSOLE — LIVE TV GUIDE (NBA), ALUCARD US RELAY & SPORTS ARENA", "Derived 100% from AppTheme.kt, MainActivity.kt & SportsArenaViews.kt (Hextech/Alucard palettes, 244dp CategorySidebar, ChannelListRow & horizontal SportsArenaMatchupSlate)."),
                "frames": [
                    {
                        "code": "01.1", "p": "s01_1", "kind": "custom_tv",
                        "title": "01.1 · Hextech Live TV Guide (NBA · 16:9 Shield TV Console)", "route": "guide://hextech/nba",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/DeviceAdaptation.kt", "app/src/main/java/com/hextech/shield/iptv/AppTheme.kt"],
                        "raw_cmds": build_shield_s01_1,
                    },
                    {
                        "code": "01.2", "p": "s01_2", "kind": "custom_tv",
                        "title": "01.2 · Alucard US Relayed Broadcast Console (#E8C55A)", "route": "guide://alucard/us-relay",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/AppTheme.kt"],
                        "raw_cmds": build_shield_s01_2,
                    },
                    {
                        "code": "01.3", "p": "s01_3", "kind": "custom_tv",
                        "title": "01.3 · Sports Arena Live Scoreboard (⬡ NBA ARENA Schedule)", "route": "arena://schedule",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                        "raw_cmds": build_shield_s01_3,
                    },
                    {
                        "code": "01.4", "p": "s01_4", "kind": "custom_tv",
                        "title": "01.4 · Sports Arena Expanded Multi-Feed Stream Selector", "route": "arena://game/feeds",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/SportsArenaViews.kt"],
                        "raw_cmds": build_shield_s01_4,
                    },
                ],
            },
            {
                "name": "02 · Google Drive VOD Library & TorrentLeech Seedbox",
                "banner": ("02 · GOOGLE DRIVE MEDIA LIBRARY (5-COLUMN PORTRAIT POSTER GRID), CINEMA NOIR DETAILS & TORRENTLEECH VIP", "Derived 100% from MediaLibraryViews.kt, initial_library.json & TorrentLeechViews.kt (188dp Library Sidebar, GridCells.Fixed(5) MediaLibraryTileCard, Cinema Noir Details & VIP Seedbox)."),
                "frames": [
                    {
                        "code": "02.1", "p": "s02_1", "kind": "custom_tv",
                        "title": "02.1 · Google Drive Media Library (Movies / Shows / Anime Poster Grid)", "route": "drive://library",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt", "app/src/main/java/com/hextech/shield/iptv/LibraryModels.kt", "app/src/main/assets/initial_library.json"],
                        "raw_cmds": build_shield_s02_1,
                    },
                    {
                        "code": "02.2", "p": "s02_2", "kind": "custom_tv",
                        "title": "02.2 · VOD Title Details, Track Prefs & Episode Picker", "route": "drive://series/episodes",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MediaLibraryViews.kt"],
                        "raw_cmds": build_shield_s02_2,
                    },
                    {
                        "code": "02.3", "p": "s02_3", "kind": "custom_tv",
                        "title": "02.3 · TorrentLeech VIP Seedbox Hub (9 Groups · 42 Subcategories)", "route": "torrentleech://browse",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt"],
                        "raw_cmds": build_shield_s02_3,
                    },
                    {
                        "code": "02.4", "p": "s02_4", "kind": "custom_tv",
                        "title": "02.4 · Seedbox Active Transfer & rclone Google Drive Sync Queue", "route": "torrentleech://queue",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/TorrentLeechViews.kt"],
                        "raw_cmds": build_shield_s02_4,
                    },
                ],
            },
            {
                "name": "03 · ExoPlayer Fullscreen HUD & System Overlays",
                "banner": ("03 · FULLSCREEN 16:9 MEDIA3 EXOPLAYER CINEMA OSD, QUICK CHANNEL DRAWER, NET DIAGNOSTICS & APP UPDATE", "Derived 100% from FullscreenPlayerScreen, QuickChannelDrawer, NetDiagnosticsModal & AppUpdateModal in MainActivity.kt."),
                "frames": [
                    {
                        "code": "03.1", "p": "s03_1", "kind": "custom_tv",
                        "title": "03.1 · Fullscreen Live TV ExoPlayer Theater + Broadcast OSD", "route": "player://live",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/ShieldPlayerEngine.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                        "raw_cmds": build_shield_s03_1,
                    },
                    {
                        "code": "03.2", "p": "s03_2", "kind": "custom_tv",
                        "title": "03.2 · Fullscreen VOD Cinema Player + Interactive Seek Bar", "route": "player://vod",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/ShieldPlayerEngine.kt", "app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                        "raw_cmds": build_shield_s03_2,
                    },
                    {
                        "code": "03.M1", "p": "m03_1", "kind": "custom_tv",
                        "title": "03.M1 · Quick Channel Surf Overlay Drawer", "route": "overlay:QuickChannelDrawer",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                        "raw_cmds": lambda _c=m1: _c,
                    },
                    {
                        "code": "03.M2", "p": "m03_2", "kind": "custom_tv",
                        "title": "03.M2 · Network Origin & Relay Diagnostics Modal", "route": "overlay:NetworkProbeModal",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt"],
                        "raw_cmds": lambda _c=m2: _c,
                    },
                    {
                        "code": "03.M3", "p": "m03_3", "kind": "custom_tv",
                        "title": "03.M3 · In-App Self-Updater OTA APK Modal", "route": "overlay:SelfUpdateModal",
                        "files": ["app/src/main/java/com/hextech/shield/iptv/MainActivity.kt", "app/src/main/java/com/hextech/shield/iptv/AppUpdater.kt"],
                        "raw_cmds": lambda _c=m3: _c,
                    },
                ],
            },
        ],
        "links": [
            # 01.1 Live TV Guide
            ("nav", "s01_1_btn_provider", "s01_2_root"),
            ("nav", "s01_1_tab_drive", "s02_1_root"),
            ("nav", "s01_1_hdr_np_resume", "s03_1_root"),
            ("ovl", "s01_1_btn_update", "m03_3_root"),
            ("nav", "s01_1_btn_schedule", "s01_3_root"),
            ("nav", "s01_1_ch1", "s03_1_root"),
            ("nav", "s01_1_ch2", "s03_1_root"),
            ("nav", "s01_1_ch3", "s03_1_root"),
            ("nav", "s01_1_ch4", "s03_1_root"),
            ("nav", "s01_1_ch5", "s03_1_root"),
            ("nav", "s01_1_ch6", "s03_1_root"),
            ("nav", "s01_1_mini_theater", "s03_1_root"),
            # 01.2 Alucard Mode
            ("nav", "s01_2_btn_provider", "s01_1_root"),
            ("nav", "s01_2_tab_drive", "s02_1_root"),
            ("ovl", "s01_2_btn_update", "m03_3_root"),
            ("nav", "s01_2_ch1", "s03_1_root"),
            ("nav", "s01_2_ch2", "s03_1_root"),
            ("nav", "s01_2_mini_theater", "s03_1_root"),
            # 01.3 Sports Arena Schedule
            ("nav", "s01_3_btn_provider", "s01_2_root"),
            ("nav", "s01_3_tab_drive", "s02_1_root"),
            ("nav", "s01_3_btn_channels", "s01_1_root"),
            ("nav", "s01_3_gm1", "s01_4_root"),
            ("nav", "s01_3_gm2", "s01_4_root"),
            ("nav", "s01_3_gm3", "s01_4_root"),
            ("nav", "s01_3_gm4", "s01_4_root"),
            ("nav", "s01_3_mini_theater", "s03_1_root"),
            # 01.4 Expanded Matchup Feeds
            ("nav", "s01_4_back", "s01_3_root"),
            ("nav", "s01_4_f1", "s03_1_root"),
            ("nav", "s01_4_f2", "s03_1_root"),
            ("nav", "s01_4_f3", "s03_1_root"),
            ("nav", "s01_4_f4", "s03_1_root"),
            ("nav", "s01_4_mini_theater", "s03_1_root"),
            # 02.1 Google Drive Media Library (10 real titles + sidebar)
            ("nav", "s02_1_tab_livetv", "s01_1_root"),
            ("nav", "s02_1_back_livetv", "s01_1_root"),
            ("nav", "s02_1_sec_tl", "s02_3_root"),
            ("nav", "s02_1_m1", "s03_2_root"),
            ("nav", "s02_1_m2", "s02_2_root"),
            ("nav", "s02_1_m3", "s02_2_root"),
            ("nav", "s02_1_m4", "s02_2_root"),
            ("nav", "s02_1_m5", "s02_2_root"),
            ("nav", "s02_1_m6", "s02_2_root"),
            ("nav", "s02_1_m7", "s02_2_root"),
            ("nav", "s02_1_m8", "s02_2_root"),
            ("nav", "s02_1_s1", "s02_2_root"),
            ("nav", "s02_1_a1", "s02_2_root"),
            # 02.2 VOD Title Details
            ("nav", "s02_2_tab_livetv", "s01_1_root"),
            ("nav", "s02_2_back_livetv", "s01_1_root"),
            ("nav", "s02_2_back", "s02_1_root"),
            ("nav", "s02_2_back2", "s02_1_root"),
            ("nav", "s02_2_tiles", "s02_1_root"),
            ("nav", "s02_2_e1", "s03_2_root"),
            ("nav", "s02_2_e2", "s03_2_root"),
            ("nav", "s02_2_e3", "s03_2_root"),
            ("nav", "s02_2_sec_tl", "s02_3_root"),
            # 02.3 TorrentLeech Seedbox
            ("nav", "s02_3_tab_livetv", "s01_1_root"),
            ("nav", "s02_3_back_livetv", "s01_1_root"),
            ("nav", "s02_3_sec_all", "s02_1_root"),
            ("nav", "s02_3_sec_mov", "s02_1_root"),
            ("nav", "s02_3_btn_queue", "s02_4_root"),
            ("nav", "s02_3_r1", "s02_4_root"),
            ("nav", "s02_3_r2", "s02_4_root"),
            ("nav", "s02_3_r3", "s02_4_root"),
            # 02.4 Seedbox Active Queue
            ("nav", "s02_4_tab_livetv", "s01_1_root"),
            ("nav", "s02_4_back_livetv", "s01_1_root"),
            ("nav", "s02_4_open_vod", "s02_1_root"),
            ("nav", "s02_4_back_tl", "s02_3_root"),
            ("nav", "s02_4_tab_browse", "s02_3_root"),
            # 03.1 & 03.2 Fullscreen Players + Modals
            ("ovl", "s03_1_drw", "m03_1_root"),
            ("ovl", "s03_1_ql2", "m03_1_root"),
            ("ovl", "s03_1_net", "m03_2_root"),
            ("nav", "s03_1_exit", "s01_1_root"),
            ("nav", "s03_1_guide2", "s01_1_root"),
            ("nav", "s03_2_next", "s02_2_root"),
            ("nav", "s03_2_lib", "s02_1_root"),
            ("nav", "s03_2_lib2", "s02_1_root"),
            ("cls", "m03_1_close", None), ("cls", "m03_1_cls", None),
            ("cls", "m03_2_close", None), ("cls", "m03_2_cls", None),
            ("cls", "m03_3_close", None), ("cls", "m03_3_cls", None), ("cls", "m03_3_dl", None),
        ],
        "flows": [
            (1, "s01_1_root", "01 · 16:9 Shield TV Guide & Sports Arena"),
            (2, "s02_1_root", "02 · GDrive 5-Col Poster Grid & TorrentLeech"),
            (3, "s03_1_root", "03 · Fullscreen ExoPlayer Theater OSD"),
        ],
    }


# ============================================================================
# HEXTECH STREAM (hextech_android) — Authentic 16:9 Android TV + Runeterra Hub
# ============================================================================

def stream_topbar(prefix: str, parent_ref, center_title: str, active_view: str = "home") -> list[dict]:
    """Matches /root/hextech_tv/web/index.html + arena.html Runeterra Gold/Cyan TV HUD!"""
    tid = f"{prefix}_topbar"
    lid = f"{prefix}_tleft"
    rid = f"{prefix}_tright"
    gold = "#C89B3C"
    cyan = "#00F5C4"
    return [
        n_frame(tid, "Runeterra / Arena Top HUD Bar", parent_ref, width=1600, height=58, props={
            "fill": "#070C14", "stroke": "#2E2516", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 24, 10, 24], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(lid, "Brand Crest & Nav", {"$ref": tid}, width=560, height=38, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{prefix}_nav_home", {"$ref": lid}, "⬡ HEXTECH STREAM", "#17130C", gold, "#F5D77F", font_size=12.5, pad_v=7, pad_h=14, radius=10, stroke_w=1.5, name="Btn · Hextech Crest Home"),
        n_text(None, center_title, {"$ref": lid}, {"fontSize": 14, "fontStyle": "Bold", "fill": "#F0E6D2"}),
        n_frame(rid, "Right HUD Actions", {"$ref": tid}, width=560, height=36, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{prefix}_nav_arena", {"$ref": rid}, "⚔ Hextech Arena", "#0A2629" if active_view == "arena" else "#101826", cyan if active_view == "arena" else "#263854", cyan if active_view == "arena" else "#CBD5E1", font_size=11.5, pad_v=7, pad_h=13, radius=9, name="tv-desktop-only · Nav Arena"),
        *tv_pill(f"{prefix}_nav_drogon", {"$ref": rid}, "📺 Live Channels", "#0A2629" if active_view == "drogon" else "#101826", cyan if active_view == "drogon" else "#263854", cyan if active_view == "drogon" else "#CBD5E1", font_size=11.5, pad_v=7, pad_h=13, radius=9, name="tv-desktop-only · Nav Channels"),
        *tv_pill(f"{prefix}_nav_vault", {"$ref": rid}, "🏰 Belmont Vault & DVR", "#241B0E" if active_view == "vault" else "#101826", gold if active_view == "vault" else "#263854", "#F5D77F" if active_view == "vault" else "#CBD5E1", font_size=11.5, pad_v=7, pad_h=13, radius=9, name="Btn · Belmont Vault"),
        *tv_pill(f"{prefix}_menu", {"$ref": rid}, "⚙ Server", "#141E30", gold, "#F5D77F", font_size=11.5, pad_v=7, pad_h=13, radius=9, name="Btn · Server Config"),
    ]


def build_stream_s01_1() -> list[dict]:
    """01.1 · Native Android TV 4-Slot Gold PIN Security Gate (activity_main.xml#pinContainer)."""
    p = "s01_1"
    rid, cmds = build_tv_root_shell(p, "01.1 · Native Android TV 4-Slot PIN Gate (activity_main.xml#pinContainer)", x=60, y=160, bg="#04070C", border="#C89B3C")
    top = f"{p}_top"
    center = f"{p}_center"
    card = f"{p}_card"
    boxes = f"{p}_boxes"
    gold = "#C89B3C"

    cmds.extend([
        n_frame(top, "Chromeless Fullscreen TV Status Strip", {"$ref": rid}, width=1600, height=48, props={
            "fill": "#070C14", "stroke": "#1E293B", "strokeWeight": 1,
            "layout": "horizontal", "padding": [8, 24, 8, 24], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "com.hextech.stream  •  Android TV Leanback + Mobile Wrapper", {"$ref": top}, {"fontSize": 11.5, "fontStyle": "Bold", "fill": gold}),
        n_frame(f"{p}_tr", "Top Actions", {"$ref": top}, width=320, height=32, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_srv", {"$ref": f"{p}_tr"}, "⚙ MENU · Server URL", "#141D2E", gold, "#F5D77F", font_size=11, pad_v=5, pad_h=12, radius=8, name="Btn · Server Endpoint"),
        *tv_pill(f"{p}_err", {"$ref": f"{p}_tr"}, "⚠ Offline / PiP View", "#141D2E", "#334155", "#94A3B8", font_size=11, pad_v=5, pad_h=12, radius=8, name="Btn · Error & PiP"),
        n_frame(center, "PIN Gate Centered Stage", {"$ref": rid}, width=1600, height=852, props={
            "fill": "#04070C", "layout": "vertical", "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(card, "PIN Security Card (#pinContainer)", {"$ref": center}, width=520, height=430, props={
            "fill": "#09101C", "stroke": gold, "strokeWeight": 1.5, "cornerRadius": 20,
            "layout": "vertical", "padding": [32, 36, 32, 36], "gap": 16, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        n_text(None, "HEXTECH STREAM", {"$ref": card}, {"fontSize": 26, "fontStyle": "Bold", "fill": "#F5D77F", "letterSpacing": 2.2}),
        n_text(None, "Security Access Gate", {"$ref": card}, {"fontSize": 16, "fontStyle": "Bold", "fill": "#F8FAFC"}),
        n_text(None, "Enter your 4–6 digit Hextech PIN via TV remote or keypad", {"$ref": card}, {"fontSize": 12.5, "fill": "#94A3B8"}),
        n_frame(boxes, "4-Slot PIN Boxes (#pinBoxesLayout)", {"$ref": card}, width=260, height=64, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "mainAlign": "center", "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
    ])
    for idx, ch in enumerate(["●", "●", "●", ""]):
        act = bool(ch)
        bid = f"{p}_pin_{idx}"
        cmds.extend([
            n_frame(bid, f"pinBox{idx+1}", {"$ref": boxes}, width=52, height=60, props={
                "fill": "#17140D" if act else "#0D1626",
                "stroke": "#F5D77F" if act else "#2A3B56",
                "strokeWeight": 2 if act else 1.5,
                "cornerRadius": 12,
                "layout": "horizontal", "mainAlign": "center", "crossAlign": "center",
            }),
            n_text(None, ch or "–", {"$ref": bid}, {"fontSize": 22, "fontStyle": "Bold", "fill": "#F5D77F" if act else "#475569"}),
        ])

    cmds.extend([
        *tv_pill(f"{p}_unlock", {"$ref": card}, "🔓 UNLOCK HEXTECH STREAM", gold, gold, "#04070C", font_size=13.5, pad_v=12, pad_h=36, radius=12, name="Btn · Unlock PIN"),
        n_text(None, "POST https://aminra.xyz/api/pin/verify   •   Offline Secret Fallback Ready", {"$ref": card}, {"fontSize": 11, "fill": "#64748B"}),
    ])
    return cmds


def build_stream_s01_2() -> list[dict]:
    """01.2 · Connection Error Overlay & 16:9 Android Picture-in-Picture Mode."""
    p = "s01_2"
    rid, cmds = build_tv_root_shell(p, "01.2 · Connection Recovery Overlay & 16:9 Picture-in-Picture", x=1740, y=160, bg="#04070C", border="#263854")
    body = f"{p}_body"
    ecard = f"{p}_ecard"
    pip = f"{p}_pip"
    ebtns = f"{p}_ebtns"
    gold = "#C89B3C"

    cmds.extend([
        *stream_topbar(p, {"$ref": rid}, "Native Recovery & Picture-in-Picture", active_view="home"),
        n_frame(body, "tv-cards-row · Split Error & Floating 16:9 PiP Showcase", {"$ref": rid}, width=1600, height=842, props={
            "fill": "#04070C", "layout": "horizontal", "padding": [48, 56, 48, 56], "gap": 36,
            "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(ecard, "Error Overlay (#errorContainer)", {"$ref": body}, width=680, height=340, props={
            "fill": "#0A1220", "stroke": "#293B58", "strokeWeight": 1.5, "cornerRadius": 18,
            "layout": "vertical", "padding": [28, 32, 28, 32], "gap": 14, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "HEXTECH STREAM  •  CONNECTION ISSUE", {"$ref": ecard}, {"fontSize": 20, "fontStyle": "Bold", "fill": "#F5D77F"}),
        n_text(None, "Unable to reach stream gateway (https://aminra.xyz). Check network or switch to Dev (:8766) endpoint.", {"$ref": ecard}, {"fontSize": 13.5, "fill": "#CBD5E1", "sizingH": "fill"}),
        n_frame(ebtns, "Recovery Buttons", {"$ref": ecard}, width=420, height=44, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_retry", {"$ref": ebtns}, "↻ RETRY STREAM HUB", gold, gold, "#04070C", font_size=12.5, pad_v=11, pad_h=22, radius=10, name="Btn · Retry"),
        *tv_pill(f"{p}_cfg", {"$ref": ebtns}, "⚙ SERVER SETTINGS", "#131E30", gold, "#F5D77F", font_size=12.5, pad_v=11, pad_h=20, radius=10, name="Btn · Settings"),
        *tv_pill(f"{p}_back", {"$ref": ebtns}, "← PIN Gate", "#131E30", "#334155", "#94A3B8", font_size=12, pad_v=11, pad_h=16, radius=10, name="Btn · Back to PIN"),
        n_frame(pip, "Android O+ 16:9 Picture-in-Picture Window", {"$ref": body}, width=680, height=382, props={
            "fill": "#081322", "stroke": "#00F5C4", "strokeWeight": 2, "cornerRadius": 18,
            "layout": "vertical", "padding": [22, 26, 22, 26], "mainAlign": "spaceBetween", "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": pip}, "● FLOATING 16:9 PIP WINDOW  (onUserLeaveHint)", "#08292B", "#00F5C4", "#00F5C4", font_size=11, pad_v=5, pad_h=12, radius=8),
        n_text(None, "▶  NBA LIVE  •  Celtics vs Knicks (1080p60 HLS)", {"$ref": pip}, {"fontSize": 18, "fontStyle": "Bold", "fill": "#F8FAFC"}),
        n_text(None, "TV Remote Media Keys Bridged: PLAY / PAUSE / MEDIA_PLAY_PAUSE → HTML5 <video> + KEYCODE_MENU → ServerConfigDialog", {"$ref": pip}, {"fontSize": 12, "fill": "#94A3B8", "sizingH": "fill"}),
    ])
    return cmds


def build_stream_m01_1() -> list[dict]:
    """01.M1 · ServerConfigDialog (dialog_server_config.xml)."""
    b, cmds = _tv_modal_shell("m01_1", "01.M1 · ServerConfigDialog (Prod vs Dev :8766)", "SERVERCONFIGDIALOG.KT", "Hextech Stream Server Endpoint", x=60, y=1144, w=620, h=480, stroke="#C89B3C")
    gold = "#C89B3C"
    cmds.extend([
        *shield_channel_row("m01_1_url", {"$ref": b}, "URL", "🌐", "https://aminra.xyz", "Active SharedPreferences Endpoint · Auto-upgrades legacy IP to TLS", "ACTIVE", True, True, gold),
        *tv_pill("m01_1_prod", {"$ref": b}, "⬡ Production Preset  (https://aminra.xyz)", gold, gold, "#04070C", font_size=12.5, pad_v=11, pad_h=18, radius=10, extra_props={"sizingH": "fill"}, name="Btn · Prod Preset"),
        *tv_pill("m01_1_dev", {"$ref": b}, "🧪 Dev Sandbox Preset  (http://aminra.xyz:8766)", "#142033", "#00F5C4", "#00F5C4", font_size=12.5, pad_v=11, pad_h=18, radius=10, extra_props={"sizingH": "fill"}, name="Btn · Dev Preset"),
        *tv_pill("m01_1_cls", {"$ref": b}, "Cancel", "#142033", "#334155", "#CBD5E1", font_size=12, pad_v=10, pad_h=16, radius=10, extra_props={"sizingH": "fill"}, name="Btn · Cancel"),
    ])
    return cmds


def build_stream_s02_1() -> list[dict]:
    """02.1 · Runeterra Welcome Hub (/root/hextech_tv/web/index.html#view-home)."""
    p = "s02_1"
    rid, cmds = build_tv_root_shell(p, "02.1 · Runeterra Welcome Hub (web/index.html#view-home)", x=60, y=160, bg="#04070C", border="#2E2516")
    stage = f"{p}_stage"
    lrow = f"{p}_lrow"
    c1 = f"{p}_drg"
    c2 = f"{p}_tun"
    erow = f"{p}_erow"
    gold = "#C89B3C"
    cyan = "#00F5C4"

    cmds.extend([
        *stream_topbar(p, {"$ref": rid}, "Runeterra Gateway  •  Welcome Back", active_view="home"),
        n_frame(stage, "Runeterra Welcome Hero", {"$ref": rid}, width=1600, height=842, props={
            "fill": "#050912", "layout": "vertical", "padding": [44, 80, 44, 80], "gap": 24,
            "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "fill",
        }),
        *tv_pill(None, {"$ref": stage}, "✦  HEXTECH STREAM  •  RUNETERRA REALMS", "#17130C", gold, "#F5D77F", font_size=11, pad_v=5, pad_h=16, radius=999),
        n_text(None, "Welcome Back", {"$ref": stage}, {"fontSize": 34, "fontStyle": "Bold", "fill": "#F0E6D2"}),
        n_text(None, "Choose a realm or broadcast portal to start watching on your TV.", {"$ref": stage}, {"fontSize": 15, "fill": "#94A3B8"}),
        n_frame(lrow, "tv-cards-row · Primary Realm Launchers", {"$ref": stage}, width=1180, height=220, props={
            "fill": "none", "layout": "horizontal", "gap": 24, "mainAlign": "center", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(c1, "Portal · Hextech TV (Drogon + Arena)", {"$ref": lrow}, width=560, height=206, props={
            "fill": "#0C1524", "stroke": cyan, "strokeWeight": 2, "cornerRadius": 18,
            "layout": "vertical", "padding": [24, 28, 24, 28], "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": c1}, "🐉  PRIMARY LIVE REALM", "#08292B", cyan, cyan, font_size=10.5, pad_v=4, pad_h=10, radius=6),
        n_text(None, "Hextech TV & Hextech Arena", {"$ref": c1}, {"fontSize": 22, "fontStyle": "Bold", "fill": "#F8FAFC"}),
        n_text(None, "Live TV  •  5-League Sports Arena (NBA / NFL / NHL / MLB / UFC)  •  PPV Events", {"$ref": c1}, {"fontSize": 13, "fill": "#CBD5E1", "sizingH": "fill"}),
        n_text(None, "Press OK to Enter Hextech Arena →", {"$ref": c1}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": cyan}),
        n_frame(c2, "Portal · Tune Streams (Xtream / Stalker)", {"$ref": lrow}, width=560, height=206, props={
            "fill": "#121018", "stroke": gold, "strokeWeight": 1.5, "cornerRadius": 18,
            "layout": "vertical", "padding": [24, 28, 24, 28], "gap": 10, "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(None, {"$ref": c2}, "🎬  SUMMONER'S RIFT GATEWAY", "#241B0E", gold, "#F5D77F", font_size=10.5, pad_v=4, pad_h=10, radius=6),
        n_text(None, "Tune Streams  (Xtream / Stalker MAG)", {"$ref": c2}, {"fontSize": 22, "fontStyle": "Bold", "fill": "#F0E6D2"}),
        n_text(None, "2-Column Live Channel EPG Browser  •  Movies  •  Series  •  Multi-Portal Scanner", {"$ref": c2}, {"fontSize": 13, "fill": "#CBD5E1", "sizingH": "fill"}),
        n_text(None, "Press OK to Browse Live Channels →", {"$ref": c2}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#F5D77F"}),
        n_frame(erow, "Quick Links Row", {"$ref": stage}, width=880, height=44, props={
            "fill": "none", "layout": "horizontal", "gap": 12, "mainAlign": "center", "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_bel", {"$ref": erow}, "🏰 Belmont Vault (MKV HLS)", "#1A1510", gold, "#F5D77F", font_size=12, pad_v=8, pad_h=16, radius=999, name="Btn · Belmont Vault"),
        *tv_pill(f"{p}_dvr", {"$ref": erow}, "⏺ Live IPTV DVR Recordings", "#101C2E", cyan, cyan, font_size=12, pad_v=8, pad_h=16, radius=999, name="Btn · DVR Recordings"),
        *tv_pill(None, {"$ref": erow}, "★ Favorites", "#101826", "#293B58", "#CBD5E1", font_size=12, pad_v=8, pad_h=16, radius=999, name="tv-desktop-only · Favorites"),
    ])
    return cmds


def build_stream_s02_2() -> list[dict]:
    """02.2 · Hextech Arena 5-League Pennant HUD & Multi-Stream Slate (web/arena.html)."""
    p = "s02_2"
    rid, cmds = build_tv_root_shell(p, "02.2 · Hextech Arena 5-League Sports HUD & Theater (web/arena.html)", x=1740, y=160, bg="#04070C", border="#0AC8B9")
    hdr = f"{p}_ahdr"
    pennants = f"{p}_pennants"
    split = f"{p}_split"
    slate = f"{p}_slate"
    player = f"{p}_player"
    gold = "#C89B3C"
    cyan = "#0AC8B9"

    cmds.extend([
        n_frame(hdr, "Hextech Arena HUD Header (#arenaTopHeader)", {"$ref": rid}, width=1600, height=58, props={
            "fill": "#080D15", "stroke": "#332814", "strokeWeight": 1,
            "layout": "horizontal", "padding": [10, 28, 10, 28], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_back", {"$ref": hdr}, "← Realms", "#101826", gold, "#F0E6D2", font_size=11.5, pad_v=6, pad_h=13, radius=8, name="Btn · Back to Hub"),
        n_text(None, "H E X T E C H    ⬡    A R E N A", {"$ref": hdr}, {"fontSize": 20, "fontStyle": "Bold", "fill": "#F0E6D2", "letterSpacing": 3.0}),
        n_frame(f"{p}_ar", "Arena Right Buttons", {"$ref": hdr}, width=280, height=34, props={
            "fill": "none", "layout": "horizontal", "gap": 8, "crossAlign": "center", "sizingH": "hug", "sizingV": "hug",
        }),
        *tv_pill(f"{p}_drogon", {"$ref": f"{p}_ar"}, "📺 Channel Split", "#0C1828", cyan, cyan, font_size=11, pad_v=6, pad_h=12, radius=8, name="Btn · Channel Browser"),
        *tv_pill(f"{p}_rec", {"$ref": f"{p}_ar"}, "⏺ DVR Vault", "#1C160E", gold, "#F5D77F", font_size=11, pad_v=6, pad_h=12, radius=8, name="Btn · DVR Vault"),
        n_frame(pennants, "tv-poster-row · 5 League Pennants Strip", {"$ref": rid}, width=1600, height=74, props={
            "fill": "#070C14", "stroke": "#1A263A", "strokeWeight": 1,
            "layout": "horizontal", "padding": [12, 28, 12, 28], "gap": 14, "sizingH": "fill", "sizingV": "hug",
        }),
    ])
    for idx, (lg, cnt, act) in enumerate([
        ("🏀  NBA  •  8 GAMES", "4 LIVE", True),
        ("🏈  NFL  •  SLATE", "REDZONE", False),
        ("🏒  NHL  •  6 GAMES", "2 LIVE", False),
        ("⚾  MLB  •  NETWORK", "24/7 HD", False),
        ("🥊  UFC / MMA  •  PPV", "MAIN CARD", False),
    ]):
        pid = f"{p}_lg_{idx}"
        cmds.extend([
            n_frame(pid, f"Pennant · {lg[:12]}", {"$ref": pennants}, width=280, height=48, props={
                "fill": "#0D2429" if act else "#0C131E",
                "stroke": cyan if act else "#243248",
                "strokeWeight": 2 if act else 1,
                "cornerRadius": 11,
                "layout": "horizontal", "padding": [10, 14, 10, 14], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
            }),
            n_text(None, lg, {"$ref": pid}, {"fontSize": 12.5, "fontStyle": "Bold", "fill": "#F8FAFC" if act else "#CBD5E1"}),
            n_text(None, cnt, {"$ref": pid}, {"fontSize": 10.5, "fontStyle": "Bold", "fill": cyan if act else gold}),
        ])

    cmds.extend([
        n_frame(split, "tv-cards-row · Arena Theater + Live Match Slate", {"$ref": rid}, width=1600, height=768, props={
            "fill": "none", "layout": "horizontal", "padding": [20, 28, 20, 28], "gap": 20, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(player, "Arena HLS Theater Player (arena-player.js)", {"$ref": split}, width=920, height=720, props={
            "fill": "#070E1A", "stroke": cyan, "strokeWeight": 1.5, "cornerRadius": 16,
            "layout": "vertical", "padding": [20, 24, 20, 24], "mainAlign": "spaceBetween", "sizingH": "fill", "sizingV": "fill",
        }),
        *tv_pill(None, {"$ref": player}, "● LIVE STREAM  •  BOS CELTICS @ NY KNICKS  •  1080p60 HLS", "#08292B", cyan, cyan, font_size=11, pad_v=5, pad_h=12, radius=8),
        n_text(None, "▶  HEXTECH ARENA THEATER  •  MULTI-MIRROR AUTO-FAILOVER", {"$ref": player}, {"fontSize": 20, "fontStyle": "Bold", "fill": "#F0E6D2"}),
        n_text(None, "Controls: [ Mirror 1: ESPN ]  [ Mirror 2: MSG ]  [ Dim Backdrop ]  [ Fullscreen + Android 16:9 PiP ]", {"$ref": player}, {"fontSize": 12.5, "fill": "#94A3B8", "sizingH": "fill"}),
        n_frame(slate, "Live Matchup Drawer", {"$ref": split}, width=590, height=720, props={
            "fill": "#0A111D", "stroke": "#1F2E47", "strokeWeight": 1, "cornerRadius": 16,
            "layout": "vertical", "padding": [16, 18, 16, 18], "gap": 10, "sizingH": "fill", "sizingV": "fill",
        }),
        n_text(None, "NBA LIVE MATCHUPS & MIRRORS", {"$ref": slate}, {"fontSize": 13, "fontStyle": "Bold", "fill": "#F5D77F", "letterSpacing": 1.0}),
        *shield_channel_row(f"{p}_m1", {"$ref": slate}, "LIVE", "NBA", "BOS Celtics 84 — 81 NY Knicks", "Q3 04:18 · 4 Verified Mirrors", "PLAYING", True, True, cyan),
        *shield_channel_row(f"{p}_m2", {"$ref": slate}, "LIVE", "NBA", "HOU Rockets 58 — 61 DEN Nuggets", "Q2 08:42 · 3 Verified Mirrors", "WATCH", True, False, cyan),
        *shield_channel_row(f"{p}_m3", {"$ref": slate}, "10PM", "TNT", "LAL Lakers @ GSW Warriors", "Tip-Off 10:00 PM ET · 5 Feeds", "SOON", False, False, gold),
        *shield_channel_row(f"{p}_m4", {"$ref": slate}, "10:30", "ESPN", "DAL Mavericks @ PHX Suns", "Tip-Off 10:30 PM ET · 3 Feeds", "SOON", False, False, gold),
    ])
    return cmds


def build_stream_s02_3() -> list[dict]:
    """02.3 · Drogon / Tune 2-Column Live TV Split Browser (#browse-split) & Belmont DVR."""
    p = "s02_3"
    rid, cmds = build_tv_root_shell(p, "02.3 · 2-Column Live TV EPG Split Browser, Belmont Vault & DVR", x=60, y=1144, bg="#04070C", border="#C89B3C")
    split = f"{p}_split"
    rpane = f"{p}_rpane"
    epg = f"{p}_epg"
    clist = f"{p}_clist"
    gold = "#C89B3C"
    cyan = "#00F5C4"

    cmds.extend([
        *stream_topbar(p, {"$ref": rid}, "2-Column Live Channel EPG + Belmont Vault & DVR", active_view="vault"),
        n_frame(split, "tv-split-body", {"$ref": rid}, width=1600, height=842, props={
            "fill": "none", "layout": "horizontal", "gap": 0, "sizingH": "fill", "sizingV": "fill",
        }),
        *shield_category_sidebar(
            p, {"$ref": split}, "REALM GROUPS", "XTREAM + VAULT",
            [
                ("★  Favorites", "12", False, "cat_fav"),
                ("US Sports HD", "64", True, "cat_spt"),
                ("PPV & Combat", "18", False, "cat_ppv"),
                ("US Entertainment", "95", False, "cat_ent"),
                ("🏰 Belmont Vault", "142", False, "cat_bel"),
                ("⏺ DVR Recordings", "8", False, "cat_dvr"),
            ],
            footer_left="DVR Engine", footer_right="1 RECORDING", accent=gold,
        ),
        n_frame(rpane, "tv-right-pane · #browse-items + Belmont DVR", {"$ref": split}, width=1356, height=842, props={
            "fill": "#060B14", "layout": "vertical", "padding": [18, 24, 18, 24], "gap": 14, "sizingH": "fill", "sizingV": "fill",
        }),
        n_frame(epg, "Inline EPG Video Preview & DVR Capture Bar (#browse-player)", {"$ref": rpane}, width=1300, height=132, props={
            "fill": "#0D1626", "stroke": gold, "strokeWeight": 1.5, "cornerRadius": 14,
            "layout": "horizontal", "padding": [16, 22, 16, 22], "mainAlign": "spaceBetween", "crossAlign": "center", "sizingH": "fill", "sizingV": "hug",
        }),
        n_frame(f"{p}_epgl", "EPG Info", {"$ref": epg}, width=820, height=90, props={
            "fill": "none", "layout": "vertical", "gap": 6, "sizingH": "fill", "sizingV": "hug",
        }),
        n_text(None, "🏰 BELMONT VAULT UNLOCKED  +  LIVE IPTV DVR CAPTURE", {"$ref": f"{p}_epgl"}, {"fontSize": 16, "fontStyle": "Bold", "fill": "#F5D77F"}),
        n_text(None, "Active DVR: NBA_BOS_vs_NYK_2026-11-20.mp4 (00:42:18 · 1.9 GB · IPTV User-Agent)  •  library_player.py MKV→HLS Ready", {"$ref": f"{p}_epgl"}, {"fontSize": 12.5, "fill": "#CBD5E1", "sizingH": "fill"}),
        *tv_pill(f"{p}_home", {"$ref": epg}, "← Runeterra Hub", "#17130C", gold, "#F5D77F", font_size=12, pad_v=9, pad_h=16, radius=10, name="Btn · Back to Hub"),
        n_frame(clist, "Channels, Belmont Vault & DVR List", {"$ref": rpane}, width=1300, height=640, props={
            "fill": "none", "layout": "vertical", "gap": 10, "sizingH": "fill", "sizingV": "fill",
        }),
        *shield_channel_row(f"{p}_c1", {"$ref": clist}, "DVR", "⏺", "NBA · Celtics vs Knicks (Recording Live)", "LIVE CAPTURE: dvr_capture.py → /recordings/NBA_BOS_NYK.mp4", "RECORDING", True, True, cyan),
        *shield_channel_row(f"{p}_c2", {"$ref": clist}, "VLT", "🦇", "Castlevania Complete Collection (Belmont Vault)", "Direct Segmented FFmpeg HLS + Multi-Audio Subtitles", "BELMONT HLS", True, False, gold),
        *shield_channel_row(f"{p}_c3", {"$ref": clist}, "101", "ESPN", "ESPN UHD · Drogon Primary Line", "LIVE: NBA Countdown · Click for Plyr Fullscreen + PiP", "US SPORTS", True, False, cyan),
        *shield_channel_row(f"{p}_c4", {"$ref": clist}, "102", "TNT", "TNT Sports 1 · UEFA Champions League", "LIVE: Studio Pregame · 1080p50 HLS", "US SPORTS", True, False, cyan),
    ])
    return cmds


def get_hextech_stream_spec() -> dict:
    return {
        "id": "hextech_android",
        "brand": "HEXTECH STREAM",
        "is_tv_16_9": True,
        "banner_width": 3280,
        "pal": {
            "page": "#030509", "bg": "#04070C", "panel": "#080D15", "card": "#0C1422",
            "border": "#263854", "accent": "#C89B3C", "accent2": "#00F5C4",
            "text": "#F0E6D2", "muted": "#94A3B8", "btnText": "#04070C",
        },
        "subtitle": "16:9 Android TV Leanback & Mobile Stream Client (1600×900) · 4-Slot Gold PIN Gate, ServerConfigDialog, Runeterra Hub, 5-League Hextech Arena & Belmont Vault/DVR",
        "arch_rows": [
            ("Package & TV", "com.hextech.stream · v1.0.4 · Android TV Leanback Banner + 16:9 Chromeless WebView"),
            ("Security Gate", "4-Slot Hextech Gold PIN Gate (#pinContainer) → POST /api/pin/verify + Offline Secret PIN"),
            ("Native TV Bridges", "KEYCODE_MENU → ServerConfigDialog (Prod vs :8766) · Media Keys · Auto 16:9 PiP"),
            ("16:9 Web Realms", "Runeterra Welcome Hub · 5-League Hextech Arena (arena.html) · Drogon Split EPG & Belmont DVR"),
        ],
        "components": [
            {"component": "Native/PinGateView", "name": "PinGateView", "importPath": "app/src/main/res/layout/activity_main.xml", "summary": "16:9 TV centered 4-slot gold PIN gate (#pinContainer) with bg_pin_box_active & shake animation.", "template": "setupPinScreen() // R.id.pinContainer"},
            {"component": "Native/ServerConfigDialog", "name": "ServerConfigDialog", "importPath": "app/src/main/java/com/hextech/stream/ServerConfigDialog.kt", "summary": "TV MENU / long-press DialogFragment switching between Production (https://aminra.xyz) and Dev (:8766).", "template": "ServerConfigDialog().show(supportFragmentManager, ServerConfigDialog.TAG)"},
            {"component": "Native/FullscreenPipChrome", "name": "FullscreenPipChrome", "importPath": "app/src/main/java/com/hextech/stream/HextechWebChromeClient.kt", "summary": "HTML5 fullscreen video bridge + automatic Android O+ Rational(16, 9) Picture-in-Picture window.", "template": "enterPictureInPictureMode(PictureInPictureParams.Builder().setAspectRatio(Rational(16, 9)).build())"},
            {"component": "Web/RuneterraWelcomeHub", "name": "RuneterraWelcomeHub", "importPath": "/root/hextech_tv/web/index.html", "summary": "Widescreen Runeterra landing view with Hextech TV (Drogon) & Tune Streams dual portals.", "template": "<section id=\"view-home\" class=\"view runeterra-home\">...</section>"},
            {"component": "Web/HextechArenaHud", "name": "HextechArenaHud", "importPath": "/root/hextech_tv/web/arena.html", "summary": "5-league pennant sports HUD (NBA/NFL/NHL/MLB/UFC) with embedded multi-mirror HLS theater player.", "template": "<header id=\"arenaTopHeader\">HEXTECH ARENA</header>"},
            {"component": "Web/BelmontVaultDvr", "name": "BelmontVaultDvr", "importPath": "/root/hextech_tv/server/core/library_player.py", "summary": "2-column Live TV EPG split browser + Belmont MKV→HLS vault & IPTV DVR live recording engine.", "template": "unlockBelmontVault('alucard')"},
        ],
        "pages": [
            {
                "name": "01 · Native PIN Gate, Prod/Dev Server Config, Offline & PiP",
                "banner": ("01 · 16:9 ANDROID TV NATIVE PIN SECURITY GATE, SERVER ENDPOINT DIALOG & 16:9 PICTURE-IN-PICTURE", "Covers activity_main.xml (#pinContainer, #errorContainer), MainActivity.kt, ServerConfigDialog.kt & HextechWebChromeClient.kt."),
                "frames": [
                    {
                        "code": "01.1", "p": "s01_1", "kind": "custom_tv",
                        "title": "01.1 · Native Android TV 4-Slot PIN Gate (activity_main.xml#pinContainer)", "route": "native://pin-gate",
                        "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "app/src/main/res/layout/activity_main.xml"],
                        "raw_cmds": build_stream_s01_1,
                    },
                    {
                        "code": "01.2", "p": "s01_2", "kind": "custom_tv",
                        "title": "01.2 · Connection Recovery Overlay & 16:9 Picture-in-Picture", "route": "native://error-and-pip",
                        "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "app/src/main/java/com/hextech/stream/HextechWebChromeClient.kt"],
                        "raw_cmds": build_stream_s01_2,
                    },
                    {
                        "code": "01.M1", "p": "m01_1", "kind": "custom_tv",
                        "title": "01.M1 · ServerConfigDialog (Prod vs Dev :8766)", "route": "overlay:ServerConfigDialog",
                        "files": ["app/src/main/java/com/hextech/stream/ServerConfigDialog.kt", "app/src/main/res/layout/dialog_server_config.xml"],
                        "raw_cmds": build_stream_m01_1,
                    },
                ],
            },
            {
                "name": "02 · Runeterra Stream Hub, Live TV, Sports & Belmont Vault/DVR",
                "banner": ("02 · 16:9 HEXTECH STREAM WEB REALMS — RUNETERRA HUB, 5-LEAGUE HEXTECH ARENA & 2-COLUMN EPG / BELMONT DVR", "Covers /root/hextech_tv/web/index.html, arena.html, app.js, library_player.py & dvr_capture.py."),
                "frames": [
                    {
                        "code": "02.1", "p": "s02_1", "kind": "custom_tv",
                        "title": "02.1 · Runeterra Welcome Hub (web/index.html#view-home)", "route": "/#view-home",
                        "files": ["app/src/main/java/com/hextech/stream/MainActivity.kt", "/root/hextech_tv/web/index.html"],
                        "raw_cmds": build_stream_s02_1,
                    },
                    {
                        "code": "02.2", "p": "s02_2", "kind": "custom_tv",
                        "title": "02.2 · Hextech Arena 5-League Sports HUD & Theater (web/arena.html)", "route": "/arena.html",
                        "files": ["/root/hextech_tv/web/arena.html", "/root/hextech_tv/web/arena.js", "/root/hextech_tv/web/arena-player.js"],
                        "raw_cmds": build_stream_s02_2,
                    },
                    {
                        "code": "02.3", "p": "s02_3", "kind": "custom_tv",
                        "title": "02.3 · 2-Column Live TV EPG Split Browser, Belmont Vault & DVR", "route": "/#belmont-dvr",
                        "files": ["/root/hextech_tv/web/index.html", "/root/hextech_tv/server/core/library_player.py", "/root/hextech_tv/server/core/dvr_capture.py"],
                        "raw_cmds": build_stream_s02_3,
                    },
                ],
            },
        ],
        "links": [
            ("nav", "s01_1_unlock", "s02_1_root"),
            ("ovl", "s01_1_srv", "m01_1_root"),
            ("nav", "s01_1_err", "s01_2_root"),
            ("nav", "s01_2_retry", "s02_1_root"),
            ("ovl", "s01_2_cfg", "m01_1_root"),
            ("nav", "s01_2_back", "s01_1_root"),
            ("ovl", "s01_2_menu", "m01_1_root"),
            ("cls", "m01_1_close", None),
            ("cls", "m01_1_cls", None),
            ("nav", "m01_1_prod", "s02_1_root"),
            ("nav", "m01_1_dev", "s02_1_root"),
            ("ovl", "s02_1_menu", "m01_1_root"),
            ("nav", "s02_1_nav_arena", "s02_2_root"),
            ("nav", "s02_1_nav_drogon", "s02_3_root"),
            ("nav", "s02_1_nav_vault", "s02_3_root"),
            ("nav", "s02_1_drg", "s02_2_root"),
            ("nav", "s02_1_tun", "s02_3_root"),
            ("nav", "s02_1_bel", "s02_3_root"),
            ("nav", "s02_1_dvr", "s02_3_root"),
            ("nav", "s02_2_back", "s02_1_root"),
            ("nav", "s02_2_drogon", "s02_3_root"),
            ("nav", "s02_2_rec", "s02_3_root"),
            ("nav", "s02_3_nav_home", "s02_1_root"),
            ("nav", "s02_3_nav_arena", "s02_2_root"),
            ("nav", "s02_3_home", "s02_1_root"),
            ("ovl", "s02_3_menu", "m01_1_root"),
        ],
        "flows": [
            (1, "s01_1_root", "01 · 16:9 TV PIN Gate & Server Config"),
            (2, "s02_1_root", "02 · Runeterra Hub, Hextech Arena & DVR"),
        ],
    }


# ============================================================================
# Live In-Place MCP Synchronizer (Zero Daemon Restart, Zero Viewer Disconnect!)
# ============================================================================

def _mcp_http(mcp_port: int, tool_name: str, arguments: dict):
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{mcp_port}/mcp",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "error" in payload:
        raise RuntimeError(f"MCP error ({tool_name}): {payload['error']}")
    res = payload["result"]
    if res.get("isError"):
        raise RuntimeError(f"Tool error ({tool_name}): {res}")
    content = res.get("content", [])
    if content and content[0].get("type") == "text":
        txt = content[0]["text"]
        try:
            return json.loads(txt)
        except Exception:
            return txt
    return content


def _reparent_top_level_cmds(cmds: list[dict], page_id: int) -> list[dict]:
    out = []
    for c in cmds:
        if c.get("command") == "node.create":
            params = dict(c["params"])
            if "parent" not in params or params["parent"] is None:
                params["parent"] = page_id
            params["select"] = False
            nc = dict(c)
            nc["params"] = params
            out.append(nc)
        else:
            out.append(c)
    return out


def _sync_page_00_in_place(mcp_port: int, doc_id: int, p0_id: int, old_p0_ids: list[int], cfg: dict, spec: dict) -> None:
    """Rebuilds Page 00 Architecture & Code-Connected UI Kit in-place without calling page.select."""
    from generate_all_app_wireframes import ui_banner
    pal = spec["pal"]
    _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "page.setBackground", "params": {"id": p0_id, "color": pal["page"]}})
    if old_p0_ids:
        _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "edit.delete", "params": {"ids": old_p0_ids}})

    b_cmds = _reparent_top_level_cmds(
        ui_banner(pal, f"00 · {cfg['displayName'].upper()} — ARCHITECTURE, NAVIGATION MAP & CODE-CONNECTED UI KIT", spec["subtitle"], width=1860),
        p0_id,
    )
    _mcp_http(mcp_port, "batch", {"document": doc_id, "label": "Page 00 Banner", "commands": b_cmds})

    arch_cmds = [
        n_frame("arch_root", "00.A · System Architecture & Navigation Summary", p0_id, width=760, height=420, x=60, y=160, props={
            "fill": pal["panel"], "stroke": pal["border"], "strokeWeight": 1.5, "cornerRadius": 16,
            "layout": "vertical", "padding": [22, 24, 22, 24], "gap": 14, "sizingV": "hug",
        }),
        n_text(None, f"{cfg['displayName']} · Declared Source Architecture", {"$ref": "arch_root"}, {"fontSize": 18, "fontStyle": "Bold", "fill": pal["text"]}),
        n_text(None, spec["subtitle"], {"$ref": "arch_root"}, {"fontSize": 12.5, "fill": pal["muted"], "sizingH": "fill"}),
    ]
    for idx, (k, v) in enumerate(spec.get("arch_rows", [])):
        rid = f"arch_r_{idx}"
        arch_cmds.extend([
            n_frame(rid, f"Row · {k}", {"$ref": "arch_root"}, width=712, height=48, props={
                "fill": pal["card"], "stroke": pal["border"], "strokeWeight": 1, "cornerRadius": 10,
                "layout": "vertical", "padding": [8, 12, 8, 12], "gap": 3, "sizingH": "fill", "sizingV": "hug",
            }),
            n_text(None, k, {"$ref": rid}, {"fontSize": 11, "fontStyle": "Bold", "fill": pal["accent"]}),
            n_text(None, v, {"$ref": rid}, {"fontSize": 12, "fill": pal["text"], "sizingH": "fill"}),
        ])
    _mcp_http(mcp_port, "batch", {"document": doc_id, "label": "00.A Architecture", "commands": _reparent_top_level_cmds(arch_cmds, p0_id)})

    lang = cfg.get("codeLanguage", "kotlin")
    for idx, comp in enumerate(spec.get("components", [])):
        cx = 860 + (idx % 2) * 520
        cy = 160 + (idx // 2) * 210
        cid_alias = f"comp_{idx}"
        ccmds = [
            n_frame(cid_alias, comp["component"], p0_id, width=490, height=184, x=cx, y=cy, props={
                "fill": pal["panel"], "stroke": pal["accent"], "strokeWeight": 1.2, "cornerRadius": 14,
                "layout": "vertical", "padding": [16, 18, 16, 18], "gap": 8,
            }),
            n_text(None, comp["name"], {"$ref": cid_alias}, {"fontSize": 15, "fontStyle": "Bold", "fill": pal["text"]}),
            n_text(None, comp["importPath"], {"$ref": cid_alias}, {"fontSize": 11, "fontStyle": "Medium", "fill": pal["accent"]}),
            n_text(None, comp["summary"], {"$ref": cid_alias}, {"fontSize": 12, "fill": pal["muted"], "sizingH": "fill"}),
        ]
        cres = _mcp_http(mcp_port, "batch", {"document": doc_id, "label": comp["component"], "commands": _reparent_top_level_cmds(ccmds, p0_id)})
        if isinstance(cres, list) and cres and isinstance(cres[0], dict) and "id" in cres[0]:
            comp_nid = cres[0]["id"]
            try:
                _mcp_http(mcp_port, "run_command", {
                    "document": doc_id,
                    "command": "node.toComponent",
                    "params": {"id": comp_nid},
                })
                _mcp_http(mcp_port, "run_command", {
                    "document": doc_id,
                    "command": "code.link",
                    "params": {
                        "id": comp_nid,
                        "component": comp["name"],
                        "source": comp["importPath"],
                        "language": lang,
                        "template": comp.get("template", ""),
                    },
                })
            except Exception:
                pass


def sync_live_daemon_in_place(mcp_port: int, cfg: dict, spec: dict) -> dict:
    """
    Mutates an ALREADY-LIVE FigCraft daemon (e.g. :8811) in-place WITHOUT restarting
    the service, WITHOUT calling collab.stop/share, and WITHOUT calling page.select!
    """
    from generate_all_app_wireframes import ui_banner, extract_code, index_children

    docs = _mcp_http(mcp_port, "run_command", {"command": "doc.list", "params": {}})
    doc_id = docs[-1]["id"]
    insp = _mcp_http(mcp_port, "inspect_document", {
        "document": doc_id,
        "allPages": True,
        "depth": 1,
        "fields": ["name", "type"],
    })
    pages = insp.get("pages", [])
    pal = spec["pal"]
    banner_w = spec.get("banner_width", 3280)

    if pages:
        p0_id = pages[0]["id"]
        old_p0_ids = [ch["id"] for ch in (pages[0].get("children") or [])]
        _sync_page_00_in_place(mcp_port, doc_id, p0_id, old_p0_ids, cfg, spec)

    refs: dict[str, int] = {}
    source_map: dict[str, dict] = {}

    for idx, page_spec in enumerate(spec["pages"], start=1):
        if idx >= len(pages):
            p_added = _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "page.add", "params": {"name": page_spec["name"]}})
            pid = p_added["id"]
            old_ids = []
        else:
            pid = pages[idx]["id"]
            old_ids = [ch["id"] for ch in (pages[idx].get("children") or [])]
            _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "page.rename", "params": {"id": pid, "name": page_spec["name"]}})

        _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "page.setBackground", "params": {"id": pid, "color": pal["page"]}})

        if old_ids:
            _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "edit.delete", "params": {"ids": old_ids}})

        b_title, b_sub = page_spec["banner"]
        b_cmds = _reparent_top_level_cmds(ui_banner(pal, b_title, b_sub, width=banner_w), pid)
        _mcp_http(mcp_port, "batch", {"document": doc_id, "label": f"Banner · {page_spec['name'][:22]}", "commands": b_cmds})

        for f in page_spec["frames"]:
            source_map[f["code"]] = {"route": f["route"], "files": f.get("files", [])}
            raw_cmds = _reparent_top_level_cmds(f["raw_cmds"](), pid)
            res = _mcp_http(mcp_port, "batch", {"document": doc_id, "label": f["title"], "commands": raw_cmds})
            if isinstance(res, list):
                for cmd, item in zip(raw_cmds, res):
                    alias = cmd.get("as")
                    if alias and isinstance(item, dict) and "id" in item:
                        refs[alias] = item["id"]

    proto_cmds = []
    for kind, sk, dk in spec["links"]:
        if sk not in refs:
            continue
        if kind == "nav" and dk in refs:
            proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "dest": refs[dk]}})
        elif kind == "ovl" and dk in refs:
            proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "action": {"type": "openOverlay", "dest": refs[dk]}}})
        elif kind == "cls":
            proto_cmds.append({"command": "proto.interaction.add", "params": {"id": refs[sk], "action": {"type": "closeOverlay"}}})
    if proto_cmds:
        _mcp_http(mcp_port, "batch", {"document": doc_id, "label": "Wire 16:9 TV Prototype Links", "commands": proto_cmds})

    insp_after = _mcp_http(mcp_port, "inspect_document", {
        "document": doc_id,
        "allPages": True,
        "depth": 1,
        "fields": ["name", "type"],
    })
    frame_index: dict[str, dict] = {}
    frames_out: dict[str, dict] = {}
    route_lookup: dict[str, str] = {}
    title_lookup: dict[str, str] = {}
    f_counter = 0
    for p_obj in insp_after.get("pages", []):
        for ch in (p_obj.get("children") or []):
            fid = ch["id"]
            fname = ch.get("name", "")
            frame_index[str(fid)] = {
                "id": fid, "name": fname, "pageId": p_obj["id"], "pageName": p_obj["name"],
            }
            code = extract_code(fname, f_counter)
            f_counter += 1
            node_tree = _mcp_http(mcp_port, "get_node", {"document": doc_id, "id": fid, "depth": 6})
            meta = source_map.get(code, {})
            layers = index_children(code, node_tree)
            frames_out[code] = {
                "code": code, "frameId": fid, "frameName": fname, "documentId": doc_id,
                "pageId": p_obj["id"], "pageName": p_obj["name"], "route": meta.get("route"),
                "sourceFiles": meta.get("files", []), "bounds": node_tree.get("absoluteBounds"),
                "layerCount": len(layers), "layers": layers,
            }
            title_lookup[fname.lower()] = code
            if meta.get("route"):
                route_lookup[meta["route"].lower()] = code

    wf_dir = Path(cfg["directory"]) / "wireframes"
    slug = cfg["slug"]
    for out_p in (
        wf_dir / f"{slug}-complete-wireframe.figcraft",
        wf_dir / f"{slug}-wireframe.figcraft",
        PUBLIC_DIR / f"{slug}-complete-wireframe.figcraft",
    ):
        _mcp_http(mcp_port, "save_file", {"document": doc_id, "path": str(out_p)})

    _mcp_http(mcp_port, "run_command", {"document": doc_id, "command": "file.exportFramesPdf", "params": {"path": str(PUBLIC_DIR / f"{slug}-complete-wireframes.pdf")}})
    (wf_dir / "frame-index.json").write_text(json.dumps(frame_index, indent=2), "utf-8")
    total_layers = sum(f["layerCount"] for f in frames_out.values())
    registry = {
        "documentId": doc_id,
        "documentName": cfg["documentName"],
        "slug": slug,
        "mcpEndpoint": f"http://127.0.0.1:{mcp_port}/mcp",
        "httpsStudio": f"https://aminra.xyz:{cfg['httpsPort']}/",
        "collabAddress": f"152.53.242.150:{cfg['collabPort']}",
        "totalPages": len(insp_after.get("pages", [])),
        "totalFramesIndexed": len(frames_out),
        "totalLayersIndexed": total_layers,
        "prototypeLinks": len(proto_cmds),
        "byRoute": route_lookup,
        "byTitle": title_lookup,
        "frames": frames_out,
    }
    (wf_dir / "layer-registry.json").write_text(json.dumps(registry, indent=2), "utf-8")

    preview_png = PUBLIC_DIR / f"{slug}-page-01.png"
    subprocess.run(
        [FIGCRAFT_CLI, "render", "--scale", "2", "--page", spec["pages"][0]["name"], "--out", str(preview_png), str(PUBLIC_DIR / f"{slug}-complete-wireframe.figcraft")],
        check=True,
    )
    return {
        "liveSynced": True,
        "documentId": doc_id,
        "frames": len(frames_out),
        "layers": total_layers,
        "links": len(proto_cmds),
        "previewPng": str(preview_png),
    }
